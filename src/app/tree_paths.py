"""Safe, testable hierarchy builder for paths inside game archives.

This module is deliberately independent of Qt so that path grouping and traversal
validation can be tested on every development host, including non-Windows CI.
"""
from __future__ import annotations

from typing import Iterable, Any


def normalize_entry_path(raw: Any) -> str | None:
    """Return a normalized archive-relative path, or None for unsafe/empty input."""
    if not isinstance(raw, str):
        return None
    raw = raw.replace("\\", "/").strip()
    if not raw or raw.startswith("/") or "\x00" in raw:
        return None
    parts = raw.split("/")
    clean: list[str] = []
    for part in parts:
        if part in ("", "."):
            continue
        if part == ".." or ":" in part:
            return None
        clean.append(part)
    if not clean:
        return None
    return "/".join(clean)


def build_entry_hierarchy(names: Iterable[str], max_files: int = 5000) -> dict:
    """Create a nested dict model; directories are visual nodes, leaves are files.

    Returns ``root``, accepted unique ``files``, raw ``total``, ``rejected`` and
    ``truncated`` counts. Every leaf retains its complete normalized TOC path.
    """
    root = {"name": "", "path": "", "dirs": {}, "files": []}
    accepted: list[str] = []
    seen: set[str] = set()
    rejected = 0
    raw_total = 0
    truncated = 0

    for raw in names:
        raw_total += 1
        path = normalize_entry_path(raw)
        if path is None:
            rejected += 1
            continue
        if path in seen:
            continue
        seen.add(path)
        if len(accepted) >= max(1, int(max_files)):
            truncated += 1
            continue
        accepted.append(path)
        parts = path.split("/")
        node = root
        prefix = []
        for segment in parts[:-1]:
            prefix.append(segment)
            dir_path = "/".join(prefix)
            child = node["dirs"].get(segment)
            if child is None:
                child = {"name": segment, "path": dir_path, "dirs": {}, "files": []}
                node["dirs"][segment] = child
            node = child
        node["files"].append({"name": parts[-1], "path": path, "source_path": raw})

    return {
        "root": root,
        "files": accepted,
        "total": raw_total,
        "rejected": rejected,
        "truncated": truncated,
    }
