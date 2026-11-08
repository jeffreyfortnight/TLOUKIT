"""Drive the Characters workspace: preview flags, part filter, screenshots."""
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
OUT = ROOT / "docs" / "analysis" / "ui_review"
os.environ["TLOUKIT_DATA_DIR"] = str(ROOT / "TLOUKIT_Data")
sys.path.insert(0, str(ROOT / "src" / "app"))
sys.path.insert(0, str(ROOT / "src" / "app" / "vendor"))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import ui_main  # noqa: E402

app = QApplication([])
w = ui_main.Main()
w.resize(1760, 1020)
w.show()
w.workspace.setCurrentIndex(0)
t0 = time.time()


def shot(name):
    w.grab().save(str(OUT / name))
    print("shot", name, flush=True)


def step1():
    if not w.archives or w.job:
        QTimer.singleShot(500, step1)
        return
    w.characters_view.select_label("Ellie — Intergalactic")
    QTimer.singleShot(7000, step2)


def step2():
    cv = w.characters_view
    print("status", dict(getattr(cv._viewer, "status", {})), flush=True)
    shot("10_preview_textured.png")
    cv.cb_textures.setChecked(False)
    QTimer.singleShot(1200, step3)


def step3():
    shot("11_preview_no_textures.png")
    w.characters_view.cb_textures.setChecked(True)
    w.characters_view.cb_bones.setChecked(True)
    QTimer.singleShot(1200, step4)


def step4():
    shot("12_preview_bones.png")
    w.characters_view.cb_bones.setChecked(False)
    parts = w.characters_view.parts
    if parts.topLevelItemCount():
        item = parts.topLevelItem(0)
        parts.itemClicked.emit(item, 0)
    QTimer.singleShot(1200, step5)


def step5():
    shot("13_preview_part_filter.png")
    print("done", flush=True)
    app.quit()


QTimer.singleShot(2500, step1)
QTimer.singleShot(180000, app.quit)
app.exec()
