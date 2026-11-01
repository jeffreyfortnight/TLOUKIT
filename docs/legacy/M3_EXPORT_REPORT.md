> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# M3 — ASTRA-backed PAK→GLB export validation (converter, not in-app wiring)

> 2026-10-10 GUI update: the converter is now wired into the app (Export Assets dialog,
> staging, manifest, validation, Blender import). Converter evidence below is unchanged;
> GUI evidence: `docs/M3_GUI_EXPORT_TEST_REPORT.md`. Export button enables only for PAK
> selections; repack injector still has no button.

Date: 2026-10-10. Stage goal per SPEC 15-A: prove the trusted geometry path on real
resources BEFORE any in-app Export claims. The app's Export Assets button stays DISABLED.

## What ran (real commands, current PC)
- `python work/astra_convert.py work/ASTRA_source/actor97 m3_work/package`
  → `EXPORTED 123 GLB files` (log `m3_work/convert.log`). Sources untouched; output to
  `C:\TLOUKIT\m3_work\package` (reproducible temp, excluded from review bundles).
- `python work/check_roundtrip.py m3_work/package work/ASTRA_source/actor97`
  → 123 files, 444 unique submeshes, 1016473 vertices, 9/9 checks PASS
  (submeshes accounted, indices exact, bone IDs exact, all influences retained,
  UV layers preserved, parents preserved, joints preserved, weights sum to 1,
  neutral skinning stable). Max errors: positions 5.96e-08, weights 2.98e-08,
  bind displacement 1.46e-07, joints 8.9e-16. `blender_tested: false` (honest).
- `node work/validate_glb.cjs m3_work/package` (Node v24.15.0, local
  `research/gltf-validator`, offline) → 123 files, **0 errors, 0 warnings**
  (info codes only: NODE_MATRIX_DEFAULT 3263, UNUSED_OBJECT 1556).
- `python tests/m3_compare.py` — M3 manifest vs ASTRA `work/package/manifest.json`,
  per-asset `meshes/vertices/triangles/sources` over all 123 entries: **0 mismatches**.

## Coverage vs SPEC 17 levels
- L1 file/archive: converter reads 31 PAK (magic 2681, GEOMETRY_1 v57) — PASS (123 outputs).
- L2 GLB: re-parse + Khronos + manifest diff — PASS (0/0, 0 diffs).
- L3 texture/material: NOT this stage (see Joel validation package; Y-flip INFERRED).
- L4 round-trip/game mod: geometry re-import validated structurally (check_roundtrip);
  Blender import and game load NOT tested — recorded, not claimed.

## Skeleton / UV / weights (spot facts)
- `joel-skel.pak` 893 bones (`root`, `root_helper`); cloth rigs 26–295; player-backpack 246
  (from `load_sources`, consistent with ASTRA audit).
- Up to 12 influences/vertex retained (roundtrip "all influences retained", max weight err 3e-08).
- UV layers byte-compared per submesh (`TEXCOORD_n` vs source, rtol/atol 1e-6) — PASS.
- No `bone index out of range` (skeleton bound by `bone_count == len(names)`).

## Decision
Converter path RE-VALIDATED in this environment on all 31 real PAKs. In-app Export Assets
remains DISABLED until the wiring milestone (service integration, LOD picker, character-set
rules, preview cache, manifest-diff regression inside the app) is implemented and tested.
No export/repack claims added to the UI in this stage.
