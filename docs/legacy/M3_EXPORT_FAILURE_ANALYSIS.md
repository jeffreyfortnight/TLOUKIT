> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# M3 export failure analysis — user-selected Ellie PAKs

Date: 2026-10-10. Source bundle: `TLOUKIT_M3_GLTF_EXPORT_BUNDLE.zip`, screenshot `7.png`, and exact five PAKs added by the user under `common--ead42ce58445/raw/actor97/`.

## Observed behavior

The Export Assets dialog closes after clicking **Start export**, but the user did not see progress/output/results. The closing of an accepted modal dialog is normal Qt behavior; the failure is that the main window did not provide a useful, visible terminal result when the selected PAKs did not produce GLBs.

## Confirmed code defects

1. `Main._show_export_dialog()` called `_run_export_assets()` twice. The first call began a job; the second normally hit the `self.job is not None` guard and emitted `Job already running.`. This duplicate dispatch was removed.
2. For selected Game-mode PAKs, staging looked for `<full-part-stem>-skel.pak`, plus a special Joel fallback. It did not discover the shared character-family skeleton `actor97/ellie-skel.pak` for `ellie-arms.pak` / `ellie-body.pak` / `ellie-head.pak`.
3. `glb_export._resolve_skeleton()` likewise knew part-specific skeletons and the Joel fallback only, so even a staged `ellie-skel.pak` could not be paired with Ellie parts. A family-name candidate is now considered only when its bone count exactly matches the mesh requirement.
4. `_finish_export_assets()` displayed a result dialog only when `reports` **and** `ok` were non-empty. An export yielding zero GLBs therefore had no clear result dialog or direct link to its report folder. It also did not display `exp["skipped"]` reasons reliably, and could describe zero outputs as success when the generic `errors` list was empty.
5. The dialog's skeleton hints advertised `ellie-arms-skel.pak`, etc., without mentioning the actual shared `ellie-skel.pak` candidate.

## Inspection of the included PAK files

| File | Observed parser result | Details |
|---|---|---|
| `ellie-arms.pak` | Supported | 5 submeshes, LOD 0–3, every submesh skinned, mesh bone count 1074 |
| `ellie-body.pak` | Supported | 15 submeshes, LOD 0–3, every submesh skinned, mesh bone count 1074 |
| `ellie-head.pak` | Supported | 30 submeshes, LOD 0–3, mesh bone count 1074, up to 12 influences retained |
| `ellie-skel.pak` | Supported | 1074 bones; bone count matches arms/body/head |
| `ellie-backpack.pak` | Unsupported by current validated parser | `GEOMETRY_1` parsing hits a skin descriptor assertion `(version=1, unknown=1)`. A temporary diagnostic bypass then found 246 vertices with a zero sum of decoded weights in that submesh. The parser was restored to its strict, proven assertion. Do not assign fabricated weights or silently export it as static geometry. |

## Code changes in this patch

- Start the export job exactly once after dialog acceptance.
- Resolve same-archive skeleton candidates in this order: part-specific skeleton, character-family skeleton, explicit verified Joel fallback. The selected candidate must later pass exact bone-count validation.
- Apply the family-skeleton candidate logic to loose PAKs in Mods mode too.
- Preserve strict ASTRA parsing. `ellie-backpack.pak` remains Unsupported with a meaningful explanation until its weight encoding is understood and validated.
- Include skipped PAK statuses/reasons in the result object and visible log.
- Distinguish Success, Partial, Failed, and Cancelled honestly. `0 GLB` can never be reported as Success.
- Always show a terminal result dialog for an export job, even if it creates no GLBs; offer to open the result folder when reports exist and Output otherwise.
- Add regression tests for shared rig lookup, one-time dispatch, and exporting the exact included PAK sample.

## Tests performed in this working environment

- `python -m py_compile app/ui_main.py app/glb_export.py app/export_dialog.py app/pak_caps.py app/skeleton_candidates.py` — PASS.
- `python tests/test_skeleton_candidates.py` — 5/5 PASS.
- `python tests/test_export_dispatch_regression.py` — 1/1 PASS.
- `python tests/test_ellie_export_regression.py` — 3/3 PASS.
- On the supplied PAK fixtures, direct ASTRA-backed conversion produced 13 GLBs for arms/body/head LODs plus the shared skeleton; every output passed TLOUKIT structural validation and the local Khronos validator reported 0 errors / 0 warnings. `ellie-backpack.pak` was skipped with the explicit unsupported descriptor reason.

## Still required on the user's Windows machine

The Linux review environment does not have PySide6 and cannot execute the bundled Windows EXE. OpenCode must integrate the patch into the active project, run existing regression suites, launch the rebuilt EXE visibly, select `ellie-arms.pak`, `ellie-backpack.pak`, `ellie-body.pak` from `common.psarc`, and confirm that output includes GLBs for arms/body and a report stating why backpack was skipped. It must verify the result folder is shown, logs describe partial success, and no original game PAK/PSARC is modified. Also test `ellie-head.pak` plus `ellie-skel.pak`; the expected output is LOD0–LOD3 GLBs and a skeleton GLB.

No claim is made that `ellie-backpack.pak` is supported yet, that GLBs for all game PAK formats will work, or that exporting geometry back to game format is supported.
