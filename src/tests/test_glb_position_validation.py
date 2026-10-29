"""Pure GLB-position parser tests; Blender evaluation is covered by Blender-side smoke."""
import json
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "resources"))
from glb_position_validation import glb_expected_positions, read_glb


def write_glb(path, positions, *, source_pak="sample.pak", submesh=3):
    positions = np.asarray(positions, dtype="<f4").reshape(-1, 3)
    binary = positions.tobytes()
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "sample_mesh", "mesh": 0,
                   "extras": {"source_pak": source_pak, "source_submesh": submesh}}],
        "meshes": [{"name": "sample_mesh", "primitives": [{"attributes": {"POSITION": 0}, "mode": 4}]}],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(binary)}],
        "accessors": [{"bufferView": 0, "byteOffset": 0, "componentType": 5126,
                       "count": len(positions), "type": "VEC3"}],
    }
    js = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    js += b" " * ((-len(js)) % 4)
    binary += b"\x00" * ((-len(binary)) % 4)
    chunks = struct.pack("<I4s", len(js), b"JSON") + js
    chunks += struct.pack("<I4s", len(binary), b"BIN\x00") + binary
    header = struct.pack("<4sII", b"glTF", 2, 12 + len(chunks))
    path.write_bytes(header + chunks)


def test_glb_position_reader_applies_astra_axis_conversion(tmp_path):
    p = tmp_path / "sample.glb"
    source = [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]
    write_glb(p, source)
    expected, names, mesh_nodes = glb_expected_positions(p)
    assert names == {"sample_mesh"}
    assert mesh_nodes == 1
    assert expected[("sample.pak", 3)].tolist() == [[1.0, -3.0, 2.0], [4.0, -6.0, 5.0]]


def test_reader_rejects_invalid_header(tmp_path):
    p = tmp_path / "bad.glb"
    p.write_bytes(b"not a glb")
    try:
        read_glb(p)
    except ValueError as ex:
        assert "not a GLB" in str(ex)
    else:
        raise AssertionError("invalid GLB unexpectedly parsed")
