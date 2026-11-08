# TLOUKIT — портативное приложение для TLOU Part II Remastered (PC)

Чтение PAK/PSARC, извлечение ресурсов, экспорт геометрии в GLB для Blender,
Texture Browser, материалы нодами в `.blend`, сборка и правка модов.
Оригинальные файлы игры и эталон ASTRA не изменяются.

## Структура проекта

| Путь | Содержимое |
|---|---|
| `TLOUKIT.exe` + `_internal\` | Рабочая portable-сборка (запуск отсюда) |
| `RUN_TLOUKIT.bat` | Запуск приложения |
| `AGENTS.md` | Правила работы агента: язык, ограничения, команды |
| `TLOUKIT_SESSION_CONTEXT.md` | Текущее состояние и передача в новую сессию |
| `CHANGELOG.md` | История изменений и решений (свежее сверху) |
| `TLOUKIT_Data\` | Данные: Settings, State (`textures.sqlite`), Cache, Temp, Logs, Output, Mods, Projects |
| `src\` | Исходный код: `app\`, `tests\`, `tools\`, `blender_addon\`, `TLOUKIT.spec`, `.venv\` |
| `data\` | **Фикстуры тестов** (не удалять!): `vanilla_stage\` — настоящие PAK игры, `mod\` — модовый PSARC и распакованная из него куртка |
| `docs\` | Документация и история (карта — `docs\README.md`) |
| `screenshots\` | Скриншоты отчётов владельца |
| `ThirdPartyLicenses\` + `THIRD_PARTY_NOTICES.md` | Лицензии сторонних компонентов |
| `ASTRA ULTRA HIGH OUTPUT\` | Эталон ASTRA (контрольная реализация; **не изменять**) |

Снимок `Latest source code/` в проекте не хранится: он собирается по команде по
рецепту `docs\PRODUCT_REQUIREMENTS.md` §6, когда нужен zip для внешнего чата.

## Сборка и тесты

Сборка из `src\` в **новую** папку, затем скопировать `TLOUKIT.exe` и `_internal`
в корень:

```powershell
cd src
.venv\Scripts\python.exe -m PyInstaller --noconfirm --distpath dist_<дата> --workpath build_<дата> TLOUKIT.spec
```

Тесты:

```powershell
cd src
.venv\Scripts\python.exe -m pytest tests\ -q
```

Актуальный baseline — в `TLOUKIT_SESSION_CONTEXT.md`; без фикстур в `data\`
часть тестов честно уходит в skip.

## Как выглядит результат экспорта

Одна папка на задание:

```
TLOUKIT_Data\Output\<Game|Mods>\<дата>_<jobid>\
    job.json                     что экспортировано, из каких архивов, где сцены
    archives\<psarc>\assets\…    части, текстуры, отчёты этого архива
    characters\<Образ>\assets\…  собранный набор + scene.blend + BlenderTextures
```

`scene.blend` содержит все части, один скелет на каждый различный риг, материалы
нодами и коллекцию-ассет `TLOUKIT <Образ>` — её можно перетащить из Blender
Asset Browser (папку нужно один раз добавить как Asset Library).

## Ключевые документы

- Правила агента: `AGENTS.md`
- Состояние и передача: `TLOUKIT_SESSION_CONTEXT.md`
- Карта документации: `docs\README.md`
- Журнал изменений: `CHANGELOG.md`
- Спецификация: `docs\TLOUKIT_SPEC.md`; архитектура: `docs\ARCHITECTURE.md`
- Установка и самопроверка: `docs\INSTALL_AND_VERIFY.md`
- Таблица образов персонажей: `docs\LOOK_DATABASE.md`
- Требования владельца: `docs\PRODUCT_REQUIREMENTS.md`

## Самопроверка без запуска окна

```
TLOUKIT.exe --verify-core  "<папка с .pak>" "<папка отчёта>"
TLOUKIT.exe --preset-list                       # пресеты из таблицы образов игры
TLOUKIT.exe --scene-smoke  <scene_manifest.json> <blender.exe>
```

Для headless-прогонов задавать `TLOUKIT_DATA_DIR=<корень>\TLOUKIT_Data`.

## Известные честные ограничения

- Экспорт части персонажа без полного набора компонентов даёт «разрозненные»
  куски в Blender — приложение предупреждает об этом до и после экспорта.
- Материалы кроссоверных скинов разобраны (29.10), замены текстур/материалов
  доходят до GLB; материалы строятся для LOD0-экспорта.
- «Каша» костей лица: данные верны, эффект даёт импортёр glTF (длинные хвосты
  листовых костей); разбор продолжается.
- Три сабмеша модовой куртки (`top_p2`, `shorts_p0` ×2) пропускаются с причиной:
  в них `nv=0`/`ni=0` (итог 45/48).
- Первый запуск строит индекс содержимого архивов и индекс текстур
  (`TLOUKIT_Data\Cache`, `textures.sqlite`) — это долго один раз.
