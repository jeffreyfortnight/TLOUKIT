"""LOD generation: clustering must reduce, stay valid and keep the shape."""
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import mesh_lod as L  # noqa: E402


def sphere(n=40, r=1.0):
    """A closed UV sphere: positions, UVs, one joint, weights, triangles."""
    u = np.linspace(0, 2 * np.pi, n, endpoint=False)
    v = np.linspace(0, np.pi, n // 2)
    uu, vv = np.meshgrid(u, v)
    pos = np.stack([r * np.sin(vv) * np.cos(uu),
                    r * np.cos(vv),
                    r * np.sin(vv) * np.sin(uu)], axis=-1).reshape(-1, 3)
    uv0 = np.stack([uu / (2 * np.pi), vv / np.pi], axis=-1).reshape(-1, 2)
    m = n // 2
    tris = []
    for j in range(m - 1):
        for i in range(n):
            a = j * n + i
            b = j * n + (i + 1) % n
            c = (j + 1) * n + i
            d = (j + 1) * n + (i + 1) % n
            tris += [(a, c, b), (b, c, d)]
    joints = np.zeros((len(pos), 1), dtype=np.int64)
    weights = np.ones((len(pos), 1))
    return pos, uv0, uv0, joints, weights, np.array(tris).reshape(-1)


def test_reduces_and_stays_valid():
    pos, uv0, uv1, joints, weights, indices = sphere()
    n_in = len(pos)
    for target in (n_in // 2, n_in // 4, n_in // 8):
        p, u0, u1, j, w, i, st = L.simplify(pos, uv0, uv1, joints, weights, indices, target)
        assert st["out_verts"] <= target * 1.35, (target, st)
        assert st["out_verts"] > target * 0.4
        assert len(i) % 3 == 0 and len(i) > 0
        assert i.max() < len(p)                       # every index in range
        t = i.reshape(-1, 3)
        assert not ((t[:, 0] == t[:, 1]) | (t[:, 1] == t[:, 2])
                    | (t[:, 2] == t[:, 0])).any()      # no collapsed triangles
        assert len(u0) == len(p) == len(j) == len(w)


def test_stays_inside_the_original_shape():
    """A LOD must not grow past the source and must not shrink to a blob."""
    pos, uv0, uv1, joints, weights, indices = sphere()
    p, *_rest, st = L.simplify(pos, uv0, uv1, joints, weights, indices, len(pos) // 6)
    assert (p.min(axis=0) >= pos.min(axis=0) - 1e-6).all()
    assert (p.max(axis=0) <= pos.max(axis=0) + 1e-6).all()
    extent_in = pos.max(axis=0) - pos.min(axis=0)
    extent_out = p.max(axis=0) - p.min(axis=0)
    assert (extent_out >= 0.85 * extent_in).all(), (extent_out, extent_in)


def test_no_reduction_when_target_is_the_input():
    pos, uv0, uv1, joints, weights, indices = sphere()
    p, u0, _u1, _j, _w, i, st = L.simplify(pos, uv0, uv1, joints, weights,
                                           indices, len(pos))
    assert st["out_verts"] == len(pos)
    assert len(i) == len(indices)
    assert np.array_equal(p, pos)
