"""Screenshot harness: open TLOUKIT on a chosen workspace and grab it.

usage: python shot.py <out.png> <tab-name> [width] [height]
Runs against the source tree, with the real settings (so the game path and
exports are the ones the owner sees). Nothing is written outside <out.png>.
"""
import os
import pathlib
import sys

APP = pathlib.Path(__file__).resolve().parents[3] / "src" / "app"
sys.path.insert(0, str(APP))

out = pathlib.Path(sys.argv[1]).resolve()
tab = sys.argv[2] if len(sys.argv) > 2 else "Mod Build"
width = int(sys.argv[3]) if len(sys.argv) > 3 else 1720
height = int(sys.argv[4]) if len(sys.argv) > 4 else 1000

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

app = QApplication([])
import ui_main

w = ui_main.Main()
w.resize(width, height)
w.show()

state = {"done": False}


def pick():
    for i in range(w.workspace.count()):
        if w.workspace.tabText(i).replace("&", "") == tab:
            w.workspace.setCurrentIndex(i)
            break
    if os.environ.get("TLOUKIT_SHOT_OPEN_MOD"):
        QTimer.singleShot(600, open_first_mod)
        return
    QTimer.singleShot(2500, grab)


def open_first_mod():
    view = w.mod_build_view
    item = None
    for i in range(view.tree.topLevelItemCount()):
        group = view.tree.topLevelItem(i)
        if group.childCount():
            item = group.child(0)
            break
    if item is not None:
        view.tree.setCurrentItem(item)
        view._load_mod(item, open_pak=True)
    QTimer.singleShot(2500, grab)


def grab():
    if state["done"]:
        return
    state["done"] = True
    out.parent.mkdir(parents=True, exist_ok=True)
    w.grab().save(str(out))
    print("saved", out, w.size().width(), w.size().height())
    w.close()
    QTimer.singleShot(300, app.quit)


QTimer.singleShot(2500, pick)
QTimer.singleShot(30000, grab)
app.exec()
