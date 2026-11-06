"""The Mod Build tree must remember what was open across a restart.

Owner report (2026-11-06): "Game mods" and "TLOUKIT source" were open on every
start again, no matter how they had been left. Two separate causes:

* group nodes had no stable key in ``_item_key``, so their expanded state was
  never written to settings;
* ``_restore_state`` runs 100 ms before the first scan fills the tree, so the
  saved keys were applied to an empty tree and then overwritten by
  ``_fill_mods``, which expands its groups unconditionally.

These tests reproduce the real order (build -> apply_state -> first refresh) and
check both directions: an open group stays open, a closed group stays closed.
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
        # "TLOUKIT source" only appears when the mods folder exists.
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


def _groups(view):
    found = {}
    for i in range(view.tree.topLevelItemCount()):
        item = view.tree.topLevelItem(i)
        data = item.data(0, Qt.UserRole) or {}
        if data.get("kind") == "group":
            found[item.text(0)] = item
    return found


def test_groups_remember_open_and_closed_state(qtbot, qapp, tmp_path):
    main = _MainStub(tmp_path)
    view = ModBuildView(main)
    qtbot.addWidget(view)
    view.refresh_all()

    groups = _groups(view)
    assert "Game mods" in groups and "TLOUKIT source" in groups, groups.keys()
    closed_name = "Game mods"
    groups[closed_name].setExpanded(False)
    assert view.state()["expanded"], "a closed group still has to be recorded"
    saved = view.state()

    # A fresh view, exactly like a restart: settings first, tree filled after.
    other = ModBuildView(main)
    qtbot.addWidget(other)
    other.apply_state(saved)
    other.refresh_all()
    restored = _groups(other)
    assert not restored[closed_name].isExpanded(), "closed group reopened itself"
    assert restored["TLOUKIT source"].isExpanded(), "open group was not restored"


def test_first_start_keeps_groups_open(qtbot, qapp, tmp_path):
    """No saved state must not mean "everything collapsed"."""
    view = ModBuildView(_MainStub(tmp_path))
    qtbot.addWidget(view)
    view.apply_state({})
    view.refresh_all()
    assert all(item.isExpanded() for item in _groups(view).values())


def test_a_saved_mod_branch_survives_the_first_fill(qtbot, qapp, tmp_path):
    """apply_state runs before the scan; the expanded keys must wait for it."""
    mods = tmp_path / "Mods"
    mods.mkdir(parents=True)
    (mods / "test.psarc").write_bytes(b"not a real psarc")

    main = _MainStub(tmp_path)
    view = ModBuildView(main)
    qtbot.addWidget(view)
    view.refresh_all()
    mods_group = _groups(view)["TLOUKIT source"]
    mod_item = mods_group.child(0)
    saved = view.state()

    other = ModBuildView(main)
    qtbot.addWidget(other)
    other.apply_state(saved)          # tree still empty, like at startup
    other.refresh_all()               # the scan fills it afterwards
    items = [other.tree.topLevelItem(i).child(j)
             for i in range(other.tree.topLevelItemCount())
             for j in range(other.tree.topLevelItem(i).childCount())]
    same = [i for i in items
            if str((i.data(0, Qt.UserRole) or {}).get("path")) == str(mod_item.data(0, Qt.UserRole).get("path"))]
    assert same, "the saved mod row is missing after the fill"
