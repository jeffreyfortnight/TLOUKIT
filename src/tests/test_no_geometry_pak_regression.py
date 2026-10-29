"""Regression: a PAK with no GEOMETRY_1 *and* no JOINT_HIERARCHY must never kill a batch.

2026-10-26 review, defect #1. `export_paks_to_glb` collected such a PAK into
`per_pak_meshes` with an empty mesh list, then the write loop called
`g.skin(name, skels[name])`. That key cannot exist (the PAK has no skeleton),
so a single data/texture PAK in the selection aborted the whole export with
KeyError and the user saw "Export Failed: 0 GLB created" even though the mesh
PAK next to it had decoded fine.

The vendored ASTRA `export()` guards its skeleton branch with
`if not a['meshes'] and a['skeleton']` (vendor/astra_convert.py:524); the
wrapper had lost that guard. These tests pin the guard and the reporting.

`data/vanilla_stage/aef-accessibility-phys.pak` is a real game PAK (384 bytes,
extracted from sp-common.psarc, sha256 b2a72b72…6dc0), so the regression runs
on genuine game bytes on every machine, with no game install required.
"""
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1]
ROOT = SRC.parent
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

import glb_export as GX  # noqa: E402
from vendor.astra_convert import Pak  # noqa: E402

VANILLA = ROOT / "data" / "vanilla_stage"
NO_GEOMETRY = VANILLA / "aef-accessibility-phys.pak"
MESH = VANILLA / "ellie-body.pak"
SKELETON = VANILLA / "ellie-skel.pak"
SKELETON_ONLY = VANILLA / "ellie-hair-cloth-skel.pak"


def _stage(tmp_path, *sources):
    stage = tmp_path / "stage"
    stage.mkdir()
    for src in sources:
        (stage / src.name).write_bytes(src.read_bytes())
    return stage


def test_fixture_really_has_no_geometry_and_no_skeleton():
    """The premise of the regression must hold on the committed bytes."""
    pak = Pak(NO_GEOMETRY)
    types = {item["type"] for item in pak.items}
    assert "GEOMETRY_1" not in types
    assert "JOINT_HIERARCHY" not in types
    assert pak.meshes() == []
    assert pak.skeleton() is None


def test_no_geometry_pak_does_not_abort_the_batch(tmp_path):
    """Mesh + skeleton + data PAK: two GLBs, one honest skip, no exception."""
    stage = _stage(tmp_path, MESH, SKELETON, NO_GEOMETRY)
    out = tmp_path / "out"
    res = GX.export_paks_to_glb(stage, out, lod_policy="lod0")

    files = sorted(g["file"] for g in res["glbs"])
    assert files == ["parts/LOD0/ellie-body.glb", "skeletons/ellie-skel.glb"]
    for rel in files:
        assert (out / rel).is_file() and (out / rel).stat().st_size > 0

    skipped = {s["pak"]: s for s in res["skipped"]}
    assert list(skipped) == ["aef-accessibility-phys.pak"]
    assert skipped["aef-accessibility-phys.pak"]["status"] == "No geometry"
    assert "no GEOMETRY_1" in skipped["aef-accessibility-phys.pak"]["reason"]
    # The mesh PAK must not be reported as skipped or as missing a skeleton.
    assert not any(s["pak"] == "ellie-body.pak" for s in res["skipped"])


def test_no_geometry_pak_alone_is_a_skip_not_a_crash(tmp_path):
    stage = _stage(tmp_path, NO_GEOMETRY)
    res = GX.export_paks_to_glb(stage, tmp_path / "out", lod_policy="lod0")
    assert res["glbs"] == []
    assert [s["status"] for s in res["skipped"]] == ["No geometry"]


def test_skeleton_only_pak_still_exports_its_skeleton(tmp_path):
    """The 2026-10-24 skeleton branch must keep working after the guard."""
    stage = _stage(tmp_path, SKELETON_ONLY)
    out = tmp_path / "out"
    res = GX.export_paks_to_glb(stage, out, lod_policy="lod0")
    assert [g["file"] for g in res["glbs"]] == ["skeletons/ellie-hair-cloth-skel.glb"]
    assert res["skipped"] == []


def test_job_wrapper_reports_success_instead_of_fatal(tmp_path):
    """Exactly what the UI runs: the Job wrapper must not turn this into FATAL."""
    from jobs import Job

    stage = _stage(tmp_path, MESH, SKELETON, NO_GEOMETRY)
    out = tmp_path / "out"

    def work(progress=None, cancel=None, log=None):
        return GX.export_paks_to_glb(stage, out, lod_policy="lod0")

    job = Job(work)
    job.start()
    res = job.wait(180)
    # Job only adds job_id/cancelled; a crash would surface as a FATAL errors entry.
    assert not res.get("errors"), res.get("errors")
    assert len(res.get("glbs", [])) == 2
    assert [s["status"] for s in res.get("skipped", [])] == ["No geometry"]
