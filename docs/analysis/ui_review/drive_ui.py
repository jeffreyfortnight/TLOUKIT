"""Drive the TLOUKIT UI headlessly and capture screenshots for the UX review.

Scratch tool for docs/analysis/ui_review. Uses its own data dir so the owner's
settings/caches are untouched.
"""
import os
import pathlib
import shutil
import sys
import time

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
SRC = ROOT / "src"
OUT = ROOT / "docs" / "analysis" / "ui_review"
DATA = OUT / "data"

OUT.mkdir(parents=True, exist_ok=True)
if not (DATA / "Cache").exists():
    (DATA / "Cache").mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "TLOUKIT_Data" / "Cache").glob("*"):
        try:
            shutil.copy2(f, DATA / "Cache" / f.name)
        except Exception:
            pass
if not (DATA / "Settings").exists():
    (DATA / "Settings").mkdir(parents=True, exist_ok=True)
    st = ROOT / "TLOUKIT_Data" / "Settings" / "settings.json"
    if st.exists():
        shutil.copy2(st, DATA / "Settings" / "settings.json")

os.environ["TLOUKIT_DATA_DIR"] = str(DATA)
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

from PySide6.QtCore import QTimer, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import ui_main  # noqa: E402

app = QApplication([])
w = ui_main.Main()
w.resize(1760, 1020)
w.show()

state = {"step": 0, "t0": time.time()}


def shot(name):
    p = OUT / name
    w.grab().save(str(p))
    print("shot", p, flush=True)


def wait_ready(cb, limit=90):
    def tick():
        if w.archives and not w.job:
            cb()
        elif time.time() - state["t0"] > limit:
            print("timeout waiting for scan", flush=True)
            cb()
        else:
            QTimer.singleShot(400, tick)

    QTimer.singleShot(400, tick)


def step1():
    print("archives", len(w.archives), "mods", len(w.mods_files), flush=True)
    print("presets", w.cmb_variant.count(), "characters", w.cmb_character.count(), flush=True)
    shot("01_assets.png")
    # pick Ellie in the character filter, then the Seattle preset
    try:
        idx = next(i for i in range(w.cmb_character.count())
                   if "ellie" in w.cmb_character.itemText(i).lower())
        w.cmb_character.setCurrentIndex(idx)
    except StopIteration:
        pass
    QTimer.singleShot(600, step2)


def step2():
    print("presets after filter", w.cmb_variant.count(), flush=True)
    names = [w.cmb_variant.itemText(i) for i in range(min(8, w.cmb_variant.count()))]
    print("first presets", names, flush=True)
    try:
        idx = next(i for i in range(w.cmb_variant.count())
                   if "seattle" in w.cmb_variant.itemText(i).lower()
                   and "shirt" in w.cmb_variant.itemText(i).lower())
    except StopIteration:
        idx = 1 if w.cmb_variant.count() > 1 else 0
    w.cmb_variant.setCurrentIndex(idx)
    QTimer.singleShot(1200, step3)


def step3():
    print("preset applied:", w.cmb_variant.currentText(), flush=True)
    shot("02_preset_selected.png")
    QTimer.singleShot(300, step4)


def step4():
    from export_dialog import ExportDialog
    labels = ["sp-common.psarc > actor97/ellie-seattle-tshirt.pak",
              "sp-common.psarc > actor97/ellie-seattle-tshirt-arms.pak",
              "sp-common.psarc > actor97/ellie-seattle-tshirt-legs.pak",
              "sp-common.psarc > actor97/ellie-skel.pak"]
    d = ExportDialog(w, [(None, None, l) for l in labels])
    d.set_blender(str(ROOT / "blender.exe"))
    d.resize(600, 780)
    d.show()
    QTimer.singleShot(500, lambda: (d.grab().save(str(OUT / "03_export_dialog.png")),
                                    print("shot export dialog", flush=True),
                                    d.close(), QTimer.singleShot(300, step5)))


def step5():
    w.workspace.setCurrentIndex(1)
    QTimer.singleShot(1500, step6)


def step6():
    shot("04_texture_browser.png")
    QTimer.singleShot(300, step7)


def step7():
    w.set_mode("Mods")
    QTimer.singleShot(1200, step8)


def step8():
    shot("05_mods_mode.png")
    w.set_mode("Game")
    print("done", flush=True)
    QTimer.singleShot(500, app.quit)


wait_ready(step1)
QTimer.singleShot(180000, app.quit)
app.exec()
