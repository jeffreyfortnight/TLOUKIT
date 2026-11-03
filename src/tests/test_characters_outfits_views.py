"""Regression tests for the Characters and Outfits workspaces.

These tests use real Qt widgets with the offscreen platform; they deliberately
avoid opening game archives or running destructive export/build operations.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QDialog, QMessageBox, QProgressBar, QPushButton, QWidget
from PySide6.QtCore import Qt

from characters_view import CharactersView
from outfits_view import OutfitsView


class _MainStub(QWidget):
    def __init__(self, output_game: Path):
        super().__init__()
        self.cfg = {}
        self.paths = {"output_game": str(output_game)}
        self.progress = QProgressBar(self)
        self.btn_cancel = QPushButton(self)
        self.job = None
        self.messages = []
        self._save_timer = SimpleNamespace(start=lambda: None)
        self.registered_job = None
        self.actions_busy = False

    def open_output(self):
        pass

    def cancel_job(self):
        pass

    def log_msg(self, level, message):
        self.messages.append((level, message))

    def _register_job(self, job, kind, archive):
        self.registered_job = (job, kind, archive)

    def _set_actions_loading(self, busy):
        self.actions_busy = bool(busy)


def _write_glb_json(path: Path, document: dict) -> None:
    raw = json.dumps(document, separators=(",", ":")).encode("utf-8")
    raw += b" " * (-len(raw) % 4)
    json_chunk = struct.pack("<I4s", len(raw), b"JSON") + raw
    # An empty BIN chunk keeps the file a valid two-chunk GLB, which
    # game_mod.read_glb_mesh expects.
    bin_chunk = struct.pack("<I4s", 0, b"BIN\0")
    total = 12 + len(json_chunk) + len(bin_chunk)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, total) + json_chunk + bin_chunk)


def test_characters_filter_hides_non_matching_outfits(qtbot, qapp, tmp_path):
    main = _MainStub(tmp_path)
    view = CharactersView(main)
    qtbot.addWidget(main)
    view._variants = [
        SimpleNamespace(character="Ellie", label="Winter Patrol", assembly="Ellie_Winter", variant_id="ellie-winter", paks=[], note=""),
        SimpleNamespace(character="Ellie", label="Seattle Day", assembly="Ellie_Seattle", variant_id="ellie-seattle", paks=[], note=""),
        SimpleNamespace(character="Abby", label="The Forest", assembly="Abby_Forest", variant_id="abby-forest", paks=[], note=""),
    ]
    view._exported = set()
    view._fill_tree()

    view._filter("winter")

    assert view.tree.topLevelItemCount() == 2
    ellie = next(view.tree.topLevelItem(i) for i in range(2)
                 if view.tree.topLevelItem(i).text(0).startswith("Ellie"))
    abby = next(view.tree.topLevelItem(i) for i in range(2)
                if view.tree.topLevelItem(i).text(0).startswith("Abby"))
    assert not ellie.isHidden()
    # Outfits inside a character are sorted by label, not by insertion order:
    # "Seattle Day" comes before "Winter Patrol".
    visible = {ellie.child(i).text(0): not ellie.child(i).isHidden()
               for i in range(ellie.childCount())}
    assert visible == {"Seattle Day": False, "Winter Patrol": True}
    assert abby.isHidden()


def test_characters_view_state_round_trip(qtbot, qapp, tmp_path):
    main = _MainStub(tmp_path)
    view = CharactersView(main)
    qtbot.addWidget(main)
    view.split.setSizes([260, 680, 320])
    view.parts.setColumnWidth(0, 190)
    view.materials.setColumnWidth(0, 210)

    saved = view.state()
    view.split.setSizes([100, 100, 100])
    view.apply_state(saved)

    assert len(saved["split"]) == 3
    assert view.parts.columnWidth(0) == 190
    assert view.materials.columnWidth(0) == 210


def test_outfits_default_glb_never_uses_multi_target_assembly(qtbot, qapp, tmp_path):
    output = tmp_path / "Output"
    assembly = output / "job" / "characters" / "Ellie" / "assets" / "GLB" / "models" / "Ellie.glb"
    selection = output / "job2" / "archives" / "Ellie" / "assets" / "GLB" / "selection.glb"
    multi = {"meshes": [{"name": "head"}, {"name": "body"}], "nodes": [
        {"name": "head", "mesh": 0, "extras": {"source_pak": "head.pak", "source_submesh": 0}},
        {"name": "body", "mesh": 1, "extras": {"source_pak": "body.pak", "source_submesh": 1}},
    ]}
    single = {"meshes": [{"name": "body"}], "nodes": [
        {"name": "body", "mesh": 0, "extras": {"source_pak": "body.pak", "source_submesh": 1}},
    ]}
    _write_glb_json(assembly, multi)
    _write_glb_json(selection, single)
    main = _MainStub(output)
    main.cfg["last_mod_glb"] = str(assembly)
    view = OutfitsView(main)
    qtbot.addWidget(main)

    assert view._default_glb() == selection


def test_outfits_resolves_selected_mesh_to_parts_lod0_glb(qtbot, qapp, tmp_path):
    output = tmp_path / "Output"
    assembly = output / "job" / "characters" / "Ellie" / "assets" / "GLB" / "models" / "Ellie.glb"
    assembly.parent.mkdir(parents=True)
    assembly.touch()
    part = assembly.parent.parent / "parts" / "LOD0" / "ellie-body.pak.glb"
    part.parent.mkdir(parents=True)
    part.touch()
    main = _MainStub(output)
    view = OutfitsView(main)
    qtbot.addWidget(main)
    view._current_glb = assembly
    view._current_part = "ellie-body.pak"
    view._current_mesh = "ellie-body-mesh"

    assert view._selected_part_source() == (part, "ellie-body-mesh")


def test_outfits_parent_selection_clears_stale_mesh_and_map_actions(qtbot, qapp, tmp_path):
    main = _MainStub(tmp_path)
    view = OutfitsView(main)
    qtbot.addWidget(main)
    view._current_mesh = "stale-mesh"
    view._current_part = "stale-part"
    from PySide6.QtWidgets import QTreeWidgetItem
    parent = QTreeWidgetItem(["body", "10"])
    parent.addChild(QTreeWidgetItem(["body-mesh", "10"]))
    parent.setData(0, Qt.UserRole, {"part": "body"})

    view._pick_mesh(parent)

    assert view._current_mesh is None
    assert view.maps.topLevelItemCount() == 0
    assert not view.btn_extract.isEnabled()
    assert not view.btn_replace.isEnabled()


def test_outfits_build_mod_registers_shared_job_and_exposes_cancel(qtbot, qapp, tmp_path, monkeypatch):
    import jobs

    output = tmp_path / "Output"
    bridge = output / "job" / "selection.glb"
    _write_glb_json(bridge, {"meshes": [{"name": "body"}], "nodes": [
        {"name": "body", "mesh": 0,
         "extras": {"source_pak": "body.pak", "source_submesh": 3}},
    ]})
    main = _MainStub(output)
    view = OutfitsView(main)
    qtbot.addWidget(main)

    class _Signal:
        def connect(self, callback, *_args):
            self.callback = callback

    class _FakeJob:
        def __init__(self, fn, *args):
            self.fn, self.args = fn, args
            self.job_id = "test-job"
            self.signals = SimpleNamespace(progress=_Signal())
            self.started = False

        def start(self):
            self.started = True

        def cancel(self):
            self.cancelled = True

    monkeypatch.setattr(jobs, "Job", _FakeJob)
    view._run_build(bridge, tmp_path / "mods" / "body.psarc", slot_plan={"replace": {}})

    assert main.registered_job is not None
    assert main.registered_job[1:] == ("build_mod", "")
    assert main.job.started is True
    assert main.actions_busy is True
    assert view._build_busy is True
    assert not view.job_row.isHidden()
    assert view.btn_cancel_build.isEnabled()
    main_job = main.job
    view.btn_cancel_build.click()
    assert main_job.cancelled is True
    assert not view.btn_cancel_build.isEnabled()


def test_open_materials_uses_part_glb_and_one_argument_logger(qtbot, qapp, tmp_path, monkeypatch):
    """Materials... must reach the dialog, not die inside find_pak.

    The regression this guards: OutfitsView passed ``Main.log_msg`` (which takes
    level + text) as ``find_pak``'s ``log`` callback (which takes one string).
    Every successful PAK lookup raised TypeError before the slot dialog opened.
    """
    import game_locator
    import game_mod
    import materials_dialog

    output = tmp_path / "Output"
    assembly = output / "job" / "characters" / "Ellie" / "assets" / "GLB" / "models" / "Ellie.glb"
    part = assembly.parent.parent / "parts" / "LOD0" / "ellie-body.glb"
    _write_glb_json(part, {
        "meshes": [{"name": "body-mesh", "primitives": []}],
        "nodes": [{"name": "body-mesh", "mesh": 0,
                   "extras": {"source_pak": "body.pak", "source_submesh": 2}}],
    })
    _write_glb_json(assembly, {"meshes": [{"name": "body", "primitives": []}],
                               "nodes": [{"name": "body", "mesh": 0}]})
    main = _MainStub(output)
    view = OutfitsView(main)
    qtbot.addWidget(main)
    view._current_glb = assembly
    view._current_part = "ellie-body"
    view._current_mesh = "body-mesh"

    seen = {}

    def fake_find_pak(root, name, log=print):
        log("found %s in fake.psarc (1 bytes)" % name)   # one argument, as the real one does
        return ("actor97/" + name, b"payload")

    class _Dialog:
        def __init__(self, parent, pak, data, material):
            seen["pak"] = pak
            seen["material"] = material

        def exec(self):
            return QDialog.Rejected

    monkeypatch.setattr(game_mod, "find_pak", fake_find_pak)
    monkeypatch.setattr(game_mod, "_material_of_submesh", lambda data, index: "material-%d" % index)
    monkeypatch.setattr(game_locator, "detect_root", lambda value: (str(tmp_path), ""))
    monkeypatch.setattr(materials_dialog, "MaterialSlotsDialog", _Dialog)
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: seen.setdefault("warning", a[1:])))

    view._open_materials()

    assert "warning" not in seen, seen.get("warning")
    assert seen["pak"] == "actor97/body.pak"
    assert seen["material"] == "material-2"
    assert ("INFO", "found body.pak in fake.psarc (1 bytes)") in main.messages
