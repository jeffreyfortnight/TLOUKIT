# Архитектура

Обновлено: 2026-10-30 (после полного ревью; до этого документ не менялся с 10.10).

`main.py → ui_main.Main → фоновые jobs → queued Qt signals → интерфейс`.

`PSARC/DSAR → archive_io.Archive → EntryReader → texture_format.PakView → SQLite Catalog → Texture Browser → material_export → GLB/PNG/manifest`.

| Слой | Реализация | Ответственность |
|---|---|---|
| Запуск / диагностика | main.py, diagnostics.py | Обычный запуск и отдельные проверки source/frozen (`--verify-core`, `--verify-ui`, `--preset-list`, `--scene-smoke`, `--export-smoke`) |
| Основное окно | ui_main.py, tree_paths.py, selection_index.py, export_dialog.py, i18n.py (только EN) | Дерево, исходные TOC-пути, поиск, Game/Mods, пресеты (варианты), экспорт. **Известный долг:** экспортный пайплайн живёт методами окна (~5300 строк); кандидат на выделение — ExportService |
| Пресеты | character_variants.py, look_database.py | Каталог 1204 пресета из таблицы образов игры (`bin.psarc :: dc1/look2/characters.bin`) + alias-скины с материалами; встроенный hand-written список как fallback |
| Скелеты | skeleton_candidates.py, pak_caps.py | Правила имён (семейство, цифры авторов модов), проверка числа костей, амбигуитет не «разрешается», а репортится |
| Задачи | jobs.py | Worker, queued signals, отмена; виджеты только на UI thread; один тяжёлый job одновременно |
| Поиск источников | game_locator.py, search_index.py, mods_index.py | Сканирование выбранной папки в worker, исключение mods, повтор failed index; отдельный индекс модов |
| Чтение | archive_io.py, vendor/dsar_low.py, vendor/psarc_low.py | Point-read DSAR raw/LZ4, PSARC raw/zlib, exact MD5 исходного пути |
| Извлечение | psarc_adapter.py, safe_paths.py, mods_copy.py, cache_ops.py | Потоковые куски, безопасные Windows-пути, временный файл, fsync/replace; очистка только Cache/Temp, junction не пересекаются |
| Геометрия | glb_export.py → vendor/astra_convert.py | Конвертер ASTRA сохранён побайтно; rig по точному имени и числу костей, все JOINTS/WEIGHTS; сборка образов из полных наборов |
| Материалы | texture_format.py, texture_catalog.py, material_map.py, material_params.py | Независимое чтение метаданных PAK; доказанная раскладка каналов (R=roughness, G=AO, B=metalness); константы шейдеров игры; неизвестные поля сохраняются |
| Каталог | texture_catalog.Catalog | SQLite WAL, транзакция на источник, fingerprint size/mtime_ns, повтор failed, overrides, canon-путь для кросс-источников |
| 2D / 3D | texture_browser.py, model_viewer.py | Каналы, zoom/pan; Qt OpenGL neutral pose, orbit/pan/zoom, без браузерного движка |
| Экспорт материалов | material_export.py | PNG/material JSON добавляются к копии GLB; исходные BIN/accessors/rig проверяются; глаза (sclera+iris+parallax) — только в .blend |
| Blender | blend_export.py, resources/export_blend_scene.py | Явный внешний Blender; LOD collections, относительные изображения, коллекция-ассет, костные коллекции. **Проверено реальными запусками** (статус «не запускался» устарел 13.10) |
| Проверка | glb_validate.py, tests/, vendor/gltf-validator | Структура + необязательный локальный Node/Khronos; отсутствие = SKIPPED |

## Хранение

По умолчанию `TLOUKIT_Data` рядом с EXE; в source — в корне проекта. `TLOUKIT_DATA_DIR` задаёт другую папку.

- Settings/settings.json — окно, колонки, splitters, фильтры, выбор PAK/текстуры/LOD.
- State/extract_state.json — история; State/textures.sqlite — индекс и ручные назначения.
- Cache — восстанавливаемые индексы/preview; Temp/Jobs — задания.
- Output, Logs, Mods/Source, Work, Ready — отдельные каталоги.

Удаление разрешено только для Cache/Temp с проверкой resolved path; symlinks и junction удаляются как ссылки, цели не затрагиваются. State/Settings/Output не очищаются. Очистка заблокирована во время заданий. Закрытие окна запрашивает отмену и ждёт queued completion с жёстким дедлайном 10 с.

Таблица читает 300 SQL-строк на страницу. DSAR FIFO cache ограничен 32 блоками и 64 MiB, кроме текущего единственного блока (предел 256 MiB). EntryReader держит один PSARC block. Декодирование ограничено 64 Mi пикселей. Отмена проверяется между ресурсами и потоковыми кусками; принудительного прерывания внутри стороннего BC decoder нет.

## Границы

Оригиналы открываются read-only. Repack/injection не реализовывались и не запускались. Size/mtime_ns обнаруживает обычные изменения индекса; это не криптографическое подтверждение всего PSARC. Для прочитанного payload сохраняется SHA-256. Неоднозначные basename/skeleton contexts нужно экспортировать отдельно.

Viewer предназначен для GLB этого приложения: статическая нейтральная поза, базовые роли glTF, упрощённый свет. Нет анимации и точного игрового renderer. BLEND показывается приближённо, без полной сортировки прозрачных треугольников. В файлах остаются полный rig и раздельные LOD.
