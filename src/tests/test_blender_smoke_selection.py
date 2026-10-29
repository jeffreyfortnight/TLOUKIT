"""Regression tests for bounded but representative Blender GLB import checks."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import blender_check as BC


class BlenderSmokeSelectionTests(unittest.TestCase):
    def test_prefers_distinct_source_paks_before_testing_more_lods(self):
        glbs = [
            {"file": "parts/LOD0/a.glb", "source_pak": "a.pak", "lod": 0,
             "meshes": 2, "vertices": 100, "max_influences": 4},
            {"file": "parts/LOD1/a.glb", "source_pak": "a.pak", "lod": 1,
             "meshes": 1, "vertices": 50, "max_influences": 4},
            {"file": "parts/LOD0/b.glb", "source_pak": "b.pak", "lod": 0,
             "meshes": 9, "vertices": 20000, "max_influences": 12},
            {"file": "parts/LOD1/b.glb", "source_pak": "b.pak", "lod": 1,
             "meshes": 8, "vertices": 10000, "max_influences": 12},
            {"file": "parts/LOD0/c.glb", "source_pak": "c.pak", "lod": 0,
             "meshes": 6, "vertices": 22000, "max_influences": 12},
        ]
        selected = BC.select_blender_smoke_targets(glbs, limit=3)
        self.assertEqual(len(selected), 3)
        self.assertEqual(len({x["source_pak"] for x in selected}), 3)
        self.assertTrue(all(x["lod"] == 0 for x in selected))
        self.assertEqual({x["source_pak"] for x in selected}, {"a.pak", "b.pak", "c.pak"})

    def test_prioritizes_high_influence_complex_paks(self):
        glbs = [
            {"file": "simple.glb", "source_pak": "simple.pak", "lod": 0,
             "meshes": 1, "vertices": 200, "max_influences": 4},
            {"file": "complex.glb", "source_pak": "complex.pak", "lod": 0,
             "meshes": 9, "vertices": 21000, "max_influences": 12},
            {"file": "mid.glb", "source_pak": "mid.pak", "lod": 0,
             "meshes": 3, "vertices": 600, "max_influences": 8},
        ]
        selected = BC.select_blender_smoke_targets(glbs, limit=2)
        self.assertEqual([x["source_pak"] for x in selected], ["complex.pak", "mid.pak"])

    def test_uses_other_lods_if_capacity_remains(self):
        glbs = [
            {"file": "a0.glb", "source_pak": "a.pak", "lod": 0,
             "meshes": 2, "vertices": 100, "max_influences": 4},
            {"file": "a1.glb", "source_pak": "a.pak", "lod": 1,
             "meshes": 1, "vertices": 60, "max_influences": 4},
            {"file": "a2.glb", "source_pak": "a.pak", "lod": 2,
             "meshes": 1, "vertices": 30, "max_influences": 2},
        ]
        selected = BC.select_blender_smoke_targets(glbs, limit=3)
        self.assertEqual({x["file"] for x in selected}, {"a0.glb", "a1.glb", "a2.glb"})

    def test_ignores_skeleton_only_and_zero_mesh_records(self):
        glbs = [
            {"file": "skeleton.glb", "source_pak": "ellie-skel.pak", "meshes": 0},
            {"file": "empty.glb", "source_pak": "empty.pak", "meshes": 0},
        ]
        self.assertEqual(BC.select_blender_smoke_targets(glbs, limit=8), [])

    def test_limit_is_respected(self):
        glbs = [
            {"file": f"{i}-LOD0.glb", "source_pak": f"{i}.pak", "lod": 0,
             "meshes": i + 1, "vertices": 1000 * (i + 1), "max_influences": 4 + i}
            for i in range(12)
        ]
        self.assertEqual(len(BC.select_blender_smoke_targets(glbs, limit=8)), 8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
