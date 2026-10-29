# Реальные результаты проверок

2026-10-10: Windows 11 10.0.26200 x64, Python 3.12.14, PySide6 6.11.0, NumPy 2.3.5, Pillow 12.3.0, lz4 4.4.5, texture2ddecoder 1.0.6, pytest 9.1.1, PyInstaller 6.22.3.

| Проверка | Фактический результат | Evidence в docs/evidence |
|---|---|---|
| Оба ZIP, entries, CRC/SHA | 84 + 897 файлов, CRC PASS, вложенных ZIP нет | input_inventory.json/tsv |
| Предоставленные суммы | 33 PASS, 3 MISSING ZIP | provided_hash_checks.json |
| Исходные автономные тесты до изменений | 14 passed | baseline_tests.log |
| Итоговая pytest suite | 47 passed | tests.log |
| Исторический Cache/State script, portable paths | PASS: clear-all, сохранение, migration, corrupt backup, запреты | legacy_cache.log |
| Synthetic point-read/extract | PSARC raw/zlib × DSAR raw/LZ4, crossing blocks, пробелы, zero length | pytest |
| Повреждения, отмена, paths, partial | PASS на fixtures, Windows case collision | pytest |
| Каталог/выбор/large gate | PASS, SHA dedup, persistent choices, wrong-content reject | pytest |
| Локальные VRAM | 1330 PASS decode, 30 Unsupported 0x1C | local_decode_checks.json |
| Payload | 314 unique SHA, 314 PASS decode | payload_decode_checks.json |
| Предоставленные PNG | 226 полностью прочитаны | png_checks.json |
| Независимый PAK graph | 1798 groups / 8202 refs, graph diff 0 | verified_material_graph.csv |
| Все 31 Joel PAK | 123 GLB: 117 отдельных + 6 assemblies; skipped 0 | export_verification.json |
| Khronos geometry | 123 файла, 0 errors / 0 warnings | khronos_geometry.json |
| Material GLB | 115, structural errors 0, исходные массивы сохранены | material_exports_summary.json |
| Khronos materials | 115 файлов, 0 errors / 0 warnings | khronos_materials.json |
| Пять reference GLB | 290 attribute arrays + indices/nodes/skins совпали | export_verification.json |
| GUI export worker | Пять частей → 1 опубликованная assembly, файл пережил cleanup | gui_export_verification.json |
| Frozen EXE core | 31 PAK, geometry/material export ok=true | frozen_core_verification.json |
| Frozen visible UI | native Windows window, 2D loaded, 3D frames, OpenGL 4.6 | frozen_ui_*.json |
| Orbit / restart / scale | Frame изменяется; 10 полей состояния совпали; DPR 1.25/1.5 | frozen_restart_comparison.json, captures |

47 pytest: исходные tree_paths (3), skeleton_candidates (5), ellie_export_regression (3), export_dispatch_regression (3), плюс 33 новых regression cases. Ellie backpack остаётся Unsupported по неизвестному skin flag; тест проверяет честное ограничение и экспорт поддерживаемых частей.

## Не выполнено

- Blender недоступен: исходная сцена, ноды, новый .blend и импорт в Blender не открывались. Никакого Blender PASS.
- Legacy test_app, test_export_button, test_ui_repair, test_m3_export требуют C:\Games/C:\TLOUKIT и реальные PSARC. Не запускались как «все исходные тесты». Файлы сохранены, import-side-effects исключены из portable pytest. Cache/State script запущен отдельно после адаптации paths.
- Полная игра, production scan многогигабайтных PSARC, GDeflate и неизвестные layouts не проверены.
- Другие ПК/GPU, SmartScreen и подпись EXE не проверены; EXE не подписан.
- Runtime не требует сетевых assets, выполнен без загрузки онлайн-ресурсов. Не было packet-capture/firewall аудита ОС; установка build dependencies использовала pip.
- 125/150% проверены через Qt scale/devicePixelRatio; настройки Windows и физического монитора не менялись.

## Найденное при реальных запусках

Первые неуспешные попытки не выдаются за PASS: WebEngine native crash привёл к замене на Qt/OpenGL. Frozen QtWidgets DLL error устранён исключением чужого Poppler ICU. 150% диагностический capture обнаружил время жизни временного QImage; удержание ссылки исправлено, масштабы перепроверены. Один pytest запуск упёрся в недоступный sandbox TEMP; после переноса TEMP в writable workspace suite реально выполнена повторно.

Команды повторения — INSTALL_AND_VERIFY.md. Логи/JSON содержат фактические результаты и первоначальные абсолютные пути тестовой среды. Они показывают происхождение, но не обещают наличие этих путей на другом ПК.
