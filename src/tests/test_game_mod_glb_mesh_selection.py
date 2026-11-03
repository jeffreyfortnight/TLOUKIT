"""GLB mesh identity and safe Job cancellation regression tests."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")

import game_mod
from jobs import Job, JobCancelled


def _make_glb(path: Path) -> None:
    binary = bytearray()
    buffer_views = []
    accessors = []

    def add_array(array: np.ndarray, component_type: int, kind: str) -> int:
        dtype = array.dtype.newbyteorder("<")
        raw = np.asarray(array, dtype=dtype).tobytes()
        while len(binary) % 4:
            binary.append(0)
        offset = len(binary)
        binary.extend(raw)
        view_index = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw)})
        accessor_index = len(accessors)
        accessors.append({"bufferView": view_index, "componentType": component_type,
                          "count": int(array.shape[0]), "type": kind})
        return accessor_index

    mesh_attrs = []
    for base in (1.0, 7.0):
        pos = add_array(np.array([[base, base + 1, base + 2]], dtype="<f4"), 5126, "VEC3")
        uv = add_array(np.array([[0.25, 0.75]], dtype="<f4"), 5126, "VEC2")
        joints = add_array(np.array([[0, 0, 0, 0]], dtype="<u2"), 5123, "VEC4")
        weights = add_array(np.array([[1, 0, 0, 0]], dtype="<f4"), 5126, "VEC4")
        indices = add_array(np.array([0], dtype="<u2"), 5123, "SCALAR")
        mesh_attrs.append({"attributes": {"POSITION": pos, "TEXCOORD_0": uv,
                                           "JOINTS_0": joints, "WEIGHTS_0": weights},
                           "indices": indices})

    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
        "meshes": [
            {"name": "mesh-a", "primitives": [mesh_attrs[0]]},
            {"name": "mesh-b", "primitives": [mesh_attrs[1]]},
        ],
        "nodes": [
            {"name": "mesh-a", "mesh": 0,
             "extras": {"source_pak": "body.pak", "source_submesh": 1}},
            {"name": "mesh-b", "mesh": 1,
             "extras": {"source_pak": "body.pak", "source_submesh": 7}},
        ],
        "scenes": [{"nodes": [0, 1]}], "scene": 0,
    }
    raw_json = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    raw_json += b" " * (-len(raw_json) % 4)
    raw_bin = bytes(binary) + b"\0" * (-len(binary) % 4)
    json_chunk = struct.pack("<I4s", len(raw_json), b"JSON") + raw_json
    bin_chunk = struct.pack("<I4s", len(raw_bin), b"BIN\0") + raw_bin
    total = 12 + len(json_chunk) + len(bin_chunk)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, total) + json_chunk + bin_chunk)


def test_read_glb_mesh_selects_the_requested_node_not_first_mesh(tmp_path):
    path = tmp_path / "multi-part.glb"
    _make_glb(path)

    mesh = game_mod.read_glb_mesh(path, mesh_name="mesh-b")

    assert mesh["extras"]["source_submesh"] == 7
    np.testing.assert_allclose(mesh["prims"][0]["pos"], [[7.0, 8.0, 9.0]])


def test_read_glb_mesh_keeps_legacy_first_mesh_default(tmp_path):
    path = tmp_path / "multi-part.glb"
    _make_glb(path)

    mesh = game_mod.read_glb_mesh(path)

    assert mesh["extras"]["source_submesh"] == 1
    np.testing.assert_allclose(mesh["prims"][0]["pos"], [[1.0, 2.0, 3.0]])


def test_read_glb_mesh_rejects_unknown_mesh_name(tmp_path):
    path = tmp_path / "multi-part.glb"
    _make_glb(path)

    with pytest.raises(ValueError, match="was not found"):
        game_mod.read_glb_mesh(path, mesh_name="not-there")


def test_job_reports_cooperative_cancellation_without_fatal_error():
    def work(progress=None, cancel=None, log=None):
        raise JobCancelled("stop at safe boundary")

    job = Job(work)
    job.start()
    result = job.wait(timeout=5)

    assert result is not None
    assert result["cancelled"] is True
    assert result["errors"] == []
    assert "stop at safe boundary" in result["cancel_reason"]


def test_nearest_honours_cancellation_at_chunk_boundary():
    src = np.zeros((8, 3), dtype=np.float64)
    dst = np.ones((8, 3), dtype=np.float64)

    with pytest.raises(JobCancelled, match="safe checkpoint"):
        game_mod._nearest(src, dst, step=4, cancel=lambda: True)


def test_read_glb_mesh_requires_exactly_one_target_node_for_builds(tmp_path):
    path = tmp_path / "multi-part.glb"
    _make_glb(path)

    with pytest.raises(ValueError, match="exactly one target mesh node"):
        game_mod.read_glb_mesh(path, require_target=True)

    # Rebuild a GLB where only the selected node carries Bridge target extras.
    raw = path.read_bytes()
    json_size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20:20 + json_size].decode("utf-8"))
    doc["nodes"][0].pop("extras")
    encoded = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    encoded += b" " * (-len(encoded) % 4)
    json_chunk = struct.pack("<I4s", len(encoded), b"JSON") + encoded
    binary = raw[20 + json_size:]
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(json_chunk) + len(binary))
                     + json_chunk + binary)

    mesh = game_mod.read_glb_mesh(path, require_target=True)
    assert mesh["extras"]["source_submesh"] == 7
    np.testing.assert_allclose(mesh["prims"][0]["pos"], [[7.0, 8.0, 9.0]])


def test_build_target_reader_rejects_source_part_lod0_glb(tmp_path):
    path = tmp_path / "assets" / "GLB" / "parts" / "LOD0" / "body.pak.glb"
    _make_glb(path)

    with pytest.raises(ValueError, match="source geometry"):
        game_mod.read_glb_mesh(path, require_target=True)
