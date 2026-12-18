"""
bhp_export.py  —  Blender Houdini Pipeline v3
Houdini-side export: FBX, ABC, USD, OBJ  →  exchange folder.

Environment overrides (all optional):
  BHP_REPO               Path to the BHP v3 install folder
  BHP_EXPORT_SOP         Absolute SOP path to export (skips display-node lookup)
  BHP_OVERRIDE_FBX/ABC/USD/OBJ  Output path overrides
  BHP_FBX_SCALE          Uniform scale multiplier (default 1.0; use 100 for cm->m)

Houdini Apprentice note:
  FBX/ABC/USD ROPs are locked in Apprentice — use export_obj() instead.
"""
from __future__ import annotations

import math
import os
import tempfile
from contextlib import contextmanager

import hou

from bhp_paths import fbx_path, abc_path, usd_path, obj_path, require


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _fbx_scale() -> float:
    """Default 1.0 = no scale change. Set BHP_FBX_SCALE=100 only if your
    Houdini scene uses centimeters and Blender uses meters."""
    v = _env("BHP_FBX_SCALE")
    if v:
        try:
            return float(v)
        except ValueError:
            pass
    return 1.0


def _resolve_export_sop() -> tuple[hou.Node, hou.Node]:
    """Return (geo_object_node, sop_to_export)."""
    sop_path = _env("BHP_EXPORT_SOP") or _env("EXCHANGE_EXPORT_SOP")
    if sop_path:
        sop = hou.node(sop_path)
        if sop is None:
            raise RuntimeError(f"BHP_EXPORT_SOP node not found: {sop_path!r}")
        geo = sop.parent()
        return geo, sop

    geo_path = _env("BHP_GEO_OBJ") or _env("EXCHANGE_GEO_OBJ")
    if geo_path:
        geo = hou.node(geo_path)
        if geo is None:
            raise RuntimeError(f"BHP_GEO_OBJ node not found: {geo_path!r}")
        return _display_of(geo)

    # 2026-12-06: the export used to read /obj/geo1 only, so any scene without a geo1 failed with
    # "Geo object not found". Now: selected SOP -> selected geo object -> open SOP network -> /obj/geo1
    # -> the only geo object in /obj.
    sel = list(hou.selectedNodes()) + _network_editor_selected_sops()
    for n in sel:
        if isinstance(n, hou.SopNode):
            return n.parent(), n
    for n in hou.selectedNodes():
        if isinstance(n, hou.ObjNode) and n.childTypeCategory() == hou.sopNodeTypeCategory():
            return _display_of(n)
    try:
        pwd = hou.ui.pwd()
        if pwd is not None and pwd.childTypeCategory() == hou.sopNodeTypeCategory():
            return _display_of(pwd)
    except Exception:
        pass
    geo = hou.node("/obj/geo1")
    if geo is not None:
        return _display_of(geo)
    geos = [n for n in hou.node("/obj").children()
            if isinstance(n, hou.ObjNode) and n.childTypeCategory() == hou.sopNodeTypeCategory()]
    if len(geos) == 1:
        return _display_of(geos[0])
    raise RuntimeError(
        "Nothing to export: select the SOP (or the geo object) to export, or open its network,\n"
        "or set BHP_EXPORT_SOP / BHP_GEO_OBJ."
    )


def _display_of(geo: hou.Node) -> tuple[hou.Node, hou.Node]:
    sop = geo.displayNode()
    if sop is None:
        raise RuntimeError(f"No display SOP on {geo.path()}. Set the display flag.")
    return geo, sop


@contextmanager
def _tmp_rop(rop_type: str):
    """Create a temporary ROP node inside /out, yield it, then destroy."""
    out_net = hou.node("/out")
    rop = out_net.createNode(rop_type, "_bhp_tmp_rop")
    try:
        yield rop
    finally:
        try:
            rop.destroy()
        except Exception:
            pass


@contextmanager
def _tmp_sop(parent: hou.Node, sop_type: str):
    """Create a temporary SOP, yield it, then destroy."""
    node = parent.createNode(sop_type, "_bhp_tmp_sop")
    try:
        yield node
    finally:
        try:
            node.destroy()
        except Exception:
            pass


def _parm(node: hou.Node, *candidates: str) -> hou.Parm | None:
    for name in candidates:
        p = node.parm(name)
        if p is not None:
            return p
    return None


def _set_parm(node: hou.Node, value, *candidates: str) -> bool:
    p = _parm(node, *candidates)
    if p is not None:
        p.set(value)
        return True
    return False


def _ensure_output_dir(path: str) -> None:
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)


# ---------------------------------------------------------------------------
# FBX export
# ---------------------------------------------------------------------------

def export_fbx(out_path: str | None = None, scale: float | None = None) -> str:
    """Export display SOP as FBX. Returns the output path."""
    path = require(out_path or fbx_path(), "FBX")
    _ensure_output_dir(path)

    geo, sop = _resolve_export_sop()
    s = scale if scale is not None else _fbx_scale()
    use_convert_units = math.isclose(s, 100.0, rel_tol=1e-6)

    with _tmp_rop("filmboxfbx") as rop:
        _set_parm(rop, path, "sopoutput", "outputfile", "output")
        _set_parm(rop, sop.path(), "startnode", "soppath")

        # Force binary FBX — parm name differs by Houdini version:
        #   exportkind: 0=Binary (H20+)
        #   asciifbx:   0=Binary (H19 and older)
        if not _set_parm(rop, 0, "exportkind"):
            _set_parm(rop, 0, "asciifbx")

        if use_convert_units:
            # Built-in "Convert Units" bakes a 100x scale cleanly (m → cm)
            _set_parm(rop, 1, "convertunits")
        elif not math.isclose(s, 1.0, rel_tol=1e-6):
            # Arbitrary scale: pre-transform via a temporary xform SOP
            with _tmp_sop(geo, "xform") as xf:
                xf.setInput(0, sop)
                for pname in ("scale", "uniformscale", "s"):
                    p = xf.parm(pname)
                    if p is not None:
                        p.set(s)
                        break
                _set_parm(rop, xf.path(), "startnode", "soppath")
                rop.render()
                return path

        rop.render()

    return path


# ---------------------------------------------------------------------------
# Alembic export
# ---------------------------------------------------------------------------

def export_abc(out_path: str | None = None) -> str:
    path = require(out_path or abc_path(), "Alembic")
    _ensure_output_dir(path)

    geo, sop = _resolve_export_sop()

    with _tmp_rop("alembic") as rop:
        _set_parm(rop, path, "filename", "outputfile")
        _set_parm(rop, 1, "usesoppath")
        _set_parm(rop, sop.path(), "soppath", "startnode")
        rop.render()

    return path


# ---------------------------------------------------------------------------
# USD export
# ---------------------------------------------------------------------------

def export_usd(out_path: str | None = None) -> str:
    path = require(out_path or usd_path(), "USD")
    _ensure_output_dir(path)

    geo, sop = _resolve_export_sop()

    with _tmp_sop(geo, "usdexport") as exp:
        exp.setInput(0, sop)
        _set_parm(exp, path, "lopoutput", "filename", "file")
        exp.parm("execute").pressButton()

    return path


# ---------------------------------------------------------------------------
# OBJ export  (Apprentice-safe: uses Python geometry read + manual write)
# ---------------------------------------------------------------------------

def export_obj(out_path: str | None = None) -> str:
    """
    Export geometry as Wavefront OBJ using Houdini's built-in geometry ROP.
    Falls back to Python-level geometry write if the ROP is unavailable.
    Works in Houdini Apprentice.
    """
    path = require(out_path or obj_path(), "OBJ")
    _ensure_output_dir(path)

    geo, sop = _resolve_export_sop()

    # Try the standard geometry ROP first (available in Core/FX/Indie)
    try:
        with _tmp_rop("geometry") as rop:
            _set_parm(rop, path, "sopoutput", "file", "output")
            _set_parm(rop, sop.path(), "startnode", "soppath")
            rop.render()
        return path
    except Exception:
        pass

    # Apprentice fallback: save via hou.Geometry.saveToFile
    hgeo = sop.geometry()
    if hgeo is None:
        raise RuntimeError("SOP has no cooked geometry.")

    # Houdini can write OBJ natively through saveToFile when format is detected from extension
    tmp = path + ".tmp.obj"
    hgeo.saveToFile(tmp)
    if os.path.isfile(tmp):
        import shutil
        shutil.move(tmp, path)
    else:
        raise RuntimeError("OBJ export failed: saveToFile produced no output.")

    return path


# ---------------------------------------------------------------------------
# Import / Reload (Houdini side)
# ---------------------------------------------------------------------------
# Design:
#   Import — always creates a NEW node in the currently open SOP network
#            (Houdini auto-increments names: bhp_import_fbx, bhp_import_fbx1, …)
#   Reload — operates on the node the user has SELECTED in the network editor,
#            so multiple import nodes of the same format can coexist.

def _context_geo() -> hou.Node:
    """Return the SOP network the user currently has open, or /obj/geo1."""
    try:
        pwd = hou.ui.pwd()
        if pwd is not None and pwd.childTypeCategory() == hou.sopNodeTypeCategory():
            return pwd
    except Exception:
        pass
    geo = hou.node("/obj/geo1")
    if geo is None:
        geo = hou.node("/obj").createNode("geo", "geo1")
    return geo


def _network_editor_selected_sops() -> list:
    """Shelf clicks often leave hou.selectedNodes() empty — ask each NetworkEditor."""
    out = []
    try:
        for tab in hou.ui.paneTabs():
            if tab.type() != hou.paneTabType.NetworkEditor:
                continue
            fn = getattr(tab, "selectedNodes", None)
            if not callable(fn):
                continue
            try:
                for n in fn():
                    if isinstance(n, hou.SopNode):
                        out.append(n)
            except Exception:
                pass
    except Exception:
        pass
    return out


def _pwd_selected_sops(pwd: hou.Node) -> list:
    if pwd is None or pwd.childTypeCategory() != hou.sopNodeTypeCategory():
        return []
    return [n for n in pwd.children() if isinstance(n, hou.SopNode) and n.isSelected()]


def _resolve_reload_target(fmt: str) -> hou.Node:
    """
    Pick the SOP to reload for this format.

    Priority: global selection → network-editor selection → pwd child selection
    → newest matching bhp_import_<fmt>* in the current context geo.
    """
    fmt = fmt.lower()
    candidates = []
    for n in hou.selectedNodes():
        if isinstance(n, hou.SopNode):
            candidates.append(n)
    for n in _network_editor_selected_sops():
        if n not in candidates:
            candidates.append(n)
    pwd = None
    try:
        pwd = hou.ui.pwd()
    except Exception:
        pass
    for n in _pwd_selected_sops(pwd):
        if n not in candidates:
            candidates.append(n)

    prefix = f"bhp_import_{fmt}"

    def _matches(n: hou.Node) -> bool:
        name = n.name()
        if not name.startswith("bhp_import_"):
            return False
        if fmt == "usd":
            return name.startswith("bhp_import_usd")
        return name.startswith(prefix)

    target = None
    for n in candidates:
        if not _matches(n):
            continue
        target = n
        break
    if target is None and candidates:
        # User selected something — try anyway (custom-named file node)
        target = candidates[0]

    if target is None:
        ctx = _context_geo()
        matches = [n for n in ctx.children() if isinstance(n, hou.SopNode) and _matches(n)]
        if not matches:
            raise RuntimeError(
                f"No BHP {fmt.upper()} import node in {ctx.path()}. "
                "Use Import first with this geo's network open, or select the reader SOP."
            )
        displayed = [n for n in matches if n.isDisplayFlagSet()]
        target = displayed[0] if displayed else matches[-1]

    # USD: xform has no file parm — reload the upstream reader
    if target.type().name() == "xform":
        conns = target.inputConnections()
        if conns:
            target = conns[0].inputNode()

    return target


def _force_file_reader_reload(target: hou.Node) -> hou.Node:
    """
    Bust disk caches. The File SOP errors if `file` is cleared to "", which
    aborted reload for FBX/ABC/OBJ while usdimport tolerated it — so we never
    empty the path on `file` nodes; we only press Reload and recook.
    """
    FILE_PARMS = ("filepath1", "filename", "filepath", "file", "fileName")
    path_parm = next((target.parm(n) for n in FILE_PARMS if target.parm(n)), None)
    if path_parm is None:
        raise RuntimeError(
            f"{target.path()} has no file path parameter. "
            "Select a File / USD Import node, not a null."
        )

    path = path_parm.evalAsString() if hasattr(path_parm, "evalAsString") else str(path_parm.eval())
    if not path.strip():
        raise RuntimeError(f"{target.path()} has an empty file path.")

    rp = target.parm("reload")
    nodetype = target.type().name()

    def _press_reload() -> None:
        if rp is None:
            return
        try:
            rp.pressButton()
        except Exception:
            pass

    _press_reload()
    _press_reload()

    if nodetype in ("file", "alembic"):
        try:
            target.cook(force=True)
        except Exception:
            pass
    else:
        # usdimport and similar: clearing path can help drop stale USD handles
        try:
            path_parm.set("")
            try:
                target.cook(force=True)
            except Exception:
                pass
        finally:
            path_parm.set(path)
        try:
            target.cook(force=True)
        except Exception:
            pass

    parent = target.parent()
    if parent is not None and parent.childTypeCategory() == hou.sopNodeTypeCategory():
        try:
            dn = parent.displayNode()
            if dn is not None:
                dn.cook(force=True)
        except Exception:
            pass
        try:
            parent.cook(force=True)
        except Exception:
            pass

    return target


def _reload_for_format(fmt: str) -> hou.Node:
    target = _resolve_reload_target(fmt)
    if fmt.lower() == "abc":
        latest = os.path.normpath(require(abc_path(), "Alembic"))
        for pname in ("fileName", "filename", "file"):
            fp = target.parm(pname)
            if fp is None:
                continue
            cur = os.path.normcase(os.path.normpath(fp.evalAsString()))
            nxt = os.path.normcase(latest)
            if cur != nxt:
                fp.set(latest)
            break
    return _force_file_reader_reload(target)


# --- FBX ---

def import_exchange_fbx() -> hou.Node:
    path = require(fbx_path(), "FBX")
    sop = _context_geo().createNode("file", "bhp_import_fbx")
    sop.parm("file").set(path)
    sop.setDisplayFlag(True)
    sop.setRenderFlag(True)
    return sop


def reload_exchange_fbx() -> hou.Node:
    return _reload_for_format("fbx")


# --- Alembic ---
# Use the dedicated alembic SOP — the plain File SOP often shows the correct
# path but cooks empty geometry for Blender-written .abc in many Houdini builds.


def _abc_geometry_nonempty(sop: hou.SopNode) -> bool:
    g = sop.geometry()
    if g is None:
        return False
    try:
        for _ in g.points():
            return True
        for _ in g.prims():
            return True
    except Exception:
        pass
    return False


def import_exchange_abc() -> hou.Node:
    path = os.path.normpath(require(abc_path(), "Alembic"))
    if not os.path.isfile(path):
        raise RuntimeError(f"Alembic file not found:\n{path}")

    geo = _context_geo()
    try:
        sop = geo.createNode("alembic", "bhp_import_abc")
    except Exception:
        sop = geo.createNode("file", "bhp_import_abc")

    if sop.type().name() == "alembic":
        _set_parm(sop, path, "fileName", "filename", "file")
    else:
        sop.parm("file").set(path)

    sop.setDisplayFlag(True)
    sop.setRenderFlag(True)

    try:
        sop.cook(force=True)
    except hou.Error as e:
        raise RuntimeError(f"Alembic read failed for {path!r}: {e}") from e

    if not _abc_geometry_nonempty(sop) and sop.type().name() == "alembic":
        _set_parm(sop, "/*", "objectPath", "objpath", "pathname1", "objects")
        try:
            sop.cook(force=True)
        except hou.Error:
            pass

    if not _abc_geometry_nonempty(sop) and sop.type().name() == "alembic":
        for frame_try in (0.0, 1.0, float(hou.frame())):
            if not _set_parm(sop, frame_try, "frame", "sampleframe", "f"):
                continue
            try:
                sop.cook(force=True)
            except hou.Error:
                continue
            if _abc_geometry_nonempty(sop):
                break

    if not _abc_geometry_nonempty(sop):
        raise RuntimeError(
            f"Alembic cooked empty (0 points/prims): {path!r}\n"
            "Check Object Path / frame on the node, or re-export from Blender."
        )

    return sop


def reload_exchange_abc() -> hou.Node:
    return _reload_for_format("abc")


# --- USD ---
# Blender exports USD with upAxis="Z". Houdini's usdimport SOP ignores that
# metadata, so we wire a -90° X xform after it to land geometry Y-up.

def import_exchange_usd() -> hou.Node:
    path = require(usd_path(), "USD")
    geo = _context_geo()
    try:
        sop = geo.createNode("usdimport", "bhp_import_usd")
    except Exception:
        sop = geo.createNode("file", "bhp_import_usd")
    src = sop.parm("source")
    if src is not None:
        try:
            src.set("file")
        except Exception:
            src.set(1)
    _set_parm(sop, path, "filepath1", "filename", "filepath", "file")
    sop.setDisplayFlag(False)
    xform = geo.createNode("xform", "bhp_import_usd_rot")
    xform.setInput(0, sop)
    xform.parm("rx").set(-90)
    xform.setDisplayFlag(True)
    xform.setRenderFlag(True)
    return xform


def reload_exchange_usd() -> hou.Node:
    return _reload_for_format("usd")


# --- OBJ ---

def import_exchange_obj() -> hou.Node:
    path = require(obj_path(), "OBJ")
    sop = _context_geo().createNode("file", "bhp_import_obj")
    sop.parm("file").set(path)
    sop.setDisplayFlag(True)
    sop.setRenderFlag(True)
    return sop


def reload_exchange_obj() -> hou.Node:
    return _reload_for_format("obj")
