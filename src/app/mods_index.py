"""Mods PSARC content index: TOC/manifest reads only, per-file errors, stable source IDs.

Qt-free so it is unit-testable on any host. Game archives and mod containers
never share index storage: game entries live in ``content_index.json`` while mod
PSARC entries live in ``Cache/mods_index.json`` keyed by absolute source path.
Every entry carries a fingerprint (size + mtime); stale entries are re-read and
never confused with same-named game archives.
"""
import hashlib
import json
import os
import threading
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import psarc_adapter as PA

VERSION = 1

_last_load_warning = ""    # 2026-11-01 (audit): a silently reset cache used to
                           # trigger a full re-index with no explanation anywhere


def last_load_warning() -> str:
    return _last_load_warning


def cache_path(cache_dir: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(cache_dir) / "mods_index.json"


def source_id(path: str, size: int, mtime: int) -> str:
    """Stable fingerprint for one mod source file (path + size + mtime)."""
    h = hashlib.sha256(f"{path}|{size}|{mtime}".encode("utf-8", "replace")).hexdigest()
    return h[:12]


def load(cache_dir: pathlib.Path) -> dict:
    global _last_load_warning
    p = cache_path(cache_dir)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("version") == VERSION and isinstance(d.get("archives"), dict):
            return d["archives"]
        _last_load_warning = (f"mods index version mismatch in {p.name} "
                              f"(file {d.get('version')!r}, app {VERSION}); reindexing")
    except FileNotFoundError:
        pass
    except Exception as ex:
        _last_load_warning = (f"mods index {p} unreadable ({type(ex).__name__}: {ex}); "
                              "it was reset and will be rebuilt")
    return {}


def save(cache_dir: pathlib.Path, archives: dict) -> None:
    p = cache_path(cache_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    # 2026-10-30 (review): a fixed .tmp name collided when two writers raced;
    # 2026-11-05 (review): pid alone still collides across threads of one
    # process — add the thread id so every writer owns its temp file.
    tmp = p.with_suffix(f".tmp-{os.getpid()}-{threading.get_ident()}")
    tmp.write_text(json.dumps({"version": VERSION, "archives": archives},
                              ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def is_mod_psarc(path: str) -> bool:
    return str(path).lower().endswith(".psarc")


def build(mods_files: list, cache: dict, progress=None, cancel=None, log=None) -> dict:
    """Index ``.psarc`` files from a Mods/Source scan. TOC reads only, no payloads.

    ``mods_files``: [{path, bytes, mtime}]. Loose files are skipped silently
    (they are listed directly, never indexed). One bad container becomes a
    per-file error entry; it never aborts the build.
    """
    out = dict(cache)
    known = {str(e.get("path")): e for e in (mods_files or []) if e.get("path")}
    # Drop entries for mod files that no longer exist (moved/deleted).
    for key in [k for k in out if k not in known]:
        out.pop(key, None)
    items = [e for e in (mods_files or [])
             if e.get("path") and is_mod_psarc(str(e["path"]))]
    total = len(items)
    for i, e in enumerate(items):
        if cancel and cancel():
            log and log("INFO", f"mods index: cancelled at {i}/{total}")
            break
        key = str(e["path"])
        old = out.get(key)
        if (old and old.get("bytes") == e.get("bytes")
                and old.get("mtime") == e.get("mtime")
                and "names" in old and not old.get("error")):
            if progress:
                progress(i + 1, total, pathlib.Path(key).name + " (cached)")
            continue
        try:
            names = PA.list_names(pathlib.Path(key))
            out[key] = {"bytes": e.get("bytes"), "mtime": e.get("mtime"),
                        "sid": source_id(key, e.get("bytes", 0), e.get("mtime", 0)),
                        "names": names}
            log and log("INFO", f"mods indexed {pathlib.Path(key).name}: {len(names)} entries")
        except Exception as ex:
            out[key] = {"bytes": e.get("bytes"), "mtime": e.get("mtime"),
                        "sid": source_id(key, e.get("bytes", 0), e.get("mtime", 0)),
                        "names": [],
                        "error": f"{type(ex).__name__}: {ex}"}
            log and log("ERROR", f"mods index failed {pathlib.Path(key).name}: "
                                 f"{type(ex).__name__}: {ex}")
        if progress:
            progress(i + 1, total, pathlib.Path(key).name)
    return out


def search(index: dict, mods_files: list, query: str, per_archive_cap: int = 200) -> list:
    """Returns [(mod_entry, matched_inner, total_matches)].

    A mod matches by filename/path, or by any inner PSARC path. The full mod
    entry is always returned with the match so the UI can preserve parent
    context (PSARC -> folder -> PAK/file).
    """
    q = (query or "").strip().lower()
    if not q:
        return []
    hits = []
    for e in mods_files or []:
        path = str(e.get("path", ""))
        if not path:
            continue
        inner = (index.get(path) or {}).get("names", [])
        matched = [n for n in inner if q in str(n).lower()]
        if (q in path.lower() or q in pathlib.Path(path).name.lower() or matched):
            hits.append((e, matched[:per_archive_cap], len(matched)))
    return hits
