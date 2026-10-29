> Документ исходной версии. Для этого патча используйте README.md, CODE_REVIEW_REPORT.md и PACKAGE_MANIFEST.json.

# TLOUKIT — code review bundle (source only, not a build)

This archive contains the complete application source for independent technical
review (architecture, PSARC/PAK handling, GLB export) and for preparing a correct
Texture Browser integration. It is NOT runnable as-is on another machine without
the external files listed below; no claim is made that it launches elsewhere.

## Project structure
- `app/main.py` — entry point. `main(argv)`: `--export-smoke <dir>` runs a headless
  frozen-bundle check (no Qt); otherwise ensures the portable data dir, installs a
  crash hook (`Logs/crash-*.txt`) and starts `ui_main.run()`.
- `app/ui_main.py` — the whole Main window: toolbar + Game/Mods segmented mode,
  lazy `PSARC → folder → file` tree (`QTreeWidget`), content search, tri-state
  checkboxes with explicit selection sets, Details panel, Operations panel
  (Extract Archive / Extract Selected / Export Assets / Open Output / Cancel),
  collapsible Activity log with level filter, Window menu (columns), Cache dialog.
- `app/settings.py` — portable `TLOUKIT_Data/` layout, atomic fsync JSON writes,
  corrupt-file backup + warning, `State/` history with Cache→State migration.
- `app/cache_ops.py` — containment-guarded clearing of Cache/Temp children only.
- `app/game_locator.py` — best-effort game-root detection, version probe (honest
  `unknown` fallback), recursive PSARC scan excluding any `mods` path component.
- `app/psarc_adapter.py` — lazy TOC/manifest reads + streaming extract via vendored
  Low DSAR/PSARC code; traversal guard, temp→final atomic writes, cancel support.
- `app/pak_adapter.py`, `app/pak_caps.py` — read-only PAK inventory and capability
  probing (magic `0xA79`, GEOMETRY_1 v57; precise Unsupported reasons).
- `app/search_index.py` — background per-archive inner-name index (`Cache/`, cancellable).
- `app/tree_paths.py` — Qt-free path normalization + nested-hierarchy builder.
- `app/skeleton_candidates.py` — same-archive skeleton candidates (part → family → Joel),
  TOC spelling preserved; bone count is verified later, never assumed.
- `app/jobs.py` — `threading` workers; results reach widgets ONLY through
  `Qt.QueuedConnection` slots with `job_id` dispatch (a past crash source, fixed).
- `app/glb_export.py` — wraps the vendored ASTRA converter (per-PAK selection, LOD
  policy, complete-set assemblies only, structured per-file results).
- `app/glb_validate.py` — pure-Python structural checks 1–7 (multi-skin aware) +
  optional local Khronos run (bundled validator, one node call, honest fallback).
- `app/blender_check.py` — Blender discovery + headless import smoke runner.
- `app/export_dialog.py`, `app/export_smoke.py`, `app/output_layout.py`,
  `app/extract_state.py`, `app/i18n.py` (RU/EN).
- `app/vendor/` — `astra_convert.py` (ASTRA decoder, verbatim + provenance header,
  CLI intact), `dsar_low.py`/`psarc_low.py`/`pak_low.py`/`pak_geo_low.py` (Low Extractor
  copies, import fixes only), `dict_files.json`, `gltf-validator/` + `validate_glb_file.cjs`.
- `tests/` — app/regression suites (`test_ui_repair`, `test_app`, `test_cache_state`,
  `test_tree_paths`, `test_m3_export`, `test_ellie_export_regression`,
  `test_skeleton_candidates`, `test_export_dispatch_regression`, `test_export_button`,
  `smoke_psarc`, `blender_import_smoke` (runs INSIDE Blender), `visible_*` (scripted
  visible-Window drivers), `verify_*` (bundle checkers), `m3_compare`),
  plus `tests/fixtures/ellie_actor97/` (5 real PAKs, ~35 MB, required by the Ellie test).
- `docs/` — SPEC-adjacent audits and reports (see manifest).
- Root — `TLOUKIT_SPEC.md`, `README.md`, `CHANGELOG.md`, `THIRD_PARTY_NOTICES.md`,
  `requirements.txt`, `TLOUKIT.spec`, `BUILD_TLOUKIT.bat`, `RUN_TLOUKIT.bat`.

## Startup sequence
`ensure_dirs()` → `load_settings()` (+ corrupt backup/warning) → build UI →
`_restore_state()` (geometry, splitters, header/sort, search, filters, selection,
expansion) → autoscan game root → background content index → lazy per-archive
expansion on user click. Debounced autosave persists workspace; `closeEvent`
cancels/joins jobs, saves index + state.

## How the parts connect
UI tree ← `search_index` (inner names) + `tree_paths` (nesting);
selection = `_checked_archives` (whole) + `_checked` (files);
Extract = `_collect()` → `psarc_adapter.extract_entries` → `Output/…/raw` + reports;
Export = `plan_pak_jobs()` → confirm/export dialogs → staged point-extracts (+skeletons
via `skeleton_candidates`, bone-count verified in `glb_export`) → `glb_validate` →
Khronos/Blender (if present) → `Output/…/assets/GLB` + `export_manifest.json`.

## Where the ASTRA converter is
`app/vendor/astra_convert.py` (provenance header with origin SHA-256 inside).
Used through `app/glb_export.py` on the same classes/functions; CLI still works.

## Textures: done vs missing
DONE (outside `app/`, in research bundles + external Low Extractor): full Joel audit
(1798 bindings/340 hashes), gated candidates, 175+143 payloads, Blender review scene.
IN APP: only provenance-aware plumbing (skeleton hints, manifest fields) — no pixel
decoding, no Texture Browser UI (M4, see `docs/M3_EXPORT_REPORT.md` + research handoff).

## Versions / install / test / build
Python 3.10.11; PySide6 6.11.0; numpy 1.26.4; lz4 4.4.5; PyInstaller 6.22.3
(see `requirements.txt`). Install: `python -m pip install -r requirements.txt`.
Tests: `python tests/test_<name>.py` from the project root (Qt tests self-select
offscreen; `visible_*` need a visible Windows session; `blender_import_smoke.py`
runs inside Blender). Build: `BUILD_TLOUKIT.bat` → `dist/TLOUKIT/TLOUKIT.exe`.
Hidden check hooks: `--smoke-quit SEC` (graceful close), `--export-smoke DIR`.

## External files needed (intentionally NOT included)
Game install (`build/pc/main/*.psarc`, ~120 GB); Node.js; Blender; the Low Extractor
checkout referenced by research scripts (`C:\TLOU2 MODDING\Low Extractor`);
ASTRA bundle/GLB/PAK bulk and texture research payloads (separate research ZIPs).
Unknown items are marked as such; see `CODE_REVIEW_MANIFEST.md` for exclusions.
