"""swap_submesh on an uncompressed-float pak: ellie-arms (types 0/1/2/3/11).

The arms pak skips quantisation entirely — f32 positions, f16 UV pairs,
byte colour and extra streams. The swap must keep the descriptor types,
write f32/f16 back unchanged, and round-trip positions exactly.
"""
import pathlib
import struct
import sys
import tempfile

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import game_mod as GM  # noqa: E402
import pak_streams as PS  # noqa: E402
from vendor import pak_low  # noqa: E402
from vendor import pak_geo_low as G  # noqa: E402

ARMS = (pathlib.Path(__file__).resolve().parents[2]
        / "data" / "vanilla_stage" / "ellie-arms.pak")


def _parse(pak_data, tmp_path, name="in.pak"):
    tmp = tmp_path / name
    tmp.write_bytes(pak_data)
    pk = pak_low.Pak(tmp)
    pk.parse_header()
    pk.scan_res_items()
    return pk, G.parse_submeshes_192(pk)


@pytest.mark.skipif(not ARMS.exists(), reason="data/vanilla_stage/ellie-arms.pak not present")
def test_swap_f32_streams(tmp_path):
    pak_data = ARMS.read_bytes()
    pk, subs = _parse(pak_data, tmp_path)
    target = subs[0]
    streams = [PS.read_stream(pk, target["pStream"], j)
               for j in range(target["nSrc"])]
    assert [st["typ"] for st in streams] == [0, 1, 2, 3, 11]
    vpos = PS.decode(pk, streams[0])[:, :3]

    n = 16
    rng = np.random.default_rng(3)
    pos = vpos[rng.integers(0, vpos.shape[0], n)] + rng.normal(0, 1e-4, (n, 3))
    uv0 = rng.random((n, 2))
    uv1 = rng.random((n, 2))
    mesh = dict(prims=[dict(
        pos=pos, uv0=uv0, uv1=uv1,
        joints=np.full((n, 4), 70, dtype=np.int64),
        weights=np.tile(np.array([[1.0, 0, 0, 0]], dtype=np.float32), (n, 1)),
        indices=np.tile(np.array([0, 1, 2], dtype=np.uint16), 5))])
    new_pak, stats = GM.swap_submesh(pak_data, target["i"], mesh, None,
                                     vertex_colour="white")
    assert stats["nv"] == n

    pk2, subs2 = _parse(new_pak, tmp_path, "out.pak")
    s2 = subs2[target["i"]]
    st2 = [PS.read_stream(pk2, s2["pStream"], j) for j in range(s2["nSrc"])]
    assert [st["typ"] for st in st2] == [0, 1, 2, 3, 11], "descriptor types must survive"
    assert st2[0]["size"] == n * 12, "f32 positions stay 12 B/vertex"
    # positions round-trip exactly through f32
    pos2 = PS.decode(pk2, st2[0])[:, :3]
    np.testing.assert_allclose(pos2, pos, rtol=0, atol=1e-6)
    # UVs come back through f16 (about three decimal digits)
    uv0_2 = PS.decode(pk2, st2[1])[:, :2]
    np.testing.assert_allclose(uv0_2, uv0, atol=1e-3)
    uv1_2 = PS.decode(pk2, st2[4])[:, :2]
    np.testing.assert_allclose(uv1_2, uv1, atol=1e-3)
    # colour written white
    col = np.frombuffer(pk2.data[st2[2]["off"]:st2[2]["off"] + st2[2]["size"]],
                        dtype=np.uint8).reshape(n, 4)
    assert (col == 255).all()
    # the extra stream (type 3) keeps the vanilla values at the nearest vertex
    raw1 = pk.data[streams[3]["off"]:streams[3]["off"] + streams[3]["size"]]
    table = np.frombuffer(raw1, dtype=np.uint8).reshape(-1, 4)
    nearest, _ = GM._nearest(vpos, pos)
    extra2 = np.frombuffer(pk2.data[st2[3]["off"]:st2[3]["off"] + st2[3]["size"]],
                           dtype=np.uint8).reshape(n, 4)
    np.testing.assert_array_equal(extra2, table[nearest])
    # weights: one influence per vertex on bone 70, vanilla (joint<<22)|weight pool
    sk = s2["skOff"]
    ver, nw, unknown, skflags = struct.unpack_from("<4I", pk2.data, sk)
    assert unknown == 0

    def deref(addr):
        bo = struct.unpack_from("<q", pk2.data, addr)[0]
        pid = pk2.pointer_page.get(addr)
        return bo + pk2.pages[pid][0] if (bo > 0 and pid is not None) else 0

    maps = np.frombuffer(pk2.data, dtype="<u4", count=n * 2,
                         offset=deref(sk + 16)).reshape(-1, 2)
    assert (maps[:, 0] == 1).all()
    pool = np.frombuffer(pk2.data, dtype="<u4", count=n, offset=deref(sk + 24))
    assert ((pool >> 22) == 70).all()
    np.testing.assert_allclose((pool & 0x3FFFFF) / 0x3FFFFF, 1.0, atol=1e-6)
    # page invariant
    pages_end = pk2.pages[-1][0] + pk2.pages[-1][1]
    tail = struct.unpack_from("<I", pk2.data, 0x20)[0]
    assert pages_end + tail == len(new_pak)
    assert max(p[1] for p in pk2.pages) <= 1_048_576
