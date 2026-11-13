"""10.11: a look is the base outfit PLUS the skin's own parts.

Owner report: Grace's hair was drawn on top of Ellie's original hair. The
mod only rewrote the five base hair PAKs named by the Bridge export; 23 Ellie
looks also load their own hair PAK (Seattle, Patrol, Festival, ...), which
stayed vanilla. These tests pin the region detection and the look-table scan.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))

import game_mod as GM  # noqa: E402


HAIR_PAKS = ["ellie-hair-cloth.pak", "ellie-head.pak",
             "ellie-strand-hair-cloth.pak", "ellie-strand-hair-nocloth.pak",
             "ellie-strand-hair-tucked.pak"]


def test_region_token_is_the_shared_part_not_the_character():
    assert GM.region_token(HAIR_PAKS) == "hair"
    assert GM.region_token(["ellie-jacket.pak",
                            "ellie-jacket-cloth.pak"]) == "jacket"
    assert GM.region_token([]) is None


def test_related_paks_come_from_the_game_look_table(monkeypatch, tmp_path):
    import character_variants as CV
    import search_index as SI
    import settings as S

    monkeypatch.setattr(S, "ensure_dirs", lambda: {"cache": str(tmp_path)})
    monkeypatch.setattr(SI, "load", lambda _cache: {"common.psarc": {"names": []}})
    monkeypatch.setattr(CV, "load_from_game", lambda *_a, **_k: True)

    looks = [
        # base look: only the export's PAKs
        SimpleNamespace(paks=[SimpleNamespace(path="actor97/" + n)
                              for n in HAIR_PAKS]),
        # a skin look: base head + its own hair PAK
        SimpleNamespace(paks=[
            SimpleNamespace(path="actor97/ellie-head.pak"),
            SimpleNamespace(path="actor97/ellie-seattle-hair-hood-up.pak"),
            SimpleNamespace(path="actor97/ellie-hair-cloth-skel.pak"),
        ]),
        # another character: must not be pulled in
        SimpleNamespace(paks=[SimpleNamespace(path="actor97/abby-base-hair.pak")]),
    ]
    monkeypatch.setattr(CV, "variants", lambda only_verified=True: looks)

    names, region = GM.related_region_paks("game", HAIR_PAKS,
                                           log=lambda _m: None)
    assert region == "hair"
    assert names == ["ellie-seattle-hair-hood-up.pak"]


def test_a_missing_index_never_invents_related_paks(monkeypatch, tmp_path):
    import search_index as SI
    import settings as S

    monkeypatch.setattr(S, "ensure_dirs", lambda: {"cache": str(tmp_path)})
    monkeypatch.setattr(SI, "load", lambda _cache: {})
    logs = []
    names, region = GM.related_region_paks("game", HAIR_PAKS, log=logs.append)
    assert names == []
    assert region == "hair"
    assert any("no content index" in line for line in logs)


def test_skel_paks_and_other_characters_are_not_hidden(monkeypatch, tmp_path):
    """Only visible geometry of the same region is eligible, never skel PAKs."""
    import character_variants as CV
    import search_index as SI
    import settings as S

    monkeypatch.setattr(S, "ensure_dirs", lambda: {"cache": str(tmp_path)})
    monkeypatch.setattr(SI, "load", lambda _cache: {"common.psarc": {"names": []}})
    monkeypatch.setattr(CV, "load_from_game", lambda *_a, **_k: True)
    monkeypatch.setattr(CV, "variants", lambda only_verified=True: [
        SimpleNamespace(paks=[
            SimpleNamespace(path="actor97/ellie-head.pak"),
            SimpleNamespace(path="actor97/ellie-hair-cloth-skel.pak"),
            SimpleNamespace(path="actor97/ellie-patrol-hair.pak"),
            SimpleNamespace(path="actor97/abby-base-hair.pak"),
        ]),
    ])
    names, _region = GM.related_region_paks("game", HAIR_PAKS,
                                            log=lambda _m: None)
    assert names == ["ellie-patrol-hair.pak"]
