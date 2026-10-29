# TLOUKIT — передача ревью 2026-10-26 (для продолжения в новой сессии)

Сессия была прервана по лимиту контекста. Ниже — что уже проверено фактами,
что найдено, чем воспроизводится и что осталось. Все утверждения разделены на
**проверено** (запускалось) и **прочитано в коде** (без запуска).

## 0. Как продолжить

1. Прочитать `TLOUKIT_SESSION_CONTEXT.md` (общий контекст проекта и стиль) и этот файл.
2. Рабочая копия исходников: `C:\TLOUKIT_WINDOWS_PORTABLE\src\` (== `Latest source code\src`, проверено `diff -rq`).
3. Тесты: `cd src && .venv\Scripts\python.exe -m pytest tests\ -q`.
   База на этой машине: **133 passed / 5 skipped / 3 errors** (errors — нет Ellie-фикстур, 5 skip — устаревшие пути, см. §4).
4. Игра установлена: `C:\Program Files (x86)\Steam\steamapps\common\The Last of Us Part II\build\pc\main`.
   Это позволяет проверять на реальных данных (в этой сессии так и делалось).
5. Скрипты-репродукции этой сессии: `C:\TLOUKIT_WINDOWS_PORTABLE\.work\review_2026-10-26\`
   (`mkpak5.py`, `t3.py`, `real_repro.py`, `scan_kinds.py`, `perf_ui.py`).

## 1. Инвентаризация (проверено)

- `src/app` == `Latest source code/src/app` (различий нет, кроме `__pycache__`).
- `TLOUKIT.exe` одинаков в трёх местах: SHA-256 `f4bf8fcbcadfd2d3219a50d05d4e015f381a663bea9710c8102b631a894168a2`
  (корень, `Latest source code\`, `src\dist\TLOUKIT\`).
- Прочитан весь код приложения (~10 000 строк): `ui_main.py` (4003), `vendor/astra_convert.py`,
  `glb_export.py`, `material_export.py`, `texture_catalog.py`, `texture_format.py`,
  `texture_browser.py`, `character_variants.py`, `selection_index.py`, `psarc_adapter.py`,
  `archive_io.py`, `pak_caps.py`, `export_dialog.py`, `export_guard.py`, `jobs.py`,
  `settings.py`, `cache_ops.py`, `safe_paths.py`, `output_layout.py`, `extract_state.py`,
  `mods_index.py`, `mods_copy.py`, `search_index.py`, `game_locator.py`, `skeleton_candidates.py`,
  `blend_export.py`, `blender_check.py`, `glb_validate.py`, `model_viewer.py`, `diagnostics.py`,
  `main.py`, `i18n.py`, `pak_adapter.py`, `tree_paths.py`, `resources/*`.

## 2. ДЕФЕКТ №1 (критический, воспроизведён на реальных данных)

**Экспорт падает целиком, если в наборе есть PAK без GEOMETRY_1 и без JOINT_HIERARCHY.**

- Место: `src/app/glb_export.py:192-199`
  ```python
  if not meshes:
      g = AC.Glb(stem)
      g.skin(name, skels[name])   # KeyError: такого ключа нет
  ```
  Ветка «skeleton-only» не проверяет, что скелет в этом PAK действительно есть.
- Оригинал ASTRA (`vendor/astra_convert.py:524`) содержит проверку
  `if not a['meshes'] and a['skeleton']:` — обёртка `glb_export.py` её потеряла. Это регрессия обёртки, не ASTRA.
- Репродукция на реальных PAK игры (`real_repro.py`):
  `actor97/abby-80s-body.pak` (меш) + `pak68/aef-accessibility-phys.pak` (без геометрии):
  ```
  EXCEPTION KeyError 'aef-accessibility-phys.pak'
  JOB ok= 0 errors= ['FATAL KeyError: ...']
  ```
  Через `Job` (как в UI) результат: `ok=0`, один FATAL — пользователь видит
  «Export Failed: 0 GLB created», хотя меш уже был успешно декодирован.
- **Масштаб (проверено выборкой 60 PAK на архив, сид 7):**
  - `sp-common.psarc`: 45 из 60 — «NO-GEOMETRY+NO-SKELETON» (напр. `pak68/aef-accessibility-phys.pak`),
    15 — geometry. Всего в архиве 4060 `.pak`.
  - `common.psarc`: 52 из 60 — без геометрии/скелета, 8 — geometry. Всего 250 `.pak`.
  → Сценарий «отметить весь PSARC → Export» (в `plan_pak_jobs` берутся **все** имена `*.pak`)
  гарантированно упирается в такой PAK и теряет весь экспорт.
  Это же объясняет «0 GLB / странные результаты» при массовом экспорте.
- Побочно: `texturedict3/*.pak` (магия 0x10A79) безопасны — `AC.Pak` их отвергает по магии
  и они попадают в `skipped` как Unsupported (проверено кодом и выборкой).
- Правка (предлагается): в `glb_export.py` заменить ветку на
  «если скелета нет → `skipped` со статусом Unsupported и точной причиной», иначе писать skeleton GLB.
  Нужен регрессионный тест: stage(меш + PAK без геометрии) → ожидать 1 GLB + 1 skipped, без исключения.

## 3. Прочие дефекты (прочитано в коде; часть стоит подтвердить тестом)

1. `pak_caps.probe()` (`pak_caps.py:24`) читает **весь** файл `p.read_bytes()` только чтобы
   прочитать 4 байта магии и разобрать заголовок. Для staged `texturedict3/*.pak` (~2 ГБ) это
   пик ОЗУ в гигабайты на каждый файл. Нужно читать ограниченно (первые ~64 КБ + точечные чтения).
2. `ui_main.reload_tree()` ставит `tree.blockSignals(True)` **без try/finally** (обе ветки:
   Game и Mods). Любое исключение внутри `_populate` оставит дерево с заблокированными сигналами →
   чекбоксы «перестанут работать» без ошибки. Это ровно тот класс симптома, на который жаловался пользователь.
3. `closeEvent` (`ui_main.py:3954-3963`): при непустом `_pending` окно бесконечно переспрашивает
   закрытие каждые 150 мс; `job.wait(timeout=5)` стоит **после** проверки, т.е. не помогает.
   Зависший job = окно не закрывается.
4. Материалы молча не применяются для **loose** mod `.pak`: в `_augment_with_materials` ключ —
   `archive`, а для loose он `None` → `sid_by_archive.get(None)` пуст → `continue`.
   Галочка «All materials» активна, результат — 0 карт без предупреждения.
5. Если каталог текстур ещё не создан, `_augment_with_materials` возвращает `note`, но вызывающий
   код печатает только «embedded 0 texture maps», `note` теряется.
6. `texture_browser.show_inspector()` открывает `Catalog(...)` (SQLite + `CREATE TABLE IF NOT EXISTS`
   + `PRAGMA`) синхронно в UI-потоке на каждый клик по строке — расходится с заявленным правилом
   «SQLite никогда в UI-потоке» (контрактный тест проверяет только `link_asset`/`asset_changed`).
7. `apply_character_variant` при смене варианта снимает **все** PAK предыдущего варианта, включая
   отмеченные вручную (комментарий 715-719), хотя подсказка кнопки обещает «your own manual checks
   are never removed». Поведение и текст расходятся — нужно выбрать одно.
8. `_set_selection_keys` вызывается в цикле по одному ключу; каждый вызов делает
   `_sync_variant_tree_items` (полный обход элементов архива) + `_sync_subtree_budgeted`
   (цепочки QTimer). На раскрытом sp-common (7885 записей) выбор варианта = ~9 полных обходов
   и ~60 отложенных цепочек. Замер оборвался (см. §5) — надо доделать.
9. `CHECK_PERSIST_CAP = 100000`: `cfg["checked"]` молча обрезается при сохранении (потеря выбора).
10. `_do_export_assets`: блок «stage 6» задублирован (строки 2900-2906) — косметика, но путает.
11. `export_guard.validate_contexts`: для game-архивов контекст = (`'game'`, родительская папка),
    поэтому два разных PAK с одинаковым путём из разных PSARC считаются одним контекстом,
    а стейджинг переименует второй в `--2`. Возможны дубли мешей без предупреждения.

## 4. Тестовая инфраструктура (проверено)

- `conftest.py` исключает из сбора 5 файлов: `test_app.py`, `test_cache_state.py`,
  `test_export_button.py`, `test_m3_export.py`, `test_ui_repair.py` — именно там живут
  сквозные сценарии (в т.ч. матрица типов PAK). Причина исключения — жёсткие пути `C:\Games`/`C:\TLOUKIT`.
- `tests/test_mods_psarc.py`: `GAME_COMMON` жёстко = `C:\Games\The Last of Us - Part II Remastered\...`,
  `MOD_PSARC` = `TLOUKIT_Data\Mods\Source\ellie_nude_vanilla.psarc` (фактически мод лежит в `data\mod\`).
  Из-за этого 5 реальных тестов **skip**, хотя игра и мод на машине есть.
- `test_m3_export.py` проверяет `CAPS.probe` для PAK без геометрии (строка ~163), но **не экспортирует**
  его — поэтому дефект №1 не ловился.
- Предложение: резолвить путь к игре через `TLOUKIT_GAME_ROOT` → `game_locator.detect_root()` →
  старые кандидаты, а мод-архив искать в `data\mod\` и `TLOUKIT_Data\Mods\Source`; skip оставить
  только при реальном отсутствии.

## 5. Что осталось сделать (план следующей сессии)

1. **Починить дефект №1** + регрессионный тест (обязательно: реальный PAK без геометрии рядом с мешем).
2. Доделать замер UI на реальных данных. `perf_ui.py` упал на `RuntimeError: ... QTreeWidgetItem already deleted`
   после `setExpanded(True)` + `processEvents` (элемент пересоздаётся `reload_tree`/`_finish_expand`).
   Нужно: получать элемент заново после каждого `pump`, либо обращаться через `_find_top(arch)`.
   Цель — числа: раскрытие sp-common, «выбрать все», клик по листу/папке/корню, выбор варианта.
3. Проверить §3.1 (probe → ограниченное чтение), §3.2 (try/finally вокруг blockSignals),
   §3.3 (closeEvent), §3.4/3.5 (материалы для loose mod + note).
4. Починить пути в тестах (§4) и прогнать `test_mods_psarc` реальные кейсы + `test_m3_export`
   на этой машине — это даст фактическую проверку экспорта/скелетов на реальных данных.
5. После правок: пересобрать EXE (`src\BUILD_TLOUKIT.bat`), обновить `TLOUKIT_SESSION_CONTEXT.md`
   (раздел «Журнал изменений»), приложить патч + SHA-256.

## 6. Что НЕ проверялось

- Blender-импорт (headless smoke в этой сессии не запускался).
- Запуск самой игры, моддинг обратной упаковки.
- Полный скан всех 100 архивов на всех уровнях (только выборка 60+60 PAK).
- Реальный GUI на экране пользователя (всё гонялось в `QT_QPA_PLATFORM=offscreen`).
