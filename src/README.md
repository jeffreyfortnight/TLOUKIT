# TLOUKIT — исходники

Здесь только код и сборочные файлы. Документация, отчёты и история — в `../docs`
и `../CHANGELOG.md`; карта документов — `../docs/README.md`.

| Путь | Что это |
|---|---|
| `app/` | приложение: UI, конвертер, материалы, сцена Blender |
| `app/vendor/` | встроенные сторонние модули (конвертер ASTRA, glTF-валидатор) |
| `app/resources/` | скрипты, которые выполняются внутри Blender |
| `tests/` | pytest-набор (актуальный baseline — в `../TLOUKIT_SESSION_CONTEXT.md`; опциональный live-тест `TLOUKIT_LIVE_MATERIALS=1`; часть тестов требует данные в `../data` или игру — без них честный skip) |
| `tools/` | прогоны на реальных данных без Qt |
| `TLOUKIT.spec` | сборка PyInstaller |
| `BUILD_TLOUKIT.bat` | сборка одной кнопкой (создаёт `.venv`, ставит зависимости) |

## Сборка

```
.venv\Scripts\python.exe -m PyInstaller --noconfirm --distpath dist_<дата> --workpath build_<дата> TLOUKIT.spec
```

Собирать в **новую** папку, затем скопировать `TLOUKIT.exe` и `_internal` в корень
проекта. Подробности и самопроверка — `../docs/INSTALL_AND_VERIFY.md`.

## Тесты

```
.venv\Scripts\python.exe -m pytest tests\ -q
```

Фикстуры лежат в `../data` (`vanilla_stage` и `mod`) — без них часть тестов
уходит в skip, это не ошибка кода.
