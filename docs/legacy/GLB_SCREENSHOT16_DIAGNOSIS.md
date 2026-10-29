# Investigation note: Blender screenshot 16 and mod GLB export

## What the screenshot proves (and does not prove)

Screenshot `16.png` shows the Blender Outliner containing six armature objects and a `glTF_not_exported` collection with Icosphere objects. The exact six `.glb` files selected in that screenshot, their `validation.json`, and their corresponding `export_manifest.json` were **not included as raw output files** in the supplied source-patch archive. Therefore the screenshot alone cannot establish whether those specific GLBs contain real mesh primitives or whether Blender imported the exact current job output.

## Independent reproduction performed here

I extracted `TLOUKIT_Data/Mods/Source/ellie_nude_vanilla.psarc` from the supplied `TLOUKIT_WINDOWS_PORTABLE.zip` and verified its SHA-256:

`e83dcb87b7d70be5ffa5365bb5f50a2378856274f6b0a053b797a385a8a58f03`

Using the vendored PSARC reader, I enumerated and extracted the PAK records to a temporary directory. The PSARC had 25 manifested paths, including 14 PAK files. I staged the previously supplied reference `ellie-skel.pak` (SHA-256 `a63bb6b056633b8bb713b93f1e05d77569aabad0b4ebdd74127282a8acae7340`) beside the PAKs, then ran the current `app/glb_export.py` exporter over the full staged set.

Result:

- 25 GLBs written: 24 mesh GLBs (6 supported PAKs × LOD 0–3) plus one skeleton sidecar.
- 8 PAKs skipped with explicit `Unsupported` reasons; details are in `docs/MODS_PSRAC_SUPPORT_REPORT.md`.
- 25/25 GLBs passed the app's structural validator with manifest-matched primitive, vertex, and triangle counts.
- 25/25 files passed the locally bundled Khronos glTF Validator with 0 errors and 0 warnings.
- Blender itself was not installed in this execution environment, so no Blender import result is claimed here.

This confirms that the current converter source can produce GLB files with non-zero mesh primitives from the six supported PAKs when a compatible skeleton is staged. It does **not** prove that the exact files shown in screenshot 16 are these same outputs, nor that Blender imported them correctly. The user's Windows machine must repeat Blender import smoke tests on the exact LOD0 files from the reported job folder.

## Change made in this patch

The GUI previously selected the first three entries from `exp['glbs']` for Blender import smoke. Because GLBs are ordered by PAK and then LOD, this could test three LODs from the first PAK and omit every other selected mod part. The patch now chooses up to eight representative files, prioritizing distinct source PAKs and complex/high-influence meshes, with LOD0 preferred. For a six-PAK selection, each supported PAK is therefore sampled before extra LODs.

The completion dialog also now reads the nested smoke result object and shows mesh, vertex, polygon, UV-layer, vertex-group, and armature-bone counts. This makes an armature-only import visible as a failed/empty mesh check rather than a vague `ok=True` line.

## Required target-PC follow-up

On the user's actual Windows PC, export the same six supported PAKs and inspect the fresh job's `reports/validation.json`, `reports/export_manifest.json`, and actual GLB files. Run `tests/blender_import_smoke.py` on every `parts/LOD0/*.glb` from that job. If any import produces no mesh objects or zero vertices, fix the precise GLB or Blender import root cause; do not treat structural Khronos success as proof of visible Blender geometry.
