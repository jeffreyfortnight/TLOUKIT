"""Regression tests for named fallback rigs in community-mod filenames."""
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

import skeleton_candidates as SC  # noqa: E402


def test_decorated_ellie_mod_includes_base_family_skeleton():
    filename = r"C:\Mods\ellie821-intergalactic-jacket.pak"
    candidates = SC.wanted_skeleton_basenames(filename)
    assert candidates[:3] == [
        "ellie821-intergalactic-jacket-skel.pak",
        "ellie821-skel.pak",
        "ellie-skel.pak",
    ]


def test_game_index_can_resolve_stripped_family_name():
    filename = r"C:\Mods\ellie821-intergalactic-jacket.pak"
    index = {
        r"C:\Games\common.psarc": {
            "names": ["actor97/ellie-skel.pak", "actor97/abby-skel.pak"]
        }
    }
    hits = SC.find_game_skeleton_hits(filename, index)
    assert hits == [(r"C:\Games\common.psarc", "actor97/ellie-skel.pak")]


def test_normal_digit_suffixed_character_variant_keeps_specific_rig_first():
    candidates = SC.wanted_skeleton_basenames("actor97/ellie14-iconic-body.pak")
    assert candidates[:3] == [
        "ellie14-iconic-body-skel.pak",
        "ellie14-skel.pak",
        "ellie-skel.pak",
    ]
