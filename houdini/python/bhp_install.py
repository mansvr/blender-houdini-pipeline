"""
bhp_install.py  —  Blender Houdini Pipeline v3
Customer install (run once from Houdini's Python Shell):
  1. Patch houdini.env with BHP_REPO, OTL scan, toolbar, PYTHONPATH
  2. Install shipped prebuilt HDAs from <repo>/houdini/hda/ into this session
     (bhp_export_fbx / _abc / _usd / _obj as .hda — included with the product)
  3. Load the BHP shelf from <repo>/houdini/toolbar/

Shipped export HDAs live under `houdini/hda/`; this script only registers them.

Usage (paste into Houdini Python Shell):
    exec(open(r"C:/path/to/blender-houdini-pipeline/houdini/python/bhp_install.py").read())

Or, if BHP_REPO is already set:
    import bhp_install; bhp_install.run()
"""
from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

import hou


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _repo() -> str:
    v = os.environ.get("BHP_REPO", "").strip()
    if not v:
        v = os.environ.get("BLENDER_HOUDINI_REPO", "").strip()
    return v


def _require_repo() -> str:
    r = _repo()
    if not r or not os.path.isdir(r):
        raise RuntimeError(
            "BHP_REPO is not set or does not exist.\n"
            "Set it in houdini.env and restart Houdini, or set it before calling run():\n"
            "  import os; os.environ['BHP_REPO'] = r'C:/path/to/blender-houdini-pipeline'"
        )
    return r


def _houdini_env_path() -> str:
    return os.path.join(hou.getenv("HOUDINI_USER_PREF_DIR") or "", "houdini.env")


def _patch_houdini_env(repo: str) -> bool:
    """Add BHP_REPO and HOUDINI_OTLSCAN_PATH lines if not present. Returns True if modified."""
    env_path = _houdini_env_path()
    os.makedirs(os.path.dirname(env_path), exist_ok=True)

    existing = ""
    if os.path.isfile(env_path):
        with open(env_path, encoding="utf-8") as f:
            existing = f.read()

    lines_to_add = []
    repo_fwd = repo.replace("\\", "/")
    hda_dir = repo_fwd + "/houdini/hda"
    toolbar_dir = repo_fwd + "/houdini/toolbar"
    python_dir = repo_fwd + "/houdini/python"

    if "BHP_REPO" not in existing:
        lines_to_add.append(f"BHP_REPO = {repo_fwd}")
    if "HOUDINI_OTLSCAN_PATH" not in existing:
        lines_to_add.append(f"HOUDINI_OTLSCAN_PATH = {hda_dir};&")
    if "HOUDINI_TOOLBAR_PATH" not in existing:
        lines_to_add.append(f"HOUDINI_TOOLBAR_PATH = {toolbar_dir};&")
    if "PYTHONPATH" not in existing:
        lines_to_add.append(f"PYTHONPATH = {python_dir};&")

    if not lines_to_add:
        return False

    separator = "\n\n# --- Blender Houdini Pipeline v3 ---\n"
    with open(env_path, "a", encoding="utf-8") as f:
        f.write(separator)
        for line in lines_to_add:
            f.write(line + "\n")
    return True


# ---------------------------------------------------------------------------
# Shipped prebuilt HDAs (used by run)
# ---------------------------------------------------------------------------

_HDA_DEFS = [
    {
        "id": "bhp_export_fbx",
        "label": "BHP Export FBX",
        "parms": [
            ("output_path", "Output FBX Path", "string"),
            ("export_scale", "Export Scale", "float", 100.0),
        ],
        "export_fn": "export_fbx",
        "scale_env": "BHP_FBX_SCALE",
        "override_env": "BHP_OVERRIDE_FBX",
    },
    {
        "id": "bhp_export_abc",
        "label": "BHP Export ABC",
        "parms": [
            ("output_path", "Output ABC Path", "string"),
        ],
        "export_fn": "export_abc",
        "override_env": "BHP_OVERRIDE_ABC",
    },
    {
        "id": "bhp_export_usd",
        "label": "BHP Export USD",
        "parms": [
            ("output_path", "Output USD Path", "string"),
        ],
        "export_fn": "export_usd",
        "override_env": "BHP_OVERRIDE_USD",
    },
    {
        "id": "bhp_export_obj",
        "label": "BHP Export OBJ",
        "parms": [
            ("output_path", "Output OBJ Path", "string"),
        ],
        "export_fn": "export_obj",
        "override_env": "BHP_OVERRIDE_OBJ",
    },
]


def _candidate_prebuilt_paths(hda_dir: str, nid: str) -> list[str]:
    """Preferred-first paths for shipped libraries (canonical .hda, then Houdini's *_ variant, then .hdalc)."""
    root = os.path.join(hda_dir, nid)
    return [
        root + ".hda",
        root + "_.hda",
        root + ".hdalc",
        root + "_.hdalc",
    ]


def _prebuilt_export_hdas_complete(hda_dir: str) -> bool:
    """True if every asset in _HDA_DEFS has a matching shipped file on disk."""
    if not os.path.isdir(hda_dir):
        return False
    for defn in _HDA_DEFS:
        nid = defn["id"]
        if not any(os.path.isfile(p) for p in _candidate_prebuilt_paths(hda_dir, nid)):
            return False
    return True


def _print_operator_names_in_library(path: str) -> None:
    """Log internal SOP type names so users know what to type in the Tab menu."""
    try:
        for hdad in hou.hda.definitionsInFile(path):
            nt = hdad.nodeType()
            print(f"     operator {nt.name()}  —  {nt.description()}")
    except Exception as e:
        print(f"     (could not read types from file: {e})")


def _install_prebuilt_hdas(hda_dir: str) -> list[str]:
    """Load existing library files into the current Houdini session."""
    installed: list[str] = []
    for defn in _HDA_DEFS:
        nid = defn["id"]
        picked = None
        for p in _candidate_prebuilt_paths(hda_dir, nid):
            if os.path.isfile(p):
                picked = p
                break
        if not picked:
            continue
        try:
            hou.hda.installFile(picked)
            installed.append(picked)
            print(f"  [OK] installFile {picked}")
            _print_operator_names_in_library(picked)
        except Exception as e:
            print(f"  [WARN] installFile {picked}: {e}")
    return installed


def _make_callback(defn: dict, repo: str) -> str:
    fn = defn["export_fn"]
    override_env = defn.get("override_env", "")
    scale_env = defn.get("scale_env", "")
    has_scale = any(p[0] == "export_scale" for p in defn["parms"])

    repo_fwd = repo.replace("\\", "/")
    lines = [
        "import os, sys, hou",
        f"_r = {repr(repo_fwd)}",
        "if _r + '/houdini/python' not in sys.path: sys.path.insert(0, _r + '/houdini/python')",
        "import bhp_export",
        "n = kwargs['node']",
        "os.environ['BHP_EXPORT_SOP'] = n.path()",
    ]

    if override_env:
        lines += [
            "_op = (n.parm('output_path').eval() or '').strip() if n.parm('output_path') else ''",
            f"if _op: os.environ[{repr(override_env)}] = _op",
        ]

    if has_scale and scale_env:
        lines += [
            "_sc = n.parm('export_scale').eval() if n.parm('export_scale') else 100.0",
            f"os.environ[{repr(scale_env)}] = str(_sc)",
        ]

    cleanup = [f"os.environ.pop('BHP_EXPORT_SOP', None)"]
    if override_env:
        cleanup.append(f"os.environ.pop({repr(override_env)}, None)")
    if has_scale and scale_env:
        cleanup.append(f"os.environ.pop({repr(scale_env)}, None)")

    lines += [
        "try:",
        f"    _out = bhp_export.{fn}()",
        "    hou.ui.displayMessage('Exported:\\n' + _out, title='BHP Export')",
        "except Exception as _e:",
        "    hou.ui.displayMessage(str(_e), title='BHP Export Error', severity=hou.severityType.Error)",
        "finally:",
    ] + ["    " + c for c in cleanup]

    return "\n".join(lines)


def _build_hda(defn: dict, repo: str, hda_dir: str) -> str:
    """Build one SOP-level subnet HDA and save it. Returns the .hda path."""
    node_id = defn["id"]
    label = defn["label"]
    out = os.path.join(hda_dir, f"{node_id}.hda")

    for p in _candidate_prebuilt_paths(hda_dir, node_id):
        try:
            hou.hda.removeFile(p)
        except Exception:
            pass
        if os.path.isfile(p):
            try:
                os.remove(p)
            except OSError:
                pass

    # Create a temporary subnet SOP to author the HDA
    obj = hou.node("/obj")
    geo_tmp = obj.createNode("geo", "_bhp_tmp_geo")
    try:
        # Generic subnet name avoids Houdini renaming the asset type to e.g. bhp_export_usd_
        sub = geo_tmp.createNode("subnet", f"_bhpbuild_{node_id}")

        # Wire internal pass-through: object_merge + output
        merge = sub.createNode("object_merge", "upstream_merge")
        merge.parm("objpath1").setExpression('opinputpath("..", 0)', hou.exprLanguage.Hscript)
        out_sop = sub.createNode("output", "out")
        out_sop.setInput(0, merge)
        out_sop.setDisplayFlag(True)
        out_sop.setRenderFlag(True)

        # Add parameters
        ptg = sub.parmTemplateGroup()

        for pdef in defn["parms"]:
            pname, plabel = pdef[0], pdef[1]
            ptype = pdef[2] if len(pdef) > 2 else "string"
            default = pdef[3] if len(pdef) > 3 else None

            if ptype == "string":
                pt = hou.StringParmTemplate(pname, plabel, 1,
                                             default_value=[""],
                                             string_type=hou.stringParmType.FileReference)
            elif ptype == "float":
                dv = [default if default is not None else 1.0]
                pt = hou.FloatParmTemplate(pname, plabel, 1, default_value=dv)
            else:
                continue
            ptg.addParmTemplate(pt)

        # Export button
        cb = _make_callback(defn, repo)
        btn = hou.ButtonParmTemplate("do_export", "Export Now")
        btn.setScriptCallback(cb)
        btn.setScriptCallbackLanguage(hou.scriptLanguage.Python)
        ptg.addParmTemplate(btn)

        sub.setParmTemplateGroup(ptg)

        # Convert to HDA — try modern signature first, fall back for older builds
        _cda_kwargs = dict(
            name=node_id,
            description=label,
            min_num_inputs=0,
            max_num_inputs=1,
        )
        hda_node = None
        for file_kw in ("hda_file_name", "file_name"):
            for extra in [{"change_node_type": True, "compile_asset": False}, {}]:
                try:
                    hda_node = sub.createDigitalAsset(**_cda_kwargs, **{file_kw: out}, **extra)
                    break
                except TypeError:
                    continue
            if hda_node is not None:
                break
        if hda_node is None:
            raise RuntimeError(f"createDigitalAsset failed for {node_id} — no compatible signature found.")

        defn_obj = hda_node.type().definition()
        defn_obj.save(out)
        wrong = os.path.join(hda_dir, f"{node_id}_.hda")
        if os.path.isfile(wrong) and os.path.normpath(wrong) != os.path.normpath(out):
            try:
                if os.path.isfile(out):
                    os.remove(out)
                os.replace(wrong, out)
            except OSError:
                pass
        print(f"  [OK] {label}  ->  {out}")
        return out

    finally:
        try:
            geo_tmp.destroy()
        except Exception:
            pass


def build_hdas(repo: str) -> list[str]:
    """Dev-only: write export HDAs into houdini/hda/. Shipped products should include prebuilt files instead."""
    hda_dir = os.path.join(repo, "houdini", "hda")
    os.makedirs(hda_dir, exist_ok=True)
    built = []
    for defn in _HDA_DEFS:
        try:
            p = _build_hda(defn, repo, hda_dir)
            built.append(p)
            hou.hda.installFile(p)
        except Exception as e:
            print(f"  [FAIL] {defn['label']}: {e}")
            traceback.print_exc()
    return built


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def run(repo: str | None = None) -> None:
    if repo:
        os.environ["BHP_REPO"] = repo
    repo = _require_repo()

    print(f"\n=== Blender Houdini Pipeline v3 Installer ===")
    print(f"Repo: {repo}")

    print("\n[1/3] Patching houdini.env ...")
    modified = _patch_houdini_env(repo)
    if modified:
        print(f"  Written: {_houdini_env_path()}")
        print("  >>> Restart Houdini after installation for env changes to take effect.")
    else:
        print("  Already configured.")

    print("\n[2/3] Shipped prebuilt HDAs ...")
    hda_dir = os.path.join(repo, "houdini", "hda")
    paths: list[str] = []
    if _prebuilt_export_hdas_complete(hda_dir):
        paths = _install_prebuilt_hdas(hda_dir)
        print(f"  Installed {len(paths)} library file(s) into this session.")
        if paths:
            print(
                "  Where to place them: open a Geometry object (double-click geo in /obj),\n"
                "  go inside its SOP network, press Tab, and type the operator name printed above\n"
                "  (e.g. bhp_export_fbx or bhp_export_fbx_). They do not appear at the OBJ level."
            )
    else:
        print(
            "  [WARN] Prebuilt export HDAs missing or incomplete under houdini/hda/\n"
            "  Expected one file per: bhp_export_fbx, bhp_export_abc, bhp_export_usd, bhp_export_obj\n"
            "  as .hda or .hdalc (e.g. bhp_export_fbx.hda or bhp_export_fbx_.hda). "
            "Restore from the product package."
        )

    print("\n[3/3] Shelf registration ...")
    shelf_path = os.path.join(repo, "houdini", "toolbar", "bhp.shelf")
    if os.path.isfile(shelf_path):
        try:
            hou.shelves.loadFile(shelf_path)
            print(f"  Loaded: {shelf_path}")
        except Exception as e:
            print(f"  Shelf load failed (add manually): {e}")
    else:
        print(f"  Shelf file not found: {shelf_path}")

    print("\n=== Installation complete. ===")
    msg = (
        f"BHP v3 — houdini.env {'updated' if modified else 'already configured'}.\n\n"
        f"Prebuilt HDA libraries loaded this session: {len(paths)} / {len(_HDA_DEFS)}\n\n"
    )
    if len(paths) < len(_HDA_DEFS):
        msg += (
            "Warning: export HDAs missing from houdini/hda/. "
            "Unpack the full product package (include the houdini/hda folder).\n\n"
        )
    msg += "Restart Houdini if houdini.env was just changed."
    if len(paths) < len(_HDA_DEFS):
        hou.ui.displayMessage(msg, title="BHP Installer", severity=hou.severityType.Warning)
    else:
        hou.ui.displayMessage(msg, title="BHP Installer")


# Auto-run only when executed as a script or via exec() from an interactive __main__
# (so `import bhp_install` can call build_hdas / run without running install twice).
def _auto_repo() -> str:
    here = globals().get("__file__") or ""
    if not isinstance(here, str) or not here:
        return ""
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(here)), "..", ".."))


if __name__ == "__main__":
    _detected = _auto_repo()
    if _detected and os.path.isdir(_detected) and not os.environ.get("BHP_REPO"):
        os.environ["BHP_REPO"] = _detected
        print(f"[BHP] Auto-detected repo: {_detected}")

    try:
        run()
    except Exception as _e:
        print(f"\n[BHP INSTALL ERROR] {_e}")
        traceback.print_exc()
