> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# UI layout — Windows verification (new EXE, 2026-10-10)

PySide6 6.11.0 / Python 3.10.11 / PyInstaller 6.22.3. Game root
`C:\Games\The Last of Us - Part II Remastered\build\pc\main` (100 PSARC, mods excluded).
Previous working `dist/` backed up before rebuild, removed only after new smoke PASS.

## Source tests (no Qt)
- `python -m py_compile app\*.py app\vendor\*.py tests\*.py` — PASS.
- `python tests\test_tree_paths.py` — 3 PASS (separators, nested paths, dupes/unsafe/cap).
- `pytest -q tests\test_tree_paths.py` — NOT RUN (pytest not installed; same 3 tests pass via runner above).

## Offscreen Qt tests (real game data, QPA offscreen)
- `python tests\test_ui_repair.py` — ALL PASS:
  title exactly `TLOUKIT`; bin.psarc nested expand (1 top folder, 8004 file leaves, no dupes
  on re-expand); sp-common 7885 leaves, `actor97` folder expand/collapse stable;
  types shaders/bin/sp-common; steam.psarc → Failed, app alive;
  search `actor97` → archive > actor97 > .pak (35 archives incl. sp-common 200 .pak);
  `pak` → 36 archives / 6198 children; `bin` → 19; `ellie` → 32; clear → 100 rows;
  folder check → 2977 ORIGINAL TOC paths (subset of manifest); selection survives queries;
  idle progress+caption hidden; Window menu 6 columns, Name unhideable; buttons in
  `operationsPanel`; 1-file extract ok=1, rows kept, status Extracted; settings roundtrip
  (header/mode/checked_archives/search_query/filters/geometry/expanded); cancel safety
  (marker, no `.tloukit-tmp` leftovers); status mapping incl. Outdated.
- `python tests\test_app.py` — ALL PASS (mods-exclusion, scan 100/0, pak inv 4/1/31, output atomic).
- `python tests\smoke_psarc.py` — PASS (shaders 1067/1067; sp-common 7885/53 joel;
  joel-pants 1692720 B sha16 `6f522dc69b1549e5`; shaders full 8235614 B, 0 errors).

## Visible Windows EXE tests (new build, NOT offscreen)
- Build: `BUILD_TLOUKIT.bat` (PyInstaller) — exit success; `dist\TLOUKIT\TLOUKIT.exe` 1294820 Б.
- `python tests\visible_new_exe.py` — VISIBLE-EXE CHECKS PASS:
  pass1 (`--smoke-quit 50`): alive at 6 s, indexed 100 archives in-EXE, screenshot
  `handoff/new_indexing.png`, graceful exit 0;
  pass2 (seeded `search_query=actor97` + expanded sp-common/actor97): nested
  `archive > actor97 > .pak` on screen, screenshot `handoff/new_actor97.png`
  (35 archives, 4049 inner matches), exit 0, `search_query` persisted;
  pass3 (`QT_SCALE_FACTOR=1.25`): layout holds, screenshot `handoff/new_scaling125.png`
  (`common.psarc > actor97 > ellie-*.pak`), exit 0.
- Checked on screenshots (2560×1440): title `TLOUKIT`; operations lower-right
  (Извлечь архив / Извлечь выбранное / Экспорт ресурсов disabled / Открыть Output / Отмена);
  NO progress bar visible when idle (no 100%); Window menu + Cache + RU/EN present;
  log level explicitly labeled «Уровень журнала:» + Copy/Save; columns
  Имя/Тип/Размер/Вложено/Источник/Статус readable; repack-risk note visible.
- Collapse/restore Activity: only log pane hides (`activity_split.widget(0)`),
  Operations stay usable — verified offscreen (toggle off→log hidden+ops visible,
  on→restored) and visible in screenshots.
- Move/resize/columns/splitters/search/filters restart persistence: settings roundtrip
  covers keys; two graceful `--smoke-quit` relaunches preserved them (visible passes 1–2).

## Unresolved / manual follow-ups
- pytest runner absent (same tests green via direct runner).
- Activity-toggle and drag-move/splitter-restore verified by code + settings keys, not by
  synthetic mouse events; screenshots show both states indirectly.
- DPI 125% verified via `QT_SCALE_FACTOR=1.25` screenshot; physical 125/150% display
  modes still worth a manual look (layout is Qt-native, no custom scaling code).
- Name column elides aggressively at default widths (full path in tooltip; widths persist).
- Export Assets stays disabled; geometry repack has no button (M3 below, separate stage).
