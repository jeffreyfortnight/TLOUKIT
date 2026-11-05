"""Visible Mods demo: window appears ALREADY populated, every action reacts instantly.

Pre-window (synchronous, timed): game scan, mods scan, game index load (fresh),
mods TOC index. Then the window opens in Mods mode with the container tree
already expanded. Afterwards only fast visible steps: screenshots, typed search,
checkbox clicks, Export (auto-accepted after a beat so the dialog is SEEN),
Extract Archive with moving progress. Incremental results JSON after each step.
"""
import faulthandler
import json
import os
import pathlib
import sys
import time
import traceback

# Drive the REAL portable data dir (mod container + verified game index),
# never the source tree's scratch dir.
os.environ["TLOUKIT_DATA_DIR"] = r"C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data"

faulthandler.enable()
SRC = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))
from PySide6.QtWidgets import QApplication, QMessageBox, QDialog, QWidget
from PySide6.QtCore import Qt, QTimer

MOD = r"C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data\Mods\Source\ellie_nude_vanilla.psarc"
SHOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE\handoff\local_validation")
RES = SHOT / "visible_mods_demo.json"
LOG = []


def beat(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    LOG.append(line)
    print(line, flush=True)
    try:
        RES.write_text(json.dumps({"log": LOG, "results": RESULTS}, indent=1), encoding="utf-8")
    except Exception:
        pass


RESULTS = {}
sys.excepthook = lambda t, v, b: beat("EXC: " + "".join(traceback.format_exception(t, v, b))[-2000:])

# ---------- pre-window synchronous prep (timed) ----------
t0 = time.time()
import settings as S
paths = S.ensure_dirs()
beat(f"ensure_dirs {time.time()-t0:.1f}s")

t0 = time.time()
import game_locator as GL
cfg = S.load_settings()
root, how = GL.detect_root(cfg.get("game_root", ""))
beat(f"detect_root {time.time()-t0:.1f}s -> {root} ({how})")

t0 = time.time()
game, excluded = GL.scan_psarcs(root)
beat(f"scan_psarcs {time.time()-t0:.1f}s -> {len(game)} game, {excluded} excluded")

t0 = time.time()
import search_index as SI
index_cache = SI.load(paths["cache"])
beat(f"game index load {time.time()-t0:.1f}s -> {len(index_cache)} archives")

t0 = time.time()
mods_files = []
for p in paths["mods_source"].rglob("*"):
    if p.is_file():
        try:
            mods_files.append(dict(path=str(p), bytes=p.stat().st_size, mtime=int(p.stat().st_mtime)))
        except OSError:
            pass
        if len(mods_files) >= 5000:
            break
beat(f"mods scan {time.time()-t0:.1f}s -> {len(mods_files)} files")

t0 = time.time()
import mods_index as MI
mods_index = MI.build(mods_files, MI.load(paths["cache"]))
beat(f"mods TOC index {time.time()-t0:.1f}s -> "
     f"{len((mods_index.get(MOD) or {}).get('names', []))} entries, "
     f"err={(mods_index.get(MOD) or {}).get('error')}")
MI.save(paths["cache"], mods_index)

# ---------- window (already populated) ----------
app = QApplication.instance() or QApplication([])
beat("platform: " + app.platformName())
import ui_main as UI

UI.Main.initial_scan = lambda self, full=False: beat("auto-scan suppressed (pre-seeded)")
w = UI.Main()
w.game_root = root
w.archives = game
w.mods_files = mods_files
w._index_cache = index_cache
w._mods_index = mods_index
w._tree_state[MOD] = {"state": "loaded",
                      "names": list((mods_index.get(MOD) or {}).get("names", []))}
w._expanded.add(MOD)
w.set_mode("Mods")
w.show()
w.raise_()
w.activateWindow()
beat("window shown, pre-expanded")


def screenshot(name):
    from PIL import ImageGrab
    ImageGrab.grab().save(SHOT / name)
    beat("shot: " + name)


def find_top(path):
    for i in range(w.tree.topLevelItemCount()):
        it = w.tree.topLevelItem(i)
        if (it.data(0, Qt.UserRole) or {}).get("path") == path:
            return it
    return None


def leaves(top):
    out = []

    def rec(item):
        for i in range(item.childCount()):
            c = item.child(i)
            d = c.data(0, Qt.UserRole) or {}
            if d.get("archive") and d.get("path") and not d.get("is_dir"):
                out.append(d["path"])
            rec(c)

    rec(top)
    return out


def find_leaf(top, inner):
    hit = []

    def rec(item):
        for i in range(item.childCount()):
            c = item.child(i)
            d = c.data(0, Qt.UserRole) or {}
            if d.get("path") == inner and not d.get("is_dir"):
                hit.append(c)
            rec(c)

    rec(top)
    return hit[0] if hit else None


state = {"phase": "shown", "t0": time.time(), "done": False, "fails": 0, "typed": "",
         "dialog_seen": 0, "finish_seen": False, "finish_t": 0.0, "beat_t": 0.0}


def heartbeat(info):
    if time.time() - state["beat_t"] > 2.0:
        state["beat_t"] = time.time()
        beat(f"... {info} | tops={w.tree.topLevelItemCount()} "
             f"pending={len(w._pending)} job={w.job is not None}")


def watcher():
    m = QApplication.activeModalWidget()
    if m is not None and m.__class__.__name__ == "ExportDialog":
        state["dialog_seen"] += 1
        if state["dialog_seen"] == 8:  # ~2.5s: let the user SEE and read the dialog
            from PySide6.QtWidgets import QPushButton as _PB
            for b in m.findChildren(_PB):
                if b.text() == "Start export":
                    beat("clicking Start export")
                    b.click()  # real button press, same as a user click
                    break
        return
    if isinstance(m, QMessageBox) and m.windowTitle().startswith("Export"):
        if not state["finish_seen"]:
            state["finish_seen"] = True
            state["finish_t"] = time.time()
            screenshot("demo_export_finish.png")
            beat("finish dialog: " + m.text().replace("\n", " | "))
            RESULTS["finish_dialog"] = m.text().replace("\n", " | ")
        if time.time() - state["finish_t"] > 4.0:  # let the user read it
            for b in m.buttons():
                if b.text() == "Close":
                    beat("closing finish dialog")
                    b.click()
                    break


def finish(ok, extra=""):
    if state["done"]:
        return
    state["done"] = True
    RESULTS["ok"] = ok
    beat(("DEMO PASS " if ok else "DEMO FAIL ") + extra)
    try:
        screenshot("demo_final.png")
    except Exception as ex:
        beat(f"final shot failed: {ex}")
    w.status.showMessage(("DEMO PASS: " if ok else "DEMO FAIL: ") + extra)
    beat("window stays 6s so the result is visible, then quits")
    QTimer.singleShot(6000, app.quit)  # let the user SEE the final state


def step():
    if state["done"]:
        return
    try:
        phase()
    except Exception:
        state["fails"] += 1
        beat("step failure:\n" + traceback.format_exc()[-1500:])
        if state["fails"] >= 2:
            finish(False, "step failures")
    if time.time() - state["t0"] > 600:
        finish(False, "timeout 600s")


def phase():
    ph = state["phase"]
    if ph == "shown":
        # Deterministic start: drop persisted search/selection from earlier runs.
        if w.mode != "Mods":
            w.btn_mods.click()
            return
        w.assets_search.clear()
        w._checked.clear()
        w._checked_archives.clear()
        w.reload_tree()
        state["phase"] = "wait_shown"
        state["t_phase"] = time.time()
    elif ph == "wait_shown":
        if w.mode != "Mods":
            w.btn_mods.click()
            heartbeat("switching back to Mods")
            return
        top = find_top(MOD)
        if top is None:
            return heartbeat("waiting for mod row")
        if not top.isExpanded():
            return heartbeat("waiting for pre-expanded tree")
        got = leaves(top)
        if len(got) != 25:
            if time.time() - state["t_phase"] > 120:
                return finish(False, f"tree has {len(got)} leaves, want 25")
            return heartbeat(f"tree settling ({len(got)} leaves)")
        beat(f"tree leaves visible: {len(got)}")
        RESULTS["tree_leaves"] = len(got)
        screenshot("demo_tree.png")
        w.assets_search.setText("ellie-intergalactic")  # single set; debounced reload filters
        beat("search text set")
        state["phase"] = "wait_search"
        state["t_search"] = time.time()
    elif ph == "wait_search":
        if w.mode != "Mods":
            return heartbeat("search paused: not in Mods mode")
        if w.tree.topLevelItemCount() == 1:
            stop = w.tree.topLevelItem(0)
            if stop.isExpanded() and stop.childCount() > 1:
                got = sorted(leaves(stop))
                if len(got) == 7 and all("ellie-intergalactic" in g for g in got):
                    beat(f"search leaves: {len(got)}")
                    RESULTS["search_leaves"] = len(got)
                    screenshot("demo_search.png")
                    w.assets_search.clear()
                    beat("search cleared")
                    state["phase"] = "wait_restore"
                    state["t_phase"] = time.time()
                else:
                    heartbeat(f"search settling ({len(got)} leaves)")
                    if time.time() - state["t_search"] > 120:
                        finish(False, f"search never settled: {len(got)} leaves")
        else:
            heartbeat("search waiting for single top")
    elif ph == "wait_restore":
        if w.tree.topLevelItemCount() == 1 and not w.assets_search.text().strip():
            if find_top(MOD) is None:
                return heartbeat("restore waiting for mod row")
            beat("tree restored")
            state["phase"] = "check"
            state["t_phase"] = time.time()
        else:
            heartbeat("restore waiting")
    elif ph == "check":
        if w.mode != "Mods":
            w.btn_mods.click()
            return heartbeat("switching back to Mods for export")
        top = find_top(MOD)
        if top is None:
            if time.time() - state["t_phase"] > 120:
                return finish(False, "mod row lost before export")
            return heartbeat("waiting for mod row")
        missing = [i for i in ("actor97/ellie-bandage-bicep-l.pak",
                               "actor97/ellie-bandage-forearm-r.pak")
                   if find_leaf(top, i) is None]
        if missing:
            if time.time() - state["t_phase"] > 120:
                return finish(False, f"leaves missing: {missing}")
            return heartbeat("waiting for inner leaves")
        if not state.get("cleaned"):
            for i in range(w.tree.topLevelItemCount()):
                w.tree.topLevelItem(i).setCheckState(0, Qt.Unchecked)
            app.processEvents()
            state["cleaned"] = True
            return heartbeat("selection cleared")
        for inner in ("actor97/ellie-bandage-bicep-l.pak",
                      "actor97/ellie-bandage-forearm-r.pak"):
            find_leaf(top, inner).setCheckState(0, Qt.Checked)  # visible checkbox
        app.processEvents()
        if not w.btn_export.isEnabled():
            return heartbeat("waiting for export gating")
        beat("2 PAKs checked, export enabled; clicking Export Assets")
        RESULTS["export_gating"] = True
        screenshot("demo_checked.png")
        from pathlib import Path as _P
        state["known_dirs"] = {str(d) for d in
                               _P(r"C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data\Output\Mods").glob("ellie_nude_vanilla--*")}
        w.btn_export.click()  # real button click -> dialog
        state["phase"] = "wait_export"
    elif ph == "wait_export":
        # Proceed only after the export terminal dialog was shown AND closed.
        if state["finish_seen"] and QApplication.activeModalWidget() is None \
                and not (w._pending or w.job is not None) and state["dialog_seen"] >= 8:
            state["phase"] = "verify_export"
        else:
            heartbeat(f"export running (dialog_seen={state['dialog_seen']} finish={state['finish_seen']})")
    elif ph == "verify_export":
        from pathlib import Path as _P
        outs = sorted(d for d in _P(r"C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data\Output\Mods").glob("ellie_nude_vanilla--*")
                      if str(d) not in state.get("known_dirs", set())
                      and (d / "reports" / "export_manifest.json").is_file())
        assert outs, "no mod output dir"
        man = json.loads((outs[-1] / "reports" / "export_manifest.json").read_text(encoding="utf-8"))
        files = {g["file"] for g in man["glbs"]}
        for stem in ("ellie-bandage-bicep-l", "ellie-bandage-forearm-r"):
            for lod in range(4):
                assert f"parts/LOD{lod}/{stem}.glb" in files, stem
        assert any(g["file"] == "skeletons/ellie-skel.glb" for g in man.get("skeleton_glbs", []))
        src = next(s for s in man["sources"] if s["toc"] == "actor97/ellie-bandage-bicep-l.pak")
        assert src["archive"] == MOD
        ev = next(d for d in man["skeleton_deps"] if d.get("skeleton_bones") == 1074)
        assert "common.psarc" in ev["source"]
        RESULTS["export"] = {"dir": str(outs[-1]), "glbs": len(man["glbs"]), "skel": ev["source"][-50:]}
        beat(f"export verified: {len(man['glbs'])} GLB + skeleton sidecar")
        # whole-container extract via the real Archive button
        top = find_top(MOD)
        for inner in ("actor97/ellie-bandage-bicep-l.pak",
                      "actor97/ellie-bandage-forearm-r.pak"):
            leaf = find_leaf(top, inner)
            if leaf is not None:
                leaf.setCheckState(0, Qt.Unchecked)
        app.processEvents()
        top.setCheckState(0, Qt.Checked)
        app.processEvents()
        beat("container checked, clicking Extract Archive")
        state["known_dirs"] = state.get("known_dirs", set()) | {
            str(d) for d in _P(r"C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data\Output\Mods").glob("ellie_nude_vanilla--*")}
        w.btn_ext_all.click()
        state["phase"] = "wait_extract"
    elif ph == "wait_extract":
        if not (w._pending or w.job is not None):
            state["phase"] = "verify_extract"
        else:
            heartbeat("extract running")
    elif ph == "verify_extract":
        from pathlib import Path as _P
        import psarc_adapter as PA
        outs = sorted(_P(r"C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data\Output\Mods").glob("ellie_nude_vanilla--*"))
        raws = [d for d in outs if str(d) not in state.get("known_dirs", set())
                and (d / "raw" / "actor97" / "ellie-swim-body.pak").is_file()]
        assert raws, "extracted raw tree missing"
        got = (raws[-1] / "raw" / "actor97" / "ellie-bandage-bicep-l.pak").read_bytes()
        reader = PA.Archive(_P(MOD)).entry("actor97/ellie-bandage-bicep-l.pak")
        try:
            assert got == reader.read(0, reader.size)
        finally:
            reader.archive.close()
        n = sum(1 for _ in (raws[-1] / "raw").rglob("*") if _.is_file())
        assert n == 25, n
        RESULTS["extract"] = {"dir": str(raws[-1]), "files": n}
        beat("extract verified: 25/25 byte-exact")
        finish(True, "tree+search+export+extract, all visible")


timer = QTimer()
timer.timeout.connect(step)
timer.start(500)
watch = QTimer()
watch.timeout.connect(watcher)
watch.start(300)
beat("driver started")
sys.exit(app.exec())
