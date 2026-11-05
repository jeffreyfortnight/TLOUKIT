# Отчёт: экспортёр скининга с более чем 4 влияниями на вершину

Задача из `my_projects/brief_raw_weights_exporter.md`. Ниже — что изменено,
какой формат выбран и чем это проверено. Все правки лежат только в этой папке
(`incoming/raw_weights_exporter/`), рабочие файлы проекта не тронуты.

## 1. Что сделано, по файлам

### `src/blender_addon/tloukit_bridge/raw_mesh.py` — новый файл

Формат `.tloumesh` и вся экспортная логика, вынесенная из оператора в чистые
функции (только numpy + stdlib, без bpy). Поэтому отрицательный тест — обычный
unit-тест, а не headless-Blender.

| функция | что делает |
|---|---|
| `collect_influences(per_vertex, group_names)` | группы вершин → `joints (nv,8) u32` + `weights (nv,8) f32`: вес > 1e-6, по убыванию, максимум 8, нормировка к 1 (та же политика, что «Limit influences»); считает `clipped` и `unweighted` |
| `resolve_joint_map(names, bone_index)` | имена групп → `[[имя, source_bone_index], …]`; отсутствующий `source_bone_index` → `RawExportError` со списком групп; кость ≥ 1024 → отказ |
| `write_tloumesh(path, meshes)` | контейнер: magic + версия + JSON-заголовок + blob; проверяет формы/нормировку/индексы; пишет через временный файл и `os.replace` |

### `src/blender_addon/tloukit_bridge/__init__.py` — изменён

- **Новый оператор `tloukit.export_raw`** («Export raw weights (8 max)» —
  отдельная кнопка в панели Build под существующей `Export`). Выбран отдельный
  оператор, а не чекбокс: два разных файла с разными ограничениями не должны
  переключаться незаметно, а `selection.glb` остаётся ровно таким, как был.
- `_export_meshes(context)` — общий выбор мешей (помеченные → выделенные →
  активный). Им пользуются оба оператора, поэтому набор объектов в `.glb` и
  `.tloumesh` всегда одинаковый.
- `_raw_record` собирает меш: extras (шесть свойств Bridge), позиции, UV0/UV1,
  индексы, веса; `_mesh_arrays` — геометрия; `_bone_index_map` — `source_bone_index`
  с костей арматуры (как у импортёра glTF: узел скелета → кость); `_export_mesh_data`
  печёт модификаторы так же, как `export_apply` в glTF-экспортёре (armature
  исключается).
- Версия аддона 0.2.2 → 0.2.3.

### `src/app/game_mod.py` — изменён

- `read_raw_mesh(path)` — читатель `.tloumesh`; возвращает **тот же список**, что
  `read_glb_targets`: `[dict(name, prims=[{pos, uv0, uv1, joints, weights, indices}],
  extras, joint_map)]`. В брифе подпись `-> dict`, но `read_glb_targets` возвращает
  список целей (в файле их может быть несколько) — форма повторена один в один,
  иначе `build_mod` пришлось бы разветвлять.
- `read_raw_header(path)` — только заголовок (для UI-сканирования, без чтения
  многомегабайтного blob).
- `read_targets(path)` — выбор читателя по расширению; `build_mod` теперь зовёт его.
- `read_glb_targets` для `.tloumesh` делегирует в `read_raw_mesh` — так остаются
  рабочими существующие вызовы (`--build-mod` в `main.py` считает цели для
  проверки `--multi` именно через неё). Сам `main.py` не менялся.
- `swap_submesh`, `merge_prims`, quantise/patch/encode — **не тронуты**.

### `src/app/outfits_view.py` — изменён

- `_bridge_targets` понимает `.tloumesh` (читается только заголовок; blob не
  читается — сканирование проходит по десяткам файлов).
- `_default_glb` и `_matching_bridge_glb` ищут и `**/selection.tloumesh`.
- Диалоги выбора файла: фильтр `TLOUKIT Bridge export (*.glb *.tloumesh)`,
  тексты предупреждений обновлены.
- `Materials…`: если выбран `.tloumesh`, цель читается новым читателем
  (требуется ровно одна цель — у raw-контейнера нет выбора узла).

### `src/tests/test_raw_weights_export.py` — новый файл

7 тестов, см. §4.1.

## 2. Формат `.tloumesh`

```
смещение  размер  что
0         8       magic  b"TLOUMESH"
8         4       version u32 LE = 1
12        4       json_len u32 LE
16        N       JSON-заголовок, UTF-8, дополнен пробелами до кратности 8
16+N      M       blob: массивы, offset в заголовке — от начала blob
```

Заголовок — реальный файл из §4.2 (у того меша был только UV0, поэтому `uv1`
отсутствует; второй слой лёг бы между `uv0` и `joints`, а `source_path` /
`tloukit_replaces` пишутся, только если свойство есть у объекта):

```json
{"format": "tloumesh", "version": 1, "generator": "TLOUKIT Bridge 0.2.3",
 "max_influences": 8, "blob_bytes": 2838,
 "meshes": [{"name": "test_mesh",
             "extras": {"tloukit_part": "test_mesh", "source_pak": "ellie-body.pak",
                        "source_submesh": 0, "source_lod": 0},
             "nv": 33, "ni": 33,
             "joint_map": [["bone_0", 70], ["bone_1", 71], … ["bone_7", 77]],
             "arrays": {"pos":     {"dtype": "<f4", "shape": [33, 3], "offset": 0,    "nbytes": 396},
                        "uv0":     {"dtype": "<f4", "shape": [33, 2], "offset": 396,  "nbytes": 264},
                        "joints":  {"dtype": "<u4", "shape": [33, 8], "offset": 660,  "nbytes": 1056},
                        "weights": {"dtype": "<f4", "shape": [33, 8], "offset": 1716, "nbytes": 1056},
                        "indices": {"dtype": "<u2", "shape": [33],    "offset": 2772, "nbytes": 66}},
             "stats": {"source_vertices": 24, "max_used": 8, "clipped_vertices": 0}}]}
```

- `joints` — **номера слотов**, а не индексы костей: слот `i` соответствует
  `joint_map[i]`, и `joint_map[i][1]` — игровой `source_bone_index`. Так форма
  результата совпадает с glTF (`JOINTS_0` + `skins[].joints`) и `swap_submesh`
  работает без единой правки. Порядок пар в `joint_map` задаёт нумерацию слотов
  (отсортирован по имени группы — детерминированно).
- `uv0`/`uv1` отсутствуют в `arrays`, если у меша нет такого UV-слоя; читатель
  тогда отдаёт `None`, как GLB-читатель при отсутствии `TEXCOORD_n`.
- Массивы выровнены по 4 байта, `offset`/`nbytes` проверяются читателем.

## 3. Решения, которые стоит знать

1. **Y-up и V.** Позиции пишутся той же свёрткой, что делает glTF-экспортёр
   (`(x, y, z) → (x, z, −y)`), а V переворачивается (`1 − v`) — иначе текстуры
   зеркалятся. Проверено сравнением с GLB: позиции и UV каждого угла совпали
   бит-в-бит (см. §4.3).
2. **Разрез по UV.** glTF хранит один UV на вершину, поэтому экспортёр разбивает
   вершину на UV-шве. Raw-экспорт делает тот же разрез (ключ — исходная вершина
   + UV0 + UV1), иначе на шве остался бы один произвольный UV и текстура «поехала»
   бы. Веса переезжают вместе с вершиной (`vertex_of`).
3. **Больше 8 влияний** обрезается по весу (политика Limit influences) и
   **считается**: `stats.clipped_vertices` попадает в отчёт панели Weights
   («, N clipped to 8»). Молчаливого отбрасывания нет, но и отказа нет — 9+
   влияний в формате не выразить.
4. **Нет `source_bone_index`** у группы с весом → экспорт **отказывает** целиком
   (ничего не пишется) и перечисляет группы. Так же отказывают: вершина без
   весов (нельзя честно записать «сумма = 1»), кость ≥ 1024, > 65 535 вершин
   после разреза, ненормированные веса.
5. **Модификаторы.** При включённом «Apply modifiers» пекутся все, кроме
   armature, — как `export_apply` в glTF. Иначе оба экспорта пишут базовый меш.
6. `MAX_INFLUENCES = 8` — ограничение **формата**, а не писателя pak'а:
   `swap_submesh` принял бы и больше. Поднять планку = изменить константу и
   версию формата.

## 4. Как проверялось

### 4.1 pytest

Базовая линия снята на точной копии дерева **без** моих правок (зеркало проекта,
`docs/`, `data/`, `my_projects/` — junction'ы, `src` — копия):

```
314 passed, 1 skipped, 26 subtests passed in 50.34s
```

С правками:

```
321 passed, 1 skipped, 26 subtests passed in 44.40s
```

(`321 = 314 + 7` новых; 1 skipped — тот же, что и в базовой линии.)

Новые тесты:

```
tests/test_raw_weights_export.py::test_tloumesh_roundtrip_keeps_every_array PASSED
tests/test_raw_weights_export.py::test_tloumesh_without_second_uv_reports_none PASSED
tests/test_raw_weights_export.py::test_reader_rejects_a_foreign_or_future_file PASSED
tests/test_raw_weights_export.py::test_collect_influences_keeps_the_strongest_eight PASSED
tests/test_raw_weights_export.py::test_group_without_source_bone_index_is_an_export_error PASSED
tests/test_raw_weights_export.py::test_writer_refuses_weights_that_are_not_normalised PASSED
tests/test_raw_weights_export.py::test_build_mod_from_tloumesh_keeps_six_and_eight_influences PASSED
```

Последний — сквозной: `collect_influences` → `write_tloumesh` → `read_raw_mesh`
→ `build_mod` на фикстуре `data/vanilla_stage/ellie-body.pak`, с обратным
декодированием `maps`/`pool` из собранного pak'а.

### 4.2 headless Blender 5.2.3

Сцена: арматура из 8 костей с `source_bone_index` 70…77, меш 24 вершины
(вершины общие для треугольников) плюс одна «свободная» вершина без граней и
весов, UV0 с намеренным швом, у чётных вершин 6 групп, у нечётных 8.

```
blender.exe --background --factory-startup --python step_b_blender.py -- points.json out src/blender_addon
[TLOUKIT] raw weights -> …\out\selection.tloumesh (3742 B) | test_mesh: 33 verts, 11 tris, 8 joints, max 8 inf
[step-b] export_raw -> {'FINISHED'}
22:06:42 | WARNING: There are more than 4 joint vertex influences.The 4 with highest weight will be used (and normalized).
[step-b] export_selection -> {'FINISHED'}
[step-b] verts 25, loops 33
```

Предупреждение glTF-экспортёра в том же прогоне — ровно то ограничение, которое
обходит новый путь. 24 вершины → 33 после UV-разреза, как и должно быть.

В сцене есть «свободная» вершина без весов и без граней (25 вершин в меше):
экспорт из-за неё не падает — в файл она не попадает (33 вершины после разреза
от 24 использованных), а проверка «вершина без весов» смотрит только на
использованные.

Отказ (у `bone_1` намеренно нет `source_bone_index`):

```
[TLOUKIT] raw export refused — nothing was written | 1 vertex group(s) have no
source_bone_index on the armature: bone_1. Every weighted group must name a bone
of the game skeleton; a GLB import carries source_bone_index on each bone, a
hand-made rig does not
```

Каталог вывода после отказа пуст — файл не создан.

### 4.3 GLB против `.tloumesh` на одном и том же меше

```
extras GLB      : {'source_lod': 0, 'source_pak': 'ellie-body.pak', 'source_submesh': 0, 'tloukit_part': 'test_mesh'}
extras tloumesh : {'source_lod': 0, 'source_pak': 'ellie-body.pak', 'source_submesh': 0, 'tloukit_part': 'test_mesh'}
verts GLB 33, tloumesh 33; indices 33 / 33
joints width GLB (33, 4), tloumesh (33, 8)
geometry identical to the GLB: positions + UV0 of every corner
influences per vertex, tloumesh: {6: 22, 8: 11}
influences per vertex, GLB     : {4: 33}
weight row sums: min 1.0000000 max 1.0000000
```

### 4.4 Сборка мода и обратное декодирование pak'а

```
from GLB:      nv 33, counts [4],    weight sums 1.000000..1.000000, bones [70..77]
from tloumesh: nv 33, counts [6, 8], weight sums 1.000000..1.000000, bones [70..77]
```

То есть в pak попадает то, что было в файле: GLB теряет влияния ещё на экспорте,
`.tloumesh` доносит 6 и 8. Кость < 1024, суммы весов = 1, пул `(joint<<22)|weight`
декодируется обратно.

### 4.5 `merge_prims` → `swap_submesh` без правок

```
merge_prims joints/weights shapes: (5, 8) (5, 8)
```

`counts = (weights > 1e-6).sum(axis=1)` и сборка пула в `swap_submesh` уже
работают с любой шириной K; проверено и напрямую, и сквозным тестом §4.1.

### 4.6 LOD

`build_mod(..., lods=True)` из `.tloumesh` проходит: 3 LOD-сабмеша собраны,
`mesh_lod.simplify` сохраняет строки весов как есть (`joints[used]`), ширина 8
не мешает.

### 4.7 UI

```
selection.glb      -> [('ellie-body.pak', 0)]
selection.tloumesh -> [('ellie-body.pak', 0)]
bogus.tloumesh     -> []
missing file       -> []
```

### 4.8 Ванильные данные (заодно проверена посылка задачи)

```
ellie-body.pak: 27595 вершин, counts {1:922, 2:3231, 3:3465, 4:4043, 5:5433, 6:4749, 7:2730, 8:3022} — 58% с 5+
ellie-arms.pak: 24711 вершин, counts {1:2835, 2:1068, 3:694, 4:2947, 5:3505, 6:4192, 7:3041, 8:6429} — 69% с 5+
```

## 5. Ограничения и что осталось непроверенным

- **В игре не проверялось.** Сборка мода проверена только до pak'а/psarc'а;
  что игра рендерит 6–8 влияний корректно — проверка владельца запуском.
- **CLI `--build-mod`** с `.tloumesh`: `build_mod` формат понимает, проверка
  `--multi` в `main.py` идёт через `read_glb_targets`, которая теперь
  делегирует по расширению (покрыто тестом `read_glb_targets(path)` для
  `.tloumesh`). Сам CLI-запуск не прогонялся.
- **`Materials…` с `.tloumesh`** работает только для одиночной цели: у
  raw-контейнера нет выбора узла, как у GLB. Part-GLB из `parts/LOD0` всегда
  `.glb`, эта ветка не менялась.
- **Модификаторы**: ветка `tloukit_apply_modifiers=True` в headless не
  прогонялась (в тестовой сцене модификаторов, кроме armature, не было).
- **Второй UV-слой (uv1)**: пишется и читается (round-trip в тесте), но
  сравнение с GLB в headless делалось по UV0 — во втором слое уверенности
  меньше.
- **LOD-генерация** на реальном плотном меше не проверялась: тестовый меш
  слишком мал, чтобы `simplify` что-то схлопнул.
- `_default_glb` в `outfits_view.py` сохранил имя, хотя теперь ищет и
  `.tloumesh` — переименование задело бы больше вызовов, чем пользы.
- `src/blender_addon/README.md` не обновлён (вне заявленного списка файлов):
  стоит добавить строку про кнопку «Export raw weights (8 max)».

## 6. Файлы в этой папке

```
REPORT.md
src/app/game_mod.py
src/app/outfits_view.py
src/blender_addon/tloukit_bridge/__init__.py
src/blender_addon/tloukit_bridge/raw_mesh.py        (новый)
src/tests/test_raw_weights_export.py               (новый)
checks/step_a_points.py                            (воспроизведение проверки, не для проекта)
checks/step_b_blender.py
checks/step_b_negative.py
checks/step_c_check.py
```

`checks/` — только для повторного headless-прогона: пути внутри скриптов
абсолютные и указывают на временную песочницу, в проект их копировать не нужно.
