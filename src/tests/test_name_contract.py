"""The naming contract of an exported Blender scene.

The scene builder runs inside Blender and cannot be imported here, so the pure
naming functions live in `app/resources/name_contract.py` and are tested directly.
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "resources"))

import name_contract as N  # noqa: E402


class ReadableNameTests(unittest.TestCase):
    def test_game_submesh_becomes_readable(self):
        self.assertEqual(
            N.readable_mesh_name("caruncle_fma_lod0_LODShape0_shader1_merged_partition0"),
            "Caruncle")
        self.assertEqual(
            N.readable_mesh_name("default_head_lod0_LODShape0_shader6_merged_partition0"),
            "Default Head")
        self.assertEqual(
            N.readable_mesh_name("seattle_tshirt_shirt_lod0_LODShape0_shader0_merged_partition0"),
            "Seattle Tshirt Shirt")

    def test_unknown_shape_falls_back_instead_of_inventing(self):
        self.assertEqual(N.readable_mesh_name("", "mesh"), "mesh")
        self.assertEqual(N.readable_mesh_name("___"), "mesh")

    def test_object_name_is_part_dot_label(self):
        self.assertEqual(N.object_name("ellie-head", "default_head_lod0_x"),
                         "ellie-head.Default Head")

    def test_collisions_get_a_number(self):
        used = {"ellie-head.Default Head"}
        self.assertEqual(N.object_name("ellie-head", "default_head_lod0_x", used),
                         "ellie-head.Default Head 2")

    def test_contract_predicate(self):
        self.assertTrue(N.is_readable("ellie-head.Caruncle"))
        self.assertTrue(N.is_readable("ellie-backpack.Default Backpack 3"))
        self.assertFalse(N.is_readable("caruncle_fma_lod0_LODShape0_shader1"))


if __name__ == "__main__":
    unittest.main()
