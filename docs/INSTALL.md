# Blender Houdini Pipeline — Installation Guide
**v3.0.0 · Blender 5.1+ · Houdini 21+ (Indie, Core, FX, Apprentice\*)**

---

## What you need
- Blender **5.1** or newer
- Houdini **21** or newer (any edition — see format limits below)
- A shared folder both apps can write to (e.g. `Documents/BlenderHoudiniExchange/`)
- The complete **`v3`** package including **`houdini/hda/`** (four shipped export libraries — see Step 4 for valid `.hda` / `.hdalc` naming)

---

## Step 1 — Install the Blender add-on

1. In Blender: **Edit → Preferences → Add-ons → Install…**
2. Pick `bhp_addon.py` from this package.
3. Enable the add-on (checkbox on).
4. Open the **N panel** in any 3D Viewport → **BHP v3** tab — you'll see the bridge panel.

---

## Step 2 — Tell the add-on where BHP lives

In **Preferences → Add-ons → Blender Houdini Pipeline**:

| Field | What to enter |
|---|---|
| **BHP Repo Folder** | Full path to this repository folder, e.g. `C:/tools/blender-houdini-pipeline` |
| **Houdini User Prefs Dir** | e.g. `C:/Users/you/Documents/houdini21.0` — leave blank to auto-detect |

---

## Step 3 — One-click Houdini-side env patch

Click **Install Houdini Side** in the add-on preferences.

This appends lines to your `houdini.env`:

```
BHP_REPO = C:/tools/blender-houdini-pipeline
HOUDINI_OTLSCAN_PATH = .../blender-houdini-pipeline/houdini/hda;&
HOUDINI_TOOLBAR_PATH = .../blender-houdini-pipeline/houdini/toolbar;&
PYTHONPATH = .../blender-houdini-pipeline/houdini/python;&
```

> **Restart Houdini** after this step so the environment picks up the changes.

---

## Step 4 — Finish setup in Houdini (once)

After restarting Houdini, open **Windows → Python Shell** and run (use your real path):

```python
exec(open(r"C:/tools/blender-houdini-pipeline/houdini/python/bhp_install.py").read())
```

This:

- Confirms or patches `houdini.env` if needed
- **Registers the shipped export HDAs** from `houdini/hda/` for this session (`hou.hda.installFile` on each library)
- Loads the **BHP** shelf from `houdini/toolbar/bhp.shelf`

Each export library must be on disk as **`bhp_export_<fmt>.hda`** (canonical) or **`bhp_export_<fmt>_.hda`** (same name with an extra `_` before `.hda` — Houdini sometimes saves that way). The same two basename patterns with **`.hdalc`** are also accepted. Ship these with the product; do not omit `houdini/hda`.

A completion dialog summarizes what ran. If any HDA is missing, you will see a warning — restore the full `houdini/hda` directory from the package.

To ship HDAs with **custom promotions** and still have onboarding work automatically, author and save the finished `.hda` files into `houdini/hda/` (see **[`HDA_AUTHORING.md`](HDA_AUTHORING.md)**). Customers only run this installer; they do not run `build_hdas()`.

> **Houdini Apprentice:** FBX / Alembic / USD **export from Houdini** is license-limited; use **OBJ** for Houdini → exchange. Blender → Houdini shelf imports still work for the formats your workflow uses.

---

## Step 5 — Set your exchange folder

In the Blender sidebar (N → **BHP v3**), click **Set Exchange Folder** and pick a folder.  
This auto-fills all four export paths (`model.fbx`, `.abc`, `.usd`, `.obj`).

Click **Sync Paths** once — the config files Houdini reads are now written.

---

## Step 6 — Verify with Health Check

In Preferences → Blender Houdini Pipeline, expand **Show Health Check**.  
All rows should show ✓. Fix any red rows using the hint text shown.

---

## Daily workflow

**Blender → Houdini:**
1. In Blender N panel → click **Export FBX** (or ABC/USD/OBJ)
2. In Houdini → **Import FBX** shelf tool, or use a **BHP Export …** HDA inside a geo network

**Houdini → Blender (round-trip):**
1. Export from Houdini using the shelf or HDA
2. In Blender → **Import … from Houdini** in the BHP panel (or File → Import for FBX)

---

## Format support by Houdini edition

| Format | Core / FX | Indie | Apprentice |
|--------|-----------|-------|--------------|
| FBX    | ✓         | ✓     | ✗ (locked) |
| Alembic| ✓         | ✓     | ✗ (locked) |
| USD    | ✓         | ✓     | ✗ (locked) |
| OBJ    | ✓         | ✓     | ✓          |

---

## Troubleshooting

**Nothing happens when I click a shelf tool:**  
Open **Windows → Python Shell** in Houdini. Error messages print there.

**"BHP_REPO not set" error:**  
`houdini.env` was not patched or Houdini was not restarted. Check `Documents/houdiniXX.X/houdini.env`.

**HDAs don't appear in Tab menu:**  
The export HDAs are **SOP** operators. They only show up when you are **inside a Geometry network** (in `/obj`, double-click a **geo** object so the network editor shows SOPs like `file` / `box`), then press **Tab** and type **`bhp_export`** or the exact **operator** name (e.g. `bhp_export_fbx` or `bhp_export_fbx_` if Houdini added a trailing underscore). They **will not** appear if your network editor is still at the **OBJ** level. Confirm `HOUDINI_OTLSCAN_PATH` includes `houdini/hda` and use **Windows → Asset Manager** if you need to verify loaded libraries.

**Scale looks wrong in Houdini:**  
Adjust export/import settings in Blender and the BHP Export FBX HDA parameters as needed for your unit setup.
