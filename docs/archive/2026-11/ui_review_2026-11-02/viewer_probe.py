"""Render the exported GLB in the real viewer and report colour statistics."""
import os
import pathlib
import sys

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
os.environ["TLOUKIT_DATA_DIR"] = str(ROOT / "TLOUKIT_Data")
sys.path.insert(0, str(ROOT / "src" / "app"))
sys.path.insert(0, str(ROOT / "src" / "app" / "vendor"))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout  # noqa: E402

from model_viewer import ModelViewer  # noqa: E402

GLB = sys.argv[1]
OUT = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "analysis" / "ui_review" / "viewer.png"

app = QApplication([])
w = QWidget()
w.resize(700, 800)
lay = QVBoxLayout(w)
v = ModelViewer(w)
lay.addWidget(v)
w.show()
v.load_glb(GLB)
state = {"n": 0}


def check():
    st = dict(v.status)
    if st.get("error"):
        print("ERROR", st["error"], flush=True)
        app.quit()
        return
    if st.get("frames", 0) >= 1:
        v.canvas.update(); app.processEvents()
        img = v.canvas.grabFramebuffer()
        img.save(str(OUT))
        colors = set()
        for y in range(0, img.height(), 3):
            for x in range(0, img.width(), 3):
                c = img.pixelColor(x, y)
                if abs(c.red() - 19) < 6 and abs(c.green() - 22) < 6:
                    continue  # background
                colors.add((c.red() // 8, c.green() // 8, c.blue() // 8))
        print("FRAMES", st.get("frames"), "unique_colors", len(colors), "saved", OUT, flush=True)
        app.quit()
        return
    state["n"] += 1
    if state["n"] > 120:
        print("TIMEOUT", st, flush=True)
        app.quit()
        return
    QTimer.singleShot(500, check)


QTimer.singleShot(1500, check)
app.exec()
