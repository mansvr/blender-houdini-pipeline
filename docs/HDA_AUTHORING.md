# Authoring ship-ready export HDAs (BHP v3)

Customer onboarding is smooth when **`houdini/hda/` already contains finished libraries**. `bhp_install.py` only registers what is on disk — it does not build your parameter layout or promotions.

---

## 1. What “automatic install” means

- **Blender** writes `houdini.env` and paths; **Houdini** runs `bhp_install.py` once (or relies on OTL scan after restart).
- **You** (pipeline author) maintain the four **`.hda` / `.hdalc`** files in the repo with the UI you want.
- **Do not** run `build_hdas()` on release trees after you hand-author HDAs — it **replaces** the whole definition and wipes custom promotions and internals.

---

## 2. Contract: names on the HDA shell

The **Export Now** button runs embedded Python that reads parameters on **the asset node** by **internal name** (what appears in Type Properties → Parameter, not only the label).

| Library file (basename) | Required parameter **names** on the asset |
|---------------------------|-------------------------------------------|
| `bhp_export_fbx` | `output_path` (string), `export_scale` (float), `do_export` (button) |
| `bhp_export_abc` | `output_path`, `do_export` |
| `bhp_export_usd` | `output_path`, `do_export` |
| `bhp_export_obj` | `output_path`, `do_export` |

If you promote an internal parm, the **promoted entry’s name on the asset** must still be **`output_path`**, not `filename`, `geo_path`, etc. Otherwise you get missing overrides and confusing errors. For FBX, the float must be named **`export_scale`**, not `scale`, unless you add a **spare** `export_scale` driven by an expression from your internal `scale`.

The button’s internal name should be **`do_export`** so it matches definitions generated from `bhp_install.py`; if you rename it, update the callback to match or paste a callback that does not rely on that name.

---

## 3. Why you saw `Bad parameter reference: ../scale` / `../geo_path`

Promotions and channel references are paths to **child operators**. They break when:

- The subnet no longer has that node or parm name, or  
- The `.hda` was **regenerated** by `build_hdas()` (minimal network: only `upstream_merge` + `out`), so old paths like `../scale` or `../geo_path` no longer exist.

**Fix:** Edit the definition, fix or re-create promotions so references point at **real** internal parms, or keep **`output_path` / `export_scale`** on the root and link them with expressions to whatever lives inside.

---

## 4. Recommended “golden asset” workflow

1. **Dev only:** Generate minimal HDAs once with `build_hdas(r"C:/tools/blender-houdini-pipeline")` **or** start from the minimal files already in the repo.  
2. **Houdini:** Tab-place each export HDA inside a geo network → **Allow editing of contents** → **Type properties**.  
3. Edit the **internal** network as needed (keep a sensible display/cook path to the output).  
4. **Parameter interface:** Ensure root parms named exactly **`output_path`**, **`export_scale`** (FBX only), and **`do_export`**, with promotions wired so those names are the ones the callback reads.  
5. **Button → Callback:** Use the same Python as a freshly built minimal HDA, or copy from `_make_callback()` in `houdini/python/bhp_install.py` (it builds the string passed into the button’s script).  
6. **Save** the definition to disk:  
   `houdini/hda/bhp_export_fbx.hda` (and ABC / USD / OBJ).  
7. **Commit** those files. Treat them as **source of truth**. Never run `build_hdas()` on top of them unless you intend to reset to minimal.

---

## 5. Internal operator name (`bhp_export_fbx_`, etc.)

Houdini may register the type with a **trailing underscore** (`bhp_export_fbx_`). That is normal. Install still uses the **files** under `houdini/hda/` with the expected basenames.

---

## 6. Shelf vs HDA

Shelf **Export FBX / …** tools call `bhp_export` directly. The HDAs are for **in-network** export with your promoted UI; both share the same path files and env when configured correctly.
