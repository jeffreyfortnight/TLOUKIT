"""2026-10-29: skeleton PAKs that ship more than one JOINT_HIERARCHY.

The guitar free-play rigs in `world-guitar-freeplay.psarc` carry the 1074-joint
character rig plus a 13-joint stub whose SRT and inverse binds disagree by 1.0.
`astra_convert.Pak.skeleton()` used to assert exactly one hierarchy, so the whole
PAK was rejected, the preset fell back to `joel-skel.pak` (893 bones) and every
mesh was skipped — `Joel — Guitar Player` exported 0 of 5 PAKs with no error.

Skips itself when the game is not installed.
"""
import pathlib
import sys
import tempfile
import pytest
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))


def _game_archive(name):
    try:
        import game_locator as GL
        root, _how = GL.detect_root("")
    except Exception:
        return None
    if not root:
        return None
    for cand in (pathlib.Path(root) / name,
                 pathlib.Path(root) / "build/pc/main" / name):
        if cand.is_file():
            return cand
    return None


@pytest.mark.game
@pytest.mark.slow
class MultiHierarchySkeletonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp(prefix="tloukit-mh-"))

    def _stage(self, archive_name, inner):
        archive = _game_archive(archive_name)
        if archive is None:
            self.skipTest(f"{archive_name} not available")
        from archive_io import Archive
        arc = Archive(archive)
        try:
            entry = arc.entry(inner)
            path = self.tmp / pathlib.Path(inner).name
            path.write_bytes(entry.read(0, entry.size))
        finally:
            arc.close()
        return path

    def test_two_hierarchies_pick_the_character_rig(self):
        from vendor import astra_convert as AC
        pak = self._stage("world-guitar-freeplay.psarc",
                          "actor97/joel-guitar-player-skel.pak")
        skel = AC.Pak(pak).skeleton()
        self.assertIsNotNone(skel)
        self.assertEqual(len(skel["names"]), 1074)
        self.assertEqual(skel.get("hierarchies"), 2)
        self.assertTrue(skel.get("rejected_hierarchies"), "the stub must be reported")
        self.assertEqual(skel["srt_mismatch"], [])

    def test_single_hierarchy_is_unchanged(self):
        from vendor import astra_convert as AC
        pak = self._stage("common.psarc", "actor97/ellie-skel.pak")
        skel = AC.Pak(pak).skeleton()
        self.assertEqual(len(skel["names"]), 1074)
        self.assertNotIn("hierarchies", skel)


if __name__ == "__main__":
    unittest.main()
