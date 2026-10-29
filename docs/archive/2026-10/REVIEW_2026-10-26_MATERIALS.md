# TLOUKIT — материалы и текстуры: замеры, реализация, проверка (2026-10-26)

Продолжение `docs/REVIEW_2026-10-26_CONTINUED.md`. Всё ниже разделено на
**проверено запуском** (есть команда/файл/скриншот) и **прочитано в коде**.
Данные — реальные файлы игры (`...\The Last of Us Part II\build\pc\main`),
реальный каталог `TLOUKIT_Data\State\textures.sqlite` (3,68 ГБ),
реальный экспорт пользователя и новый экспорт, сделанный этим кодом.

---

## 0. Короткий ответ

| Вопрос | Ответ |
|---|---|
| Почему модель белая? | Сборка `models/*.glb` вообще не проходила стадию материалов (30 материалов `*_preview`, 0 текстур). У деталей материалы были, но roughness не подключался, а у «лишних» 9 preview-материалов не было ни одной карты. |
| 1K — потолок или ошибка выбора? | **Потолок.** Для лица Элли в игре максимум 1024×1024 (BC1/BC4/BC5, 11 мипов, мастер в `texturedict3/common-dict.pak`). 2048 у персонажей есть только у части костюмов; 4096 — только 446 арт-путей, и это небо/фоны 4096×2048. |
| Что было не так с каналами? | Игра пакует **R=roughness, G=AO, B=metalness**. Старый код кладл в `metallicRoughnessTexture` яркость всей карты — то есть в основном AO. |
| Что сделано | Единый построитель материалов (glTF PBR), пересборка массива материалов вместо bolt-on, аугментация сборок, политика «максимум доступного» с опциональным потолком, манифест с источником каждой карты. |
| Проверено | 173 passed / 1 skipped / 3 errors (те же 3 — отсутствующие Ellie-фикстуры; skip — живой тест без `TLOUKIT_LIVE_MATERIALS=1`), Khronos 0 errors / 0 warnings на 10 файлах, рендер в Blender 5.2.3 до/после. |

---

## 1. Замер 1 — что реально лежит в игре (проверено)

Скрипт: `.work/materials_2026-10-26/measure_textures.py` (read-only по каталогу).

Каталог: **718 421** запись текстур, **1 460 402** биндинга, **15 052** источника.
Из них **14 994** указывают на старый путь `C:\Games\...` (файлов нет), живых
источников — **87**. Это не ломает выбор текстур: мастера лежат в
`texturedict3`, а они проиндексированы по живому пути Steam. Проверено:
без живой копии остались **19 биндингов из ~255 000** (0,0 %).

### 1.1 Разрешения по ролям (максимум, доступный для арт-пути биндинга)

| Роль | Всего | 2048 | 1024 | 512 | 256 | ≤128 |
|---|---:|---:|---:|---:|---:|---:|
| BaseColor | 101 573 | 2 048 | 80 299 | 17 155 | 1 512 | 556 |
| Normal | 97 910 | 1 100 | 78 148 | 17 180 | 767 | 703 |
| Roughness | 9 617 | 157 | 7 217 | 2 193 | 49 | 1 |
| AO | 10 738 | 11 | 7 329 | 2 764 | 599 | 32 |
| Transparency | 18 825 | 73 | 14 755 | 3 186 | 769 | 42 |

### 1.2 Все арт-пути (лучшая копия)

`1024²` — 26 412, `512²` — 13 329, `256²` — 8 999, `2048²` — 2 019,
`4096×2048` — 446 (небо/фоны), `64²` — 1 166 (инлайн-заглушки).

### 1.3 Элли

`2048²` — 52 пути (spacesuit, часть курток), `1024²` — 456, `512²` — 70,
`256²` — 13, `128²` — 2.

Лицо (`objects/characters/ellie/textures/ellie-head-*`):

| Карта | Размер | Формат | Мипы | Источник |
|---|---|---|---|---|
| `ellie-head-seattle-color` | **1024×1024** | BC1 | 11 | `common.psarc!texturedict3/common-dict.pak` |
| `ellie-head-roughness` | 1024×1024 | BC4 | 11 | тот же словарь |
| `ellie-head-ao` | 1024×1024 | BC4 | 11 | тот же словарь |
| `ellie-head-smooth-normal` | 1024×1024 | BC5 | 11 | тот же словарь |

Инлайн-копии в `actor97/ellie-head.pak` — **64×64, 7 мипов** (заглушки).
Старый выбор брал максимум, поэтому у деталей уже были 1024; у сборки
материалов не было вообще.

**Вывод:** 4K лица в игре нет. Требование «максимальное качество» выполнено:
берётся мастер из словаря, а не 64×64 из PAK.

---

## 2. Замер 2 — копии одного арт-пути и почему выбирается эта (проверено)

Для `art/objects/characters/ellie/textures/ellie-head-seattle-color`:

| Размер | Формат | Мипы | Где | Живой |
|---|---|---|---|---|
| 1024×1024 | BC1 | 11 | `common.psarc!texturedict3/common-dict.pak` | да |
| 64×64 | BC1 | 7 | `common.psarc!actor97/ellie-head.pak` | да |
| 64×64 | BC1 | 7 | `sp-common.psarc!actor97/ellie-farm-head.pak` и ещё 5 PAK | нет (старый путь) |

Правило выбора: максимум `width×height`; при равенстве — мастер из
`texturedict*` (больше мипов); мёртвые источники отбрасываются.
В манифесте у каждой карты теперь есть `source_kind` (`dict`/`inline`),
`source`, `virtual_path`, `canon`, `width`, `height`, `format`, `mips`.

---

## 3. Замер 3 — что было в реальном экспорте пользователя (проверено)

`TLOUKIT_Data/Output/Game/common--1793012504-76800c/assets/GLB`:

| Файл | Меши | Материалы | Текстур | Что подключено |
|---|---:|---:|---:|---|
| `models/Ellie_Default_LOD0.glb` | 30 | 30 | **0** | ничего, все `*_preview`, baseColorFactor 0.57/0.59/0.62 |
| `parts/LOD0/ellie-head.glb` | 9 | 17 | 23 | baseColor у 8, normal у 7, occlusion у 5, **roughness 0** |

9 «preview»-материалов в голове — не ошибка распознавания: это остатки
исходного GLB, которые bolt-on не удалял (он добавлял новые материалы рядом).
Blender показывает их в списке, хотя геометрия ими не пользуется.

---

## 4. Замер 4 — как на самом деле упакованы каналы (проверено)

Скрипт: `.work/materials_2026-10-26/` (пробы каналов, корреляции).

1. Один и тот же арт-путь `...-roughness.tga` приходит и в
   `g_tNdFetchRoughness01Map`, и в `g_tNdFetchPack_RO_AO_ME_01Map`.
   Корреляция R-канала pack-карты с отдельной roughness-картой = **1.000**
   на `aqu-air-compressor-b` и `aqu-boat-engine`.
2. Нож (`objects/weapons/knife-hunting/...`): B-канал mean 0.456, std 0.421,
   p50 0.631 — бимодальное распределение (клинок 1.0, рукоять 0.0).
   Это **metalness**. G-канал mean 0.943, средний градиент 0.0044 против
   0.018 у R — гладкий и светлый, это **AO**.
3. `Pack_AO_GN` (без токена `RO`): R mean 0.740, p99 1.0 — это AO;
   G (mean 0.42) — неопознанный канал, мы его **не** подставляем.
4. `Pack_RO_AO_HT` и `Pack_RO_AO_ME_GN`: R/G те же, B у HT — height,
   у ME — metalness; лишние токены (`GN`, `HT`, `TL`) игнорируются.

Отсюда правило: `RO → Roughness(R)`, `AO → AO(G, или R без RO)`,
`ME → Metalness(B)`. glTF требует G=roughness, B=metalness, R=occlusion —
каналы пересобираются в отдельные PNG.

Дополнительно: `g_tNdFetchSkinRoughness01/02Map` (BC4) — roughness кожи,
раньше был `UNKNOWN`, поэтому у лица не было roughness вообще.
Слотов `*Emissive*`/`*Glow*` в 1,46 млн биндингов **нет** — emissive
не выдумывается.

---

## 5. Что реализовано

### A. Единый построитель материалов — `src/app/material_map.py` + `material_export.py`

Для каждого меша:

* `baseColorTexture` (sRGB), при наличии `Transparency01` — альфа в baseColor,
  `alphaMode` MASK (волосы/ресницы/брови) или BLEND (слёзы/стекло),
  `alphaCutoff 0.5`;
* `metallicRoughnessTexture`: R=255, **G=roughness**, **B=metalness**
  (из pack-карты или из отдельной roughness; нет metalness → B=0);
* `occlusionTexture`: R=AO, strength 1.0;
* `normalTexture`: PNG RGB, конвенция проверяется данными, при
  недоказуемости остаётся stored (glTF/OpenGL);
* `emissiveTexture` — только если слот реально есть (в игре нет);
* `doubleSided=true` (у игры много односторонних карт одежды/волос;
  выключение даёт дыры — оставлено включённым осознанно);
* материалы **пересобираются**: старые `*_preview` удаляются, а не остаются
  рядом; у меша без текстур — один серый материал с причиной в `extras`.

Каждая карта пишется и в GLB, и в `Textures/<материал>/<роль>.png`
(baseColor.png, roughness.png, metalness.png, occlusion.png,
metallicRoughness.png, alpha.png, iris.png) — для правки.

### B. Сборки персонажей

`ui_main`: опубликованная сборка `models/<Set>.glb` внутри одного архива
раньше не попадала в цели материалов (в `char_targets` шли только
кросс-архивные наборы). Теперь в цели попадают **все** опубликованные GLB,
включая сборки; для кросс-архивных — объединение архивов-владельцев.

### C. Политика разрешений

По умолчанию — **максимум доступного** (как в игре). В диалоге экспорта
появился список «Texture resolution»: Maximum / ≤4096 / ≤2048 / ≤1024 / ≤512.
Ограничение только уменьшает уже выбранную карту (пропорционально), а в
манифесте пишутся `texture_policy`, запрошенный потолок, выбранный размер и
источник.

### D. Универсальность

Нет привязки к Элли/Джоэлу: правила выведены из имён fetch-слотов
(`material_map.slot_plan`), материалы берутся из дескриптора шейдера и
биндингов каталога. Неизвестный слот → `unresolved` с причиной, а не
случайная текстура. Слои `BaseColor02..06`, `Normal02..06`,
`LinearBlend`, `Threshold`, `g_tLm*` (lightmap) сознательно не считаются
основными: это кровь/грязь/макияж/свет, а не база материала.

### E. Проверка

* `tests/test_material_slot_map.py` — правила каналов (13 тестов вместе с builder).
* `tests/test_material_builder.py` — реальный PAK `data/vanilla_stage/ellie-arms.pak`:
  материалы заменяются, а не добавляются; у textured-материала есть
  baseColor + metallicRoughness + normal + occlusion; unresolved имеет причину.
  Живой тест лица (`LiveFaceMaterialTests`) включается
  `TLOUKIT_LIVE_MATERIALS=1` и проверяет на установленной игре, что у материала
  лица BaseColor = 1024×1024 из `texturedict3`; на этой машине — **4 passed**.
* E2E через настоящий `Main._do_export_assets` (offscreen): вариант
  «Ellie — Default», 9 PAK, `lod0`, materials=True.
* Blender 5.2.3 headless: рендер головы и полной сборки до/после.

---

## 6. Результат E2E (проверено)

Новый экспорт: `TLOUKIT_Data/Output/Game/common--1793014552-c5c482/`.

| Показатель | Было | Стало |
|---|---:|---:|
| `models/Ellie_Default_LOD0.glb` материалы | 30 preview / 0 текстур | **30 материалов, 62 изображения, 104 карты** |
| `parts/LOD0/ellie-head.glb` материалы | 17 (9 preview) | **9 (0 preview), 22 изображения** |
| Каналы лица | baseColor, normal, occlusion | **baseColor + roughness + AO + normal, все 1024** |
| Карт всего (7 GLB) | 60 | **208** |
| Материалов textured / unresolved | — | **56 / 4** |
| Неразрешённых слотов | — | **984, все — layer/mask** (кровь, грязь, макияж, wetness) |
| Khronos Validator | — | **0 errors / 0 warnings** на 10 файлах |
| Размер сборки | 10,3 МБ | 57,0 МБ (PNG-текстуры внутри) |

Неразрешёнными остались ровно два материала, и это честно:
`scrunchy` (у резинки нет диффузной карты в данных) и `tear_fma`
(у слёзной плёнки только Normal02 + LinearBlend02 — не базовые слоты).

Рендеры: `.work/materials_2026-10-26/render_after_full.png` (полная фигура),
`render_after_head.png`, `render_before_head.png`, `compare_normals.png`.

---

## 7. Что осталось непроверенным / ограничения

* GUI на реальном экране пользователя: диалог проверен offscreen
  (скриншот `.work/materials_2026-10-26/dialog.png`), но не мышью.
* Полный экспорт `sp-common` (3102 PAK) с материалами не прогонялся.
* **Радужка**: игра компонует iris на UV2; в glTF одна baseColor-текстура,
  поэтому радужка выгружается отдельным `iris.png`, а глаз в Blender
  остаётся со склерой. Это ограничение формата, не потеря данных.
* **Конвенция нормалей**: численный тест на плотной голове не различает
  конвенции (margin 0.0 — карта кодирует поры, а не наклон треугольников).
  Сделан A/B-рендер stored vs flip: stored даёт ожидаемое направление
  блика на переносице, flip — «вдавленные» поры. Оставлено stored,
  в `extras.tloukit.normal` пишется `proven: false` и пояснение.
* `doubleSided=true` для всех материалов — сознательный перестраховочный
  выбор; в игре часть карт односторонняя.
* Слои крови/грязи/макияжа не применяются: для них нужен блендинг нескольких
  карт по маскам, которого нет в glTF PBR. Они перечислены в `unresolved`.

---

## 8. Изменённые файлы

| Файл | Что |
|---|---|
| `src/app/material_map.py` | **новый**: слот → роль/канал, с доказательствами в docstring |
| `src/app/material_export.py` | построитель материалов, пересборка массива, манифест, `tex_cap` |
| `src/app/ui_main.py` | сборки в цели материалов, `tex_cap`, разбивка unresolved, notes |
| `src/app/export_dialog.py` | список «Texture resolution» |
| `src/tests/test_material_slot_map.py` | **новый** |
| `src/tests/test_material_builder.py` | **новый** |
| `src/tests/test_materials_export.py` | проверка `texture_cap` |
| `src/tests/test_ui_state_guards.py` | фейк принимает новый kwarg |

EXE: SHA-256 `86d9b800e1bd08a060f3e43b3f9d582fb2723638b3b1314e5fe70aa61ab03d1b`
(бэкап прежнего — `TLOUKIT.exe.bak-2026-10-26-materials`).

---

## 9. Как проверить руками

1. Запустить `TLOUKIT.exe`.
2. Filters → Character / Variant → «Ellie — Default».
3. Export Assets → LOD0 only → «All materials for selected PAKs» →
   Texture resolution: Maximum available → Start export.
4. Открыть `TLOUKIT_Data/Output/Game/<common--…>/assets/GLB/models/Ellie_Default_LOD0.glb`
   в Blender. В Material Preview лицо, куртка, рюкзак и джинсы должны быть
   текстурированы; в списке материалов не должно быть `*_preview`.
5. Рядом лежит `Textures/<материал>/` с PNG (baseColor, roughness,
   metallicRoughness, occlusion, alpha) — их можно править и переподключить.
6. `material_manifest.json` / `extras.tloukit` показывают, откуда взята
   каждая карта и почему что-то осталось серым.
