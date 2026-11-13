"""12.11: cloth-simulated parts are driven by the game's cloth simulation.

Owner report: the vanilla hairstyle never disappeared, no matter what was
written into the five hair PAKs — new geometry, `nv=ni=0`, degenerate
geometry, generated LODs, another material. The one property those PAKs share
is a `COLLISION_DATA_CLOTH` item: the look attaches them as cloth, and the
game's cloth simulation drives their vertices. The same limit is documented by
the Model Replacer ModKit ("cloth parts ... export and build, but the game's
cloth simulation still drives them").

These tests pin the detection (by the game's item type, never by a name) and
its appearance in the build report.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))

import game_mod as GM  # noqa: E402

VANILLA = ROOT.parent / "data" / "vanilla_stage"
BODY = VANILLA / "ellie-body.pak"


def test_plain_pak_is_not_cloth():
    if not BODY.is_file():
        pytest.skip("fixture %s is missing" % BODY.name)
    assert GM.has_cloth_item(BODY.read_bytes()) is False


def test_cloth_item_is_detected_by_type(monkeypatch):
    """`has_cloth_item` reads the game's item type, never the part name."""
    import types

    items = [("GEOMETRY_1", 0, 0, ""),
             ("FOREGROUND_SECTION_2", 0, 0, "geo.ellie-hair-cloth")]

    class _FakePak:
        def __init__(self, _path):
            self.res_items = list(items)

        def parse_header(self):
            pass

        def scan_res_items(self):
            pass

    monkeypatch.setattr(GM, "pak_low",
                        types.SimpleNamespace(Pak=_FakePak))
    assert GM.has_cloth_item(b"pak") is False
    # the name is irrelevant: any part name is accepted, only the type counts
    items.append(("COLLISION_DATA_CLOTH", 0, 0,
                  "cloth.someone-else-jacket"))
    assert GM.has_cloth_item(b"pak") is True
    # a COLLISION_DATA_EMPTY item is NOT a cloth simulation
    items[-1] = ("COLLISION_DATA_EMPTY", 0, 0, "collision.ellie-hair-cloth")
    assert GM.has_cloth_item(b"pak") is False


def test_build_stats_carry_cloth_paks(monkeypatch, tmp_path):
    """build_mod must name the cloth parts it could not really replace."""
    import numpy as np

    mesh = dict(name="m", extras={"source_pak": "x-cloth.pak",
                                  "source_submesh": 0},
                joint_map=np.zeros(1, dtype=np.int64),
                prims=[dict(pos=np.zeros((3, 3)), uv0=np.zeros((3, 2)),
                            uv1=np.zeros((3, 2)),
                            joints=np.zeros((3, 1), dtype=np.int64),
                            weights=np.ones((3, 1)),
                            indices=np.array([0, 1, 2], dtype=np.int64))])
    monkeypatch.setattr(GM, "read_targets", lambda _p: [mesh])
    monkeypatch.setattr(GM, "find_pak", lambda *_a, **_k: ("actor97/x-cloth.pak", b"data"))
    monkeypatch.setattr(GM, "has_cloth_item", lambda _d: True)
    monkeypatch.setattr(GM, "_material_of_submesh", lambda *_a, **_k: "hair-base")
    monkeypatch.setattr(GM, "swap_submesh",
                        lambda data, *_a, **_k: (data, dict(
                            submesh="s", nv=3, ni=3, pages=1, page_bytes=1,
                            nearest_mean_m=0.0, siblings=[])))
    monkeypatch.setattr(GM.W, "build_psarc", lambda entries: b"psarc")
    monkeypatch.setattr(GM.W, "wrap_dsar", lambda image, codec=None: image)
    stats = GM.build_mod(str(tmp_path / "in.glb"), str(tmp_path / "out.psarc"),
                         "C:/game", log=lambda *_a: None, hide_related=False)
    assert stats["cloth_paks"] == ["x-cloth.pak"]
    assert "cloth_dropped" not in stats


def test_look_table_is_shipped_when_cloth_binding_is_dropped(monkeypatch, tmp_path):
    """With drop_cloth the mod also carries the patched look table."""
    import numpy as np

    mesh = dict(name="m", extras={"source_pak": "x-cloth.pak",
                                  "source_submesh": 0},
                joint_map=np.zeros(1, dtype=np.int64),
                prims=[dict(pos=np.zeros((3, 3)), uv0=np.zeros((3, 2)),
                            uv1=np.zeros((3, 2)),
                            joints=np.zeros((3, 1), dtype=np.int64),
                            weights=np.ones((3, 1)),
                            indices=np.array([0, 1, 2], dtype=np.int64))])

    def fake_find(_root, name, log=None):
        if name.endswith("characters.bin"):
            return GM.LOOK_TABLE, b"LOOKTABLE"
        return "actor97/x-cloth.pak", b"data"

    monkeypatch.setattr(GM, "read_targets", lambda _p: [mesh])
    monkeypatch.setattr(GM, "find_pak", fake_find)
    monkeypatch.setattr(GM, "has_cloth_item", lambda _d: True)
    monkeypatch.setattr(GM, "_material_of_submesh", lambda *_a, **_k: "hair-base")
    monkeypatch.setattr(GM, "swap_submesh",
                        lambda data, *_a, **_k: (data, dict(
                            submesh="s", nv=3, ni=3, pages=1, page_bytes=1,
                            nearest_mean_m=0.0, siblings=[])))
    monkeypatch.setattr(GM, "drop_cloth_attachments",
                        lambda _table, _parts, log=None: (
                            b"LOOKTABLE", [("ellie", "ellie-hair-cloth")]))
    entries = {}

    def fake_build(items):
        entries["items"] = list(items)
        return b"psarc"

    monkeypatch.setattr(GM.W, "build_psarc", fake_build)
    monkeypatch.setattr(GM.W, "wrap_dsar", lambda image, codec=None: image)
    stats = GM.build_mod(str(tmp_path / "in.glb"), str(tmp_path / "out.psarc"),
                         "C:/game", log=lambda *_a: None, hide_related=False,
                         drop_cloth=True)
    assert stats["cloth_dropped"] == [["ellie", "ellie-hair-cloth"]]
    shipped = [path for path, _data in entries["items"]]
    assert GM.LOOK_TABLE_MOD_PATH in shipped
    assert "actor97/x-cloth.pak" in shipped


# --------------------------------------------------------------- look table
# 13.11: no hard-coded install path — the app's own locator decides, and the
# tests skip honestly when the game is not present (AGENTS §3.7).
def _look_table():
    import game_locator
    root, _why = game_locator.detect_root("")
    if not root or not Path(root).is_dir():
        pytest.skip("game folder is not installed on this machine")
    _path, data = GM.find_pak(root, GM.LOOK_TABLE, log=lambda *_a: None)
    return data


def test_dropping_a_cloth_binding_keeps_the_file_size_and_the_other_entries():
    import look_database as LD

    table = _look_table()
    before = {lk["name"]: list(lk["cloth"]) for lk in LD.LookDatabase(table).looks()}
    assert "ellie-hair-cloth" in before["ellie"]

    patched, dropped = GM.drop_cloth_attachments(
        table, ["ellie-hair-cloth"], log=lambda *_a: None)

    assert len(patched) == len(table)
    assert ("ellie", "ellie-hair-cloth") in dropped
    after = {lk["name"]: list(lk["cloth"]) for lk in LD.LookDatabase(patched).looks()}
    assert "ellie-hair-cloth" not in after["ellie"]
    # every other cloth binding of that look survives, in order
    assert after["ellie"] == [c for c in before["ellie"] if c != "ellie-hair-cloth"]
    # looks that never bound the part are untouched byte for byte
    untouched = [n for n in before if "ellie-hair-cloth" not in before[n]]
    assert untouched and all(after[n] == before[n] for n in untouched)


def test_dropping_an_unknown_part_changes_nothing():
    table = _look_table()
    patched, dropped = GM.drop_cloth_attachments(
        table, ["no-such-part"], log=lambda *_a: None)
    assert dropped == []
    assert patched == table


def test_cloth_bindings_drop_exactly_the_replaced_hair_parts():
    """A hair export unbinds its own styles, never another style or character.

    FIX_CLOTH_3 (proven in game 13.11) carries the patched look table with 43
    bindings in 33 looks: `ellie-hair-cloth` (the base style is still drawn)
    and `ellie-strand-hair-cloth`. Other styles' cloths (`ellie-seattle-hair-
    cloth`, `ellie-nude-hair-cloth`, `ellie-festival-strand-hair-cloth`,
    `ellie-starlight-hair-cloth`) and other regions (`ellie-jacket-cloth`)
    must stay bound.
    """
    table = _look_table()
    full = ["ellie-hair-cloth.pak", "ellie-head.pak",
            "ellie-strand-hair-cloth.pak", "ellie-strand-hair-nocloth.pak",
            "ellie-strand-hair-tucked.pak"]
    one = ["ellie-strand-hair-tucked.pak"]
    for paks in (full, one):
        names = GM.cloth_bindings([], table, paks, log=lambda *_a: None)
        assert names == ["ellie-hair-cloth", "ellie-strand-hair-cloth"], paks
        for other in ("ellie-seattle-hair-cloth", "ellie-nude-hair-cloth",
                      "ellie-festival-strand-hair-cloth",
                      "ellie-starlight-hair-cloth", "ellie-jacket-cloth",
                      "ellie-backpack-zip-cloth"):
            assert other not in names
    # the mod's own cloth PAK is included too, even if the table is missing
    own = GM.cloth_bindings(
        ["ellie-hair-cloth.pak"], None, ["ellie-hair-cloth.pak"],
        log=lambda *_a: None)
    assert own == ["ellie-hair-cloth"]


def test_the_look_table_is_shipped_even_without_a_cloth_pak(monkeypatch, tmp_path):
    """The binding lives in the look table, not in the export's PAK list."""
    import numpy as np

    mesh = dict(name="m", extras={"source_pak": "ellie-strand-hair-tucked.pak",
                                  "source_submesh": 0},
                joint_map=np.zeros(1, dtype=np.int64),
                prims=[dict(pos=np.zeros((3, 3)), uv0=np.zeros((3, 2)),
                            uv1=np.zeros((3, 2)),
                            joints=np.zeros((3, 1), dtype=np.int64),
                            weights=np.ones((3, 1)),
                            indices=np.array([0, 1, 2], dtype=np.int64))])
    seen = {}

    monkeypatch.setattr(GM, "read_targets", lambda _p: [mesh])
    monkeypatch.setattr(GM, "find_pak",
                        lambda *_a, **_k: ("actor97/ellie-strand-hair-tucked.pak",
                                           b"data"))
    monkeypatch.setattr(GM, "has_cloth_item", lambda _d: False)
    monkeypatch.setattr(GM, "_material_of_submesh", lambda *_a, **_k: "hair-thin-alpha")
    monkeypatch.setattr(GM, "read_look_table", lambda *_a, **_k: b"LOOKTABLE")

    def fake_bindings(cloth_paks, table, pak_names, log=None):
        seen["cloth_paks"] = list(cloth_paks)
        seen["pak_names"] = list(pak_names)
        return ["ellie-hair-cloth"]

    monkeypatch.setattr(GM, "cloth_bindings", fake_bindings)
    monkeypatch.setattr(GM, "drop_cloth_attachments",
                        lambda _table, _names, log=None: (
                            b"LOOKTABLE", [("ellie", "ellie-hair-cloth")]))
    monkeypatch.setattr(GM, "swap_submesh",
                        lambda data, *_a, **_k: (data, dict(
                            submesh="s", nv=3, ni=3, pages=1, page_bytes=1,
                            nearest_mean_m=0.0, siblings=[])))
    entries = {}

    def fake_build(items):
        entries["items"] = list(items)
        return b"psarc"

    monkeypatch.setattr(GM.W, "build_psarc", fake_build)
    monkeypatch.setattr(GM.W, "wrap_dsar", lambda image, codec=None: image)
    stats = GM.build_mod(str(tmp_path / "in.glb"), str(tmp_path / "out.psarc"),
                         "C:/game", log=lambda *_a: None, hide_related=False,
                         drop_cloth=True)
    assert seen["cloth_paks"] == []
    assert stats["cloth_dropped"] == [["ellie", "ellie-hair-cloth"]]
    assert GM.LOOK_TABLE_MOD_PATH in [path for path, _data in entries["items"]]
