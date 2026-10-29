"""2026-10-25 agent3: export_guard game-archive context collapse.

Character variants legitimately combine parts from several game PSARCs
(sp-common meshes + the family skeleton in common.psarc). Those archives
share one skeleton namespace, so they collapse into a single 'game' context.
Mod containers and loose files keep separate contexts and must never mix
with game parts.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from export_guard import validate_contexts  # noqa: E402

A = r"C:\game\sp-common.psarc"
B = r"C:\game\common.psarc"
M = r"C:\mods\my_pack.psarc"


class GameContextCollapseTests(unittest.TestCase):
    def test_variant_style_cross_archive_selection_is_accepted(self):
        jobs = [(A, "actor97/ellie-intergalactic-body.pak", ""),
                (B, "actor97/ellie-head.pak", ""),
                (B, "actor97/ellie-skel.pak", "")]
        self.assertIsNone(validate_contexts(jobs, game_archives={A, B}))

    def test_guard_rejects_same_family_without_game_archive_set(self):
        # legacy behavior is preserved when no game archives are declared
        jobs = [(A, "actor97/ellie-body.pak", ""), (B, "actor97/ellie-head.pak", "")]
        self.assertTrue(validate_contexts(jobs))

    def test_mod_container_never_merges_with_game_archives(self):
        jobs = [(A, "actor97/ellie-body.pak", ""), (M, "actor97/ellie-armor.pak", "")]
        problem = validate_contexts(jobs, game_archives={A})
        self.assertIsNotNone(problem)
        self.assertIn("ellie", problem)

    def test_loose_files_never_merge_with_game_archives(self):
        jobs = [(A, "actor97/ellie-body.pak", ""), (None, "mods/ellie-hat.pak", "")]
        problem = validate_contexts(jobs, game_archives={A})
        self.assertIsNotNone(problem)

    def test_duplicate_basename_across_game_archives_is_allowed(self):
        # same TOC folder in two game archives: both staged with distinct
        # names; the converter treats them as separate sources instead of
        # refusing the whole export
        jobs = [(A, "actor97/anim-run.pak", ""), (B, "actor97/anim-run.pak", "")]
        self.assertIsNone(validate_contexts(jobs, game_archives={A, B}))

    def test_duplicate_basename_in_different_folders_still_rejected(self):
        # different TOC folders under the collapsed game context remain a
        # genuine ambiguity and keep the legacy refusal
        jobs = [(A, "actor97/anim-run.pak", ""), (B, "world/anim-run.pak", "")]
        problem = validate_contexts(jobs, game_archives={A, B})
        self.assertIsNotNone(problem)
        self.assertIn("Ambiguous duplicate", problem)

    def test_duplicate_basename_across_mod_containers_still_rejected(self):
        jobs = [(M, "actor97/thing.pak", ""), (A, "actor97/thing.pak", "")]
        problem = validate_contexts(jobs, game_archives={A})
        self.assertIsNotNone(problem)
        self.assertIn("Ambiguous duplicate", problem)

    def test_whole_archive_family_split_across_game_folders_is_accepted(self):
        # 2026-10-26 review: shipped data splits 22 three-letter families across
        # actor97/ and pak68/ (e.g. afm-brewery-* vs afm-accessibility-*). Those
        # are unrelated props sharing a prefix, not competing rigs, so a whole
        # sp-common.psarc selection must not be refused before staging.
        jobs = [(A, "actor97/afm-brewery-glass-pint-a.pak", ""),
                (A, "pak68/afm-accessibility-phys.pak", ""),
                (A, "pak68/afm-accessibility.pak", "")]
        self.assertIsNone(validate_contexts(jobs, game_archives={A}))

    def test_family_split_is_still_rejected_outside_the_game_namespace(self):
        jobs = [(None, r"C:\mods\a\afm-brewery-glass.pak", ""),
                (None, r"C:\mods\b\afm-accessibility.pak", "")]
        problem = validate_contexts(jobs)
        self.assertIsNotNone(problem)
        self.assertIn("afm", problem)


if __name__ == "__main__":
    unittest.main()
