"""Screenshots of the new Mod Build: project tree, import list, slots, bug 1."""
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


def items(kind=None):
    found = []
    for i in range(view.tree.topLevelItemCount()):
        group = view.tree.topLevelItem(i)
        for j in range(group.childCount()):
            item = group.child(j)
            data = item.data(0, Qt.UserRole) or {}
            if kind is None or data.get("kind") == kind:
                found.append(item)
    return found


def step1():
    print("projects:", [i.text(0) for i in items("project")])
    print("mods:", len(items("mod")))
    w.grab().save(str(out("ui_1_tree.png")))
    project = items("project")[0]
    view.tree.setCurrentItem(project)
    view._select_project(pathlib.Path(project.data(0, Qt.UserRole)["path"]))
    QTimer.singleShot(1200, step2)


def step2():
    w.grab().save(str(out("ui_2_imports.png")))
    print("import rows:", view.imports_table.rowCount())
    # open the nude mod, then its second pak (bug 1 scenario)
    nude = next(i for i in items("mod") if "nude" in i.text(0))
    view._load_mod(nude, open_pak=False)
    view.tree.setCurrentItem(nude)
    nude.setExpanded(True)
    print("nude paks:", nude.childCount())
    pak = nude.child(1)
    print("click pak:", pak.text(0))
    view._open_pak(pak)
    QTimer.singleShot(1200, step3)


def step3():
    print("crumb:", view.crumb.text())
    print("rows:", view.table.rowCount(), "materials:", len({r["material"] for r in view._rows}))
    w.grab().save(str(out("ui_3_slots.png")))
    # materials in the tree
    nude = next(i for i in items("mod") if "nude" in i.text(0))
    pak = nude.child(1)
    view._fill_materials(pak)
    pak.setExpanded(True)
    print("material children:", pak.childCount())
    if pak.childCount():
        view.tree.setCurrentItem(pak.child(0))
        view._open_pak(pak, material=pak.child(0).data(0, Qt.UserRole)["material"])
    QTimer.singleShot(1200, step4)


def step4():
    print("material crumb:", view.crumb.text(), "rows:", view.table.rowCount())
    w.grab().save(str(out("ui_4_material.png")))
    # bug 1: open MULTITEST, then click a pak of the nude mod again
    multi = next((i for i in items("mod") if "MULTITEST" in i.text(0)), None)
    if multi is not None:
        view._load_mod(multi, open_pak=True)
        print("after MULTITEST:", view._mod_path.name, view._pak_name)
        nude = next(i for i in items("mod") if "nude" in i.text(0))
        view._open_pak(nude.child(1))
        print("after nude pak:", view._mod_path.name, view._pak_name,
              view.crumb.text())
    w.close()
    app.quit()


QTimer.singleShot(2500, step1)
QTimer.singleShot(25000, app.quit)
app.exec()
