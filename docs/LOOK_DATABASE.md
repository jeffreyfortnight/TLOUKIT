# База «образов» персонажей (look database) — как игра собирает пресеты

**Статус: доказано чтением файлов игры, 28.10.2026.** Проверено на установленной
The Last of Us Part II Remastered (Steam), файлы только читались.

---

## 1. Где лежит ответ

```
build/pc/main/bin.psarc
    dc1/look2/characters.bin          1.48 МБ — все «образы» (looks)
    dc1/level-sets/level-sets-menu.json    список играбельных образов (No Return)
    dc1/level-sets/level-sets-rogue.json   тот же список для режима «Rogue»
    dc1/level-sets/level-sets-model-viewer.json  просмотрщик моделей
```

`bin.psarc` — обычный PSARC (77 МБ), внутри 7958 `.bin` и 44 `.json`.
Файл **не сжат**: в нём есть таблица имён обычным ASCII. Формат — «00CD»-контейнер
Naughty Dog; разобран по указателям, см. `src/app/look_database.py`.

## 2. Формат `characters.bin` (проверено)

```
+0   "00CD"
+4   u32  версия = 1
+8   u32  конец таблицы (0x163DD8)
+12  u32  начало пула имён (0x13C710)
+16  u32  1
+20  u32  0x520
+24  u32  0x28

пул имён: NUL-разделённые, отсортированы; ссылки — АБСОЛЮТНЫЕ u32-смещения в файле

запись образа (look):
    +0    u32 имя образа
    +4    0
    +8    u32 имя скелета (…-skel)
    +12   0
    +16   u64 хэш
    +24   u32 (обычно пустая строка)
    +40   u32 «movers» (вспомогательный меш повязки), может быть пусто
    +56   u32 второй «movers»
    +152  u32 указатель на массив мешей
    +160  u32 количество мешей

массив мешей: count × 8 байт { u32 указатель на запись части, u32 0 }
запись части: +16 u32 имя меша (например `ellie-head-astro`)
```

Прочитано **1190** записей, 5542 имени в пуле.

## 3. Что это даёт (ответ на вопрос владельца)

### Геймплейные и галерейные образы — это одно и то же
Список `t2r-lvl-rogue-playable-character-looks` (в `level-sets-menu.json` и
`level-sets-rogue.json`) содержит **80** имён: `ellie`, `ellie-patrol`,
`ellie-16-patrol`, `ellie-astro`, `ellie-savage-starlight`, `abby-holster`,
`joel-player`, `lev-player`, `dina-player`, `tommy-player`, `yara-player`,
`jesse-player`, `manny-player`, `mel-player`, `bill-player`, `marlene-player`…

Те же имена встречаются в `looks` уровней: например, `ellie-astro-no-helmet-no-backpack`
на ферме (`tsk-far-abandoned-house`, `tsk-far-barn`, `tsk-far-first-kiss`), `ellie`
в гитарном режиме. То есть **галерея показывает те же образы, что и сюжет**, а не
отдельный набор.

### Состав образа — из данных, а не по имени
Например `ellie-savage-starlight` (скелет `ellie-skel`):

| части (как в игре) |
|---|
| ellie-head |
| ellie-savage-starlight-body |
| ellie-strand-hair-tucked |
| ellie-savage-starlight-r-forearm-bandage |
| ellie-savage-starlight-l-bicep-bandage |
| ellie-santa-barbara-backpack |
| ellie-savage-starlight-leg-holster-r |
| ellie-backpack-gas-can |

Сравните с прежним ручным пресетом: `ellie-hair-cloth` + `ellie-hair-cloth-skel`
вместо `ellie-strand-hair-tucked` и **без** `ellie-santa-barbara-backpack` /
`ellie-backpack-gas-can`. То есть ручной каталог был неточен — теперь пресеты
берутся из игры.

`ellie-patrol` — 18 частей, включая `ellie-patrol-hoodie-hood-up`,
`ellie-patrol-barefoot`, `ellie-leg-holster-r` (варианты «капюшон / босиком» —
отдельные меши, а не переключатели).

### Бонусные (кроссоверные) скины — НЕ отдельные образы
26 из 80 играбельных имён не имеют записи в `characters.bin`:

```
ellie-plaid, ellie-seattle-yellow, ellie-santabarbara-pride,
ellie-iconic14-{fantavision, arc-lad, death-stranding, destiny, mortal-kombat,
                hotline-miami, siren, wipeout, killzone, ps},
abby-santabarbara-{twisted-metal, war-monsters, genji, syphon, jd, getaway,
                   mark-kri, ps, hotline-miami}-holster,
abby-{santabarbara-skin, jacket-orange, tracking-patch, nd}-holster
```

В пуле имён вместо образов находятся **материалы**: `objects/characters/ellie-t1x/
parts/ellie-shirt-01/ellie-shirt-fantavision:default`,
`objects/characters/abby/abby-santa-barbara-tshirt-twisted-metal:default`.
Отдельно есть образы-варианты с суффиксом `-skin` (`ellie-iconic14-alt-skin`,
`ellie-santabarbara-skin`, `abby-santabarbara-alt-skin`) — у них **другой набор
частей** (8 против 11 у `ellie-iconic14-alt`).

### 3.1 Alias-дескриптор скина (найден и разобран 29.10.2026)

Таблица «скин → материалы» — это **не отдельный файл**, а alias-дескриптор в том
же `characters.bin`. Имя скина индексируется FNV-1a 64; запись индекса
`{u64 хэш, u64 хэш2, u64 указатель}` ведёт на дескриптор:

```
alias:
    +0     u32 имя базового образа
    +8     u64 хэш этого имени (обратная проверка — не доверять одному совпадению)
    +0x10  u32 указатель на массив частей, +0x18 u32 количество   ← ОТРИСОВКА
    +0x20  u32 указатель на массив cloth-частей, +0x28 u32 количество ← ФИЗИКА
массив частей: count × 8 байт { u32 указатель на запись части, u32 0 }
запись части (+0x10):  +16 u32 имя меша
                       +0x58 u32 список «базовых» материалов
                       +0x60 u32 список «скиновых» материалов
список: { u64 count, u32 смещение массива имён, u32 0 }
        далее count × 8 байт { u32 смещение имени, u32 0 }
```

**Два массива — это разные типы записей, а не половины одного списка.**
Проверено на всех 26 играбельных скинах:

| | `+0x10` | `+0x20` |
|---|---|---|
| смысл | части, которые рисуются | cloth-симуляция (ткань/коса/капюшон) |
| имена | любые | **всегда** оканчиваются на `-cloth` |
| `+0x30/+0x34` | `0x136ff8` (общая пустая структура) | две фиксированные хэш-константы `0x714bbeb6`, `0xf2de030e` |
| `+0x48/+0x50/+0x54` | обычно пусто | указатели на другую структуру |
| `+0x58` | список материалов | `0x136ff8`, то есть **не** список |

Отсюда правило: **в пресет идут все части из `+0x10`, включая те, у которых
списки материалов пустые** (`ellie-backpack`: «замены нет» ≠ «части нет»).
Массив `+0x20` не добавляется — это cloth-симуляция.

**Почему cloth не теряется.** У скинов Ellie три cloth-PAK (`ellie-plaid-jacket-cloth`,
`ellie-seattle-hoodie-yellow-cloth`, `ellie-seattle-hoodie-string-yellow-cloth`)
**не поставляются ни в одном проиндексированном архиве** — их физически нельзя
экспортировать. У Abby `abby-braid-cloth` есть, но это cloth-версия той же косы,
а статическая `abby-braid-nocloth` уже входит в базовый образ (119/1165/225…
вершин против 119/1062/215…), поэтому добавление дало бы вторую косу.

**Про «два капюшона» у `ellie-seattle-yellow`.** В массиве `+0x10` лежат и
`hoodie-up` (капюшон надет, меш `seattle_hood_up_mesh_lod0`), и `hoodie-nocloth`
(капюшон снят, меш `seattle_hood_down_mesh_anim`). Это **не наша ошибка**: штатный
образ игры `ellie-seattle` тоже содержит оба. Игра переключает состояние в
рантайме; статический экспорт показывает оба меша — ровно то, что записано в
таблице.

**Правило, без которого падает разбор:** если `+0x58 == 0`, у записи нет
двухсписочной раскладки материалов, и `+0x60` надо игнорировать. В игре там
может лежать посторонний указатель в пул имён: `ellie-seattle-yellow`, часть
`0xCA928` (`ellie-seattle-hoodie-yellow-cloth`), `+0x60 = 0x14C0E4` — это имя
`militia-male-01-torso`, а не список материалов. До этого guard разбор падал с
`ValueError: material binding pointer outside table` и терял весь скин.

### 3.2 Что alias добавляет пресету

**Части.** Alias добавляет части, которых нет в базовом образе. У
`ellie-iconic14-fantavision` это `ellie14-iconic-body` — торс в футболке
Fantavision, `ellie-backpack` и `ellie-backpack-gas-can`; без них пресет
выгружал голову, руки без рукавов, кобуру и браслет, но **без тела и рюкзака**.

Дубли отсекаются по точному имени: на всех 26 скинах пересечение с базой —
только `abby-braid-nocloth` (его перечисляют 10 скинов Abby Santa Barbara, но он
уже есть в базовом образе). Итого 78 записей `+0x10`, из них 68 новых частей.

**Материалы.** Два упорядоченных списка равной длины: базовый материал → скиновый.
На 26 играбельных скинах — **29 записей и 50 замен**. Замена адресуется
конкретному PAK части, а не имени материала: `seattle-jacket:default` встречается
в трёх PAK `ellie-seattle-yellow`, и замена применяется только к своему.

Проверка на реальном экспорте (`ellie-iconic14-fantavision`, 29.10.2026): в
`parts/LOD0/ellie14-iconic-body.glb` материал
`.../ellie-shirt-fantavision:default`, BaseColor — `ellie-shirt-01-fantavision-color.tga`;
базового `ellie-shirt-01:default` в файле нет. То же в собранной сцене
`models/EllieIconic14Fantavision_LOD0.glb`.

### 3.3 Как это повторить

```bash
cd src
# реальный экспорт пресета с материалами, без Blender (~2.5 мин)
TLOUKIT_VERIFY_REAL_DATA=1 TLOUKIT_DATA_DIR="C:/TLOUKIT_WINDOWS_PORTABLE/TLOUKIT_Data" \
  .venv/Scripts/python.exe tools/verify_export_scenarios.py game \
  "Ellie — Iconic14 Fantavision" --materials --no-scene
# тесты формата и замен
.venv/Scripts/python.exe -m pytest tests/test_skin_material_overrides.py -q
```

**Грабли:** без `TLOUKIT_DATA_DIR` `settings.app_dir()` = `src/`, каталог текстур
ищется в `src/TLOUKIT_Data/State/textures.sqlite`, которого нет — стадия
материалов молча возвращает «каталог не построен» (до 29.10 это ещё и падало с
`KeyError: 'maps'`). Реальный каталог лежит в корне проекта:
`TLOUKIT_Data/State/textures.sqlite` (3.7 ГБ).

Второй признак проблемы: в логе нет строки `skin material overrides: preset …`.



## 4. Что с этим сделано в программе

`character_variants.load_from_game(root, index)`:
1. открывает `bin.psarc`, читает `dc1/look2/characters.bin` (`look_database.py`);
2. берёт список играбельных образов из `level-sets-menu.json` / `-rogue.json`;
3. для каждого образа строит пресет: части → PAK (`<часть>.pak`), архив — из
   индекса содержимого;
4. для 26 скинов без своей записи читает alias: базовый образ + добавленные части
   + упорядоченные замены материалов (`Variant.material_overrides`);
5. заменяет ручной каталог; в лог пишется источник
   (`bin.psarc :: dc1/look2/characters.bin`).

Проверено (29.10.2026, запуском): **1204 пресета** собираются; у 26 — overrides
(29 записей, 50 замен); частей с ненайденным PAK нет.

## 5. Что осталось открытым

1. Части alias **без** пары материал-замен (`ellie-backpack`, `*-cloth` физика
   волос/капюшона) в пресет не добавляются: не доказано, дополняют они базу или
   заменяют её. Для скинов Abby это значит, что остаётся базовый `ponytail`
   вместо `abby-braid-cloth` — геометрия верная, вариант без cloth-симуляции.
   Нужен отдельный эксперимент: сравнить, что показывает игра.
2. Образы NPC (около 1100 записей: `militia-male-03-backpack-crowd` и т. п.)
   теперь тоже попадают в пресеты (фильтр по персонажу в UI).
3. `movers` (+40/+56) — вспомогательные меши повязок; в экспорт не берём.
