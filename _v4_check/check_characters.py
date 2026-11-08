"""Live check of the Characters "clear selection" action.

Owner report: a restored outfit filled the preview and the inspector, and there
was no visible way back to an empty workspace.
"""
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
DATA = ROOT / "_v4_check" / "data"
SHOTS = ROOT / "_v4_check" / "shots"

os.environ["TLOUKIT_DATA_DIR"] = str(DATA)
sys.path.insert(0, str(ROOT / "src" / "app"))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ui_main import Main

app = QApplication([])
window = Main()
window.resize(1400, 900)
window.show()
window.workspace.setCurrentIndex(0)
view = window.characters_view
state = {}


def phase1():
    view.reload()
    variants = view._variants
    state["variants"] = len(variants)
    if variants:
        variant = variants[0]
        view.select_label(variant.label, apply=False, reveal=True)
        state["selected"] = variant.label
        state["title_after_select"] = view.title.text()
        state["btn_clear_enabled_after_select"] = view.btn_clear.isEnabled()
        window.grab().save(str(SHOTS / "10_characters_selected.png"))
    QTimer.singleShot(800, phase2)


def phase2():
    state["btn_clear_enabled_before_click"] = view.btn_clear.isEnabled()
    view.btn_clear.click()
    state["title_after_clear"] = view.title.text()
    state["subtitle_after_clear"] = view.subtitle.text()
    state["btn_clear_enabled_after_clear"] = view.btn_clear.isEnabled()
    state["btn_export_enabled_after_clear"] = view.btn_export.isEnabled()
    state["placeholder_shown"] = view.stack.currentWidget() is view.placeholder_box
    state["current_is_none"] = view._current is None
    state["variant_selected_in_cfg"] = window.cfg.get("variant_selected")
    window.grab().save(str(SHOTS / "11_characters_cleared.png"))
    (ROOT / "_v4_check" / "characters.json").write_text(
        json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    window.close()
    app.quit()


QTimer.singleShot(2500, phase1)
app.exec()
