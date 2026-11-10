"""One build, several targets: a multi-part replacement in a single .psarc.

A Bridge GLB can carry several target nodes (half a body replaced at once).
The builder must group them by pak, swap each submesh, and ship every
modified pak as one psarc entry. Runs against a fake game root built from
the vanilla_stage fixtures, so it needs no game install.
"""
import json
import pathlib
import struct
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import game_mod as GM  # noqa: E402
import pak_streams as PS  # noqa: E402
import psarc_write as W  # noqa: E402
from vendor import pak_low  # noqa: E402
from vendor import pak_geo_low as G  # noqa: E402

STAGE = (pathlib.Path(__file__).resolve().parents[2] / "data" / "vanilla_stage")
BODY = STAGE / "ellie-body.pak"
ARMS = STAGE / "ellie-arms.pak"


def _parse(pak_bytes, tmp_path, name):
    tmp = tmp_path / name
    tmp.write_bytes(pak_bytes)
    pk = pak_low.Pak(tmp)
    pk.parse_header()
    pk.scan_res_items()
    return pk, G.parse_submeshes_192(pk)


def _sample_positions(pk, s, count, rng):
    st0 = PS.read_stream(pk, s["pStream"], 0)
    vpos = PS.decode(pk, st0)[:, :3]
    idx = rng.integers(0, vpos.shape[0], count)
    return vpos[idx] + rng.normal(0, 1e-4, (count, 3))


def write_multitarget_glb(path, entries):
    """entries: (name, extras, pos, indices) — minimal skinned glTF."""
    views, accessors, blobs, off = [], [], [], 0

    def add(arr, comp_type, mode, with_minmax=False):
        nonlocal off
        pad = (-off) % 4
        # the bytes on disk must match componentType: float64 positions written
        # as declared f32 used to decode as garbage (~1e32) on read-back
        dt = {5126: "<f4", 5123: "<u2", 5125: "<u4", 5121: "u1", 5120: "i1"}[comp_type]
        data = np.asarray(arr).astype(dt).tobytes()
        blobs.append(b"\0" * pad + data)
        off += pad + len(data)
        views.append(dict(buffer=0, byteOffset=off - len(data), byteLength=len(data)))
        acc = dict(bufferView=len(views) - 1, componentType=comp_type,
                   count=int(np.asarray(arr).shape[0]), type=mode)
        if with_minmax:
            acc["min"] = np.asarray(arr).min(0).tolist()
            acc["max"] = np.asarray(arr).max(0).tolist()
        accessors.append(acc)
        return len(accessors) - 1

    nodes, meshes = [], []
    for name, extras, pos, indices in entries:
        n = pos.shape[0]
        a_pos = add(pos, 5126, "VEC3", True)
        a_uv0 = add(np.full((n, 2), 0.5), 5126, "VEC2")
        a_uv1 = add(np.full((n, 2), 0.5), 5126, "VEC2")
        a_j = add(np.full((n, 4), 70, dtype=np.uint16), 5123, "VEC4")
        a_w = add(np.tile(np.array([[1.0, 0, 0, 0]], dtype="<f4"), (n, 1)),
                  5126, "VEC4")
        a_idx = add(indices.astype("<u2"), 5123, "SCALAR")
        meshes.append(dict(name=name, primitives=[dict(
            attributes={"POSITION": a_pos, "TEXCOORD_0": a_uv0,
                        "TEXCOORD_1": a_uv1, "JOINTS_0": a_j, "WEIGHTS_0": a_w},
            indices=a_idx)]))
        nodes.append(dict(name=name, mesh=len(meshes) - 1, extras=extras))
    bin_chunk = b"".join(blobs)
    pad_bin = bin_chunk + b"\0" * ((-len(bin_chunk)) % 4)
    gltf = {"asset": {"version": "2.0"}, "scenes": [{"nodes": list(range(len(nodes)))}],
            "scene": 0, "nodes": nodes, "meshes": meshes,
            "buffers": [dict(byteLength=len(pad_bin))],
            "bufferViews": views, "accessors": accessors}
    js = json.dumps(gltf).encode("utf-8")
    pad_json = js + b" " * ((-len(js)) % 4)
    path.write_bytes(
        struct.pack("<3I", 0x46546C67, 2,
                    12 + 8 + len(pad_json) + 8 + len(pad_bin))
        + struct.pack("<I4s", len(pad_json), b"JSON") + pad_json
        + struct.pack("<I4s", len(pad_bin), b"BIN\0") + pad_bin)


@pytest.mark.skipif(not (BODY.exists() and ARMS.exists()),
                    reason="data/vanilla_stage fixtures not present")
def test_multi_target_build_replaces_three_submeshes_in_two_paks(tmp_path):
    rng = np.random.default_rng(11)
    game = tmp_path / "game" / "build" / "pc" / "main"
    game.mkdir(parents=True)
    body_bytes = BODY.read_bytes()
    # ellie-arms stores its streams uncompressed (types 0/1/2/3) and is not
    # swappable yet, so the second "pak" here is the same body pak under a
    # second name — the grouping and the multi-entry psarc are what's tested
    psarc = W.build_psarc([("actor97/ellie-body.pak", body_bytes),
                           ("actor97/ellie-body2.pak", body_bytes)])
    (game / "sp-common.psarc").write_bytes(psarc)

    body_pk, body_subs = _parse(body_bytes, tmp_path, "body.pak")

    def packed(count, skip=0):
        """The `count`+skip-th submeshes whose position stream is bit-packed."""
        out = []
        for s in body_subs:
            if not s["nv"]:
                continue
            if PS.read_stream(body_pk, s["pStream"], 0)["typ"] in (64, 65, 75, 76):
                out.append(s)
                if len(out) >= skip + count:
                    break
        return out[skip:skip + count]

    b0, b1 = packed(1, skip=0)[0], packed(1, skip=1)[0]
    entries = []
    for tag, s, pak in (("b0", b0, "ellie-body.pak"), ("b1", b1, "ellie-body2.pak")):
        pos = _sample_positions(body_pk, s, 12, rng)
        indices = np.tile(np.array([0, 1, 2], dtype=np.uint16), 4)
        extras = {"source_pak": pak, "source_submesh": s["i"], "source_path": "test"}
        entries.append(("%s_mesh" % tag, extras, pos, indices))
    glb = tmp_path / "multi.glb"
    write_multitarget_glb(glb, entries)

    assert len(GM.read_glb_targets(glb)) == 2
    out = tmp_path / "multi.psarc"
    stats = GM.build_mod(str(glb), str(out), str(game), lods=True,
                         vertex_colour="white", log=lambda m: None)
    assert len(stats["targets"]) == 2
    assert stats["pak"].count(".pak") == 2

    from archive_io import Archive
    a = Archive(str(out))
    names = sorted(a.names())
    paks = {}
    for name in names:
        e = a.entry(name)
        paks[name] = e.read(0, e.size)
    a.close()
    assert set(paks) == {"actor97/ellie-body.pak", "actor97/ellie-body2.pak"}

    for pak_name, s_old in (("actor97/ellie-body.pak", b0),
                            ("actor97/ellie-body2.pak", b1)):
        pk2, subs2 = _parse(paks[pak_name], tmp_path, pak_name.replace("/", "_"))
        s_new = subs2[s_old["i"]]
        assert s_new["nv"] == 12, "target submesh was not replaced"
        assert s_new["name"] == s_old["name"]
        streams = [PS.read_stream(pk2, s_new["pStream"], j)
                   for j in range(s_new["nSrc"])]
        assert PS.decode(pk2, streams[0]).shape[0] == 12
    # everything outside the two targets' LOD families keeps vanilla counts
    body_pk3, body_subs3 = _parse(paks["actor97/ellie-body.pak"], tmp_path, "mb.pak")
    stems = {s["name"].split("LODShape")[0].lower() for s in (b0, b1)}
    untouched = [s for s in body_subs3 if s["nv"]
                 and not s["name"].lower().startswith(tuple(stems))]
    vanilla = {s["i"]: s["nv"] for s in body_subs}
    assert untouched and all(s["nv"] == vanilla[s["i"]] for s in untouched)


@pytest.mark.skipif(not (BODY.exists() and ARMS.exists()),
                    reason="data/vanilla_stage fixtures not present")
def test_multi_target_refuses_duplicates_and_shared_plan(tmp_path):
    rng = np.random.default_rng(5)
    body_pk, body_subs = _parse(BODY.read_bytes(), tmp_path, "body.pak")
    s0 = body_subs[0]
    pos = _sample_positions(body_pk, s0, 8, rng)
    indices = np.tile(np.array([0, 1, 2], dtype=np.uint16), 2)
    extras = {"source_pak": "ellie-body.pak", "source_submesh": s0["i"]}
    glb = tmp_path / "dupe.glb"
    write_multitarget_glb(glb, [("a", dict(extras), pos, indices),
                                ("b", dict(extras), pos, indices)])
    with pytest.raises(ValueError, match="two target nodes"):
        GM.build_mod(str(glb), str(tmp_path / "o.psarc"), str(tmp_path),
                     log=lambda m: None)

    glb2 = tmp_path / "multi2.glb"
    s1 = body_subs[1]
    write_multitarget_glb(glb2, [
        ("a", {"source_pak": "ellie-body.pak", "source_submesh": s0["i"]},
         pos, indices),
        ("b", {"source_pak": "ellie-body.pak", "source_submesh": s1["i"]},
         pos, indices)])
    with pytest.raises(ValueError, match="ambiguous"):
        GM.build_mod(str(glb2), str(tmp_path / "o.psarc"), str(tmp_path),
                     material="shoes", log=lambda m: None)
    with pytest.raises(ValueError, match="bind it per target"):
        GM.build_mod(str(glb2), str(tmp_path / "o.psarc"), str(tmp_path),
                     slot_plan={"replace": {}}, log=lambda m: None)


@pytest.mark.skipif(not BODY.is_file(), reason="vanilla_stage fixture not present")
def test_hide_unreplaced_zeroes_the_paks_other_submeshes(tmp_path):
    """2026-11-05 (owner brief: universal scenarios): one replacement mesh for
    a whole region — the pak's OTHER submeshes must go silent instead of
    clipping through the replacement (the proven hide mechanism)."""
    from archive_io import Archive
    import pak_patch as PP

    rng = np.random.default_rng(0)
    game = tmp_path / "game" / "build" / "pc" / "main"
    game.mkdir(parents=True)
    body_bytes = BODY.read_bytes()
    (game / "sp-common.psarc").write_bytes(W.build_psarc(
        [("actor97/ellie-body.pak", body_bytes)]))
    pk, subs = _parse(body_bytes, tmp_path, "body.pak")
    target = next(s for s in subs if s["nv"] and
                  PS.read_stream(pk, s["pStream"], 0)["typ"] in (64, 65, 75, 76))
    pos = _sample_positions(pk, target, 12, rng)
    indices = np.tile(np.array([0, 1, 2], dtype=np.uint16), 4)
    glb = tmp_path / "one.glb"
    write_multitarget_glb(glb, [(
        "hair_mesh",
        {"source_pak": "ellie-body.pak", "source_submesh": target["i"],
         "source_path": "test"},
        pos, indices)])
    out = tmp_path / "hide.psarc"
    stats = GM.build_mod(str(glb), str(out), str(game), lods=False,
                         vertex_colour="white", hide_unreplaced=True,
                         log=lambda m: None)
    a = Archive(str(out))
    try:
        pak_out = next(a.entry(n).read(0, a.entry(n).size)
                       for n in a.names() if n.endswith("ellie-body.pak"))
    finally:
        a.close()
    subs_out = PP.list_submeshes_from_bytes(pak_out)
    replaced = {target["i"]}
    hidden = [(i, name) for (i, name, nv, ni) in subs_out
              if nv == 0 and i not in replaced]
    assert hidden, "unreplaced submeshes must be zeroed"
    kept = [(i, name, nv) for (i, name, nv, ni) in subs_out if nv]
    assert len(kept) >= 1 and kept[0][0] == target["i"], kept
    assert stats.get("hidden", {}).get("ellie-body.pak"), stats.get("hidden")


@pytest.mark.skipif(not BODY.is_file(), reason="vanilla_stage fixture not present")
def test_identical_meshes_are_written_once_and_the_copies_hidden(tmp_path):
    """Owner's hair export: 17 targets, 2 distinct meshes, one copy each.

    The add-on writes a copy of the mesh per part it covers. Writing all of
    them puts identical triangles in the same place — z-fighting and a
    different material on every copy — so the first copy is written and the
    rest are zeroed, together with their own LOD submeshes (otherwise the old
    part comes back as soon as the game switches to LODShape1).
    """
    from archive_io import Archive
    import pak_patch as PP

    rng = np.random.default_rng(7)
    game = tmp_path / "game" / "build" / "pc" / "main"
    game.mkdir(parents=True)
    body_bytes = BODY.read_bytes()
    (game / "sp-common.psarc").write_bytes(W.build_psarc(
        [("actor97/ellie-body.pak", body_bytes)]))
    pk, subs = _parse(body_bytes, tmp_path, "body.pak")
    packed = [s for s in subs if s["nv"]
              and PS.read_stream(pk, s["pStream"], 0)["typ"] in (64, 65, 75, 76)]
    families = GM._lod_families([(s["i"], s["name"], s["nv"], s["ni"])
                                 for s in subs])
    if len(packed) < 2 or not families:
        pytest.skip("fixture has no LOD family to hide")
    first, second = packed[0], packed[1]
    pos = _sample_positions(pk, first, 12, rng)
    indices = np.tile(np.array([0, 1, 2], dtype=np.uint16), 4)
    glb = tmp_path / "copies.glb"
    write_multitarget_glb(glb, [
        ("a", {"source_pak": "ellie-body.pak", "source_submesh": first["i"]},
         pos, indices),
        ("b", {"source_pak": "ellie-body.pak", "source_submesh": second["i"]},
         pos, indices)])
    out = tmp_path / "copies.psarc"
    stats = GM.build_mod(str(glb), str(out), str(game), log=lambda m: None)

    assert len(stats["targets"]) == 1, "the identical copy must not be written"
    assert stats["duplicates"]["ellie-body.pak"] == [(second["i"], first["i"])]

    a = Archive(str(out))
    try:
        pak_out = next(a.entry(n).read(0, a.entry(n).size)
                       for n in a.names() if n.endswith("ellie-body.pak"))
    finally:
        a.close()
    subs_out = {i: nv for (i, _name, nv, _ni) in PP.list_submeshes_from_bytes(pak_out)}
    assert subs_out[first["i"]] == 12, "the written copy keeps its geometry"
    assert subs_out[second["i"]] == 0, "the duplicate is hidden"
    # its LOD submeshes go too, or the old part returns at distance
    for members in families.values():
        if second["i"] in members:
            assert all(subs_out[i] == 0 for i in members if i != second["i"]), members


def test_lod_siblings_never_include_another_lodshape0_part():
    """Grace's hair needs two halves per pak; LOD generation must not eat one.

    In ellie-strand-hair-*.pak all three LODShape0 parts share one stem. The
    old stem-prefix rule called the other two "LODs of this part" and replaced
    them with simplified copies, so the second half of the hair disappeared.
    """
    stem = "default_strand_hair_loose_lod0_"
    subs = []
    # three LODShape0 parts, then three LODShape1 parts, then LODShape2/3
    for lod in range(4):
        for part in range(3):
            subs.append({
                "i": lod * 3 + part,
                "name": "%sLODShape%d_shader%d_merged_partition0"
                        % (stem, lod, part),
                "nv": 100 + part, "ni": 300 + part,
            })
    # Part 0 of LODShape0 -> only its own LODShape1/2/3 (indices 3, 6, 9).
    assert [i for i, _nv, _ni in GM.lod_siblings(subs, 0)] == [3, 6, 9]
    # Part 1 -> 4, 7, 10. Another part's LODShape0 is never a sibling.
    assert [i for i, _nv, _ni in GM.lod_siblings(subs, 1)] == [4, 7, 10]
    assert 0 not in [i for i, _nv, _ni in GM.lod_siblings(subs, 1)]
    assert 2 not in [i for i, _nv, _ni in GM.lod_siblings(subs, 1)]


