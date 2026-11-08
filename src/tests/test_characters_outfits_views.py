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
from PySide6.QtWidgets import (QDialog, QFileDialog, QMessageBox, QProgressBar,
                               QPushButton, QWidget)
from PySide6.QtCore import Qt

from characters_view import CharactersView
from mod_build_view import ModBuildView
from outfits_view import OutfitsView


class _MainStub(QWidget):
    def __init__(self, output_game: Path):
        super().__init__()
        self.cfg = {}
        self.paths = {"output_game": str(output_game),
                      "projects": str(output_game.parent / "Projects")}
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


def test_modbuild_default_glb_rejects_parts_lod0_and_keeps_targets(qtbot, qapp, tmp_path):
    output = tmp_path / "Output"
    part = output / "job" / "characters" / "Ellie" / "assets" / "GLB" / "parts" / "LOD0" / "Ellie.glb"
    selection = output / "job2" / "archives" / "Ellie" / "assets" / "GLB" / "selection.glb"
    multi = {"meshes": [{"name": "head"}, {"name": "body"}], "nodes": [
        {"name": "head", "mesh": 0, "extras": {"source_pak": "head.pak", "source_submesh": 0}},
        {"name": "body", "mesh": 1, "extras": {"source_pak": "body.pak", "source_submesh": 1}},
    ]}
    single = {"meshes": [{"name": "body"}], "nodes": [
        {"name": "body", "mesh": 0, "extras": {"source_pak": "body.pak", "source_submesh": 1}},
    ]}
    _write_glb_json(assembly := output / "x.glb", multi)
    _write_glb_json(selection, single)
    _write_glb_json(part, single)
    main = _MainStub(output)
    main.cfg["last_mod_glb"] = str(part)
    view = ModBuildView(main)
    qtbot.addWidget(main)

    # a parts/LOD0 source-geometry file is never a replacement input; the
    # newest real Bridge export wins, multi-target or not
    assert view._default_glb() == selection
    assert ModBuildView._bridge_targets(part) == []
    assert len(ModBuildView._bridge_targets(assembly)) == 2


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


def test_modbuild_build_mod_registers_shared_job_and_exposes_cancel(qtbot, qapp, tmp_path, monkeypatch):
    import jobs

    output = tmp_path / "Output"
    bridge = output / "job" / "selection.glb"
    _write_glb_json(bridge, {"meshes": [{"name": "body"}], "nodes": [
        {"name": "body", "mesh": 0,
         "extras": {"source_pak": "body.pak", "source_submesh": 3}},
    ]})
    main = _MainStub(output)
    view = ModBuildView(main)
    qtbot.addWidget(main)
    view.source_edit.setText(str(bridge))

    class _Signal:
        def connect(self, callback, *_args):
            self.callback = callback

    class _FakeJob:
        def __init__(self, fn, *args, label="", **kwargs):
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


def test_modbuild_open_materials_uses_bridge_export_and_one_argument_logger(qtbot, qapp, tmp_path, monkeypatch):
    """Materials... must reach the dialog, not die inside find_pak.

    The regression this guards: the view passed ``Main.log_msg`` (level +
    text) as ``find_pak``'s ``log`` callback (one string). Every successful
    PAK lookup raised TypeError before the slot dialog opened.
    """
    import game_locator
    import game_mod
    import materials_dialog

    output = tmp_path / "Output"
    bridge = output / "job" / "selection.glb"
    _write_glb_json(bridge, {"meshes": [{"name": "body", "primitives": []}],
                             "nodes": [{"name": "body", "mesh": 0,
                                        "extras": {"source_pak": "body.pak",
                                                   "source_submesh": 2}}]})
    main = _MainStub(output)
    view = ModBuildView(main)
    qtbot.addWidget(main)
    view.source_edit.setText(str(bridge))

    seen = {}

    def fake_find_pak(root, name, log=print):
        log("found %s in fake.psarc (1 bytes)" % name)   # one argument, as the real one does
        return ("actor97/" + name, b"payload")

    class _Dialog:
        def __init__(self, parent, pak, data, material, suggestions=None,
                     source_sizes=None):
            seen["pak"] = pak
            seen["material"] = material
            seen["suggestions"] = suggestions
            seen["source_sizes"] = source_sizes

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


# ---------------------------------------------------------------- mods in Outfits
def _write_mod(path: Path, pak_bytes: bytes, entry: str = "actor97/ellie-body.pak") -> None:
    import psarc_write as W
    image = W.build_psarc([(entry, pak_bytes)])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(W.wrap_dsar(image, codec="lz4"))


STAGE = Path(__file__).resolve().parents[2] / "data" / "vanilla_stage"


@pytest.mark.skipif(not (STAGE / "ellie-body.pak").is_file(),
                    reason="vanilla_stage fixtures not present")
def test_modbuild_opens_a_built_mod_and_lists_texture_slots(qtbot, qapp, tmp_path):
    mods = tmp_path / "Mods"
    mod = mods / "test-shoes.psarc"
    _write_mod(mod, (STAGE / "ellie-body.pak").read_bytes())

    class _Main(_MainStub):
        def __init__(self, output):
            super().__init__(output)
            self.paths["mods_source"] = str(mods)

    main = _Main(tmp_path / "Output")
    view = ModBuildView(main)
    qtbot.addWidget(main)

    with qtbot.waitSignal(view.mod_read, timeout=10000):
        assert view.open_mod(mod) is True
    assert view._pak_name, "the first pak is opened"
    assert view.table.rowCount() > 0, "the slot table is filled"
    assert view._rows, "the material report is loaded"
    row = view._selected_row()
    assert row is not None
    # No texture catalogue in this stub, and the pak carries 64x64 streaming
    # stubs: the master is unknown, so Extract is refused instead of saving the
    # stub (KNOWLEDGE_BASE §4.2, test_texture_master_contract.py).
    assert row.get("master_state") == "unknown"
    assert not view.btn_extract.isEnabled()

    # the editor must refuse to repaint a slot that another material binds
    shared = [r for r in view._rows if not r["editable"]]
    if shared:
        view._select_fetch(shared[0]["fetch"])
        assert not view.btn_replace.isEnabled()


@pytest.mark.skipif(not (STAGE / "ellie-body.pak").is_file(),
                    reason="vanilla_stage fixtures not present")
def test_modbuild_replaces_a_slot_in_memory_and_saves_it(qtbot, qapp, tmp_path, monkeypatch):
    """The editor must keep the change in memory, then write a valid mod."""
    import numpy as np
    from PIL import Image
    import pak_texture as PT

    mods = tmp_path / "Mods"
    mod = mods / "test-shoes.psarc"
    _write_mod(mod, (STAGE / "ellie-body.pak").read_bytes())

    class _Main(_MainStub):
        def __init__(self, output):
            super().__init__(output)
            self.paths["mods_source"] = str(mods)

    main = _Main(tmp_path / "Output")
    view = ModBuildView(main)
    qtbot.addWidget(main)
    with qtbot.waitSignal(view.mod_read, timeout=10000):
        assert view.open_mod(mod) is True

    row = next(r for r in view._rows if r["editable"] and r["role"] == "color")
    view._select_fetch(row["fetch"])
    before_key = row["key"]
    original_dims = (row["width"], row["height"])
    original_size = len(dict(__import__("game_mod").read_mod_paks(str(mod)))
                        ["actor97/ellie-body.pak"])

    png = tmp_path / "checker.png"
    size = 64
    yy, xx = np.mgrid[0:size, 0:size]
    checker = (((xx // 8) + (yy // 8)) % 2).astype(np.uint8) * 255
    Image.fromarray(np.dstack([checker, checker, checker,
                               np.full((size, size), 255, np.uint8)])).save(png)
    out = tmp_path / "saved.psarc"
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: (str(png), "")))
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(out), "")))

    view._replace_png()
    assert row["fetch"] in view._dirty
    assert view.btn_save_mod.isEnabled()
    assert view.table.rowCount() > 0

    view._save_mod()
    assert view._dirty == set()
    assert out.is_file()

    saved = dict(__import__("game_mod").read_mod_paks(str(out)))["actor97/ellie-body.pak"]
    rows = PT.material_report(saved)
    after = next(r for r in rows if r["fetch"] == row["fetch"])
    assert after["key"] != before_key, "the texture must get a fresh key"
    # "Keep the original resolution" is on by default: the 64x64 checker is
    # resized to the slot's own size and the pak keeps its byte length.
    assert (after["width"], after["height"]) == original_dims
    assert len(saved) == original_size

    # the edit leaves a project behind: the PNG the user chose + a manifest
    project = mods / "saved"
    manifest = json.loads((project / "project.json").read_text(encoding="utf-8"))
    edit = manifest["texture_edits"][0]
    assert edit["mod"] == str(out)
    assert [s["fetch"] for s in edit["slots"]] == [row["fetch"]]
    png = project / edit["slots"][0]["png"]
    assert png.is_file() and png.suffix == ".png"


@pytest.mark.skipif(not (STAGE / "ellie-body.pak").is_file(),
                    reason="vanilla_stage fixtures not present")
def test_modbuild_switches_mod_when_a_pak_of_another_mod_is_clicked(qtbot, qapp, tmp_path):
    """Bug 04.11: two expanded mods shared one editor state.

    A pak of mod B was clicked while mod A was open; the table kept mod A's
    material and texture. The pak now carries its own mod path.
    """
    mods = tmp_path / "Mods"
    entry = "actor97/ellie-body.pak"
    body = mods / "a.psarc"
    arms = mods / "b.psarc"
    _write_mod(body, (STAGE / "ellie-body.pak").read_bytes(), entry)
    _write_mod(arms, (STAGE / "ellie-arms.pak").read_bytes(), entry)

    class _Main(_MainStub):
        def __init__(self, output):
            super().__init__(output)
            self.paths["mods_source"] = str(mods)

    main = _Main(tmp_path / "Output")
    view = ModBuildView(main)
    qtbot.addWidget(main)
    with qtbot.waitSignal(view.mod_read, timeout=10000):
        assert view.open_mod(body) is True
    body_materials = {r["material"] for r in view._rows}

    def mod_item(path):
        for i in range(view.tree.topLevelItemCount()):
            group = view.tree.topLevelItem(i)
            for j in range(group.childCount()):
                item = group.child(j)
                data = item.data(0, Qt.UserRole) or {}
                if str(data.get("path", "")).casefold() == str(path).casefold():
                    return item
        return None

    item_b = mod_item(arms)
    assert item_b is not None
    # 2026-11-05: the mod read moved into a background Job (no UI freeze)
    with qtbot.waitSignal(view.mod_read, timeout=10000):
        view._preload_mod(item_b)      # both branches now expanded
    view._open_pak(item_b.child(0))

    assert view._mod_path == arms
    assert view._pak_name == entry
    arms_materials = {r["material"] for r in view._rows}
    assert arms_materials and arms_materials != body_materials, \
        "the table must show the pak of the clicked mod"


def test_modbuild_extract_name_is_windows_safe():
    from mod_build_view import _safe_name
    assert _safe_name("ellie/torso:default") == "ellie_torso_default"
    assert _safe_name('a<b>c:d"e/f\\g|h?i*j') == "a_b_c_d_e_f_g_h_i_j"
    assert _safe_name("") == "texture"


# ------------------------------------------------------- 05.11: state, sizes, GLB maps
def _write_glb_with_material(path: Path, png: bytes) -> None:
    import json as _json
    import struct as _struct
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(png)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(png)}],
        "images": [{"bufferView": 0, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [{"name": "airjordan_euro_01",
                       "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}},
                       "normalTexture": {"index": 0}}],
        "meshes": [{"name": "shoe", "primitives": []}],
        "nodes": [{"name": "shoe", "mesh": 0,
                   "extras": {"source_pak": "ellie-body.pak", "source_submesh": 1}}],
        "scenes": [{"nodes": [0]}], "scene": 0,
    }
    raw = _json.dumps(doc).encode("utf-8")
    raw += b" " * (-len(raw) % 4)
    blob = png + b"\0" * (-len(png) % 4)
    path.write_bytes(_struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(raw) + 8 + len(blob))
                     + _struct.pack("<I4s", len(raw), b"JSON") + raw
                     + _struct.pack("<I4s", len(blob), b"BIN\0") + blob)


def test_glb_materials_are_listed_and_their_map_extracted(qtbot, qapp, tmp_path):
    from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem
    from mod_build_view import ModBuildView, _glb_map_bytes, _read_glb

    png = (b"\x89PNG\r\n\x1a\n" + b"\0" * 8)
    glb = tmp_path / "selection.glb"
    _write_glb_with_material(glb, png)

    main = _MainStub(tmp_path / "Output")
    view = ModBuildView(main)
    qtbot.addWidget(main)
    tree = QTreeWidget()
    item = QTreeWidgetItem(["selection.glb", "", ""])
    item.setData(0, Qt.UserRole, {"kind": "import", "path": str(glb)})
    tree.addTopLevelItem(item)

    view._fill_import_materials(item)
    assert item.childCount() == 1
    material = item.child(0)
    assert material.text(0) == "airjordan_euro_01"
    assert material.childCount() == 2, "base colour + normal"

    doc, blob = _read_glb(glb)
    raw, mime = _glb_map_bytes(doc, blob, 0)
    assert raw == png and mime == "image/png"


def test_modbuild_state_keeps_columns_and_expanded_branches(qtbot, qapp, tmp_path):
    mods = tmp_path / "Mods"
    mod = mods / "test.psarc"
    if (STAGE / "ellie-body.pak").is_file():
        _write_mod(mod, (STAGE / "ellie-body.pak").read_bytes())

    class _Main(_MainStub):
        def __init__(self, output):
            super().__init__(output)
            self.paths["mods_source"] = str(mods)

    main = _Main(tmp_path / "Output")
    view = ModBuildView(main)
    qtbot.addWidget(main)
    if mod.exists():
        with qtbot.waitSignal(view.mod_read, timeout=10000):
            view.open_mod(mod)
    # 2026-11-05: tree column 0 is a Stretch header (the layout owns its
    # width), so the persistable widths are tested on interactive columns
    view.tree.setColumnWidth(1, 120)
    view.table.setColumnWidth(1, 300)
    saved = view.state()
    assert saved["tree_cols"][1] == 120
    assert saved["slot_cols"][1] == 300
    assert isinstance(saved["expanded"], list)

    other = ModBuildView(main)
    qtbot.addWidget(other)
    other.apply_state(saved)
    assert other.tree.columnWidth(1) == 120
    assert other.table.columnWidth(1) == 300
    if mod.exists():
        with qtbot.waitSignal(other.mod_read, timeout=10000):
            other.open_mod(mod)
        restored = next(other.tree.topLevelItem(i).child(j)
                        for i in range(other.tree.topLevelItemCount())
                        for j in range(other.tree.topLevelItem(i).childCount())
                        if (other.tree.topLevelItem(i).child(j).data(0, Qt.UserRole) or {})
                        .get("path") == str(mod))
        assert restored.isExpanded(), "the saved branch is open again"


@pytest.mark.skipif(not (STAGE / "ellie-body.pak").is_file(),
                    reason="vanilla_stage fixtures not present")
def test_modbuild_shows_the_streamed_size_instead_of_the_placeholder(qtbot, qapp, tmp_path):
    import sqlite3
    mods = tmp_path / "Mods"
    mod = mods / "test.psarc"
    _write_mod(mod, (STAGE / "ellie-body.pak").read_bytes())

    class _Main(_MainStub):
        def __init__(self, output):
            super().__init__(output)
            self.paths["mods_source"] = str(mods)

    main = _Main(tmp_path / "Output")
    view = ModBuildView(main)
    qtbot.addWidget(main)
    with qtbot.waitSignal(view.mod_read, timeout=10000):
        assert view.open_mod(mod) is True
    row = view._rows[0]

    db = tmp_path / "textures.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE textures(key TEXT, width INTEGER, height INTEGER)")
    con.execute("INSERT INTO textures VALUES (?, 2048, 2048)", (row["key"],))
    con.commit()
    con.close()
    main.paths["textures"] = str(db)

    view._size_cache.clear()
    view._annotate_source_sizes(view._rows)
    assert row["source_width"] == 2048 and row["source_height"] == 2048
    assert row["placeholder"] is True
    assert (row["width"], row["height"]) == (64, 64)


def test_modbuild_watches_project_folders_for_live_updates(qtbot, qapp, tmp_path):
    from project_store import create

    projects = tmp_path / "Projects"
    project = create({"projects": str(projects)}, "Live")

    class _Main(_MainStub):
        def __init__(self, output):
            super().__init__(output)
            self.paths["projects"] = str(projects)

    main = _Main(tmp_path / "Output")
    view = ModBuildView(main)
    qtbot.addWidget(main)
    watched = {str(p).casefold() for p in view._watch_paths()}
    assert str(project / "blender").casefold() in watched
    assert str(project / "build").casefold() in watched
    assert str(projects).casefold() in watched
    assert view._watcher.directories(), "the watcher is armed"


@pytest.mark.skipif(not (STAGE / "ellie-body.pak").is_file(),
                    reason="vanilla_stage fixtures not present")
def test_refresh_keeps_the_branches_the_user_opened(qtbot, qapp, tmp_path):
    mods = tmp_path / "Mods"
    mod = mods / "test.psarc"
    _write_mod(mod, (STAGE / "ellie-body.pak").read_bytes())

    class _Main(_MainStub):
        def __init__(self, output):
            super().__init__(output)
            self.paths["mods_source"] = str(mods)

    main = _Main(tmp_path / "Output")
    view = ModBuildView(main)
    qtbot.addWidget(main)
    with qtbot.waitSignal(view.mod_read, timeout=10000):
        assert view.open_mod(mod) is True
    item = next(view.tree.topLevelItem(i).child(j)
                for i in range(view.tree.topLevelItemCount())
                for j in range(view.tree.topLevelItem(i).childCount())
                if (view.tree.topLevelItem(i).child(j).data(0, Qt.UserRole) or {})
                .get("path") == str(mod))
    assert item.isExpanded()
    pak = item.child(0)
    pak.setExpanded(True)
    view._fill_materials(pak)
    assert pak.childCount() > 0

    view.refresh_all()

    item2 = next(view.tree.topLevelItem(i).child(j)
                 for i in range(view.tree.topLevelItemCount())
                 for j in range(view.tree.topLevelItem(i).childCount())
                 if (view.tree.topLevelItem(i).child(j).data(0, Qt.UserRole) or {})
                 .get("path") == str(mod))
    assert item2.isExpanded(), "a watcher refresh must not close the branch"
    assert item2.child(0).isExpanded(), "the pak branch stays open too"


def test_clearing_the_selection_returns_the_workspace_to_empty(qtbot, qapp, tmp_path):
    """Owner report: a restored outfit filled the view with no way back.

    Clearing is deliberately a view action. The PAK checkboxes in Archives are
    the user's own selection; a clear button that silently unchecked game
    archives would be a trap, so this test also pins that it does not call
    ``apply_character_variant``.
    """
    main = _MainStub(tmp_path)
    view = CharactersView(main)
    qtbot.addWidget(main)
    view._variants = [SimpleNamespace(character="Ellie", label="Winter Patrol",
                                      assembly="Ellie_Winter",
                                      variant_id="ellie-winter",
                                      paks=[], note="")]
    view._exported = set()
    view._fill_tree()
    view._current = view._variants[0]
    view.title.setText("Winter Patrol")
    view.btn_export.setEnabled(True)
    view.btn_clear.setEnabled(True)
    main.cfg["variant_selected"] = "Winter Patrol"
    applied = []
    main.apply_character_variant = lambda label: applied.append(label)

    view._clear_selection()

    assert view._current is None
    assert view.title.text() == "Pick a character"
    assert "unchanged" in view.subtitle.text()
    assert not view.btn_export.isEnabled()
    assert not view.btn_clear.isEnabled()
    assert "variant_selected" not in main.cfg
    assert view.stack.currentWidget() is view.placeholder_box
    assert applied == [], "clearing must not touch the archive selection"
