"""Screenshots/checks of the 05.11 round: import materials, live sizes, state."""
import pathlib
import sys

APP = pathlib.Path(__file__).resolve().parents[3] / "src" / "app"
sys.path.insert(0, str(APP))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt

app = QApplication([])
import ui_main

w = ui_main.Main()
w.resize(1720, 1000)
w.show()
view = w.mod_build_view
w.workspace.setCurrentWidget(view)
out = pathlib.Path(__file__).with_name


def find_project(name):
    for i in range(view.tree.topLevelItemCount()):
        group = view.tree.topLevelItem(i)
        for j in range(group.childCount()):
            item = group.child(j)
            data = item.data(0, Qt.UserRole) or {}
            if data.get("kind") == "project" and name in (data.get("path") or ""):
                return item
    return None


def step1():
    project = find_project("Ellie_Ellie")
    print("project:", bool(project))
    if project:
        view._select_project(pathlib.Path(project.data(0, Qt.UserRole)["path"]))
        project.setExpanded(True)
    QTimer.singleShot(1200, step2)


def step2():
    # expand the imports folder and the first import
    found = []

    def walk(item):
        data = item.data(0, Qt.UserRole) or {}
        if data.get("kind") == "folder" and data.get("role") == "imports":
            found.append(item)
        for k in range(item.childCount()):
            walk(item.child(k))

    for i in range(view.tree.topLevelItemCount()):
        walk(view.tree.topLevelItem(i))
    imports = found[0] if found else None
    print("imports folder:", bool(imports))
    if imports and imports.childCount():
        imp = imports.child(0)
        imports.setExpanded(True)
        view._fill_import_materials(imp)
        imp.setExpanded(True)
        print("materials:", imp.childCount(),
              [imp.child(k).text(0) for k in range(min(3, imp.childCount()))])
        if imp.childCount() and imp.child(0).childCount():
            view._show_glb_map(imp.child(0).child(0).data(0, Qt.UserRole))
            print("map shown:", view.slot_info.text().replace("\n", " | "))
    QTimer.singleShot(1200, step3)


def step3():
    w.grab().save(str(out("v2_import_materials.png")))
    # now a mod pak: check source sizes
    nude = None
    for i in range(view.tree.topLevelItemCount()):
        group = view.tree.topLevelItem(i)
        for j in range(group.childCount()):
            item = group.child(j)
            data = item.data(0, Qt.UserRole) or {}
            if data.get("kind") == "mod" and "nude" in item.text(0):
                nude = item
    if nude is not None:
        view._load_mod(nude, open_pak=True)
        rows = view._rows
        placeholders = [r for r in rows if r.get("placeholder")]
        print("slots:", len(rows), "placeholders:", len(placeholders))
        for r in rows[:4]:
            print("  %-26s pak %dx%d source %dx%d" % (r["label"], r["width"], r["height"],
                                                      r["source_width"], r["source_height"]))
    QTimer.singleShot(1500, step4)


def step4():
    w.grab().save(str(out("v2_slot_sizes.png")))
    # state round trip
    view.tree.setColumnWidth(0, 240)
    view.table.setColumnWidth(1, 300)
    before = view.state()
    print("state keys:", sorted(before))
    print("expanded:", len(before["expanded"]))
    w.close()
    app.quit()


QTimer.singleShot(2500, step1)
QTimer.singleShot(30000, app.quit)
app.exec()
