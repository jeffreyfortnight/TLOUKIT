"""Material builder: real PAK fixtures, glTF channel packing, honest unresolved.

No game install is required for the fixture tests. The last test uses the live
game + texture catalogue when present and is skipped otherwise.
"""
import json
import os
import pathlib
import shutil
import struct
import sys
import tempfile
import pytest
import unittest
from contextlib import closing

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

FIXTURES = ROOT.parent / "data" / "vanilla_stage"
ARMS = FIXTURES / "ellie-arms.pak"
SKEL = FIXTURES / "ellie-skel.pak"


def read_glb(path):
    raw = pathlib.Path(path).read_bytes()
    magic, _ver, _total = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67
    off = 12
    g = None
    while off < len(raw):
        ln, typ = struct.unpack_from("<I4s", raw, off)
        if typ == b"JSON":
            g = json.loads(raw[off + 8:off + 8 + ln])
        off += 8 + ln + (-ln % 4)
    return g


def export_fixture(tmp):
    """Stage arms+skeleton, export GLB, return the LOD0 arms file."""
    import glb_export as GX
    stage = tmp / "stage"
    out = tmp / "out"
    stage.mkdir()
    shutil.copy2(ARMS, stage / ARMS.name)
    shutil.copy2(SKEL, stage / SKEL.name)
    res = GX.export_paks_to_glb(stage, out, selected_pak_names=[ARMS.name, SKEL.name],
                                lod_policy="lod0")
    return out / "parts/LOD0/ellie-arms.glb", res


def synthetic_image_for(t, normal_y="stored"):
    """Deterministic stand-in for the BC decoder in unit tests.

    The material pipeline only needs pixels with the game's packed layout
    (R=roughness, G=AO, B=metalness). Real BC decoding is covered by the
    opt-in live test and by the end-to-end export.
    """
    import numpy as np
    from PIL import Image
    arr = np.zeros((8, 8, 3), np.uint8)
    arr[:, :, 0] = 200
    arr[:, :, 1] = 240
    arr[:, :, 2] = 10
    return Image.fromarray(arr, "RGB"), "synthetic"


@unittest.skipUnless(ARMS.is_file() and SKEL.is_file(), "vanilla PAK fixtures not present")
@pytest.mark.game
@pytest.mark.slow
class BuilderOnRealPakTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        # The converter keeps large numpy/PIL buffers alive in reference cycles.
        # Collect them while the interpreter is fully alive instead of at exit.
        import gc
        gc.collect()

    def _augment(self, glb, cat, sid, tmp):
        import material_export as ME
        from unittest import mock
        with mock.patch.object(ME, "image_for", synthetic_image_for):
            return ME.augment_glb(glb, glb, cat, sid, tmp)

    def test_materials_are_replaced_not_appended(self):
        from texture_catalog import Catalog
        from material_export import augment_glb
        from archive_io import LocalReader

        with tempfile.TemporaryDirectory(prefix="tloukit-mat-") as td:
            tmp = pathlib.Path(td)
            glb, _ = export_fixture(tmp)
            db = tmp / "cat.sqlite"
            with closing(Catalog(db)) as cat:
                sid, _ = cat.index_reader(ARMS, "", LocalReader(ARMS), "pak")
                rec = self._augment(glb, cat, sid, tmp)

            g = read_glb(glb)
            self.assertEqual(len(g["materials"]), len(g["meshes"]))
            self.assertFalse([m["name"] for m in g["materials"] if m["name"].endswith("_preview")])
            self.assertEqual(rec["materials"], len(g["meshes"]))
            self.assertGreaterEqual(rec["textured"], 1)

            # every texture must point at an existing image
            for tex in g.get("textures", []):
                self.assertLess(tex["source"], len(g["images"]))
            self.assertEqual(len(g.get("images", [])), len(g.get("textures", [])))

            textured = [m for m in g["materials"] if m["extras"]["tloukit"]["status"] == "textured"]
            self.assertTrue(textured)
            full = [m for m in textured
                    if "metallicRoughnessTexture" in m["pbrMetallicRoughness"]
                    and "occlusionTexture" in m and "normalTexture" in m]
            self.assertTrue(full, "no material received the full PBR set")
            mat = full[0]
            pbr = mat["pbrMetallicRoughness"]
            self.assertIn("baseColorTexture", pbr)
            self.assertEqual(mat["doubleSided"], True)

            # record keeps the provenance needed to audit the choice
            rec_map = mat["extras"]["tloukit"]["maps"][0]
            for key in ("role", "channel", "width", "height", "format", "source_kind", "canon"):
                self.assertIn(key, rec_map)

            # Honest fallback: anything not textured carries a reason.
            for m in g["materials"]:
                info = m["extras"]["tloukit"]
                if info["status"] == "unresolved":
                    self.assertTrue(info["unresolved"], m["name"])
                    self.assertIn("[unresolved]", m["name"])
                    for u in info["unresolved"]:
                        self.assertTrue(u.get("reason"))
            # 2026-10-27: overlay slots (blood/burn/mud/micro-detail) are no
            # longer "unresolved" — they are classified as layers and exported
            # as PNGs. The contract is that no binding is silently dropped:
            # every material either uses it, exports it as a layer, or explains
            # why it cannot.
            any_layers = [m["extras"]["tloukit"]["layers"] for m in g["materials"]
                          if m["extras"]["tloukit"].get("layers")]
            self.assertTrue(any_layers or rec["unresolved"])
            for layers in any_layers:
                self.assertTrue(all(layer.get("role") for layer in layers))


class RoughnessChannelTests(unittest.TestCase):
    """The game packs R=roughness; glTF wants it in G. Luminance is wrong."""

    def test_channel_extraction(self):
        import numpy as np
        from PIL import Image
        from material_export import _channel_image
        arr = np.zeros((4, 4, 3), np.uint8)
        arr[:, :, 0] = 200   # roughness
        arr[:, :, 1] = 240   # AO
        arr[:, :, 2] = 10    # metalness
        im = Image.fromarray(arr, "RGB")
        r = np.asarray(_channel_image(im, "r"))
        g = np.asarray(_channel_image(im, "g"))
        b = np.asarray(_channel_image(im, "b"))
        self.assertTrue((r == 200).all())
        self.assertTrue((g == 240).all())
        self.assertTrue((b == 10).all())
        # luminance would be ~0.21*200+0.72*240+0.07*10 = 215: wrong channel
        self.assertNotEqual(int(np.asarray(im.convert("L")).mean()), 200)

    def test_cap_downscales_without_stretching(self):
        from material_export import pick_texture
        big = [dict(id="a", width=2048, height=1024, format="BC1", data="{}",
                    inner_path="texturedict3/x.pak", key="0x1", source="s",
                    confidence="Confirmed")]
        t, down = pick_texture(big, None)
        self.assertEqual((t["width"], t["height"]), (2048, 1024))
        self.assertFalse(down)
        # Nothing at or below the cap: keep the smallest source and downscale.
        t, down = pick_texture(big, 1024)
        self.assertEqual(t["id"], "a")
        self.assertTrue(down)
        cand = big + [dict(id="b", width=512, height=256, format="BC1", data="{}",
                           inner_path="actor97/y.pak", key="0x2", source="s",
                           confidence="Confirmed")]
        t, down = pick_texture(cand, 1024)
        self.assertEqual(t["id"], "b")
        self.assertFalse(down)


@pytest.mark.game
@pytest.mark.slow
class LiveFaceMaterialTests(unittest.TestCase):
    """The user-facing contract: Ellie's face must carry a real 1024 base colour.

    Runs only where the game and an indexed catalogue exist; never downloads or
    writes to the catalogue (it skips if the head PAK was never indexed).
    """

    @classmethod
    def setUpClass(cls):
        # Opt-in: this test opens the real 3.6 GB catalogue and the installed
        # game. Run it explicitly:
        #   TLOUKIT_LIVE_MATERIALS=1 pytest tests/test_material_builder.py -q
        # (Windows: set TLOUKIT_LIVE_MATERIALS=1 && pytest ...)
        if os.environ.get("TLOUKIT_LIVE_MATERIALS") != "1":
            raise unittest.SkipTest("set TLOUKIT_LIVE_MATERIALS=1 to test against the installed game")
        try:
            import game_locator
            cls.game = pathlib.Path(game_locator.detect_root()[0])
        except Exception:
            cls.game = None
        cls.db = ROOT.parent / "TLOUKIT_Data" / "State" / "textures.sqlite"
        cls.psarc = (cls.game / "common.psarc") if cls.game else None
        if not (cls.psarc and cls.psarc.is_file() and cls.db.is_file()):
            raise unittest.SkipTest("live game or texture catalogue not available")

    @classmethod
    def tearDownClass(cls):
        # Decoded BC images are freed by the C decoder; collect while every
        # extension module is still loaded (otherwise the interpreter can crash
        # during final GC, after the test summary).
        import gc
        gc.collect()

    def test_face_gets_1024_basecolor_roughness_ao_normal(self):
        from contextlib import closing
        from archive_io import Archive
        from texture_catalog import Catalog
        from material_export import augment_glb
        import glb_export as GX

        with closing(Catalog(self.db)) as cat:
            row = cat.db.execute(
                "SELECT id FROM sources WHERE path=? AND inner_path=? AND status='Success'",
                (str(self.psarc), "actor97/ellie-head.pak")).fetchone()
            if not row:
                self.skipTest("ellie-head.pak is not indexed in the local catalogue")
            sid = row[0]

            with tempfile.TemporaryDirectory(prefix="tloukit-face-") as td:
                tmp = pathlib.Path(td)
                stage = tmp / "stage"
                stage.mkdir()
                with closing(Archive(self.psarc)) as a:
                    for inner in ("actor97/ellie-head.pak", "actor97/ellie-skel.pak"):
                        entry = a.entry(inner)
                        (stage / inner.rsplit("/", 1)[-1]).write_bytes(entry.read(0, entry.size))
                res = GX.export_paks_to_glb(stage, tmp / "out",
                                            selected_pak_names=["ellie-head.pak", "ellie-skel.pak"],
                                            lod_policy="lod0")
                glb = tmp / "out" / "parts/LOD0/ellie-head.glb"
                self.assertTrue(glb.is_file(), [g["file"] for g in res["glbs"]])
                # Real BC decoding on purpose: this is the live-data contract.
                rec = augment_glb(glb, glb, cat, sid, tmp)

                g = read_glb(glb)
                face = [m for m in g["materials"]
                        if m["extras"]["tloukit"]["game_material"].startswith(
                            "objects/characters/ellie/head:")]
                self.assertTrue(face, [m["name"] for m in g["materials"]])
                maps = {mp["role"]: mp for mp in face[0]["extras"]["tloukit"]["maps"]}
                self.assertIn("BaseColor", maps)
                self.assertEqual((maps["BaseColor"]["width"], maps["BaseColor"]["height"]),
                                 (1024, 1024))
                self.assertEqual(maps["BaseColor"]["source_kind"], "dict")
                for role in ("Roughness", "AO", "Normal"):
                    self.assertIn(role, maps, sorted(maps))
                    self.assertEqual(maps[role]["width"], 1024, role)
                self.assertFalse([m["name"] for m in g["materials"]
                                  if m["name"].endswith("_preview")])
                self.assertGreaterEqual(rec["textured"], 7)


if __name__ == "__main__":
    unittest.main(verbosity=2)
