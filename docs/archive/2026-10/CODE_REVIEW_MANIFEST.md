> Документ исходной версии. Для этого патча используйте README.md, CODE_REVIEW_REPORT.md и PACKAGE_MANIFEST.json.

# CODE_REVIEW_MANIFEST — TLOUKIT_SOURCE_CODE_FOR_REVIEW.zip

## Included dirs (reason)
- `app/` — complete application source incl. `vendor/` (ASTRA converter + Low
  DSAR/PSARC/PAK copies + dict index + Khronos validator + runner). Excluded inside:
  `__pycache__/`, `*.pyc`.
- `tests/` — all suites incl. `fixtures/ellie_actor97/` (5 real PAKs ~35 MB; required
  by `test_ellie_export_regression.py`, SHA-pinned by that test run — not padding).
- `docs/` — `ASTRA_AUDIT.md`, `FORMAT_SUPPORT_MATRIX.md`, `TEST_DATA_MAP.md`,
  `MILESTONES.md`, `M3_EXPORT_REPORT.md`, `M3_GUI_EXPORT_TEST_REPORT.md`,
  `M3_EXPORT_FAILURE_ANALYSIS.md`, `UI_REPAIR_REPORT.md`, `UI_LAYOUT_REFINEMENT.md`,
  `UI_LAYOUT_WINDOWS_VERIFICATION.md` (architecture/audit/verification record).
- Root files — `TLOUKIT_SPEC.md`, `README.md`, `CHANGELOG.md`, `THIRD_PARTY_NOTICES.md`,
  `requirements.txt` (new, pinned to actually installed versions), `TLOUKIT.spec`,
  `BUILD_TLOUKIT.bat`, `RUN_TLOUKIT.bat`, `CODE_REVIEW_README.md` (this bundle only).

## Key files for reviewers
`app/main.py`, `app/ui_main.py`, `app/jobs.py`, `app/settings.py`, `app/cache_ops.py`,
`app/game_locator.py`, `app/psarc_adapter.py`, `app/search_index.py`, `app/tree_paths.py`,
`app/pak_caps.py`, `app/skeleton_candidates.py`, `app/glb_export.py`, `app/glb_validate.py`,
`app/blender_check.py`, `app/export_dialog.py`, `app/vendor/astra_convert.py`.

## Excluded (reason)
- `dist/`, `build/`, `_internal`, EXE — binary build output, not source.
- `research/`, `handoff/`, `m3_work/`, `reference/`, `patches/` — research artifacts and
  prior bundles/screenshots/diffs (separate research ZIPs; process history, not code).
- `ASTRA ULTRA HIGH OUTPUT/`, `DEEP RESEARCH/` — multi-GB third-party bundle (only the
  used converter is vendored under `app/vendor/` with provenance).
- Game install, `TLOUKIT_Data/` (user cache/output/logs + absolute-path settings),
  venv (none in project), `*.txt` run logs at root, secrets (none found; name scan enforced).
