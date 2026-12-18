# Blender Houdini Pipeline (BHP)

Move geometry between **Blender** and **Houdini** in one click: FBX, Alembic, USD or OBJ, both directions, with no manual ROP setup, no leftover temp nodes and no scale surprises.

**v3 · Blender 5.1+ · Houdini 21+ (Indie, Core, FX, Apprentice) · Apache-2.0**

- **Blender side:** a sidebar panel (`View3D › N › BHP v3`) with export buttons, named profiles, one-click exchange-folder setup and a live health check (green/red for every connection point).
- **Houdini side:** a shelf plus wirable SOP export HDAs (`BHP Export FBX / ABC / USD / OBJ`) that expose their settings as node parameters.
- **Formats:** FBX (default, explicit unit conversion), Alembic, USD, OBJ (works in Apprentice).

## Install (4 steps)

1. In Blender: **Edit › Preferences › Add-ons › Install from Disk** and pick `src/bhp_addon.py`.
2. In the add-on preferences, set **BHP Repo Folder** to this repository folder.
3. Click **Install Houdini Side**. It adds `BHP_REPO`, `HOUDINI_OTLSCAN_PATH` and `HOUDINI_TOOLBAR_PATH` to your `houdini.env` (only the lines that are missing).
4. Restart Houdini, then run `houdini/python/bhp_install.py` once in Houdini's Python Shell. It loads the BHP shelf and registers the export HDAs.

Full guide and troubleshooting: [`docs/INSTALL.md`](docs/INSTALL.md). Editing the HDAs: [`docs/HDA_AUTHORING.md`](docs/HDA_AUTHORING.md).

## Workflow

```
Blender                               Houdini
  │  Export (N panel)                    │
  │─────────────────────────────────►    │  Import shelf tool → /obj/geo1/bhp_import_*
  │        <exchange folder>/model.*     │
  │    ◄─────────────────────────────────│  Export shelf tool or BHP Export HDA
  │  Reload (N panel)                    │
```

Both sides read the same exchange paths, resolved in this order: environment overrides → `config/bridge_profiles.json` (active profile) → the small path files the add-on writes in `config/`. Copy `config/bridge_profiles.example.json` to `config/bridge_profiles.json` to start with named profiles, or just use the **Set Exchange Folder** button.

## Repository layout

```
src/bhp_addon.py              Blender add-on (install this file)
houdini/python/bhp_paths.py   path resolution shared by the shelf and HDAs
houdini/python/bhp_export.py  export / import logic on the Houdini side
houdini/python/bhp_install.py houdini.env patch + shelf load + HDA registration
houdini/toolbar/bhp.shelf     Houdini shelf
houdini/hda/*.hda             SOP export HDAs (FBX, ABC, USD, OBJ)
config/                       example profiles; your own profile files stay local (git-ignored)
icons/  docs/  CHANGELOG.md
```

## Status

Developed and used on Windows with Blender 5.1 and Houdini 21. macOS and Linux paths are handled in code but untested. Issues and pull requests welcome.

## Credits and licence

BHP began as a fork of [Limbicnation/blender2houdini-exporter](https://github.com/Limbicnation/blender2houdini-exporter) (Apache-2.0), which credits Simon Houdini's method. v2 and v3 were rewritten around profiles, the one-click installer, health checks and the export HDAs. See [`NOTICE`](NOTICE) and [`LICENSE`](LICENSE) (Apache License 2.0).

Maintained by Mansur Arévalo, computational designer, Bogotá.
