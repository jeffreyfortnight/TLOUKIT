# Third-party provenance

- ASTRA app/vendor/astra_convert.py взят из предоставленного source ZIP и оставлен побайтно неизменным. Его происхождение/лицензия не переобъявляются этим патчем.
- Low Extractor-derived modules находятся в app/vendor. В исходном проекте для них не найден отдельный LICENSE. Частный review-патч сохраняет attribution; разрешение публичного распространения этого исходного проекта здесь не установлено.
- Khronos glTF Validator 2.0.0-dev.3.10 включён с LICENSE/NOTICES в app/vendor/gltf-validator. Требуется внешний Node для запуска.
- Runtime: Python 3.12.14, PySide6/Shiboken 6.11.0, NumPy 2.3.5, Pillow 12.3.0, lz4 4.4.5, texture2ddecoder 1.0.6. Build: PyInstaller 6.22.3, hooks 2026.8. Это версии фактической среды.
- В portable включены доступные LICENSE/NOTICE установленных runtime packages в ThirdPartyLicenses. Qt использует системные библиотеки Windows. Несовместимый ICU из Poppler не включается. Blender, Node и игровые архивы не поставляются.
- three.js/WebEngine удалены. Runtime не использует CDN, telemetry, скачиваемые assets или сетевой API.
- **AgX display transform** в `app/model_viewer.py` — минимальная реализация Benjamin Wrensch (Missing Deadlines), MIT License, Copyright (c) 2024. Источник: https://iolite-engine.com/blog_posts/minimal_agx_implementation; исходная кривая — AgX Troy Sobotka (https://github.com/sobotka/AgX). Встроена в шейдер как текстовые функции, отдельных файлов не добавлено.
