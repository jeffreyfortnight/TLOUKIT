"""Static regressions for the single-search Texture Browser UX contract.

These tests inspect source wiring; they do not replace a visible Windows/Qt GUI test.
"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]


def test_single_search_contract_is_retired():
    """2026-11-05: the shared toolbar search and the Texture catalogue
    were removed by owner decision; every workspace owns its search.
    """
    source = (ROOT / "app" / "ui_main.py").read_text(encoding="utf-8")
    assert "self.search.textChanged" not in source
    assert "open_texture_catalogue" not in source
    assert "texture_browser" not in source


def test_export_dialog_radio_indicators_are_explicitly_visible():
    # The central theme owns radio indicators for every dialog; ui_main applies
    # it once at the root, and ui_theme is the single source of the QSS.
    source = (ROOT / "app" / "ui_main.py").read_text(encoding="utf-8")
    theme = (ROOT / "app" / "ui_theme.py").read_text(encoding="utf-8")
    assert "from ui_theme import QSS" in source
    assert "self.setStyleSheet(QSS)" in source
    assert "QRadioButton::indicator" in theme
    assert "QRadioButton::indicator:checked" in theme
    assert "QRadioButton::indicator:unchecked:hover" in theme


def test_export_completion_reports_skip_reasons_and_blender_checks():
    source = (ROOT / "app" / "ui_main.py").read_text(encoding="utf-8")
    assert "box.setDetailedText(" in source
    assert "Skipped PAK reasons:" in source
    assert "Blender import check:" in source
    assert "replacement_targets" in source
