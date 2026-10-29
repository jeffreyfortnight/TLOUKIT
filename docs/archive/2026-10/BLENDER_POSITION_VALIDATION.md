# Blender position validation (2026-10-13, Blender 5.2.2 LTS)

## Method

`tests/blender_import_smoke.py` imports each GLB with ASTRA reference settings
(`guess_original_bind_pose=True`, `bone_heuristic='BLENDER'`,
`import_shading='NORMALS'`, `merge_vertices=False`, applied only when the build
exposes them) and runs `app/resources/glb_position_validation.py`:
provenance-keyed `(source_pak, source_submesh)` POSITION accessors (with the
ASTRA Y-up→Z-up conversion) vs depsgraph-evaluated Blender world vertices,
tolerance 5e-5. Residue removal is restricted to untagged 42-vertex objects
named `icosphere*` (crash on removed RNA fixed during integration).

## Results on this PC

Screenshot-20 set (real job `sp-common--1791772351-9f8782`, LOD0):
`joel-backpack` 3/16098, `joel-body` 4/18805, `joel-hair-cloth` 10/34133,
`joel-head` 12/32986 — all import with real meshes, UV layers (8/10/27/26),
893-group weights (214-bone cloth rig for hair-cloth). 25/27 submeshes exact
(max ~7e-07). `joel-head` 9/10 report `vertex count mismatch` (8444→8137,
3195→2886): Blender compacts unreferenced verts and drops one out-of-range
source index; nearest-vertex proof shows all kept verts within 4.8e-07, and the
evaluated shift (0.02–0.08) is localized to head/neck-helper bones (guessed
bind-pose residuals). See CHECKBOX_GEOMETRY_FIX_REPORT §3.

Full assembly `models/Joel_Default_LOD0.glb` (29 meshes, 104614 verts, 2 rigs):
reimport 29 meshes / 103998 verts (delta exactly the 616 compacted), 27/29
submeshes exact; same 2 honest flags.

`.blend` for `joel-body`: geometry PASS 4/4 LODs; scene published (Partial, 2
images skipped); reopened: 13 source-tagged meshes, 35710 verts, 4×893
armatures, 24 images.

## Policy

`geometry_position_ok` requires exact counts AND evaluated match; a count
mismatch from Blender-side compaction is reported per submesh, never hidden
behind nonzero totals. Blender job status Failed on such rows is correct and
shown with the exact `(pak, submesh)` rows in the completion dialog.
Zero-image scenes are Failed + unpublished (previous scene retained).
