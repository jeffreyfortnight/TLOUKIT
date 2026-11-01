> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# TLOUKIT UI layout refinement patch — 2026-10-10

## Intent

This patch addresses the user feedback on the current M0–M2 application. It changes the source code and UX layout; it does **not** add GLB export, texture/material browsing, or game repacking.

## Changes in this source snapshot

- The native window title is only `TLOUKIT`.
- Archive/file operations are grouped in the lower-right `Operations` panel beside the activity log, not in the top toolbar.
- Progress bar and progress caption start hidden. They become visible for indexing, expansion, or extraction jobs, and hide again when no work remains.
- A `Window` menu toggles columns (`Name`, `Type`, `Size`, `Children`, `Source`, `Status`) and resets column layout. The mandatory Name column cannot be hidden.
- Workspace state is persisted in the existing settings file: window geometry, main/activity splitter states, header state (column widths/order/visibility/sort), search query, type/status filters, checked selection, and expanded archive/folder paths.
- The per-archive display cap is raised to 10,000 entries, so known 7,885/8,004-entry archives display completely rather than truncating at 5,000. Very large archives above the cap show an explicit remainder row.
- PSARC internal paths are represented as an actual nested tree. For example, `sp-common.psarc > actor97 > ellie-body.pak`, instead of flattening every child to only `ellie-body.pak`.
- Search results retain parent archive context and build a sparse nested folder tree showing why a result matched. Clearing the query returns to the full archive catalog.
- Normalized `/` separators are used for display, but each file leaf retains the exact original TOC path for extraction. This distinction is important for archives whose manifests use backslashes.
- Removed the stale duplicate flat `_populate()` method that was overriding the hierarchical tree implementation in Python class definition order.
- Archive expansion enables Cancel while an archive's TOC is being read.
- Collapsing the Activity log hides only the log pane; the Operations panel stays available.
- Added source-path tooltips on the Source column.

## Tests executed in this environment

- `python -m py_compile app/*.py app/vendor/*.py tests/*.py` — PASS.
- `pytest -q tests/test_tree_paths.py` — 3 PASS.
- `python tests/test_tree_paths.py` — PASS.

## Not tested here

This environment does not have PySide6 installed and has no network access to install it. Therefore the Qt GUI, full `tests/test_ui_repair.py`, and a rebuilt Windows EXE have **not** been run or verified in this environment. The original EXE from the supplied bundle predates this patch and must not be mistaken for a build containing these source changes. Build and perform the manual test matrix in `OPENCODE_UI_LAYOUT_INTEGRATION.md` on the Windows development machine before replacing the user's working EXE.
