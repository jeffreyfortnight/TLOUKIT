# Исследование комьюнити-модов TLOU2 (2026-10-27)

**Источники:** папка `C:\TLOUKIT_WINDOWS_PORTABLE\comunity mods` (4 мода), файлы игры
на этой машине (`build/pc/main/*.txt`, PSARC), бинарные строки ASI-плагинов.
Интернет-часть (авторы/инструменты/дискорды) — отдельным дополнением, агент ещё работает.

---

## 1. Что лежит в папке

| Мод | Nexus | Файлы | Что внутри |
|---|---|---|---|
| Ellie Nude 7.2 | 821 | `ellie_nude_empty.psarc` (130.5 МБ), `ellie_nude_vanilla.psarc` (130.5 МБ) | 13 PAK актёров Элли + 8–9 bin/dc1 баз + манифест; варианты отличаются **только** одним доп. скриптом `ss-hide-flashlight-when-no-backpack.bin` в "empty" |
| Dina Nude 1.1 | 900 | `DinaNude.psarc` (178 МБ) + readme | 11 PAK Дины + `bin/dc1/look2/characters.bin`; варианты (Topless/Bottomless/NoBackpack/NoGear/Shaved) — отдельные PSARC |
| CalcioElite's Spawner 2.9 | 846 | `CalcioElite's Spawner.asi` (13 МБ), `modloader.asi`, `winmm.dll`, `mods/weaponspawn.psarc` (3 КБ) | ASI-тренер (спавн NPC/оружия, ImGui-меню F12); weaponspawn.psarc из мода wowee (Nexus 252) |
| Script Loader 1.0 | 903 | `ScriptLoader.asi` (261 КБ) + readme | Добавляет скриптовые модули игры из мод-PSARC |

Вся экосистема держится на **ndmodloader** (Nexus 32, требует его каждый мод):
`winmm.dll` (DLL-proxy ASI loader) + `modloader.asi` кладутся рядом с `tlou-ii.exe`,
мод-PSARC'и — в папку `mods/` внутри папки игры.

---

## 2. Как работает ndmodloader (из строк `modloader.asi`)

- Хукает загрузку архивов игры (directstorage: заголовок/список записей/таблицу блоков
  PSARC), мержит все мод-PSARC в **`modloader-merge.psarc`** и подсовывает игре.
- Парсит `<имя_мода>-pak68.txt` из каждого мода (внутри PSARC или рядом) с директивами:
  - `level-name <level>` — начало блока уровня;
  - `actor <name>` — актёр `<name>` на этом уровне берётся из мода;
  - `remove-actor <name>`, `part-module <name>`, `remove-part-module <name>`, `module <name>`;
  - `symbol material-param` — у Ellie-мода (соответствует `bin/dc1/material-param.bin` в PSARC).
- Спец-мержит базы `bin/dc1/look2/characters.bin` и `bin/dc1/look2/weapons.bin` (это
  позволяет модам менять луки/материалы персонажей без редактирования геометрии).
- Есть ImGui-меню в игре: «refresh mods list», «open mods folder».

**Script Loader (903):** мод кладёт скомпилированный скрипт в `bin/dc1/<module>.bin`
+ текстовый `<мод>-scripts.txt` в корне PSARC (`module <имя>`, `spawn <скрипт>`);
загрузчик регистрирует модуль в списке модулей игры и стартует скрипт на игроке
в каждом уровне. Игра получает полноценные скриптовые моды без правки игровых файлов.

---

## 3. Разбор Ellie Nude 821 — главный доказательный экспонат

### 3.1. Структура мод-PSARC

Пути внутри зеркалируют игровые:
```
actor97/ellie-intergalactic-body.pak     ← переопределяет игровой PAK по тому же пути
bin/dc1/look2/characters.bin             ← база луков (мержится загрузчиком)
bin/dc1/material-param.bin, modules.bin, ss-*.bin  ← скриптовые базы
ellie_nude_empty-pak68.txt               ← манифест (в корне PSARC)
```

### 3.2. Манифест

71.8 КБ, 1992 директивы `actor`, 125 `level-name`, 1 `symbol`:
```
level-name aef-script
actor ellie-astro-backpack
actor ellie-intergalactic-jacket
...
```
Т.е. мод перечисляет для КАЖДОГО уровня игры, каких актёров Элли заменить.
Грамматика совпадает с **игровым** `build/pc/main/pak68.txt` (2.7 МБ, 44328 `actor`,
17514 `symbol`, 3073 уровня, директивы: actor, symbol, package, render-settings,
cache, sound-bank, vox-character, particle-module, ir-pack, lut-table) — мод лишь
переопределяет часть игровых привязок уровня→актёр.

### 3.3. Сравнение мод-PAK с ванилью (sp-common.psarc этой машины)

| PAK | Ваниль | Мод | Вывод |
|---|---|---|---|
| `ellie-swim-body.pak` | 5 295 888 | **байт-в-байт тот же** | не менялся |
| `ellie-intergalactic-body.pak` | 6 694 560 | тот же размер, **байты другие** | точечная правка на месте |
| `ellie-intergalactic-jacket.pak` | 4.2 МБ, 6 submesh, 39 VRAM_DESC | **116 МБ, 16 submesh, 57 VRAM_DESC** | пересобран с нуля репакером |

### 3.4. Донор раскрыт

В модовой «куртке» Элли сабмеши называются:
`growhouse_body_lod0_LODShape*`, `growhouse_panty_lod0_LODShape3`,
`hybrid_LODShape*_top_p0 / _shorts_p1 / _belt_p0 / _boot_left/right_p0 / _hardware_p1`.

`growhouse_body` — это тело **Дины** (см. DinaNude.psarc: `actor97/dina-growhouse-body.pak`).
Автор взял ню-тело Дины как донора, собрал с ним hybrid-куски одежды и упаковал
этот PAK актёром куртки Элли. Нуд-эффект = переопределение актёров куртки/штанов
теловым донором через манифест, геометрия самого тела может не трогаться вовсе.

### 3.5. Подпись репакера

Мод-PAK'и хранят потоки **несжатыми** (4.2 МБ → 116 МБ) и **обнуляют nv/ni** в
дескрипторах сабмешей — в точности то, что мы уже знаем и умеем восстанавливать
(changelog 2026-10-24(3)). Игра восстанавливает счётчики сама — иначе моды бы не работали.

---

## 4. Проверка нашим кодом

- `psarc_adapter` читает все 4 мод-PSARC (тот же формат: block 65536, как у игры).
- `pak_adapter.inventory` парсит мод-PAK'и без ошибок.
- Продакшн-экспорт (`glb_export.export_paks_to_glb`) на модовой куртке 821:
  **8 сабмешей / 127 996 вершин / 110 616 треугольников / 1074 кости / до 12 влияний /
  2 UV-слоя** — донорское тело Дины полностью декодировано.
  19 сабмешей пропущены: наш консервативный `_infer_mod_index_count` не смог
  ДОКАЗАТЬ индексы (нужна валидная триангуляция, полное покрытие вершин, без длинных
  рёбер). У 821-репакера часть сабмешей не проходит доказательство — это честный
  skip, но для OUR pipeline может потребоваться ослабить/доработать доказательство.

---

## 5. Выводы для пайплайна «куб на кости Элли»

Ров-трип доказан сообществом целиком, и каждый его кусок нам уже подвластен:

1. **PAK-редакция.** Взять ванильный PAK Элли, добавить/заменить сабмеш (куб:
   8 вершин, 12 треугольников, skin-веса на 1 кость), записать в стиле репакеров:
   несжатые потоки, nv/ni можно корректно проставить (мы знаем формат лучше, чем
   нули) + skinning unknown==1 (интерлив f32/u32) уже декодирован нами.
   Материал — сослаться на существующий слот/текстуру PAK (VRAM_DESC/TEXTURE_TABLE
   уже в PAK). Новая своя текстура — второй шаг (новая запись TEXTURE_TABLE/VRAM_DESC + DDS BC1).
2. **PSARC-писатель.** Формат стандартный PSARC (наш парсер знает всё: TOC 30-байт
   записи, блоки 64К, zlib). Мод-PSARC можно писать несжатым или zlib — читается загрузчиком.
3. **Манифест.** `<имя>-pak68.txt`: `level-name <уровень>` + `actor ellie-...` для всех
   уровней, где живёт Элли (список уровней есть в игровом pak68.txt / можно скопировать
   список из Ellie-мода — 125 уровней).
4. **Установка.** Пользователь ставит ndmodloader (Nexus 32) один раз: `winmm.dll` +
   `modloader.asi` рядом с tlou-ii.exe; наш PSARC кладёт в `mods/`. Никаких ASI-разработок
   с нашей стороны не нужно.
5. **Проверка в игре** — галерея персонажей/No Return, как ты предлагал.

Критические незакрытые техвопросы (до первой сборки куба):
- запись GEOMETRY_1-потока вершин (bit-order/квантование — декодер есть, энкодер нет);
- запись skin-map (формат unknown==1 известен из модов — воспроизводим его);
- MATERIAL_TABLE_1: сослаться на существующий материал PAK, не создавая нового;
- точные правила, по которым игра берёт PAK из мода: полное имя `actor97/<actor>.pak`
  + манифест `actor` (подтверждено модами 821/900).

## 6. Открытые вопросы

- Чем именно авторы пакуют PAK (инструмент не найден в модах; интернет-агент ищет).
- Почему часть сабмешей 821 не проходит наше доказательство индексов (разные эвристики
  репакера) — понять до написания нашего writer'а.
- Требования CalcioElite: weaponspawn.psarc из мода 252 — если будем давать оружие из скриптов.

---

## 7. ДОПОЛНЕНИЕ: интернет-исследование (агент, 27.10.2026)

### 7.1. Авторы и инструменты экосистемы

| Инструмент | Автор | Доступ | Роль |
|---|---|---|---|
| ndmodloader (Nexus 32) | **uxh** (uxhh) | бинарник, исходников нет | загрузчик модов; опции modloader.ini: ShowConsole, MountOrder, ModFolder, EnableModMenu (HOME), EnableDevMenu (Ctrl+~) |
| **ndarc** (Nexus 31) | uxh | бинарник | **единственный публичный PSARC-писатель**, которым собирают моды (ZLib/Oodle/DirectStorage); «UnPSARC не создаёт PSARC, читаемые TLOU2» |
| ScriptLoader (Nexus 903) | **nudemaster64** (вероятно и автор Dina Nude 900) | бинарник | компилирует и грузит ND-скрипт-модули; загружен 25.10.2026 |
| fmt_nd_pak (GitHub, 72★) | alphazolam (alphaZomega) | Python/Noesis, открыт | для TLOU2: extraction + **texture injection only**; геометрическая инъекция есть только для Uncharted LC |
| nd_pak.bt (GitHub) | alphazolam | 010 Editor шаблон | стандарт ручной правки PAK (материал-параметры, подмена texStruct-оффсетов) |
| ActorBrowser | Speclizer | закрытый (Patreon) | редактор characters.bin (пайплайн «Play as Joel» Nexus 26) |
| t2-pak-research (GitHub) | icemesh | C++, открыт | спецификация PAK-формата (package-def.h, geometry1.h, texture-dictionary.h, spawner-group.h, sidbase.h) |

Документация pak68: Nexus articles 5 и 6 (автор uxhh): полный список директив для
level-name — `actor, package, sound-bank, ir-pack, cache, symbol, render-settings,
part-module` + `remove-*`; для level-set — `level, level-pc, actor, actor-pc,
level-set, level-set-pc, look` + `remove-*`.

Сообщества: TLOU Modding discord (discord.gg/qzwXmPaGjz), Uncharted Modding discord
(discord.gg/APQr5GgUeC). Ключевые фигуры: uxh, bigdragon, Wedge, icemesh, Speclizer,
DeepQuantum, alphazolam. Прочее: DeepQuantum/dconstruct (дизассемблер DC-скриптов,
ассемблера нет), VIPO777/NdGameSdk (C++ ModSDK), mwith77/TLOU-Plugin-Loader,
Ekey/U4.PSARC.Tool (распаковка).

### 7.2. Пробелы сообщества (= наша ниша)

1. **Инъекция новой геометрии в TLOU2 PAK — публично НЕ существует.** fmt_nd_pak
   умеет это только для Uncharted LC. Полный пайплайн «Blender → PAK» есть только в
   закрытых инструментах авторов ню-модов, нигде не опубликован.
2. Анимации: только подмена существующих; импорт/экспорт новых — нет.
3. Скиннинг новых мешей — не документирован; частые баги swap-модов (пропавшие ноги,
   ступни, текстурные кольца) — следствие.
4. Ассемблер DC-скриптов отсутствует в открытом доступе (ScriptLoader закрыт).
5. material-param.bin — формат не опубликован.
6. Ломкость при патчах игры (characters.bin v1.5 сломал экосистему).

TLOUKIT — единственный известный открытый Python-инструмент с Blender-пайплайном
и устойчивостью к обнулённым nv/ni. Целевой пайплайн (куб на кости) закрывает пробел №1
и частично №3 — именно то, чего сообщество ждёт и не имеет.

### 7.3. Коррективы в план

- PSARC-писатель: писать свой (формат известен, наш парнер читает мод-PSARC) —
  независимость от закрытого ndarc; для проверки совместимости можно прогонять
  наши PSARC через ndarc-распаковку/загрузчик ndmodloader.
- Сверка деталей PAK-формата перед писателем: icemesh/t2-pak-research (headers) +
  nd_pak.bt + наш vendor/astra_convert.py.
- Дистрибуция наших модов: PSARC + `<имя>-pak68.txt` под ndmodloader — фактический
  стандарт, ничего изобретать не нужно.

---

## 8. Постскриптум: фикс декодера и материалов (27.10, вечер)

- 19 «недоказуемых» сабмешей куртки 821 разобраны по байтам: 6 алиасов (байт-доказательство),
  2 span-fill-подмножества, 8 плато-восстановлений (граница +3; калибровочный «ambiguous»
  меш теперь восстанавливается байт-в-байт с ванилью — тест обновлён), 2 с сменой порядка бит,
  2 (`hybrid_LODShape{0,1}_shorts_p0`) остались — отправлен
  `TLOUKIT_RESEARCH_INDEX_RECOVERY_2026-10-27.zip`. Итог: 46/48 на куртке, Dina — 100%.
- Материалы режима Mods: найден баг (мод-PSARC исключался из fallback-индексации
  биндингов → 0 текстур). После фикса e2e через реальный путь программы:
  21 материал / 80 карт / 1024x1024, Khronos 0/0. 602 unresolved — layer/mask-слоты
  (кровь/грязь/макияж), намеренно игнорируются, как в игровом экспорте.
- EXE пересобран (`20b97069…1edf`), бэкап `TLOUKIT.exe.bak-2026-10-27`. Моды разложены в
  `TLOUKIT_Data/Mods/Source` (4 PSARC), старая версия удалена.
