"""Regression: the export dialog must warn when a selection only partially covers
a known character assembly.

Evidence (2026-10-24): the user's sp-common job exported joel-body/head/hair-cloth/
backpack only. joel-body holds the torso, bare forearms and boots; without
joel-pants (legs) and joel-jacket-nocloth (sleeves) the parts render detached.
Byte comparison proved the GLBs identical to the ASTRA reference, so the only
honest fix is telling the user up front.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from ui_main import Main  # noqa: E402


def _notes(labels):
    return Main._assembly_completeness_notes([(None, None, label) for label in labels])


def test_partial_joel_selection_warns_with_exact_missing_parts():
    notes = _notes([
        "actor97/joel-body.pak", "actor97/joel-head.pak",
        "actor97/joel-hair-cloth.pak", "actor97/joel-backpack.pak",
    ])
    assert notes, "partial selection must produce a warning"
    joined = "\n".join(notes)
    assert "Joel_Default_LOD0" in joined
    assert "joel-pants" in joined and "joel-jacket-nocloth" in joined
    assert "INCOMPLETE" in joined


def test_complete_joel_selection_produces_no_warning():
    notes = _notes([
        "actor97/joel-body.pak", "actor97/joel-pants.pak", "actor97/joel-head.pak",
        "actor97/joel-jacket-nocloth.pak", "actor97/joel-hair-cloth.pak",
    ])
    assert notes == [], f"complete set must not warn, got: {notes}"


def test_unrelated_selection_produces_no_warning():
    notes = _notes(["actor97/arrow.pak", "common/texture-dict.pak"])
    assert notes == []


def test_partial_lev_selection_warns_with_exact_missing_parts():
    notes = _notes(["actor97/lev-body.pak", "actor97/lev-head.pak", "actor97/lev-hair.pak"])
    assert notes, "partial Lev selection must produce a warning"
    joined = "\n".join(notes)
    assert "Lev_Default_LOD0" in joined
    assert "lev-shirt-nojacket" in joined


def test_complete_lev_selection_produces_no_warning():
    notes = _notes([
        "actor97/lev-body.pak", "actor97/lev-shirt-nojacket.pak",
        "actor97/lev-head.pak", "actor97/lev-hair.pak",
    ])
    assert notes == [], f"complete Lev set must not warn, got: {notes}"
