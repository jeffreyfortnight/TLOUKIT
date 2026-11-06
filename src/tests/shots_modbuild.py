"""Offscreen screenshots of the Mod Build workspace at two real window sizes.

Used for the 2026-11-06 UI review: measure what the owner sees instead of
trusting sizeHints. Never touches the game, never scans archives.

    python tests/shots_modbuild.py [out_dir]
"""
import os
import pathlib
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_QPA_FONTDIR"] = r"C:\Windows\Fonts"
os.environ["TLOUKIT_DATA_DIR"] = r"C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data"

SRC = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))

from PySide6.QtWidgets import QApplication  # noqa: E402

import ui_main  # noqa: E402

OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else SRC.parent / "screenshots" / "_review")
OUT.mkdir(parents=True, exist_ok=True)

ui_main.Main.initial_scan = lambda *a, **k: None
ui_main.Main.maybe_auto_index = lambda *a, **k: None

app = QApplication.instance() or QApplication([])
win = ui_main.Main()
win.show()
for _ in range(20):
    app.processEvents()

view = win.modbuild if hasattr(win, "modbuild") else None
title = "Mod Build"
for i in range(win.workspace.count()):
    if win.workspace.tabText(i) == title:
        win.workspace.setCurrentIndex(i)
        break
for _ in range(20):
    app.processEvents()


def shot(tag, w, h):
    win.resize(w, h)
    for _ in range(30):
        app.processEvents()
    path = OUT / ("modbuild_%s.png" % tag)
    win.grab().save(str(path))
    print("saved", path, win.size().width(), "x", win.size().height())


for tag, size in (("1440x880", (1440, 880)),
                  ("1560x920", (1560, 920)),
                  ("1280x720", (1280, 720))):
    shot(tag, *size)

# Real numbers, not impressions: overflow of every table and whether the
# build box is reachable without scrolling at each height.
from PySide6.QtWidgets import QTableWidget, QScrollArea  # noqa: E402

mb = win.workspace.currentWidget()
print("current:", type(mb).__name__)
print("window minimum width:", win.minimumSizeHint().width())
for table in mb.findChildren(QTableWidget):
    hdr = table.horizontalHeader()
    needed = sum(hdr.sectionSize(i) for i in range(hdr.count()))
    sb = table.horizontalScrollBar()
    print("table %-14s cols=%d needed=%d viewport=%d scrollbar=%s" % (
        table.objectName() or "?", hdr.count(), needed,
        table.viewport().width(), "visible" if sb.isVisible() else "no"))
for area in mb.findChildren(QScrollArea):
    inner = area.widget()
    print("scrollarea inner=%dx%d viewport=%dx%d vbar=%s hbar=%s" % (
        inner.width(), inner.height(), area.viewport().width(),
        area.viewport().height(),
        "visible" if area.verticalScrollBar().isVisible() else "no",
        "visible" if area.horizontalScrollBar().isVisible() else "no"))
box = mb.btn_build.parentWidget()
print("window height=%d, build box global bottom=%d (visible=%s), "
      "build button visible=%s" % (
          win.height(),
          box.mapTo(win, box.rect().bottomLeft()).y() + box.height(),
          box.isVisible(), mb.btn_build.isVisibleTo(win)))
print("middle page:", type(mb.stack.currentWidget()).__name__,
      "page height", mb.stack.currentWidget().height())
