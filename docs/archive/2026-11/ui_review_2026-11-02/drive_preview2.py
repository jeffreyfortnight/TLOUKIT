"""Check preview quality, loading state, placeholder action and export progress."""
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
    shot("15_quality.png")
    w.characters_view.select_label("Ellie — Epilogue")
    QTimer.singleShot(1500, step3)


def step3():
    shot("16_no_preview.png")
    cv = w.characters_view
    cv.recipe.setCurrentIndex(1)  # Game-ready GLB (faster than a .blend)
    cv._export()
    QTimer.singleShot(4000, step4)


def step4():
    shot("17_export_progress.png")
    QTimer.singleShot(4000, step5)


def step5():
    if w.job is not None:
        QTimer.singleShot(2000, step5)
        return
    QTimer.singleShot(2500, step6)


def step6():
    shot("18_after_export.png")
    print("done", flush=True)
    app.quit()


QTimer.singleShot(2500, step1)
QTimer.singleShot(300000, app.quit)
app.exec()
