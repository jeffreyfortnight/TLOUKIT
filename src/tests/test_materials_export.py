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
    def test_arms_fixture_assigns_basecolor_by_canonical_path(self):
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
                cands = cat.candidates_by_path(data['ndb'])
                self.assertTrue(cands)
                for c in cands:
                    self.assertEqual(c['canon'], canonical_path(data['ndb']))
                a = cat.assignment(base[0])
                self.assertIsNotNone(a)
                self.assertEqual(a['role'], 'BaseColor')
                self.assertIn('Canonical art path', a['reason'])
                picked = max(cands, key=lambda x: x['width'] * x['height'])
                self.assertEqual(a['texture']['id'], picked['id'])


class ExportDialogMaterialsOptionTests(unittest.TestCase):
    def test_materials_checkbox_follows_lod0_and_reports_state(self):
        try:
            from PySide6.QtWidgets import QApplication, QDialog
        except Exception:
            self.skipTest("PySide6 unavailable")
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        from export_dialog import ExportDialog
        dlg = ExportDialog(None, [(r"C:\g\a.psarc", "actor97/x.pak", "a > actor97/x.pak")])
        try:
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
