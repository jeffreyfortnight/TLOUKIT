# Независимое исследование текстур

## Источники и граф

Прочитаны байты 31 уникального Joel PAK, 314 payload с SHA-256, 226 PNG и пяти textured GLB. `.blend` не открывался. Полные исходные PSARC/словарные PAK не приложены: offsets и SHA в чужом JSON не доказывают их фактические байты.

Новый `texture_format.PakView` восстановил **1798 binding groups**, **8202 submesh/slot references всех доступных LOD**, **340 уникальных ключей**. Множество `(PAK, material, fetch, key)` совпало с предоставленным графом: missing=0, extra=0. Это подтверждает цепочку внутри PAK, а не отсутствующий PSARC.

Полная таблица: [verified_material_graph.csv](docs/evidence/verified_material_graph.csv). Она сохраняет PAK/submesh/material/slot, key, формат, размеры, confidence, source path и адреса descriptor. PSARC, которого нет, явно указан как Unresolved. Детали по PAK/LOD: [research_detail_summary.json](docs/evidence/research_detail_summary.json).

Confirmed для приложенного layout: submesh descriptor 192 байта, pMat по +72; texture descriptor 48 байт; aux по +24, key aux+8; material counts +272; VRAM key +56, format +72, mips/width/height +80/+84/+88. Fixup с относительным нулём — валидный указатель. Полезная нагрузка читается по payload base + offset с проверкой границ.

Точные первичные роли: BaseColor 90, Normal 90, AO 57, Roughness 8; UNKNOWN 1553 binding groups. UNKNOWN сохраняет raw fetch, slotId, const_1b, aux words, submeshes и LOD. Исходный confidence, ошибочно содержащий строку имени материала, не принимается за оценку.

## Декодирование и качество

Чистый импорт: **345 sources / 1674 texture records / 1798 bindings**. Из 1360 локальных VRAM records декодированы 1330; 30 записей 0x1C — Unsupported. Все 314 уникальных внешних payload прошли SHA/size и decode. Повторный импорт SHA из другой папки не создаёт дубликат.

Наблюдались BC1 0x47/0x48, BC4 0x50, BC5 0x53, BC7 0x62. BC3 поддерживается стандартным decoder, но реального BC3 в приложенных данных нет. Signed BC4/BC5 не выдаются за unsigned. Декодируется mip0; mips/full payload SHA сохраняются, хвост не интерпретируется.

У **896** локальных 64×64 BC1/BC4 записей проверены нулевые 128 байт после каждых 128 полезных байт строки блоков. Удаление padding устраняет полосы без изменения UV. Правило ограничено width=64, height=64/128 и проверкой всех padding bytes. Старый порог «28 плотных строк из 32» пропускал редкие маски. Evidence: row_pitch_checks.json и synthetic padded/dense regression.

Из 175 PNG, указанных в texture_metadata.json, **144 совпали пиксельно**: 68 BC1, 59 BC4, 17 BC7. Все 27 BC5 отличаются из-за старого обязательного Y-flip; при явном flip новый decode совпадает **точно, max difference=0**. Ещё четыре BC4 воспроизводили ошибочное чтение padding; исправленный decode отличается обоснованно. [Разбор различий](docs/evidence/provided_png_differences_explained.json). Все 226 предоставленных PNG отдельно открыты и загружены, что само по себе не доказывает визуальную семантику.

64×64 сохраняется как 64×64, без искусственного апскейла. Автовыбор требует exact key, canonical art path, первичный fetch role. Более крупный **прямо проиндексированный** dictionary должен также иметь тот же BC format, корреляцию сглаженного RGB ≥0.97 и MAE ≤0.08 (0–1). Из прошедших выбирается максимальная площадь. Пороги — инженерная проверка соответствия, не доказательство игрового shader; есть позитивный/негативный regression test.

Внешние 314 payload остаются **Partially confirmed**: байты/SHA/размеры подтверждены, реального dictionary header нет. Путь и correlation сохранены в payload_decode_checks.json, слабые совпадения не скрыты. Автоматически такие payload не назначаются; ручной выбор маркируется и не повышает confidence.

## 2160p

Во всех 1798 группах / 8202 развёрнутых ссылках Joel нет имени `2160p`. Предоставленный nd_dict_index.json содержит **36 worlds, 48 dictionaries, 47955 key records**, но не содержит ни одного словаря с 2160p в имени. `gui2-textures-ingame-menu-2160p.pak` среди входных PAK отсутствует.

Старый вывод «0 ссылок по grep 2711 строк» подтверждает отсутствие в своей таблице, но не исключает совпадения ключей в непредоставленном GUI PAK. Глобальный вывод — **Unresolved**. Нужен этот PAK/VRAM descriptors либо point-read исходного PSARC. Ни один материал по имени 2160p не назначен.

## Геометрия и Blender

31 Joel PAK заново экспортированы: 117 отдельных GLB/rig outputs + шесть assemblies = **123**. В **115** GLB добавлены материалы. Совпадают исходный BIN prefix, nodes, skins, accessors, исходные bufferViews, attributes и indices. Пять входных textured GLB сравнены с новой геометрией: **290 attribute arrays**, indices, nodes и skins совпали точно. Evidence: export_verification.json.

Старый Blender-отчёт указывал 34 meshes / 104208 vertices / 139974 triangles; проверенная ASTRA-сборка пяти частей — 29 / 104614 / 139583. «UV split» не объясняет изменение числа треугольников. Причина внутри `.blend` не установлена: Blender не запускался.

BaseColor: sRGB texture. Roughness: G metallicRoughness, B=0. AO: R data. Normal: только manual; исходный Y по умолчанию, flip явно; Z реконструируется из BC5 XY. OPAQUE по умолчанию, MASK=0.5/BLEND только manual. Наличие PNG alpha не доказывает игровую alpha-семантику. Eyes/tear_line и маски автоматически не подключаются.

Blender script создаёт LOD collections и относительные PNG, но **не запускался**. Скриншоты evidence — Qt preview, не Blender render. Грубые/непрозрачные участки волос/бровей и нерешённые глаза не объявляются точным игровым видом.

## Неизвестные поля

| Поле | Статус | Наблюдение | Что необходимо |
|---|---|---|---|
| 0x1C | Unsupported / Unresolved | 30 records, raw metadata сохранены | Layout/pitch и контрольное изображение; совпадения номера с DXGI мало |
| slotId / const_1b | Unresolved semantics | Позиции/сырые значения прочитаны | Контрольные материалы и shader parameter mapping |
| aux.dataPtr / fetchMap | Unresolved | key aux+8 подтверждён, остальные слова сохранены | Layout/signatures и пример с известной семантикой |
| Tail / mip chain | Unresolved | Full payload SHA и mip count, только mip0 decoded | Pitch/offset каждого mip и контрольный decoder |
| Normal Y | Unresolved | Оба варианта доступны, прежний auto-flip обнаружен | Контрольный свет/игровой normal convention |
| Alpha / eyes / tear_line / masks | Unresolved | Слоты и кандидаты доступны | Исходный shader и фактическая Blender-проверка |

Целевой glTF follows [Khronos specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) для UV origin, data channels и normal/roughness/AO. GPU viewer использует [Qt QOpenGLTexture](https://doc.qt.io/qt-6/qopengltexture.html). Эти источники определяют API/целевой формат, а не внутренний формат TLOU.
