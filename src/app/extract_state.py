"""Extraction/export history. Persistent home is State/ (survives cache clears).
Thin wrapper over settings.load_state/save_state (schema versioned, migrated once
from legacy Cache/extract_state.json, never overwriting newer State data).
"""
import time
import settings as _S

def _entries():
    return _S.load_state().get("entries", {})

def load(cache_dir=None) -> dict:
    return _entries()

def save(cache_dir, state: dict) -> None:
    # compat: callers passing the legacy flat dict store it as entries
    if isinstance(state, dict) and "entries" in state:
        _S.save_state(state)
    else:
        st = _S.load_state()
        st["entries"] = dict(state)
        _S.save_state(st)

def record(cache_dir, archive: str, status: str, ok: int, files: int,
           src_bytes: int, src_mtime: int) -> dict:
    st = _S.load_state()
    st.setdefault("entries", {})[archive] = {
        "status": status, "ok": ok, "files": files,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "src_bytes": src_bytes, "src_mtime": src_mtime}
    _S.save_state(st)
    return st["entries"]

def status_for(state: dict, archive: str, cur_bytes: int, cur_mtime: int) -> str:
    entries = state.get("entries", state) if isinstance(state, dict) else {}
    e = entries.get(archive)
    if not e:
        return "Not extracted"
    if e.get("src_bytes") != cur_bytes or e.get("src_mtime") != cur_mtime:
        return "Outdated"
    return e.get("status", "Not extracted")
