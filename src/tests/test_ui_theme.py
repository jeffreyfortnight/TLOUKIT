"""Regression guards for the shared TLOUKIT visual system.

This module deliberately has no Qt dependency: the colour tokens and QSS can
be checked in lightweight CI environments that do not ship PySide6.
"""
import re
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))

import ui_theme as Theme


def test_palette_tokens_are_valid_hex_colours():
    assert Theme.COLORS["canvas"] == "#090A0C"
    assert Theme.COLORS["primary"] == "#F2F4F6"
    for name, value in Theme.COLORS.items():
        assert re.fullmatch(r"#[0-9A-Fa-f]{6}", value), (name, value)


def test_qss_has_one_shared_style_for_primary_actions_and_progress():
    assert "QPushButton#primaryAction" in Theme.QSS
    assert "QProgressBar::chunk" in Theme.QSS
    assert "QScrollBar::handle" in Theme.QSS
    assert "QTabBar::tab:selected" in Theme.QSS
    assert "{COLORS[" not in Theme.QSS


def test_semantic_status_colours_are_distinct_from_primary_palette():
    assert Theme.COLORS["success"] not in {
        Theme.COLORS["primary"], Theme.COLORS["text"]
    }
    assert Theme.COLORS["warning"] not in {
        Theme.COLORS["primary"], Theme.COLORS["text"]
    }
    assert Theme.COLORS["danger"] not in {
        Theme.COLORS["primary"], Theme.COLORS["text"]
    }


def test_unknown_colour_token_fails_with_a_useful_message():
    try:
        Theme.color("not-a-real-token")
    except KeyError as exc:
        assert "not-a-real-token" in str(exc)
    else:
        raise AssertionError("unknown theme tokens should not silently fall back")
