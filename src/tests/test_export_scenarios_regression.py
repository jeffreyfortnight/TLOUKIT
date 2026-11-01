"""2026-10-28: regressions from the owner's report.

Three scenarios the owner hit and that must never come back:

1. After a restart the preset combo showed the remembered preset while
   `_variant_applied` was None, so choosing another preset *added* its PAKs on
   top of the previous one (Ellie 16 = 7 PAK + Lev = 6 PAK -> 13 PAK exported).
   "(none)" then cleared nothing at all.
2. `.blend` was selected in the dialog but never appeared, because one export
   job can publish into several folders (two mod PSARCs, or a game archive plus
   a character-assembly folder) and the scene builder assumed a single root.
3. One game skeleton was staged once per mesh PAK (ellie-skel--2..13.pak); the
   converter then saw thirteen 1074-bone candidates, called it "ambiguous" and
   skipped five Dina player PAKs.

Plus the reporting fix: per-submesh skips are not skipped PAKs.
"""
import sys
import types
import pytest
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))

import character_variants as CV  # noqa: E402
import glb_export as GX  # noqa: E402
import ui_main  # noqa: E402
from selection_index import ArchiveSelectionIndex  # noqa: E402

GAME = r"C:\fake\game\main"
SP_COMMON = GAME + r"\sp-common.psarc"
COMMON = GAME + r"\common.psarc"


class _SaveTimer:
    def start(self):
        pass


class Harness:
    """Duck-typed Main: real selection logic, no Qt widgets."""

    def __init__(self, saved_variant="", checked=()):
        self.mode = "Game"
        self.cfg = {"variant_selected": saved_variant}
        self.archives = [{"path": SP_COMMON, "bytes": 1}, {"path": COMMON, "bytes": 1}]
        self.mods_files = []
        self._checked = set(checked)
        self._unchecked = set()
        self._checked_archives = set()
        self._checked_paks = {k for k in self._checked if str(k).lower().endswith(".pak")}
        self._checked_pak_count_by_archive = {}
        self._selection_indexes = {}
        self._index_cache = {}
        self._mods_index = {}
        self._tree_state = {}
        names = []
        for v in CV.variants(only_verified=False):
            for p in v.paks:
                if p.path not in names:
                    names.append(p.path)
        names.append("actor97/joel-body.pak")  # in no catalog variant
        self._tree_state[SP_COMMON] = {"state": "loaded", "names": list(names)}
        self._tree_state[COMMON] = {"state": "loaded", "names": list(names)}
        self.logs = []
        self._save_timer = _SaveTimer()
        self._variant_applied = None
        self._variant_added_keys = set()
        self.cmb_variant = types.SimpleNamespace(setCurrentIndex=lambda i: None)

    def log_msg(self, level, msg):
        self.logs.append((level, msg))

    def _find_top(self, arch):
        return None

    def _refresh_export_button(self):
        pass

    def _sync_variant_tree_items(self, arch, rawset, selected):
        pass


def _bind(harness):
    for name in ("_all_names", "_selection_index", "_store_index_file_state",
                 "_set_explicit_file_check", "_set_selection_keys",
                 "_variant_resolver", "_uncheck_previous_variant",
                 "_set_archive_whole_selection", "_clear_archive_selection_keys",
                 "_restore_variant_selection", "_clear_other_variant_paks",
                 "apply_character_variant", "on_variant_selected"):
        setattr(harness, name, getattr(ui_main.Main, name).__get__(harness))


def _keys_for(variant_id):
    v = CV.variant_by_id(variant_id)
    out = []
    for p in v.paks:
        arch = SP_COMMON if p.archive == "sp-common" else COMMON
        out.append(f"{arch}\n{p.path}")
    return out


class PresetRestoreTests(unittest.TestCase):
    def test_restart_restores_bookkeeping_so_next_preset_replaces_it(self):
        # Session A ended with Ellie 16 selected (7 PAK) and the preset remembered.
        h = Harness("Ellie — 16 y.o. (patrol)", _keys_for("ellie16"))
        _bind(h)
        self.assertIsNone(h._variant_applied)
        h._restore_variant_selection()
        self.assertEqual(h._variant_applied, "ellie16")

        # Session B: the owner picks Lev — Default + backpack.
        h.apply_character_variant("Lev — Default + backpack")
        for key in _keys_for("ellie16"):
            self.assertNotIn(key, h._checked, f"Ellie 16 PAK survived: {key}")
        for key in _keys_for("lev_backpack"):
            self.assertIn(key, h._checked, f"Lev PAK missing: {key}")
        self.assertEqual(len(h._checked), len(CV.paks_for("lev_backpack")))

    def test_applying_a_preset_removes_another_presets_paks(self):
        # The exact case from the screenshot: Ellie — Default was picked while
        # Ellie 16 PAKs were still ticked, so both characters were exported.
        h = Harness("Ellie — 16 y.o. (patrol)", _keys_for("ellie16"))
        _bind(h)
        h._restore_variant_selection()
        h.apply_character_variant("Ellie — Default")
        for key in _keys_for("ellie16"):
            if key in _keys_for("ellie_default"):
                continue
            self.assertNotIn(key, h._checked, f"Ellie 16 PAK survived: {key}")
        for key in _keys_for("ellie_default"):
            self.assertIn(key, h._checked, f"Ellie Default PAK missing: {key}")

    def test_manual_pak_outside_the_catalog_survives_a_preset(self):
        manual = f"{SP_COMMON}\nactor97/joel-body.pak"  # not in any catalog variant
        h = Harness("", (manual,))
        _bind(h)
        h.apply_character_variant("Lev — Default")
        self.assertIn(manual, h._checked)

    def test_none_after_restart_clears_the_remembered_preset(self):
        h = Harness("Ellie — 16 y.o. (patrol)", _keys_for("ellie16"))
        _bind(h)
        h._restore_variant_selection()
        h.on_variant_selected("(none)")
        self.assertEqual(h._checked, set())
        self.assertEqual(h.cfg["variant_selected"], "")
        self.assertIsNone(h._variant_applied)

    def test_preset_without_selection_is_reported_as_none(self):
        # The combo said "Ellie — Default" but nothing of it was ticked.
        h = Harness("Ellie — Default", ())
        _bind(h)
        h._restore_variant_selection()
        self.assertIsNone(h._variant_applied)
        self.assertEqual(h.cfg["variant_selected"], "")
        self.assertTrue(any("reset to (none)" in m for _lvl, m in h.logs))

    def test_wholesale_archive_check_drops_only_other_presets_paks(self):
        """A whole-PSARC tick must not smuggle another preset's PAKs in.

        Screenshot 75/76: after ticking a whole archive and then choosing a
        preset, the export still contained parts of other variants.
        """
        h = Harness("", ())
        _bind(h)
        h._checked_archives.add(SP_COMMON)          # whole archive ticked
        h._checked.clear()
        h.apply_character_variant("Ellie — Default")
        self.assertNotIn(SP_COMMON, h._checked_archives)
        kept = {k.split("\n", 1)[-1] for k in h._checked}
        lev_only = {toc for _a, toc, _r in CV.paks_for("lev_default")}
        self.assertFalse(kept & lev_only, "PAK of another preset survived")
        # PAKs that belong to no preset stay selected (the user ticked them)
        self.assertIn("actor97/joel-body.pak", kept)

    def test_restart_drops_paks_of_a_second_preset(self):
        # Both Ellie 16 and Ellie Default were ticked when the app was closed;
        # the restored preset must not export two characters.
        keys = _keys_for("ellie16") + _keys_for("ellie_default")
        h = Harness("Ellie — Default", keys)
        _bind(h)
        h._restore_variant_selection()
        for key in _keys_for("ellie16"):
            if key in _keys_for("ellie_default"):
                continue
            self.assertNotIn(key, h._checked, f"stale preset PAK survived: {key}")
        for key in _keys_for("ellie_default"):
            self.assertIn(key, h._checked)
        self.assertTrue(any("removed" in m for _lvl, m in h.logs))

    def test_partially_selected_preset_stays_applied(self):
        keys = _keys_for("ellie16")
        h = Harness("Ellie — 16 y.o. (patrol)", keys[:3])
        _bind(h)
        h._restore_variant_selection()
        self.assertEqual(h._variant_applied, "ellie16")
        # switching away still clears every remaining PAK of that preset
        h.apply_character_variant("Lev — Default")
        for key in keys:
            self.assertNotIn(key, h._checked, key)


class SkeletonAmbiguityTests(unittest.TestCase):
    @staticmethod
    def _rig(bones=4):
        import numpy as np
        names = [f"bone_{i}" for i in range(bones)]
        ibm = np.tile(np.eye(4), (bones, 1, 1))
        ibm[:, :3, 3] = np.arange(bones)[:, None]
        return {"names": names, "parents": [-1] + [0] * (bones - 1), "ibm": ibm}

    def test_identical_copies_of_one_rig_resolve_instead_of_ambiguous(self):
        rig = self._rig()
        skels = {"ellie-skel.pak": rig, "ellie-skel--2.pak": rig, "ellie-skel--3.pak": rig}
        name, why = GX._resolve_skeleton("dina-player-head.pak", 4, skels)
        self.assertEqual(name, "ellie-skel.pak")
        self.assertIn("identical", why)

    def test_same_structure_under_different_names_resolves(self):
        # 2026-10-31 (audit: 452 presets): game rigs ship under different names
        # with the same structure. A skinned mesh references joints by INDEX, so
        # name-only differences are one rig, not an ambiguity.
        a = self._rig()
        b = self._rig()
        b["names"] = ["other_%d" % i for i in range(4)]
        skels = {"a-skel.pak": a, "b-skel.pak": b}
        name, why = GX._resolve_skeleton("dina-player-head.pak", 4, skels)
        self.assertEqual(name, "a-skel.pak")
        self.assertIn("one hierarchy+bind structure", why)

    def test_genuinely_different_rigs_stay_ambiguous(self):
        a = self._rig()
        b = self._rig()
        b["parents"] = [-1, 0, 1, 2]  # a chain instead of a fan: different rig
        skels = {"a-skel.pak": a, "b-skel.pak": b}
        name, why = GX._resolve_skeleton("dina-player-head.pak", 4, skels)
        self.assertIsNone(name)
        self.assertIn("different rigs", why)


@pytest.mark.game
class LookDatabaseTests(unittest.TestCase):
    """Presets come from the game's look table, not from PAK-name guessing."""

    @classmethod
    def setUpClass(cls):
        import game_locator as GL
        root, _how = GL.detect_root("")
        cls.bin = None
        if root:
            for cand in (Path(root) / "build/pc/main/bin.psarc",
                         *sorted(Path(root).glob("**/bin.psarc"))):
                if cand.is_file():
                    cls.bin = cand
                    break
        cls.db = None
        if cls.bin:
            from archive_io import Archive
            import look_database as LD
            arc = Archive(cls.bin)
            try:
                e = arc.entry("dc1/look2/characters.bin")
                cls.db = LD.LookDatabase(e.read(0, e.size))
            finally:
                arc.close()

    def setUp(self):
        if self.db is None:
            self.skipTest("game bin.psarc not available")

    def test_reads_every_look(self):
        looks = self.db.looks()
        self.assertGreater(len(looks), 1000)
        names = {l["name"] for l in looks}
        self.assertIn("ellie-savage-starlight", names)
        self.assertIn("ellie-astro", names)

    def test_savage_starlight_parts_come_from_the_game(self):
        look = next(l for l in self.db.looks() if l["name"] == "ellie-savage-starlight")
        self.assertEqual(look["skeleton"], "ellie-skel")
        self.assertEqual(look["parts"], [
            "ellie-head",
            "ellie-savage-starlight-body",
            "ellie-strand-hair-tucked",
            "ellie-savage-starlight-r-forearm-bandage",
            "ellie-savage-starlight-l-bicep-bandage",
            "ellie-santa-barbara-backpack",
            "ellie-savage-starlight-leg-holster-r",
            "ellie-backpack-gas-can",
        ])

    def test_crossover_skins_have_no_look_record(self):
        # They are material variants of an existing look — the reason 26 of the
        # 80 playable names cannot be built as geometry presets.
        names = {l["name"] for l in self.db.looks()}
        for skin in ("ellie-iconic14-fantavision", "ellie-plaid",
                     "abby-santabarbara-twisted-metal-holster"):
            self.assertNotIn(skin, names)


class FrozenSceneLayoutTests(unittest.TestCase):
    """The .blend script must survive the frozen `_internal` layout.

    2026-10-28 (user report, screenshots 70–72): every export from the EXE said
    "Scene (.blend): NOT written — Blender exit 0". Cause: the script added
    `resources/..` to sys.path, which inside the EXE is `_internal/` — full of
    our own compiled modules. Blender's glTF importer then died with
    "Module use of python312.dll conflicts with this version of Python" and
    Blender still exited 0. Source-tree runs never saw it.
    """

    def test_script_never_puts_the_frozen_internal_dir_on_sys_path(self):
        src = (ROOT / "app" / "resources" / "export_blend_scene.py").read_text(encoding="utf-8")
        self.assertNotIn("sys.path.insert(0, str(Path(__file__).resolve().parent.parent))", src)
        self.assertIn("(_app / 'material_map.py').is_file()", src)

    def test_spec_ships_material_map_beside_the_blender_script(self):
        spec = (ROOT / "TLOUKIT.spec").read_text(encoding="utf-8")
        self.assertIn("app/material_map.py", spec)
        self.assertIn("'resources'", spec)

    def test_blender_log_reason_is_surfaced(self):
        import blend_export as BE
        log = ("Traceback (most recent call last):\n"
               "ImportError: Module use of python312.dll conflicts with this version of Python.\n"
               "Location: C:\\app\\_internal\\resources\\export_blend_scene.py:37\n")
        reason = BE._log_reason(log)
        self.assertIn("ImportError", reason)
        self.assertIn("python312.dll", reason)


class SceneExportTests(unittest.TestCase):
    """One export job, two output folders -> one scene per folder, never a crash."""

    def setUp(self):
        self.calls = []
        self._real = getattr(sys.modules.get("blend_export"), "export_blend", None)
        import blend_export as BE
        self._be = BE
        self._saved = BE.export_blend

        def fake(blender, manifest, progress=None, cancel=None, log=None, fmt="blend"):
            import json
            data = json.loads(Path(manifest).read_text(encoding="utf-8"))
            self.calls.append((str(manifest), [f["file"] for f in data["files"]]))
            return {"ok": 1, "status": "Success", "output": str(Path(manifest).parent / "scene.blend"),
                    "errors": [], "warnings": []}

        BE.export_blend = fake

    def tearDown(self):
        self._be.export_blend = self._saved

    def test_character_set_folder_wins_over_half_empty_archive_folders(self):
        """A preset spanning two archives must give ONE complete scene.

        Screenshot 70: Savage Starlight produced three scenes — sp-common (4
        parts), common (2 parts + rig) and the complete set — instead of one.
        """
        import tempfile
        root = Path(tempfile.mkdtemp(prefix="tloukit-scene-set-"))
        for folder, names in (("sp-common--1", ["body", "bandage"]),
                              ("common--1", ["head", "hair"]),
                              ("Ellie_Set_LOD0--1", ["body", "bandage", "head", "hair"])):
            d = root / folder / "assets" / "GLB" / "parts" / "LOD0"
            d.mkdir(parents=True)
            for n in names:
                (d / f"{n}.glb").write_bytes(b"glTF")
        common_skel = root / "common--1" / "assets" / "GLB" / "skeletons"
        common_skel.mkdir(parents=True)
        (common_skel / "ellie-skel.glb").write_bytes(b"glTF")
        set_dir = root / "Ellie_Set_LOD0--1" / "assets" / "GLB"
        parts = [(root / "sp-common--1" / "assets" / "GLB" / "parts" / "LOD0" / f"{n}.glb", None)
                 for n in ("body", "bandage")]
        parts += [(root / "common--1" / "assets" / "GLB" / "parts" / "LOD0" / f"{n}.glb", None)
                  for n in ("head", "hair")]
        dummy = types.SimpleNamespace()
        res = ui_main.Main._export_scene(dummy, parts, [(set_dir, None)], "", fmt="blend")
        self.assertEqual(res["scenes"], 1, self.calls)
        manifest, files = self.calls[0]
        self.assertIn("Ellie_Set_LOD0--1", manifest)
        self.assertEqual(len(files), 4)
        self.assertEqual(sorted(f.replace("\\", "/") for f in files),
                         ["GLB/parts/LOD0/bandage.glb", "GLB/parts/LOD0/body.glb",
                          "GLB/parts/LOD0/hair.glb", "GLB/parts/LOD0/head.glb"])

    def test_skeleton_only_folder_gets_no_scene(self):
        import tempfile
        root = Path(tempfile.mkdtemp(prefix="tloukit-scene-skel-"))
        parts = root / "sp-common--1" / "assets" / "GLB" / "parts" / "LOD0"
        parts.mkdir(parents=True)
        (parts / "body.glb").write_bytes(b"glTF")
        skel = root / "common--1" / "assets" / "GLB" / "skeletons"
        skel.mkdir(parents=True)
        (skel / "ellie-skel.glb").write_bytes(b"glTF")
        dummy = types.SimpleNamespace()
        res = ui_main.Main._export_scene(dummy, [(parts / "body.glb", None),
                                                 (skel / "ellie-skel.glb", None)],
                                         [], "", fmt="blend")
        self.assertEqual(res["scenes"], 1, self.calls)

    def test_two_archive_folders_get_one_scene_each(self):
        import tempfile
        root = Path(tempfile.mkdtemp(prefix="tloukit-scene-"))
        a = root / "ModA--1" / "assets" / "GLB" / "parts" / "LOD0"
        b = root / "ModB--1" / "assets" / "GLB" / "parts" / "LOD0"
        a.mkdir(parents=True)
        b.mkdir(parents=True)
        (a / "a1.glb").write_bytes(b"glTF")
        (b / "b1.glb").write_bytes(b"glTF")
        (b / "b2.glb").write_bytes(b"glTF")
        dummy = types.SimpleNamespace()
        res = ui_main.Main._export_scene(dummy, [(a / "a1.glb", None), (b / "b1.glb", None),
                                                 (b / "b2.glb", None)], [], "", fmt="blend")
        self.assertEqual(res["ok"], 2)
        self.assertEqual(res["scenes"], 2)
        self.assertEqual(len(self.calls), 2)
        by_root = {str(Path(m).parent.parent.name): [f.replace("\\", "/") for f in files]
                   for m, files in self.calls}
        self.assertEqual(by_root["ModA--1"], ["GLB/parts/LOD0/a1.glb"])
        self.assertEqual(sorted(by_root["ModB--1"]), ["GLB/parts/LOD0/b1.glb",
                                                      "GLB/parts/LOD0/b2.glb"])


class ArchiveRowStateTests(unittest.TestCase):
    """After a restart the archive row must show a partial check, not Unchecked."""

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _row_state(self, checked):
        h = Harness("", checked)
        h._checked_prefix_archives = {str(k).split("\n", 1)[0] for k in checked}
        h._tree_state = {}
        item = ui_main.Main._top_item(h, {"path": SP_COMMON, "bytes": 1}, "Indexed")
        return item.checkState(0)

    def test_restored_selection_shows_partial_checkbox(self):
        from PySide6.QtCore import Qt
        state = self._row_state(_keys_for("ellie16"))
        self.assertEqual(state, Qt.PartiallyChecked)

    def test_no_selection_shows_unchecked(self):
        from PySide6.QtCore import Qt
        self.assertEqual(self._row_state(()), Qt.Unchecked)


class GameBaseColorTests(unittest.TestCase):
    """A material without a colour map still has its colour in `g_baseColorNN`."""

    def setUp(self):
        import material_export as ME
        self.ME = ME

    def test_uses_the_game_constant(self):
        params = [{"name": "g_baseColor01", "values": [0.325, 0.22, 0.145],
                   "suspicious": False}]
        self.assertEqual(self.ME._game_base_color(params),
                         ([0.325, 0.22, 0.145], "g_baseColor01"))

    def test_ignores_overlay_tint_and_short_vectors(self):
        params = [{"name": "g_baseColorOverlayTint01", "values": [0.4, 0.3, 0.2],
                   "suspicious": False},
                  {"name": "g_baseColor02", "values": [0.5], "suspicious": False}]
        self.assertIsNone(self.ME._game_base_color(params))

    def test_no_params_returns_none(self):
        self.assertIsNone(self.ME._game_base_color([]))


class GameRoughnessConstantTests(unittest.TestCase):
    """`g_roughnessNN` is the game's constant for a group without a roughness map."""

    def setUp(self):
        import material_export as ME
        self.ME = ME

    def _params(self, **values):
        return [{"name": k, "values": [v], "suspicious": False} for k, v in values.items()]

    def test_uses_the_base_group_scalar(self):
        chosen = {"BaseColor": {"slot": "g_tNdFetchBaseColor02Map"}}
        got = self.ME._game_roughness_constant(
            self._params(g_roughness01=0.88, g_roughness02=0.31), chosen)
        self.assertEqual(got, (0.31, "g_roughness02"))

    def test_falls_back_to_group_01(self):
        got = self.ME._game_roughness_constant(self._params(g_roughness01=0.22), {})
        self.assertEqual(got, (0.22, "g_roughness01"))

    def test_ignores_range_and_out_of_range_values(self):
        params = [{"name": "g_roughnessRange01", "values": [0.1, 0.9], "suspicious": False},
                  {"name": "g_roughness02", "values": [2.0], "suspicious": False}]
        got = self.ME._game_roughness_constant(params, {})
        self.assertEqual(got, (1.0, "g_roughness02"))

    def test_no_scalar_returns_none(self):
        self.assertIsNone(self.ME._game_roughness_constant(
            self._params(g_specular01=0.5), {}))


class ReportCounterTests(unittest.TestCase):
    def test_submesh_skips_are_not_counted_as_skipped_paks(self):
        src = (ROOT / "app" / "ui_main.py").read_text(encoding="utf-8")
        self.assertIn('str(s.get("status", "")) != "Unsupported submesh"', src)
        self.assertIn("paks_with_glb", src)
        self.assertIn("submesh_skips", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
