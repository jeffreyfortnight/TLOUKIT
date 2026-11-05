# Mod Build / Bridge — проверки 04–05.11.2026

Короткий журнал того, что доказано запуском в эти две сессии. Числа и пути —
чтобы не искать заново.

## raw-экспорт и позиция в игре

`selection.tloumesh` писал **локальные** координаты меша: `_mesh_arrays` брал
`mesh.vertices`, но не `matrix_world`. glTF-экспортёр кладёт трансформацию
объекта в узел, поэтому GLB приезжал правильным, а raw — сдвинутым ровно на
позицию объекта в сцене.

Проверка на живой сцене владельца (Blender MCP, `submesh_01_LOD_1`, Jordan,
50 774 верт.): до фикса bbox raw отличался от GLB на `(0.02, −0.008, −0.091)`;
после фикса — **дельта 0.0000** по min и max.

Файл: `src/blender_addon/tloukit_bridge/__init__.py`, `_mesh_arrays(mesh, name,
matrix)` + `_raw_record` передаёт `ob.matrix_world`.

## Мод сообщества «All In One» (Nexus 651, AirPods Max)

Архив: `comunity mods/All In One-651-1-1-1780870483.zip` (7 цветов).

- Внутри один pak: `actor97/ellie-astro-helmet.pak`.
- Сабмешей **5**, имена те же, что в ваниле (`helmet_geo_LODShape0…`), но
  submesh 0/1 заменены геометрией наушников (56 672 / 36 604 верт. против
  8 178 / 611 в ваниле). LOD1–3 остались ванильными (4 475 / 1 834 / 609).
- Материал тот же: `objects/characters/ellie/spacesuit/helmet-new:default,<guid>`
  — заменены только его 21 слот текстуры (1024×1024).

**Вывод:** это не «новый сабмеш», а замена существующей части (шлем из образа
Intergalactic) вместе с перекраской её материала. Новый предмет «с нуля» так не
добавляется; трюк работает, только если у образа есть подходящая деталь.

## Мастер текстуры против заглушки 64×64

В actor-pak'ах лежит стриминговая заглушка 64×64; мастер — в
`texturedict3/*.pak` под тем же ключом.

- `ellie_nude_vanilla.psarc`, материал backpack: Colour `0xB5216B9B92F281D6`
  = 2048×2048 в словаре, 64×64 в pak'е; normal — 2048, AO — 1024.
- `texture_catalog.Catalog.candidates_by_key(key)` → копии по убыванию площади;
  `texture_catalog.image_for(t)` читает payload из архива и декодирует
  (2048² ≈ 0.13 с).
- В Mod Build: `Size = 2048×2048 *`, инспектор `(pak: 64×64)` и
  `preview: master 2048×2048`; Extract PNG пишет мастера.
- Если ключа нет в каталоге (мод пересоздал текстуру с новым ключом) — берётся
  копия из pak'а.

## Скрипты этой папки

| Файл | Что делает |
|---|---|
| `bmcp.py` | минимальный клиент Blender MCP (сокет 9876) |
| `test_addon_pairs.py` | headless-проверки аддона: пары, one mesh → all parts, bind to bone, правка оригинала, скин в GLB |
| `verify_edit_mod.py` | правка текстуры готового мода: заголовок pak'а идентичен кроме ключа |
| `shot.py`, `shot_projects.py`, `shot_v2.py` | скриншоты/проверки UI |
| `repro_85.py`, `master_test.py`, `dialog_test.py`, `live_test.py` | точечные проверки багов 04–05.11 |

Скриншоты: `ui_*.png`, `v2_*.png`, `materials_dialog.png`, `before_mod_build.png`.
