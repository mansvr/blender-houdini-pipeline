"""
bhp_paths.py  —  Blender Houdini Pipeline v3
Resolves exchange file paths from: env overrides → bridge_profiles.json → legacy .txt files.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _repo() -> str:
    v = _env("BHP_REPO")
    if not v:
        v = _env("BLENDER_HOUDINI_REPO")
    return v


def _config_dir() -> str:
    repo = _repo()
    if repo:
        return os.path.join(repo, "config")
    return ""


def _read_txt(name: str) -> str:
    cfg = _config_dir()
    if not cfg:
        return ""
    p = os.path.join(cfg, name)
    try:
        return Path(p).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _read_exchange_sidecar(name: str) -> str:
    """
    Read a Blender-synced sidecar (e.g. exchange_abc_path.txt). If
    BHP_EXCHANGE_TXT_DIR is set, also check that folder and return the path
    from whichever file was modified most recently (fixes repo vs. alternate
    config dirs getting out of sync).
    """
    candidates: list[tuple[float, str]] = []
    cfg = _config_dir()
    if cfg:
        p = os.path.join(cfg, name)
        try:
            m = os.path.getmtime(p)
            s = Path(p).read_text(encoding="utf-8").strip()
            if s:
                candidates.append((m, s))
        except OSError:
            pass
    extra = _env("BHP_EXCHANGE_TXT_DIR")
    if extra:
        p = os.path.join(extra, name)
        try:
            m = os.path.getmtime(p)
            s = Path(p).read_text(encoding="utf-8").strip()
            if s:
                candidates.append((m, s))
        except OSError:
            pass
    if not candidates:
        return ""
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1]


# ---------------------------------------------------------------------------
# Profile resolution
# ---------------------------------------------------------------------------

def _active_profile_name() -> str:
    v = _env("BRIDGE_PROFILE")
    if v:
        return v
    txt = _read_txt("bridge_active_profile.txt")
    return txt or "default"


def _load_profiles() -> dict:
    cfg = _config_dir()
    if not cfg:
        return {}
    p = os.path.join(cfg, "bridge_profiles.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def active_profile() -> dict:
    """Return the active profile dict, e.g. {"fbx": "...", "usd": "...", ...}."""
    data = _load_profiles()
    name = _active_profile_name()
    profiles = data.get("profiles", {})
    return profiles.get(name) or profiles.get("default") or {}


# ---------------------------------------------------------------------------
# Public path accessors
# ---------------------------------------------------------------------------

def fbx_path() -> str:
    v = _env("BHP_OVERRIDE_FBX") or _env("EXCHANGE_OVERRIDE_FBX")
    if v:
        return v
    p = active_profile().get("fbx", "")
    if p:
        return p
    return _read_txt("exchange_fbx_path.txt")


def abc_path() -> str:
    v = _env("BHP_OVERRIDE_ABC") or _env("EXCHANGE_OVERRIDE_ABC")
    if v:
        return v
    # Blender sync writes this on every ABC export (ping-pong between two files).
    # Prefer it over bridge_profiles.json so Houdini always reads the latest slot.
    txt = _read_exchange_sidecar("exchange_abc_path.txt")
    if txt:
        return txt
    p = active_profile().get("abc", "")
    if p:
        return p
    return ""


def usd_path() -> str:
    v = _env("BHP_OVERRIDE_USD") or _env("EXCHANGE_OVERRIDE_USD")
    if v:
        return v
    p = active_profile().get("usd", "")
    if p:
        return p
    return _read_txt("exchange_usd_path.txt")


def obj_path() -> str:
    v = _env("BHP_OVERRIDE_OBJ")
    if v:
        return v
    return active_profile().get("obj", "")


def require(path: str, label: str) -> str:
    if not path:
        raise RuntimeError(
            f"No exchange path configured for {label}.\n"
            "Set it in the Blender add-on preferences or bridge_profiles.json."
        )
    return path
