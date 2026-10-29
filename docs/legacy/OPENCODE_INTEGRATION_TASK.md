# OpenCode integration task — TLOUKIT UI / mod skeleton patch

Read `PATCH_README.md`, `PATCH_TEST_RESULTS.md` and `patches/TLOUKIT_UI_MODS_TEXTURE_SKELETON_PATCH.diff` inside this ZIP. Integrate the patch into the current working project rather than blindly overwriting newer files.

## Required work

1. Compare current `app/ui_main.py`, `app/texture_browser.py`, `app/export_dialog.py`, `app/skeleton_candidates.py` with the complete patched files supplied in this archive and the unified diff. Preserve any changes that are newer than this snapshot, but ensure the patch's intended behavior is present.
2. Make the main toolbar search context-aware: on Assets it filters the asset tree, on Texture Browser it filters the texture catalogue and refreshes the table. Do not leave a confusing second visible search field. All Textures must hide the irrelevant PAK selector; Linked to Asset must show it. The table count must clearly show matching record count and page, and the status bar must not retain stale asset-search results.
3. Give both LOD policy radio indicators explicit visible checked/unchecked/hover styles matching the dark theme.
4. Make Export Assets completion details visible enough to explain skipped PAKs, exact reasons, skeleton evidence, and Blender import check details when those reports exist.
5. Implement exact virtual-path detection for likely vanilla replacement targets in the indexed game archives. Use it to improve the skeleton-candidate search order and record the evidence in the export manifest. Always keep caveats: exact path means likely replacement target; bone-count verification is required; equal bone counts do not prove identical bone semantics. Never invent weights or bypass unsupported PAK geometry/skin descriptor checks.
6. Integrate `tests/test_skeleton_candidates.py` updates and add `tests/test_texture_search_ux_contract.py`.
7. Run `python -m compileall -q app tests`, pure tests, the full existing test suite, and the real Windows/Qt tests. The static test pass in `PATCH_TEST_RESULTS.md` is not a substitute for on-machine GUI testing.
8. Rebuild the portable EXE and run it visibly on Windows. On the actual `ellie_nude_vanilla.psarc`, inspect the export completion dialog and output report.
9. The Blender import smoke policy now samples up to eight GLBs, prioritizing distinct source PAKs and complex/high-influence meshes, rather than three LODs of the first PAK. The result dialog must show the nested result counts (`meshes`, `vertices`, `polygons`, `uv_layers`, `vertex_groups`, `armature_bones`).
10. For the GLBs imported in the user's Blender screenshot, inspect the exact `validation.json`, `export_manifest.json` and actual GLB files from that job. Confirm that each expected part GLB has mesh primitives and non-zero vertices, and run `tests/blender_import_smoke.py` against every selected LOD0 GLB when Blender is available. If only Armatures / `glTF_not_exported` helpers appear, identify the exact GLB's mesh and vertex counts and fix the root cause; do not assume this patch alone proves the previous geometry issue is resolved.
10. Keep the previous working build and user data until the new build passes. Do not change original game PSARC/PAK.

## Expected user-visible behavior

- Search `ellie` in the toolbar while Texture Browser is active refreshes the texture table, rather than only affecting asset-tree status.
- In All Textures the PAK selector disappears, the table clearly identifies the global catalogue, and a count such as `Textures 1–300 of 20,222 · page 1/68` is displayed.
- In Linked to Asset the asset selector is visible and results are scoped to that asset.
- All LOD / LOD0 radio choices are clearly visible on the dark export dialog.
- The export result explains why individual PAKs were skipped and lists likely vanilla replacement paths and the evidence for skeleton choices.
- Unsupported PAKs stay `Unsupported`; missing rigs remain `Needs skeleton`; partial result is not falsely reported as full Success.

## Delivery

After integrating and verifying, create `TLOUKIT_UI_MODS_TEXTURE_SKELETON_VERIFIED.zip` with the updated source files, tests, updated documentation and the new Windows-built portable runtime. Include a real test report and SHA-256 manifest. If Blender/full-game checks cannot be completed, list the exact blockers and do not claim full verification.
