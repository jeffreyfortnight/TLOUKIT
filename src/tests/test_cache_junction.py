"""Regression test (2026-10-30 review): a directory junction inside Cache/Temp
is unlinked as a link, never traversed.

Windows junctions report ``is_symlink() == False`` on CPython, so the old
``cache_ops.remove_children_only`` fell through to the ``is_dir()`` branch and
``shutil.rmtree`` emptied the junction's TARGET directory — the exact outcome
the module docstring promises can never happen.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

import cache_ops as CO  # noqa: E402


@unittest.skipUnless(os.name == "nt", "directory junctions are a Windows reparse point")
class CacheJunctionGuardTests(unittest.TestCase):
    def _junction(self, target: Path, link: Path) -> None:
        # mklink /J needs no administrator rights, unlike a real symlink.
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, capture_output=True)

    def test_junction_child_is_unlinked_and_target_survives(self):
        with tempfile.TemporaryDirectory(prefix="tloukit-junction-") as td:
            tmp = Path(td)
            data_root = tmp / "TLOUKIT_Data"
            session = data_root / "Cache" / "session"
            session.mkdir(parents=True)
            target = tmp / "precious-target"
            target.mkdir()
            (target / "keep.txt").write_text("do not delete", encoding="utf-8")
            link = session / "link"
            self._junction(target, link)
            self.assertTrue(link.exists(), "junction was not created")

            res = CO.remove_children_only(session, data_root, "junction test")

            self.assertFalse(link.exists(), "junction itself must be removed")
            self.assertTrue((target / "keep.txt").is_file(),
                            "junction TARGET content must never be deleted")
            self.assertGreaterEqual(res["removed_files"], 1)

    def test_plain_subdirectory_child_still_removed(self):
        with tempfile.TemporaryDirectory(prefix="tloukit-junction-") as td:
            tmp = Path(td)
            data_root = tmp / "TLOUKIT_Data"
            session = data_root / "Temp" / "job"
            (session / "nested").mkdir(parents=True)
            (session / "nested" / "f.bin").write_bytes(b"x")

            res = CO.remove_children_only(session, data_root, "plain test")

            self.assertFalse((session / "nested").exists())
            # removed_dirs counts the direct child; files inside it go with
            # the rmtree and are not counted per-file.
            self.assertEqual(res["removed_dirs"], 1)


if __name__ == "__main__":
    unittest.main()
