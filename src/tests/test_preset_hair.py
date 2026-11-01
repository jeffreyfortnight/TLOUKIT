"""2026-10-30: a look with only flyaway strands gets the character's hair look.

The game's look table keeps the main hair as a separate look (`ellie-hair-cloth`),
so `ellie` alone lists `ellie-strand-hair-nocloth` / `-tucked` (173/467/33 verts of
flyaways) and the exported figure was bald. The preset now appends
`<character>-hair-cloth` (part + its own 224-bone rig) when the look has no solid
hair part. Skips itself when the game is not installed.
"""
import pathlib
import sys
import pytest
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))


@pytest.mark.game
class HairLookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import game_locator as GL
        import search_index as SI
        import character_variants as CV
        root, _how = GL.detect_root("")
        if not root:
            raise unittest.SkipTest("game not installed")
        cache = SI.load(ROOT.parent / "TLOUKIT_Data" / "Cache")
        if not cache:
            raise unittest.SkipTest("content index not built")
        # load_from_game replaces the module-level catalog. Other test modules
        # assert on the hand-written ids (`ellie_default`), so the previous state
        # is restored when this class is done.
        cls._saved = (CV.VARIANTS, CV.GAME_CATALOG_SOURCE, CV._GAME_CATALOG_LOADED)
        if not CV.load_from_game(root, cache):
            cls._restore()
            raise unittest.SkipTest("game look table not available")
        cls.CV = CV

    @classmethod
    def _restore(cls):
        import character_variants as CV
        CV.VARIANTS, CV.GAME_CATALOG_SOURCE, CV._GAME_CATALOG_LOADED = cls._saved

    @classmethod
    def tearDownClass(cls):
        cls._restore()

    def test_default_ellie_gets_the_hair_look(self):
        v = self.CV.variant_by_label("Ellie — Default")
        self.assertIsNotNone(v)
        names = [p.path.rsplit("/", 1)[-1] for p in v.paks]
        self.assertIn("ellie-hair-cloth.pak", names)
        self.assertIn("ellie-hair-cloth-skel.pak", names)

    def test_a_look_with_its_own_hair_is_untouched(self):
        # ellie-seattle carries `ellie-seattle-hair-hood-up`; no extra hair look.
        v = self.CV.variant_by_label("Ellie — Seattle")
        self.assertIsNotNone(v)
        names = [p.path.rsplit("/", 1)[-1] for p in v.paks]
        self.assertNotIn("ellie-hair-cloth.pak", names)

    def test_hair_is_added_only_where_it_was_missing(self):
        with_hair = [v for v in self.CV.variants()
                     if any("hair-cloth" in p.path for p in v.paks)]
        self.assertGreater(len(with_hair), 50)
        self.assertLess(len(with_hair), len(self.CV.variants()))


if __name__ == "__main__":
    unittest.main()
