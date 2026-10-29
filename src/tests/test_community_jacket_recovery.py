"""Regression coverage for the community Ellie-Nude-821 jacket PAK.

The 821 repacker emits merged partitions, alias descriptors (zeroed copies of
intact siblings) and prefix-shared index buffers, so many submeshes carry zero
descriptor counts. History of the recovery, measured on this fixture:

* 2026-10-24 span-fill only          -> 29/48
* 2026-10-27 graded modes            -> 46/48, but 9 of those were *wrong*:
  the alias rule accepted any sibling with the same ``faces_ptr`` and ``nv``,
  even when the sibling's vertex stream was different data. ``hardware_p0``
  shares the body's index buffer byte-for-byte yet its positions differ by
  0.34 m (median), which produced shredded meshes in Blender.
* 2026-10-27 (this contract)         -> 45/48 with **no incoherent mesh**:
  - alias now also requires the same vertex-stream pointer;
  - every recovered buffer must pass a scale-free coherence gate
    (total area / bbox_diag^2 <= 5; correct meshes measure <= 1.47, broken
    recoveries >= 28);
  - a descriptor whose stream pointer is a decoy is re-attached to the real
    stream of the same PAK (``foreign-stream`` proof);
  - a proven bit order (bbox-exact) is never "rescued" by the opposite order.

The three remaining skips are honest: their index buffers do not validate
against any vertex stream in the PAK.

The PAK decode takes ~7 s, so meshes() runs once per module and the result is
memoized on the Pak instance.
"""
from pathlib import Path
import sys
from collections import Counter

import pytest

SRC = Path(__file__).resolve().parents[1]
ROOT = SRC.parent
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

from vendor.astra_convert import Pak  # noqa: E402

JACKET = ROOT / "data" / "mod" / "ellie821-intergalactic-jacket.pak"


@pytest.fixture(scope="module")
def jacket_pak():
    if not JACKET.is_file():
        pytest.skip("community jacket fixture unavailable")
    pak = Pak(JACKET)
    if getattr(pak, "_memoized_meshes", None) is None:
        meshes = pak.meshes()
        pak._memoized_meshes = (meshes, list(pak.partial_skips), list(pak.mod_ni_proofs))
    return pak


def _state(pak):
    return pak._memoized_meshes


def test_45_of_48_submeshes_decode(jacket_pak):
    meshes, skips, _ = _state(jacket_pak)
    assert len(meshes) == 45
    assert len(skips) == 3


def test_remaining_skips_are_the_unprovable_buffers(jacket_pak):
    _, skips, _ = _state(jacket_pak)
    names = [name for name, _ in skips]
    assert sorted(names) == [
        "hybrid_LODShape0_shorts_p0",
        "hybrid_LODShape0_top_p2",
        "hybrid_LODShape1_shorts_p0",
    ]


def test_no_recovered_mesh_is_incoherent(jacket_pak):
    """Every decoded mesh must pass the same scale-free gate the recovery uses.

    area/bbox_diag^2 is <= 1.47 for every correct mesh measured on the shipped
    data (vanilla arms/body/head/jacket and this mod); broken recoveries land
    at 28..752. A shredded mesh would fail here.
    """
    import numpy as np
    meshes, _, _ = _state(jacket_pak)
    worst = 0.0
    for m in meshes:
        P = np.asarray(m["positions"], dtype=np.float64)
        T = np.asarray(m["triangles"], dtype=np.int64)
        diag = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
        area = 0.5 * float(np.linalg.norm(
            np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1).sum())
        ratio = area / (diag * diag) if diag > 0 else 0.0
        worst = max(worst, ratio)
        assert ratio <= 5.0, (m["name"], ratio)
    assert worst <= 1.5, worst


def test_proof_kinds_are_recorded(jacket_pak):
    _, _, proofs = _state(jacket_pak)
    kinds = Counter(kind.split(":")[0] if kind else "alias" for _, kind, _ in proofs)
    assert kinds == Counter({
        "spanfill-strict": 17,
        "foreign-stream": 8,
        "plateau-full": 5,
        "plateau-subset": 2,
        "spanfill-subset": 1,
    })


def test_foreign_stream_recovery_matches_the_real_stream(jacket_pak):
    """The decoy-stream descriptors are re-attached to the stream that fits.

    hardware_p0 shares the body's index buffer, so its true vertex stream is
    the body's (same nv, same triangles); top_p1 needs the larger body stream
    (26488 vertices) even though its own decoy stream has 9594.
    """
    meshes, _, proofs = _state(jacket_pak)
    foreign = {name: (kind.split(":", 1)[1], ni) for name, kind, ni in proofs
               if kind.startswith("foreign-stream:")}
    owner, ni = foreign["hybrid_LODShape0_hardware_p0"]
    assert owner.startswith("growhouse_body_lod0_LODShape0_shader2")
    assert ni == 50763
    owner, ni = foreign["hybrid_LODShape0_top_p1"]
    assert owner.startswith("growhouse_body_lod0_LODShape0_shader1")
    assert ni == 54000
    by_name = {m["name"]: m for m in meshes}
    assert by_name["hybrid_LODShape0_top_p1"]["recovered_stream_of"].startswith(
        "growhouse_body_lod0_LODShape0_shader1")
    assert len(by_name["hybrid_LODShape0_top_p1"]["positions"]) == 26488


def test_alias_requires_the_same_vertex_stream(jacket_pak):
    """No alias proof may be recorded when the sibling has different vertices."""
    _, _, proofs = _state(jacket_pak)
    assert not [p for p in proofs if p[1] == "alias"]
