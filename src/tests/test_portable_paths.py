"""The portable folder must stay portable.

Owner report (2026-11-07): after the project folder was copied to a sandbox,
the app still resolved the build source from the *real* ``TLOUKIT_Data``
because settings.json held absolute paths. The build only failed on conversion,
which is the only reason nothing was written into the real data folder.

These tests pin the three rules: relative inside the portable tree, absolute
outside it, and a moved tree follows itself without guessing.
"""
from __future__ import annotations

import json
import pathlib
import shutil

import portable_paths as PP
import settings as S


def _root(base: pathlib.Path) -> pathlib.Path:
    root = base / "TLOUKIT_Data"
    root.mkdir(parents=True, exist_ok=True)
    return root


def test_a_path_inside_the_data_folder_is_stored_relative(tmp_path):
    root = _root(tmp_path)
    value = str(root / "Projects" / "P" / "blender" / "selection.glb")

    encoded = PP.encode(value, root)

    assert encoded == "<DATA_ROOT>\\Projects\\P\\blender\\selection.glb"
    assert PP.decode(encoded, root) == value


def test_an_external_path_stays_absolute(tmp_path):
    root = _root(tmp_path)
    external = str(tmp_path / "Games" / "TLOU2" / "build" / "x.psarc")

    assert PP.encode(external, root) == external
    assert PP.decode(external, root) == external


def test_a_legacy_path_follows_the_moved_folder(tmp_path):
    old = _root(tmp_path / "old")
    new = _root(tmp_path / "new")
    target = new / "Projects" / "P" / "selection.glb"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"glb")

    value, changed = PP.rebase_legacy(str(old / "Projects" / "P" / "selection.glb"), new)

    assert changed is True
    assert value == str(target)


def test_a_lost_external_path_is_never_guessed(tmp_path):
    root = _root(tmp_path)
    missing = str(tmp_path / "Somewhere" / "selection.glb")

    assert PP.rebase_legacy(missing, root) == (missing, False)


def test_settings_survive_a_moved_portable_folder(tmp_path, monkeypatch):
    old = _root(tmp_path / "A")
    source = old / "Projects" / "P" / "blender" / "selection.glb"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"glb")

    monkeypatch.setenv("TLOUKIT_DATA_DIR", str(old))
    S.save_settings({"output_root": str(old / "Output"),
                     "mod_build_view": {"source": str(source), "split": [1, 2, 3]}})

    raw = json.loads((old / "Settings" / "settings.json").read_text(encoding="utf-8"))
    assert str(old) not in json.dumps(raw), "the absolute data path leaked into settings"
    assert raw["mod_build_view"]["source"].startswith("<DATA_ROOT>")

    new = tmp_path / "B" / "TLOUKIT_Data"
    shutil.copytree(old, new)
    monkeypatch.setenv("TLOUKIT_DATA_DIR", str(new))

    loaded = S.load_settings()

    assert loaded["mod_build_view"]["source"] == str(
        new / "Projects" / "P" / "blender" / "selection.glb")
    assert loaded["output_root"] == str(new / "Output")


def test_a_legacy_absolute_setting_is_re_rooted_and_reported(tmp_path, monkeypatch):
    old = _root(tmp_path / "A")
    new = _root(tmp_path / "B")
    target = new / "Projects" / "P" / "blender" / "selection.glb"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"glb")
    (new / "Settings").mkdir(parents=True, exist_ok=True)
    (new / "Settings" / "settings.json").write_text(
        json.dumps({"mod_build_view": {"source": str(old / "Projects" / "P" / "blender" / "selection.glb")}}),
        encoding="utf-8")
    monkeypatch.setenv("TLOUKIT_DATA_DIR", str(new))

    loaded = S.load_settings()

    assert loaded["mod_build_view"]["source"] == str(target)
    assert any(key == "mod_build_view.source" for key, _before, _after in S.path_rebinds()), \
        "a silent re-root would hide the move from the user"
