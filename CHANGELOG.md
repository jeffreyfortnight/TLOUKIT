# Changelog

## 2026-10-30 — волосы в пресетах, «каша» костей, разбор жалоб

**Волосы вернулись в пресеты (решение владельца).** В таблице образов основной
объём волос — отдельный образ (`ellie-hair-cloth`), поэтому `ellie` выгружался
лысым: в нём только две пряди (`-strand-hair-`). Теперь, если у образа нет
твёрдой части волос, к пресету добавляется `<персонаж>-hair-cloth` вместе с его
224-костным ригом. Затронуто **80 пресетов** (78 Ellie + 2 Abby).
`Ellie — Default`: было 12 частей → стало **14**; в сцене **40 мешей** вместо 33
(появились `default_hair_base/thick/tail_thin/back/flying`), две арматуры и
**145** констрейнтов, связывающих волосы с телом.

**«Каша» костей лица — найдена настоящая причина.** Позиции верны, дело в длине
хвостов: импортёр glTF даёт каждой кости без детей один и тот же хвост **94.6 см**
(в `ellie-skel` таких 399, из них 351 лицевая). Добавлен `shorten_leaf_bones()`:
хвост режется до 2 см с сохранением направления, матрицы и скиннинг не меняются.
Костей длиннее 10 см в риге тела было **212**, стало **19**. Вид возвращён к
октаэдрам по просьбе владельца.

**Песок на штанах — данные игры, оставлено как есть (решение владельца).**
Слот `g_tNdFetchDirtNormalMap` материала `pants-uv:default` привязан к текстуре
с арт-путём `sand-thick-normal`; сила грязи `g_dirtStrength02 = 0.4`, тинт
`[0.486, 0.467, 0.431]`, маска `ellie-pants-uv-dirt-mask`. У рубашки и ботинок
`g_dirtStrength = 0.0`. То есть штаны в игре на 40 % в пыли — это не наша
подстановка.

**Разбор экспортов владельца** (`TLOUKIT_Data/Output/Game/`):
- Bill: 9 манифестов, **0 материалов без карт**, все `status=textured`, альфа у
  волос/бороды выставлена. Имена материалов — из самих PAK игры (включая
  `abby/backpack:default` и `owen/tears:default` — общие пропы).
- Ellie Death Stranding: замена рубашки применилась —
  `ellie-shirt-death-stranding:default`, `textured`.
- Ellie Default (до правки): 33 меша, без основного объёма волос и без внешней
  рубашки — ровно то, что записано в таблице образов.

## 2026-10-30 — «каша» костей: найдена настоящая причина

**Причина не в позициях костей.** Проверено: позиции совпадают с bind-позой игры
(худшая лицевая кость — 4.6 см от поверхности меша; дальше всех оказались
`spined`/`m_twist_*` на шее, а не лицо), контракт `world × inverseBind = I`
выполняется до 7e-8.

**Причина в длине хвостов.** Импортёр glTF даёт **каждой** кости без детей один и
тот же хвост — **94.6 см**. В `ellie-skel` таких костей **399** (351 лицевая), и
все они рисовались метровыми спицами через всю голову. Для сравнения: у
`joel-skel` то же самое — проблема не в персонаже, а в импорте.

**Исправлено (только отображение).** `shorten_leaf_bones()` в
`resources/export_blend_scene.py`: если у кости нет детей (или все дети стоят на
ней же), длина хвоста режется до 2 см с сохранением направления. Матрицы костей
не меняются (направление сохранено, длина в матрицу деформации не входит),
геометрия и скиннинг остаются прежними.
Результат на реальной сцене: **1229** костей укорочено; в риге тела костей
длиннее 10 см было **212**, стало **19** (это настоящие кости конечностей и
позвоночника); медиана длины 2 см.

Отображение костей возвращено к прежнему виду по просьбе владельца:
`display_type = 'OCTAHEDRAL'`, `show_in_front = False` (коллекции
`body/face/hair/cloth/weapons/accessories` остались — они не влияют на вид).

**Полный аудит 1204 пресетов** (`Temp/audit-all.jsonl`): проблем **6**.
- `Ratking — Bloater 01` и его Model Viewer — 0 из 7 и 0 из 6: в PAK нет геометрии
  либо не staged скелет (риг Ratking лежит не в common/sp-common).
- `Slaver — Male 05 Crowd` — 1 из 2: «no verified skeleton association;
  candidates in stage: base-male-crowd-skel.pak».
- `Ratking — Stalker Female 01` (+Japan) — 8 из 9: один PAK без геометрии (данные).
- `Stalker — Trapped Female 02 Japan` — ложное срабатывание: 16 частей в пресете,
  15 уникальных PAK (дубль схлопнут), экспортированы все 15.

## 2026-10-29 (ночь) — волосы следуют за телом, аудит всех пресетов, EXE пересобран

**Cloth-волосы привязаны к ригу тела.** У `ellie-hair-cloth` свой риг на 224 кости,
имена = кости тела + `_hair_cloth`; слияние по имени невозможно, поэтому при
позинге тела волосы оставались на месте. Теперь каждой такой кости ставится
`Copy Transforms` (WORLD→WORLD) с одноимённой кости тела.
Проверено в реальной сцене (`ellie-body` + `ellie-hair-cloth` + оба скелета):
145 констрейнтов, 79 костей `sim*_hair_cloth` без пары (это cloth-помощники, они
идут за родителями), при повороте `spinea` кость волос смещается на 0.158 м,
расхождение матриц с костью тела — **0.0**.
Важно: в игровых пресетах cloth-волосы идут отдельным образом (`ellie-hair-cloth`),
поэтому в обычном пресете этого узла нет — связка работает при ручном наборе
частей и для модов.

**Аудит всех пресетов.** `tools/audit_presets.py` получил `--all`, `--out` (JSONL,
по строке на пресет), возобновление после обрыва и удаление GLB после замера
(иначе 1204 пресета оставляли бы ~20 ГБ в `%TEMP%`; проверено: папка задания
после прогона — 4 КБ вместо 40 МБ).

**EXE пересобран** (2026-10-29, `dist_2026-10-29`), старые `TLOUKIT.exe` и
`_internal` — в `backups/*.bak-2026-10-29-1947`. Самопроверка замороженной сборки:
`TLOUKIT.exe --verify-core` → `ok: true`, 4 PAK → 10 GLB, 0 пропусков,
10/10 валидаций, материалы `Success`.
`Latest source code/` обновлена (197 МБ, `src` без `.venv`/`dist`/`build`,
`data/mod` не входит — как и раньше).

**Задача «текстура головы 2048» закрыта как «в игре нет».** Проверено по каталогу:
`ellie-head-color` есть в 1024 и **2048**, а `ellie-head-seattle-color` — только
1024. Сравнил пиксели двух 1024-текстур: средняя разница 2.7/255, но 6.9 % пикселей
отличаются сильнее 16 — это и есть «сиэтлские» детали (грязь/ссадины). Значит
2048-мастер — это чистое лицо, подстановка потеряла бы детали. Апскейл запрещён,
так что 1024 — это максимум, который есть в игре, а не наш недобор.

## 2026-10-29 (вечер) — пресеты скинов стали полными; скелет доказан, «каша» объяснена

**Alias: два массива — это разные типы записей, а не половины одного списка.**
Доказано на всех 26 играбельных скинах:
- `+0x10` — части для отрисовки (имена любые, `+0x58/+0x60` — списки материалов,
  `+0x30` — общая пустая структура `0x136ff8`);
- `+0x20` — cloth-симуляция (все имена оканчиваются на `-cloth`, `+0x30/+0x34` —
  две фиксированные хэш-константы, `+0x48/+0x50/+0x54` — указатели на другую
  структуру, `+0x58` — не список материалов).

Отсюда исправление: в пресет идут **все** части из `+0x10`, включая части без
замен материалов. У `ellie-iconic14-fantavision` это вернуло
`ellie-backpack` и `ellie-backpack-gas-can` — раньше рюкзак терялся, потому что
у него нет пары «базовый → скиновый». Итого 78 записей `+0x10`, 68 новых частей.

Cloth-части не добавляются, и это не компромисс: у Ellie три cloth-PAK
(`ellie-plaid-jacket-cloth`, `ellie-seattle-hoodie-yellow-cloth`,
`ellie-seattle-hoodie-string-yellow-cloth`) **не поставляются ни в одном
проиндексированном архиве**; у Abby `abby-braid-cloth` — cloth-версия косы,
которая уже есть в базе как `abby-braid-nocloth`.

«Два капюшона» у `ellie-seattle-yellow` (`hoodie-up` + `hoodie-nocloth`) — данные
игры, а не ошибка: штатный образ `ellie-seattle` тоже содержит оба, игра
переключает состояние в рантайме.

**Скелет: данные и GLB верны, «каша» — плотность отображения.**
- `ellie-skel` — 1074 кости, 2 корня, расхождений SRT/IBM **0**;
  `ellie-head.pak` своего скелета не имеет и объявляет `bone_count = 1074`.
- Контракт glTF `world × inverseBind = I`: ошибка **7.17e-08**, костей с
  ошибкой >1e-4 — **0** (и для 1074-костного тела, и для 224-костного
  cloth-рига волос).
- Внутри объёма головы — **422** кости (351 лицевых). В сцене кости разложены по
  коллекциям `body/face/hair/cloth/weapons/accessories`, отображение `STICK`,
  `show_in_front`.
- Реальный экспорт: 12 арматур → слияние → **1** риг, 34 меша привязаны к нему,
  `scene_geometry_validation.json` = PASS (12/12).
- Новый инструмент `tools/check_skin_bind.py`; разбор — `docs/SKELETON_2026-10-29.md`.

**Найден и исправлен молчаливый отказ целого пресета.**
`Joel — Guitar Player` отдавал **0 из 5 PAK**: у `joel-guitar-player-skel.pak`
(`world-guitar-freeplay.psarc`) **две** записи `JOINT_HIERARCHY` — 1074 кости
(риг персонажа) и 13-костная заглушка с расхождением SRT/IBM 1.0. Конвертер
требовал ровно одну, падал на всём PAK, пресет откатывался на `joel-skel.pak`
(893 кости) и отвергал все меши. Теперь иерархии разбираются по отдельности,
невалидные отбрасываются. После правки: 4 меша × 1074 кости, пропусков 0,
`Gustavo — Guitar Player` 3/3. Тест — `tests/test_multi_hierarchy_skeleton.py`.

**Проверено запуском:**
- `verify_export_scenarios.py game "Ellie — Iconic14 Fantavision" --materials
  --blender …` → 12 GLB, сцена записана, 1 риг, группы костей, PASS (12/12).
- `audit_presets.py --limit 30` (Ellie) → **0 проблемных из 30**.
- `audit_presets.py --names …` по 16 персонажам/NPC (Abby, Joel, Lev, Dina, Tommy,
  Yara, Jesse, Manny, Mel, Bill, Marlene, Nora, Owen, Bloater, Base, Baby) →
  31 из 32, единственный сбой (`Joel — Guitar Player`) разобран и исправлен;
  после правки 5/5.
- `pytest tests/ -q` → **230 passed, 1 skipped, 3 environmental** (было 226).

## 2026-10-29 — материалы кроссоверных скинов доведены до реального экспорта

**Найдено на данных игры (не догадка):**
- «Таблица скин → материалы» — это alias-дескриптор в том же
  `bin.psarc :: dc1/look2/characters.bin`: имя базового образа, добавленные части
  и на каждую часть два упорядоченных списка материалов (базовый → скиновый).
  Формат и смещения — `docs/LOOK_DATABASE.md` §3.1.
- `+0x58 == 0` ⇒ `+0x60` надо игнорировать. Без этого guard'а разбор падал на
  `ellie-seattle-yellow` (`material binding pointer outside table`) и терял скин.
- Скин **добавляет части**, которых нет в базовом образе: у
  `ellie-iconic14-fantavision` это `ellie14-iconic-body` — торс в футболке
  Fantavision. До этой правки пресет выгружал голову, руки без рукавов, кобуру и
  браслет, но **без тела**. Берутся только части с явной парой материал-замен:
  на всех 26 скинах ни одна такая часть не совпадает по имени с частью базы.
- Итого по 26 играбельным скинам: 29 записей, 50 замен материалов.

**Код:**
- `look_database.py`: `alias_details()`, `part_materials()`, guard для `+0x60`.
- `character_variants.py`: alias-части добавляются в пресет;
  `Variant.material_overrides` с provenance (смещение alias и части).
- `material_export.py`: `_apply_material_overrides()` — замена привязана к
  точному PAK; неразрешимая запись оставляет базовый материал и попадает в отчёт
  (`skin_overrides_unresolved`), а не роняет все текстуры файла.
- `ui_main.py`: `part_sources` (опубликованный GLB → исходный PAK),
  `_resolve_material_overrides()`, предупреждения в диалог и манифест.
- `ui_main.py`: ранний возврат стадии материалов больше не падает с
  `KeyError: 'maps'` — причина («каталог текстур не построен») теперь доходит до
  пользователя.
- `tools/verify_export_scenarios.py`: флаг `--no-scene` (проверка материалов без
  Blender) и биндинг нового helper'а в headless-харнессе.
- `tools/inspect_export_job.py` (новый): показывает, какой материал игры и какая
  текстура попали в каждый GLB; `--check`/`--forbid` — гейт для скина.

**Проверено запуском** (`verify_export_scenarios.py game … --materials --no-scene`,
реальный каталог текстур 3.7 ГБ, вывод в Temp):

| пресет | PAK с GLB | пропусков | замены материалов |
|---|---|---|---|
| Ellie — Iconic14 Fantavision | 10/10 | 0 | 2 (part GLB + собранная сцена) |
| Ellie — Iconic14 Alt (контроль, без alias) | 12/12 | 0 | 0 — базовый материал не изменился |
| Ellie — Seattle Yellow | 12/12 | 0 | 6 применено, 1 явно не разрешена |

Чтением GLB JSON:
- `ellie14-iconic-body.glb` → `ellie-shirt-fantavision:default`, BaseColor
  `ellie-shirt-01-fantavision-color.tga`; базового `ellie-shirt-01:default` в файле нет.
- `EllieIconic14Fantavision_LOD0.glb` → то же в собранной сцене (28 материалов).
- `ellie-seattle-body-skin.glb` → `seattle-jacket-yellow` + `pants-uv-blue`.
- `ellie-seattle-hoodie-nocloth.glb` → остался базовый `seattle-jacket`: в этом PAK
  жёлтого материала нет вовсе (проверено `named_materials`), в диалоге — явное
  предупреждение, а не молчаливая подмена.

**Регрессии:** `pytest tests/ -q` → **226 passed, 1 skipped, 3 environmental**
(было 208 passed до этой сессии; +18 новых тестов в
`tests/test_skin_material_overrides.py`). Три ошибки — те же, что и раньше:
отсутствуют Ellie-фикстуры в среде. Лог: `Temp/current-session/pytest-final2.log`,
машиночитаемо — `pytest-final2.xml`.

**Грабли, найденные по дороге** (записаны в `docs/LOOK_DATABASE.md` §3.3):
- без `TLOUKIT_DATA_DIR` headless-инструменты ищут каталог текстур в
  `src/TLOUKIT_Data/…` и тихо работают без материалов;
- `_augment_with_materials` возвращал словарь без ключа `maps` при отсутствии
  каталога, и строка лога падала с `KeyError: 'maps'` — причина не доходила до
  диалога;
- headless-харнессы (`tools/*.py`) копируют список методов с `Main`; новый
  helper пришлось сделать функцией модуля, иначе `AttributeError` на
  `SimpleNamespace`-заглушке;
- копия part GLB в папке набора персонажа не получала исходный PAK: материал
  подменялся только в `archives/`, а в `characters/<Look>/…` рядом лежал базовый.
  Нашлось новым `inspect_export_job.py` (`--forbid ellie-shirt-01:default`).

## 2026-10-28 — генеральное ревью: убрано лишнее, обновлены документы

**Удалено (мусор и мёртвый код):**
- 5 старых архивов из корня: `TLOUKIT_FIX_2026-10-26.zip`,
  `TLOUKIT_RESEARCH_INDEX_RECOVERY_2026-10-27{,_v2}.zip` (66 МБ),
  `TLOUKIT_RESEARCH_MATERIAL_PARAMS{,_v2}_2026-10-27.zip`,
  `TLOUKIT_SKIN_QUESTION_2026-10-28.zip` (полностью вошёл в `QUESTIONS_2`).
- `src/app/build_version.py` — отладочный print, нигде не использовался.
- `tests/verify_package.py` — проверял `PACKAGE_MANIFEST.json`, которого больше нет.
- 750 МБ артефактов сборки (`src/dist*`, `src/build*`, кроме последней).
- `Temp/` (375 МБ черновиков) и `.pytest_cache`.
- `AIOUTPUT/` из корня → `docs/evidence/material_params_2026-10-27/`.

**Переставлено:**
- `docs/HANDOFF_2026-10-27.md` и `HANDOFF_2026-10-28.md` → `docs/archive/2026-10/`
  (передача эстафеты — исторический документ, не текущий).
- `TLOUKIT_SESSION_CONTEXT.md` переписан: было 980 строк со снятыми проблемами
  (чекбоксы, геометрия) и архивными бандлами — стало 6 разделов актуального
  состояния, стиля работы, среды, устройства экспорта, правил и открытых задач.
- `docs/README.md` — карта документации по факту (инструменты, архив, evidence).
- `README.md` в корне — убраны ссылки на удалённые артефакты, описана структура
  папки задания и команды самопроверки.
- `src/INSTALL_AND_VERIFY.md` — вместо удалённого `tests/verify_package.py`
  описаны `--verify-core`, `--scene-smoke`, `--preset-list`.

**Проверено:** 208 passed, 1 skipped, 3 environmental. `data/` и `data/mod/`
оказались фикстурами 10 тестов — восстановлены и помечены в README как
«не удалять».

## 2026-10-28 (ночь 3) — NPC-меши, скины по данным игры, видимые пропуски

- **Целые PAK у NPC отваливались молча.** Имена сабмешей NPC не содержат
  `LODShape` (например `boots_lod0_lod1_loleg_r1Shape_shader0_…`), а конвертер
  требовал именно этот шаблон и падал на `assert ('Unknown LOD', name)` — PAK
  целиком уходил в пропуск. Пресет «Scar — Brute Female 01»: было 7 из 17 PAK,
  стало **17 из 17, 0 пропусков**. Уровень LOD теперь берётся из `LODShapeN`,
  иначе из последнего токена `lodN`, иначе 0.
- **Пропуски PAK больше не молчат.** В предупреждениях диалога пишется причина и
  сколько раз она встретилась, а не только счётчик — «тихого» частичного экспорта
  больше не будет.
- **Скины кроссовера получили геометрию по данным игры.** Имена в `characters.bin`
  проиндексированы FNV-1a 64 (проверено): `ellie-iconic14-fantavision` →
  `ellie-iconic14-alt-skin`, `ellie-plaid` → `ellie-alt-skin`,
  `ellie-seattle-yellow` → `ellie-seattle-alt`,
  `abby-santabarbara-twisted-metal-holster` → `abby-santabarbara-alt-skin`.
  Пресеты этих скинов теперь собираются из частей базового образа; в подсказке
  честно написано, что материалы скина не доказаны. Пресетов стало **1204**.
- **Подписи пресетов.** `militia-doctor-female-01` больше не превращается в
  «Militia — Doctor Female 01 y.o.»: возраст выводится только из ведущего
  двузначного числа 12–20 (`ellie-16-patrol`).
- Инструмент `src/tools/audit_presets.py` — прогон экспорта по выборке пресетов
  (включая NPC) без Qt, с проверкой «сколько PAK просили / сколько дали GLB /
  сколько пропусков / сколько сборок».

## 2026-10-28 (ночь 2) — пресеты: скелет, архив, чужие PAK

- **Пресет не содержал скелет PAK.** Таблица образов называет меши и отдельно
  скелет; у `ellie-16-hospital` это `ellie16-head/hair/backpack` + `ellie-skel`,
  а `ellie-skel` в списке мешей нет. Без него конвертер отказывал каждой части:
  «no verified skeleton association» (скриншот 74). Теперь скелет образа входит
  в пресет — у всех 1178 пресетов.
- **Одинаковые имена PAK в разных архивах.** `actor97/ellie-patrol-hoodie.pak`
  есть и в `sp-common`, и в `world-*`; бралось первое совпадение по порядку
  словаря, поэтому в пресет попадали копии из уровневых архивов (скриншоты 75/76).
  Приоритет: `common` → `sp-common` → прочие → `world-*`.
- **Снятие галочки с целого PSARC** больше не «протаскивает» PAK других пресетов:
  архив разворачивается, чужие части снимаются, остальные остаются выбранными.
- **Цвет материала без цветовой карты берётся из `g_baseColorNN`** (например
  `ellie/eyelashes:default` = 0.325, 0.220, 0.145) вместо белого; источник
  пишется в `color_source`. Это данные игры, а не догадка.

## 2026-10-28 (ночь) — фильтр по персонажу, сцена как ассет, честное слияние ригов

- **Все образы игры, а не только играбельные.** Каталог теперь строится из всех
  1190 записей таблицы образов: **947 пресетов** (у остальных части не найдены в
  проиндексированных архивах), **59 персонажей** — от Элли и Эбби до `Militia`,
  `Scar`, `Festival`, `Stalker`. NPC-образы скинены на настоящие риги и выгружаются
  так же, как играбельные. Фильтр по персонажу держит список управляемым.
- **Фильтр по персонажу в пресетах.** В каталоге игры 54 образа, листать их одним
  списком неудобно. Над списком появился выбор персонажа (All characters / Ellie /
  Abby / Joel / …): выбран персонаж — в списке только его образы. Применённый
  пресет остаётся видимым, даже если фильтр его скрывает, чтобы список не врал.
- **Слияние ригов теперь проверяет rest-pose.** Раньше риги сливались по совпадению
  имён костей; два рига с одинаковыми именами, но разной rest-позой дали бы
  искажённые меши. Теперь сливаются только те, у кого совпадают матрицы покоя
  (допуск 1e-4), остальные остаются как есть. На Ellie 16: 8 арматур → 1.
- **Сцена — это ассет.** Всё содержимое персонажа собрано в одну коллекцию
  `TLOUKIT <Образ>`, помеченную как Asset с описанием и тегом. Достаточно добавить
  папку экспорта как Asset Library в настройках Blender — и персонажа можно
  перетаскивать из Asset Browser в любую сцену вместе с ригом и материалами.
  Так же устроен RE Asset Library: библиотека хранит не геометрию, а ассеты,
  которые подтягивают файлы при перетаскивании.
- **Собранная модель больше не дублирует части в сцене.** В папке набора лежат и
  `GLB/models/<Имя>.glb`, и те же меши в `GLB/parts/…`; сцена импортировала всё
  дважды (60 объектов на 30). Теперь части остаются, собранная копия в сцену не
  идёт — с записью в лог.

## 2026-10-28 (вечер) — пресеты из самой игры, один скелет на сцену

- **Пресеты персонажей теперь берутся из данных игры, а не из имён PAK.**
  Найдена и разобрана таблица образов `bin.psarc :: dc1/look2/characters.bin`
  (1190 записей) и список играбельных образов
  `dc1/level-sets/level-sets-menu.json` / `-rogue.json` (80 имён).
  `character_variants.load_from_game()` строит каталог из них: **54 пресета**,
  у всех частей находится PAK. Прежний ручной каталог был неточен: например у
  `ellie-savage-starlight` игра использует `ellie-strand-hair-tucked` и рюкзак
  `ellie-santa-barbara-backpack` + `ellie-backpack-gas-can`, а не
  `ellie-hair-cloth`/`ellie-hair-cloth-skel`. Подробности и формат —
  `docs/LOOK_DATABASE.md`.
- **Бонусные скины — это материалы, а не отдельные образы.** 26 из 80 имён не
  имеют записи в таблице; в пуле имён вместо них лежат материалы
  (`…/ellie-shirt-fantavision:default`). Отдельная таблица «скин → материалы»
  пока не найдена — записано как открытый вопрос, ничего не выдумано.
- **Один скелет на сцену.** Каждый part-GLB несёт свою копию рига (в
  `ellie-body.glb`, `ellie-head.glb` … по 1074 кости), и сцена из 5 частей
  содержала 9 арматур. Теперь одинаковые риги (совпадает набор костей)
  сливаются: все Armature-модификаторы и родительские связи переводятся на одну
  арматуру, лишние удаляются. Проверено на реальной сцене: **9 → 3** арматуры
  (1074 / 224 / 262 кости — по одной на каждый различный риг), геометрия PASS,
  вершинные группы совпадают по именам костей.
- **Одна папка на экспорт.** Раньше задание раскладывало результат по соседним
  папкам прямо в `Output/<Mode>` (`sp-common--<jobid>`, `Ellie_Set_LOD0--<jobid>`
  …), и после нескольких прогонов там было не разобраться. Теперь всё от одного
  запуска лежит в одной папке:

  ```
  Output/<Mode>/<дата>_<jobid>/
      job.json                     что экспортировано, из каких архивов, где сцены
      archives/<psarc>/assets/…    части и текстуры этого архива
      characters/<Образ>/assets/…  собранный набор + scene.blend
  ```

  Кнопка «Open results» открывает эту папку.
- В GLB копия рига на часть остаётся осознанно: glTF не умеет ссылаться на
  внешний скелет, иначе часть не открылась бы отдельно.
- **`.blend` из EXE** (продолжение): скрипт сцены больше не добавляет `_internal`
  в `sys.path` (из-за этого Blender падал на `_ctypes`), `material_map.py`
  поставляется рядом со скриптом, причина падения Blender пишется в диалог.
  Добавлен `TLOUKIT.exe --scene-smoke <manifest> <blender.exe>` — проверка сцены
  именно из собранного EXE.

## 2026-10-28 — разбор сценариев владельца: пресеты, скелеты, `.blend`, отчёт

Проверено запуском на настоящих данных (`tools/verify_export_scenarios.py`,
без Qt, в отдельной папке данных): моды `DinaNude` + `ellie_nude_vanilla`
(25 PAK) и Game-пресет `Lev — Default + backpack`.

- **Пресет в фильтре не соответствовал выделению.** После перезапуска
  `variant_selected` восстанавливался в списке с заблокированными сигналами,
  поэтому `_variant_applied` оставался `None`. Выбор другого пресета не снимал
  предыдущий: Ellie 16 (7 PAK) + Lev (6 PAK) уходили в экспорт как 13 PAK, а
  `(none)` не снимал ничего. Теперь `_restore_variant_selection()` привязывает
  восстановленное выделение к пресету (и сбрасывает список в `(none)`, если ни
  один PAK пресета не выделен).
- **Пресет теперь заменяет выделение, а не добавляется к нему.**
  `_clear_other_variant_paks()` снимает PAK **всех остальных** пресетов каталога
  (раньше — только предыдущего выбранного), поэтому «Ellie — Default» поверх
  «Ellie 16» больше не даёт двух персонажей. PAK вне каталога (вручную
  выбранный проп) остаётся.
- **Строка архива показывала пустой чекбокс при восстановленном выделении** —
  тристейт брался только из лениво строящегося индекса. Теперь частичный выбор
  виден сразу (`_checked_prefix_archives`), без чтения TOC.
- **`.blend` не создавался вообще**, если задание публиковало GLB в несколько
  папок (два мода, или архив + папка ассамблеи): корень брался у первой цели, а
  `relative_to()` на чужом корне давал `ValueError` до запуска Blender. Теперь
  файлы группируются по своим `assets`, сцена строится в каждой папке.
  Заодно в сцену попадают все опубликованные GLB, а не только при включённых
  материалах (раньше без «All materials» сцена собиралась из одной папки).
- **`ellie-skel.pak` ставился в stage по разу на каждый mesh PAK**
  (`ellie-skel--2 … --13.pak`). Преобразователь переставал узнавать скелет по
  имени, видел 13 кандидатов с 1074 костями и писал «ambiguous skeleton by bone
  count» — 5 PAK `dina-player-*` уходили в пропуск. Теперь одна копия на
  (архив, TOC); плюс в `glb_export` одинаковые риги (совпадают имена, иерархия и
  inverse-bind) больше не считаются неоднозначностью.
- **Отчёт экспорта врал счётчиками.** «PAK sources with output: about 6» при
  «GLB files created: 19» — пропуски подмешей считались пропущенными PAK.
  Диалог теперь показывает: запрошено / PAK с GLB / файлов GLB / PAK пропущено
  целиком / подмешей пропущено / ошибок, и отдельной строкой — записан ли
  `.blend` и куда.
- **Выбранный мод без PAK внутри** (`EllieAsylum.psarc` — только `.bin`)
  теперь даёт явное предупреждение «contains no PAK», а не пустую папку.
- **Устаревшие выделения** (переехала папка игры) вычищаются на скане с
  сообщением в лог, вместо того чтобы тихо висеть в настройках.
- **Исследование параметров материала продвинулось** (`docs/RESEARCH_MATERIAL_PARAMS.md`):
  по 2976 PAK `actor97` доказано, что `g_roughnessNN` — константа для группы
  **без** карты roughness (карта и скаляр совпадают в 11 случаях из 512), а
  `g_skinRoughnessBias/ContrastNN` — та же роль для скин-шейдера. Из этого в
  экспорт пошли два числа из данных игры:
  * `roughnessFactor` материала без карты roughness берётся из `g_roughnessNN`
    (было выдуманное `0.6`), источник — в `extras.tloukit.roughness_source`;
  * переключатель `<Family> amount` в `.blend` стартует со значения
    `g_<family>StrengthNN` (грязь/грязь/влага), а не с нуля. Проверено на
    трупах: `Dirt amount (g_dirtStrength02=0.94)`, у Лева и Элли остаётся 0.
    Кровь намеренно не берём из `g_bloodStrength` — там 84 % ненулевых и почти
    всегда ровно 1.0, это похоже на масштаб декали, а не на состояние.

## 2026-10-28 — инструменты исследования

- `src/tools/dump_material_params.py` — выгрузка параметров и слотов материала,
  `--survey` / `--rows` / `--prefix`. Исправлены три дефекта прежнего
  `dump_material.py` (внутренний путь для PSARC, слоты из структуры материала,
  обход всех материалов геометрии).
- `src/tools/verify_export_scenarios.py` — прогон настоящего пути экспорта без
  Qt на реальных данных (моды и Game-пресеты), печатает счётчики, пропуски и
  список записанных сцен. Данные исследования — `src/tools/_survey_actor97.json.gz`
  (21006 строк «материал × группа»).

## 2026-10-27 (scene export) — .blend/FBX in the dialog, per-slot files, colour overrides

- **The scene export was unreachable from the UI** — `blend_export.export_blend`
  existed but nothing called it. The Export Assets dialog now has a scene selector:
  *off (GLB only) / .blend — game materials / FBX — materials per slot*. The scene
  is assembled from the published GLBs with the rebuilt materials
  (`_export_scene` in `ui_main`, manifest `assets/scene_manifest.json`).
  FBX keeps Principled inputs (base colour, normal, roughness, alpha) for other DCC
  tools; layered graphs and the eye mix stay `.blend`-only, and the dialog says so.
- **Per-slot texture files.** Every layer is now hard-linked into the material
  folder under its fetch-slot name (`g_tNdFetchSkinBurnColorMap.png`), and
  `slots.json` lists slot → file → role → size for the whole material. Hard links
  mean no extra disk; a copy is made when linking is not possible.
- **Colour overrides for materials with no colour map** (`TLOUKIT_Data/material_overrides.json`).
  The game tints the hair tie, lashes and tear film with a shader constant that is
  not stored per material. Instead of inventing a value the exporter reads this
  file, and every entry names its source. The scrunchy ships at 0.196 grey taken
  from the community reference (kanbara914 XPS `Ellie_HairBand_D.png`) and is
  labelled as such — delete the entry to fall back to white.
- Reference comparison recorded: the XPS model has 1377 bones in one rig (ours
  keeps the body 1074 + separate hair/jacket cloth rigs) and 7 texture slots per
  mesh (`D, AO, N, m, N, N, S`), while our materials bind 34-49 slots.

## 2026-10-27 (late) — layer masks wired in Blender, reference model compared

- **Layers are now real nodes.** Every colour/normal layer of a material is wired
  with its own mask and a `<Family> amount` value node (default 0 = clean
  character, as in the game). Families come from the slot name; when the slot does
  not name it (arms bind the blood *colour* to `BaseColor03Map` while the normal is
  `BloodNormalMap`), the family is taken from the game's own art file name
  (`ellie-arms-blood-game-color` -> Blood). Verified by rendering arms with
  `Blood amount` 0 and 1: clean skin vs blood-covered.
- `classify_layer` / `family_from_asset_name` moved into `material_map` (bpy-free)
  so both the exporter and the Blender script share one rule.
- **Reference comparison (XPS "Ellie (Seattle)" by kanbara914):** the community
  model carries 230 texture files, ~20 per material, named by slot
  (`_D/_N/_R/_S/_L/_BL/_BN/_SSS/_M(Dirt)`...). Our export binds 30-49 slots per
  material — more data, but until now the scene used 4-6 of them. With layers
  wired the scene reaches the reference's level and beyond (switches + masks).
- Not done yet: FBX export option, and `S`/`L`/`C`-style slots (specular/lookup)
  are still files only.

## 2026-10-27 (night) — .blend materials: the eye is rebuilt from the game's own maps

- **Decision (owner):** `.blend` with node materials becomes the primary "as in the
  game" result; parallax wanted; only gallery masks wired, gameplay ones off.
- **Why not glTF:** one baseColor, one normal and no layer/parallax support. Blender
  can sample any number of images with independent UV inputs, so the eye shader is
  expressible there and nowhere else.
- **Eye model (every number from the shipped assets):** sclera on UV0; the sclera's
  placeholder disc gives the iris centre/radius (0.504/0.500, 0.169 from
  `iris-height.tga`); the iris textures fill 0.448 of their frame, so
  `iris_uv = (uv0 - centre)/radius * 0.448 + 0.5`; a radial mask mixes iris over
  sclera; `iris-normal.tga` is mixed against a neutral (0.5,0.5,1.0) normal by the
  same mask; `iris-height` shifts the iris UV radially for depth (the game does a
  real POM march — documented as the cheap equivalent).
  Verified by a Cycles render in Blender 5.2.3: pupil, iris fibres and relief land
  exactly on the placeholder disc.
- **New pieces:** `material_export` writes `<glb>.materials.json` (mesh → material →
  PNG paths per role, layers, eye disc geometry, alpha flag, plus the raw `sclera.png`
  next to the baked `baseColor.png`); `resources/blender_materials.py` rebuilds every
  material as a node graph; `export_blend_scene.py` calls it after import;
  `blender_materials.py` added to `TLOUKIT.spec` (otherwise the frozen EXE would miss it).
- **Bugs found on the way:** alpha was only wired when a baseColor existed, so lashes
  and hair strands stayed opaque; the .blend geometry audit compared vertex counts
  against *all* accessor entries while Blender legitimately drops unreferenced
  vertices (head LOD0 carries 284+308), so a correct import was rejected — it now
  compares the referenced set. Both fixed; `.blend` export passes for the head.
- **Still not wired:** blood/dirt/snow/burn layers with their masks (files exported,
  scene not layered). No colour exists in the data for lashes/scrunchy/tear film —
  those stay white with `color_source` (lashes are therefore nearly invisible on
  light skin).

## 2026-10-27 (evening) — Dina mod exports again, variant picker fixed, eyes get the game normal, no invented colours

- **Dina mod ("Needs skeleton" for all 11 PAKs)** — two causes, both measured:
  1. `dina-skel.pak` failed the blanket SRT/inverse-bind assert: exactly 2 of 91
     primary joints (`r_hip_/r_thigh_knife_holster_attach_mover_offset`) differ by
     30.0 in a modded rig. IBMs stay authoritative; a bounded mismatch (<=2% of
     joints, max 4) is now recorded in `srt_mismatch` instead of discarding the
     whole skeleton.
  2. The mod's `dina-player-*` parts are skinned to the *player* rig (1074 bones
     = `ellie-skel.pak`), which no name rule can connect to "dina". Added a
     bone-count fallback: after the name search fails, indexed game skeletons are
     probed and a **unique** count match is staged (ambiguity is reported, never
     guessed). Probe results are cached per session.
  Result: 12 GLBs, 0 skips (was 0 GLBs, 11 skipped).
- **Character/Variant picker (user report, screenshot 58)**: choosing `(none)`
  only forgot the bookkeeping, so the previous variant's PAKs stayed ticked and
  the next variant added its own on top — two variants selected at once. `(none)`
  now unchecks exactly the applied variant's PAKs (unrelated manual picks stay);
  the resolver/uncheck logic is shared with `apply_character_variant`.
- **Eyes**: `iris-normal.tga` is now baked into a *neutral* normal map inside the
  iris disc (flat 128,128,255 outside), so the eye finally carries the game's own
  relief instead of nothing. `tear-mask`/`tear-normal` are the tear film's alpha
  and normal. Eye slot roles had a bug (`_layer_role` returned a tuple, so every
  eye layer was classified as 'I'); fixed.
- **No invented colours**: a bound material without any colour map now gets an
  untinted white base (`color_source: none in game data; white = no tint applied`)
  instead of the arbitrary preview grey. Meshes with no binding keep the grey so
  "unknown" stays visible.
- `_export_layers` no longer leaks a live PIL image into the GLB JSON (iris-height
  cache), which crashed the head export.
- `docs/PRODUCT_REQUIREMENTS.md` records the owner's requirements (universality,
  no invention, masks from the gallery vs gameplay, transfer folder) so future
  sessions do not have to repeat them.

## 2026-10-27 (mod geometry) — no more shredded meshes: alias/bit-order/tail bugs fixed, decoy vertex streams recovered

- **User report**: after importing the Mods export, `hybrid_LODShape0_top_p1`,
  `growhouse_body_lod0_LODShape0_shader1_merged_partition1`,
  `hybrid_LODShape0_top_p2` and `hybrid_LODShape0_hardware_p0` were stretched.
  Root-caused against the PAK bytes; three separate bugs, all in the zero-`ni`
  recovery:
  1. **Alias without a vertex check** — `hardware_p0` shares the body's index
     buffer byte-for-byte (`faces_ptr` and `nv` equal) but its positions differ
     by 0.34 m median. Copying the sibling's `ni` produced shards. The alias
     rule now also requires the same **vertex-stream pointer**.
  2. **Proven bit order "rescued" by the wrong one** — the 47-bit positions are
     proven by the descriptor AABB (0.1 mm), yet the opposite order was still
     offered as a fallback; on it the same garbage buffer looks plausible
     (squashed positions → small area). A bbox-proven order is now final.
  3. **Tail overshoot** — the recovered count ran 267 triangles past the real
     end into the neighbouring payload (21 cm edges vs a 3.4 mm median). A
     short, dense, out-of-distribution suffix is trimmed; the boots keep their
     38 long sole edges.
- **New recovery mode `foreign-stream`**: some descriptors point their streams
  pointer at a decoy. The indices are valid, but only against another stream of
  the same PAK (`top_p1`: own stream 751.9 vs body shader1_p0 0.14;
  `hardware_p0`: 643.2 vs body shader2 0.64). The decoder now searches the other
  streams, accepts one only when the surface is coherent *and* the bbox of the
  referenced vertices matches the descriptor's own bbox, and takes the owner's
  vertices/UV/skin with its own triangles.
- **Scale-free acceptance gate** for every recovered buffer:
  `area / bbox_diag^2 <= 5`. Measured: every correct mesh on the shipped data
  (vanilla arms/body/head/jacket + all mod meshes) is <= 1.47, every broken
  recovery was 28…752. A mesh that cannot pass is skipped with a reason instead
  of exported as garbage.
- Results: jacket PAK 45/48 correct (3 honest skips: `top_p2`,
  `shorts_p0` LOD0/LOD1 — their buffers fit no stream in the PAK), 0 incoherent
  meshes; Dina 11/11 and the other 12 mod PAKs unchanged with 0 skips.
  Decode time 2.5 min → 6.5 s. Tests 179 passed / 1 skipped / 3 environmental.
- `docs/GEOMETRY_MOD_RECOVERY_2026-10-27.md` records the measurements;
  `docs/README.md` indexes the documentation tree, and dated agent reports moved
  to `docs/archive/2026-10/` (+ `_archive_2026-10/` for patches/duplicates).
- Tear film now gets its engine alpha (`g_tNdFetchTearMaskMap` → transparency)
  and its only normal (`g_tNdFetchTearNormalMap`).

## 2026-10-27 (materials) — slot families, layer export, iris composite, AO-derived roughness, 15× faster mod export

- **Root-caused the user-visible material gaps on the real export**, not by guessing:
  * `default_scrunchy_lod0_…` had no material because its game material
    (`objects/characters/ellie/scrunchy`, PAK `actor97/ellie-hair-cloth.pak`,
    struct @0x43DB0) declares `nf=15` fetches but only `nt=6` textures and **no
    colour map at all** — the scrunchy is tinted by a shader constant. The
    texture table is contiguous (0x3ED90…0x3EEB0, next material @0x43EE0), so
    this is data, not a decoder miss. Now exported with 6 layer PNGs and an
    explicit reason instead of a bare grey material.
  * `eye_fma_…` looked red because the sclera map carries a **red placeholder
    disc** where the game composites `ellie-eyes-iris-color.tga` on UV2 with
    `iris-height.tga` parallax. Iris is now pasted into that disc; the disc
    geometry (r=87 px of 512, centre 0.504/0.500) is measured from the shipped
    height map, and `extras.tloukit.iris` records it as an approximation.
  * `ellie-arms` really is 2048 colour/normal + 1024 roughness/AO: each map has
    its own shipped master (cross-checked against the community reference dump
    of the same assets). 2048 is the character maximum; 4096 exists only for
    skies/backdrops.
  * backpack has **no roughness slot in the game data** (reference dump has no
    `ellie-backpack-roughness.tga` either). The engine binds the same
    `-ao.tga` to `g_tNdFetchRoughness01Map` and `g_tNdFetchAo01Map` on
    `ellie-shirt-skein`, so roughness is now derived from the AO R channel and
    marked `derived_from: AO`.
- `material_map.py`: two tiers instead of five exact names. **primary** slots
  build the glTF material; **layer** slots (blood/burn/mud/snow/dirt/scar/wet/
  fabric/micro-detail/blend) are exported as PNGs and can never overwrite a
  primary channel. Eye slots (`IrisNormal`, `IrisHeight`, `ScleraRedness`,
  `ScleraRedMask`) classified explicitly.
- `material_export.py`: writes `normal.png`/`iris.png` (the folder used to be
  missing normal even though the GLB carried it), exports every layer map to a
  deduplicated `Textures/_layers/` (58 files / 17.4 MB for the head), records
  `layers` + `iris` in `extras.tloukit`, and adds the AO→roughness fallback.
- **Mod export speed**: profiling showed 106 of 109 s inside
  `_infer_mod_index_count` → `_gate_indices` (180 415 calls, 51 s in
  `np.unique` hashing, 26 s in `np.linalg.norm`). Checks reordered
  cheapest-first (tail → sampled edges → squared full edges → `bincount`
  coverage). Same acceptance rule, **byte-identical GLB**
  (`sha256 3234d2d0…`): jacket PAK 109 s → 5.4 s; all 13 mod PAKs / 307 MB
  106.5 s → 7.2 s.
- Tests: **177 passed / 1 skipped / 3 environmental errors** (unchanged);
  `test_material_builder` updated to the new contract (a slot is either used,
  exported as a layer, or explained — `unresolved` no longer means "overlay").
- Research write-up: `docs/MATERIALS_RESEARCH_2026-10-27.md`.

## 2026-10-27 (community mods) — graded ni recovery: 46/48 submeshes on the 821 repacker; Mods-mode materials fixed

- User delivered 4 community mods (Nexus 821/900/846/903) for round-trip research.
  Full analysis: `docs/RESEARCH_2026-10-27_COMMUNITY_MODS.md` (+ internet addendum).
  Mechanism proven: mod = PSARC mirroring game paths (`actor97/*.pak`, `bin/dc1/*`)
  + `<name>-pak68.txt` manifest, distributed via ndmodloader (Nexus 32). The 821
  repacker writes uncompressed payloads with zeroed nv/ni, alias descriptors and
  prefix-shared index buffers; its Ellie "jacket" PAK carries Dina's nude body
  (donor), submesh names `growhouse_*`.
- Honest gap the user flagged: 19 of 48 jacket submeshes were skipped as
  "unprovable". Root-caused against real bytes, no hand-waving:
  (a) 6 are **byte-provable aliases** of intact siblings (same faces_ptr, stream
  nv and skin header) — copy the sibling's ni;
  (b) 2 more fill their span exactly but cover a **subset** of stream vertices
  (prefix-shared buffers) — relaxed coverage gate;
  (c) 8 end **before** the next pointer target (unregistered neighbour payloads):
  the largest fully-covering candidate whose +3 extension fails is the true end —
  ground-truth verified on the calibration fixture (the previously "ambiguous"
  low-detail mesh recovers byte-exact vs vanilla);
  (d) 2 positions needed the opposite bit order than the AABB heuristic picked;
  (e) 2 (`hybrid_LODShape{0,1}_shorts_p0`) remain **honestly unresolved** — no
  candidate passes the gates in either bit order; research zip shipped:
  `TLOUKIT_RESEARCH_INDEX_RECOVERY_2026-10-27.zip` (33 MB: PAK, decoder,
  diagnostics, QUESTION.md).
- `vendor/astra_convert.py`: `_infer_mod_index_count` rewritten as graded modes
  (spanfill-strict → spanfill-subset → plateau-full → plateau-subset) + alias
  table; proofs recorded in `Pak.mod_ni_proofs`. Jacket PAK now decodes
  **46/48** (was 29/48); Khronos-clean. Calibration tests updated: the mesh
  formerly reported as an expected skip is now asserted byte-exact vs vanilla.
- Tests: **177 passed / 1 skipped / 3 environmental errors** (new:
  `test_community_jacket_recovery.py`, fixture `data/mod/ellie821-intergalactic-jacket.pak`).
  Dina mod: all 11 PAKs decode with **zero** skips; 821: all but the 2 shorts_p0.
- Mods-mode export bug (user-visible: "0 texture maps"): `_augment_with_materials`
  never indexed mod-PSARC containers (excluded from the on-demand fallback), so
  Mods exports silently got 0 materials. Fixed; offscreen e2e via the real app
  path now yields **21 materials / 80 texture maps / max 1024x1024** across the
  jacket+swim GLBs, Khronos 0/0; 602 unresolved slots are all layer/mask
  (blood/dirt/makeup — intentionally ignored, as in game exports).
- Deployed: rebuilt `TLOUKIT.exe` + `_internal/` (dist_mods3), backup
  `TLOUKIT.exe.bak-2026-10-27`. Mods/Source now holds the 4 fresh community
  PSARCs (old 11 Oct ellie_nude_vanilla.psarc removed per user).


- User report: "Ellie — Default" export opened white/grey in Blender Material
  Preview. Root-caused on the real export: `models/Ellie_Default_LOD0.glb` had
  **30 preview materials and 0 textures** because single-archive assemblies
  never reached the materials stage; parts had textures but no roughness and
  kept 9 orphaned `*_preview` materials beside the real ones.
- Measured on the shipped game (not guessed): the whole catalogue has **no
  4096 character textures** — 4096x2048 exists only for 446 sky/backdrop
  paths; Ellie's face is **1024x1024** (BC1 colour, BC4 roughness, BC4 AO,
  BC5 normal, 11 mips) in `texturedict3/common-dict.pak`, while the inline
  PAK copy is a 64x64 placeholder. "1K" is the real maximum, and the exporter
  already picked the master.
- Found the actual channel packing: `Pack_RO_AO_ME` / `Pack_RO_AO` are
  byte-identical to the standalone `-roughness.tga` (R correlation **1.000**),
  G is baked AO (smooth, mean 0.943), B is metalness (bimodal on the hunting
  knife: mean 0.456, std 0.421). The old code copied luminance into
  `metallicRoughnessTexture`, i.e. mostly AO. `SkinRoughness01/02` was
  UNKNOWN, so faces had no roughness at all.
- New `src/app/material_map.py` (slot → role/channel, with the measurements in
  its docstring) and a rewritten `material_export.py`: per-mesh glTF PBR
  material with baseColor (+alpha MASK/BLEND), metallicRoughness (G=roughness,
  B=metalness), occlusion (R), normal (Y convention tested per mesh, stored
  kept and marked unproven when the test cannot discriminate), emissive only
  when the slot exists. Preview materials are **replaced**, not appended;
  unresolved meshes get one grey material plus a reason.
- Assemblies are now augmentation targets (`ui_main`), including
  single-archive sets. Export dialog gained "Texture resolution"
  (Maximum / <=4096 / <=2048 / <=1024 / <=512); default is the game maximum.
  Every map records resolution, format, mips, dict/inline source and canon
  path in `material_manifest.json` and in the GLB's `extras.tloukit`.
- Verified end-to-end (offscreen `Main._do_export_assets`, Ellie Default,
  9 PAK, LOD0): 56 textured / 4 unresolved materials, 208 maps, assembly
  30 materials / 62 images / 104 maps, Khronos 0 errors / 0 warnings,
  Blender 5.2.3 renders before/after. Unresolved slots are exactly the
  layer/mask slots (blood, dirt, makeup, wetness) plus `scrunchy` and `tear`,
  which have no base-colour map in the data.
- Tests: **173 passed / 1 skipped / 3 errors** (the same 3 missing Ellie fixtures; skip = opt-in live test).
  New: `test_material_slot_map.py`, `test_material_builder.py` (real PAK).
- Deployed: `TLOUKIT.exe` SHA-256 `86d9b800…b03d1b`, backup
  `TLOUKIT.exe.bak-2026-10-26-materials`. Report:
  `docs/REVIEW_2026-10-26_MATERIALS.md`.

## 2026-10-24 (4) — Lev mystery solved (incomplete selection); ASTRA parity proven; Ellie/Lev assembly recipes

- User-reported Lev export ("no torso/arms, deformed/lost meshes") root-caused:
  `lev-body.pak` contains ONLY pants and shoes on every LOD (9 submeshes
  dumped); the torso/sleeves live in `lev-shirt-nojacket.pak`, which was not
  selected. Full-set raw render assembles a complete Lev (79,512 verts).
- ASTRA parity proven with bytes, twice: (a) exporting all 31 reference Joel
  PAKs yields 31/31 reference GLBs byte-identical (incl. JSON); (b) exporting
  Lev through `glb_export` vs the ORIGINAL ASTRA `Pak`+`Glb` classes gives
  16/16 GLBs byte-identical. Moreover the original ASTRA `load_sources()`
  hard-fails on Lev (`No verified skeleton association`) — our name+bone-count
  resolver is an extension beyond ASTRA, not a deviation. The agent's "2/37"
  compared incomparable assembly GLBs; `parts/LOD*` parity is strict.
- Added verified assembly recipes: `Lev_Default_LOD0` (end-to-end build check,
  9.7 MB models/Lev_Default_LOD0.glb) and `Ellie_Default_LOD0` — so the export
  dialog warns with exact missing PAKs and can build one assembled GLB for
  these characters too. Tests updated/added: **103 passed / 5 skipped /
  3 environmental errors**.
- Deployed: rebuilt `TLOUKIT.exe` (SHA-256 `dd408a59…e529de`), smoke clean.

## 2026-10-24 (3) — Verified agent patch: exact mod index counts, zero stretched faces

- External agent patch (from `TLOUKIT_AGENT_TASK_2026-10-24.zip`) verified
  independently and integrated: mod-PAK `ni` is now recovered only when
  PROVEN — candidate from the next relocated payload boundary, accepted only
  with full vertex coverage, valid terminal triangle and no >0.5 m edges;
  otherwise the submesh is skipped with an explicit reason. This replaces the
  previous skin-map-distance heuristic that produced stretched faces
  (+1626/+78/+3 indices vs vanilla ground truth).
- Independent verification on this machine: agent tests 4 passed; full suite
  **96 passed / 5 skipped / 3 environmental errors** (was 92/5/3); mod export
  (13 PAK, LOD0) — **zero long edges in all GLBs** (was 109+5853+…); ni
  calibration vs vanilla copies 4/4 exact (4011/8481/8178/280 triangles);
  vanilla parity pre-agent vs agent converter **10/10 GLB byte-identical**.
- Calibration fixtures added to the project: `data/mod/ellie_nude_vanilla.psarc`
  (user's mod) and `data/vanilla_stage/` (ellie PAKs from common.psarc) —
  used by `tests/test_mod_index_count_recovery.py`.
- Still open (honestly): the 26-bit mayka holes (Ellie common.psarc) — agent
  found no proof for an alternative bit layout, decoder unchanged; hybrid
  jacket submeshes and LOD1-3 mod copies without provable ni are skipped with
  exact reasons.
- Deployed: rebuilt `TLOUKIT.exe` + `_internal/`, smoke-quit clean.
  Agent deliverables kept in the project root: `AGENT_REPORT_TLOUKIT_2026-10-24.md`,
  `TLOUKIT_AGENT_TASK_RESULT_2026-10-24.zip`.

## 2026-10-24 (2) — Mod geometry export enabled; Ellie/common findings documented

- User-verified: checkbox UI no longer stalls on the real machine.
- Ellie-from-common.psarc investigation (job `common--1792803749-a3119f`):
  export proven faithful — Blender evaluated verts == GLB accessors (0.0 mm),
  skin binding closed (G·IBM=7.2e-08), decode formula identical to the
  community reference (fmt_nd_pak / nd_pak.bt), decoded AABB matches stored
  AABB per submesh. The "broken" look is source data: body meshes stored with
  26-bit quantization (8/10/8, ~1.4 mm steps vs Joel's 48-bit), arm meshes
  cut at Y=1.247 with the shoulder gap partially covered by the shirt mesh;
  no alternative copies exist in any other game archive. Open question about
  the game's own stitching; ASTRA reference does not cover Ellie.
- Mod geometry export enabled (vendored parser additions, marked + provenance
  note; original ASTRA untouched): mod repackers zero nv/ni in submesh
  descriptors (recovered from stream header n and the index-buffer/skin-map
  boundary with alignment stripping + validated scan fallback) and may store
  uncompressed skinning (unknown==1: interleaved f32 weight + u32 joint pairs;
  verified weight sums exactly 1.0). Per-submesh decode failures are isolated
  into `Unsupported submesh` report entries instead of failing the whole PAK.
- Headless verification: 7 of 8 previously skipped mod PAKs now export with
  valid geometry (indices in range, finite positions/IBM, 1074 bones);
  `part-interaction-mud-character` stays honestly Unsupported (no LODShape
  naming, service prop). Open: 8 "hybrid" jacket submeshes decode to a
  subset of their stored AABB and are skipped with exact reasons (separate
  RE task); the rest of the jacket (14 submeshes, 180k verts) exports.
- Tests: 92 passed / 5 skipped / 3 environmental errors (unchanged baseline).
- Deployed: rebuilt `TLOUKIT.exe` (SHA-256 `8037453b…3968c0`) + `_internal/`
  (230 files), smoke-quit clean. Report updated:
  `docs/REVIEW_2026-10-24_CHECKBOX_AND_GEOMETRY.md` (дополнение от 24.10).

## 2026-10-24 — Checkbox stalls root-caused; assembly completeness surfaced; EXE rebuilt

- Checkbox/PAK click stalls root-caused by measurement (240k-node bench, real
  3.29 GB catalog): UI-thread SQLite in `link_asset`/`asset_changed` (no index on
  `bindings.source`; worst PAK 1281 ms/click), Qt auto-resort on mass check
  changes (+50 % on select-all), and full materialized-subtree walks on root
  toggles (3.3 s select-all over 30 expanded archives).
- Fixed: `binding_source`/`source_path` catalog indexes (one-time migration on
  first launch), `link_asset`/`asset_changed` moved to background `Job`s, tree
  auto-sort disabled (explicit one-shot sort on header click kept), budgeted
  chunked subtree sync (1200 nodes per event-loop chunk, live-index derived,
  reload-safe). Measured after: PAK click 0.7–0.9 ms, folder 29–32 ms,
  root 15 ms, select-all 366 ms (was 3251 ms), states verified consistent 30/30.
- Geometry question closed with evidence: TLOUKIT Joel GLBs are byte-identical
  to the ASTRA reference (5/5, same source PAK SHAs); headless Blender 5.2.3
  import shows the full reference assembly connects (sleeves/forearms, pants/
  boots overlap). Screenshot-20 "scattered parts" = incomplete 4-PAK selection
  (no `joel-pants` legs, no `joel-jacket-nocloth` sleeves); `Icosphere` objects
  in `glTF_not_exported` are importer placeholders, not model geometry.
- Surfaced assembly completeness BEFORE export (dialog note with exact missing
  PAKs, best-covered recipe only), as a log WARNING after export, and in the
  completion dialog informative text (was buried in Details).
- Tests: 92 passed / 5 skipped / 3 environmental errors (baseline 86/5/3); new:
  3 checkbox contracts + 3 assembly-notes regressions.
- Deployed: rebuilt `TLOUKIT.exe` (SHA-256 `69c8bde2…b0a1ee`) + `_internal/`
  (230 files). Source patch: `TLOUKIT_FIX_2026-10-24.zip`
  (SHA-256 `36f3c887…f17c520`). Review report:
  `docs/REVIEW_2026-10-24_CHECKBOX_AND_GEOMETRY.md`.

## 2026-10-13 — Checkbox responsiveness + Blender geometry validation

- Per-archive `ArchiveSelectionIndex`: leaf toggles O(path depth), folder toggles
  bounded to the subtree, whole-archive choices stay compact (root + exclusions,
  persisted as `unchecked`). Export-button updates no longer call `_collect()` /
  `_pak_selected()` / TOC reads per click; autosave no longer walks visible items.
- Neutral-position gate: Blender imports use ASTRA settings
  (`guess_original_bind_pose`, `BLENDER` heuristic, `NORMALS`, no merge) where
  exposed; smoke reports per-submesh `(source_pak, source_submesh)` errors vs
  GLB POSITION accessors (tolerance 5e-5). `.blend` publishes only after PASS
  with non-empty images; previous scene kept otherwise. Importer residue removal
  narrowed to the proven 42-vertex untagged Icosphere.
- Assembly reporting lists only recipes relevant to staged PAKs; incomplete
  component sets are not presented as complete characters.
- Verified: checkbox ops on 8004-entry bin.psarc <0.5 s; joel-head submeshes 9/10
  identified (unreferenced-vertex compaction + guessed-bind residuals, max
  4.8e-07 on referenced sets); full Joel_Default_LOD0 assembly (29 meshes)
  reimported; `.blend` reopened (13 meshes, 4×893 armatures, 24 images).
- Fixed during integration: completion dialog `import json`; smoke-script
  ReferenceError on removed residue; Blender path bootstrap in export scene
  script; export-button fallback when lists bypass scan; root sync after expand.
- Known: joel-head 9/10 report count mismatch (honest, positions proven);
  Blender status Failed is therefore correct for those exports.

## 2026-10-13 — UI / texture search / skeleton evidence integration

- Integrated `TLOUKIT_UI_MODS_TEXTURE_SKELETON_PATCH` onto the byte-identical
  `TLOUKIT_MODS_PSRAC_FIX_20261012` base (no newer-work conflicts).
- Single context-aware toolbar search (Assets tree vs texture catalogue, no
  second field); All Textures hides the PAK selector, Linked shows it; explicit
  `Textures X–Y of Z · page p/n` counts; no stale asset status on the tab.
- LOD radio indicators explicitly styled for the dark theme; export completion
  dialog shows skip reasons, skeleton/replacement evidence and nested Blender
  import counts (reads manifests + validation.json).
- Exact vanilla-path `replacement_targets` recorded with caveats; skeleton
  ranking prefers same-specificity candidates from counterpart archives.
- Blender smoke now samples up to 8 GLBs, distinct source PAKs first.
- Fixed patch bug: completion dialog used `json` without importing it.
- Verified: 75 passed (+3 environmental fixture errors; 78/78 with fixtures);
  14-PAK real export Partial with 24 GLBs; all 6 LOD0 import in Blender 5.2.2
  with real meshes/weights; portable EXE rebuilt and smoke-tested.
- Known: 8 PAKs Unsupported; texture full-catalog queries ~6 min (out of scope);
  shared game skeleton staged per mesh (identical copies, harmless).

## 2026-10-12 — Mods PSARC browsing, extraction and inner-PAK export

- Mods mode now exposes mod `.psarc` containers as lazy expandable trees
  (`PSARC → folder → PAK/file`), with inner search, per-file errors and a separate
  `Cache/mods_index.json` (TOC reads only, never collides with the game index).
- Extract Archive / Extract Selected Files perform real entry extraction from mod
  containers to `Output/Mods/<archive>--<id>/raw/` (byte-exact, manifests, honest
  statuses). Loose-file handling stays a labelled Copy and refuses containers.
- Export Assets accepts inner mod PAKs; missing same-archive skeletons resolve from
  indexed game archives only after bone-count verification (proven: `ellie-skel.pak`
  from `common.psarc`, 1074/1074). Provenance (container + inner TOC + skeleton
  source) lands in `export_manifest.json`. Missing skeletons report `Needs skeleton`,
  unknown layouts stay `Unsupported` — never a false Success.
- Texture Browser disambiguates All Textures (global catalogue, selector disabled)
  from Linked to Asset (filtered, selector enabled). UI is English-only; RU/EN
  toggle removed.
- New `tests/test_mods_psarc.py` (15 tests) + `docs/MODS_PSRAC_SUPPORT_REPORT.md`.
  Full suite: 63 passed (+3 environmental fixture errors, pre-existing); 66 passed
  with game-extracted Ellie fixtures. ASTRA converter untouched.

## 2026-10-10 — Review + Texture Browser

- Проверены оба ZIP, создан полный inventory CRC/SHA.
- Исправлены маленькие PSARC, пробелы/слеши TOC, Windows paths, collision, streaming/cancel/partial statuses.
- Исправлены дерево/папки/sort/выбор, retry failed index, Cache/State isolation, отмена export preparation и background scan.
- Исправлены Khronos gate, потеря assemblies при cleanup и неоднозначные skeleton contexts.
- Добавлены SQLite catalog, All/Linked, provenance Inspector, 2D channels, Qt/OpenGL preview, manual role/Y/alpha и все LOD.
- GLB embedded PNG + организованный PNG Output/manifest; ASTRA geometry converter сохранён побайтно.
- Подтверждённое BC decoding/row pitch; 0x1C, signed variants и неизвестные slots не угадываются.
- Optional Blender exporter реализован; его выполнение не проверено.
- Relative Python 3.12 build, проверенный Windows EXE; устранена чужая ICU DLL из build PATH.
- 47 regression tests + реальные geometry/material/Khronos/GUI/frozen checks. Старые отчёты отдельно помечены.
