"""UI strings. English-only UI since 2026-10-12 (owner decision).

2026-10-30 (review): the unreachable Russian half of the table was removed;
`lang` stays in t() so existing call sites do not change.
"""
STR = {
    "app_title": "TLOUKIT",
    "game": "Game",
    "mods": "Mods",
    "browse": "Browse game folder…",
    "rescan": "Rescan",
    "refresh": "Refresh",
    "extract_archive": "Extract Archive",
    "extract_selected": "Extract Selected Files",
    "export_assets": "Export selected PAK…",
    "open_output": "Open Output",
    "cancel": "Cancel",
    "search_ph": "Search: name, path, ext, archive…",
    "details": "Details",
    "activity": "Activity",
    "no_preview": "No preview for this type.",
    "mode_game": "Mode: Game (original PSARCs, mods excluded)",
    "mode_mods": "Mode: Mods (TLOUKIT_Data/Mods/Source)",
    "export_unsupported": "GLB/texture export not supported for this selection yet. Reliable Extract only (see Format Matrix).",
    "repack_risk": "Geometry repack: NOT SUPPORTED (risk, needs copy-based tests). No button by design.",
    "ready": "Ready",
    "job_done": "Job finished",
    "job_partial": "Job finished with warnings/errors",
    "version_unknown": "Version: unknown",
}


def t(key: str, lang: str = "en") -> str:
    return STR.get(key, key)
