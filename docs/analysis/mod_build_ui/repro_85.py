"""Reproduce the 'wrong mod's texture' report on the real mods."""
import pathlib
import sys

APP = pathlib.Path(__file__).resolve().parents[3] / "src" / "app"
sys.path.insert(0, str(APP))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

app = QApplication([])
import ui_main

w = ui_main.Main()
w.resize(1600, 950)
w.show()
view = w.mod_build_view
w.workspace.setCurrentWidget(view)


def find_mod(name):
    for i in range(view.tree.topLevelItemCount()):
        group = view.tree.topLevelItem(i)
        for j in range(group.childCount()):
            item = group.child(j)
            data = item.data(0, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.UserRole) or {}
            if pathlib.Path(str(data.get("path", ""))).name == name:
                return item
    return None


def step1():
    item = find_mod("MULTITEST.psarc.disabled")
    print("MULTITEST item:", bool(item))
    view._load_mod(item, open_pak=True)
    print("after MULTITEST:", view._mod_path.name, view._pak_name,
          view.mat_combo.currentData(), view.table.rowCount())
    QTimer.singleShot(800, step2)


def step2():
    item = find_mod("ellie_nude_vanilla.psarc")
    print("nude item:", bool(item))
    view._load_mod(item, open_pak=False)
    print("after nude load:", view._mod_path.name, view._pak_name,
          view.mat_combo.currentData(), view.table.rowCount())
    pak_item = item.child(0)
    print("child:", pak_item.text(0), pak_item.data(0, 0x0100))
    view._open_pak(pak_item)
    print("after nude pak:", view._mod_path.name, view._pak_name,
          view.mat_combo.currentData(), view.table.rowCount(),
          len(view._rows))
    print("materials:", [view.mat_combo.itemData(i) for i in range(view.mat_combo.count())][:3])
    QTimer.singleShot(500, step3)


def step3():
    w.grab().save(str(pathlib.Path(__file__).with_name("repro85.png")))
    print("saved repro85.png")
    w.close()
    app.quit()


QTimer.singleShot(2500, step1)
QTimer.singleShot(20000, app.quit)
app.exec()
