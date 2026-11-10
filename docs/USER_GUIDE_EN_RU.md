# TLOUKIT — User Guide / Руководство пользователя

*Written the way it would be posted on Nexus Mods. English first, Russian
after. / В стиле страницы Nexus Mods: сначала английский, затем русский.*

---

## EN — TLOUKIT: a universal modding toolkit for The Last of Us Part II (PC)

### What it is

TLOUKIT is a desktop toolkit for **The Last of Us Part II Remastered (PC)**
that opens the game's own data and puts it back, safely:

- **unpack** any PSARC/PAK, look inside, extract files;
- **export** a character, outfit or single asset to Blender — geometry,
  skeleton, skin weights, materials, textures;
- **edit** geometry, materials and every texture slot, including inside a mod
  that is already built;
- **build** a `.psarc` the game loads, from a mesh you made in Blender.

It is not tied to clothing. Clothing replacement is the best-tested path, but
the same pipeline handles props, weapons, hair pieces, accessories — anything
that is a mesh with a material and a place on a skeleton. New capabilities are
added as they are proven; this page describes what works today.

Two parts:

- **TLOUKIT.exe** — the Windows app: Characters, Outfits, Mod Build, Archives.
- **TLOUKIT Bridge** — the Blender add-on (sidebar → TLOUKIT): part
  identification, weights, bone binding, replacement, export.

### The four workspaces

- **Characters** — pick a character and a look from the game's own table,
  preview it, export a scene for Blender. Four recipes; **Standard scene** is
  the default (one `.glb` + flat `textures/` + manifest — the layout that opens
  cleanly in Blender). The last used recipe is remembered.
- **Outfits** — the browser for what you exported: outfit → part → mesh →
  material → texture maps. Extract a PNG, replace a PNG. Mods are not listed
  here; they live in Mod Build.
- **Mod Build** — projects, built mods and the texture editor:
  - **left** — projects and the mods the game loads. A project shows its
    source export, Blender imports (each with the materials and maps inside the
    GLB), textures and builds. Folders are watched, so a new export appears
    without pressing anything;
  - **middle** — the import list of a project, or the texture slots of the
    selected material;
  - **right** — one slot (preview, Extract PNG, Replace PNG) and the build box.
    The size column shows the resolution the game streams; a `*` means the pak
    itself carries a 64×64 placeholder.
- **Archives** — raw PSARC/PAK: browse, extract, point-read. Game and Mods
  modes.

### Projects

Every Characters export creates a project — one folder with a fixed layout:

```
TLOUKIT_Data/Projects/<Character>_<Look>/
    project.json      what it is: character, look, exports, texture edits
    source/           the Characters export (GLB, .blend, textures)
    blender/          what the Bridge add-on exports back (selection.glb)
    textures/         the PNGs used by texture edits
    build/            finished .psarc files
```

The point is simple: everything that belongs to one mod idea sits in one
place, with names you can read, instead of a date-stamped folder somewhere in
Output. A project can be copied, zipped or moved by hand; it is a plain folder
plus a JSON manifest.

When you open the exported `.blend`, the add-on finds the project by itself and
points its export folder at `<project>/blender`. From there Mod Build lists the
file under the project — no hunting for the right folder.

`New project…` creates an empty one; `Open folders` opens the projects root.

### The standard workflow

1. **Characters** → choose a character and a look → **Standard scene** →
   **Export**. Files land in `Projects/<Character>_<Look>/source/`.
2. Open the exported `.glb`/`.blend` in Blender, bring your own mesh, fit it.
3. In the add-on: **Replace part** (your mesh + the game part) or **Bind to
   bone** for a rigid prop. The add-on writes to `<project>/blender`.
4. **Mod Build** → select the project → the newest Bridge export is picked
   automatically (or use **Browse…**) → **Build mod…**. The one review dialog
   shows what will be replaced (parts, PAK files, distinct meshes, hidden
   copies), the export's maps and the slots they go into, the LOD /
   white-vertex-colour / map options and the output path. **Change materials…**
   opens the full slot table for an unusual export; **Build mod** writes the
   `.psarc` into `<project>/build`.
5. Copy the `.psarc` into the game's `mods` folder (or build straight there),
   launch the game.

### Texture work

- **In an export** — Outfits → pick the mesh → its maps → Extract/Replace PNG.
- **From a Blender export** — the GLB's maps are extracted automatically when
  the export is selected, and the build review shows colour, normal,
  roughness / AO and the strand mask going into the matching slots of **every**
  replaced submesh. Layer slots that would paint the old part's details (mud,
  stitching, panels) are blanked; every miss — no matching slot, or a slot
  shared with a material outside the set — is named in the log.
  **Change materials…** in the review opens the full table: keep, replace with
  a file or blank each slot, for all submeshes or just one ("Applies to").
  Unticking **Apply the export's maps — ON** builds geometry only.
- **In a built mod** — Mod Build → expand the mod → its pak → its material →
  a slot → **Replace…** → **Save mod…**. The geometry is not touched: the
  pak keeps every byte except the texture payload and its 8-byte key. Nothing
  is written until Save; `Revert changes` throws the edits away.
  The preview and `Extract…` use the **streamed master** from the game's
  texture dictionary (the same 64-bit key, the largest copy); a `*` in the size
  column means the pak itself holds a 64×64 stub. If a texture has no master
  (a mod's own key), the copy inside the pak is used.
- **Keep original size** (on by default) resamples your PNG to the
  slot's size, so the pak keeps its length and the mip chain stays consistent.
- Saving leaves the PNGs and a manifest in the project's `textures/` folder —
  the next edit starts from real files, not from memory.

### The Blender add-on (sidebar → TLOUKIT)

- **Outfit** — which part is which; isolate; damage variants.
- **Materials** — per-material texture status.
- **Replace part** — pairs are shown before anything happens: `near` (closest
  by bounding-box centre), `hand` (**Pair 1:1**), **Auto-pair**, **Clear
  pairing**. Four meshes against three parts replaces three and names the one
  without a target. Weights are transferred, the mesh is bound to the game
  skeleton and inherits the part identity.
- **One mesh → all parts** — one garment covering several original submeshes
  (leggings over pants + skein + belt): select your mesh and every part, press
  it once; a copy per part is made, each with that part's weights and identity.
- **Editing an original part** (sculpting the hem of the pants) needs no
  Replace: select the game mesh, **Mark for export**, **Export**. The builder
  replaces that submesh with your edited geometry.
- **Weights** — check, transfer, limit 4/8, clean, pack textures, and
  **Bind to bone**: weight 1.0 on one bone for props, bags, accessories.
- **Bones** — display for a 1000-bone rig; only the bones that move the mesh;
  joint markers.
- **Build** — mark meshes, export `selection.glb` (4 influences) or
  `selection.tloumesh` (up to 8). If the scene belongs to a project, the panel
  shows it and one click sets the export folder to `<project>/blender`.

### Known limits (honest list)

- One mesh per game submesh. Several targets in one export = one multi-part mod.
- Index buffers are 16-bit: a submesh over 65 535 vertices cannot ship.
- Some paks store geometry uncompressed and are read-only for now.
- **No new-submesh insertion yet.** "Adding" geometry means replacing an
  existing part (possibly a hidden one) and skinning it to any bones. A truly
  new submesh — an extra item that does not consume an existing one — needs the
  game's submesh table extended, which is not done.
- Animations, face bones and custom shaders are out of scope.
- Textures whose key is shared by several materials cannot be repainted one by
  one; the editor says so instead of silently repainting them all.

---

## RU — TLOUKIT: универсальный набор для моддинга The Last of Us Part II (PC)

### Что это

TLOUKIT — настольный инструмент для **The Last of Us Part II Remastered (PC)**,
который открывает данные игры и аккуратно кладёт их обратно:

- **распаковывает** любой PSARC/PAK, показывает содержимое, извлекает файлы;
- **экспортирует** персонажа, образ или отдельный ассет в Blender — геометрию,
  скелет, веса, материалы, текстуры;
- **редактирует** геометрию, материалы и любой текстурный слот, в том числе
  внутри уже собранного мода;
- **собирает** `.psarc`, который игра загружает, из меша, сделанного в Blender.

Это не «набор для одежды». Замена одежды — самый проверенный путь, но тот же
конвейер работает для пропов, оружия, волос, аксессуаров — всего, что является
мешем с материалом и местом на скелете. Функции добавляются по мере проверки;
здесь описано то, что работает сегодня.

Две части:

- **TLOUKIT.exe** — приложение: Characters, Outfits, Mod Build, Archives.
- **TLOUKIT Bridge** — аддон Blender (сайдбар → TLOUKIT): определение частей,
  веса, привязка к костям, замена, экспорт.

### Четыре рабочих пространства

- **Characters** — выбор персонажа и образа из собственной таблицы игры,
  превью, экспорт сцены для Blender. Четыре рецепта; по умолчанию —
  **Standard scene** (один `.glb` + плоская `textures/` + манифест — тот
  вариант, который чисто открывается в Blender). Последний выбор запоминается.
- **Outfits** — браузер экспортированного: образ → часть → меш → материал →
  карты текстур. Извлечь PNG, заменить PNG. Модов здесь нет — они в Mod Build.
- **Mod Build** — проекты, собранные моды и редактор текстур:
  - **слева** — проекты и моды, которые загружает игра;
  - **в центре** — список импортов проекта либо текстурные слоты выбранного
    материала;
  - **справа** — слот (превью, Extract PNG, Replace PNG) и блок сборки.
- **Archives** — сырые PSARC/PAK: просмотр, извлечение, точечное чтение.
  Режимы Game и Mods.

### Проекты

Каждый экспорт из Characters создаёт проект — папку с фиксированной
структурой:

```
TLOUKIT_Data/Projects/<Персонаж>_<Образ>/
    project.json      что это: персонаж, образ, экспорты, правки текстур
    source/           экспорт из Characters (GLB, .blend, текстуры)
    blender/          то, что аддон экспортирует обратно (selection.glb)
    textures/         PNG, использованные при правке текстур
    build/            готовые .psarc
```

Смысл простой: всё, что относится к одной идее мода, лежит в одном месте, с
читаемыми именами, а не в папке с датой где-то в Output. Проект можно
скопировать, заархивировать или перенести руками — это обычная папка плюс
JSON-манифест.

Когда вы открываете экспортированный `.blend`, аддон сам находит проект и
ставит папку экспорта в `<project>/blender`. Дальше Mod Build показывает файл
под проектом — искать нужную папку не нужно.

`New project…` создаёт пустой проект; `Open folders` открывает корень проектов.

### Обычный сценарий

1. **Characters** → персонаж и образ → **Standard scene** → **Export**. Файлы
   попадают в `Projects/<Персонаж>_<Образ>/source/`.
2. Открыть экспортированный `.glb`/`.blend` в Blender, принести свой меш,
   подогнать.
3. В аддоне: **Replace part** (свой меш + игровая часть) или **Bind to bone**
   для жёсткого пропа. Аддон пишет в `<project>/blender`.
4. **Mod Build** → выбрать проект → последний экспорт Bridge подставляется сам
   (или **Browse…**) → **Build mod…**. Одно окно показывает, что заменится
   (части, PAK-файлы, уникальные меши, скрытые копии), карты экспорта и слоты,
   куда они лягут, опции LOD / белого вертекс-цвета / карт и путь файла.
   **Change materials…** открывает полную таблицу слотов для нестандартного
   экспорта; **Build mod** пишет `.psarc` в `<project>/build`.
5. Скопировать `.psarc` в папку `mods` игры (или собирать сразу туда),
   запустить игру.

### Текстуры

- **В экспорте** — Outfits → выбрать меш → его карты → Extract/Replace PNG.
- **Из экспорта Blender** — карты GLB извлекаются сами при выборе экспорта, а
  окно сборки показывает, что цвет, нормаль, roughness / AO и маска прядей
  идут в нужные слоты **всех** заменяемых сабмешей. Слои, которые рисовали бы
  детали старой детали (грязь, шов, панели), гасятся; каждый промах (нет
  подходящего слота, слот общий с материалом вне набора) назван в логе.
  **Change materials…** открывает полную таблицу: оставить, заменить файлом
  или погасить каждый слот — для всех сабмешей или одного («Applies to»).
  Если снять **Apply the export's maps — ON**, соберётся только геометрия.
- **В собранном моде** — Mod Build → раскрыть мод → его pak → материал →
  слот → **Replace…** → **Save mod…**. Геометрия не трогается: в pak'е
  меняются только payload текстуры и её 8-байтный ключ. До сохранения ничего
  не пишется; `Revert changes` откатывает правки.
  Превью и `Extract…` берут **мастер** из словаря текстур игры (тот же
  64-битный ключ, самая крупная копия); `*` в колонке Size значит, что в pak'е
  лежит заглушка 64×64. Если мастера нет (свой ключ мода) — берётся копия из
  pak'а.
- **Keep original size** (включено) пересэмплирует ваш PNG в размер
  слота — pak сохраняет длину и mip-цепочку.
- Сохранение оставляет PNG и манифест в `textures/` проекта — следующая правка
  начинается с реальных файлов, а не с памяти.

### Аддон Blender (сайдбар → TLOUKIT)

- **Outfit** — что есть что; изоляция частей; варианты повреждений.
- **Materials** — статус текстур по материалам.
- **Replace part** — пары показываются до применения: `near` (ближайшая по
  центру bounding box), `hand` (**Pair 1:1**), **Auto-pair**, **Clear
  pairing**. Четыре меша против трёх частей заменяют три и называют четвёртый
  без цели. Веса переносятся, меш привязывается к скелету и наследует
  идентичность части.
- **One mesh → all parts** — один предмет одежды закрывает несколько игровых
  сабмешей (леггинсы вместо штанов + подкладки + ремня): выделите свой меш и
  все части, нажмите один раз; на каждую часть создаётся копия со своими
  весами и идентичностью.
- **Правка оригинальной части** (скульптинг низа штанин) не требует Replace:
  выделите игровой меш, **Mark for export**, **Export**. Сборщик заменит этот
  сабмеш вашей отредактированной геометрией.
- **Weights** — проверка, перенос, лимит 4/8, чистка, упаковка текстур и
  **Bind to bone**: вес 1.0 на одной кости для пропов, сумок, аксессуаров.
- **Bones** — отображение для рига на 1000 костей; только кости, двигающие
  меш; маркеры суставов.
- **Build** — пометить меши, экспорт `selection.glb` (4 влияния) или
  `selection.tloumesh` (до 8). Если сцена принадлежит проекту, панель его
  показывает и одной кнопкой ставит папку экспорта в `<project>/blender`.

### Известные ограничения (честный список)

- Один меш на один игровой сабмеш. Несколько целей в одном экспорте — один
  мульти-мод.
- Индексные буферы 16-битные: сабмеш больше 65 535 вершин не поставить.
- Часть pak'ов хранит геометрию несжатой и пока доступна только для чтения.
- **Вставки нового сабмеша пока нет.** «Добавление» геометрии — это замена
  существующей части (можно скрытой) с привязкой к любым костям. Настоящий
  новый сабмеш — дополнительный предмет, не занимающий существующий, —
  требует расширения таблицы сабмешей игры; это не сделано.
- Анимации, кости лица и собственные шейдеры — вне рамок.
- Текстуры, чей ключ общий у нескольких материалов, нельзя перекрасить по
  одной; редактор говорит об этом, а не перекрашивает все молча.
