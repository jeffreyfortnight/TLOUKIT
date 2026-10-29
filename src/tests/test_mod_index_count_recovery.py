"""Regression coverage for mod PAKs whose mesh descriptor ni is zero.

Uses the included mod archive and vanilla Ellie PAK as known-good calibration
sources. Since 2026-10-27 the graded recovery (alias / span-fill-subset /
plateau) also proves the low-detail mesh whose payload does not end at the
next pointer target; that mesh is asserted to match its vanilla copy exactly.
"""
from pathlib import Path
import sys

import numpy as np
import pytest

SRC = Path(__file__).resolve().parents[1]
ROOT = SRC.parent
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

from archive_io import Archive  # noqa: E402
from vendor.astra_convert import Pak  # noqa: E402

MOD_ARCHIVE = ROOT / "data" / "mod" / "ellie_nude_vanilla.psarc"
VANILLA_BODY = ROOT / "data" / "vanilla_stage" / "ellie-body.pak"
MOD_MEMBER = "actor97/ellie-intergalactic-l-bicep-bandage.pak"
@pytest.fixture(scope="module")
def calibration_paks(tmp_path_factory):
    if not MOD_ARCHIVE.is_file() or not VANILLA_BODY.is_file():
        pytest.skip("included Ellie mod archive / vanilla calibration PAK unavailable")
    work = tmp_path_factory.mktemp("mod-ni-recovery")
    archive = Archive(MOD_ARCHIVE)
    try:
        names = archive.names()
        if MOD_MEMBER not in names:
            pytest.skip(f"mod archive member missing: {MOD_MEMBER}")
        entry = archive.entry(MOD_MEMBER)
        mod_path = work / Path(MOD_MEMBER).name
        mod_path.write_bytes(entry.read(0, entry.size))
    finally:
        archive.close()
    return Pak(VANILLA_BODY), Pak(mod_path)


def _mesh_map(pak):
    return {mesh["name"]: mesh for mesh in pak.meshes()}


def _max_triangle_edge(mesh):
    pos = mesh["positions"]
    tri = mesh["triangles"].astype(np.int64, copy=False)
    p0, p1, p2 = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    return float(max(
        np.linalg.norm(p0 - p1, axis=1).max(initial=0.0),
        np.linalg.norm(p1 - p2, axis=1).max(initial=0.0),
        np.linalg.norm(p2 - p0, axis=1).max(initial=0.0),
    ))


def test_zeroed_mod_index_counts_match_vanilla_calibration(calibration_paks):
    vanilla_pak, mod_pak = calibration_paks
    vanilla = _mesh_map(vanilla_pak)
    mod = _mesh_map(mod_pak)
    # 15 since 2026-10-27: graded recovery also proves the low-detail pants
    # mesh (plateau-full mode, byte-exact vs vanilla).
    assert len(mod) == 15

    exact_counts = {
        "innershirt_tuck_lod0_LODShape0_shader0_merged_partition0": 12033,
        "shoes_lod0_LODShape0_shader1_merged_partition0": 25443,
        "pants_lod0_LODShape0_shader2_merged_partition0": 24534,
        "pants_lod0_LODShape0_shader3_merged_partition0": 840,
    }
    for name, expected_ni in exact_counts.items():
        assert name in vanilla and name in mod, name
        m = mod[name]
        assert len(m["triangles"]) * 3 == expected_ni, name
        assert len(vanilla[name]["triangles"]) * 3 == expected_ni, name
        # These are copies of vanilla meshes; the decoded arrays must stay exact.
        np.testing.assert_array_equal(m["positions"], vanilla[name]["positions"], err_msg=name)
        np.testing.assert_array_equal(m["triangles"], vanilla[name]["triangles"], err_msg=name)
        assert np.unique(m["triangles"]).size == len(m["positions"]), name
        assert _max_triangle_edge(m) <= 0.5, name


def test_all_recovered_meshes_match_their_vanilla_copies(calibration_paks):
    vanilla_pak, mod_pak = calibration_paks
    vanilla = _mesh_map(vanilla_pak)
    mod = _mesh_map(mod_pak)
    assert len(mod) == 15
    for name, mesh in mod.items():
        assert name in vanilla, name
        np.testing.assert_array_equal(mesh["positions"], vanilla[name]["positions"], err_msg=name)
        np.testing.assert_array_equal(mesh["triangles"], vanilla[name]["triangles"], err_msg=name)
        assert _max_triangle_edge(mesh) <= 0.5, name


def test_previously_ambiguous_low_detail_mesh_now_recovers_byte_exact(calibration_paks):
    """2026-10-27: the mesh whose payload does not end at the next pointer
    target used to be skipped as unprovable. Plateau recovery now proves its
    index count; the decoded triangles must equal the vanilla copy exactly."""
    vanilla_pak, mod_pak = calibration_paks
    vanilla = _mesh_map(vanilla_pak)
    mod = _mesh_map(mod_pak)
    expected = "pants_lod0_LODShape2_shader3_merged_partition0"
    assert not mod_pak.partial_skips, mod_pak.partial_skips
    assert expected in mod and expected in vanilla, expected
    np.testing.assert_array_equal(mod[expected]["triangles"], vanilla[expected]["triangles"])
    np.testing.assert_array_equal(mod[expected]["positions"], vanilla[expected]["positions"])


def test_26bit_innershirt_stream_remains_reference_consistent(calibration_paks):
    vanilla_pak, mod_pak = calibration_paks
    vanilla = _mesh_map(vanilla_pak)
    mod = _mesh_map(mod_pak)
    name = "innershirt_tuck_lod0_LODShape0_shader0_merged_partition0"
    mesh = vanilla[name]
    stream = next(s for s in mesh["streams"] if s["type"] == 64)
    assert stream["bits"] == 26 and stream["widths"][:3] == [8, 10, 8]
    assert mesh["bbox_error"] < 0.001
    assert _max_triangle_edge(mesh) <= 0.5
    # Same source position/index payloads in the mod copy: the export path has
    # no evidence for changing the 26-bit decoder based on this comparison.
    np.testing.assert_array_equal(mod[name]["positions"], mesh["positions"])
    np.testing.assert_array_equal(mod[name]["triangles"], mesh["triangles"])
