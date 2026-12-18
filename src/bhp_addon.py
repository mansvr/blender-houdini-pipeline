"""
Blender Houdini Pipeline — v3.0.0
Sidebar panel (View3D > N > BHP v3) with:
  - Profile management
  - FBX / ABC / USD / OBJ export paths
  - One-click Houdini-side installer (writes houdini.env, copies shelf)
  - Health check: live green/red status for every connection point
"""
from __future__ import annotations

import glob
import json
from typing import Callable
import os
import platform
import shutil
import subprocess
from pathlib import Path

import bpy
from bpy.props import StringProperty, BoolProperty, EnumProperty
from bpy.types import AddonPreferences, Operator, Panel

# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------

bl_info = {
    "name": "Blender Houdini Pipeline",
    "author": "Mansur Arévalo (based on Limbicnation/blender2houdini-exporter)",
    "version": (3, 0, 0),
    "blender": (5, 1, 0),
    "location": "View3D > Sidebar > BHP v3",
    "description": "FBX/ABC/USD/OBJ shuttle to Houdini with one-click install and health monitoring",
    "category": "Import-Export",
    "doc_url": "https://github.com/mansvr/blender-houdini-pipeline",
}

ADDON_NAME = __name__
print(f"[BHP] bhp_addon.py loading — ADDON_NAME={ADDON_NAME!r}")

# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

def _addon_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _default_exchange_dir() -> str:
    return str(Path.home() / "Documents" / "BlenderHoudiniExchange")


def _config_dirs(prefs) -> list[str]:
    """
    Single canonical config folder for production: when Houdini repo is set,
    only $REPO/config gets sidecars (matches Houdini's BHP_REPO/config).
    Falls back to addon-adjacent ../config only if repo is unset (dev mode).
    """
    repo = (getattr(prefs, "houdini_repo", "") or "").strip()
    if repo:
        repo_abs = os.path.normpath(bpy.path.abspath(repo))
        return [os.path.join(repo_abs, "config")]
    addon_cfg = os.path.normpath(os.path.join(_addon_dir(), "..", "config"))
    return [addon_cfg]


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _is_windows_access_denied(err: OSError) -> bool:
    if os.name != "nt":
        return False
    if err.errno == 13:  # EACCES / PermissionError
        return True
    return getattr(err, "winerror", None) == 5  # WinError 5 Access denied


def _atomic_export(final_path: str, export_to: Callable[[str], None]) -> None:
    """
    Write to a sibling temp file with the same extension, then commit to the
    final path. On Windows, os.replace fails if Houdini still has the .abc/.usd
    open (replace must delete the destination first). In that case we fall back
    to shutil.copyfile, which overwrites in place and often succeeds with a
    shared read lock on the destination.
    """
    root, ext = os.path.splitext(final_path)
    tmp = f"{root}.bhp_partial{ext}"
    try:
        if os.path.isfile(tmp):
            os.remove(tmp)
    except OSError:
        pass
    export_to(tmp)
    if not os.path.isfile(tmp):
        raise RuntimeError("Exporter did not create the output file.")

    def _touch() -> None:
        try:
            os.utime(final_path, None)
        except OSError:
            pass

    try:
        os.replace(tmp, final_path)
    except OSError as e:
        if _is_windows_access_denied(e):
            try:
                shutil.copyfile(tmp, final_path)
            except OSError as e2:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise RuntimeError(
                    "Cannot update the exchange file — it is locked (usually because "
                    "Houdini still has it open). In Houdini use Reload ABC / press "
                    "the File SOP Reload button, or disconnect that node, then export "
                    "again from Blender."
                ) from e2
            try:
                os.remove(tmp)
            except OSError:
                pass
            _touch()
            return
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise

    _touch()


def _abc_monotonic_export_path(prefs, user_abc_path: str) -> tuple[str, str, str]:
    """
    Each ABC export uses a new filename (model_bhpexch_000001.abc, …) so Houdini
    never serves stale geometry from Alembic's path-based cache when the same
    path is overwritten. Counter lives in config/exchange_abc_counter.txt.
    Returns (absolute_path_to_write, exchange_dir, stem).
    """
    p = bpy.path.abspath(user_abc_path)
    d = os.path.dirname(p)
    stem, ext = os.path.splitext(os.path.basename(p))
    if ext.lower() != ".abc":
        ext = ".abc"
    if not stem:
        stem = "model"
    dirs = _config_dirs(prefs)
    ctr_path = os.path.join(dirs[0], "exchange_abc_counter.txt")
    try:
        n = int(Path(ctr_path).read_text(encoding="utf-8").strip()) + 1
    except (OSError, ValueError):
        n = 1
    os.makedirs(os.path.dirname(os.path.abspath(ctr_path)), exist_ok=True)
    Path(ctr_path).write_text(str(n), encoding="utf-8")
    out = os.path.join(d, f"{stem}_bhpexch_{n:06d}{ext}")
    return out, d, stem


def _prune_stale_abc_exchange(exchange_dir: str, stem: str, keep: int = 16) -> None:
    """Remove older model_bhpexch_*.abc files; keep the newest `keep` copies."""
    pat = os.path.join(exchange_dir, f"{stem}_bhpexch_*.abc")
    files = sorted(glob.glob(pat))
    if len(files) <= keep:
        return
    for f in files[:-keep]:
        try:
            os.remove(f)
        except OSError:
            pass


def _fbx_import_exchange(filepath: str):
    """Houdini→Blender FBX import; apply_unit_scale is gone in some Blender builds."""
    kw = {"filepath": filepath, "global_scale": 100.0}
    try:
        return bpy.ops.import_scene.fbx(**kw, apply_unit_scale=False)
    except TypeError:
        return bpy.ops.import_scene.fbx(**kw)


def _fbx_export_exchange(filepath: str, use_selection: bool) -> None:
    kw = {
        "filepath": filepath,
        "use_selection": use_selection,
        "batch_mode": "OFF",
        "global_scale": 0.01,
        "axis_forward": "-Z",
        "axis_up": "Y",
        "path_mode": "AUTO",
        "embed_textures": False,
    }
    try:
        bpy.ops.export_scene.fbx(**kw, apply_unit_scale=False)
    except TypeError:
        bpy.ops.export_scene.fbx(**kw)


# ---------------------------------------------------------------------------
# Profile helpers
# ---------------------------------------------------------------------------

def _profiles_path(prefs) -> str:
    repo = (getattr(prefs, "houdini_repo", "") or "").strip()
    if repo:
        return os.path.join(bpy.path.abspath(repo), "config", "bridge_profiles.json")
    return os.path.join(_addon_dir(), "..", "config", "bridge_profiles.json")


def _load_profiles(prefs) -> dict:
    p = _profiles_path(prefs)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"active_profile": "default", "profiles": {"default": {"fbx": "", "usd": "", "abc": "", "obj": ""}}}


def _save_profiles(prefs, data: dict) -> None:
    p = _profiles_path(prefs)
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _active_profile(prefs) -> dict:
    data = _load_profiles(prefs)
    name = data.get("active_profile", "default")
    return data.get("profiles", {}).get(name, {})


# ---------------------------------------------------------------------------
# Sidecar sync: write txt files Houdini reads
# ---------------------------------------------------------------------------

def _sync_to_houdini(prefs, abc_path_override: str | None = None) -> None:
    prof = _active_profile(prefs)
    fbx = bpy.path.abspath(getattr(prefs, "fbx_path", "") or prof.get("fbx", ""))
    usd = bpy.path.abspath(getattr(prefs, "usd_path", "") or prof.get("usd", ""))
    if abc_path_override is not None:
        abc = bpy.path.abspath(abc_path_override)
    else:
        abc = bpy.path.abspath(getattr(prefs, "abc_path", "") or prof.get("abc", ""))
    obj = bpy.path.abspath(getattr(prefs, "obj_path", "") or prof.get("obj", ""))
    pname = (getattr(prefs, "active_profile_name", "") or "default").strip()

    for cfg in _config_dirs(prefs):
        if fbx:
            _write(os.path.join(cfg, "exchange_fbx_path.txt"), fbx + "\n")
        if usd:
            _write(os.path.join(cfg, "exchange_usd_path.txt"), usd + "\n")
        if abc:
            _write(os.path.join(cfg, "exchange_abc_path.txt"), abc + "\n")
        if obj:
            _write(os.path.join(cfg, "exchange_obj_path.txt"), obj + "\n")
        _write(os.path.join(cfg, "bridge_active_profile.txt"), pname + "\n")


def _on_path_change(self, context):
    try:
        _sync_to_houdini(self)
    except OSError as e:
        print(f"[BHP] Config sync failed: {e}")


def _has_shipped_export_hda(hda_dir: str, definition_id: str) -> bool:
    root = os.path.join(hda_dir, definition_id)
    return any(os.path.isfile(root + sfx) for sfx in (".hda", "_.hda", ".hdalc", "_.hdalc"))


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

class BHPHealth:
    """Computed once per draw call — not stored."""

    @staticmethod
    def check(prefs) -> list[tuple[str, bool, str]]:
        """Return list of (label, ok, detail)."""
        results = []

        repo = (getattr(prefs, "houdini_repo", "") or "").strip()
        repo_abs = bpy.path.abspath(repo) if repo else ""

        # Repo folder
        repo_ok = bool(repo_abs and os.path.isdir(repo_abs))
        results.append(("Houdini repo folder", repo_ok,
                         repo_abs if repo_ok else "Not set or not found"))

        # houdini.env
        env_path = os.path.join(
            hou_user_prefs_dir(prefs) or "", "houdini.env"
        ) if repo_ok else ""
        env_ok = bool(env_path and os.path.isfile(env_path) and "BHP_REPO" in _read(env_path))
        results.append(("houdini.env configured", env_ok,
                         env_path if env_ok else "Run Install Houdini Side"))

        # Exchange folder writable
        fbx = bpy.path.abspath(getattr(prefs, "fbx_path", "") or "")
        exchange_dir = os.path.dirname(fbx) if fbx else ""
        if exchange_dir:
            try:
                os.makedirs(exchange_dir, exist_ok=True)
                writable = os.access(exchange_dir, os.W_OK)
            except OSError:
                writable = False
        else:
            writable = False
        results.append(("Exchange folder writable", writable,
                         exchange_dir if writable else "FBX path not set or unwritable"))

        # Profiles file
        pfile = _profiles_path(prefs)
        p_ok = os.path.isfile(pfile)
        results.append(("bridge_profiles.json present", p_ok,
                         pfile if p_ok else "Sync profiles to create it"))

        # Shipped prebuilt export HDAs (no code generation at install)
        if repo_ok:
            hda_dir = os.path.join(repo_abs, "houdini", "hda")
            _ids = (
                "bhp_export_fbx",
                "bhp_export_abc",
                "bhp_export_usd",
                "bhp_export_obj",
            )
            n_found = 0
            if os.path.isdir(hda_dir):
                for nid in _ids:
                    if _has_shipped_export_hda(hda_dir, nid):
                        n_found += 1
            hda_ok = n_found == 4
            results.append(
                (
                    "Prebuilt export HDAs (4)",
                    hda_ok,
                    f"{n_found}/4 in houdini/hda" if n_found else "Add shipped .hda files",
                )
            )
        else:
            results.append(("Prebuilt export HDAs (4)", False, "Set repo folder first"))

        # Blender version
        bv = bpy.app.version
        bl_ok = bv >= (5, 1, 0)
        results.append(("Blender >= 5.1", bl_ok, f"{bv[0]}.{bv[1]}.{bv[2]}"))

        return results


def hou_user_prefs_dir(prefs) -> str:
    """Return Houdini user prefs dir. Explicit pref wins over auto-detect."""
    # Explicit override set by user in preferences
    custom = (getattr(prefs, "houdini_prefs_dir", "") or "").strip()
    if custom:
        p = bpy.path.abspath(custom)
        if os.path.isdir(p):
            return p

    # Auto-detect: pick the highest-version houdini* folder in Documents
    sys_docs = Path.home() / "Documents"
    candidates = sorted(sys_docs.glob("houdini*"), reverse=True)
    for name in candidates:
        if name.is_dir():
            return str(name)
    return ""


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

class BHP_OT_sync_paths(Operator):
    bl_idname = "bhp.sync_paths"
    bl_label = "Sync Paths to Houdini"
    bl_description = "Write exchange path files so Houdini picks up the current paths"

    def execute(self, context):
        prefs = context.preferences.addons[ADDON_NAME].preferences
        try:
            _sync_to_houdini(prefs)
            # Also update bridge_profiles.json
            data = _load_profiles(prefs)
            name = (getattr(prefs, "active_profile_name", "") or "default").strip()
            if name not in data.get("profiles", {}):
                data.setdefault("profiles", {})[name] = {}
            prof = data["profiles"][name]
            for key, attr in [("fbx", "fbx_path"), ("usd", "usd_path"),
                               ("abc", "abc_path"), ("obj", "obj_path")]:
                v = bpy.path.abspath(getattr(prefs, attr, "") or "")
                if v:
                    prof[key] = v
            data["active_profile"] = name
            _save_profiles(prefs, data)
            self.report({"INFO"}, "Paths synced to Houdini config.")
        except Exception as e:
            self.report({"ERROR"}, str(e))
        return {"FINISHED"}


class BHP_OT_install_houdini_side(Operator):
    bl_idname = "bhp.install_houdini_side"
    bl_label = "Install Houdini Side"
    bl_description = (
        "Patch houdini.env (BHP_REPO, OTL path, toolbar, PYTHONPATH). "
        "In Houdini, run bhp_install.py once to load the shelf and register shipped HDAs."
    )

    def execute(self, context):
        prefs = context.preferences.addons[ADDON_NAME].preferences
        repo = (getattr(prefs, "houdini_repo", "") or "").strip()
        if not repo:
            self.report({"ERROR"}, "Set the Houdini repo folder in preferences first.")
            return {"CANCELLED"}
        repo_abs = bpy.path.abspath(repo)

        errors = []

        # --- Locate Houdini user prefs dir ---
        houdini_prefs = hou_user_prefs_dir(prefs)
        custom_prefs = (getattr(prefs, "houdini_prefs_dir", "") or "").strip()
        if custom_prefs:
            houdini_prefs = bpy.path.abspath(custom_prefs)

        if not houdini_prefs or not os.path.isdir(houdini_prefs):
            errors.append(f"Could not find Houdini user prefs dir. Set it in preferences.")
        else:
            # --- Patch houdini.env ---
            env_path = os.path.join(houdini_prefs, "houdini.env")
            existing = _read(env_path)
            lines_to_add = []
            repo_fwd = repo_abs.replace("\\", "/")
            if "BHP_REPO" not in existing:
                lines_to_add.append(f"BHP_REPO = {repo_fwd}")
            if "HOUDINI_OTLSCAN_PATH" not in existing:
                lines_to_add.append(f"HOUDINI_OTLSCAN_PATH = {repo_fwd}/houdini/hda;&")
            if "HOUDINI_TOOLBAR_PATH" not in existing:
                lines_to_add.append(f"HOUDINI_TOOLBAR_PATH = {repo_fwd}/houdini/toolbar;&")
            if "PYTHONPATH" not in existing:
                lines_to_add.append(f"PYTHONPATH = {repo_fwd}/houdini/python;&")

            if lines_to_add:
                with open(env_path, "a", encoding="utf-8") as f:
                    f.write("\n# --- Blender Houdini Pipeline v3 ---\n")
                    for ln in lines_to_add:
                        f.write(ln + "\n")
                self.report({"INFO"}, f"houdini.env updated at {env_path}")
            else:
                self.report({"INFO"}, "houdini.env already configured.")

        if errors:
            self.report({"ERROR"}, " | ".join(errors))
            return {"CANCELLED"}

        return {"FINISHED"}


class BHP_OT_open_exchange_folder(Operator):
    bl_idname = "bhp.open_exchange_folder"
    bl_label = "Open Exchange Folder"
    bl_description = "Open the exchange folder in the system file browser"

    def execute(self, context):
        prefs = context.preferences.addons[ADDON_NAME].preferences
        fbx = bpy.path.abspath(getattr(prefs, "fbx_path", "") or "")
        folder = os.path.dirname(fbx) if fbx else _default_exchange_dir()
        os.makedirs(folder, exist_ok=True)
        if platform.system() == "Windows":
            os.startfile(folder)
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
        return {"FINISHED"}


class BHP_OT_set_exchange_folder(Operator):
    bl_idname = "bhp.set_exchange_folder"
    bl_label = "Set Exchange Folder"
    bl_description = "Pick one folder — sets FBX, ABC, USD, OBJ paths automatically"

    directory: StringProperty(subtype="DIR_PATH")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        prefs = context.preferences.addons[ADDON_NAME].preferences
        d = bpy.path.abspath(self.directory).rstrip("/\\")
        prefs.fbx_path = os.path.join(d, "model.fbx")
        prefs.usd_path = os.path.join(d, "model.usd")
        prefs.abc_path = os.path.join(d, "model.abc")
        prefs.obj_path = os.path.join(d, "model.obj")
        _sync_to_houdini(prefs)
        return {"FINISHED"}


def _get_view3d_context():
    """Return (area, region) for the first VIEW_3D window, or (None, None)."""
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                for region in area.regions:
                    if region.type == "WINDOW":
                        return window, area, region
    return None, None, None


def _import_with_replace(context, filepath: str, do_import):
    """Delete currently selected objects, then run do_import(filepath)."""
    # Try every available source for selected objects
    scene_objects = list(bpy.context.scene.objects)
    to_remove = [o for o in scene_objects if o.select_get()]

    print(f"[BHP] scene has {len(scene_objects)} objects")
    print(f"[BHP] to_remove: {[o.name for o in to_remove]}")
    print(f"[BHP] filepath:  {filepath}")

    # Exit edit/sculpt mode if needed
    active = bpy.context.active_object
    if active is not None and active.mode != "OBJECT":
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception as e:
            print(f"[BHP] mode_set failed: {e}")

    for o in to_remove:
        print(f"[BHP] removing: {o.name}")
        bpy.data.objects.remove(o, do_unlink=True)

    print(f"[BHP] calling do_import ...")
    window, area, region = _get_view3d_context()
    try:
        if window and area and region:
            with bpy.context.temp_override(window=window, area=area, region=region):
                result = do_import(filepath)
        else:
            result = do_import(filepath)
        print(f"[BHP] import result: {result}")
    except Exception as e:
        print(f"[BHP] import error: {e}")
        raise

    return len(to_remove)


def _fix_colorspace():
    """Correct colorspace tags that FBX import sometimes sets incorrectly."""
    cmi = getattr(bpy.types, "ColorManagedInput", None)
    if cmi is None or not hasattr(cmi, "colorspace_items"):
        return
    valid_cs = {item.identifier for item in cmi.colorspace_items}
    fallback = "Linear Rec.709 (sRGB)" if "Linear Rec.709 (sRGB)" in valid_cs else "Raw"
    for img in bpy.data.images:
        try:
            if img.colorspace_settings.name not in valid_cs:
                img.colorspace_settings.name = fallback
        except Exception:
            pass


def _houdini_is_running() -> bool:
    try:
        if platform.system() == "Windows":
            out = subprocess.check_output("tasklist", shell=True, text=True,
                                          encoding="utf-8", errors="replace")
            return any(x in out.lower() for x in
                       ("hindie.steam.exe", "houdini.exe", "houdinifx.exe"))
        subprocess.check_output(["pgrep", "-x", "houdini"], stderr=subprocess.DEVNULL)
        return True
    except (subprocess.CalledProcessError, OSError):
        return False


class BHP_OT_export(Operator):
    bl_idname = "bhp.export"
    bl_label = "Export to Houdini"
    bl_description = "Export to the exchange folder (selection if anything selected, else all)"

    format: EnumProperty(
        items=[
            ("FBX", "FBX", ""),
            ("ABC", "Alembic", ""),
            ("USD", "USD", ""),
            ("OBJ", "OBJ", ""),
        ],
        default="FBX",
    )
    launch_after: BoolProperty(default=False)

    def execute(self, context):
        prefs = context.preferences.addons[ADDON_NAME].preferences
        _sync_to_houdini(prefs)
        fmt = self.format
        # Use the active view layer only — bpy.data.objects can include objects
        # that still report select_get() True from other contexts, which makes
        # use_selection look "stuck" and exports the whole scene as FBX.
        vl = getattr(context, "view_layer", None)
        if vl is not None:
            use_sel = any(o.select_get() for o in vl.objects)
        else:
            use_sel = any(o.select_get() for o in bpy.data.objects)

        path_map = {
            "FBX": bpy.path.abspath(prefs.fbx_path or ""),
            "ABC": bpy.path.abspath(prefs.abc_path or ""),
            "USD": bpy.path.abspath(prefs.usd_path or ""),
            "OBJ": bpy.path.abspath(prefs.obj_path or ""),
        }
        out_path = path_map.get(fmt, "")
        if not out_path:
            self.report({"ERROR"}, f"No {fmt} path configured.")
            return {"CANCELLED"}

        os.makedirs(os.path.dirname(out_path), exist_ok=True)

        exported_path = out_path

        try:
            if fmt == "FBX":

                def _do_fbx(fp: str) -> None:
                    _fbx_export_exchange(fp, use_sel)

                _atomic_export(out_path, _do_fbx)
            elif fmt == "ABC":
                # Unique path every export — avoids Houdini showing cached geo from
                # reusing model.abc / mirror after overwrite (Alembic path cache).
                write_target, ex_dir, ex_stem = _abc_monotonic_export_path(prefs, out_path)
                bpy.ops.wm.alembic_export(
                    filepath=write_target,
                    selected=use_sel,
                    global_scale=1.0,
                )
                if not os.path.isfile(write_target):
                    raise RuntimeError("Alembic export did not create the output file.")
                try:
                    os.utime(write_target, None)
                except OSError:
                    pass
                _sync_to_houdini(prefs, abc_path_override=write_target)
                _prune_stale_abc_exchange(ex_dir, ex_stem)
                exported_path = write_target
            elif fmt == "USD":

                def _do_usd(fp: str) -> None:
                    bpy.ops.wm.usd_export(
                        filepath=fp,
                        selected_objects_only=use_sel,
                        export_animation=False,
                    )

                _atomic_export(out_path, _do_usd)
            elif fmt == "OBJ":

                def _do_obj(fp: str) -> None:
                    bpy.ops.wm.obj_export(
                        filepath=fp,
                        export_selected_objects=use_sel,
                        global_scale=1.0,
                        forward_axis="NEGATIVE_Z",
                        up_axis="Y",
                    )

                _atomic_export(out_path, _do_obj)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        self.report({"INFO"}, f"Exported {fmt}: {exported_path}")

        if self.launch_after and fmt == "FBX":
            exe = (getattr(prefs, "houdini_exe", "") or "").strip()
            if exe and os.path.isfile(exe) and not _houdini_is_running():
                try:
                    subprocess.Popen([exe], shell=False)
                    self.report({"INFO"}, "Launched Houdini.")
                except OSError as e:
                    self.report({"WARNING"}, f"Export OK but could not launch Houdini: {e}")

        return {"FINISHED"}


class BHP_OT_import(Operator):
    bl_idname = "bhp.import_from_houdini"
    bl_label = "Import from Houdini"
    bl_description = (
        "Import exchange file from Houdini. "
        "If objects are selected they will be replaced — deselect all to append instead"
    )

    format: EnumProperty(
        items=[
            ("FBX", "FBX", ""),
            ("ABC", "Alembic", ""),
            ("USD", "USD", ""),
            ("OBJ", "OBJ", ""),
        ],
        default="FBX",
    )

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        selected_names = [o.name for o in bpy.context.scene.objects if o.select_get()]
        msg = f"BHP import: fmt={self.format}, selected={selected_names}"
        print(f"[BHP] {msg}")
        self.report({"INFO"}, msg)   # visible in Blender's bottom status bar

        try:
            prefs = context.preferences.addons[ADDON_NAME].preferences
        except KeyError:
            self.report({"ERROR"}, f"Addon prefs not found: {ADDON_NAME}")
            return {"CANCELLED"}

        fmt = self.format

        path_map = {
            "FBX": bpy.path.abspath(prefs.fbx_path or ""),
            "ABC": bpy.path.abspath(prefs.abc_path or ""),
            "USD": bpy.path.abspath(prefs.usd_path or ""),
            "OBJ": bpy.path.abspath(prefs.obj_path or ""),
        }
        in_path = path_map.get(fmt, "")
        if not in_path:
            self.report({"ERROR"}, f"No {fmt} path configured in preferences.")
            return {"CANCELLED"}
        if not os.path.isfile(in_path):
            self.report({"ERROR"}, f"File not found: {in_path}")
            return {"CANCELLED"}

        try:
            if fmt == "FBX":
                replaced = _import_with_replace(
                    context, in_path,
                    _fbx_import_exchange,
                )
                _fix_colorspace()
            elif fmt == "ABC":
                replaced = _import_with_replace(
                    context, in_path,
                    lambda fp: bpy.ops.wm.alembic_import(filepath=fp, as_background_job=False)
                )
            elif fmt == "USD":
                replaced = _import_with_replace(
                    context, in_path,
                    lambda fp: (bpy.ops.wm.usd_import(filepath=fp)
                                if hasattr(bpy.ops.wm, "usd_import")
                                else bpy.ops.import_scene.usd(filepath=fp))
                )
            elif fmt == "OBJ":
                replaced = _import_with_replace(
                    context, in_path,
                    lambda fp: bpy.ops.wm.obj_import(
                        filepath=fp, global_scale=1.0,
                        forward_axis="NEGATIVE_Z", up_axis="Y"
                    )
                )
            else:
                replaced = 0
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        if replaced:
            self.report({"INFO"}, f"Replaced {replaced} object(s) with {fmt} from Houdini.")
        else:
            self.report({"INFO"}, f"Imported {fmt} from Houdini (appended).")
        return {"FINISHED"}


class BHP_OT_check_freshness(Operator):
    bl_idname = "bhp.check_freshness"
    bl_label = "Check Exchange vs .blend"
    bl_description = "Warn if the exchange FBX is older than the saved .blend (file timestamps)"

    def execute(self, context):
        prefs = context.preferences.addons[ADDON_NAME].preferences
        blend = bpy.data.filepath
        if not blend:
            self.report({"WARNING"}, "Save the .blend first — cannot compare file dates.")
            return {"FINISHED"}
        fbx = bpy.path.abspath(prefs.fbx_path or "")
        if not fbx or not os.path.isfile(fbx):
            self.report({"WARNING"}, f"Exchange FBX not found: {fbx}")
            return {"FINISHED"}
        try:
            bt = os.path.getmtime(blend)
            ft = os.path.getmtime(fbx)
        except OSError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if ft < bt:
            self.report({"WARNING"},
                        "Exchange FBX is older than .blend — re-export from Houdini if you expect new geometry.")
        else:
            self.report({"INFO"}, "Exchange FBX is up to date.")
        return {"FINISHED"}


class BHP_OT_apply_profile(Operator):
    bl_idname = "bhp.apply_profile"
    bl_label = "Apply"
    bl_description = "Load paths from bridge_profiles.json for the current profile name"

    def execute(self, context):
        prefs = context.preferences.addons[ADDON_NAME].preferences
        data = _load_profiles(prefs)
        name = (getattr(prefs, "active_profile_name", "") or "default").strip()
        prof = data.get("profiles", {}).get(name) or data.get("profiles", {}).get("default", {})
        if not prof:
            self.report({"ERROR"}, f"Profile '{name}' not found in bridge_profiles.json.")
            return {"CANCELLED"}
        if prof.get("fbx"): prefs.fbx_path = prof["fbx"]
        if prof.get("usd"): prefs.usd_path = prof["usd"]
        if prof.get("abc"): prefs.abc_path = prof["abc"]
        if prof.get("obj"): prefs.obj_path = prof["obj"]
        _sync_to_houdini(prefs)
        self.report({"INFO"}, f"Applied profile '{name}'.")
        return {"FINISHED"}


class BHP_OT_save_profile(Operator):
    bl_idname = "bhp.save_profile"
    bl_label = "Save"
    bl_description = "Write current paths into bridge_profiles.json for the current profile name"

    def execute(self, context):
        prefs = context.preferences.addons[ADDON_NAME].preferences
        data = _load_profiles(prefs)
        name = (getattr(prefs, "active_profile_name", "") or "default").strip()
        data.setdefault("profiles", {})[name] = {
            "fbx": bpy.path.abspath(prefs.fbx_path or ""),
            "usd": bpy.path.abspath(prefs.usd_path or ""),
            "abc": bpy.path.abspath(prefs.abc_path or ""),
            "obj": bpy.path.abspath(prefs.obj_path or ""),
        }
        data["active_profile"] = name
        _save_profiles(prefs, data)
        _sync_to_houdini(prefs)
        self.report({"INFO"}, f"Saved profile '{name}'.")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Add-on preferences
# ---------------------------------------------------------------------------

class BHPAddonPreferences(AddonPreferences):
    bl_idname = ADDON_NAME

    houdini_repo: StringProperty(
        name="BHP Repo Folder",
        description="Root folder of the Blender Houdini Pipeline install (contains houdini/, config/, etc.)",
        subtype="DIR_PATH",
        update=_on_path_change,
    )
    houdini_prefs_dir: StringProperty(
        name="Houdini User Prefs Dir",
        description="e.g. C:/Users/you/Documents/houdini21.0 — leave blank to auto-detect",
        subtype="DIR_PATH",
    )
    active_profile_name: StringProperty(
        name="Active Profile",
        default="default",
        update=_on_path_change,
    )
    fbx_path: StringProperty(
        name="FBX Path",
        subtype="FILE_PATH",
        update=_on_path_change,
    )
    usd_path: StringProperty(
        name="USD Path",
        subtype="FILE_PATH",
        update=_on_path_change,
    )
    abc_path: StringProperty(
        name="ABC Path",
        subtype="FILE_PATH",
        update=_on_path_change,
    )
    obj_path: StringProperty(
        name="OBJ Path",
        subtype="FILE_PATH",
        update=_on_path_change,
    )
    houdini_exe: StringProperty(
        name="Houdini Executable",
        description="Path to houdini.exe / hindie.steam.exe — used by Send To Houdini launch option",
        subtype="FILE_PATH",
    )
    launch_houdini_after_export: BoolProperty(
        name="Launch Houdini after export",
        default=False,
    )
    show_health: BoolProperty(name="Show Health Check", default=True)

    def draw(self, context):
        layout = self.layout
        layout.label(text="Blender Houdini Pipeline v3", icon="LINKED")

        box = layout.box()
        box.label(text="Setup", icon="PREFERENCES")
        box.prop(self, "houdini_repo")
        box.prop(self, "houdini_prefs_dir")
        box.operator("bhp.install_houdini_side", icon="IMPORT")

        box = layout.box()
        box.label(text="One-Click Exchange Folder", icon="FOLDER_REDIRECT")
        box.operator("bhp.set_exchange_folder", icon="FILEBROWSER")

        box = layout.box()
        box.label(text="Exchange Paths", icon="FILE_FOLDER")
        box.prop(self, "active_profile_name")
        box.prop(self, "fbx_path")
        box.prop(self, "abc_path")
        box.prop(self, "usd_path")
        box.prop(self, "obj_path")
        box.operator("bhp.sync_paths", icon="FILE_REFRESH")

        # Health check
        box = layout.box()
        row = box.row()
        row.prop(self, "show_health", icon="CHECKMARK", emboss=False)
        if self.show_health:
            checks = BHPHealth.check(self)
            for label, ok, detail in checks:
                row = box.row()
                row.label(text=("✓ " if ok else "✗ ") + label,
                          icon="CHECKMARK" if ok else "ERROR")
                if not ok:
                    sub = box.row()
                    sub.label(text=f"    {detail}", icon="BLANK1")


# ---------------------------------------------------------------------------
# Sidebar panel
# ---------------------------------------------------------------------------

class BHP_OT_debug(bpy.types.Operator):
    bl_idname = "bhp.debug"
    bl_label = "BHP Debug Test"
    def execute(self, context):
        print("[BHP] DEBUG BUTTON CLICKED — our panel IS active")
        self.report({"INFO"}, "BHP debug OK — check system console")
        return {"FINISHED"}


class BHP_PT_sidebar(Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BHP v3"
    bl_label = "Blender ↔ Houdini (BHP v3)"

    def draw(self, context):
        layout = self.layout
        prefs = context.preferences.addons[ADDON_NAME].preferences

        # Proof-of-life button — remove once confirmed working
        layout.operator("bhp.debug", text="▶ BHP v3 — click to test", icon="CHECKMARK")
        layout.separator()

        # --- Profile row ---
        row = layout.row(align=True)
        row.prop(prefs, "active_profile_name", text="")
        row.operator("bhp.apply_profile", text="Apply")
        row.operator("bhp.save_profile", text="Save")

        layout.separator()

        # --- Export: Blender → Houdini ---
        box = layout.box()
        box.label(text="Send to Houdini", icon="EXPORT")
        col = box.column(align=True)
        for fmt in ["FBX", "ABC", "USD", "OBJ"]:
            op = col.operator("bhp.export", text=f"Export {fmt}")
            op.format = fmt
            op.launch_after = False
        # Send To Houdini (export FBX + optional launch)
        op = box.operator("bhp.export", text="Send To Houdini", icon="PLAY")
        op.format = "FBX"
        op.launch_after = prefs.launch_houdini_after_export

        layout.separator()

        # --- Import: Houdini → Blender ---
        box = layout.box()
        box.label(text="Receive from Houdini", icon="IMPORT")
        box.label(text="Select objects to replace, or deselect to append.", icon="INFO")
        col = box.column(align=True)
        # Always show FBX and OBJ; show ABC/USD only when paths are configured
        for fmt in ["FBX", "OBJ"]:
            op = col.operator("bhp.import_from_houdini", text=f"Import {fmt} from Houdini")
            op.format = fmt
        if (prefs.usd_path or "").strip():
            op = col.operator("bhp.import_from_houdini", text="Import USD from Houdini")
            op.format = "USD"
        if (prefs.abc_path or "").strip():
            op = col.operator("bhp.import_from_houdini", text="Import ABC from Houdini")
            op.format = "ABC"

        layout.separator()

        # --- Utilities ---
        row = layout.row(align=True)
        row.operator("bhp.set_exchange_folder", icon="FILEBROWSER", text="Set Folder")
        row.operator("bhp.open_exchange_folder", icon="FOLDER_REDIRECT", text="Open")
        layout.operator("bhp.sync_paths", icon="FILE_REFRESH", text="Sync Paths to Houdini")
        layout.operator("bhp.check_freshness", icon="TIME", text="Check exchange vs .blend")

        # --- Mini health indicator ---
        layout.separator()
        checks = BHPHealth.check(prefs)
        ok_count = sum(1 for _, ok, _ in checks if ok)
        total = len(checks)
        row = layout.row()
        row.label(
            text=f"Status: {ok_count}/{total} OK",
            icon="CHECKMARK" if ok_count == total else "ERROR"
        )


# ---------------------------------------------------------------------------
# Register / unregister
# ---------------------------------------------------------------------------

_CLASSES = [
    BHPAddonPreferences,
    BHP_OT_debug,
    BHP_OT_sync_paths,
    BHP_OT_install_houdini_side,
    BHP_OT_open_exchange_folder,
    BHP_OT_set_exchange_folder,
    BHP_OT_export,
    BHP_OT_import,
    BHP_OT_check_freshness,
    BHP_OT_apply_profile,
    BHP_OT_save_profile,
    BHP_PT_sidebar,
]


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
