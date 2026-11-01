# Legacy integration scripts (excluded from pytest collection)

Эти пять файлов — живые интеграционные скрипты времён машины `C:\TLOUKIT`:

- `test_app.py` — smoke точки входа (paths `C:\Games\...`);
- `test_cache_state.py` — persist/очистка кэша/миграция State;
- `test_export_button.py` — гейтинг кнопки Export;
- `test_m3_export.py` — полный 123-GLB регресс ASTRA (пишет в `C:\TLOUKIT\TLOUKIT_Data`);
- `test_ui_repair.py` — repair-поведение дерева, pinned к числам листьев
  конкретной сборки игры (8004/7885).

**Почему не запускаются набором** (аудит 2026-11-01): исполняются на импорте,
пишут в чужой каталог `C:\TLOUKIT` и держат зашитые пути прошлой машины. До
2026-11-01 они лежали в `tests/` под `collect_ignore` в conftest.py — то есть
регрессия в этих зонах никогда не упала бы автоматически.

**Как реанимировать:** переписать каждый как обычный pytest-тест (фикстуры из
`../data`, корень данных через `settings.data_dir()`), вернуть в `tests/`.
Пока этого нет — эти зоны покрытия не имеют, честно помечено здесь.
