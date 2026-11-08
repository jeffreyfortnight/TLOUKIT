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


def _walk_tree(item):
    yield item
    for index in range(item.childCount()):
        yield from _walk_tree(item.child(index))


def test_project_build_files_are_visible_and_openable(qtbot, tmp_path, monkeypatch):
    """A published project mod must be a selectable node below Projects/Build."""
    import project_store as PS

    main = _MainStub(tmp_path)
    project = PS.create(main.paths, "Hair mod")
    build_dir = PS.folders(project)["build"]
    mod_path = build_dir / "MYTESTHAIR.psarc"
    mod_path.write_bytes(b"psarc placeholder")

    view = ModBuildView(main)
    qtbot.addWidget(view)
    view.refresh_all()

    nodes = [node for index in range(view.tree.topLevelItemCount())
             for node in _walk_tree(view.tree.topLevelItem(index))]
    build_folder = next(
        node for node in nodes
        if (node.data(0, Qt.UserRole) or {}).get("kind") == "folder"
        and (node.data(0, Qt.UserRole) or {}).get("role") == "build")
    build_file = next(
        node for node in nodes
        if str((node.data(0, Qt.UserRole) or {}).get("path", "")).casefold()
        == str(mod_path).casefold())

    assert build_folder.childCount() == 1
    assert build_file.text(0) == mod_path.name
    assert (build_file.data(0, Qt.UserRole) or {}).get("kind") == "mod"
    assert (build_folder.data(0, Qt.UserRole) or {}).get("folder") == str(build_dir)
    texture_folder = next(
        node for node in nodes
        if (node.data(0, Qt.UserRole) or {}).get("kind") == "folder"
        and (node.data(0, Qt.UserRole) or {}).get("role") == "textures")
    assert view._item_key(build_folder) != view._item_key(texture_folder)

    # open_mod() used to return False because _find_item searched one level only.
    requested = []
    monkeypatch.setattr(view, "_read_mod", lambda path, callback, **_kwargs: requested.append(str(path)))
    assert view.open_mod(mod_path) is True
    assert requested == [str(mod_path)]
    assert view.tree.currentItem() is build_file
    assert build_folder.isExpanded()
    assert build_folder.parent().isExpanded()
    assert build_folder.parent().parent().isExpanded()


def test_double_click_build_folder_opens_the_build_folder(qtbot, tmp_path, monkeypatch):
    import project_store as PS

    main = _MainStub(tmp_path)
    project = PS.create(main.paths, "Outfit project")
    build_dir = PS.folders(project)["build"]
    (build_dir / "out.psarc").write_bytes(b"psarc")

    view = ModBuildView(main)
    qtbot.addWidget(view)
    nodes = [node for index in range(view.tree.topLevelItemCount())
             for node in _walk_tree(view.tree.topLevelItem(index))]
    build_folder = next(
        node for node in nodes
        if (node.data(0, Qt.UserRole) or {}).get("role") == "build")

    opened = []
    monkeypatch.setattr(view, "_open_folder", lambda path: opened.append(Path(path)))
    view._on_tree_double_clicked(build_folder)
    assert opened == [build_dir]


def test_successful_build_uses_inline_status_and_opens_mod(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    main = _MainStub(tmp_path)
    view = ModBuildView(main)
    qtbot.addWidget(view)
    mod_path = tmp_path / "built.psarc"
    mod_path.write_bytes(b"psarc")

    refreshed = []
    opened = []
    monkeypatch.setattr(view, "refresh_all", lambda: refreshed.append(True))
    monkeypatch.setattr(view, "open_mod", lambda path: opened.append(Path(path)) or True)
    monkeypatch.setattr(
        QMessageBox, "information",
        lambda *args, **kwargs: pytest.fail("successful build must not block on a modal dialog"))

    view.on_build_finished({"mod": str(mod_path), "targets": [("pak", 1)],
                            "mod_bytes": mod_path.stat().st_size,
                            "submesh": "submesh 1"})

    assert refreshed == [True]
    assert opened == [mod_path]
    assert "opening for inspection" in view.status.text().lower()
    assert any("wrote" in message.lower() for _level, message in main.messages)


def test_inspector_only_appears_when_there_is_something_to_inspect(qtbot, tmp_path):
    view = ModBuildView(_MainStub(tmp_path))
    qtbot.addWidget(view)

    # Empty project: the right side should be devoted to the build action.
    assert view.inspector_scroll.isHidden()
    assert view.slot_box.isHidden()
    assert view.file_box.isHidden()
    assert not view.build_box.isHidden()

    # Selecting a source material reveals its preview, but not a fake "Mod file".
    view._show_glb_material({"name": "hair", "path": "selection.glb"})
    assert not view.inspector_scroll.isHidden()
    assert not view.slot_box.isHidden()
    assert view.file_box.isHidden()

    # Opening an actual built mod reveals both editing sections.
    view._set_mod(tmp_path / "built.psarc", [("ellie.pak", b"data")])
    assert not view.inspector_scroll.isHidden()
    assert not view.slot_box.isHidden()
    assert not view.file_box.isHidden()


def test_open_mod_keeps_custom_output_in_recent_builds(qtbot, tmp_path, monkeypatch):
    main = _MainStub(tmp_path)
    view = ModBuildView(main)
    qtbot.addWidget(view)

    external_dir = tmp_path / "custom output"
    external_dir.mkdir()
    mod_path = external_dir / "custom.psarc"
    mod_path.write_bytes(b"psarc")
    requested = []
    monkeypatch.setattr(view, "_read_mod", lambda path, callback, **_kwargs: requested.append(str(path)))

    assert view.open_mod(mod_path) is True
    assert requested == [str(mod_path)]
    assert view.tree.currentItem().text(0) == mod_path.name
    recent = next(
        view.tree.topLevelItem(index)
        for index in range(view.tree.topLevelItemCount())
        if view.tree.topLevelItem(index).text(0) == "Recent builds")
    assert recent.isExpanded()


def test_mod_read_uses_bound_receiver_and_clears_reading_state(qtbot, qapp, tmp_path, monkeypatch):
    """A completed read must be delivered and the Reading marker always cleared."""
    import game_mod as GM

    main = _MainStub(tmp_path)
    view = ModBuildView(main)
    qtbot.addWidget(view)
    mod_path = tmp_path / "read-me.psarc"
    mod_path.write_bytes(b"psarc placeholder")
    monkeypatch.setattr(GM, "read_mod_paks", lambda _path: [("test.pak", b"pak")])

    delivered = []
    view._read_mod(mod_path, lambda entries: delivered.append(entries))
    key = str(mod_path)
    assert key in view._reading
    assert view._mod_read_jobs, "the read Job must be retained until its result is consumed"
    job = next(iter(view._mod_read_jobs.values()))["job"]
    assert job._done.wait(5), "test worker did not finish"

    # Exercise the recovery path before pumping Qt events. The queued signal may
    # still be pending; a subsequent delivery must be ignored as a duplicate.
    view._poll_mod_read_jobs()
    qapp.processEvents()

    assert delivered == [[("test.pak", b"pak")]]
    assert key not in view._reading
    assert not view._mod_read_jobs
    assert not view._mod_read_by_path


def test_mod_read_coalesces_concurrent_callers(qtbot, qapp, tmp_path, monkeypatch):
    """Two requests for one mod share a read without losing either callback."""
    import threading
    import game_mod as GM

    main = _MainStub(tmp_path)
    view = ModBuildView(main)
    qtbot.addWidget(view)
    mod_path = tmp_path / "shared-read.psarc"
    mod_path.write_bytes(b"psarc placeholder")
    started = threading.Event()
    release = threading.Event()
    calls = []

    def fake_read(_path):
        started.set()
        assert release.wait(5)
        return [("shared.pak", b"data")]

    monkeypatch.setattr(GM, "read_mod_paks", fake_read)
    view._read_mod(mod_path, lambda entries: calls.append(("first", entries)))
    assert started.wait(5)
    view._read_mod(mod_path, lambda entries: calls.append(("second", entries)))
    assert len(view._mod_read_jobs) == 1
    release.set()
    job = next(iter(view._mod_read_jobs.values()))["job"]
    assert job._done.wait(5)
    view._poll_mod_read_jobs()
    qapp.processEvents()

    expected = [("shared.pak", b"data")]
    assert sorted(name for name, _entries in calls) == ["first", "second"]
    assert all(entries == expected for _name, entries in calls)
    assert str(mod_path) not in view._reading
    assert not view._mod_read_jobs
