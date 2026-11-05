"""Projects: one folder per mod idea, with a manifest and four known folders."""
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import project_store as PS  # noqa: E402


def paths(tmp_path):
    return {"projects": str(tmp_path / "Projects"),
            "mods_source": str(tmp_path / "Mods" / "Source")}


def test_create_makes_the_standard_layout(tmp_path):
    folder = PS.create(paths(tmp_path), "Ellie_Intergalactic",
                       character="Ellie", outfit="Intergalactic")
    assert folder.name == "Ellie_Intergalactic"
    for name in PS.FOLDERS:
        assert (folder / name).is_dir(), name
    data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    assert data["schema"] == PS.SCHEMA
    assert data["character"] == "Ellie"
    assert data["outfit"] == "Intergalactic"


def test_create_is_idempotent_and_keeps_the_manifest(tmp_path):
    root = paths(tmp_path)
    first = PS.create(root, "Ellie_Test", character="Ellie")
    PS.register_export(first, tmp_path / "export" / "job1", recipe="Standard scene")
    again = PS.create(root, "Ellie_Test", outfit="Intergalactic")
    data = PS.load(again)
    assert data["character"] == "Ellie"
    assert data["outfit"] == "Intergalactic"
    assert data["exports"][0]["dir"].endswith("job1"), "the export record survives"


def test_slug_is_windows_safe():
    assert PS.slug('a<b>c:d/e\\f|g?h*i') == "a_b_c_d_e_f_g_h_i"
    assert PS.slug("  trailing dots...  ") == "trailing dots"
    assert PS.slug("") == "Project"


def test_register_export_and_newest_export(tmp_path):
    root = paths(tmp_path)
    folder = PS.create(root, "P")
    old = tmp_path / "export" / "old"
    new = tmp_path / "export" / "new"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    PS.register_export(folder, old)
    PS.register_export(folder, new)
    assert PS.newest_export(folder) == new
    # registering the same dir again must not duplicate it
    PS.register_export(folder, new)
    assert len(PS.load(folder)["exports"]) == 2


def test_scans_lists_imports_textures_and_builds(tmp_path):
    root = paths(tmp_path)
    folder = PS.create(root, "P")
    (folder / "blender" / "selection.glb").write_bytes(b"glTF")
    (folder / "blender" / "notes.txt").write_text("ignored")
    (folder / "textures" / "colour.png").write_bytes(b"png")
    (folder / "build" / "mod.psarc").write_bytes(b"psarc")
    scans = PS.scans(folder)
    assert [p.name for p in scans["imports"]] == ["selection.glb"]
    assert [p.name for p in scans["textures"]] == ["colour.png"]
    assert [p.name for p in scans["builds"]] == ["mod.psarc"]


def test_project_of_finds_the_owner_of_a_mod(tmp_path):
    root = paths(tmp_path)
    folder = PS.create(root, "P")
    mod = folder / "build" / "mod.psarc"
    mod.write_bytes(b"psarc")
    assert PS.project_of(mod, root) == folder
    outside = tmp_path / "elsewhere.psarc"
    outside.write_bytes(b"psarc")
    assert PS.project_of(outside, root) is None


def test_list_projects_is_newest_first(tmp_path):
    root = paths(tmp_path)
    first = PS.create(root, "First")
    second = PS.create(root, "Second")
    import os
    import time
    os.utime(first, (time.time() - 100, time.time() - 100))
    names = [entry["data"]["name"] for entry in PS.list_projects(root)]
    assert names[0] == "Second"
    assert set(names) == {"First", "Second"}


def test_export_project_registration_writes_marker_and_manifest(tmp_path):
    """The Characters export must leave a project and a marker for Blender."""
    from types import SimpleNamespace
    from ui_main import Main

    root = paths(tmp_path)
    job = tmp_path / "Output" / "2026-11-04_120000_abc"
    (job / "characters" / "Ellie_Intergalactic" / "assets").mkdir(parents=True)
    seen = []
    stub = SimpleNamespace(
        paths=root,
        _last_export_root=str(job),
        _export_context={"character": "Ellie", "outfit": "Intergalactic",
                         "recipe": "Standard scene"},
        log_msg=lambda level, text: seen.append((level, text)),
        mod_build_view=SimpleNamespace(refresh_all=lambda: None),
    )

    Main._register_export_project(stub, "Success")

    project = pathlib.Path(root["projects"]) / "Ellie_Intergalactic"
    assert (project / "project.json").is_file()
    assert (project / "source").is_dir()
    data = PS.load(project)
    assert data["exports"][0]["dir"] == str(job)
    marker = json.loads((job / "tloukit_project.json").read_text(encoding="utf-8"))
    assert marker["project"] == str(project)
    assert any("Project:" in text for _level, text in seen)


def test_export_project_registration_skips_failed_exports(tmp_path):
    from types import SimpleNamespace
    from ui_main import Main

    root = paths(tmp_path)
    stub = SimpleNamespace(paths=root, _last_export_root=str(tmp_path),
                           _export_context={}, log_msg=lambda *a: None,
                           mod_build_view=SimpleNamespace(refresh_all=lambda: None))
    Main._register_export_project(stub, "Failed")
    assert not (pathlib.Path(root["projects"])).exists()


def test_outfits_scan_finds_an_export_inside_a_project(qtbot, qapp, tmp_path):
    """The export lives in Projects/<P>/source now; Outfits must still list it."""
    from types import SimpleNamespace
    from PySide6.QtWidgets import QProgressBar, QPushButton, QWidget
    from outfits_view import OutfitsView

    class _Main(QWidget):
        def __init__(self):
            super().__init__()
            self.cfg = {}
            self.paths = {"output_game": str(tmp_path / "Output"),
                          "projects": str(tmp_path / "Projects")}
            self.progress = QProgressBar(self)
            self.btn_cancel = QPushButton(self)
            self.job = None
            self._save_timer = SimpleNamespace(start=lambda: None)

        def log_msg(self, *a):
            pass

        def open_output(self):
            pass

    project = PS.create({"projects": str(tmp_path / "Projects")}, "P")
    glb = (project / "source" / "job1" / "characters"
           / "Ellie_X" / "assets" / "GLB" / "models" / "Ellie_X.glb")
    glb.parent.mkdir(parents=True)
    glb.write_bytes(b"glTF")
    main = _Main()
    view = OutfitsView(main)
    qtbot.addWidget(main)
    assert "Ellie_X" in [o["name"] for o in view._outfits]
