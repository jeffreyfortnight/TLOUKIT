"""Content index: inner PSARC names for search, built lazily in workers, cached on disk.
Never unpacks archives to disk (TOC/manifest reads only). One bad archive never kills the build.
"""
import json
import os
import threading
import pathlib
import sys
import time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import psarc_adapter as PA

VERSION = 1

_last_load_warning = ""    # 2026-11-01 (audit): a silently reset cache used to
                           # trigger a full re-index with no explanation anywhere


def last_load_warning() -> str:
    return _last_load_warning


def cache_path(cache_dir: pathlib.Path) -> pathlib.Path:
    return cache_dir / "content_index.json"

def load(cache_dir: pathlib.Path) -> dict:
    global _last_load_warning
    p = cache_path(cache_dir)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("version") == VERSION:
            return d.get("archives", {})
        _last_load_warning = (f"content index version mismatch in {p.name} "
                              f"(file {d.get('version')!r}, app {VERSION}); reindexing")
    except FileNotFoundError:
        pass
    except Exception as ex:
        _last_load_warning = (f"content index {p} unreadable ({type(ex).__name__}: {ex}); "
                              "it was reset and will be rebuilt")
    return {}

def save(cache_dir: pathlib.Path, archives: dict) -> None:
    p = cache_path(cache_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    # 2026-10-30 (review): a fixed .tmp name collided when two writers raced;
    # a pid-suffixed temp keeps the replace atomic per writer.
    # 2026-11-05 (review): pid alone still collides across threads of one
    # process — add the thread id (same fix as mods_index)
    tmp = p.with_suffix(f".tmp-{os.getpid()}-{threading.get_ident()}")
    tmp.write_text(json.dumps({"version": VERSION, "archives": archives},
                              ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)

def build(archives: list, cache: dict, progress=None, cancel=None, log=None) -> dict:
    """archives: [{path, bytes, mtime}]. Reuses fresh cache entries (size+mtime match)."""
    out = dict(cache)
    total = len(archives)
    for i, e in enumerate(archives):
        if cancel and cancel():
            log and log("INFO", f"content index: cancelled at {i}/{total}")
            break
        key = e["path"]
        old = out.get(key)
        if old and old.get("bytes") == e["bytes"] and old.get("mtime") == e["mtime"] and "names" in old and not old.get("error"):
            if progress: progress(i + 1, total, pathlib.Path(key).name + " (cached)")
            continue
        try:
            names = PA.list_names(pathlib.Path(key))
            out[key] = {"bytes": e["bytes"], "mtime": e["mtime"], "names": names}
            log and log("INFO", f"indexed {pathlib.Path(key).name}: {len(names)} entries")
        except Exception as ex:
            out[key] = {"bytes": e["bytes"], "mtime": e["mtime"], "names": [],
                        "error": f"{type(ex).__name__}: {ex}"}
            log and log("ERROR", f"index failed {pathlib.Path(key).name}: {type(ex).__name__}: {ex}")
        if progress: progress(i + 1, total, pathlib.Path(key).name)
    return out

def search(cache: dict, archives: list, query: str, per_archive_cap: int = 200) -> list:
    """Returns [(archive_entry, matched_inner:list, total_matches:int)].
    Archive matches by filename/path; inner matches by full inner path. Parent context always kept."""
    q = query.strip().lower()
    if not q:
        return []
    hits = []
    for e in archives:
        aname = e["path"].lower()
        inner = (cache.get(e["path"]) or {}).get("names", [])
        matched = [n for n in inner if q in n.lower()]
        if q in aname or q in pathlib.Path(e["path"]).name.lower() or matched:
            hits.append((e, matched[:per_archive_cap], len(matched)))
    return hits
