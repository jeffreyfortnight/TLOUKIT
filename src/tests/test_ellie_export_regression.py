"""Regression tests using the five exact Ellie PAKs supplied with the failure report.

Run from project root: python tests/test_ellie_export_regression.py
No game PSARC is needed; fixture PAK bytes came from the user's selected common archive.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import glb_export as GX
import glb_validate as GV
import pak_caps as CAPS

FIXTURES = Path(os.environ.get('TLOUKIT_ELLIE_FIXTURES', ROOT/'tests/fixtures/ellie_actor97'))
PARTS = ("ellie-arms.pak", "ellie-backpack.pak", "ellie-body.pak", "ellie-head.pak", "ellie-skel.pak")


class EllieExportRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        missing = [n for n in PARTS if not (FIXTURES / n).is_file()]
        if missing:
            # 2026-10-30 (review): the fixture PAKs are not committed to the
            # repository, so a bare checkout used to ERROR here and masked real
            # regressions. Every other fixture-gated file skips honestly; do
            # the same. Set TLOUKIT_ELLIE_FIXTURES to run against real bytes.
            raise unittest.SkipTest(
                f"Ellie fixture PAKs not available (missing: {missing}); "
                "set TLOUKIT_ELLIE_FIXTURES to enable")

    def _run_export(self, selected):
        tmp = tempfile.TemporaryDirectory(prefix="tloukit-ellie-regression-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        stage = base / "stage"
        out = base / "out"
        stage.mkdir()
        for name in selected:
            shutil.copy2(FIXTURES / name, stage / name)
        # PAK converter only sees staged resources; include a shared character skeleton
        # automatically for the selected family parts if present in test fixture set.
        if "ellie-skel.pak" in PARTS and any(n.startswith("ellie-") and n != "ellie-skel.pak" for n in selected):
            if "ellie-skel.pak" not in selected:
                shutil.copy2(FIXTURES / "ellie-skel.pak", stage / "ellie-skel.pak")
                selected = list(selected) + ["ellie-skel.pak"]
        result = GX.export_paks_to_glb(stage, out, selected_pak_names=selected, lod_policy="all")
        return out, result

    def test_mixed_selection_exports_supported_paks_and_reports_backpack(self):
        selected = ["ellie-arms.pak", "ellie-backpack.pak", "ellie-body.pak"]
        out, result = self._run_export(selected)
        files = {g["file"] for g in result["glbs"]}
        # 2026-10-24 agent3: the converter intentionally supports uncompressed
        # skinning (unknown==1, 2026-10-24 mod fix), so the vanilla common.psarc
        # ellie-backpack.pak exports on all four LODs alongside arms/body.
        self.assertEqual(len(result["glbs"]), 13, sorted(files))  # 3 parts x 4 LODs + shared skeleton
        for stem in ("ellie-arms", "ellie-body", "ellie-backpack"):
            for lod in range(4):
                self.assertIn(f"parts/LOD{lod}/{stem}.glb", files)
        self.assertIn("skeletons/ellie-skel.glb", files)
        self._validate_all(out, result)

    def test_head_and_all_supported_fixture_geometry_export(self):
        selected = list(PARTS)
        out, result = self._run_export(selected)
        # 2026-10-24 agent3: 4 exportable parts x 4 LODs + shared skeleton.
        self.assertEqual(len(result["glbs"]), 17, [g["file"] for g in result["glbs"]])
        for stem in ("ellie-arms", "ellie-body", "ellie-head", "ellie-backpack"):
            for lod in range(4):
                self.assertTrue((out / f"parts/LOD{lod}/{stem}.glb").is_file())
        self._validate_all(out, result)

    def test_capability_is_explicit_for_every_supplied_pak(self):
        # 2026-10-24 agent3: unknown==1 uncompressed skin is supported since the
        # 2026-10-24 mod-parity fix, so the vanilla backpack is exportable too.
        expected = {
            "ellie-arms.pak": "Supported",
            "ellie-backpack.pak": "Supported",
            "ellie-body.pak": "Supported",
            "ellie-head.pak": "Supported",
            "ellie-skel.pak": "Supported",
        }
        for name, status in expected.items():
            cap = CAPS.probe(FIXTURES / name)
            self.assertEqual(cap["status"], status, (name, cap))
            self.assertTrue(cap.get("reason"), name)

    def _validate_all(self, out, result):
        structural = []
        for glb in result["glbs"]:
            self.assertTrue((out / glb["file"]).is_file(), glb["file"])
            check = GV.validate_file(out / glb["file"], glb)
            self.assertTrue(check["ok"], (glb["file"], check))
            structural.append(glb["file"])
        self.assertTrue(structural)
        if GV.khronos_available():
            reps, note = GV.khronos_validate_files([out / f for f in structural], out)
            self.assertEqual(len(reps), len(structural), note)
            total_errors = sum((x.get("report") or {}).get("errors", 999) for x in reps)
            total_warnings = sum((x.get("report") or {}).get("warnings", 999) for x in reps)
            self.assertEqual((total_errors, total_warnings), (0, 0), note)


if __name__ == "__main__":
    unittest.main(verbosity=2)
