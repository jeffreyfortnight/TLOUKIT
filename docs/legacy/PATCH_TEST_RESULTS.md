# Patch test results

## Tests actually run in this environment

- `python -m compileall -q app tests` — **PASS** for Python syntax compilation of the included source tree.
- `python -m pytest -q tests/test_blender_smoke_selection.py tests/test_skeleton_candidates.py tests/test_texture_search_ux_contract.py tests/test_tree_paths.py tests/test_blend_scene_regression.py` — **23 passed**.
- `python -m pytest -q tests/test_export_dispatch_regression.py::ExportDispatchTests::test_dialog_accept_starts_exactly_one_export` — **1 passed**.
- Real mod data extracted from the supplied `TLOUKIT_WINDOWS_PORTABLE.zip`: 25 TOC paths, 14 PAKs. With the previously supplied 1074-bone `ellie-skel.pak` fixture staged, the converter wrote **24 geometry GLBs + 1 skeleton sidecar** and skipped 8 PAKs with explicit Unsupported reasons.
- The 25 generated GLBs passed the app's structural validator **25/25**, with manifest-matched primitive, vertex and triangle counts.
- The bundled local Khronos validator ran against those same 25 GLBs: **0 errors, 0 warnings**.
- Source PAK/PSARC identities recorded for the reproduction: mod PSARC SHA-256 `e83dcb87b7d70be5ffa5365bb5f50a2378856274f6b0a053b797a385a8a58f03`; staged skeleton fixture SHA-256 `a63bb6b056633b8bb713b93f1e05d77569aabad0b4ebdd74127282a8acae7340`.

## Not run / blocked

- The broader `test_export_dispatch_regression.py` run had **one runtime Qt test blocked** with `ModuleNotFoundError: No module named 'PySide6'`. The test was not counted as passed; its static dispatch test was run separately and passed.
- No visible Qt/Windows application run, no portable EXE rebuild and no Blender import were performed from this environment.
- The ZIP supplied for the screenshot investigation did not include the exact GLB files seen in the user's Blender screenshot 16 and their matching `validation.json`, so the screenshot alone is insufficient to conclusively determine whether those imported files truly lack mesh primitives or whether they are hidden/otherwise not displayed. The updated result dialog surfaces the application's recorded per-file mesh and vertex counts when available. A real export/import on the user's Windows machine remains required.
- No real full-game PSARC scan was run from this patch environment; exact-path replacement detection is tested with deterministic synthetic game-index records. The user's OpenCode must run it against the current actual game index, then inspect the manifest evidence.

## No unsupported claims

This archive contains source changes and tests only. It is not described as a built or visually verified EXE.
