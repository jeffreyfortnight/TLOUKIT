"""Preload and open are two different operations, and only one may edit.

Owner-visible defect (2026-11-07, reproduced twice): after a successful build
the produced mod opened, and two or three seconds later the editor switched to
an unrelated mod by itself — the slot table emptied and "Mod file" showed a
different name than the tree and the status line.

Cause: every background read ended in ``_set_mod``. Expanding a branch (or
``refresh_all`` restoring a branch the user had open last session) starts such
a read; when it finished after the build's own open, it simply overwrote the
editor. The read was correct, the delivery was not.

The fix these tests pin down:

* a preload fills tree children and the cache and never touches the editor;
* an explicit open takes a monotonic token, and only the newest token may call
  ``_set_mod`` — a stale completion is dropped, not applied.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QProgressBar, QPushButton, QWidget

from mod_build_view import ModBuildView


class _MainStub(QWidget):
    def __init__(self, tmp_path: Path):
        super().__init__()
        (tmp_path / "Mods").mkdir(parents=True, exist_ok=True)
        self.cfg = {}
        self.paths = {"output_game": str(tmp_path / "Output"),
                      "projects": str(tmp_path / "Projects"),
                      "mods_source": str(tmp_path / "Mods")}
        self.progress = QProgressBar(self)
        self.btn_cancel = QPushButton(self)
        self.job = None
        self.messages = []
        self._save_timer = SimpleNamespace(start=lambda: None)

    def open_output(self):
        pass

    def cancel_job(self):
        pass

    def log_msg(self, level, message):
        self.messages.append((level, message))

    def _register_job(self, job, kind, archive):
        pass

    def _set_actions_loading(self, busy):
        pass


def _mods(tmp_path: Path, *names: str) -> list[Path]:
    mods = tmp_path / "Mods"
    mods.mkdir(parents=True, exist_ok=True)
    written = []
    for name in names:
        path = mods / name
        path.write_bytes(b"psarc placeholder")
        written.append(path)
    return written


def _mod_item(view, path: Path):
    wanted = str(path).casefold()

    def walk(item):
        data = item.data(0, Qt.UserRole) or {}
        if str(data.get("path", "")).casefold() == wanted:
            return item
        for index in range(item.childCount()):
            found = walk(item.child(index))
            if found is not None:
                return found
        return None

    for i in range(view.tree.topLevelItemCount()):
        found = walk(view.tree.topLevelItem(i))
        if found is not None:
            return found
    return None


def _hold_reads(view, monkeypatch):
    """Replace the background read with a handle the test completes by hand."""
    pending = {}

    def fake_read(path, callback, **_kwargs):
        pending[str(path)] = callback

    monkeypatch.setattr(view, "_read_mod", fake_read)
    return pending


def test_preload_fills_the_branch_without_opening_it(qtbot, tmp_path, monkeypatch):
    old, = _mods(tmp_path, "old.psarc")
    view = ModBuildView(_MainStub(tmp_path))
    qtbot.addWidget(view)
    view.refresh_all()
    pending = _hold_reads(view, monkeypatch)

    item = _mod_item(view, old)
    view._preload_mod(item)
    pending[str(old)]([("old.pak", b"OLD")])

    assert item.childCount() == 1, "the tree still has to learn the mod's paks"
    assert item.child(0).text(0) == "old.pak"
    assert view._mod_path is None, "expanding a branch must not open the mod"


def test_preload_never_steals_an_open_editor(qtbot, tmp_path, monkeypatch):
    opened, other = _mods(tmp_path, "opened.psarc", "other.psarc")
    view = ModBuildView(_MainStub(tmp_path))
    qtbot.addWidget(view)
    view.refresh_all()
    pending = _hold_reads(view, monkeypatch)

    view._set_mod(opened, [("opened.pak", b"OPEN")])
    view._pak_name = "opened.pak"

    item = _mod_item(view, other)
    view._preload_mod(item)
    pending[str(other)]([("other.pak", b"OTHER")])

    assert view._mod_path == opened
    assert view._pak_name == "opened.pak", "the slot table lost its pak to a preload"
    assert item.childCount() == 1, "the preload still has to fill the tree"


def test_a_slow_open_cannot_overwrite_a_newer_one(qtbot, tmp_path, monkeypatch):
    first, second = _mods(tmp_path, "first.psarc", "second.psarc")
    view = ModBuildView(_MainStub(tmp_path))
    qtbot.addWidget(view)
    view.refresh_all()
    pending = _hold_reads(view, monkeypatch)

    assert view.open_mod(first) is True
    assert view.open_mod(second) is True
    pending[str(second)]([("second.pak", b"SECOND")])
    assert view._mod_path == second

    # The user moved on; the older request must not take the editor back.
    pending[str(first)]([("first.pak", b"FIRST")])
    assert view._mod_path == second
    assert view._pak_name == "second.pak"


def test_a_restored_branch_does_not_undo_the_build_autoopen(qtbot, tmp_path, monkeypatch):
    """The reported defect, end to end: restore -> build -> late preload."""
    old, built = _mods(tmp_path, "old.psarc", "built.psarc")
    view = ModBuildView(_MainStub(tmp_path))
    qtbot.addWidget(view)
    pending = _hold_reads(view, monkeypatch)

    # A branch was open last session, so refresh_all starts reading it.
    view.apply_state({"expanded": ["mod|%s" % old]})
    view.refresh_all()
    assert str(old) in pending, "the restored branch should have been preloaded"

    # The build finished and the produced mod owns the editor.
    assert view.open_mod(built) is True
    pending[str(built)]([("built.pak", b"BUILT")])
    assert view._mod_path == built
    assert view._pak_name == "built.pak"

    # The restored branch finally answers. It must be dropped.
    pending[str(old)]([("old.pak", b"OLD")])
    assert view._mod_path == built, "a restored branch stole the editor after a build"
    assert view._pak_name == "built.pak"
    assert view.file_info.text().startswith(built.name), \
        "the inspector must keep naming the mod that was just built"
