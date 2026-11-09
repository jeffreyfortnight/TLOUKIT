# TLOUKIT — состояние проекта и передача в новую сессию

**Обновлено:** 2026-11-08. **Язык:** русский. Владелец — vibe coder.
**Правила работы:** `AGENTS.md`. **Карта документов:** `docs/README.md`.
**История:** `CHANGELOG.md` (свежее сверху). **Факты:** `docs/KNOWLEDGE_BASE.md`.

---

## 1. Что сейчас работает

- **Четыре раздела:** Characters (образ → превью → экспорт), **Library**
  (бывший Outfits: Game exports + Built mods), **Mod Build** (редактор модов),
  **Archives** (сырые PSARC/PAK).
- **Рабочая сборка:** `TLOUKIT.exe` + `_internal` в корне, собрана 08.11
  (`dist_2026-11-08_v5`, exe 5.98 МБ, после проверки удалена как дубль;
  предыдущий exe — `backups/TLOUKIT_before_preview_fix_2026-11-08.exe`).
- **Тесты:** проверено 09.11 — **410 passed, 1 skipped, 26 subtests** (48 с).
  Проверять командой, а не по памяти:
  `cd src && .venv\Scripts\python.exe -m pytest tests\ -q`. Процесс может
  завершиться известным teardown-сегфолтом `0xC0000005` — это не провал тестов.
- **Превью (09.11):** рендер переписан на OpenGL 3.3 core — PBR GGX, карта
  теней 2048² с PCF, студийное окружение SH9, ветка кожи (мягкий терминатор,
  рассеянный член по albedo), AgX. `Studio light` по умолчанию выключен и
  запоминается в `preview_studio`. Проверка без GUI —
  `src/tools/preview_snapshot.py` (`--closeup`, `--yaw`), кадры —
  `docs/analysis/preview_2026-11-09/`. Правила и грабли — §7 KB.
- **Метка экспорта (09.11):** белый кружок слева от имени в Characters, если у
  образа уже есть файлы; набор считается по путям проекта и `Output/Game`,
  пересканируется при входе в раздел (удалённые файлы снимают кружок).
- **Gore-материалы (09.11):** белые меши Bloater/Stalker — ошибка экспорта;
  альбедо берётся из слоя `g_tNdFetchBaseGoreDecalBaseColorMap`
  (`material_export.gore_base_layer`). Кадры —
  `docs/analysis/fixes_2026-11-09/`.
- **Животные (09.11):** `dc1/look2/animals.bin` → 152 варианта (`kind="animal"`)
  внизу списка: Horse 88, Dog 19, Bird 15, Cat 6, Sheep 6 и т.д.
- **Превью (09.11):** волосы — Kajiya-Kay (`uHairAxis`, по умолчанию V);
  SSAO — prepass + 16 сэмплов + blur, только в studio-режиме.
- **Mod Build v4:** открытие мода отделено от фонового чтения (токены,
  `_preload_mod` / `_activate_mod`); пути в настройках переносимы
  (`portable_paths.py`).
- **Library:** пустые состояния (`empty_state.py`), переименование Outfits →
  Library; внутренние имена и ключ `workspace` не менялись.
- **Текстуры:** заглушка 64×64 из pak'а не показывается и не экспортируется;
  превью/Extract PNG берут мастер из каталога; три состояния слота
  (`indexed`, `pak-only`, `unknown`). Правило — `docs/KNOWLEDGE_BASE.md` §4.2.
- **Проекты:** `TLOUKIT_Data/Projects/<Персонаж>_<Образ>/` (`project.json`,
  `source/`, `blender/`, `textures/`, `build/`). Сейчас два проекта:
  `Ellie_Ellie - Default`, `Ratking_Ratking - Bloater 01`.
- **Моды:** `TLOUKIT_Data/Mods/Source` (DinaNude, EllieAsylum,
  ellie_nude_vanilla). Индекс текстур — `TLOUKIT_Data/State/textures.sqlite`
  (~3,55 ГБ), строится долго; не удалять без готовности ждать переиндексацию.

## 2. Что открыто

1. **UI-полировка** — дизайн-система, состояния, доступность, шорткаты.
   Текущие кадры: `docs/analysis/ui_pass_2026-11-08/`; живая проверка v4 —
   `docs/analysis/v4_evidence/`.
2. **Собственные копии общих текстур при сборке мода** — замена текстуры пока
   меняет и другие материалы с тем же ключом; нужна правка таблицы item'ов.
3. **`sim*_hair_cloth` не анимируются** — cloth-симуляции в экспорте нет,
   геометрия статична (`docs/SKELETON_2026-10-29.md` §8).
4. **3 сабмеша `shorts_p0`** в модовой куртке — индексный буфер не проходит
   проверку; без правила формата не трогать.
5. **Анимации** — отдельный будущий этап, не начат.
6. **«Два капюшона» у `ellie-seattle-yellow`** — это данные игры, не ошибка.

## 3. Что не трогать

- Оригиналы игры и `ASTRA ULTRA HIGH OUTPUT/` — только чтение.
- `TLOUKIT_Data/Projects`, `TLOUKIT_Data/Mods/Source`,
  `TLOUKIT_Data/State/textures.sqlite` — данные владельца.
- `data/` и `src/tests/fixtures/` — тестовые фикстуры; без них тесты скипаются.
- `comunity mods/`, `my_projects/`, `docs/evidence/` — эталоны/история; удалять
  только по отдельному подтверждению.

## 4. Где что лежит

| Что | Где |
|---|---|
| Запуск | `TLOUKIT.exe` + `_internal\`, `RUN_TLOUKIT.bat` |
| Код | `src\app\main.py` → `ui_main.Main` |
| Тесты | `src\tests` |
| Инструменты | `src\tools`, `src\blender_addon` |
| Сборка | `src\TLOUKIT.spec`, `src\BUILD_TLOUKIT.bat` |
| Фикстуры | `data\vanilla_stage`, `data\mod`, `src\tests\fixtures` |
| Документация | `docs\README.md` |
| История решений | `CHANGELOG.md` |

## 5. Что сделано при уборке 08.11

- Удалены: `_v4_check/data` и отчёты, `src/build_*`, `src/dist_2026-11-08_v4b`,
  `aioutput`, `Latest source code` + zip, старые `backups` (оставлены последняя
  полная пара, предыдущий exe и исходники перед v3), пустые папки.
- Перенесено в `docs/archive/2026-11/`: `POST_PATCH_RESULTS.md`,
  `V3_TEST_RESULTS.md`, `CLEANUP_PLAN_2026-11-03.md`,
  `RESEARCH_BRIEF_MCP_SKILLS_2026-10-30.md`, старые кадры UI-ревью 02.11,
  старые рендеры и аудиты.
- Снимок `Latest source code/` **не хранится**: собирается по команде по
  рецепту `docs/PRODUCT_REQUIREMENTS.md` §6, когда нужен zip для внешнего чата.
- ASTRA, `comunity mods`, `my_projects`, `docs/evidence` **не удалялись**.

## 6. Следующий шаг

Тени и кожа сделаны (09.11), превью больше не «глина» и не «пластик». Что
осталось по превью — по желанию владельца, не начато:

1. **Волосы как анизотропия (Kajiya-Kay).** Сейчас у волос широкий блеск, но
   нет настоящего направления пряди: в GLB нет TANGENT, а вывести его из UV
   можно только угадав ось атласа. Нужен либо tangent в экспорте, либо
   проверка на нескольких атласах — без этого получится «примерно».
2. **Экранное затенение (SSAO).** Карта AO есть и работает, но контактных
   затемнений между рукой и курткой, ремнём и спиной она не даёт.
3. **Кадрирование** — 45° FOV на близком плане даёт широкоугольное лицо;
   эталон снят длиннофокусным объективом.

Перед началом — `AGENTS.md` + этот файл; дальше открыть только главу
`docs/README.md` по теме задачи. После работы — обновить этот файл, добавить
запись в `CHANGELOG.md`, прогнать тесты.
