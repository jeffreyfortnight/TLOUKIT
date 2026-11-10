# TLOUKIT — правила для агента

Это единственный файл, который новая сессия должна прочитать автоматически.
Он короткий намеренно: факты — в `docs/KNOWLEDGE_BASE.md`, история — в
`CHANGELOG.md`, текущее состояние — в `TLOUKIT_SESSION_CONTEXT.md`.

## 0. Кто владелец и как работать

- Владелец — **vibe coder**: понимает задачу и результат, код не ведёт.
- Язык — русский. Конкретно, без теории. Нужен результат, а не план.
- Если просят «исправить и довести» — исправлять, проверять, отчитываться.
- В конце отчёта — **что дальше**.
- Разделять: «проверено запуском» / «прочитано в коде» / «не проверено».
- Не просить владельца делать то, что агент может сделать сам.
- Не обещать «потом»: делать в текущем ответе.

## 1. Порядок чтения в новой сессии

1. `AGENTS.md` (этот файл).
2. `TLOUKIT_SESSION_CONTEXT.md` — что сейчас работает, что открыто, следующий шаг.
3. Первые **100–150 строк** `CHANGELOG.md` (свежее сверху).
4. `docs/README.md` — карта; открыть только главу по задаче.

**Не читать по умолчанию:** весь `CHANGELOG.md`, `docs/archive/`,
`docs/INPUT_INVENTORY.md`, `docs/TLOUKIT_SPEC.md`. Это справочники для
конкретной задачи, не для старта. `docs/evidence/`, `docs/legacy/` и
`docs/archive/2026-10/` удалены 10.11 по решению владельца.

## 2. Где что лежит

| Что | Где |
|---|---|
| Запуск | `TLOUKIT.exe` + `_internal\`, `RUN_TLOUKIT.bat` |
| Код | `src\app\main.py` → `ui_main.Main` |
| Тесты | `src\tests`, конфиг `src\pytest.ini` |
| Инструменты | `src\tools`, Blender-аддон `src\blender_addon` |
| Сборка | `src\TLOUKIT.spec`, `src\BUILD_TLOUKIT.bat` |
| Фикстуры | `data\vanilla_stage`, `data\mod`, `src\tests\fixtures` |
| Данные владельца | `TLOUKIT_Data\Projects`, `TLOUKIT_Data\Mods\Source` |
| Знания | `docs\KNOWLEDGE_BASE.md`, `docs\PRODUCT_REQUIREMENTS.md` |
| История | `CHANGELOG.md` |

## 3. Железные правила

1. **Игра и ASTRA — только чтение.** В папке игры можно менять только
   `<игра>\mods` (включение/отключение модов). ASTRA не трогать.
2. **Данные игры — единственный источник истины.** Не доказано — не применять;
   писать «не проверено», а не выдавать догадку за факт.
3. **Никакой отсебятины.** Не подставлять цвета, карты, «успех» и «примерно как
   в игре». Нет данных — честно сказать.
4. **Необратимое — только с подтверждением владельца:** удаление файлов,
   пересборка EXE поверх рабочей версии, отправка данных наружу.
5. **CHANGELOG — всегда по ходу работы.** HANDOFF/итоговые документы — только по
   команде владельца.
6. **Дефект исправлен только после проверки.** Тесты, headless-прогон или явная
   пометка «не проверено».
7. **Пути не зашивать:** `game_locator.detect_root()`, `TLOUKIT_GAME_ROOT`,
   `TLOUKIT_DATA_DIR`, `data/mod`, `TLOUKIT_Data/Mods/Source`.
8. **Сборка — в новую `dist_<дата>`/`build_<дата>`**, exe + `_internal` в корень,
   перед заменой бэкап в `backups\`. После пересборки приложение перезапустить.
9. **UI:** английский, одна тема, каждый видимый контрол работает, UI-поток не
   блокировать, один финальный диалог, ошибка = «что случилось + что делать».
10. **Моды:** пересборка без правок байт-в-байт; страница PAK ≤ 1 МБ; ключ
    текстуры = идентичность; мод проверяет владелец запуском игры.

## 4. Команды

```powershell
# запуск
RUN_TLOUKIT.bat

# тесты (актуальный baseline — в TLOUKIT_SESSION_CONTEXT.md)
cd src
.venv\Scripts\python.exe -m pytest tests\ -q

# сборка
.venv\Scripts\python.exe -m PyInstaller --noconfirm --distpath dist_<дата> --workpath build_<дата> TLOUKIT.spec

# headless (обязательно задать данные)
$env:TLOUKIT_DATA_DIR = "C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data"
TLOUKIT.exe --verify-core "<папка с .pak>" "<папка отчёта>"
TLOUKIT.exe --preset-list
TLOUKIT.exe --scene-smoke <scene_manifest.json> <blender.exe>
```

## 5. Гигиена документации

- **Один факт — одно место.** Факт изменился — править существующий файл, а не
  писать рядом новый.
- Новый постоянный документ — в `docs/` с датой: `TOPIC_YYYY-MM-DD.md`.
- Разовый отчёт — сразу в `docs/archive/YYYY-MM/`.
- В корне: `README`, `CHANGELOG`, `TLOUKIT_SESSION_CONTEXT`,
  `THIRD_PARTY_NOTICES`, `AGENTS`, `RUN_TLOUKIT.bat`, `TLOUKIT.exe`,
  `_internal`.
- Если документ противоречит `CHANGELOG` — прав `CHANGELOG`. Если `CHANGELOG`
  противоречит запуску — прав запуск.
- `TLOUKIT_SESSION_CONTEXT.md` обновлять **в конце каждой сессии**: состояние,
  открытые темы, следующий шаг. Не дублировать туда правила и историю.

## 6. Что не делать

- Не удалять `data/`, `TLOUKIT_Data/Projects`, `TLOUKIT_Data/Mods/Source`,
  `TLOUKIT_Data/State/textures.sqlite`, `ASTRA`, `comunity mods`, `my_projects`,
  `docs/analysis/` (фикстуры `vanilla_body.pak` и кадры проверок) без
  отдельного подтверждения.
- Не трогать открытую сцену Blender владельца и его GUI без предупреждения.
- Не добавлять зависимости и абстракции «на будущее».
- Не писать русские строки в UI.
- Не коммитить секреты, ключи, гигабайты игровых данных.
