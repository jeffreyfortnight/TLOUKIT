# TLOUKIT — V3 TEST RESULTS (UX Patch v3)

Дата: 2026-11-07. Патч `TLOUKIT_UX_Patch_2026-11-07_v3.zip` применён поверх
v2 с хотфиксами (структура сохранена). Бэкап до применения:
`backups/src_backup_before_ux_patch_v3_2026-11-07.zip`.
GUI-проверка — на воссозданной песочнице (`TLOUKIT_DATA_DIR` → копия
`TLOUKIT_Data`); реальные данные и игра не тронуты (проверено: в настоящем
проекте нет тестовых артефактов).

Примечание: песочница пересоздавалась заново (предыдущая была удалена по
инструкции), исходные пользовательские настройки в ней сохранены как есть.

## 1. Хотфикс тестов (просьба включить в v4)

Два новых теста v3 падали с `NameError: name 'qapp' is not defined`:
`test_mod_read_uses_bound_receiver_and_clears_reading_state` (строка 296) и
`test_mod_read_coalesces_concurrent_callers` (строка 332) вызывают
`qapp.processEvents()`, но не объявляют `qapp` в сигнатуре — при этом
старшие тесты того же файла объявляют (`(qtbot, qapp, tmp_path, ...)`).
Фикс: добавлен параметр `qapp` в обе сигнатуры. Больше ни одной правки
не вносилось.

## 2. Тесты — фактический вывод pytest

Названные файлы (после хотфикса):

```
tests/test_mod_tree_state.py::test_groups_remember_open_and_closed_state PASSED
tests/test_mod_tree_state.py::test_first_start_keeps_groups_open PASSED
tests/test_mod_tree_state.py::test_a_saved_mod_branch_survives_the_first_fill PASSED
tests/test_mod_tree_state.py::test_project_build_files_are_visible_and_openable PASSED
tests/test_mod_tree_state.py::test_double_click_build_folder_opens_the_build_folder PASSED
tests/test_mod_tree_state.py::test_successful_build_uses_inline_status_and_opens_mod PASSED
tests/test_mod_tree_state.py::test_inspector_only_appears_when_there_is_something_to_inspect PASSED
tests/test_mod_tree_state.py::test_open_mod_keeps_custom_output_in_recent_builds PASSED
tests/test_mod_tree_state.py::test_mod_read_uses_bound_receiver_and_clears_reading_state PASSED
tests/test_mod_tree_state.py::test_mod_read_coalesces_concurrent_callers PASSED
tests/test_ui_control_inventory.py::test_inventory PASSED
tests/test_ui_control_inventory.py::test_no_clipped_controls_and_no_sideways_scroll PASSED
tests/test_ui_control_inventory.py::test_closing_the_window_stops_the_3d_preview PASSED
tests/test_ui_control_inventory.py::test_click_every_button PASSED
tests/test_ui_control_inventory.py::test_archive_controls_are_visible_only_in_archives PASSED
tests/test_ui_theme.py::test_palette_tokens_are_valid_hex_colours PASSED
tests/test_ui_theme.py::test_qss_has_one_shared_style_for_primary_actions_and_progress PASSED
tests/test_ui_theme.py::test_semantic_status_colours_are_distinct_from_primary_palette PASSED
tests/test_ui_theme.py::test_unknown_colour_token_fails_with_a_useful_message PASSED
============================== 19 passed in 0.85s ==============================
```

Полный набор:

```
========================================================================== [100%]
390 passed, 1 skipped, 26 subtests passed in 53.35s
```

Все пять «особых» тестов из задания — PASSED (см. список выше).

## 3. Проверка приложения (реальный GUI, песочница)

| # | Проверка | Результат |
|---|---|---|
| 1 | Запуск с существующим проектом | OK — узел проекта на месте, статус без ошибок (`01_boot_project.png`) |
| 2 | Blender imports, без KeyError | OK — импорты с целями/размерами (`01_boot_project.png`) |
| 3 | Game Path скрывается в Mods даже после `_apply_lang`/relayout | OK (`02_gamepath_hidden_in_mods.png`) |
| 4 | Game Path возвращается в Game | OK (`03_gamepath_back_in_game.png`) |
| 5 | Тестовая сборка PSARC | OK — 29.3 MB за ~12 с, без единого модального окна |
| 6 | Автооткрытие и ПОЛНАЯ загрузка без ручного клика | OK — v3_check.psarc открыт, 83 слота, `elapsed=0.0s` от завершения сборки (`04_build_autoopen.png`) — но см. п. 4.1: через ~3 с редактор перебивается |
| 7 | «Reading…» не остаётся | OK — статус «Read v3_check.psarc», `_reading` пуст |
| 8 | Повторный запрос во время чтения | OK — на холодном кэше чтение реально в полёте, повторный клик запрос не теряет, завершается корректно (`05_reopen_inflight.png`). В финальном прогоне чтение успевало завершиться до второго клика (быстрый диск) — проверка «no lost request» пройдена в обоих прогонах |
| 9 | Recent builds | OK — сохранение вне проекта → узел «Recent builds» содержит файл (`06_recent_builds.png`) |

## 4. Оставшиеся проблемы

### 4.1 (главная) Позднее чтение из восстановленного разворачивания перебивает открытый мод

Воспроизводится каждый прогон (`04b_build_autoopen_after3s.png`):
через ~2–3 с после успешного автооткрытия v3_check.psarc (83 слота)
редактор переключается на ДРУГОЙ мод: таблица слотов ОЧИЩЕНА, панель
«Mod file» показывает «DinaNude.psarc» (в другом прогоне —
«MYTESTHAIR.psarc»), при этом статус и дерево всё ещё говорят про
v3_check.psarc. Пользователь видит ровно то, чего мы опасались:
«мод не открылся».

Механизм: `on_build_finished` → `refresh_all()` восстанавливает
сохранённые развёрнутые узлы → `_on_tree_expanded` для мод-узла без детей
запускает `_load_mod(item, open_pak=False)` → когда это чтение завершается
ПОЗЖЕ автооткрытия, `_load_mod_done(..., open_pak=False)` безусловно
вызывает `_set_mod(новый мод)` — редактор (Mod file + очистка таблицы)
переключается, хотя пользователь ничего не выбирал.

Это не регрессия v3 (механизм старый), но именно он обесценивает
автооткрытие у пользователя с развёрнутыми мод-узлами (состояние
сохраняется между сессиями). Направление фикса: в `_load_mod_done` при
`open_pak=False` не вызывать `_set_mod`, если редактор уже показыват
другой мод (дети можно наполнить без смены редактора), либо помечать
запросы эпохой и игнорировать устаревшие завершения.

### 4.2 (наблюдение) Абсолютные пути в настройках

`settings.json` хранит `mod_build_view.source` и др. как абсолютные пути.
Копия данных в другом расположении (перенос папки, песочница) молча
указывает на СТАРУЮ директорию: первая сборка в проверке читала источник
из реальной `TLOUKIT_Data`. Данные не пострадали (сборка читает), но
пользователь при переносе папки получит «тихую» работу с чужим
расположением. Направление фикса: перепривязывать корень данных при
запуске (относительно app_dir) или предупреждать.

### 4.3 (мелочь) Кэш чтения ускоряет repeat-click до «мгновенного»

В финальном прогоне чтение DinaNude успевало завершиться раньше второго
клика, поэтому «in-flight» фиксация удалась только на холодном кэше.
Это не дефект — просто заметка для будущих тестов (сбрасывать
`_mod_cache` перед проверкой гонки).

## 5. Состав архива

- `V3_TEST_RESULTS.md` — этот файл;
- `v3_evidence/01_boot_project.png` — запуск с проектом, Blender imports;
- `v3_evidence/02_gamepath_hidden_in_mods.png` — Game Path скрыт в Mods;
- `v3_evidence/03_gamepath_back_in_game.png` — Game Path вернулся;
- `v3_evidence/04_build_autoopen.png` — полное автооткрытие сразу после сборки;
- `v3_evidence/04b_build_autoopen_after3s.png` — дефект 4.1 через ~3 с;
- `v3_evidence/05_reopen_inflight.png` — повторный запрос во время чтения;
- `v3_evidence/06_recent_builds.png` — Recent builds с внешним путём.
