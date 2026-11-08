"""Every control the owner can see must be labelled, wired and safe to press.

The owner's standing goal is an interface with no dead or redundant controls.
Code review cannot prove that: a button can be added with no slot, get a text
that promises something else, or crash when pressed with nothing selected.
These two tests make the window itself answer the question.

test_inventory  every visible button/checkbox/combo/edit in every workspace has
                a label, and every visible button has a receiver.
test_click_every_button
                presses every visible enabled button with every dialog
                cancelled; a slot that raises (or a traceback printed by Qt)
                fails the test.
"""
import sys
import traceback
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))

INTERNAL = ("qt_", "ScrollLeft", "ScrollRight")
# Signals that make a button do something. A visible button with none of these
# receivers is dead UI.
TRIGGERS = ("clicked(bool)", "toggled(bool)", "pressed()", "released()")


@pytest.fixture()
def window(monkeypatch, tmp_path):
    monkeypatch.setenv("TLOUKIT_DATA_DIR", str(tmp_path))
    from PySide6.QtWidgets import QApplication
    import ui_main

    app = QApplication.instance() or QApplication([])
    # No scan: the test must not look for a game installation.
    monkeypatch.setattr(ui_main.Main, "initial_scan", lambda *a, **k: None)
    monkeypatch.setattr(ui_main.Main, "maybe_auto_index", lambda *a, **k: None)
    w = ui_main.Main()
    w.resize(1400, 860)
    w.show()
    app.processEvents()
    try:
        yield app, w
    finally:
        for _ in range(20):
            app.processEvents()
        w.close()


def _tabs(w):
    return [(w.workspace.tabText(i), w.workspace.widget(i))
            for i in range(w.workspace.count())]


def _controls(widget, kinds):
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit

    out = []
    for cls in kinds:
        for c in widget.findChildren(cls):
            out.append(c)
    return [c for c in out if not c.objectName().startswith(INTERNAL)]


def _label(control):
    from PySide6.QtWidgets import QComboBox

    if isinstance(control, QComboBox):
        return "|".join(control.itemText(i) for i in range(control.count()))
    return str(getattr(control, "text", lambda: "")())


def test_inventory(window):
    """No unlabelled control, no dead button, no duplicate button in a workspace."""
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit

    _, w = window
    problems = []
    for name, page in _tabs(w):
        seen = {}
        for c in _controls(page, (QAbstractButton, QComboBox, QLineEdit)):
            if not c.isVisible():
                continue
            label = _label(c).strip()
            if not label and isinstance(c, (QAbstractButton, QComboBox)):
                problems.append(f"{name}: unlabelled {type(c).__name__} "
                                f"({c.objectName() or 'no objectName'})")
                continue
            if isinstance(c, QAbstractButton):
                if not any(c.receivers("2" + sig) for sig in TRIGGERS) and c.menu() is None:
                    problems.append(f"{name}: dead button {label!r}")
                if label in seen:
                    problems.append(f"{name}: duplicate button text {label!r}")
                seen[label] = c
    assert not problems, "control inventory problems:\n" + "\n".join(problems)


def test_no_clipped_controls_and_no_sideways_scroll(window):
    """Layout guard for the defects measured on 2026-11-05: the Characters tree
    was a 72 px sliver (the splitter had no sizes and the left pane no minimum),
    three Outfits buttons and two Mod Build buttons were painted with an
    ellipsis, and the Mod Build inspector scrolled sideways at every size."""
    from PySide6.QtWidgets import QAbstractButton, QLabel, QScrollArea

    app, w = window
    problems = []
    for name, page in _tabs(w):
        w.workspace.setCurrentWidget(page)
        app.processEvents()
        for cls in (QAbstractButton, QLabel):
            for c in page.findChildren(cls):
                if not c.isVisible():
                    continue
                if isinstance(c, QLabel) and not c.text():
                    continue
                if c.sizeHint().width() - c.width() > 4:
                    text = str(getattr(c, "text", lambda: "")())
                    problems.append(f"{name}: {type(c).__name__} {text!r} needs "
                                    f"{c.sizeHint().width()} px, has {c.width()}")
        for area in page.findChildren(QScrollArea):
            if area.isVisible() and area.horizontalScrollBar().isVisible():
                problems.append(f"{name}: horizontal scrollbar in the inspector")
    sizes = w.characters_view.split.sizes()
    if sizes and sizes[0] < 240:
        problems.append(f"Characters: tree pane is only {sizes[0]} px wide")
    assert not problems, "layout problems:\n" + "\n".join(problems)


def test_closing_the_window_stops_the_3d_preview(window):
    """The GLB parse runs in a viewer-owned job that is not in _pending, so
    closeEvent used to leave a reader thread behind and post its result to a
    destroyed widget. ModelViewer.shutdown existed but was never called."""
    from types import SimpleNamespace

    app, w = window
    calls = []
    w.characters_view._viewer = SimpleNamespace(shutdown=lambda: calls.append("stop"))
    w.close()
    for _ in range(5):
        app.processEvents()
    assert calls == ["stop"], "closing the window did not cancel the 3D preview job"


def test_click_every_button(window, monkeypatch, capfd):
    """Press every visible enabled button with all dialogs cancelled.

    PySide6 does not raise a slot's exception into the emitter, it prints it —
    and this pytest run turns any exception caught in the Qt event loop into a
    CALL ERROR, so a crashing slot fails this test. The stderr check below is
    the second net, for tracebacks printed without reaching the event loop.
    """
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import (QAbstractButton, QFileDialog, QInputDialog,
                                   QMessageBox, QToolButton)

    app, w = window
    # Cancel every modal and never open a shell folder from a test.
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: ""))
    for name in ("information", "warning", "critical", "question", "about"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("", False)))
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: ("", False)))
    monkeypatch.setattr(QInputDialog, "getInt", staticmethod(lambda *a, **k: (0, False)))
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda *a, **k: True))
    assert QDesktopServices.openUrl(QUrl("file:///nowhere")) is True

    failures, pressed = [], 0
    for name, page in _tabs(w):
        w.workspace.setCurrentWidget(page)
        app.processEvents()
        for button in _controls(page, (QAbstractButton,)):
            if not (button.isVisible() and button.isEnabled()):
                continue
            # InstantPopup opens a menu on click; offscreen Qt cannot
            # dismiss it reliably and the sweep would hang forever.
            if (isinstance(button, QToolButton) and
                    button.popupMode() == QToolButton.InstantPopup):
                continue
            text = _label(button) or button.objectName() or type(button).__name__
            try:
                button.click()
                app.processEvents()
                pressed += 1
            except Exception:                                   # noqa: BLE001
                failures.append(f"{name} / {text!r}:\n{traceback.format_exc(limit=6)}")
            if button.isCheckable():
                button.setChecked(False)
        # Give background jobs started by the clicks a moment, then cancel them.
        for _ in range(5):
            app.processEvents()
        w.cancel_job()

    printed = capfd.readouterr()
    assert not failures, "buttons raised when pressed:\n" + "\n".join(failures)
    assert "Traceback" not in printed.err, (
        "a slot printed an exception while buttons were pressed:\n" + printed.err[-3000:])
    # A sweep that presses nothing proves nothing (the inventory test would be
    # the only guard left).
    assert pressed >= 15, f"only {pressed} buttons were pressed"


def test_archive_controls_are_visible_only_in_archives(window, monkeypatch):
    """The Game/Mods and archive-maintenance toolbar must not leak into other
    workspaces, and Game Path must disappear for the Mods source.
    """
    app, w = window
    for name, page in _tabs(w):
        w.workspace.setCurrentWidget(page)
        app.processEvents()
        assert w.main_toolbar.isVisible() == (page is w.assets_page), name

    w.workspace.setCurrentWidget(w.assets_page)
    app.processEvents()
    assert w.btn_game_path.isVisible()

    # Avoid rescanning a real installation while still exercising the state
    # transition and the toolbar's contextual visibility logic.
    monkeypatch.setattr(w, "reload_tree", lambda: None)
    monkeypatch.setattr(w, "_restore_variant_selection", lambda: None)
    w.set_mode("Mods")
    w._apply_lang()  # triggers the relayout that used to undo setVisible()
    app.processEvents()
    assert w.main_toolbar.isVisible()
    assert not w.btn_game_path_action.isVisible()
    assert not w.btn_game_path.isVisible()

    w.set_mode("Game")
    w._apply_lang()
    app.processEvents()
    assert w.btn_game_path_action.isVisible()
    assert w.btn_game_path.isVisible()
