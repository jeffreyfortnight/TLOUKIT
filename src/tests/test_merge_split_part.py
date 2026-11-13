"""13.11: one part split across several submeshes is drawn from ONE mesh.

Proven in game (frames 117-119): the Bridge add-on's "one mesh -> all parts"
writes a copy per game part, so a 17-target hair export carries two distinct
halves in alpha and non-alpha materials. Only one submesh is drawn, and a half
in a non-alpha material renders as an opaque shell. The builder merges the
halves into the one part the game lists last (thinning below 65536 vertices)
and hides every other target together with its LOD family.
"""
import pathlib
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tests"))

import game_mod as GM  # noqa: E402

STAGE = ROOT.parent / "data" / "vanilla_stage"
BODY = STAGE / "ellie-body.pak"


def _mesh(pak, submesh, pos):
    indices = np.tile(np.array([0, 1, 2], dtype=np.int64), max(1, len(pos) // 3))
    return dict(
        name="%s_%d" % (pak, submesh),
        extras={"source_pak": pak, "source_submesh": submesh},
        joint_map=None,
        prims=[dict(pos=np.asarray(pos, dtype=np.float64),
                    uv0=np.zeros((len(pos), 2)),
                    uv1=np.zeros((len(pos), 2)),
                    joints=np.zeros((len(pos), 1), dtype=np.int64),
                    weights=np.ones((len(pos), 1)),
                    indices=indices)])


def _fake_parts(monkeypatch, alpha=("hair-thin-alpha",)):
    monkeypatch.setattr(GM, "has_cloth_item", lambda blob: blob == b"cloth")
    monkeypatch.setattr(
        GM, "_material_of_submesh",
        lambda blob, _i, log=None: (
            "hair-cloth" if blob == b"cloth"
            else "hair-thin-alpha" if blob == b"tucked" else "skin"))
    monkeypatch.setattr(
        GM, "material_has_alpha",
        lambda _blob, material, log=None: material in alpha)


def test_merged_plan_picks_the_one_drawn_alpha_part(monkeypatch):
    plus = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
    minus = np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1]], dtype=np.float64)
    targets = [
        _mesh("ellie-hair-cloth.pak", 0, plus),
        _mesh("ellie-head.pak", 0, plus),
        _mesh("ellie-strand-hair-tucked.pak", 0, minus),
        _mesh("ellie-strand-hair-tucked.pak", 1, minus),
    ]
    data = {"ellie-hair-cloth.pak": b"cloth", "ellie-head.pak": b"head",
            "ellie-strand-hair-tucked.pak": b"tucked"}
    _fake_parts(monkeypatch)
    plan = GM.plan_merged_part(targets, data.__getitem__, look_table=None,
                               log=lambda *_a: None)
    assert plan is not None
    assert plan["part"] == "ellie-strand-hair-tucked"
    extras = plan["mesh"]["extras"]
    assert extras["source_pak"] == "ellie-strand-hair-tucked.pak"
    assert int(extras["source_submesh"]) == 0
    # both distinct halves are in the one mesh, the other three targets hide
    assert plan["verts"] == 6
    assert len(plan["mesh"]["prims"]) == 2
    assert len(plan["members"]) == 3
    assert plan["simplified"] is False


def test_merged_plan_refuses_without_a_look_order_to_prove_the_part(monkeypatch):
    plus = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
    minus = np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1]], dtype=np.float64)
    targets = [
        _mesh("ellie-hair-cloth.pak", 0, plus),
        _mesh("ellie-head.pak", 0, plus),
        _mesh("ellie-strand-hair-tucked.pak", 0, minus),
        _mesh("ellie-strand-hair-tucked.pak", 1, minus),
    ]
    data = {"ellie-hair-cloth.pak": b"cloth", "ellie-head.pak": b"head",
            "ellie-strand-hair-tucked.pak": b"tucked"}
    _fake_parts(monkeypatch, alpha=("hair-thin-alpha", "skin"))
    plan = GM.plan_merged_part(targets, data.__getitem__, look_table=None,
                               log=lambda *_a: None)
    # Two alpha parts and no look table: picking one would be a guess.
    assert plan is None


@pytest.mark.skipif(not BODY.is_file(), reason="vanilla_stage fixture not present")
def test_merged_build_writes_one_mesh_and_hides_the_other_targets(tmp_path, monkeypatch):
    from archive_io import Archive
    import pak_patch as PP
    import pak_streams as PS
    import psarc_write as W
    from test_game_mod_multi_target import (
        _parse, _sample_positions, write_multitarget_glb)

    rng = np.random.default_rng(17)
    hair_cloth = BODY.read_bytes()
    tucked = BODY.read_bytes()
    head = BODY.read_bytes()
    data = {"ellie-hair-cloth.pak": hair_cloth,
            "ellie-strand-hair-tucked.pak": tucked,
            "ellie-head.pak": head}
    game = tmp_path / "game" / "build" / "pc" / "main"
    game.mkdir(parents=True)
    (game / "sp-common.psarc").write_bytes(W.build_psarc(
        [("actor97/" + name, blob) for name, blob in data.items()]))

    def fake_find(_root, name, log=None):
        name = pathlib.Path(str(name)).name.casefold()
        if name in data:
            return "actor97/" + name, data[name]
        raise FileNotFoundError(name)

    monkeypatch.setattr(GM, "find_pak", fake_find)
    monkeypatch.setattr(GM, "has_cloth_item", lambda blob: blob is hair_cloth)
    monkeypatch.setattr(GM, "_material_of_submesh",
                        lambda blob, _i, log=None: (
                            "hair-thin-alpha" if blob is tucked else "skin"))
    monkeypatch.setattr(GM, "material_has_alpha",
                        lambda _blob, material, log=None:
                        material == "hair-thin-alpha")

    pk, subs = _parse(hair_cloth, tmp_path, "body.pak")
    packed = [s for s in subs if s["nv"]
              and PS.read_stream(pk, s["pStream"], 0)["typ"] in (64, 65, 75, 76)]
    if len(packed) < 2:
        pytest.skip("fixture has no two packed submeshes")
    first, second = packed[0], packed[1]
    plus = _sample_positions(pk, first, 12, rng)
    minus = _sample_positions(pk, second, 12, rng) + np.array([0.0, 0.0, 0.5])
    indices = np.tile(np.array([0, 1, 2], dtype=np.uint16), 4)
    glb = tmp_path / "split.glb"
    write_multitarget_glb(glb, [
        ("plus1", {"source_pak": "ellie-hair-cloth.pak",
                   "source_submesh": first["i"]}, plus, indices),
        ("plus2", {"source_pak": "ellie-head.pak",
                   "source_submesh": first["i"]}, plus, indices),
        ("minus1", {"source_pak": "ellie-strand-hair-tucked.pak",
                    "source_submesh": first["i"]}, minus, indices),
        ("minus2", {"source_pak": "ellie-strand-hair-tucked.pak",
                    "source_submesh": second["i"]}, minus, indices),
    ])
    out = tmp_path / "split.psarc"
    stats = GM.build_mod(str(glb), str(out), str(game), log=lambda *_a: None,
                         lods=False, vertex_colour="white")

    assert stats["merged"]["targets"] == 4
    assert stats["merged"]["verts"] == 24
    assert len(stats["targets"]) == 1
    assert stats["targets"][0]["nv"] == 24

    a = Archive(str(out))
    try:
        paks = {pathlib.Path(n).name: a.entry(n).read(0, a.entry(n).size)
                for n in a.names()}
    finally:
        a.close()
    assert set(paks) == set(data)
    tucked_out = {i: (name, nv) for i, name, nv, _ni
                  in PP.list_submeshes_from_bytes(paks["ellie-strand-hair-tucked.pak"])}
    assert tucked_out[first["i"]][1] == 24, "the merged mesh is written once"
    assert tucked_out[second["i"]][1] == 0, "the other half is hidden"
    for name in ("ellie-hair-cloth.pak", "ellie-head.pak"):
        hidden = {i: nv for i, _n, nv, _ni
                  in PP.list_submeshes_from_bytes(paks[name])}
        assert hidden[first["i"]] == 0, name


# --------------------------------------------------------------- 13.11: generality
def test_region_token_keeps_the_region_without_a_character_prefix():
    assert GM.region_token(["hair-a.pak", "hair-b.pak"]) == "hair"
    assert GM.region_token(["ellie-jacket.pak",
                            "ellie-jacket-cloth.pak"]) == "jacket"
    assert GM.region_token(["ellie-hair-cloth.pak", "ellie-head.pak",
                            "ellie-strand-hair-tucked.pak"]) == "hair"


def test_merged_plan_does_not_glue_in_another_part(monkeypatch):
    """A hair + shoes export keeps the shoes in their own PAK."""
    hair_a = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
    hair_b = np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1]], dtype=np.float64)
    shoes = np.array([[2, 0, 0], [3, 0, 0], [2, 1, 0]], dtype=np.float64)
    targets = [
        _mesh("hero-hair-a.pak", 0, hair_a),
        _mesh("hero-hair-a.pak", 1, hair_a),
        _mesh("hero-hair-b.pak", 0, hair_b),
        _mesh("hero-hair-b.pak", 1, hair_b),
        _mesh("hero-shoes-a.pak", 0, shoes),
        _mesh("hero-shoes-a.pak", 1, shoes),
    ]
    data = {"hero-hair-a.pak": b"a", "hero-hair-b.pak": b"b",
            "hero-shoes-a.pak": b"shoes"}
    monkeypatch.setattr(GM, "has_cloth_item", lambda _blob: False)
    monkeypatch.setattr(GM, "_material_of_submesh",
                        lambda blob, _i, log=None:
                        "hair-thin-alpha" if blob == b"a" else "skin")
    monkeypatch.setattr(GM, "material_has_alpha",
                        lambda _blob, material, log=None:
                        material == "hair-thin-alpha")
    plan = GM.plan_merged_part(targets, data.__getitem__, look_table=None,
                               log=lambda *_a: None)
    assert plan is not None
    assert len(plan["mesh"]["prims"]) == 2, "only the two hair halves"
    assert plan["verts"] == 6
    assert len(plan["members"]) == 3
    hidden = {str(t["extras"]["source_pak"]) for t in plan["members"]}
    assert "hero-shoes-a.pak" not in hidden, "the shoes stay a normal target"


def test_merged_plan_works_without_a_character_prefix(monkeypatch):
    """Names like `hair-a.pak` must not silently disable the merge."""
    half_a = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
    half_b = np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1]], dtype=np.float64)
    data = {"hair-a.pak": b"a", "hair-b.pak": b"b"}
    targets = [_mesh("hair-a.pak", 0, half_a), _mesh("hair-a.pak", 1, half_a),
               _mesh("hair-b.pak", 0, half_b), _mesh("hair-b.pak", 1, half_b)]
    monkeypatch.setattr(GM, "has_cloth_item", lambda _blob: False)
    monkeypatch.setattr(GM, "_material_of_submesh",
                        lambda blob, _i, log=None:
                        "hair-thin-alpha" if blob == b"a" else "skin")
    monkeypatch.setattr(GM, "material_has_alpha",
                        lambda _blob, material, log=None:
                        material == "hair-thin-alpha")
    plan = GM.plan_merged_part(targets, data.__getitem__, look_table=None,
                               log=lambda *_a: None)
    assert plan is not None
    assert plan["verts"] == 6
    assert plan["part"] == "hair-a"


# --------------------------------------------------------------- only_drawn
def _only_drawn_setup(monkeypatch, entries):
    """A tiny four-target merge; every game read is replaced in memory."""
    half_a = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
    half_b = np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1]], dtype=np.float64)
    targets = [_mesh("hero-hair-a.pak", 0, half_a),
               _mesh("hero-hair-a.pak", 1, half_a),
               _mesh("hero-hair-b.pak", 0, half_b),
               _mesh("hero-hair-b.pak", 1, half_b)]
    data = {"hero-hair-a.pak": b"a", "hero-hair-b.pak": b"b"}

    def fake_find(_root, name, log=None):
        stem = pathlib.Path(str(name)).name
        if stem not in data:
            raise FileNotFoundError(stem)
        return "actor97/" + stem, data[stem]

    monkeypatch.setattr(GM, "read_targets", lambda _p: targets)
    monkeypatch.setattr(GM, "find_pak", fake_find)
    monkeypatch.setattr(GM, "read_look_table",
                        lambda *_a, **_k: b"LOOKTABLE")
    monkeypatch.setattr(GM, "has_cloth_item", lambda _blob: False)
    monkeypatch.setattr(GM, "_material_of_submesh",
                        lambda blob, _i, log=None:
                        "hair-thin-alpha" if blob == b"a" else "skin")
    monkeypatch.setattr(GM, "material_has_alpha",
                        lambda _blob, material, log=None:
                        material == "hair-thin-alpha")
    monkeypatch.setattr(GM, "cloth_bindings",
                        lambda *_a, **_k: ["hero-hair-cloth"])
    monkeypatch.setattr(GM, "drop_cloth_attachments",
                        lambda *_a, **_k: (b"LOOKTABLE",
                                           [("hero", "hero-hair-cloth")]))
    monkeypatch.setattr(GM, "hide_submesh_families",
                        lambda pak_data, *_a, **_k: (pak_data, []))
    monkeypatch.setattr(GM, "swap_submesh",
                        lambda pak_data, submesh_index, *_a, **_k:
                        (pak_data, dict(submesh=submesh_index, nv=6, ni=6,
                                        pages=1, page_bytes=1,
                                        nearest_mean_m=0.0, siblings=[])))

    def fake_build(items):
        entries["items"] = [path for path, _data in items]
        return b"psarc"

    monkeypatch.setattr(GM.W, "build_psarc", fake_build)
    monkeypatch.setattr(GM.W, "wrap_dsar", lambda image, codec=None: image)


def test_only_drawn_ships_one_pak_and_the_look_table(monkeypatch, tmp_path):
    entries = {}
    _only_drawn_setup(monkeypatch, entries)
    stats = GM.build_mod("in.glb", str(tmp_path / "one.psarc"), "game",
                         log=lambda *_a: None, drop_cloth=True,
                         only_drawn=True)
    assert stats["merged"]["verts"] == 6
    assert set(entries["items"]) == {
        "actor97/hero-hair-a.pak", GM.LOOK_TABLE_MOD_PATH}
    assert stats["only_drawn"]["left_out"] == ["hero-hair-b.pak"]


def test_default_build_still_ships_every_export_pak(monkeypatch, tmp_path):
    """OFF by default: the export's PAK list stays the contract."""
    entries = {}
    _only_drawn_setup(monkeypatch, entries)
    stats = GM.build_mod("in.glb", str(tmp_path / "all.psarc"), "game",
                         log=lambda *_a: None, drop_cloth=True)
    assert "only_drawn" not in stats
    assert set(entries["items"]) == {
        "actor97/hero-hair-a.pak", "actor97/hero-hair-b.pak",
        GM.LOOK_TABLE_MOD_PATH}


def test_weld_vertices_merges_the_split_boundary():
    """14.11 (owner: the crown seam comes from the manual split): the halves
    duplicate their boundary vertices; the weld keeps one copy per position,
    remaps the indices and takes uv/joints/weights from the first copy."""
    half_a = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0],   # boundary pair
                       [1.0, 1.0, 0.0]])
    half_b = np.array([[1.0, 0.0, 0.0], [1.0, 1.0, 0.0],   # same two, copied
                       [1.0, 0.0, 1.0], [0.0, 0.0, 1.0]])
    pos = np.vstack([half_a, half_b])
    uv0 = np.arange(14, dtype=np.float64).reshape(7, 2)
    uv1 = np.zeros((7, 2))
    joints = np.zeros((7, 1), dtype=np.int64)
    weights = np.ones((7, 1))
    # triangle per half, each using one duplicated boundary edge
    indices = np.array([0, 1, 2, 3, 4, 5], dtype=np.int64)
    p, u0, u1, j, w, idx, merged = GM.weld_vertices(
        pos, uv0, uv1, joints, weights, indices)
    assert merged == 2
    assert len(p) == 5
    assert len(idx) == 6
    # every kept position is unique at the weld tolerance
    key = np.round(np.asarray(p) / 1e-5).astype(np.int64)
    assert len(np.unique(key, axis=0)) == len(p)
    # both triangles now reference the shared welded boundary vertices
    assert idx[1] == idx[3] and idx[2] == idx[4]
    # attributes come from the first copy in order
    assert u0[0, 0] == 0.0 and u0[3, 0] == 10.0  # b's first unique vertex is #5


def test_weld_is_a_noop_without_duplicates():
    pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    uv0 = np.zeros((3, 2))
    uv1 = np.zeros((3, 2))
    joints = np.zeros((3, 1), dtype=np.int64)
    weights = np.ones((3, 1))
    indices = np.array([0, 1, 2], dtype=np.int64)
    p, u0, u1, j, w, idx, merged = GM.weld_vertices(
        pos, uv0, uv1, joints, weights, indices)
    assert merged == 0 and len(p) == 3 and (idx == [0, 1, 2]).all()
