"""Portable data dir + settings/state (offline, no admin required).

Storage model (M3 fix):
- Settings/settings.json .... user settings + UI workspace state (NEVER under Cache).
- State/extract_state.json ... extraction/export history (persistent, survives cache clears).
- Cache/ .................... only regenerable data (content index, TOC cache).
- Temp/ ..................... current/finished job scratch.
- Output/, Mods/, Logs/ ..... user data, never touched by cache clears.
"""
import json
import os
import pathlib
import shutil
import sys
import tempfile
import time

APP_NAME = "TLOUKIT"
STATE_VERSION = 1

_last_load_warning = None

def app_dir() -> pathlib.Path:
    # EXE (frozen) or source tree. Never sys._MEIPASS temp dir, never CWD.
    if getattr(sys, "frozen", False):
        return pathlib.Path(sys.executable).resolve().parent
    return pathlib.Path(__file__).resolve().parent.parent

def data_dir() -> pathlib.Path:
    override = os.environ.get('TLOUKIT_DATA_DIR')
    return pathlib.Path(override).resolve() if override else app_dir() / "TLOUKIT_Data"

def default_paths():
    d = data_dir()
    return {
        "settings": d / "Settings" / "settings.json",
        "state": d / "State" / "extract_state.json",
        "textures": d / "State" / "textures.sqlite",
        "cache": d / "Cache",
        "index": d / "Cache" / "index.json",
        "content_index": d / "Cache" / "content_index.json",
        "temp": d / "Temp",
        "jobs": d / "Temp" / "Jobs",
        "logs": d / "Logs",
        "mods_source": d / "Mods" / "Source",
        "mods_work": d / "Mods" / "Work",
        "mods_ready": d / "Mods" / "Ready",
        "projects": d / "Projects",
        "output_game": d / "Output" / "Game",
        "output_mods": d / "Output" / "Mods",
    }

DEFAULTS = {
    "language": "en",  # English-only UI; legacy values are ignored by the app
    "game_root": "",
    "output_root": "",
    "last_browse": "",
    "blender_path": "",
}

# Keys that hold a filesystem path inside the portable tree. ``game_root`` and
# ``blender_path`` are deliberately absent: they point at the game install and
# at Blender, which live outside the portable folder by design.
PATH_KEYS = ("output_root", "last_browse", "last_mod_glb")
_path_rebinds = []


def path_rebinds():
    """Paths that were re-rooted after the portable folder moved (for the log)."""
    return list(_path_rebinds)


def _restore_paths(cfg):
    """Expand ``<DATA_ROOT>`` and follow a moved data folder."""
    global _path_rebinds
    _path_rebinds = []
    import portable_paths as PP
    root = data_dir()
    for key in PATH_KEYS:
        value = cfg.get(key)
        if not isinstance(value, str) or not value:
            continue
        original = value
        value, changed = PP.rebase_legacy(value, root)
        value = PP.decode(value, root)
        cfg[key] = value
        if changed:
            _path_rebinds.append((key, original, value))
    view = cfg.get("mod_build_view")
    if isinstance(view, dict):
        source = view.get("source")
        if isinstance(source, str) and source:
            value, changed = PP.rebase_legacy(source, root)
            view["source"] = PP.decode(value, root)
            if changed:
                _path_rebinds.append(("mod_build_view.source", source,
                                      view["source"]))


def ensure_dirs() -> dict:
    p = default_paths()
    for k in ("settings", "state", "cache", "temp", "jobs", "logs", "mods_source",
              "mods_work", "mods_ready", "output_game", "output_mods", "projects"):
        path = p[k]
        target = path.parent if k in ("settings", "state") else path
        target.mkdir(parents=True, exist_ok=True)
    # writability probe (do not ask for admin)
    try:
        probe = p["temp"] / ".writetest"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except Exception as ex:
        raise RuntimeError(
            f"Data dir not writable: {data_dir()} ({ex}). "
            "Move the portable folder to a writable location."
        )
    return p

def atomic_write_json(path: pathlib.Path, payload: dict) -> None:
    """Same-folder temp file + fsync + os.replace. Never truncates target on error."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    tmp = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)  # same-volume atomic replacement on Windows
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass

def _read_json(path: pathlib.Path, what: str):
    """Returns (data|None, warning|None). Corrupt files are backed up, never hidden."""
    global _last_load_warning
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, None
    except Exception as ex:
        backup = path.with_name(
            f"{path.stem}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}")
        try:
            path.replace(backup)
        except Exception:
            backup = None
        warn = (f"{what} {path} is corrupt ({type(ex).__name__}: {ex}); "
                f"moved to {backup} and defaults loaded" if backup
                else f"{what} {path} is corrupt and could not be backed up; defaults loaded")
        _last_load_warning = warn
        return None, warn

def last_load_warning():
    return _last_load_warning

def _migrate(value, default):
    return value if isinstance(value, type(default)) else default

def load_settings() -> dict:
    global _last_load_warning
    _last_load_warning = None
    ensure_dirs()
    p = default_paths()["settings"]
    cfg = dict(DEFAULTS)
    data, warn = _read_json(p, "settings")
    if isinstance(data, dict):
        for k, v in data.items():
            if k in DEFAULTS:
                cfg[k] = _migrate(v, DEFAULTS[k])
            else:
                cfg[k] = v  # forward-compatible: keep unknown keys
    _restore_paths(cfg)
    return cfg

def save_settings(cfg: dict) -> None:
    # strip volatile/internal keys if ever present
    payload = {k: v for k, v in cfg.items() if not k.startswith("_")}
    # Paths inside the portable tree are stored relative to it, so moving the
    # folder does not leave the app pointing at the old location.
    import portable_paths as PP
    root = data_dir()
    for key in PATH_KEYS:
        if isinstance(payload.get(key), str):
            payload[key] = PP.encode(payload[key], root)
    view = payload.get("mod_build_view")
    if isinstance(view, dict):
        view = dict(view)
        if isinstance(view.get("source"), str):
            view["source"] = PP.encode(view["source"], root)
        payload["mod_build_view"] = view
    atomic_write_json(default_paths()["settings"], payload)

# ---------------- persistent extraction/export history (State/) ----------------

def load_state() -> dict:
    """Migrates legacy Cache/extract_state.json once (never overwrites newer State)."""
    ensure_dirs()
    p = default_paths()["state"]
    data, _warn = _read_json(p, "state")
    if isinstance(data, dict) and data.get("version") == STATE_VERSION:
        return data
    # 2026-11-01 (audit): a state file written by a NEWER build used to be
    # dropped silently and then overwritten by the next save, losing the
    # extraction/export history. Back it up first so nothing is destroyed.
    if isinstance(data, dict) and isinstance(data.get("version"), int) \
            and data["version"] > STATE_VERSION and p.exists():
        try:
            backup = p.with_name(p.stem + f".newer-v{data['version']}.json")
            if not backup.exists():
                shutil.copy2(p, backup)
        except OSError:
            pass
    legacy = default_paths()["cache"] / "extract_state.json"
    leg, _w2 = _read_json(legacy, "legacy state")
    migrated = isinstance(leg, dict)
    state = {"version": STATE_VERSION,
             "entries": leg if migrated else {},
             "migrated_from_cache": bool(migrated)}
    if migrated or not p.exists():
        try:
            atomic_write_json(p, state)
        except Exception:
            pass
    return state

def save_state(state: dict) -> None:
    state = dict(state)
    state["version"] = STATE_VERSION
    atomic_write_json(default_paths()["state"], state)
