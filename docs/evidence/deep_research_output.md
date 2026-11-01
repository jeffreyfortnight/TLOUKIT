# Deep Research: MCP-серверы и Agent Skills для TLOUKIT

Дата исследования: 30 октября 2026 · Целевая платформа: Windows 11 · Python 3.12 · Offline-first · Open-source

## 1. Основные выводы

Для TLOUKIT наиболее перспективны не дополнительные универсальные MCP-серверы, а специализированные инструменты контроля качества и воспроизводимости.

Я бы разделил найденные направления на три категории:

1. Готовые инструменты, которые стоит интегрировать: BinDiff/BinExport, pytest-qt, trimesh, Dagu, Windows filesystem/process MCP.
2. Инструменты, которые стоит испытать на реальных данных: glTF Transform, meshoptimizer, Draco, альтернативные Ghidra MCP.
3. То, что выгоднее написать самостоятельно: массовый аудит скелетов, семантический diff игровых мешей и автоматическая система доказательств корректности экспорта.

Важное архитектурное замечание: TLOUKIT уже имеет собственные проверенные парсеры и Blender-интеграцию. Поэтому новые инструменты должны быть независимыми валидаторами, а не становиться дополнительными источниками истины. Например, экспортёр может считать скелет правильным, но независимый валидатор должен иметь возможность обнаружить его ошибку.

## 2. Таблица находок

Здесь исключены уже установленные Blender MCP, REA, GhidraMCP 2.0 и собственные парсеры. Если инструмент частично дублирует существующий стек, это отдельно отмечено.

| #  | Название                 | Ссылка                                                                                                                                        | Задача | Приоритет |
| -- | ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------- | ------ | --------- |
| 1  | BinDiff + BinExport      | [BinDiff](https://github.com/google/bindiff?utm_source=chatgpt.com) · [BinExport](https://github.com/google/binexport?utm_source=chatgpt.com) | B      | 5         |
| 2  | glTF Transform           | [GitHub](https://github.com/donmccurdy/glTF-Transform?utm_source=chatgpt.com)                                                                 | E      | 5         |
| 3  | meshoptimizer / gltfpack | [GitHub](https://github.com/zeux/meshoptimizer?utm_source=chatgpt.com)                                                                        | E      | 5         |
| 4  | trimesh                  | [GitHub](https://github.com/mikedh/trimesh?utm_source=chatgpt.com)                                                                            | A, E   | 5         |
| 5  | pytest-qt                | [GitHub](https://github.com/pytest-dev/pytest-qt?utm_source=chatgpt.com)                                                                      | D      | 5         |
| 6  | pywinauto                | [GitHub](https://github.com/pywinauto/pywinauto?utm_source=chatgpt.com)                                                                       | D      | 4         |
| 7  | Dagu                     | [GitHub](https://github.com/dagucloud/dagu?utm_source=chatgpt.com)                                                                            | F      | 5         |
| 8  | winfs-mcp                | [GitHub](https://github.com/leonovee/winfs-mcp?utm_source=chatgpt.com)                                                                        | F      | 4         |
| 9  | Khronos glTF Validator   | [GitHub](https://github.com/KhronosGroup/glTF-Validator?utm_source=chatgpt.com)                                                               | A, E   | 4         |
| 10 | Draco                    | [GitHub](https://github.com/google/draco?utm_source=chatgpt.com)                                                                              | E      | 3         |
| 11 | Ghidra MCP 7.0           | [GitHub](https://github.com/bethington/ghidra-mcp?utm_source=chatgpt.com)                                                                     | B      | 2         |
| 12 | fmt_nd_pak / Noesis      | [GitHub](https://github.com/alphazolam/fmt_nd_pak?utm_source=chatgpt.com)                                                                     | C, E   | 3         |
| 13 | UnPSARC                  | [GitHub](https://github.com/rm-NoobInCoding/UnPSARC?utm_source=chatgpt.com)                                                                   | C      | 2         |

### 2.1. Реверс-инжиниринг — задача B

1\. BinDiff + BinExport

Рекомендую установить

- BinDiff — сравнение функций двух бинарных файлов, поиск совпадающих и изменённых функций.
- BinExport — экспорт результатов дизассемблирования Ghidra в формат Protocol Buffers для дальнейшего сравнения.
- Лицензия: Apache-2.0 у BinExport; у BinDiff — open-source, условия следует проверить по поставляемой версии.
- Windows: поддерживается сборка BinExport; BinDiff требует установленный совместимый дизассемблер.
- Подключение: CLI/GUI, MCP не требуется.

Практическое применение: сохранять анализ игровых EXE разных версий, сравнивать изменения функций, переносить имена, комментарии и результаты анализа. Особенно полезно, если удастся получить несколько версий исполняемого файла и сопоставить функции, связанные с материалами, геометрией и DICT.

Важно: BinDiff не заменяет декомпилятор и не доказывает семантику функции. Это инструмент сопоставления, а не автоматического понимания алгоритма.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



2\. Ghidra MCP 7.0 — альтернатива для сравнительного тестирования

Не устанавливать поверх текущей версии без проверки

[Репозиторий](https://github.com/bethington/ghidra-mcp?utm_source=chatgpt.com) · [Release 7.0.0](https://github.com/bethington/ghidra-mcp/releases?utm_source=chatgpt.com)

Это новая версия отдельного проекта, а не тот же самый установленный мост. Релиз от 21 октября 2026 года заявляет 209 MCP-инструментов, поддержку Ghidra 12.1.4 и отдельный Python bridge.

Особенно интересны:

- массовые операции с функциями;
- headless-режим;
- выполнение Ghidra-скриптов;
- работа с P-code;
- batch-операции;
- более развитые диагностические механизмы.

Установка через `uv` и wheel-файл. Важное ограничение: наличие MCP-инструмента не означает, что он автоматически ускорит анализ конкретных игровых функций. Кроме того, параллельное подключение двух серверов к одному проекту Ghidra требует отдельной проверки.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



### 2.2. Геометрия и glTF — задача E

3\. glTF Transform

[Репозиторий](https://github.com/donmccurdy/glTF-Transform?utm_source=chatgpt.com)

Высокий приоритет

Инструментарий для анализа, преобразования и оптимизации glTF/GLB.

Особенно полезны:

- `inspect` — отчёт по структуре сцены;
- `validate` — проверка соответствия спецификации glTF;
- `optimize` — комплексная оптимизация;
- API для собственных преобразований.

Установка:

```
npm install --global @gltf-transform/cli
gltf-transform inspect input.glb
gltf-transform validate input.glb
```

В TLOUKIT я бы использовал его в первую очередь как независимый постэкспортный валидатор, а не как обязательную часть экспортного конвейера.

Ограничение: оптимизация способна изменить структуру данных и представление атрибутов. Не запускать `optimize` на эталонных GLB без отдельного теста сохранности joint indices, weights, skin, inverse bind matrices и порядка примитивов.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



4\. meshoptimizer / gltfpack

[Репозиторий](https://github.com/zeux/meshoptimizer?utm_source=chatgpt.com)

Высокий приоритет

C/C++-библиотека с CLI-инструментом `gltfpack`. Предлагает оптимизацию геометрии, индексов, порядка вершин, уменьшение размера мешей и алгоритмы упрощения.

Отдельно интересен для будущей генерации LOD и проверки качества декимации.

Установка:

```
git clone https://github.com/zeux/meshoptimizer.git
cd meshoptimizer
```

Для быстрого тестирования предпочтительнее готовый Windows-бинарник `gltfpack` из Releases.

Критический риск: оптимизация может менять топологию и перенумеровывать вершины. Нельзя считать, что исходные веса костей автоматически останутся семантически эквивалентными после преобразования. Необходимы тесты на деформацию до и после обработки.

У проекта есть `clusterlod.h` для continuous LOD и companion-инструмент gltfpack. В релизе v0.25 отдельно отмечены улучшения алгоритмов упрощения.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



5\. trimesh

[Репозиторий](https://github.com/mikedh/trimesh?utm_source=chatgpt.com)

Высокий приоритет

Python-библиотека, хорошо сочетающаяся с существующим стеком TLOUKIT.

Полезные возможности:

- вычисление bbox и геометрических характеристик;
- поиск дубликатов;
- проверка связности компонентов;
- анализ нормалей и граней;
- сечения и пространственные запросы;
- импорт и экспорт GLB/GLTF;
- сравнение геометрии через собственные метрики.

Установка:

```
pip install trimesh
```

Последний найденный релиз — 5.1.1 от 2 октября 2026 года.

Я бы не использовал trimesh для проверки правильности скелетов: это не специализированный skinning-validator. Но для геометрии, bbox, топологии и независимого контроля мешей он подходит очень хорошо.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



6\. Khronos glTF Validator

[Репозиторий](https://github.com/KhronosGroup/glTF-Validator?utm_source=chatgpt.com)

Независимая проверка GLB по спецификации glTF.

Проверяет структурные ошибки, некорректные accessor-данные и нарушения спецификации. Это полезный внешний контроль качества экспорта.

Важно: валидатор не знает, каким должен быть оригинальный игровой скелет. Он может принять структурно корректный, но семантически неправильный экспорт.

Для TLOUKIT это дополнительный уровень проверки после собственных тестов.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



7\. Draco

[Репозиторий](https://github.com/google/draco?utm_source=chatgpt.com)

Библиотека сжатия геометрии и облаков точек.

Подходит для экспериментов с размером экспортируемых моделей, но я бы не включал её в основной pipeline до доказательства сохранности всех необходимых атрибутов.

Особенно важно проверить:

- `JOINTS_0`, `JOINTS_1`;
- `WEIGHTS_0`, `WEIGHTS_1`;
- UV;
- нормали;
- tangent;
- morph targets, если они присутствуют.

Draco — не замена meshoptimizer и не универсальное средство без потерь. Для round-trip-архивации игровых данных он не нужен.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub



### 2.3. UI/UX и тестирование — задача D

8\. pytest-qt

[GitHub](https://github.com/pytest-dev/pytest-qt?utm_source=chatgpt.com)

Установить в первую очередь

Это наиболее прямое решение для существующего PySide6-приложения.

Возможности:

- создание Qt-приложений в тестовом окружении;
- симуляция нажатий кнопок и клавиш;
- ожидание Qt-сигналов;
- обработка ошибок в слотах;
- автоматическое управление жизненным циклом виджетов.

Установка:

```
pip install pytest-qt
```

В конфигурации pytest:

```
[pytest]
qt_api = pyside6
```

Пример:

```
def test_export_button(qtbot):    window = MainWindow()    qtbot.addWidget(window)    qtbot.mouseClick(        window.export_button,        Qt.LeftButton    )    assert window.export_button.isEnabled()
```

Для TLOUKIT это позволит перевести часть ручных GUI-проверок в обычные автоматические тесты.

Лицензия MIT. Проект поддерживает PySide6. Последний релиз и точное число звёзд в доступных результатах не удалось надёжно установить.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



9\. pywinauto

[GitHub](https://github.com/pywinauto/pywinauto?utm_source=chatgpt.com)

Рекомендую

Инструмент автоматизации Windows GUI через Win32 и Microsoft UI Automation.

Отличается от pytest-qt: работает с настоящими окнами Windows и позволяет исследовать дерево доступности UI.

Применение:

- автоматическое открытие TLOUKIT;
- проверка доступности элементов;
- чтение текста и состояний контролов;
- проверка диалогов;
- тестирование поведения приложения в реальном окружении;
- получение снимков отдельных контролов.

Установка:

```
pip install -U pywinauto Pillow
```

Пример:

```
from pywinauto import Desktopwindows = Desktop(backend="uia").windows()for window in windows:    print(window.window_text())    print(window.element_info.control_type)
```

Важная оговорка: в октябре 2026 года появилась ветка 1.0.0b1 с переработанными backend, включая Qt6. Это beta, а не основание сразу переводить существующие тесты на новую версию. Я бы сначала проверил стабильную версию 0.6.x и отдельно испытал 1.0.0b1 на TLOUKIT.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



Что ещё использовать для screenshot-регрессий

Не обнаружено достаточно убедительного зрелого решения, которое одновременно:

- специально ориентировано на PySide6;
- сравнивает скриншоты Qt-интерфейса;
- учитывает DPI Windows;
- поддерживает эталонные изображения;
- интегрируется с pytest без сложной инфраструктуры.

Рациональная комбинация:

`pytest-qt + Pillow + собственный screenshot baseline runner`.

Хранить эталонные изображения по состояниям интерфейса. Сравнивать изображения с допустимым порогом различий, а не требовать абсолютного совпадения пикселей. Это позволит избежать ложных ошибок из-за сглаживания шрифтов и DPI.

### 2.4. Оркестрация и системный контроль — задача F

10\. Dagu

[GitHub](https://github.com/dagucloud/dagu?utm_source=chatgpt.com) · [Releases](https://github.com/dagucloud/dagu/releases?utm_source=chatgpt.com)

Один из лучших кандидатов

Это самостоятельный локальный workflow engine.

Главное достоинство — оркестрация существующих скриптов без переписывания бизнес-логики.

Возможности:

- YAML DAG;
- последовательное и параллельное выполнение;
- повторные попытки;
- зависимости между этапами;
- расписания;
- история запусков;
- журналы выполнения;
- управление длинными задачами.

Windows поддерживается. В релизе 2.24.0 от 27 октября 2026 года опубликован Windows installer. Лицензия GPL-3.0.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+3



Установка:

```
irm https://raw.githubusercontent.com/dagucloud/dagu/main/scripts/installer.ps1 | iex
```

Запуск:

```
dagu start-all
```

Пример workflow для TLOUKIT:

```
steps:
  - id: scan_presets
    run: python tools/audit_presets.py

  - id: validate_skeletons
    run: python tools/audit_skeletons.py
    depends:
      - scan_presets

  - id: validate_meshes
    run: python tools/audit_meshes.py
    depends:
      - scan_presets

  - id: generate_report
    run: python tools/compare_runs.py
    depends:
      - validate_skeletons
      - validate_meshes
```

Здесь `depends` нужно сверить с актуальной YAML-схемой установленной версии перед запуском.

Моя рекомендация: вынести ночные прогоны 1204 пресетов в Dagu, сохранив Python-скрипты неизменными.

Не нужно превращать Dagu в обязательную зависимость самого TLOUKIT. Это инфраструктура разработки и тестирования.

11\. winfs-mcp

[GitHub](https://github.com/leonovee/winfs-mcp?utm_source=chatgpt.com)

Испытать

Специализированный MCP-сервер для Windows 10/11.

В отличие от абстрактного файлового MCP, здесь есть:

- файловые операции;
- поиск по файлам;
- Git-операции;
- запуск Python и pytest;
- управление процессами;
- чтение stdout/stderr;
- ограничение доступа разрешёнными каталогами;
- жёсткие тайм-ауты операций.

Заявлено 39 инструментов и 544 теста. Проект имеет отдельный механизм `allowedRoots`.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+2



Установка:

```
git clone https://github.com/leonovee/winfs-mcp
cd winfs-mcp
npm install
npm run build
```

Node.js 20 или новее.

Пример конфигурации MCP:

```
{
  "mcpServers": {
    "winfs": {
      "command": "node",
      "args": [
        "C:\\tools\\winfs-mcp\\dist\\index.js",
        "--config",
        "C:\\Users\\USER\\AppData\\Local\\mcp-winfs\\config.json"
      ]
    }
  }
}
```

Внутренний конфиг должен ограничивать разрешённые директории, например:

- каталог исходников TLOUKIT;
- каталог тестов;
- каталог отчётов;
- временную рабочую директорию.

Не предоставлять доступ к каталогу эталонных игровых архивов на запись.

Критический риск: MCP имеет инструменты выполнения команд и изменения файлов. Даже при ограниченных корнях это не полноценная песочница. Включать unrestricted filesystem нельзя. Для агента, который способен самостоятельно изменять проект, следует дополнительно использовать Git и резервные копии.

### 2.5. Инструменты Naughty Dog — задачи C и E

12\. fmt_nd_pak для Noesis

[GitHub](https://github.com/alphazolam/fmt_nd_pak?utm_source=chatgpt.com)

Это не просто универсальный импортёр. Плагин работает с форматами Naughty Dog и умеет просматривать PAK-модели.

Поддержка TLOU Part II включает:

- извлечение моделей;
- извлечение текстур;
- внедрение текстур.

Но есть важнейшее ограничение: поддержка геометрического injection и полноценной обратной сборки TLOU2 PAK из этого не следует.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



Как использовать TLOUKIT:

1. Выбрать несколько известных PAK.
2. Экспортировать их собственным парсером.
3. Открыть те же PAK через Noesis.
4. Сопоставить геометрию, сабмеши, текстуры и скелеты.
5. Зафиксировать расхождения.

Это независимый контрольный инструмент, а не новый основной экспортёр.

Лицензию и актуальность последних коммитов перед включением в распространяемый комплект необходимо проверить отдельно.

13\. UnPSARC

[GitHub](https://github.com/rm-NoobInCoding/UnPSARC?utm_source=chatgpt.com)

Открытый инструмент для распаковки и упаковки PSARC.

Потенциально полезен для задачи C, но есть проблема: поддержка PSARC вообще не равна доказанной совместимости с конкретными архивами PC-версии TLOU Part II Remastered.

До интеграции нужно проверить:

- совпадение списка файлов;
- MD5-идентификаторы;
- порядок записей;
- компрессию;
- повторную упаковку;
- контрольную сумму каждого извлечённого файла.

Приоритет: 2/5. Сначала тестировать на отдельной копии небольшого архива, не на основной игровой библиотеке.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://ited.edu.kg\&sz=32)

GitHub



## 3. Сводная зрелость и актуальность

Данные о звёздах ниже — ориентиры, а не критерий качества. Если GitHub-страница не дала надёжного значения, я не подставляю предполагаемое число.

| Проект            | Звёзды           | Последний подтверждённый релиз / активность  | Лицензия          |
| ----------------- | ---------------- | -------------------------------------------- | ----------------- |
| BinDiff           | \~3,2k           | Исходники обновлялись в 2026                 | Apache-2.0        |
| BinExport         | Проверить GitHub | Обновления 2026                              | Apache-2.0        |
| glTF Transform    | Не подтверждено  | CLI 4.5.1 в документации                     | MIT               |
| meshoptimizer     | Не подтверждено  | v0.25                                        | MIT               |
| trimesh           | \~3,7k           | 5.1.1, 02.10.2026                            | MIT               |
| pytest-qt         | \~455            | Последний релиз не подтверждён               | MIT               |
| pywinauto         | Не подтверждено  | 1.0.0b1, 15.10.2026; 0.6.8 также опубликован | BSD               |
| Dagu              | Не подтверждено  | 2.24.0, 27.10.2026                           | GPL-3.0           |
| winfs-mcp         | Не подтверждено  | v1.0.x, октябрь 2026                         | Проверить LICENSE |
| Khronos Validator | Не подтверждено  | Доступны dev-релизы 2.0                      | Apache-2.0        |
| Draco             | Не подтверждено  | 1.5.7                                        | Apache-2.0        |
| Ghidra MCP 7.0    | \~6k             | 7.0.0, 21.10.2026                            | Apache-2.0        |
| fmt_nd_pak        | Не подтверждено  | Последний релиз не подтверждён               | Проверить LICENSE |
| UnPSARC           | Не подтверждено  | Последний релиз не подтверждён               | MIT               |

Источники для проверки версий: [BinDiff](https://github.com/google/bindiff?utm_source=chatgpt.com), [trimesh](https://github.com/mikedh/trimesh/releases?utm_source=chatgpt.com), [meshoptimizer](https://github.com/zeux/meshoptimizer/releases?utm_source=chatgpt.com), [Dagu](https://github.com/dagucloud/dagu/releases?utm_source=chatgpt.com), [Ghidra MCP](https://github.com/bethington/ghidra-mcp/releases?utm_source=chatgpt.com), [pywinauto](https://github.com/pywinauto/pywinauto/releases?utm_source=chatgpt.com).&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+6



Важное замечание: формальный критерий «релиз за последние 12 месяцев» нельзя автоматически применять к библиотекам с активной разработкой через commits без релизов. Для TLOUKIT важнее проверять изменения исходников, Windows CI, открытые критические issues и наличие воспроизводимых тестов.

## 4. Что я рекомендую написать самостоятельно

Наибольшая потенциальная отдача

### 4.1. TLOUKIT Skeleton Audit Engine

Приоритет: 5/5.

Не найден готовый инструмент, который решает именно вашу задачу: массово проверяет игровые скелеты с сотнями и тысячами костей, bind-матрицами, иерархиями и ориентацией, не полагаясь на визуальное представление импортёра.

Предлагаемая архитектура:

```
Skeleton Audit Engine
│
├── Discovery
│   ├── Find all *-skel.pak
│   └── Build skeleton inventory
│
├── Structural Validation
│   ├── Bone count
│   ├── Parent index validity
│   ├── Cycle detection
│   ├── Orphan detection
│   └── Hierarchy depth
│
├── Matrix Validation
│   ├── World matrix
│   ├── Inverse bind matrix
│   ├── W × IBM ≈ I
│   └── Numerical stability
│
├── Comparative Analysis
│   ├── Skeleton fingerprints
│   ├── Parent-child diffs
│   ├── Transform diffs
│   └── Cross-character comparison
│
└── Reporting
    ├── JSON
    ├── HTML
    ├── CSV
    └── Blender visualization
```

Особенно рекомендую fingerprint скелета.

Он должен учитывать:

- количество костей;
- имена;
- иерархию;
- локальные трансформации;
- матрицы;
- порядок костей.

Но fingerprint не должен зависеть от хвостов костей Blender. Это визуальная настройка, не исходная игровая информация.

Дополнительная проверка: сравнение не только матриц, но и результата skinning в нескольких тестовых позах. Это поможет обнаруживать ошибки, которые не проявляются в bind pose.

### 4.2. Skinning Regression Lab

Приоритет: 5/5.

Сделать независимый тестовый движок на NumPy.

Для каждого тестового меша:

1. Сохранить исходные позиции вершин.
2. Сохранить joint indices и weights.
3. Вычислить деформацию в заданных позах.
4. Экспортировать GLB.
5. Повторно импортировать GLB независимым способом.
6. Сравнить результаты.

Метрики:

| Метрика                     | Что выявляет                     |
| --------------------------- | -------------------------------- |
| Maximum vertex displacement | Максимальное отклонение          |
| Mean vertex displacement    | Средняя ошибка                   |
| RMS error                   | Общая величина ошибки            |
| Normal deviation            | Изменение ориентации поверхности |
| Weight sum error            | Ошибки нормализации весов        |
| Joint index mismatch        | Потерю или перенумерацию костей  |

Нужны отдельные тестовые позы:

- максимальное сгибание локтя;
- скручивание предплечья;
- глубокое сгибание колена;
- поворот шеи;
- деформация пальцев;
- экстремальные комбинации нескольких суставов.

Это принципиально важнее простого сравнения GLB до и после экспорта.

### 4.3. PAK Round-trip Laboratory

Приоритет: 5/5.

Полноценный собственный инструмент обратной сборки, но с очень строгим разделением ответственности.

```
PAK Round-trip
│
├── Original PAK
│
├── Parse
│   ├── Header
│   ├── Dictionaries
│   ├── Geometry streams
│   ├── Texture streams
│   └── Submesh descriptors
│
├── Rebuild
│   ├── Reconstruct streams
│   ├── Rebuild dictionaries
│   └── Rebuild offsets
│
└── Validate
    ├── Byte comparison
    ├── Structural comparison
    ├── Stream comparison
    └── Hash verification
```

Здесь необходимы два режима:

Strict mode: восстановленный PAK должен совпадать с оригиналом байт-в-байт.

Semantic mode: допускаются различия в размещении данных, но структура, геометрия, текстуры, материалы и поведение должны сохраняться.

Для начала достаточно добиться byte-perfect round-trip на неизменённых PAK. Только после этого добавлять изменение отдельных атрибутов.

## 5. Что в экосистеме фактически отсутствует

Это особенно важный раздел: он позволяет не тратить недели на поиск инструмента, которого, вероятно, нет.

| Искомая возможность                                                                             | Состояние      |
| ----------------------------------------------------------------------------------------------- | -------------- |
| Готовый универсальный TLOU2 Remastered PAK packer с доказанной полной обратной совместимостью   | Не найден      |
| Полный Noesis injection для геометрии TLOU2                                                     | Не подтверждён |
| MCP для массовой проверки 100+ игровых скелетов с IBM                                           | Не найден      |
| Готовый валидатор правильности игровых bind-матриц                                              | Не найден      |
| Автоматический визуальный diff тысяч костей между персонажами                                   | Не найден      |
| Skinning regression framework специально для игровых GLB с сотнями костей                       | Не найден      |
| Доказанная формула игровых roughness/metallic range                                             | Не найдена     |
| Готовый декодер неизвестных DICT-стримов TLOU2 PC                                               | Не найден      |
| Гарантированно без потерь упрощающий меши инструмент с сохранением всей семантики игровых весов | Не подтверждён |
| Готовый Windows/PySide6 screenshot regression framework со всеми необходимыми возможностями     | Не найден      |
| Готовая связка MCP + ночные Python-прогоны + воспроизводимые дифф-отчёты именно для TLOUKIT     | Не найдена     |

Это не утверждение, что такие реализации нигде не существуют. Это результат поиска по доступным публичным репозиториям и документации.

Особенно важно: не путать отсутствие инструмента с отсутствием алгоритма. Например, матричную проверку `world × IBM ≈ I` можно реализовать достаточно просто. Но корректная интерпретация всех игровых пространств координат, преобразований и правил скиннинга требует доказательства на игровых данных.

## 6. Топ-5: что поставить в первую очередь

Это рекомендуемая последовательность внедрения, а не просто рейтинг популярности.

1\. pytest-qt

Установить

Задача D · Быстрый результат

```
pip install pytest-qt Pillow
```

Начать перевод ручных GUI-проверок в автоматические тесты.

2\. trimesh

Установить

Задачи A, E

```
pip install trimesh
```

Добавить независимую проверку геометрии, bbox, связности и дубликатов.

3\. glTF Transform

Установить

Задача E

```
npm install --global @gltf-transform/cli
```

Встроить проверку GLB после экспорта.

4\. Dagu

Установить

Задача F

```
irm https://raw.githubusercontent.com/dagucloud/dagu/main/scripts/installer.ps1 | iex
```

Перенести ночные прогоны пресетов в воспроизводимые workflow.

5\. winfs-mcp

После настройки ограничений

Задача F · MCP

```
git clone https://github.com/leonovee/winfs-mcp C:\tools\winfs-mcp
cd C:\tools\winfs-mcp
npm install
npm run build
```

Подключить агенту доступ к разрешённым рабочим каталогам и процессам.

### Дополнительный кандидат первой волны: BinDiff

[Google BinDiff](https://github.com/google/bindiff?utm_source=chatgpt.com) и [BinExport](https://github.com/google/binexport?utm_source=chatgpt.com).

Установить после основных пяти. Он потенциально даст большую пользу именно при исследовании неизвестных функций игрового EXE.

Схема:

1. Скачать Windows-сборку BinDiff из Releases.
2. Установить совместимую версию.
3. Установить BinExport для Ghidra.
4. Экспортировать результаты двух анализов.
5. Проверить сопоставление функций на известных участках кода.

### Фрагмент `.zcode/config.json`

Для winfs-mcp пример подключения в распространённом формате MCP:

```
{
  "mcpServers": {
    "winfs": {
      "command": "node",
      "args": [
        "C:\\tools\\winfs-mcp\\dist\\index.js",
        "--config",
        "C:\\Users\\USER\\AppData\\Local\\mcp-winfs\\config.json"
      ]
    }
  }
}
```

Заменить `USER` на имя пользователя Windows. Схему конфигурации необходимо сверить с версией ZCode: этот пример использует стандартную структуру `mcpServers`, а не подтверждённую специфическую схему ZCode.

Для остальных четырёх инструментов MCP не нужен: агент может вызывать их через CLI или Python.

## 7. Рекомендуемая архитектура инструментального стека TLOUKIT

Я бы не стал подключать все найденные MCP-серверы непосредственно к агенту. Это увеличит количество доступных инструментов, но не обязательно улучшит качество разработки.

Предлагаемое разделение:

ZCode Agent

Планирование · Код · Анализ · Skills

MCP layer

Blender MCP

Ghidra MCP / REA

winfs-mcp

CLI / Python

trimesh

glTF Transform

BinDiff

pytest-qt

TLOUKIT Validation Layer

Skeleton Audit · Skinning Regression · Mesh Validation · PAK Round-trip

Dagu Orchestrator

Ночные прогоны · Повторные запуски · Дифф-отчёты

Evidence Repository

JSON · SHA256 · Baselines · Test Reports · Regression History

### Принципиальное решение: Evidence-first development

Каждый результат работы агента должен иметь доказательство.

Например:

```
{
  "asset": "ellie-skel.pak",
  "bone_count": 1074,
  "parent_hierarchy_valid": true,
  "bind_matrix_error_max": 0.000001,
  "skin_deformation_tests": 12,
  "skin_deformation_passed": 12,
  "source_sha256": "...",
  "export_sha256": "...",
  "status": "PASS"
}
```

Значения здесь иллюстративные, не результаты фактического прогона.

Это особенно важно для агентной разработки: агент не должен иметь возможность объявить формат разобранным только потому, что модель визуально появилась в Blender.

## 8. Приоритетный план внедрения

| Этап | Работа                    | Результат                           |
| ---- | ------------------------- | ----------------------------------- |
| 1    | pytest-qt + pywinauto     | Автоматизированное GUI-тестирование |
| 2    | trimesh + glTF Validator  | Независимая проверка геометрии      |
| 3    | Skeleton Audit Engine     | Массовый аудит игровых скелетов     |
| 4    | Skinning Regression Lab   | Проверка реальных деформаций        |
| 5    | BinDiff + BinExport       | Сопоставление версий игрового EXE   |
| 6    | Dagu                      | Ночные прогоны 1204 пресетов        |
| 7    | PAK Round-trip Laboratory | Основа обратной сборки              |

Мой главный вывод: TLOUKIT уже имеет достаточно мощный инструментарий для извлечения и исследования. Следующее узкое место — не количество MCP-серверов, а отсутствие независимой системы доказательства правильности экспорта.

Я бы направил основную разработческую работу на Skeleton Audit Engine и Skinning Regression Lab. Именно эти две системы дадут фундамент для уверенного перехода к обратной сборке.

## 9. Основные источники исследования

Официальные репозитории, документация и релизы:

- [Google BinDiff](https://github.com/google/bindiff?utm_source=chatgpt.com)
- [Google BinExport](https://github.com/google/binexport?utm_source=chatgpt.com)
- [glTF Transform](https://github.com/donmccurdy/glTF-Transform?utm_source=chatgpt.com)
- [meshoptimizer](https://github.com/zeux/meshoptimizer?utm_source=chatgpt.com)
- [trimesh](https://github.com/mikedh/trimesh?utm_source=chatgpt.com)
- [pytest-qt](https://github.com/pytest-dev/pytest-qt?utm_source=chatgpt.com)
- [pywinauto](https://github.com/pywinauto/pywinauto?utm_source=chatgpt.com)
- [Dagu](https://github.com/dagucloud/dagu?utm_source=chatgpt.com)
- [winfs-mcp](https://github.com/leonovee/winfs-mcp?utm_source=chatgpt.com)
- [Khronos glTF Validator](https://github.com/KhronosGroup/glTF-Validator?utm_source=chatgpt.com)
- [Google Draco](https://github.com/google/draco?utm_source=chatgpt.com)
- [Ghidra MCP](https://github.com/bethington/ghidra-mcp?utm_source=chatgpt.com)
- [fmt_nd_pak](https://github.com/alphazolam/fmt_nd_pak?utm_source=chatgpt.com)
- [UnPSARC](https://github.com/rm-NoobInCoding/UnPSARC?utm_source=chatgpt.com)

Каталоги для последующего мониторинга:

- [awesome-mcp-servers](https://github.com/wong2/awesome-mcp-servers?utm_source=chatgpt.com)
- [awesome-agent-skills](https://github.com/VoltAgent/awesome-agent-skills?utm_source=chatgpt.com)
- [awesome-claude-skills](https://github.com/ComposioHQ/awesome-claude-skills?utm_source=chatgpt.com)
- [MCP Registry](https://registry.modelcontextprotocol.io/?utm_source=chatgpt.com)
- [skills.sh](https://skills.sh/?utm_source=chatgpt.com)

Ограничение исследования: это исследование публично индексируемых проектов и документации, а не аудит каждого репозитория, всех зависимостей и каждой Windows-сборки. Неподтверждённые версии, лицензии и совместимость явно отмечены; перед установкой следует проверить конкретный релиз и его контрольную сумму.



После дополнительного поиска я нашёл ещё несколько кандидатов, которые, на мой взгляд, даже полезнее части первоначального списка. Особенно для задач B, C, D и E.

Я бы добавил 6 инструментов и пересмотрел 3 рекомендации.

## 1. Новые находки

| # | Инструмент         | Ссылка                                                                       | Задача  | Приоритет |
| - | ------------------ | ---------------------------------------------------------------------------- | ------- | --------- |
| 1 | Kaitai Struct      | [GitHub](https://github.com/kaitai-io/kaitai_struct?utm_source=chatgpt.com)  | B, C    | 5         |
| 2 | ImHex              | [GitHub](https://github.com/WerWolv/ImHex?utm_source=chatgpt.com)            | B, C    | 5         |
| 3 | Open3D 0.20        | [GitHub](https://github.com/isl-org/Open3D?utm_source=chatgpt.com)           | E       | 5         |
| 4 | pytest-regressions | [GitHub](https://github.com/ESSS/pytest-regressions?utm_source=chatgpt.com)  | A, D, E | 5         |
| 5 | FLOSS              | [GitHub](https://github.com/mandiant/flare-floss?utm_source=chatgpt.com)     | B       | 4         |
| 6 | PyMeshLab          | [GitHub](https://github.com/cnr-isti-vclab/PyMeshLab?utm_source=chatgpt.com) | E       | 3         |

### 1. Kaitai Struct — независимые спецификации игровых форматов

Особенно рекомендую

Это, пожалуй, самое интересное дополнение для вашей задачи B.

Kaitai Struct позволяет описывать бинарные форматы в YAML-файлах `.ksy`, а затем генерировать парсеры на Python, C++, Java и других языках.

Зачем TLOUKIT:

- Описать заголовки PAK и PSARC.
- Формализовать 192-байтные дескрипторы сабмешей.
- Описать таблицы смещений и фиксированные структуры.
- Проверить битовые поля, включая 22-битные компоненты.
- Получить независимую реализацию отдельных частей парсера.

Пример:

```
pip install kaitaistruct
```

Компилятор устанавливается отдельно. Для генерации Python-парсера:

```
ksc -t python -d generated formats/*.ksy
```

Версия компилятора 0.11 опубликована 7 сентября 2025 года. Есть Windows MSI и CLI.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://doc.kaitai.io\&sz=32)

doc.kaitai.io+2



Моя идея: сделать для TLOUKIT каталог `format_specs`, где каждая доказанная структура описана независимо от основного Python-парсера.

Это не замена ваших проверенных парсеров. Это дополнительная спецификация и средство перекрёстной проверки.

### 2. ImHex — визуальный анализ бинарных форматов

Рекомендую

ImHex — продвинутый шестнадцатеричный редактор с собственным Pattern Language.

[GitHub Releases](https://github.com/WerWolv/ImHex/releases?utm_source=chatgpt.com)

Что интересно:

- пользовательские бинарные структуры;
- визуализация массивов и дескрипторов;
- выделение полей прямо в HEX-представлении;
- собственные шаблоны форматов;
- анализ неизвестных областей файла;
- встроенные средства анализа данных.

Особенно полезен для DICT-стримов и неизвестных областей PAK.

Вместо того чтобы каждый раз писать временный Python-скрипт для изучения структуры, можно сделать шаблон ImHex и визуально проверять гипотезы на нескольких игровых образцах.

В проекте продолжаются обновления Windows-сборок, Pattern Editor и Data Inspector.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



Рекомендация: хранить `.hexpat`-шаблоны в Git рядом с документацией форматов TLOUKIT.

### 3. Open3D — геометрическая валидация

Рекомендую

Open3D — библиотека для пространственного анализа, геометрии и 3D-данных.

Важное отличие от trimesh: Open3D предоставляет удобные средства пространственных запросов к поверхностям, включая вычисление расстояния от точек до меша через `RaycastingScene`.

Это позволяет строить собственные проверки:

- двустороннее сравнение поверхностей;
- отклонение после декимации;
- сравнение исходной геометрии с повторно импортированной;
- поиск локальных деформаций;
- сравнение моделей после преобразования координат.

Установка:

```
pip install open3d==0.20.0
```

Python 3.12 / Windows x64

Выпущена версия 0.20.0 от 16 сентября 2026 года. Для Python 3.12 опубликован Windows wheel. Лицензия MIT.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://pypi.org\&sz=32)

PyPI+2



Ограничение: Open3D не является skinning-валидатором. Для проверки весов костей и деформированных поз всё равно нужен собственный Skinning Regression Lab.

### 4. pytest-regressions — регрессионные тесты данных и изображений

Рекомендую

[GitHub](https://github.com/ESSS/pytest-regressions?utm_source=chatgpt.com)

Этот инструмент я бы добавил к уже рекомендованному pytest-qt.

Он умеет сохранять эталонные результаты тестов и сравнивать последующие запуски с ними.

Поддерживаются:

- JSON и другие структурированные данные;
- числовые значения;
- таблицы;
- изображения с допустимым порогом различий.

Установка:

```
pip install "pytest-regressions[image]"
```

Например, можно объединить его с `qtbot.screenshot()` из pytest-qt.

В итоге получите:

```
tests/
├── gui/
│   ├── test_main_window.py
│   ├── test_export_dialog.py
│   └── test_character_browser.py
│
├── baselines/
│   ├── main_window.png
│   ├── export_dialog.png
│   └── character_browser.png
│
└── data/
    ├── skeleton_audit.json
    ├── mesh_metrics.json
    └── preset_inventory.json
```

Это позволит обнаруживать не только визуальные изменения интерфейса, но и неожиданные изменения числовых результатов экспорта.

Лицензия MIT.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://pypi.org\&sz=32)

PyPI+3



### 5. FLOSS — поиск скрытых строк в EXE

[GitHub](https://github.com/mandiant/flare-floss?utm_source=chatgpt.com)

FLOSS предназначен для извлечения строк из исполняемых файлов, включая строки, которые восстанавливаются программой во время выполнения или формируются на стеке.

Для TLOUKIT потенциально полезен при поиске:

- скрытых имён функций и ресурсов;
- строк, связанных с материалами;
- внутренних названий форматов;
- диагностических сообщений;
- текстовых констант, которые обычный поиск ASCII/UTF-16 пропускает.

Пример:

```
floss.exe --summary game.exe
```

Можно получать JSON и автономные HTML-отчёты.

В октябре 2026 вышла ветка FLOSS 4.0 alpha, включая alpha.2 от 21 октября. Для стабильных исследований я бы пока зафиксировал версию 3.2.0, а alpha проверял отдельно. Есть готовые Windows-бинарники.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+2



Это инструмент первичной сортировки, а не средство восстановления игровых алгоритмов.

### 6. PyMeshLab — альтернативные алгоритмы обработки мешей

[GitHub](https://github.com/cnr-isti-vclab/PyMeshLab?utm_source=chatgpt.com)

Python-интерфейс к MeshLab.

Применение:

- очистка геометрии;
- поиск проблемных граней;
- удаление дубликатов;
- упрощение;
- remeshing;
- анализ топологии.

Есть Windows wheel для Python 3.12. Актуальная найденная версия — `2025.7.post1` от 30 января 2026 года.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://pypi.org\&sz=32)

PyPI+1



Установка:

```
pip install pymeshlab==2025.7.post1
```

Важное ограничение: GPL-3.0. Для личных экспериментов это не проблема, но включать PyMeshLab в распространяемый PyInstaller-комплект без анализа лицензионных последствий не стоит.

Также сначала тестировать сохранность UV, нормалей, цветов и других атрибутов. Не использовать его как доказанно skinning-aware деклиматор.

## 2. Три важных исправления предыдущих рекомендаций

Здесь я бы изменил первоначальный рейтинг.

Первое — winfs-mcp не должен находиться в топ-5 немедленной установки.

При проверке самого GitHub-репозитория обнаружилось:

- 0 звёзд;
- 1 fork;
- 200 commits;
- README заявляет 544 теста и 79 wire-level проверок.

Количество тестов — заявление автора проекта, а не независимое подтверждение зрелости.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



Это не означает, что проект плохой. Но по вашим критериям зрелости я бы поставил ему статус экспериментального кандидата. Сначала аудит кода, тестирование на отдельной директории и проверка всех инструментов выполнения команд.

Второе — Dagu не совсем соответствует формулировке «без серверной части».

Он действительно работает локально на Windows, без облачной инфраструктуры и внешней базы данных. Однако у него есть локальный Web UI и возможность установки фоновой Windows-службы.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://docs.dagu.sh\&sz=32)

Dagu+1



Поэтому:

- если запрет касается облачного и удалённого сервера — Dagu подходит;
- если нельзя даже локальный сервис — лучше оставить оркестрацию в виде Python CLI и Windows Task Scheduler.

Третье — BinDiff не обязательно должен быть первым шагом для задачи B.

В Ghidra уже есть собственный механизм Version Tracking.

Он способен сопоставлять функции между разными версиями бинарных файлов и переносить имена, комментарии и типы данных. Отдельно существует BSim, который использует базу данных для поиска похожих функций.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://www.tifkin.com\&sz=32)

Ghidra Help+2



Мой порядок:

1. Проверить штатный Ghidra Version Tracking на двух версиях игрового EXE.
2. Оценить качество сопоставления функций.
3. Только затем сравнить результат с BinDiff.

Это позволит не усложнять имеющуюся систему раньше времени.

## 3. Ещё одно перспективное направление: локальная LLM для анализа логов

[llama.cpp](https://github.com/ggml-org/llama.cpp?utm_source=chatgpt.com)

Опционально · задача F

Это не MCP и не обязательная часть TLOUKIT. Но интересный инструмент для локальной автоматизации исследований.

Проект предоставляет локальный инференс GGUF-моделей. Есть Windows x64-сборки с CUDA.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



Я бы использовал его для:

- группировки повторяющихся ошибок;
- поиска похожих падений экспортёра;
- классификации логов неизвестных форматов;
- генерации предварительных объяснений различий между прогонами.

Но не для принятия решения PASS/FAIL.

Сначала детерминированная проверка Python, потом LLM для интерпретации результатов. Это существенно надёжнее, чем позволять модели самостоятельно определять корректность 1204 пресетов.

## 4. Как бы я изменил приоритеты TLOUKIT

| Задача | Что добавить                                    | Почему                                                |
| ------ | ----------------------------------------------- | ----------------------------------------------------- |
| A      | pytest-regressions + собственный Skeleton Audit | Сравнение числовых результатов и регрессий            |
| B      | Kaitai Struct + ImHex + FLOSS                   | Независимое описание и исследование бинарных структур |
| C      | Kaitai Struct + ImHex                           | Документирование формата и проверка дескрипторов      |
| D      | pytest-qt + pytest-regressions + pywinauto      | Полноценная автоматизация GUI                         |
| E      | Open3D + PyMeshLab + trimesh                    | Три независимых набора геометрических инструментов    |
| F      | Dagu или Task Scheduler + llama.cpp             | Воспроизводимые долгие исследования                   |

## 5. Мой итоговый выбор

Пять наиболее ценных дополнений

# 01

Kaitai Struct

Независимые спецификации PAK / PSARC

# 02

Open3D

Независимый геометрический diff

# 03

pytest-regressions

Регрессии JSON, чисел и скриншотов

# 04

ImHex

Исследование неизвестных бинарных структур

# 05

FLOSS

Дополнительный анализ игрового EXE

Самое важное архитектурное дополнение: я бы создал в TLOUKIT единый механизм `Validation Evidence`, который принимает результаты всех этих инструментов и формирует один машиночитаемый отчёт по каждому экспортируемому персонажу.

Тогда у вас будет не просто экспортёр, а система, которая способна доказать, что извлечённая модель, скелет, материалы и геометрия прошли независимые проверки. Это намного ценнее ещё десяти MCP-серверов.