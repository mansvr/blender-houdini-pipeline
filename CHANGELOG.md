# Blender Houdini Pipeline — Changelog

All notable changes are documented here. This project uses [Semantic Versioning](https://semver.org/).

---

## [3.0.0-public] — 2026-12-18

### Changed
- First public release on GitHub. Local machine paths removed from docs and examples; the repository folder replaces the old `v3/` folder name. No behaviour change.

---

## [3.0.0] — 2026-03-21

### Added
- **v3 line**: targets **Blender 5.1** and **Houdini 21**. v2 was validated on Blender 4.1 / Houdini 20.5.

### Changed
- **`bl_info`**: version **3.0.0**, Blender minimum **5.1**; sidebar tab and prefs strings show **BHP v3**.
- **Docs**: README and INSTALL target **Blender 5.1+ / Houdini 21+**; Houdini installer banner and `houdini.env` marker comment use **v3**.

---

## [2.0.0] — 2026-03-21

### Added
- **One-click installer**: "Install Houdini Side" button in Blender preferences writes `houdini.env` automatically — no manual editing required.
- **One-click exchange folder**: "Set Exchange Folder" sets all four format paths at once from a single directory pick.
- **Health check panel**: Live ✓/✗ status for repo folder, `houdini.env`, exchange dir writability, profiles file, prebuilt HDAs (4), and Blender version.
- **OBJ export**: Full support for all Houdini editions including Apprentice (uses geometry ROP or Python fallback).
- **`bhp_install.py`**: Patches `houdini.env`, loads the BHP shelf, and registers the **shipped** export HDA libraries from `houdini/hda/` (run once from the Houdini Python Shell after restart).
- **Shipped export HDAs**: `bhp_export_fbx`, `bhp_export_abc`, `bhp_export_usd`, `bhp_export_obj` as **`.hda`** libraries under `houdini/hda/` in the product tree.
- **`BHP_REPO` env var**: Replaces `BLENDER_HOUDINI_REPO` as the primary env var. Old var still accepted for backwards compatibility.
- **`BHP_EXPORT_SOP` / `BHP_GEO_OBJ`**: Cleaner env var names replacing `EXCHANGE_EXPORT_SOP` / `EXCHANGE_GEO_OBJ`. Old names still work.
- **Format-specific override envs**: `BHP_OVERRIDE_FBX/ABC/USD/OBJ` (alias for old `EXCHANGE_OVERRIDE_*`).
- **New SVG icons**: Import (blue arrow down), export (orange arrow up), reload (green cycle), bridge (Blender+Houdini logos connected).
- **Version guard**: Blender 4.0+ requirement enforced in `bl_info` (v2 tree); health check shows Blender version status.

### Changed
- **Module names**: All Houdini Python modules renamed `bhp_*.py` (`bhp_paths.py`, `bhp_export.py`, `bhp_install.py`) for clarity.
- **Shelf**: Renamed to `bhp.shelf`, tools renamed `bhp_*`. Uses `$BHP_REPO` for icon paths.
- **HDA names**: `bhp_export_fbx`, `bhp_export_abc`, `bhp_export_usd`, `bhp_export_obj`.
- **Customer install**: The Houdini installer **does not generate** HDAs; it only registers the libraries that ship in `houdini/hda/`.
- **FBX scale**: Defaults tuned for Blender ↔ Houdini unit exchange (Filmbox / import settings).
- **USD export**: Fully temporary node — no persistent `usdexport` SOP left in the network.
- **FBX import node**: Renamed to `bhp_import_fbx` (was `exchange_bridge_import`).

### Fixed
- FBX export scale not applying when display flag swap was used.
- USD export leaving a permanent `exchange_bridge_usdexport` node in the network.
- Shelf tool icons using hardcoded absolute paths — now use `$BHP_REPO`.
- `SyntaxError` from non-ASCII characters in HDA callback strings.
- Various Houdini/Blender version differences (operator kwargs, ROP locations, path handling).

---

## [1.x] — Legacy (blender2houdini-exporter)

v1 was a fork of [Limbicnation/blender2houdini-exporter](https://github.com/Limbicnation/blender2houdini-exporter) (Apache-2.0); v2 rewrote it around profiles, a one-click installer and SOP export HDAs.
