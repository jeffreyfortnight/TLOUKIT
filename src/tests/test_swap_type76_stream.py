"""swap_submesh must tolerate every vanilla stream layout of a real part.

ellie-body.pak's shoes LODShape2/3 carry their fourth stream as bit-packed
type 76 (27/23 bits), while LODShape0/1 of the same part use raw type 12 —
the same kind of attribute, two encodings. The swap used to read the type-76
stream as raw RGBA bytes and crashed on the reshape, which broke every
--lods build against this pak.
"""
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import game_mod as GM  # noqa: E402
import pak_streams as PS  # noqa: E402
from vendor import pak_geo_low as G  # noqa: E402
from vendor import pak_low  # noqa: E402

BODY = (pathlib.Path(__file__).resolve().parents[2]
        / "data" / "vanilla_stage" / "ellie-body.pak")


def _parse(pak_data, tmp_path):
    tmp = tmp_path / "in.pak"
    tmp.write_bytes(pak_data)
    pk = pak_low.Pak(tmp)
    pk.parse_header()
    pk.scan_res_items()
    return pk, G.parse_submeshes_192(pk)


@pytest.mark.skipif(not BODY.exists(),
                    reason="data/vanilla_stage/ellie-body.pak not present")
def test_swap_keeps_a_type76_fourth_stream(tmp_path):
    pak_data = BODY.read_bytes()
    pk, subs = _parse(pak_data, tmp_path)
    target = next(s for s in subs
                  if s["name"].startswith("shoes_lod0_LODShape2"))
    streams = [PS.read_stream(pk, target["pStream"], j)
               for j in range(target["nSrc"])]
    assert streams[4]["typ"] == 76          # the layout this test exists for
    vpos = PS.decode(pk, streams[0])[:, :3]
    vanilla4 = PS.decode(pk, streams[4])

    n = 9
    rng = np.random.default_rng(7)
    pos = vpos[rng.integers(0, vpos.shape[0], n)] + rng.normal(0, 1e-4, (n, 3))
    mesh = dict(prims=[dict(
        pos=pos,
        uv0=rng.random((n, 2)), uv1=rng.random((n, 2)),
        joints=np.tile(np.array([[70, 71, 72, 73]], dtype=np.int32), (n, 1)),
        weights=np.tile(np.array([[0.7, 0.1, 0.1, 0.1]],
                                 dtype=np.float32), (n, 1)),
        indices=np.tile(np.array([0, 1, 2], dtype=np.uint16), (n // 3, 1)))])
    new_pak, stats = GM.swap_submesh(pak_data, target["i"], mesh, None,
                                     vertex_colour="white")
    assert stats["nv"] == n

    pk2, subs2 = _parse(new_pak, tmp_path)
    t2 = subs2[target["i"]]
    st2 = [PS.read_stream(pk2, t2["pStream"], j) for j in range(t2["nSrc"])]
    assert st2[4]["typ"] == 76              # descriptor keeps the vanilla type
    assert st2[4]["n"] == n
    assert st2[4]["size"] == (n * st2[4]["bits"] + 7) // 8
    nearest, _ = GM._nearest(vpos, pos)
    got = PS.decode(pk2, st2[4])
    # same policy as the byte streams: the vanilla values at the closest
    # vanilla vertex, re-encoded on the same quantisation grid
    np.testing.assert_allclose(got, vanilla4[nearest], rtol=0, atol=1e-9)
