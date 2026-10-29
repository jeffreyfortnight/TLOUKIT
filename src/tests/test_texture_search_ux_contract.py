"""Static regressions for the single-search Texture Browser UX contract.

These tests inspect source wiring; they do not replace a visible Windows/Qt GUI test.
"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]


def test_main_toolbar_routes_search_to_texture_browser_when_active():
    source = (ROOT / "app" / "ui_main.py").read_text(encoding="utf-8")
    assert "self.search.textChanged.connect(self._on_global_search_changed)" in source
    assert "self.texture_browser.set_search(text)" in source
    assert "Search textures, paths, keys, materials, slots" in source
    assert "QSignalBlocker(self.search)" in source


def test_texture_browser_hides_duplicate_search_and_filters_catalog():
    source = (ROOT / "app" / "texture_browser.py").read_text(encoding="utf-8")
    assert "self.search.hide()" in source
    assert "def set_search(self, text):" in source
    assert "search=self.search.text()" in source
    assert "self.asset.setVisible(linked)" in source
    assert "Textures {start:,}–{end:,} of {total:,} · page {page}/{pages}" in source


def test_export_dialog_radio_indicators_are_explicitly_visible():
    source = (ROOT / "app" / "export_dialog.py").read_text(encoding="utf-8")
    assert "QRadioButton::indicator" in source
    assert "QRadioButton::indicator:checked" in source
    assert "QRadioButton::indicator:unchecked:hover" in source


def test_export_completion_reports_skip_reasons_and_blender_checks():
    source = (ROOT / "app" / "ui_main.py").read_text(encoding="utf-8")
    assert "box.setDetailedText(" in source
    assert "Skipped PAK reasons:" in source
    assert "Blender import check:" in source
    assert "replacement_targets" in source
