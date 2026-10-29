# Integration test report — UI / Mods texture-skeleton patch (2026-10-13)

Target PC: Windows 11 x64, Python 3.12.10, PySide6 6.11.0, Blender 5.2.2 LTS (Steam),
game installed at `C:\Games\The Last of Us - Part II Remastered`, mod container
`TLOUKIT_Data/Mods/Source/ellie_nude_vanilla.psarc`.

Base: `TLOUKIT_MODS_PSRAC_FIX_20261012.zip` (SHA-256
`3aecc11a3afbe4ae4d0eca34fd55463702150451dda6b2ebe9a6c63b4c5034fe`).
Worktree files were byte-identical to that base (only 5 added root screenshots
differed), so the patch applies with no newer-work conflicts.
Patch: `TLOUKIT_UI_MODS_TEXTURE_SKELETON_PATCH.zip` (21 entries, integrity OK).

## 1. What was integrated (per task item)

1. **File comparison** — `app/ui_main.py`, `app/texture_browser.py`,
   `app/export_dialog.py`, `app/skeleton_candidates.py`, `app/blender_check.py`
   copied from the patch (zero worktree drift, nothing newer to preserve).
   `docs/MODS_PSRAC_SUPPORT_REPORT.md` in the patch is byte-identical to ours.
2. **Context-aware toolbar search** — `_on_global_search_changed` routes to the
   asset tree or to `texture_browser.set_search`; the in-tab duplicate field is
   hidden but kept as query state; per-workspace placeholders and persisted
   `search_query` / `texture_search_query`; no stale asset summary on the
   textures tab (status bar shows the texture view's own message).
3. **All Textures hides the PAK selector** (`setVisible`), Linked to Asset shows
   it; scope label and count `Textures X–Y of Z · page p/n` (300 rows/page);
   stale inspector/image cleared when the selection filters out.
4. **LOD radio QSS** — explicit checked/unchecked/hover indicator styles; verified
   on screenshot `mini_export_dialog.png` (bright checked dot, hollow unchecked).
5. **Rich export completion dialog** — requested/with-output/GLB counts, first 3
   skip reasons inline, Show Details with all skips/warnings/errors, skeleton +
   `replacement_targets` evidence read from `export_manifest.json`, nested
   Blender import counts read from `validation.json`. **Bug fixed in the patch
   during integration: the dialog code calls `json.loads` with no `import json`
   in `ui_main.py` (NameError on every completed export); `import json` added.**
6. **Exact vanilla-path targets** — `find_replacement_targets()` + preferred-arch
   ranking in `find_game_skeleton_hits()`; evidence rows carry
   `replacement_targets` with the documented caveats (likely target, not proof;
   bone equality is not rig-semantics proof; no invented weights).
7. **Tests** — patch's `test_skeleton_candidates.py` (8 tests),
   `test_texture_search_ux_contract.py` (4 static), `test_blender_smoke_selection.py`
   (5 tests) integrated; our `test_mods_psarc.py` scope assertions updated to the
   new hide-selector contract (15 tests).
8. **compileall + full suite + Qt** — see §2.
9. **Blender smoke sampling (up to 8, distinct PAKs first)** — implemented via
   `select_blender_smoke_targets`; real Blender run below. Result dialog shows
   nested `meshes/vertices/polygons/uv_layers/vertex_groups/armature_bones`.
10. **Screenshot-16 GLBs inspected (item 10)** — the exact 6 LOD0 files from the
    screenshot are the outputs of real job `ellie_nude_vanilla--1791762656-d7e359`
    on this PC. Manifest: 24 GLBs, 8 honest Unsupported skips, Partial.
    Structural 30/30 + Khronos 0/0. Blender 5.2.2 import smoke on all six LOD0:

    | GLB | meshes | vertices | polygons | groups×bones |
    |---|---|---:|---|---|
    | ellie-astro-backpack.glb | 3 | 12201 | 15130 | 3×1074 |
    | ellie-bandage-bicep-l.glb | 1 | 326 | 488 | 1×1074 |
    | ellie-bandage-forearm-r.glb | 1 | 460 | 738 | 1×1074 |
    | ellie-intergalactic-arms.glb | 9 | 20795 | 33670 | 9×1074 |
    | ellie-intergalactic-fingerless-arms.glb | 9 | 20959 | 33928 | 9×1074 |
    | ellie-swim-body.glb | 6 | 22298 | 32885 | 6×1074 |

    Every file imports with real mesh primitives, non-zero vertices and full
    1074-weight vertex groups. The "armature-only" impression in screenshot 16
    is a Blender display artifact: the geometry is proven present. No converter
    root cause to fix; no weights invented at any step.
11. **Old builds + user data kept** — `prev_runtime_backup_20261012` (original)
    and `prev_runtime_backup_20261013` (yesterday's) retained; game/mod sources
    never written (mod PSARC SHA unchanged, see §4).

## 2. Test results (this machine)

- `python -m compileall -q app tests` — PASS.
- Patch set: 26 passed (smoke-selection 5, skeleton 8, texture-UX 4, tree 3,
  blend-scene 3, export-dispatch 3).
- Full suite: **75 passed, 3 errors** — the 3 errors are pre-existing
  environmental (`test_ellie_export_regression` needs fixture PAKs from another
  PC, unrelated to this change); **78/78** with `TLOUKIT_ELLIE_FIXTURES` pointed
  at game-extracted same-name bytes.
- Headless behavior probe (offscreen Qt, real data): toolbar→texture routing with
  `Textures 1–2 of 2 · page 1/1`; 14-PAK mod export → 24 GLBs + 8 skips +
  honest Partial; 14 evidence rows with `replacement_targets`; Blender covered
  all 6 distinct source PAKs (8 checks, meshes>0 + vertices>0 each); completion
  dialog path executes (exercises the fixed `json` reads).
- Legacy `tests/test_cache_state.py` script — PASS (unchanged paths).

## 3. Build + visible check

- PyInstaller rebuild from the integrated tree: `dist/TLOUKIT/TLOUKIT.exe`
  (5,335,452 bytes) + `_internal` (228 files). Offscreen smoke (`--smoke-quit`)
  boots with English defaults and quits cleanly. Deployed to portable root
  (hash-verified); previous build kept in `prev_runtime_backup_20261013`.
- Visible self-closing run (~10 s, screenshots in `handoff/local_validation/`):
  `mini_tree.png` (25-leaf Mods tree), `mini_export_dialog.png` (LOD styles),
  `mini_textures.png` (single search, hidden selector, scope label, count),
  `mini_completion_dialog.png` (Partial 14→6/24 GLB/8 skipped + first skip
  reasons on the real job data).

## 4. Data integrity

- `ellie_nude_vanilla.psarc`: `e83dcb87…` — unchanged before/after.
- Game `build/pc/main` archives: read-only access only (TOC reads + 2 PAK entry
  extracts for skeleton staging evidence); no writes performed by any step.

## 5. Known limitations (not claimed as fixed)

- 8 mod PAKs stay `Unsupported` with exact reasons; skeleton-less exports stay
  `Needs skeleton`; bounded Blender sampling is Partial-by-design, never Success
  unless every mesh GLB was import-tested.
- Texture catalogue search over the production 3.2 GB / 345,036-record
  `textures.sqlite` takes ~6 minutes per query (measured `ellie` search: 345,036
  matches in 373 s; LIKE + bindings-JSON scan, no FTS). Out of scope for this
  patch; visible texture-search verification used a small seeded catalog, plus
  the production count format check.
- Each mod mesh currently stages its own copy of a shared game skeleton
  (`ellie-skel.glb`, `ellie-skel--2..6.glb` — identical bytes). Harmless and
  manifest-accurate, but wasteful; left unchanged to avoid touching the proven
  export path.
- A restored narrow window (< toolbar width) collapses the toolbar search into
  the Qt overflow menu — standard Qt behavior, verified; all user screenshots
  at full width show the field.
- Blender 5.2.2 present and used (not a blocker). No full-game texture catalog
  rebuild was run (production DB already populated by the user).
