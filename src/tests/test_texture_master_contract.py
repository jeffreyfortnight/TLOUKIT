"""The slot table reports the master texture, never the streaming stub.

Owner report (2026-11-08): the slot table showed 64×64. That is not an error in
the data — a character pak carries a 64×64 streaming stub and the real texture
lives in the game dictionary under the same key (KNOWLEDGE_BASE §4.2) — but the
UI must never present the stub as the resolution, as the preview, or as the
"original size" for a replacement.

Three states, and each has to be visible:

* ``indexed``  — catalogue knows the key: show the master size
* ``pak-only`` — catalogue is built but has no such key: the pak copy is the
                 only copy and is real
* ``unknown``  — catalogue is not built: claim nothing, print ``master ?``
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QProgressBar, QPushButton, QWidget

from mod_build_view import ModBuildView

KEY = "0x00000000000000A1"


class _MainStub(QWidget):
    def __init__(self, tmp_path: Path, textures=None):
        super().__init__()
        self.cfg = {}
        self.paths = {"output_game": str(tmp_path / "Output"),
                      "projects": str(tmp_path / "Projects"),
                      "mods_source": str(tmp_path / "Mods")}
        if textures is not None:
            self.paths["textures"] = str(textures)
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


def _row(width=64, height=64):
    return {"key": KEY, "width": width, "height": height,
            "label": "Colour", "format": "BC1", "fetch": "g_tNdFetchColor",
            "material": "m1", "slot": 1, "size": 4096, "editable": True,
            "shared_with": []}


def _catalog(tmp_path, entries):
    db = tmp_path / "textures.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE textures (key TEXT, width INTEGER, height INTEGER)")
    con.executemany("INSERT INTO textures VALUES (?,?,?)", entries)
    con.commit()
    con.close()
    return db


def _view(tmp_path, textures=None):
    view = ModBuildView(_MainStub(tmp_path, textures))
    view._material = None
    return view


def test_without_a_catalogue_the_stub_is_not_reported_as_the_size(qtbot, tmp_path):
    view = _view(tmp_path)
    qtbot.addWidget(view)
    rows = [_row()]
    view._rows = rows

    view._annotate_source_sizes(rows)
    view._fill_slots()

    assert rows[0]["master_state"] == "unknown"
    assert view.table.item(0, 3).text() == "master ?"
    assert "64×64" not in view.table.item(0, 3).text()
    assert "streaming stub" in view.table.item(0, 3).toolTip()


def test_an_indexed_key_reports_the_master_size(qtbot, tmp_path):
    db = _catalog(tmp_path, [(KEY, 2048, 2048)])
    view = _view(tmp_path, db)
    qtbot.addWidget(view)
    rows = [_row()]
    view._rows = rows

    view._annotate_source_sizes(rows)
    view._fill_slots()

    assert rows[0]["master_state"] == "indexed"
    assert (rows[0]["source_width"], rows[0]["source_height"]) == (2048, 2048)
    assert rows[0]["placeholder"] is True
    assert view.table.item(0, 3).text() == "2048×2048 *"


def test_a_key_absent_from_the_catalogue_is_the_pak_copy(qtbot, tmp_path):
    db = _catalog(tmp_path, [("0x00000000000000FF", 1024, 1024)])
    view = _view(tmp_path, db)
    qtbot.addWidget(view)
    rows = [_row(128, 128)]
    view._rows = rows

    view._annotate_source_sizes(rows)
    view._fill_slots()

    assert rows[0]["master_state"] == "pak-only"
    assert (rows[0]["source_width"], rows[0]["source_height"]) == (128, 128)


def test_extract_is_refused_while_the_master_is_unknown(qtbot, tmp_path):
    view = _view(tmp_path)
    qtbot.addWidget(view)
    rows = [_row()]
    view._rows = rows
    view._annotate_source_sizes(rows)
    view._fill_slots()

    view._extract_png()          # must not open a file dialog

    assert "Cannot extract" in view.status.text()
    assert any("stub was not exported" in message for _level, message in view.main.messages)


def test_keep_original_size_follows_the_master(qtbot, tmp_path):
    """For a streamed slot the pak's own size is the stub, not the texture."""
    db = _catalog(tmp_path, [(KEY, 2048, 2048)])
    view = _view(tmp_path, db)
    qtbot.addWidget(view)
    rows = [_row()]
    view._rows = rows
    view._annotate_source_sizes(rows)
    view._fill_slots()

    assert view.chk_keep_size.isEnabled()
    assert "2048×2048" in view.chk_keep_size.toolTip()

    unknown = _view(tmp_path / "second")
    qtbot.addWidget(unknown)
    rows2 = [_row()]
    unknown._rows = rows2
    unknown._annotate_source_sizes(rows2)
    unknown._fill_slots()

    assert not unknown.chk_keep_size.isEnabled()
    assert not unknown.chk_keep_size.isChecked()
