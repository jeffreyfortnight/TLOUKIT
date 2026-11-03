"""2026-10-25 agent3: materials export tests.

Covers: dictionary-magic acceptance, canonical-path candidate resolution and
auto-assignment against a real indexed PAK fixture, the data-driven normal
orientation check, and the ExportDialog materials option (offscreen Qt).
"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

FIXTURE = ROOT.parent / "data" / "vanilla_stage" / "ellie-arms.pak"


class TextureFormatMagicTests(unittest.TestCase):
    def test_dictionary_magic_is_accepted_by_parser(self):
        from texture_format import PakView
        self.assertEqual(PakView.MAGIC_PLAIN, 0xA79)
        self.assertEqual(PakView.MAGIC_DICT, 0x10A79)
        src = (ROOT / "app" / "texture_format.py").read_text(encoding="utf-8")
        self.assertIn("h[0] not in (self.MAGIC_PLAIN, self.MAGIC_DICT)", src)


class NormalOrientationTests(unittest.TestCase):
    @staticmethod
    def _wedge():
        # Two faces at an angle: geometric normals vary, so a green-channel
        # bias can only match one of the two Y conventions.
        import numpy as np
        pos = np.array([[-1, -1, 0], [1, -1, 0], [1, 0, 0], [-1, 0, 0],
                        [1, 1, 0.8], [-1, 1, 0.8]], dtype=np.float64)
        uv = np.array([[0, 0], [1, 0], [1, .5], [0, .5], [1, 1], [0, 1]], dtype=np.float64)
        idx = np.array([0, 1, 2, 0, 2, 3, 3, 2, 4, 3, 4, 5], dtype=np.int64)
        return pos, uv, idx

    def _run(self, rgb):
        import numpy as np
        from PIL import Image
        from material_export import normal_orientation
        im = Image.fromarray(np.tile(np.array(rgb, np.uint8), (8, 8, 1)), 'RGB')
        return normal_orientation(*self._wedge(), im)

    def test_flat_normal_map_returns_stored(self):
        orient, margin = self._run((128, 128, 255))
        self.assertEqual(orient, 'stored')

    def test_undecidable_bias_keeps_stored_convention(self):
        # A constant green bias is orthogonal to the geometric normal on any
        # mesh, so it can never prove a flip; the honest result is 'stored'
        # with a zero margin (glTF/OpenGL storage assumed by default).
        plus, margin_p = self._run((128, 255, 128))
        minus, margin_m = self._run((128, 1, 128))
        self.assertEqual(plus, 'stored')
        self.assertEqual(minus, 'stored')
        self.assertLessEqual(margin_p, 0.15)
        self.assertLessEqual(margin_m, 0.15)


class CatalogPathAssignmentTests(unittest.TestCase):
    def test_arms_fixture_assigns_basecolor_by_texture_key(self):
        if not FIXTURE.is_file():
            self.skipTest("vanilla ellie-arms.pak fixture not present")
        import tempfile
        from contextlib import closing
        from archive_io import LocalReader
        from texture_catalog import Catalog, canonical_path
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "cat.sqlite"
            with closing(Catalog(db)) as cat:
                sid, _ = cat.index_reader(FIXTURE, "", LocalReader(FIXTURE), 'pak')
                binds = cat.bindings(sid)
                self.assertTrue(binds)
                base = [b for b in binds if b['role'] == 'BaseColor']
                if not base:
                    self.skipTest("fixture PAK has no BaseColor bindings")
                data = json.loads(base[0]['data'])
                cands, match = cat.candidates_for_binding(base[0])
                self.assertEqual(match, 'key')
                self.assertTrue(cands)
                for c in cands:
                    self.assertEqual(c['key'], base[0]['key'])
                    self.assertEqual(c['canon'], canonical_path(data['ndb']))
                a = cat.assignment(base[0])
                self.assertIsNotNone(a)
                self.assertEqual(a['role'], 'BaseColor')
                self.assertEqual(a['match'], 'key')
                picked = max(cands, key=lambda x: x['width'] * x['height'])
                self.assertEqual(a['texture']['id'], picked['id'])


class KeyIdentityTests(unittest.TestCase):
    """2026-11-01: a modded copy of the same art path must never win.

    Measured on the installed game: DinaNude.psarc ships dina-arms-roughness at
    4096 with key 0xE929C8234E4F02AF while the shipped texture is 1024 with key
    0x093109BACA92A844. Path matching picked the mod; key matching cannot.
    """

    def _catalog(self, tmp):
        from texture_catalog import Catalog
        cat = Catalog(pathlib.Path(tmp) / "cat.sqlite")
        art = r"art/objects/characters/dina/textures/dina-arms-roughness.tga"
        canon = art.rsplit(".", 1)[0]
        game_path = pathlib.Path(tmp) / "build" / "pc" / "main" / "sp-common.psarc"
        mod_path = pathlib.Path(tmp) / "TLOUKIT_Data" / "Mods" / "Source" / "DinaNude.psarc"
        rows = [
            # sid, key, size, file, inner
            ("game", "0x093109BACA92A844", 1024, game_path, "actor97/dina-player-seattle-body.pak"),
            # Same key, smaller: a mod re-encoded the game's own texture.
            ("mod", "0x093109BACA92A844", 512, mod_path, "actor97/dina-player-seattle-body.pak"),
            # Different key: the mod's own 4K replacement of the same art path.
            ("mod4k", "0xE929C8234E4F02AF", 4096, mod_path, "actor97/dina-player-seattle-body.pak"),
        ]
        with cat.db:
            for sid, key, size, target, inner in rows:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"x")
                cat.db.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?)",
                               (sid, str(target), inner, "1:1", "pak", "Success", ""))
                cat.db.execute("INSERT INTO textures VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                               (sid + "-t", sid, key, art, size, size, "BC4",
                                "Confirmed", "test", json.dumps({"fmt": 0x50}), canon))
        return cat

    @staticmethod
    def _binding(sid, key):
        return dict(id="b-" + sid + key, source=sid, key=key,
                    material="objects/characters/dina/dina-arms:default",
                    slot="g_tNdFetchRoughness01Map", role="Roughness",
                    data=json.dumps({"ndb": r"art/objects/characters/dina/textures/dina-arms-roughness.tga"}))

    def test_game_export_never_takes_a_mod_texture(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._catalog(tmp)
            try:
                a = cat.assignment(self._binding("game", "0x093109BACA92A844"))
                self.assertEqual(a["texture"]["width"], 1024)
                self.assertTrue(a["match"].startswith("key"))
            finally:
                cat.close()

    def test_mod_export_takes_its_own_copy_even_when_smaller(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._catalog(tmp)
            try:
                a = cat.assignment(self._binding("mod", "0x093109BACA92A844"))
                self.assertEqual(a["texture"]["width"], 512)
                self.assertEqual(a["match"], "key+origin")
            finally:
                cat.close()

    def test_mod_export_takes_the_mods_4k_replacement(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._catalog(tmp)
            try:
                a = cat.assignment(self._binding("mod4k", "0xE929C8234E4F02AF"))
                self.assertEqual(a["texture"]["width"], 4096)
                self.assertEqual(a["match"], "key")
            finally:
                cat.close()

    def test_game_binding_cannot_reach_a_mod_only_key(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._catalog(tmp)
            try:
                cands, match = cat.candidates_for_binding(
                    self._binding("game", "0xE929C8234E4F02AF"))
                self.assertEqual(cands, [])
                self.assertEqual(match, "key+none")
            finally:
                cat.close()

    def test_path_fallback_is_reported_when_key_is_unknown(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._catalog(tmp)
            try:
                cands, match = cat.candidates_for_binding(
                    self._binding("game", "0xDEADBEEFDEADBEEF"))
                self.assertEqual(match, "path+origin")
                self.assertEqual([c["source"] for c in cands], ["game"])
            finally:
                cat.close()


class PromotionTests(unittest.TestCase):
    """A bigger file with the same art name is used only when it is the same picture."""

    @staticmethod
    def _img(kind='gradient', size=64):
        import numpy as np
        from PIL import Image
        y, x = np.mgrid[0:size, 0:size]
        base = ((x * 4 + y * 3) % 256).astype('uint8')
        if kind == 'inverted':
            base = 255 - base
        rgb = np.dstack([base, (base // 2 + 40).astype('uint8'), (255 - base)])
        return Image.fromarray(rgb, 'RGB')

    def _run(self, kind, same):
        import material_export as ME
        from PIL import Image
        big = self._img(kind, 128)
        # The real case: the smaller copy is the same picture, downscaled.
        small = (big.resize((64, 64), Image.LANCZOS) if same else self._img('inverted', 64))

        class Cat:
            def larger_siblings(self, t):
                return [dict(id='sib', key='0xB', width=128, height=128)]

        t = dict(id='orig', key='0xA', width=64, height=64)
        original = ME.image_for
        ME.image_for = lambda tex, ny='stored': (big, 'sha-big')
        try:
            out_t, out_im, out_sha, proof = ME.promote_if_same_image(
                Cat(), t, small, 'sha-small')
        finally:
            ME.image_for = original
        if same:
            self.assertEqual(out_t['id'], 'sib')
            self.assertIsNotNone(proof)
            self.assertLessEqual(proof['p99_diff'], ME.PROMOTE_P99_MAX)
            self.assertLessEqual(proof['outlier_share'], ME.PROMOTE_OUTLIER_SHARE)
        else:
            self.assertEqual(out_t['id'], 'orig')
            self.assertIsNone(proof)

    def test_same_picture_at_higher_resolution_is_used(self):
        self._run('gradient', same=True)

    def test_different_picture_is_not_substituted(self):
        self._run('inverted', same=False)


class ExportDialogMaterialsOptionTests(unittest.TestCase):
    def test_materials_checkbox_follows_lod0_and_reports_state(self):
        try:
            from PySide6.QtWidgets import QApplication, QDialog
        except Exception:
            self.skipTest("PySide6 unavailable")
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        import export_dialog as ED
        from export_dialog import ExportDialog
        dlg = ExportDialog(None, [(r"C:\g\a.psarc", "actor97/x.pak", "a > actor97/x.pak")])
        try:
            # 2026-11-02: the dialog opens on a recipe (Blender scene = LOD0 +
            # materials). Switch to Custom to exercise the raw LOD/materials rules.
            dlg.cmb_recipe.setCurrentIndex(len(ED.RECIPES) - 1)
            dlg.g_lod.button(0).setChecked(True)
            dlg.cb_materials.setChecked(False)
            dlg.cb_materials.setChecked(False)
            self.assertFalse(dlg.cb_materials.isEnabled())
            self.assertFalse(dlg.materials)
            lod0 = dlg.g_lod.button(1)
            lod0.setChecked(True)
            self.assertTrue(dlg.cb_materials.isEnabled())
            self.assertFalse(dlg.materials)
            dlg.cb_materials.setChecked(True)
            self.assertTrue(dlg.materials)
            # Default is the largest shipped copy: no cap.
            self.assertIsNone(dlg.texture_cap)
            dlg.cb_texcap.setCurrentIndex(3)   # Up to 1024
            self.assertEqual(dlg.texture_cap, 1024)
            dlg.g_lod.button(0).setChecked(True)
            self.assertFalse(dlg.materials)
            self.assertIsNone(dlg.texture_cap)
        finally:
            dlg.close()


if __name__ == "__main__":
    unittest.main()
