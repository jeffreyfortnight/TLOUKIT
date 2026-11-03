"""Hard-link dedupe of identical export files."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import dedupe  # noqa: E402


class DedupeTests(unittest.TestCase):
    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_identical_files_share_one_inode(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            payload = b"x" * 8192
            a = self._write(root / "a" / "one.png", payload)
            b = self._write(root / "b" / "two.png", payload)
            res = dedupe.hardlink_duplicates(root)
            self.assertEqual(res["linked"], 1)
            self.assertGreaterEqual(res["saved"], 8192)
            self.assertEqual(a.stat().st_ino, b.stat().st_ino)
            self.assertEqual(b.read_bytes(), payload)

    def test_different_files_are_left_alone(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            a = self._write(root / "a.png", b"a" * 8192)
            b = self._write(root / "b.png", b"b" * 8192)
            res = dedupe.hardlink_duplicates(root)
            self.assertEqual(res["linked"], 0)
            self.assertNotEqual(a.stat().st_ino, b.stat().st_ino)

    def test_small_files_and_metadata_are_skipped(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self._write(root / "a.json", b"{}")
            self._write(root / "b.json", b"{}")
            self._write(root / "tiny1.png", b"x" * 100)
            self._write(root / "tiny2.png", b"x" * 100)
            res = dedupe.hardlink_duplicates(root)
            self.assertEqual(res["linked"], 0)


if __name__ == "__main__":
    unittest.main()
