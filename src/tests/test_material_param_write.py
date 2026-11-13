"""In-place material parameter patch: a same-size write changes only the value.

The writer (game_mod.edit_mod_param, material_params.locate_param) reuses the
proven reader walk — the 24-byte parameter table with fixup-resolved pointers —
and must never touch pages, textures or other materials. These tests pin the
contract on real fixtures: read back equals the written values and every byte
outside the value words is identical.
"""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))

BODY = ROOT.parent / "data" / "vanilla_stage" / "ellie-body.pak"
MOD = ROOT.parent / "data" / "mod" / "ellie_nude_vanilla.psarc"


def _first_param(pak_data, min_count=1, max_count=4):
    """(material_string, material_addr, locate dict) for the first material
    that carries a small finite float parameter — fixture-driven discovery,
    no hardcoded material or parameter names."""
    import material_params as MP
    view = MP.view_over_bytes(pak_data)
    for row in view.bindings():
        for name in sorted({p["name"] for p in
                            (MP.read_params_of(view, row["material_addr"]) or [])
                            if p.get("name")}):
            loc = MP.locate_param(view, row["material_addr"], name)
            if loc and min_count <= loc["count"] <= max_count:
                finite = all(abs(v) < 1e6 for v in loc["values"])
                if finite:
                    return str(row["material"]), row["material_addr"], loc
    return None


def test_patch_one_param_in_a_standalone_pak():
    """A direct PAK patch: value words change, every other byte stays."""
    if not BODY.exists():
        pytest.skip("vanilla_stage fixture not present")
    import material_params as MP
    import struct
    pak_data = BODY.read_bytes()
    found = _first_param(pak_data)
    assert found, "no float parameter found in the fixture"
    material, _addr, loc = found
    new_values = [v + 0.05 for v in loc["values"]]
    words = struct.pack("<%df" % loc["count"], *new_values)
    a = loc["addr"]
    patched = pak_data[:a] + words + pak_data[a + len(words):]
    assert patched[:a] == pak_data[:a]
    assert patched[a + len(words):] == pak_data[a + len(words):]
    view = MP.view_over_bytes(patched)
    loc2 = MP.locate_param(view, _addr, loc["name"])
    assert loc2 is not None and loc2["values"] == pytest.approx(new_values, abs=1e-6)


def test_edit_mod_param_roundtrip(tmp_path):
    """game_mod.edit_mod_param: read-back equals the written values and the
    patched entry differs from the original only in the value words."""
    if not MOD.exists():
        pytest.skip("mod fixture not present")
    import game_mod as G
    import material_params as MP
    import struct
    entries = G.read_mod_paks(MOD)
    src_entry, src_pak = next(
        ((n, p) for n, p in entries if _first_param(p)), None)
    assert src_entry, "no float parameter found in the mod fixture"
    material, _addr, loc = _first_param(src_pak)
    new_values = [v + 0.05 for v in loc["values"]]
    out = tmp_path / "patched.psarc"
    info = G.edit_mod_param(MOD, out, material.split(":")[0], loc["name"],
                            new_values, log=lambda *_: None)
    assert info["old"] == pytest.approx(loc["values"], abs=1e-6)
    assert info["entry"] == src_entry
    patched_pak = dict((n, p) for n, p in G.read_mod_paks(out))[src_entry]
    a, words = loc["addr"], struct.pack("<%df" % loc["count"], *new_values)
    assert patched_pak[:a] == src_pak[:a]
    assert patched_pak[a + len(words):] == src_pak[a + len(words):]
    view = MP.view_over_bytes(patched_pak)
    loc2 = MP.locate_param(view, _addr, loc["name"])
    assert loc2["values"] == pytest.approx(new_values, abs=1e-6)


def test_edit_mod_param_keeps_non_pak_entries(tmp_path):
    """14.11 owner report: rebuilding a mod from pak-only entries dropped the
    look table (`bin/dc1/look2/characters.bin`), the vanilla hair bindings
    came back and the vanilla hair was drawn next to the modded one. The
    parameter editor must carry every non-pak entry over byte-identical."""
    if not BODY.exists():
        pytest.skip("vanilla_stage fixture not present")
    import game_mod as G
    pak_data = BODY.read_bytes()
    found = _first_param(pak_data)
    assert found, "no float parameter found in the fixture"
    material, _addr, loc = found
    look_name = "bin/dc1/look2/characters.bin"
    look = b"LOOK-TABLE-PROBE" * 100
    src = tmp_path / "mod.psarc"
    G.write_mod_paks(src, [(look_name, look), ("actor97/part.pak", pak_data)])
    new_values = [v + 0.05 for v in loc["values"]]
    out = tmp_path / "out.psarc"
    G.edit_mod_param(src, out, material.split(":")[0], loc["name"], new_values,
                     log=lambda *_: None)
    entries = dict(G.read_mod_entries(out))
    assert entries.get(look_name) == look, "non-pak entry must survive the edit"
    assert "actor97/part.pak" in entries
