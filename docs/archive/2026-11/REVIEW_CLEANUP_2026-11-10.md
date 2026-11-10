# Полное ревью: мусор и мёртвый код — 2026-11-10

**Статус: ВЫПОЛНЕНО 10.11.** Владелец подтвердил A1–A12, B1–B7, C1–C6 и
отдельно разрешил полную зачистку отработавшего груза, включая `docs/evidence/`.
Этот файл оставлен как спецификация: часть путей в таблицах ниже больше не
существует, а отдельные утверждения уточнены по ходу работ (см. `CHANGELOG.md`
за 10.11). Исходное состояние сохранено коммитом `6b95c0d`. Ниже — то, что
было найдено на момент ревью.

**Как проверяли:** `git status`, AST-разбор 153 `.py` в `src` (импорты,
определения, обращения по именам/атрибутам/строкам), граф импортов `app/`,
`pytest --collect-only -q` (**433 теста собрано, 0 ошибок импорта**), побайтовые
хэши файлов, размеры каталогов, `.gitignore`, проверка пути запущенного процесса.
**Не проверено запуском:** поведение приложения после предлагаемых удалений —
удалений не было, нечего проверять. Живая сборка и тесты не запускались полным
прогоном.

Связь с прошлым: `docs/archive/2026-11/CLEANUP_PLAN_2026-11-03.md` уже находил
часть этого же мусора. Уборка 08.11 закрыла §1 того плана (`aioutput`,
`Latest source code`, старые `dist_*`, `docs/analysis/ui_review`), но **§2
«Мёртвый код» не выполнен**: 7 из 8 функций до сих пор на месте (удалён только
`_edge_faces`). Пункт 0 того плана тоже актуален: рабочее дерево до сих пор
не закоммичено.

---

## A. Мусор на диске

| ID | Что | Объём | Основание | Риск |
|---|---|---|---|---|
| **A1** | `src/dist_2026-11-09_v10`, `dist_2026-11-10`, `dist_2026-11-10_v2`, `dist_2026-11-10_v3` — 4 из 5 полных выводов PyInstaller | **668 МБ** | По правилу «держим только одну `dist_*`». Актуальная — `dist_2026-11-10_v4` (exe 6 025 770 Б, соответствует корневому `TLOUKIT.exe`) | Нулевой: пересобираются. **Оставить v4** |
| **A2** | `src/build_2026-11-09_v10`, `build_2026-11-10`, `build_2026-11-10_v2`, `build_2026-11-10_v3` | **78 МБ** | Промежуточные `.toc`/`.pyz` PyInstaller, пересоздаются при сборке. **Оставить `build_2026-11-10_v4`** | Нулевой |
| **A3** | `TLOUKIT_Data/Temp/` — `pytest` 442 МБ, `pytest2` 439 МБ, `uitest` 181 МБ, `pytest_snap` 124 МБ, `mod651` 72 МБ, `Jobs` 35 МБ, `uiverify` 32 МБ, `maps` 28 МБ, `map_out` 25 МБ, `rawtest` 5 МБ, `master_out` 3.8 МБ | **1,4 ГБ** | Временные каталоги завершённых тестов/прогонов UI: внутри копии `.psarc` и `.pak` по 110–124 МБ, пустые `zero.bin`, `catalog.sqlite-wal`. План 03.11 §1.4 прямо называет `Temp/Jobs` очищаемым | **Средний:** это каталог данных владельца. Не трогать `Projects`, `Mods/Source`, `State/textures.sqlite`. Чистить только перечисленные подпапки `Temp/` |
| **A4** | `backups/` — 8 exe (по ~5.8 МБ); кандидаты: `before_ux_v4_2026-11-08`, `before_preview_fix_2026-11-08`, `before_pbr_2026-11-09`, `before_animals_2026-11-09`, `before_panel_fixes_2026-11-09`, `before_mod_materials_2026-11-10` | ~34 МБ | Правило: держать последнюю полную пару + предыдущий exe. Сейчас 8 промежуточных exe за 08–10.11 | **Средний:** бэкапы. Предлагаю оставить `before_one_button_2026-11-10` (последний перед рабочей сборкой) и `before_alpha_fix_2026-11-10`, удалить 6. `internal_2026-11-06_pre` (162 МБ) и zip исходников перед v3 (18 МБ) **не трогать** |
| **A5** | `src/ThirdPartyLicenses/` — 12 файлов | 184 КБ | Побайтовый дубль корневого `ThirdPartyLicenses/` (те же 12 файлов). В `TLOUKIT.spec`, `.bat` и `README` ссылок на копию внутри `src` нет | Нулевой |
| **A6** | `TLOUKIT.exe.running-2026-11-10` | 5,7 МБ | Старый exe, переименованный при подмене. Проверено: процесс PID 38776 работает с `C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT.exe`, а не с этим файлом. Не покрыт `.gitignore` (`*.exe` не матчит), болтается как `??` | Нулевой. Заодно добавить `*.exe.running-*` в `.gitignore` |
| **A7** | 8 каталогов `__pycache__` + `src/.pytest_cache` | 3,2 МБ | Кэш байткода, пересоздаётся. В т.ч. `src/app/resources/__pycache__` (тот самый «лишний» из заметки 10.11) | Нулевой |
| **A8** | Пустые каталоги: `src/.work/patch_stage/TLOUKIT_FIX_2026-10-24/**` (остатки патча от 24.10, файлов нет), `src/maps/`, `src/TLOUKIT_Data/**` (75 КБ: кэш, `fatal-20261105-195024.txt`, пустая `textures.sqlite`, пустые `Mods/Projects/Output`), `docs/evidence/lineup5_2026-11-01/` | 75 КБ | `src/.work` не отслеживается и не игнорируется; `src/TLOUKIT_Data` — данные, созданные запуском из исходников без `TLOUKIT_DATA_DIR`, а не рабочий каталог владельца | **Средний:** убедиться, что `src/TLOUKIT_Data` не нужен для запуска из исходников |
| **A9** | `ui_evidence/` (1,9 МБ), `v3_evidence/` (1,1 МБ), `post_patch_evidence/` (772 КБ) | 3,8 МБ | `.gitignore` прямо говорит: сырьё внешнего ревью не belongs в репозиторий, пересоздаётся каждый раунд. Внутри 3 пары **байт-в-байт дублей** (`post_patch_evidence/02`=`03`, `05`=`06`, `v3_evidence/04_build_autoopen`=`04b_...after3s`) | **Высокий:** хэшами проверено — эти кадры **не дублируются** в `docs/`. Сначала перенести нужное в `docs/archive/2026-11/`, потом удалять |
| **A10** | `screenshots/` — 20 файлов, 9,2 МБ, лежит в git | 9,2 МБ | По правилу `docs/README.md` §3 в корне только README/CHANGELOG/SESSION_CONTEXT/AGENTS/EXE/_internal; разовые кадры идут в `docs/analysis`. Сейчас 2 файла удалены (`D`), 7 новых (`??`) | Не удалять, а **перенести** в `docs/archive/2026-11/` и закоммитить |
| **A11** | `_v4_check/master.json` | ~10 КБ | Побайтовый дубль `docs/analysis/v4_evidence/master_sizes.json` | Нулевой. **Сами 4 скрипта `_v4_check` оставить** — `.gitignore` прямо говорит «scripts stay» |
| **A12** | `docs/archive/2026-11/raw_weights_exporter/` | 216 КБ | Побайтовые копии `src/tests/test_raw_weights_export.py` и `src/blender_addon/tloukit_bridge/raw_mesh.py` | **Средний:** архивная история, удалять только с явного согласия |

**Итого по A: ≈ 2,2 ГБ** (основное — A3 1,4 ГБ и A1 668 МБ).

**Уже убрано прошлой уборкой, не предлагается:** `aioutput/`, `Latest source code/`,
`_internal.replaced-b`, 18 старых `dist_*`, `docs/analysis/ui_review/frozen_check*`,
`textures_v2.sqlite`, распакованное `model_replacer_936/{work,cache,extracted}`
(сейчас там только `REPORT.md`, `README.md`, `ModelReplacer.exe` и 2 тестовых psarc).

---

## B. Мёртвый код

### B1. Функции с нулём вызовов — 10 штук, 99 строк

Проверено сплошным поиском по `src/`, `docs/`, `.bat`, `.spec`: имени нет ни в
одном вызове, ни в строке, ни в `__all__`. Строки — актуальные на 10.11.

| Файл:строки | Функция | Строк | Примечание |
|---|---|---|---|
| `src/app/material_export.py:1394-1408` | `export_png` | 15 | полный экспорт одиночной текстуры, не вызывается |
| `src/app/pak_texture.py:522-526` | `missing_roles` | 5 | из плана 03.11 |
| `src/app/psarc_adapter.py:17-23` | `toc_summary` | 7 | из плана 03.11 |
| `src/app/psarc_write.py:154-176` | `write_mod` | 23 | из плана 03.11; сборка идёт через `build_psarc` + `wrap_dsar` |
| `src/app/ui_main.py:1901-1919` | `_sync_visible_subtree` | 19 | из плана 03.11 |
| `src/app/ui_main.py:2357-2364` | `_current_item_archive` | 8 | из плана 03.11 |
| `src/app/pak_edit.py:81-85` | `page_payload` | 5 | из плана 03.11 |
| `src/app/pak_edit.py:108-109` | `read_u32` | 2 | из плана 03.11 |
| `src/app/empty_state.py:72-78` | `EmptyState.set_text` | 7 | новая находка; пустые состояния задаются в конструкторе |
| `src/blender_addon/tloukit_bridge/__init__.py:52-59` | `_part_collections` | 8 | **особый случай:** в `src` вызовов нет, но она вызывается архивным `docs/archive/2026-11/ui_review_2026-11-02/test_addon.py`. Удалять только вместе с этим тестом или оставить |

Риск удаления первых девяти — околонулевой: ни один модуль не импортирует их по
имени, в `hiddenimports` их нет. `_edge_faces` из плана 03.11 уже удалён.

### B2. Неиспользуемые константы — 8 шт.

По AST: 0 обращений `Load` во всём `src`; в Python-коде имя встречается ровно
один раз — в определении. Динамического доступа (`globals()`) к ним нет.

```
src/app/character_variants.py:450  _BUILTIN_VARIANTS
src/app/export_smoke.py:14         GAME_SP        (+ устаревший комментарий «resolved at run time»: этого не происходит)
src/app/glb_validate.py:14         _NCOMP
src/app/material_map.py:81         PRIMARY_ROLES
src/app/pak_edit.py:26             HEADER
src/app/pak_texture.py:52          F_DICT
src/app/pak_texture.py:59          RECORD_BYTES
src/app/settings.py:18             APP_NAME
```

Ещё два **write-only**, не предлагаются к автоматическому удалению без решения:
`character_variants.LOAD_NOTES` (пишется в `load_from_game`, нигде не читается) и
`material_map.PRIMARY` (короткое имя, совпадает с SQL `PRIMARY KEY` — шум поиска).
`src/app/vendor/` по KB не трогаем вообще.

### B3. Неиспользуемые импорты — 29 шт.

Исключены 15 ложных `from __future__ import annotations` и все Qt-переопределения.
Разбивка: **4 в `app/`**, **3 в `app/vendor/`**, **21 в `tests/`**, **1 в `tools/`**.

```
src/app/character_variants.py:21  field <- dataclasses
src/app/glb_export.py:504         _np <- numpy
src/app/materials_dialog.py:22    Qt <- PySide6.QtCore
src/app/mods_copy.py:3            shutil <- shutil

src/app/vendor/astra_convert.py:21 collections
src/app/vendor/dsar_low.py:12     parse_psarc_toc
src/app/vendor/dsar_low.py:110    _io
   ^ по KB «vendor — побайтовые копии чужих парсеров», предлагаю НЕ трогать

src/tests/legacy_excluded/test_app.py:24             tempfile
src/tests/legacy_excluded/test_m3_export.py:7,30     hashlib, BC
src/tests/real_exe_check.py:1                        sys
src/tests/test_ellie_export_regression.py:6          json
src/tests/test_export_scenarios_regression.py:31     ArchiveSelectionIndex
src/tests/test_materials_export.py:245               QDialog
src/tests/test_no_geometry_pak_regression.py:21      pytest
src/tests/test_pak_header_probe.py:26                Archive
src/tests/test_pak_texture.py:9                      struct
src/tests/test_project_store.py:6                    pytest
src/tests/test_review_fixes_2026_11_05.py:103,224    SCHEMA, default_choices
src/tests/test_review_regressions.py:6,8,9           LocalReader, DSARReader, _split_manifest
src/tests/test_swap_f32_streams.py:10                tempfile
src/tests/verify_exports.py:3                        collections
src/tests/verify_research.py:8                       read_payload
src/tests/visible_mods_demo.py:24                    QDialog, QWidget
src/tools/verify_export_scenarios.py:19              shutil
```

### B4. Дубль в конфиге сборки

`src/TLOUKIT.spec`, строки 8 и 16: один и тот же
`app/resources/glb_position_validation.py` кладётся и в `resources`, и в `tests`.
Вторая запись — лишняя копия в каждой сборке. Остальные `hiddenimports` żyвые
(проверено по графу импортов; `QtOpenGL*` и `PIL.PngImagePlugin` нужны заморозке,
хотя явных `import` в исходниках нет).

### B5. Несобираемые тесты — `src/tests/legacy_excluded/` (5 файлов, ~30 КБ)

`conftest.py` явно исключает каталог (`collect_ignore`). README внутри честно
пишет: исполняются на импорте, пишут в чужой `C:\TLOUKIT`, держат зашитые пути
`C:\Games`, покрытия эти зоны не имеют. Кандидат: перенести в
`docs/archive/2026-11/` или удалить, оставив README с перечнем непокрытых зон.

### B6. Разовые скрипты проверок — 17 файлов, 919 строк

`src/tests/verify_*.py` (8), `visible_*.py` (4), `real_exe_check.py`,
`shots_modbuild.py`, `smoke_psarc.py`, `test_assembly_completeness_notes.py`,
`blender_import_smoke.py` (последний **живой** — лежит в `TLOUKIT.spec` `datas`,
не трогать).

Не собираются pytest (проверено: 433 теста приходят только из `test_*.py`),
ссылаются на переехавшие/отсутствующие файлы (`tests/test_app.py`,
`tests/test_m3_export.py`, `tests/visible_ellie_scenario.py`,
`app/build_version.py`). Упоминания в документах — только исторические
(`CHANGELOG`, `docs/legacy/*`, `docs/archive/2026-10/*`). Кандидат: архив или
удаление.

### B7. Мелочь

- 16 строк закомментированного кода в `src/app/` (остатки правок).
- `src/BUILD_TLOUKIT.bat` заканчивается `pause` и использует `--clean`, который
  по заметкам проекта падает на guard удаления; неинтерактивно висит. Не удалять,
  а поправить под рецепт `PRODUCT_REQUIREMENTS.md` §6 — отдельная задача.
- `src/RUN_TLOUKIT.bat` — байт-в-байт дубль корневого, но **нужен** для запуска
  из исходников (`%~dp0`). Не удалять.

---

## C. Гигиена репозитория и документации

| ID | Факт | Что предлагается |
|---|---|---|
| **C1** | `git status`: **15 изменённых, 2 удалённых, 11 неотслеживаемых**. Последний коммит `ccf951e` — вся работа 10.11 (Build mod, волосы Грейс, тесты) не в истории | **Сначала коммит**, потом любая уборка. План 03.11 требовал того же |
| **C2** | `.gitignore` не ловит `*.exe.running-*`; `screenshots/` отслеживается, хотя это разовые кадры | Добавить маску; решить судьбу `screenshots/` (A10) |
| **C3** | 6 битых ссылок — все в архивном `docs/archive/2026-11/external_review/2 GLM 5.3 CONTEXT.md`, ведут в удалённый `aioutput/` и на отчёты, реально лежащие в `docs/archive/2026-11/`. Относительных ссылок во всех 91 `.md` — 6, **все валидны** | Поправить 6 абсолютных путей или пометить файл как исторический снимок |
| **C4** | 142 упоминания несуществующих `.py` в документации (84 имени нет во всём проекте). В актуальном `docs/INPUT_INVENTORY.md` — `app/build_version.py`, `app/pak_adapter.py`, `tests/verify_bundle.py` и др. (инвентарь от 10.10) | Не удалять историю, но пометить `INPUT_INVENTORY.md` как снимок от 10.10 |
| **C5** | 7 разовых отчётов/исследований лежат в корне `docs/`, а не в `docs/archive/YYYY-MM/` (нарушение `docs/README.md` §3): `GEOMETRY_MOD_RECOVERY_2026-10-27`, `MATERIALS_RESEARCH_2026-10-27`, `RESEARCH_2026-10-27_COMMUNITY_MODS`, `RESEARCH_MATERIAL_PARAMS`, `HANDOFF_2026-11-03_MOD_BUILD`, `UX_REVIEW_2026-11-06`, `UX_REVIEW_2026-11-07_v3` | Перенести в архив **только после проверки ссылок**: на них ссылается `docs/README.md` и `CHANGELOG` |
| **C6** | Полных дублей `.md` и `png` между `docs/`, корнем и архивом нет (проверено sha256), кроме A11/A12. `docs/analysis/` — 9 подпапок, все ноябрьские, `before/after` пары являются доказательствами | Не трогать |

---

## D. Что НЕ мусор (ложные срабатывания, проверено)

- `Canvas.initializeGL` / `paintGL` / `mouseDoubleClickEvent` — переопределения Qt,
  вызываются фреймворком, не из нашего кода.
- Классы `Test*` в `test_*.py` — pytest собирает их по имени (433 теста).
- `src/app/vendor/dsar_low.py` — живой, импортируется в `archive_io.py`.
- `src/blender_addon/tloukit_bridge/raw_mesh.py` — живой, `from . import raw_mesh`.
- `app/resources/export_blend_scene.py` — не импортируется, но копируется в
  сборку и исполняется внутри Blender (`TLOUKIT.spec` `datas`).
- `app/vendor/pak_low.py::BitReader.readUByte/readInt/readFloat/readHalf` — не
  вызываются, но это побайтовая копия чужого парсера; по KB не трогаем.
- `src/tools/blender_mcp_client.py` / `blender_mcp_start.py` — 0 упоминаний в
  docs, но это рабочий агентский инструмент для Blender MCP (сокет 9876).
- `hiddenimports` `PySide6.QtOpenGL*`, `PIL.PngImagePlugin` — нужны PyInstaller.
- `data/`, `src/tests/fixtures/`, `ASTRA ULTRA HIGH OUTPUT/`, `comunity mods/`,
  `my_projects/`, `docs/evidence/`, `TLOUKIT_Data/Projects`,
  `TLOUKIT_Data/Mods/Source`, `TLOUKIT_Data/State/textures.sqlite` (3,56 ГБ) —
  по правилам «не трогать без отдельного подтверждения».

---

## Порядок, если подтвердите

1. **Коммит** текущего рабочего дерева (C1) — до любого удаления.
2. Удаление только по тем ID, которые назовёте; A9/A10 сначала перенос кадров.
3. Удаление мёртвого кода B1–B4 (кроме `vendor/` и `_part_collections` без
   отдельного слова).
4. `cd src && .venv\Scripts\python.exe -m pytest tests\ -q` — ожидаемо
   **432 passed, 1 skipped, 26 subtests**; после удаления тестовых скриптов B5/B6
   число не должно измениться (они и так не собираются).
5. Отчёт по факту: что удалено, сколько освобождено, результат тестов.

**Формат ответа владельца:** например «подтверждаю A1 A2 A5 A6 A7 A11, B1 (без
addon) B3 (кроме vendor) B4, C1 C2; остальное оставить».
