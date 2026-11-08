"""Raw-weight export: more than four influences per vertex survive the build.

glTF carries four influences (JOINTS_0/WEIGHTS_0), the game's own skinning
carries up to eight. The Bridge add-on writes `.tloumesh` for those meshes and
`game_mod` reads it with the same shape `read_glb_targets` returns, so
`merge_prims` / `swap_submesh` need no changes at all — this file proves that,
byte for byte, on the vanilla fixtures.

The add-on module is loaded by path: `tloukit_bridge/__init__.py` imports bpy,
`raw_mesh.py` does not, and that is exactly why the export logic lives there.
"""
import importlib.util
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

ADDON = (pathlib.Path(__file__).resolve().parents[1] / "blender_addon"
         / "tloukit_bridge" / "raw_mesh.py")
STAGE = pathlib.Path(__file__).resolve().parents[2] / "data" / "vanilla_stage"
BODY = STAGE / "ellie-body.pak"


def _load_raw_mesh():
    spec = importlib.util.spec_from_file_location("tloukit_raw_mesh", ADDON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RM = _load_raw_mesh()


def _mesh_record(name="part", nv=6, joints_width=8, uv1=True, seed=0):
    rng = np.random.default_rng(seed)
    weights = rng.random((nv, joints_width))
    weights[np.arange(nv), 0] += 2.0            # every vertex keeps a strong root
    weights /= weights.sum(axis=1, keepdims=True)
    joints = np.zeros((nv, joints_width), dtype=np.uint32)
    joints[:, :joints_width] = np.arange(joints_width, dtype=np.uint32)
    return dict(
        name=name,
        extras={"tloukit_part": name, "source_pak": "ellie-body.pak",
                "source_submesh": 3, "source_lod": 0, "source_path": "test",
                "tloukit_replaces": "donor"},
        pos=rng.random((nv, 3)).astype(np.float32),
        uv0=rng.random((nv, 2)).astype(np.float32),
        uv1=rng.random((nv, 2)).astype(np.float32) if uv1 else None,
        indices=np.arange(nv, dtype=np.uint16)[: (nv // 3) * 3],
        joints=joints,
        weights=weights.astype(np.float32),
        joint_map=[["bone_%d" % i, 70 + i] for i in range(joints_width)],
        stats={"max_used": joints_width, "clipped_vertices": 0},
    )


# ------------------------------------------------------------------ container
def test_tloumesh_roundtrip_keeps_every_array(tmp_path):
    record = _mesh_record(seed=1)
    path = tmp_path / "selection.tloumesh"
    info = RM.write_tloumesh(path, [record], generator="test")

    assert path.is_file() and info["bytes"] == path.stat().st_size
    targets = GM.read_raw_mesh(path)
    assert len(targets) == 1
    target = targets[0]
    assert target["extras"] == record["extras"]
    assert target["joint_map"].tolist() == [70 + i for i in range(8)]

    prim = target["prims"][0]
    np.testing.assert_array_equal(prim["pos"], record["pos"].astype(np.float64))
    np.testing.assert_array_equal(prim["uv0"], record["uv0"].astype(np.float64))
    np.testing.assert_array_equal(prim["uv1"], record["uv1"].astype(np.float64))
    np.testing.assert_array_equal(prim["joints"], record["joints"].astype(np.int64))
    np.testing.assert_array_equal(prim["weights"], record["weights"].astype(np.float64))
    np.testing.assert_array_equal(prim["indices"], record["indices"].astype(np.int64))
    # the file itself is a header + one blob, not a pickle of Blender state
    raw = path.read_bytes()
    assert raw[:8] == b"TLOUMESH"
    header, json_len = GM._raw_head(raw, path.name)
    assert header["version"] == RM.FORMAT_VERSION
    assert header["max_influences"] == 8
    assert len(raw) == 16 + json_len + header["blob_bytes"]
    # the historical entry point picks the reader by suffix as well, which is
    # what keeps the CLI's --multi guard working with either container
    assert GM.read_glb_targets(path)[0]["extras"] == record["extras"]


def test_tloumesh_without_second_uv_reports_none(tmp_path):
    path = tmp_path / "selection.tloumesh"
    RM.write_tloumesh(path, [_mesh_record(uv1=False)], generator="test")
    prim = GM.read_raw_mesh(path)[0]["prims"][0]
    assert prim["uv1"] is None
    assert prim["uv0"] is not None


def test_reader_rejects_a_foreign_or_future_file(tmp_path):
    bogus = tmp_path / "bogus.tloumesh"
    bogus.write_bytes(b"glTF" + b"\0" * 32)
    with pytest.raises(ValueError, match="not a .tloumesh"):
        GM.read_raw_mesh(bogus)

    future = tmp_path / "future.tloumesh"
    header = json.dumps({"format": "tloumesh", "version": 99, "meshes": []}).encode()
    future.write_bytes(b"TLOUMESH" + struct.pack("<II", 99, len(header)) + header)
    with pytest.raises(ValueError, match="version 99"):
        GM.read_raw_mesh(future)


# ------------------------------------------------------------------ influences
def test_collect_influences_keeps_the_strongest_eight():
    names = ["b%d" % i for i in range(9)]
    # one vertex, nine groups: the weakest (index 8) must be the one dropped
    per_vertex = [[(i, 0.01 + 0.1 * (9 - i)) for i in range(9)]]
    out = RM.collect_influences(per_vertex, names)
    assert out["clipped"] == 1
    assert out["max_used"] == 8
    assert out["joints"].shape == (1, 8)
    kept = set(out["names"])
    assert "b8" not in kept, "the weakest influence is the one that goes"
    assert abs(float(out["weights"].sum()) - 1.0) < 1e-6
    # the strongest stays first, and the row is normalised over what survived
    assert out["weights"][0, 0] > out["weights"][0, 1] > out["weights"][0, 7]
    assert abs(float(out["weights"][0].sum()) - 1.0) < 1e-6


def test_group_without_source_bone_index_is_an_export_error():
    with pytest.raises(RM.RawExportError) as info:
        RM.resolve_joint_map(["hips", "spine", "mystery"], {"hips": 1, "spine": 2})
    message = str(info.value)
    assert "mystery" in message
    assert "source_bone_index" in message
    # a bone index the 22-bit packing cannot hold is refused as well
    with pytest.raises(RM.RawExportError, match="22 bits"):
        RM.resolve_joint_map(["hips"], {"hips": 1024})


def test_writer_refuses_weights_that_are_not_normalised(tmp_path):
    record = _mesh_record()
    record["weights"] = record["weights"] * 0.5
    with pytest.raises(RM.RawExportError, match="not normalised"):
        RM.write_tloumesh(tmp_path / "bad.tloumesh", [record])


# ------------------------------------------------------- build through the pak
def _parse(pak_bytes, tmp_path, name):
    tmp = tmp_path / name
    tmp.write_bytes(pak_bytes)
    pk = pak_low.Pak(tmp)
    pk.parse_header()
    pk.scan_res_items()
    return pk, G.parse_submeshes_192(pk)


def _deref(pk, addr):
    bo = struct.unpack_from("<q", pk.data, addr)[0]
    pid = pk.pointer_page.get(addr)
    return bo + pk.pages[pid][0] if (bo > 0 and pid is not None) else 0


@pytest.mark.skipif(not BODY.exists(), reason="data/vanilla_stage/ellie-body.pak not present")
def test_build_mod_from_tloumesh_keeps_six_and_eight_influences(tmp_path):
    rng = np.random.default_rng(7)
    game = tmp_path / "game" / "build" / "pc" / "main"
    game.mkdir(parents=True)
    body_bytes = BODY.read_bytes()
    (game / "sp-common.psarc").write_bytes(
        W.build_psarc([("actor97/ellie-body.pak", body_bytes)]))
    body_pk, body_subs = _parse(body_bytes, tmp_path, "body.pak")

    target = next(s for s in body_subs
                  if s["nv"] and PS.read_stream(body_pk, s["pStream"], 0)["typ"] in (64, 65, 75, 76))
    st0 = PS.read_stream(body_pk, target["pStream"], 0)
    vpos = PS.decode(body_pk, st0)[:, :3]
    nv = 24
    pos = vpos[rng.integers(0, vpos.shape[0], nv)] + rng.normal(0, 1e-4, (nv, 3))
    indices = np.tile(np.array([0, 1, 2], dtype=np.uint16), nv // 3)

    # even vertices: 6 influences, odd: 8 — the counts the vanilla meshes use.
    # The arrays come from the add-on's own collector, so this exercises the
    # real path (groups -> sorted, normalised rows -> file -> pak) end to end.
    group_names = ["bone_%d" % i for i in range(8)]
    bone_index = {name: 70 + i for i, name in enumerate(group_names)}
    per_vertex = []
    expected = []
    for i in range(nv):
        count = 6 if i % 2 == 0 else 8
        w = rng.random(count) + 0.05
        w /= w.sum()
        per_vertex.append([(k, float(w[k])) for k in range(count)])
        order = np.argsort(-w, kind="stable")
        expected.append((count, [70 + int(k) for k in order], w[order]))
    influences = RM.collect_influences(per_vertex, group_names)
    assert influences["max_used"] == 8 and influences["clipped"] == 0
    joint_map = RM.resolve_joint_map(influences["names"], bone_index)

    path = tmp_path / "selection.tloumesh"
    RM.write_tloumesh(path, [dict(
        name="test_mesh",
        extras={"source_pak": "ellie-body.pak", "source_submesh": target["i"],
                "source_lod": 0},
        pos=pos, uv0=rng.random((nv, 2)), uv1=rng.random((nv, 2)),
        indices=indices, joints=influences["joints"],
        weights=influences["weights"], joint_map=joint_map,
    )], generator="test")

    read = GM.read_raw_mesh(path)[0]
    assert read["prims"][0]["joints"].shape == (nv, 8)
    assert read["joint_map"].tolist() == [70 + i for i in range(8)]

    out = tmp_path / "raw.psarc"
    stats = GM.build_mod(str(path), str(out), str(game), vertex_colour="white",
                         log=lambda message: None)
    assert stats["targets"][0]["nv"] == nv

    from archive_io import Archive
    a = Archive(str(out))
    entry = a.entry("actor97/ellie-body.pak")
    pak_bytes = entry.read(0, entry.size)
    a.close()

    pk2, subs2 = _parse(pak_bytes, tmp_path, "out.pak")
    s2 = subs2[target["i"]]
    assert s2["nv"] == nv
    sk = s2["skOff"]
    maps = np.frombuffer(pk2.data, dtype="<u4", count=nv * 2,
                         offset=_deref(pk2, sk + 16)).reshape(-1, 2)
    pool_size = struct.unpack_from("<I", pk2.data, sk + 4)[0]
    pool = np.frombuffer(pk2.data, dtype="<u4", count=pool_size,
                         offset=_deref(pk2, sk + 24))

    seen_counts = set()
    for i in range(nv):
        count, want_bones, want = expected[i]
        assert int(maps[i, 0]) == count, "influence count %d was not preserved" % count
        seen_counts.add(int(maps[i, 0]))
        start = int(maps[i, 1]) // 4
        row = pool[start:start + count]
        bones_out = (row >> 22).astype(np.int64)
        weights_out = (row & 0x3FFFFF).astype(np.float64) / 0x3FFFFF
        assert bones_out.max() < 1024
        # the pool is written strongest-first, exactly like the source row
        assert bones_out.tolist() == want_bones
        np.testing.assert_allclose(weights_out, want, atol=1e-6)
        assert abs(weights_out.sum() - 1.0) < 1e-5
    assert seen_counts == {6, 8}
