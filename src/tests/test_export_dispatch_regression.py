"""Guard against accidentally launching the same export job twice."""
import ast
import os
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "app" / "ui_main.py"

class ExportDispatchTests(unittest.TestCase):
    def test_dialog_accept_starts_exactly_one_export(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        main = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Main")
        method = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == "_show_export_dialog")
        calls = [n for n in ast.walk(method) if isinstance(n, ast.Call) and
                 isinstance(n.func, ast.Attribute) and n.func.attr == "_run_export_assets"]
        self.assertEqual(len(calls), 1, "accepting ExportDialog must start one job, not a duplicate")

    def test_no_instance_enum_access_in_app(self):
        # PySide6 6.11: QDialog.Accepted works on the class, NOT on instances.
        # Instance access (dlg.Accepted) raises AttributeError and silently kills
        # the slot (dialog never starts the job). Caught by the visible Ellie run.
        import re
        for py in (Path(__file__).resolve().parents[1] / "app").glob("*.py"):
            for i, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
                m = re.search(r"\b(dlg|dialog|box)\.(Accepted|Rejected)\b", line)
                self.assertIsNone(m, f"{py.name}:{i}: instance enum access: {line.strip()}")

    def test_export_dialog_accepts_at_runtime(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
        from PySide6.QtWidgets import QApplication, QDialog
        from PySide6.QtCore import QTimer
        import export_dialog as ED
        app = QApplication.instance() or QApplication([])
        dlg = ED.ExportDialog(None, [("a.psarc", "x/y.pak", "lbl")], "en")
        QTimer.singleShot(200, dlg.accept)
        self.assertEqual(dlg.exec(), QDialog.Accepted)
        # 2026-11-02: the dialog now opens on the "Blender scene" recipe
        # (LOD0 + materials), which is the owner's daily output.
        self.assertEqual(dlg.lod_policy, "lod0")
        self.assertTrue(dlg.materials)

if __name__ == "__main__":
    unittest.main(verbosity=2)
