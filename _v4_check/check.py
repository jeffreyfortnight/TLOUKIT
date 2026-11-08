"""Live check of the Mod Build open-intent fix.

Scenario that used to break (owner report, 2026-11-07): a branch was open in
the tree, the user built a mod, the new mod opened — and two seconds later the
editor switched to the old branch by itself.

Here the build itself is replaced by its completion handler (a real build needs
the game and Blender), but everything after it is the real app: the real tree,
the real background reads, the real editor. The "old branch" is a 178 MB mod so
its read finishes clearly after the build result.
"""
import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
DATA = ROOT / "_v4_check" / "data"
SHOTS = ROOT / "_v4_check" / "shots"
BUILT = DATA / "Mods" / "Source" / "built.psarc"
SLOW = DATA / "Mods" / "Source" / "slow.psarc"

os.environ["TLOUKIT_DATA_DIR"] = str(DATA)
sys.path.insert(0, str(ROOT / "src" / "app"))
if os.environ.get("V4_OLD"):
    # Run the exact same scenario against the module from the previous commit.
    # App modules insert their own folder at sys.path[0] while importing, so
    # path shadowing is unreliable: register the old file in sys.modules
    # instead, before ui_main asks for it.
    import importlib.util

    _spec = importlib.util.spec_from_file_location(
        "mod_build_view", ROOT / "_v4_check" / "oldmod" / "mod_build_view.py")
    _old = importlib.util.module_from_spec(_spec)
    sys.modules["mod_build_view"] = _old
    _spec.loader.exec_module(_old)

print("V4_OLD:", os.environ.get("V4_OLD"), "| path0:", sys.path[0])
import settings as S
S.ensure_dirs()
# A branch was left open in a previous session.
(DATA / "Settings" / "settings.json").write_text(json.dumps({
    "workspace": "modbuild",
    "characters_seen": True,
    "mod_build_view": {"expanded": ["mod|%s" % SLOW]},
}, indent=2), encoding="utf-8")

if os.environ.get("V4_SLOW"):
    # Deterministic latency: the real read of a 178 MB mod takes a second or
    # two on a warm cache, which is not always enough to land inside the race
    # window. Only the disk latency is emulated here; the app is untouched.
    import game_mod as GM
    _real_read_mod_paks = GM.read_mod_paks

    def _slow_read_mod_paks(path):
        if pathlib.Path(path).name == "slow.psarc":
            time.sleep(3.0)
        return _real_read_mod_paks(path)

    GM.read_mod_paks = _slow_read_mod_paks

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ui_main import Main
import mod_build_view as _MB
print("MODULE:", _MB.__file__)

app = QApplication([])
window = Main()
window.resize(1400, 900)
window.show()
window.workspace.setCurrentIndex(2)
view = window.mod_build_view

samples = []
activations = []
started = [0.0]

_original_activate = getattr(view, "_activate_mod", None)


def _spy(token, item, path, entries, pak=None, material=None):
    activations.append({"token": token, "seq": view._open_seq,
                        "path": pathlib.Path(path).name,
                        "entries": None if entries is None else len(entries),
                        "item_alive": None if item is None else view._item_alive(item)})
    return _original_activate(token, item, path, entries, pak, material)


if _original_activate is not None:
    view._activate_mod = _spy

_original_read = view._read_mod
reads = []


def _read_spy(path, callback, **kwargs):
    reads.append(pathlib.Path(path).name)
    return _original_read(path, callback, **kwargs)


view._read_mod = _read_spy

_original_set = view._set_mod
set_calls = []


def _set_spy(path, entries):
    set_calls.append({"t": round(time.monotonic() - started[0], 2),
                      "mod": pathlib.Path(path).name})
    return _original_set(path, entries)


view._set_mod = _set_spy

_original_refresh = view.refresh_all
refresh_calls = []


def _refresh_spy():
    refresh_calls.append(round(time.monotonic() - started[0], 2))
    return _original_refresh()


view.refresh_all = _refresh_spy

done_calls = []
if hasattr(view, "_load_mod_done"):
    _orig_done = view._load_mod_done

    def _done_spy(item, path, entries, open_pak):
        alive = view._item_alive(item)
        data = (item.data(0, Qt.UserRole) or {}) if alive else {}
        done_calls.append({"path": pathlib.Path(path).name,
                           "entries": None if entries is None else len(entries),
                           "alive": alive,
                           "same": str(data.get("path", "")).casefold() == str(path).casefold(),
                           "open_pak": open_pak})
        return _orig_done(item, path, entries, open_pak)

    view._load_mod_done = _done_spy


def sample(tag):
    samples.append({
        "tag": tag,
        "t": round(time.monotonic() - started[0], 2),
        "open_mod": pathlib.Path(view._mod_path).name if view._mod_path else None,
        "pak": view._pak_name,
        "file_box": (view.file_info.text().splitlines() or [""])[0],
        "table_rows": view.table.rowCount(),
        "reads_in_flight": sorted(pathlib.Path(p).name for p in view._reading),
        "jobs": len(view._mod_read_jobs),
        "expanded": view._expanded_keys(),
        "status": view.status.text(),
    })


def phase1():
    started[0] = time.monotonic()
    if view.tree.topLevelItemCount() == 0:      # the workspace never filled
        view.refresh_all()
    sample("after_refresh")
    view.on_build_finished({"mod": str(BUILT), "targets": [("pak", 1)],
                            "mod_bytes": BUILT.stat().st_size,
                            "submesh": "submesh 1"})
    sample("right_after_build")
    window.grab().save(str(SHOTS / "01_after_build.png"))
    QTimer.singleShot(1500, phase2)


def phase2():
    sample("after_1_5s")
    window.grab().save(str(SHOTS / "02_after_1_5s.png"))
    QTimer.singleShot(3000, phase3)


def phase3():
    sample("after_4_5s")
    window.grab().save(str(SHOTS / "03_after_4_5s.png"))
    (ROOT / "_v4_check" / ("result_old.json" if os.environ.get("V4_OLD")
                           else "result.json")).write_text(
        json.dumps({"samples": samples, "activations": activations,
                    "reads_requested": reads, "set_calls": set_calls, "refresh_calls": refresh_calls, "done_calls": done_calls,
                    "log": list(window._log_lines)},
                   indent=2, ensure_ascii=False), encoding="utf-8")
    window.close()
    app.quit()


QTimer.singleShot(1500, phase1)
app.exec()
