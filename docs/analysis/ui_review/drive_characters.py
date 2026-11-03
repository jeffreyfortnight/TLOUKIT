"""Screenshot driver for the Characters workspace (review artifact)."""
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
SRC = ROOT / "src"
OUT = ROOT / "docs" / "analysis" / "ui_review"
DATA = OUT / "data"

os.environ["TLOUKIT_DATA_DIR"] = str(DATA)
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import ui_main  # noqa: E402

app = QApplication([])
w = ui_main.Main()
w.resize(1760, 1020)
w.show()
t0 = time.time()


def shot(name):
    p = OUT / name
    w.grab().save(str(p))
    print("shot", p, flush=True)


def wait_ready(cb, limit=90):
    def tick():
        if w.archives and not w.job:
            cb()
        elif time.time() - t0 > limit:
            print("timeout", flush=True)
            cb()
        else:
            QTimer.singleShot(400, tick)

    QTimer.singleShot(400, tick)


def step1():
    w.workspace.setCurrentIndex(0)
    print("tab:", w.workspace.tabText(w.workspace.currentIndex()), flush=True)
    cv = w.characters_view
    print("characters:", cv.tree.topLevelItemCount(), flush=True)
    shot("06_characters_empty.png")
    label = "Ellie — Seattle Tshirt"
    cv.select_label(label)
    QTimer.singleShot(1500, step2)


def step2():
    cv = w.characters_view
    print("selected:", cv.title.text(), "| parts:", cv.parts.topLevelItemCount(),
          "| materials:", cv.materials.topLevelItemCount(), flush=True)
    print("summary:", cv.summary.text(), flush=True)
    print("problems:", cv.problems.text()[:120], flush=True)
    shot("07_characters_selected.png")
    QTimer.singleShot(2500, step3)


def step3():
    shot("08_characters_preview.png")
    print("done", flush=True)
    QTimer.singleShot(300, app.quit)


wait_ready(step1)
QTimer.singleShot(120000, app.quit)
app.exec()
