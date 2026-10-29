"""2026-10-24 agent3: catalog integrity + skeleton resolver rules.

Pure data tests: no game files required. The resolver checks use synthetic
skeleton dictionaries ({pak_name: {'names': [...]}}) exactly like the
production resolver consumes them.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))

import character_variants as CV  # noqa: E402
import glb_export as GX  # noqa: E402


class CatalogIntegrityTests(unittest.TestCase):
    def test_every_variant_has_unique_id_label_and_assembly(self):
        ids, labels, assemblies = [], [], []
        for v in CV.variants(only_verified=False):
            ids.append(v.variant_id)
            labels.append(v.label)
            assemblies.append(v.assembly)
        self.assertEqual(len(ids), len(set(ids)), "duplicate variant ids")
        self.assertEqual(len(labels), len(set(labels)), "duplicate labels")
        self.assertEqual(len(assemblies), len(set(assemblies)), "duplicate assembly names")

    def test_every_pak_ref_is_actor97_pak_with_known_archive(self):
        for v in CV.variants(only_verified=False):
            self.assertTrue(v.paks, v.variant_id)
            for p in v.paks:
                self.assertIn(p.archive, CV.ARCHIVE_FILES, p)
                self.assertTrue(p.path.startswith("actor97/"), p)
                self.assertTrue(p.path.endswith(".pak"), p)
                self.assertTrue(p.role, p)

    def test_each_variant_carries_a_skeleton_and_body_like_part(self):
        for v in CV.variants(only_verified=True):
            roles = {p.role for p in v.paks}
            self.assertIn("skeleton", roles, (v.variant_id, roles))
            self.assertTrue(roles & {"body", "jacket", "legs"}, (v.variant_id, roles))

    def test_recipes_match_assemblies_after_import(self):
        # astra_convert merges catalog recipes when importable; existing
        # literal recipe names always win. The catalog superset guarantee:
        # selecting a full variant must always satisfy the literal recipe
        # (the catalog additionally carries skeleton-only PAKs for export).
        from vendor import astra_convert as AC
        merged = dict(AC.ASSEMBLIES)
        for name, parts in CV.assembly_recipes().items():
            self.assertIn(name, merged, name)
            missing = set(merged[name]) - set(parts)
            self.assertFalse(missing, f"{name}: literal parts outside catalog: {missing}")

    def test_default_recipe_includes_the_jacket_layer(self):
        # 2026-10-25 layer test: without the jacket the upper back of the
        # common.psarc innershirt is open in the raw data.
        v = CV.variant_by_id("ellie_default")
        paths = {p.path for p in v.paks}
        self.assertIn("actor97/ellie-jacket-cloth.pak", paths)
        self.assertIn("actor97/ellie-jacket-cloth-skel.pak", paths)

    def test_excluded_paks_are_documented(self):
        self.assertTrue(CV.EXCLUDED_PAKS)


class SkeletonResolverRuleTests(unittest.TestCase):
    @staticmethod
    def _skel(name, count):
        return {name: {"names": [f"b{i}" for i in range(count)]}}

    def test_sub_family_rule_pairs_ellie14_with_its_own_rig(self):
        skels = dict(self._skel("ellie-14-skel.pak", 833), **self._skel("ellie-skel.pak", 1074))
        src, why = GX._resolve_skeleton("ellie-14-body.pak", 833, skels)
        self.assertEqual(src, "ellie-14-skel.pak")
        self.assertIn("sub-family", why)

    def test_ellie14_never_pairs_with_the_adult_rig(self):
        skels = self._skel("ellie-skel.pak", 1074)
        src, why = GX._resolve_skeleton("ellie-14-body.pak", 833, skels)
        self.assertIsNone(src)
        self.assertIn("1074", why)

    def test_age_suffixed_family_uses_base_character_skeleton(self):
        skels = self._skel("ellie-skel.pak", 1074)
        for pak, bones in (("ellie16-backpack.pak", 1074),
                           ("ellie16-patrol-body.pak", 1074),
                           ("ellie14-iconic-arms.pak", 1074)):
            src, why = GX._resolve_skeleton(pak, bones, skels)
            self.assertEqual(src, "ellie-skel.pak", pak)
            self.assertIn("character-family", why)

    def test_part_specific_rule_still_wins(self):
        skels = dict(self._skel("ellie-santa-barbara-hair-cloth-skel.pak", 220),
                     **self._skel("ellie-skel.pak", 1074))
        src, why = GX._resolve_skeleton("ellie-santa-barbara-hair-cloth.pak", 220, skels)
        self.assertEqual(src, "ellie-santa-barbara-hair-cloth-skel.pak")
        self.assertIn("part-specific", why)

    def test_legacy_joel_fallback_untouched(self):
        skels = self._skel("joel-skel.pak", 893)
        src, why = GX._resolve_skeleton("joel-body.pak", 893, skels)
        self.assertEqual(src, "joel-skel.pak")


if __name__ == "__main__":
    unittest.main()
