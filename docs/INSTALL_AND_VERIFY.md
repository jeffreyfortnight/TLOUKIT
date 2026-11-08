# Установка и проверка

## Portable

1. Распакуйте папку целиком (или скопируйте `TLOUKIT.exe` + `_internal`) в доступное
   для записи место. Одного EXE недостаточно: `_internal` обязателен.
2. Запустите **TLOUKIT.exe**. Python/pip не нужны; нужны Windows 11 x64 и
   графический драйвер OpenGL.
3. Укажите папку игры кнопкой «…» и дождитесь списка архивов. Первый запуск
   строит два индекса: содержимое архивов (`TLOUKIT_Data\Cache`) и индекс текстур
   (`TLOUKIT_Data\State\textures.sqlite`, ~3.7 ГБ). Это долго один раз; дальше
   запуск быстрый.
4. Режим **Game** — архивы игры и пресеты персонажей; режим **Mods** — ваши PSARC
   из `TLOUKIT_Data\Mods\Source`.

## Экспорт

- Выберите PAK в таблице или пресет в фильтре (сначала персонаж, потом образ).
- Параметры: LOD, «все материалы», предел разрешения текстур, сцена (`.blend`/FBX),
  путь к Blender.
- Результат — одна папка на задание:
  `TLOUKIT_Data\Output\<Game|Mods>\<дата>_<jobid>\`
  (`job.json`, `archives\<psarc>\assets\…`, `characters\<Образ>\assets\…`).
- В диалоге после экспорта: сколько PAK запрошено, сколько дало GLB, сколько
  пропущено и **почему** (причины пишутся в предупреждения). Частичный экспорт
  всегда помечается, «тихого успеха» нет.

## Самопроверка без окна

```
TLOUKIT.exe --verify-core  "<папка с распакованными .pak>" "<папка отчёта>"
TLOUKIT.exe --preset-list                     # пресеты из таблицы образов игры
TLOUKIT.exe --scene-smoke  <scene_manifest.json> <blender.exe>
TLOUKIT.exe --export-smoke <папка>            # короткий прогон конвертера
```

`--verify-core` пишет `core_verification.json` (`frozen: true`, материалы
`Success`, все проверки `ok`). `--scene-smoke` собирает `.blend` из готового
манифеста — именно этим проверяется сцена в собранном EXE.

## Сборка из исходников

```
cd src
.venv\Scripts\python.exe -m PyInstaller --noconfirm --distpath dist_<дата> --workpath build_<дата> TLOUKIT.spec
```

Собирать в **новую** папку (иначе защита от удаления валит сборку), затем
скопировать `TLOUKIT.exe` и `_internal` в корень. Перед заменой — копия в
`backups\`. Тесты: `cd src && .venv\Scripts\python.exe -m pytest tests\ -q`
Актуальный baseline — в `TLOUKIT_SESSION_CONTEXT.md`. Опциональный live-тест
материалов лица запускается с `TLOUKIT_LIVE_MATERIALS=1`. Тяжёлые/игровые тесты
честно пропускаются без данных; маркеры — `src\pytest.ini`.

## Откат

Держите копию `TLOUKIT.exe` + `_internal` в `backups\`. Пользовательские данные
(`TLOUKIT_Data`) при откате менять не нужно: настройки совместимы, индекс текстур
лежит отдельно в `State`.
