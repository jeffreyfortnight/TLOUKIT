# Checkbox + geometry fix report (2026-10-13)

Machine: Windows 11 x64, Python 3.12.10, PySide6 6.11.0, Blender 5.2.2 LTS.
Game at `C:\Games\The Last of Us - Part II Remastered`, mod container
`ellie_nude_vanilla.psarc` (SHA-256 `e83dcb87…`, unchanged throughout).

## 1. Checkbox freeze — cause and fix

Old hot path per checkbox: `on_item_changed()` → `_refresh_export_button()`
→ `_pak_selected()` → `_collect()`, which expanded whole-archive selections by
reading TOCs and building full entry lists, plus `_remember_checks()` walking
every visible leaf on autosave. One leaf click on an 8004-entry PSARC did
whole-archive work on the UI thread; rapid clicks compounded the stall.

Fix (`app/selection_index.py`, `app/ui_main.py`):
- One cached `ArchiveSelectionIndex` per expanded archive (TOC paths, directory
  totals, selection counters). Lazy-built from the full cached TOC, never from
  sparse search matches.
- Leaf toggle: one path + ancestors. Folder toggle: subtree paths only, visible
  descendants synced. Root toggle: visible sync from O(1) counters.
- Whole-archive stays compact (root + `excluded`); persisted as `unchecked`
  (cap raised to 100000 entries). Materialization happens only in `_collect()`
  at real export/extract time.
- `_refresh_export_button()` uses incremental PAK counters + root sets; no
  `_collect()` / `_pak_selected()` / `_all_names()` / archive reads. A fallback
  rebuilds the allowed-set from scan lists only when they were injected without
  a scan (found by integration testing; keeps O(1) fast path otherwise).
- `_populate()` uses the real `_selection_index()`; root checkboxes re-sync
  after expand so a restored whole+exclusion selection shows Partial.
- Autosave (`_remember_checks`) is a no-op; state is maintained incrementally.

## 2. Geometry validation — what screenshot 20 shows

Four separately imported LOD0 GLBs (`joel-backpack`, `joel-body`,
`joel-hair-cloth`, `joel-head`) with one armature each. Hands/shoes appear
detached because only 4 of the full character's components were imported (no
pants/legs) and each part carries its own armature copy — not proof of corrupt
vertex data.

Independent check on this PC: the exact 4 LOD0 GLBs from real job
`sp-common--1791772351-9f8782` import with real meshes (3/4/10/12),
non-zero vertices, 893-bone rigs. Provenance-keyed position comparison
(`app/resources/glb_position_validation.py`, tolerance 5e-5):
- 25/27 submeshes exact (max error ~7e-07).
- `joel-head.pak` submeshes 9/10 flagged, root-caused (see §3), not masked.

## 3. joel-head submeshes 9/10 — exact root cause (proven, not guessed)

- GLB stores 8444 / 3195 POSITION verts; triangle index buffers reference only
  8137 / 2886 unique verts. The source index data contains one out-of-range
  index plus unreferenced verts (faithfully preserved game bytes).
- Blender compacts unreferenced verts and drops the invalid reference on import
  (8137 / 2886 — exact match with the referenced sets).
- Nearest-vertex analysis of all 8137 + 2886 imported verts against the GLB
  sets: maximum error **4.8e-07** — geometry is correct.
- Depsgraph-evaluated comparison shows 0.02–0.08 shifts only on these two
  submeshes, weighted to head/neck/shoulder-helper bones: residual error of
  Blender's guessed bind pose, not corrupt weights (all other submeshes using
  the same pipeline evaluate to ~5e-07).
- The strict checker therefore reports `vertex count mismatch` for exactly
  `(joel-head.pak, 9)` and `(joel-head.pak, 10)` — honest and precise. Blender
  job status Failed is correct for these exports; the dialog lists the exact
  submesh rows instead of a vague failure.

## 4. Bugs fixed in the patch during integration (all reproduced here first)

1. Export completion dialog crashed with `NameError: json` (missing import).
2. `blender_import_smoke.py` crashed with `ReferenceError` when removing the
   Icosphere residue (attribute access on a removed RNA object); partitioned
   live objects instead.
3. `export_blend_scene.py` failed with `ModuleNotFoundError:
   glb_position_validation` inside Blender (no sys.path bootstrap); insert the
   script's own directory (works in source and frozen layouts).
4. Export gating silently disabled when scan lists bypass `scan_finished`;
   fallback keeps the O(1) path.
5. Restored whole+exclusion selections showed a wrong root state until the next
   click; root re-syncs after expand.

## 5. Full Joel assembly + `.blend` (this PC, real Blender)

- Staged `joel-body/pants/head/jacket-nocloth/hair-cloth` + `joel-skel` from
  `sp-common.psarc`; export built `models/Joel_Default_LOD0.glb` (29 meshes,
  104614 verts) plus 21 part LOD GLBs; result Success.
- Assembly reimport: 29 meshes, 2 armatures (893 + 214 cloth rig), 103998 verts
  (104614 − 616 compaction, exactly the head 9/10 delta); 27/29 submeshes exact,
  9/10 flagged with rows (§3).
- `.blend` flow for `joel-body`: material export ok=4, `export_blend` Partial
  (2 images skipped, honest), geometry report PASS 4/4 LODs, `scene.blend`
  published atomically; reopened in Blender: 13 tagged meshes, 35710 verts,
  4×893 armatures, 24 images.
