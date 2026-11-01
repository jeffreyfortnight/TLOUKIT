# TLOUKIT — портативное приложение для TLOU Part II Remastered (PC)

Чтение PAK/PSARC, извлечение ресурсов, экспорт геометрии в GLB для Blender,
Texture Browser, материалы нодами в `.blend`. Оригинальные файлы игры и эталон
ASTRA не изменяются.

## Структура проекта

| Путь | Содержимое |
|---|---|
| `TLOUKIT.exe` + `_internal\` | Рабочая portable-сборка (запуск отсюда) |
| `RUN_TLOUKIT.bat` | Запуск приложения |
| `TLOUKIT_Data\` | Данные: Settings, State (`textures.sqlite`), Cache, Temp, Logs, Output, Mods |
| `src\` | Исходный код: `app\`, `tests\`, `tools\`, `TLOUKIT.spec`, сборочный `.venv\` |
| `data\` | **Фикстуры тестов** (не удалять!): `vanilla_stage\` — настоящие PAK игры, `mod\` — модовый PSARC и распакованная из него куртка. Без них 10 тестов уходят в skip |
| `docs\` | Документация и история (карта — `docs\README.md`) |
| `screenshots\` | Скриншоты отчётов владельца |
| `ThirdPartyLicenses\` + `THIRD_PARTY_NOTICES.md` | Лицензии сторонних компонентов |
| `ASTRA ULTRA HIGH OUTPUT\` | Эталон ASTRA (контрольная реализация; не изменять) |
| `Latest source code\` | Самодостаточная копия проекта для переноса на другой ПК |
| `TLOUKIT_QUESTIONS_2_2026-10-28.zip` | Вопросы внешнему ИИ (материалы скинов, текстуры, `shorts_p0`) |

Сборка: `python -m PyInstaller --noconfirm --distpath dist_<дата> --workpath build_<дата> TLOUKIT.spec`
из `src\` (собирать в **новую** папку), затем скопировать `TLOUKIT.exe` и `_internal`
в корень. Тесты: `src\.venv\Scripts\python.exe -m pytest tests\ -q` из `src\`.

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

## Известные честные ограничения

- Экспорт части персонажа без полного набора компонентов даёт «разрозненные»
  куски в Blender — приложение предупреждает об этом до и после экспорта.
- Материалы кроссоверных скинов: **решено** (29.10) — alias-таблица образов
  разобрана, замены текстур/материалов доходят до GLB и проверены реальным
  экспортом (см. `docs\LOOK_DATABASE.md`). Материалы строятся для LOD0-экспорта.
- «Каша» костей лица: **открыто** — патч длины хвостов не снял жалобу
  владельца, разбор продолжается (см. CHANGELOG 30.10).
- Три сабмеша модовой куртки (`top_p2`, `shorts_p0` ×2) пропускаются с причиной:
  в них `nv=0`/`ni=0` (итог 45/48).
- Первый запуск строит индекс содержимого архивов и индекс текстур
  (`TLOUKIT_Data\Cache`, `textures.sqlite`) — это долго один раз.
