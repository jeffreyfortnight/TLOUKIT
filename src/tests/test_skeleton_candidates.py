"""Pure tests for exact same-archive skeleton candidate discovery."""
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import skeleton_candidates as SC


class SkeletonCandidateTests(unittest.TestCase):
    def test_ellie_family_skeleton(self):
        names = ["actor97/ellie-arms.pak", "actor97/ellie-body.pak", "actor97/ellie-skel.pak"]
        self.assertEqual(SC.find_skeleton_candidates("actor97/ellie-arms.pak", names),
                         ["actor97/ellie-skel.pak"])
        self.assertEqual(SC.find_skeleton_candidates("actor97/ellie-body.pak", names),
                         ["actor97/ellie-skel.pak"])

    def test_part_specific_has_priority(self):
        names = ["actor97/ellie-head.pak", "actor97/ellie-head-skel.pak", "actor97/ellie-skel.pak"]
        self.assertEqual(SC.find_skeleton_candidates("actor97/ellie-head.pak", names),
                         ["actor97/ellie-head-skel.pak", "actor97/ellie-skel.pak"])

    def test_case_insensitive_match_returns_original_toc_spelling(self):
        names = ["Actor97/ELLIE-SKEL.PAK"]
        self.assertEqual(SC.find_skeleton_candidates("actor97/ellie-body.pak", names),
                         ["Actor97/ELLIE-SKEL.PAK"])

    def test_joel_fallback(self):
        names = ["actor97/joel-player-backpack.pak", "actor97/joel-skel.pak"]
        self.assertEqual(SC.find_skeleton_candidates("actor97/joel-player-backpack.pak", names),
                         ["actor97/joel-skel.pak"])

    def test_non_pak_and_missing_skeleton(self):
        self.assertEqual(SC.find_skeleton_candidates("actor97/ellie-body.bin", ["actor97/ellie-skel.pak"]), [])
        self.assertEqual(SC.find_skeleton_candidates("actor97/ellie-body.pak", ["actor97/ellie-arms.pak"]), [])


    def test_exact_vanilla_path_discovers_replacement_target(self):
        game = {
            r"C:\Game\common.psarc": {"names": ["actor97/ellie-intergalactic-arms.pak", "actor97/ellie-skel.pak"]},
            r"C:\Game\sp-common.psarc": {"names": ["actor97/ellie-intergalactic-arms.pak"]},
            r"C:\Mods\ellie_nude_vanilla.psarc": {"names": ["actor97/ellie-intergalactic-arms.pak"]},
        }
        hits = SC.find_replacement_targets(
            "actor97/ELLIE-INTERGALACTIC-ARMS.PAK", game,
            exclude_arches=[r"C:\Mods\ellie_nude_vanilla.psarc"])
        self.assertEqual([a for a, _ in hits], [r"C:\Game\common.psarc", r"C:\Game\sp-common.psarc"])
        self.assertTrue(all(t == "actor97/ellie-intergalactic-arms.pak" for _, t in hits))

    def test_skeleton_ranking_prefers_specific_name_then_replacement_archive(self):
        game = {
            r"C:\Game\counterpart.psarc": {"names": ["actor97/ellie-skel.pak"]},
            r"C:\Game\other.psarc": {"names": ["actor97/ellie-intergalactic-arms-skel.pak", "actor97/ellie-skel.pak"]},
        }
        hits = SC.find_game_skeleton_hits(
            "actor97/ellie-intergalactic-arms.pak", game,
            preferred_arches=[r"C:\Game\counterpart.psarc"])
        # A more specific part rig remains ahead of a generic family rig, even
        # when the family rig is in the archive containing the vanilla counterpart.
        self.assertEqual(hits[0], (r"C:\Game\other.psarc", "actor97/ellie-intergalactic-arms-skel.pak"))
        self.assertIn((r"C:\Game\counterpart.psarc", "actor97/ellie-skel.pak"), hits)

    def test_same_rank_skeleton_prefers_exact_vanilla_counterpart_archive(self):
        game = {
            r"C:\Game\a.psarc": {"names": ["actor97/ellie-skel.pak"]},
            r"C:\Game\z-counterpart.psarc": {"names": ["actor97/ellie-skel.pak"]},
        }
        hits = SC.find_game_skeleton_hits(
            "actor97/ellie-body.pak", game,
            preferred_arches=[r"C:\Game\z-counterpart.psarc"])
        self.assertEqual(hits[0], (r"C:\Game\z-counterpart.psarc", "actor97/ellie-skel.pak"))



if __name__ == "__main__":
    unittest.main(verbosity=2)
