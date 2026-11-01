"""Regression test for the material -> manifest matching bug (2026-11-01).

The character set repeats the same material once per part, so Blender holds
"...abby-80s-head:default,<uuid>,physical-character.fx" and the same name with a
".001" suffix. The old fallback compared only the first 40 characters, which are
identical for every material of a look, so the second copy silently received the
*earring* textures — Abby's face rendered as grey metal.

`blender_materials` needs bpy at import time but the matching helper does not, so
a stub module is enough to test it outside Blender.
"""
import sys
import types

import pytest

HEAD = ("objects/characters/abby/abby-look-80s/abby-80s-head:default,"
        "63e5ab50-ed69-4f90-8184-c57f9877fd56,physical-character.fx")
EARRINGS = ("objects/characters/abby/abby-look-80s/abby-80s-earrings:default,"
            "9179c9f3-1c60-4f2c-9e1e-2f0d5f2b1a77,physical-character.fx")


@pytest.fixture(scope="module")
def BM():
    if "bpy" not in sys.modules:
        stub = types.ModuleType("bpy")
        stub.types = types.SimpleNamespace()
        stub.data = types.SimpleNamespace()
        sys.modules["bpy"] = stub
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]
                          / "app" / "resources"))
    import blender_materials
    return blender_materials


def test_exact_name_wins(BM):
    by_material = {HEAD: ["head"], EARRINGS: ["earrings"]}
    assert BM._entries_for_material(HEAD, by_material) == ["head"]


def test_duplicate_suffix_keeps_its_own_textures(BM):
    """".001" must map to the same material, not to the first prefix match."""
    by_material = {EARRINGS: ["earrings"], HEAD: ["head"]}
    assert BM._entries_for_material(HEAD + ".001", by_material) == ["head"]
    assert BM._entries_for_material(HEAD + ".007", by_material) == ["head"]


def test_ambiguous_prefix_is_refused_not_guessed(BM):
    """A name that matches several materials must not pick one of them."""
    by_material = {EARRINGS: ["earrings"], HEAD: ["head"]}
    unknown = "objects/characters/abby/abby-look-80s/abby-80s-unknown:default,0,physical-character.fx"
    assert BM._entries_for_material(unknown, by_material) is None


def test_unique_prefix_still_matches(BM):
    """A single unambiguous longer/shorter name is still resolved."""
    by_material = {HEAD: ["head"]}
    assert BM._entries_for_material(HEAD + "-variant", by_material) == ["head"]
