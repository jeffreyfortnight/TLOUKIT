"""Guards for UI state that used to fail silently (2026-10-26 review, §3).

§3.2  reload_tree() blocked tree signals with no try/finally: one exception
      inside _populate left the tree blocked for the whole session, so
      checkboxes stopped reacting with no error. That is the exact symptom
      class the user reported.
§3.6  show_inspector() opened a full Catalog (mkdir + PRAGMA + CREATE TABLE)
      on the UI thread for a single-row read on every click.
"""
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))


def test_reload_tree_restores_signal_state_after_a_failure(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication
    from ui_main import Main

    monkeypatch.setenv("TLOUKIT_DATA_DIR", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(Main, "initial_scan", lambda *a, **k: None)
    w = Main()
    try:
        arch = "C:/Fixture/a.psarc"
        w.archives = [dict(path=arch, bytes=2, mtime=1)]
        w._index_cache = {arch: dict(names=["actor97/a.pak"], bytes=2, mtime=1)}
        w._expanded = {arch}

        def boom(*_a, **_k):
            raise RuntimeError("populate failed")

        monkeypatch.setattr(w, "_populate", boom)
        with pytest.raises(RuntimeError):
            w.reload_tree()
        assert w.tree.signalsBlocked() is False
    finally:
        w.texture_browser.shutdown()
        for _ in range(20):
            app.processEvents()
        w.close()


def test_manual_choice_is_read_without_touching_the_schema(tmp_path):
    from texture_browser import TextureBrowser
    from texture_catalog import Catalog

    db = tmp_path / "catalog.sqlite"
    with closing(Catalog(db)) as c:
        with c.db:
            c.db.execute("INSERT INTO choices(binding,texture,role,normal_y,alpha) "
                         "VALUES('b1','t1','BaseColor','stored','OPAQUE')")
    before = db.stat().st_mtime_ns

    # _manual_choice only touches self.db, so an unbound call with a stand-in
    # avoids constructing a QWidget (which needs a QApplication).
    browser = SimpleNamespace(db=db)
    row = TextureBrowser._manual_choice(browser, "b1")
    assert row is not None and row["texture"] == "t1" and row["role"] == "BaseColor"
    assert TextureBrowser._manual_choice(browser, "missing") is None
    assert db.stat().st_mtime_ns == before, "read-only lookup must not rewrite the database"


def test_manual_choice_returns_none_when_the_catalog_is_absent(tmp_path):
    from texture_browser import TextureBrowser

    browser = SimpleNamespace(db=tmp_path / "does-not-exist.sqlite")
    assert TextureBrowser._manual_choice(browser, "b1") is None
    assert not (tmp_path / "does-not-exist.sqlite").exists()


def test_loose_mod_pak_reaches_the_materials_stage(monkeypatch, tmp_path):
    """§3.4: a loose mod .pak must contribute texture ids to its own GLB.

    The old code did `if a is None: continue`, so sid_by_archive[None] stayed
    empty, the target loop skipped every loose-mod GLB and "All materials"
    produced 0 maps with no warning.
    """
    from texture_catalog import Catalog
    import material_export
    from ui_main import Main

    db = tmp_path / "catalog.sqlite"
    with closing(Catalog(db)):
        pass
    loose = Path(__file__).resolve().parents[2] / "data" / "vanilla_stage" / "ellie-body.pak"
    target = tmp_path / "assets" / "GLB" / "parts" / "LOD0" / "loose.glb"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"glTF-not-really")

    seen = {}

    def fake_augment(path, out, cat, ids, root, **kwargs):
        seen["ids"] = list(ids)
        seen["tex_cap"] = kwargs.get("tex_cap")
        return {"assigned": [], "unresolved": []}

    monkeypatch.setattr(material_export, "augment_glb", fake_augment)
    host = SimpleNamespace(paths={"textures": db}, archives=[],
                           _ensure_dict_sources_indexed=lambda *a, **k: 0,
                           _is_mods_arch=lambda a: False)
    summary = Main._augment_with_materials(
        host, [(target, None)], [], [(None, str(loose), "loose")], {}, "jobid")
    assert seen.get("ids"), "loose mod PAK produced no texture ids for its GLB"
    assert summary["files"] == 1


def test_per_part_glb_gets_materials_for_its_archive(monkeypatch, tmp_path):
    """§3.4b: part_targets stores one archive path, not a set.

    Iterating that string walked its characters, so every sid lookup missed and
    per-part LOD0 GLBs were published without textures while the assembly GLB
    (which carries a real set) was textured.
    """
    from texture_catalog import Catalog
    import material_export
    from ui_main import Main

    db = tmp_path / "catalog.sqlite"
    arch = str(tmp_path / "sp-common.psarc")
    with closing(Catalog(db)) as c:
        with c.db:
            c.db.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?)",
                         ("sid1", arch, "actor97/ellie-body.pak", "fp", "archive", "Success", None))
    target = tmp_path / "assets" / "GLB" / "parts" / "LOD0" / "ellie-body.glb"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"glTF-not-really")

    seen = {}

    def fake_augment(path, out, cat, ids, root, **kwargs):
        seen["ids"] = list(ids)
        seen["tex_cap"] = kwargs.get("tex_cap")
        return {"assigned": [], "unresolved": []}

    monkeypatch.setattr(material_export, "augment_glb", fake_augment)
    host = SimpleNamespace(paths={"textures": db}, archives=[],
                           _ensure_dict_sources_indexed=lambda *a, **k: 0,
                           _is_mods_arch=lambda a: False)
    Main._augment_with_materials(host, [(target, arch)], [],
                                 [(arch, "actor97/ellie-body.pak", "label")], {}, "jobid")
    assert seen.get("ids") == ["sid1"]
