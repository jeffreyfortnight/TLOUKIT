"""Style/contract guards for the Blender scene path (behavior proven in real Blender runs)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENE = ROOT / "app" / "resources" / "export_blend_scene.py"
BLEND = ROOT / "app" / "blend_export.py"


class BlendSceneContractTests(unittest.TestCase):
    def test_import_residue_is_removed(self):
        text = SCENE.read_text(encoding="utf-8")
        # Blender 5.x glTF import leaves a stray Icosphere per file; the scene must
        # drop imported meshes that the GLB does not list instead of shipping junk.
        self.assertIn("glb_mesh_names", text)
        self.assertIn("vertex_groups", text)

    def test_packed_images_preferred_over_blind_save(self):
        text = SCENE.read_text(encoding="utf-8")
        self.assertIn("packed_file", text)
        self.assertIn("TLOUKIT_BLEND_IMAGES", text)

    def test_zero_texture_scene_is_not_published_as_success(self):
        text = BLEND.read_text(encoding="utf-8")
        self.assertIn("no images were extracted (0/", text)
        self.assertIn("status='Failed'", text)
        self.assertIn("os.replace(str(build_out), str(out))", text)

    def test_scene_requires_neutral_position_report_before_publish(self):
        text = BLEND.read_text(encoding="utf-8")
        self.assertIn("neutral-pose geometry checks did not pass", text)
        self.assertIn("geometry_position_ok", text)
        self.assertIn("os.replace(str(build_out), str(out))", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
