# Texture Browser: реализованное поведение

Вкладка в главном окне: All Textures / Linked to Asset, выбор PAK, поиск по имени/пути/key/материалу/fetch, фильтры размеров/формата/confidence, сортировка и страницы. Длинные значения раскрываются в tooltip/Inspector. Исходные paths/raw metadata сохранены.

2D: реальные decoded images, RGBA/R/G/B/A, zoom/pan. 3D: локальный Qt/OpenGL, отдельный LOD, ЛКМ поворот, ПКМ сдвиг, колесо масштаб, двойной щелчок сброс. Нет WebEngine/CDN. Parsing/decoding/index/export выполняются в workers.

Inspector показывает texture provenance и selected material/slot metadata. UNKNOWN и маски доступны в списке слотов. Manual assignment допускает тот же key, выбранную роль, normal Y и alpha; UNASSIGNED явно отключает слот. Выбор хранится в SQLite/manifest, confidence не повышается. После изменения нажмите 3D/экспорт для перестроения. Автовыбор удаляет override.

GLB export создаёт уникальный каталог задания. LOD остаются раздельными: parts/LOD0, parts/LOD1… PNG: `Textures/<material+digest>/<slot+digest>/<key+texture-id>.png`. Назначенные изображения встроены и в GLB. Manifest содержит source PAK/PSARC, offsets, payload/PNG SHA, dimensions, manual flag, роль, colorspace, normal Y, alpha, unresolved slots и structural validation. Прежний Output не перезаписывается.

Экспорт .blend доступен после GLB и требует выбранный внешний Blender. Код запускает factory-startup, создаёт LOD collections и BlenderTextures с относительными `//`-путями. **Реализовано, но выполнение и повторное открытие Blender не проверены.**

## Индекс

Поддержаны отдельные PAK, PSARC/DSAR и распакованное исследование. Индекс игры читает TOC/metadata/blocks, без полного извлечения словарей. Транзакция на PAK, fingerprints, retry failed, ручные choices вне Cache. Чистый импорт входа: 345 sources, 1674 texture records, 1798 bindings. Полный game scan остаётся Partially confirmed: оригинальных PSARC нет.

Confirmed означает доказательство конкретной локальной записи/связи, а не всех свойств shader. Большие research payload остаются Partially confirmed/manual. Спорные карты не назначаются ради внешнего вида.

## UX и предел визуальной проверки

Графитовые панели, тёмная таблица, подсветка активной вкладки, Inspector и disabled tooltips. Большая старая панель операций скрыта в Texture Browser; его status/progress остаётся виден, полный журнал находится в Assets. Меню RU/EN сохраняет старое поведение главного окна; новая вкладка использует русские/двуязычные подписи и не заявляется полностью локализованной.

Фактически открыт Windows EXE: 2D загружен, 3D головы Joel содержит 12 meshes / 41498 triangles, OpenGL 4.6. Orbit меняет framebuffer. При новом процессе восстановились выбор, поиск и LOD. Qt scale 1.25/1.5 подтверждён devicePixelRatio, captures просмотрены. Системные DPI/настройки физического монитора не менялись.

Структурная валидация не доказывает игровой материал. Точное визуальное совпадение не заявляется: hair/brow transparency, normal convention, layered shader и eyes/tear_line остаются нерешёнными.
