"""RU/EN strings (dark workstation, no network)."""
STR = {
    "app_title": {"ru": "TLOUKIT", "en": "TLOUKIT"},
    "game": {"ru": "Игра", "en": "Game"},
    "mods": {"ru": "Моды", "en": "Mods"},
    "browse": {"ru": "Выбрать папку игры…", "en": "Browse game folder…"},
    "rescan": {"ru": "Пересканировать", "en": "Rescan"},
    "refresh": {"ru": "Обновить", "en": "Refresh"},
    "extract_archive": {"ru": "Извлечь архив", "en": "Extract Archive"},
    "extract_selected": {"ru": "Извлечь выбранное", "en": "Extract Selected Files"},
    "export_assets": {"ru": "Экспорт ресурсов", "en": "Export Assets"},
    "open_output": {"ru": "Открыть Output", "en": "Open Output"},
    "cancel": {"ru": "Отмена", "en": "Cancel"},
    "search_ph": {"ru": "Поиск: имя, путь, расширение, архив…", "en": "Search: name, path, ext, archive…"},
    "details": {"ru": "Сведения", "en": "Details"},
    "activity": {"ru": "Журнал и прогресс", "en": "Activity"},
    "no_preview": {"ru": "Предпросмотр недоступен для этого типа.", "en": "No preview for this type."},
    "mode_game": {"ru": "Режим: Игра (оригинальные PSARC, mods исключены)", "en": "Mode: Game (original PSARCs, mods excluded)"},
    "mode_mods": {"ru": "Режим: Моды (TLOUKIT_Data/Mods/Source)", "en": "Mode: Mods (TLOUKIT_Data/Mods/Source)"},
    "export_unsupported": {"ru": "Экспорт GLB/текстур для этого выбора пока не поддерживается. Доступен только надёжный Extract (см. Матрицу форматов).", "en": "GLB/texture export not supported for this selection yet. Reliable Extract only (see Format Matrix)."},
    "repack_risk": {"ru": "Обратная упаковка геометрии: НЕ ПОДДЕРЖИВАЕТСЯ (риск, нужны тесты на копии). Кнопка отсутствует сознательно.", "en": "Geometry repack: NOT SUPPORTED (risk, needs copy-based tests). No button by design."},
    "ready": {"ru": "Готов", "en": "Ready"},
    "job_done": {"ru": "Задание завершено", "en": "Job finished"},
    "job_partial": {"ru": "Задание завершено частично", "en": "Job finished with warnings/errors"},
    "version_unknown": {"ru": "Версия: неизвестна", "en": "Version: unknown"},
}

def t(key: str, lang: str) -> str:
    return STR.get(key, {}).get(lang, STR.get(key, {}).get("en", key))
