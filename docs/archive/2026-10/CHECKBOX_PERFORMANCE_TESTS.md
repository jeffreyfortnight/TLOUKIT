# Checkbox performance tests (2026-10-13, real bin.psarc, 8004 entries)

Environment: offscreen Qt on the target Windows PC (same code path as visible
clicks; signals, jobs and tree widgets identical, only pixels skipped).
`bin.psarc` expanded to 8004 leaves; each operation timed around
`setCheckState` + event pump; budgets assert in-probe (not shipped as timing
tests to avoid CI flakiness).

| Operation | Measured | Budget | Notes |
|---|---|---:|---|
| Single leaf check (`dc1/vox2.bin`) | 0.30 s | 2.0 s | O(path depth); `_collect` returns 1 exact path |
| Non-PAK gating | — | — | export stays disabled for `.bin` (honest) |
| Whole-root check (8004 files) | 0.39 s | 5.0 s | compact root, no key expansion |
| Uncheck under checked root (exclusion) | 0.30 s | 2.0 s | `_collect` expands to 8003 only at action time |
| Folder check (`dc1/`, 8004 files) | 0.40 s | 5.0 s | subtree only; index `assert_consistent` passes |
| Whole + exclusion persistence roundtrip | — | — | saved as 0 explicit / 1 whole / 1 excluded; restored root shows Partial, excluded leaf unchecked, sibling checked |

Before the fix, whole-root operations expanded selections into thousands of
explicit `archive\npath` keys synchronously (`_collect` on the click path);
unchecking one file under a checked root materialized the complement the same
way. Both are now O(visible) UI work plus O(1) counters, with full
materialization deferred to `_collect()` inside real export/extract jobs.

Static contract (`tests/test_checkbox_responsiveness_contract.py`, 4 tests):
hot paths contain no `_collect()` / `_pak_selected()` / `_all_names()` /
`_remember_checks()` walks; `_populate` uses `_selection_index()`; leaf branch
uses ancestor-only sync. All pass in the suite.
