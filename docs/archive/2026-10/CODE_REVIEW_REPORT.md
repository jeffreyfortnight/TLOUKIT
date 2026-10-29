# Аудит и исправления

Перечисленные дефекты подтверждены кодом/воспроизведением, исправления внесены. Ошибки новых компонентов, обнаруженные при разработке, также включены. Исторические отчёты отделены от текущих результатов в docs/legacy.

| Severity | File / Location | Reproduction / Evidence | Root Cause | Fix | Regression test / предел |
|---|---|---|---|---|---|
| High | vendor/dsar_low.py:get_toc | Небольшой PSARC отклонялся при чтении префикса | Фиксированное слишком большое чтение | 32-байтный заголовок и bounds TOC | test_point_reads_and_stream_extract, 4 комбинации |
| High | vendor/psarc_low.py:_split_manifest | Путь с пробелом дробился | split по whitespace | Разбор по строкам, регистр сохранён | Point-read/extract fixtures |
| High | psarc_adapter.py, safe_paths.py | Traversal, Windows device/ADS, case collision | Неполная защита путей | Containment, запрет absolute/../ADS/device, collision gate | 10 unsafe path cases; collision test |
| High | psarc_adapter.py:extract_entries | Отмена/пропавший selected file давали неверный итог | Монолитная запись, неполный учёт | Потоковая запись, cleanup, Partial/Cancelled | test_missing_selection_is_partial_and_cancelled_is_not_failed |
| High | ui_main.py:_glb_ok | Khronos errors в прямом ответе игнорировались | Ожидалась другая вложенность report | Поддержаны оба формата | test_khronos_error_gate |
| High | ui_main.py:_do_export_assets | Assemblies объявлялись готовыми, затем удалялись с Temp | Копировался только exp.glbs | Проверка и публикация assemblies; manifest только опубликованных | verify_gui_export.py: 1 реальная assembly сохранена |
| High | export_guard.py / staging | --2 переименование одинаковых PAK ломало rig convention | Потеря контекста исходной папки | Отказ неоднозначному batch до копирования | test_staging_rejects_cross_folder_skeleton_ambiguity |
| High | skeleton_candidates.py | Изменённые слеши давали другой MD5 TOC | Смешение ключа сравнения и исходного пути | Возвращается исходный TOC token | Исходные skeleton tests + slash regression |
| High | cache_ops.py | Можно было удалить произвольный каталог внутри data root | Проверялось только containment | Allowlist Cache/Temp | cache regression + отдельный legacy cache script |
| Medium | search_index.py / ui_main.py | Failed index не перечитывался | Ошибка считалась свежим кэшем | Failed повторяется, error доходит до UI | test_retry_failed_content_index |
| Medium | ui_main.py:reload_tree/on_expand | Пустое дерево после фильтра/повторного раскрытия | Loaded cache не заполнял новые items | Материализация без дублей | test_tree_after_search_and_folder_restore |
| Medium | ui_main.py:state | Папки/sort не восстанавливались | Разные ключи пути, Qt enum conversion | archive+newline+path, enum.value, autosave | Tree regression + frozen restart |
| High | ui_main.py:prepare_export | Повторный запрос/отмена могли продолжить экспорт | Подготовка вне общего job state | Один job, отмена до диалога | test_export_dispatch_regression.py |
| Medium | ui_main.py:initial_scan/on_select | Рекурсивный обход/TOC I/O в callback | Тяжёлая работа на UI thread | Worker scan; details из индекса | Ревью + Windows smoke, полного игрового дерева нет |
| Medium | ui_main.py / mods_copy.py | Выбор Game/Mods смешивался, basename сталкивались | Плоский список назначения | Фильтр по режиму, relative paths, worker copy | Ревью; полная пользовательская Mods-библиотека не запускалась |
| Medium | glb_validate.py | Повреждённый accessor прерывал проверку | Неполный перехват исключений | ValueError/TypeError → failed validation | Malformed fixtures и 238 GLB checks |
| High | BUILD_TLOUKIT.bat / spec | Чужие C:\TLOUKIT и Python пути | Абсолютный build config, неполные runtime data | Relative spec, venv 3.12, необходимые модули/ресурсы | Реальная сборка и frozen checks |
| High | TLOUKIT.spec:ICU | Первый EXE не импортировал QtWidgets | PyInstaller взял несовместимый Poppler ICU из PATH | Не подменять системный Windows ICU | Повторные frozen UI 100/125/150% |
| Medium | texture_format.py:decode | Полосы на 64×64 BC1/BC4 | Padding читался как пиксельные блоки | Проверка всех нулевых padding bytes, ограниченные размеры | Row-pitch regression, 896 локальных записей |
| Medium | texture_catalog.py:import_payload | Дубли после импорта того же SHA из другого пути | Identity по расположению | SHA identity / reuse existing source | test_payload_reimport_same_sha_different_path_is_idempotent |
| High | texture_catalog.py:assignment | Размер/имя не доказывали связь кандидата | Старый слабый gate и строковый confidence | Exact key/path/role; larger direct требует content gate; research manual | No-size-only и larger-direct positive/negative tests |
| Medium | texture_catalog.py:assignment | Choice ссылался на удалённую запись | Reindex переживает manual override | Unresolved без скрытого auto fallback | Stale choice / alpha persistence test |
| High | model_viewer.py | Пробный WebEngine native crash при 3D | Browser runtime неработоспособен в этой среде | Удалён, заменён Qt/OpenGL | Видимый EXE, 12 meshes / 41498 triangles, orbit changes frame |

## Дополнительные результаты

vendor/astra_convert.py совпадает побайтно с исходным ZIP. Геометрический алгоритм не переписывался. Лог ограничен 5000 блоками, DSAR cache — количеством и байтами. Закрытие корректно ждёт отменённые jobs; очистка запрещена во время работы. Исходные PSARC/PAK/ASTRA и исследования не изменялись.

В прежнем исследовании обнаружены неподтверждённое объяснение числа треугольников «UV split», confidence со строкой material вместо оценки, автоматический normal Y-flip без контрольного рендера. Эти допущения не наследуются.

## Неисправимое без отсутствующих данных

- **Unresolved:** Blender-сцена/ноды и сохранение/открытие новой `.blend`; Blender недоступен по условию пользователя.
- **Partially confirmed:** full-game indexing реализован, проверен synthetic DSAR/PSARC и реальными отдельными PAK; оригинальные многогигабайтные PSARC отсутствуют.
- **Unsupported:** GDeflate DSAR type 2, неизвестные layouts, signed BC4/BC5 и 0x1C. Ellie backpack fixture с неизвестным skin flag сохраняет честный Unsupported.
- **Unresolved:** shader stack, masks, normal Y, eyes/tear_line и alpha. Ручной выбор записывается, но не повышает confidence.
- Старые тестовые scripts с C:\Games/C:\TLOUKIT не объявляются PASS без исходного стенда. Перечень выполненного — TEST_RESULTS.md.
