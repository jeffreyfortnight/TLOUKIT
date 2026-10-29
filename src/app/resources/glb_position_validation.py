"""Independent GLB geometry-position audit used by Blender-side checks.

ASTRA GLBs carry source_pak/source_submesh in node extras. This module reads the
original POSITION accessors and compares them with evaluated Blender-world-space
vertices after the glTF Y-up -> Blender Z-up conversion. It does not modify GLBs.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np


def read_glb(path):
    path = Path(path)
    raw = path.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError(f"not a GLB: {path}")
    version, total = struct.unpack_from("<II", raw, 4)
    if version != 2 or total > len(raw) or total < 20:
        raise ValueError(f"invalid GLB header: version={version} declared={total} actual={len(raw)}")
    pos = 12
    gltf = None
    binary = b""
    while pos + 8 <= total:
        chunk_len = struct.unpack_from("<I", raw, pos)[0]
        chunk_type = raw[pos + 4:pos + 8]
        start = pos + 8
        end = start + chunk_len
        if end > total:
            raise ValueError("GLB chunk exceeds declared file length")
        chunk = raw[start:end]
        if chunk_type == b"JSON":
            gltf = json.loads(chunk.decode("utf-8").rstrip(" \t\r\n\x00"))
        elif chunk_type == b"BIN\x00":
            binary = chunk
        pos = end
    if gltf is None:
        raise ValueError("GLB has no JSON chunk")
    return gltf, binary


def glb_expected_positions(path):
    """Return (positions_by_source_key, glb_mesh_names, mesh_node_count).

    Only source-tagged meshes can be verified. Multiple primitives carrying the
    same source key are concatenated in source order. Sparse/non-float POSITION
    accessors are rejected rather than guessed.
    """
    gltf, binary = read_glb(path)
    expected = {}
    mesh_names = set()
    mesh_node_count = 0
    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        mesh_node_count += 1
        mesh = gltf.get("meshes", [])[int(node["mesh"])]
        mesh_names.add(str(mesh.get("name", node.get("name", ""))))
        extras = node.get("extras") or {}
        if "source_pak" not in extras or "source_submesh" not in extras:
            continue
        key = (str(extras["source_pak"]), int(extras["source_submesh"]))
        pieces = []
        for primitive in mesh.get("primitives", []):
            attr = primitive.get("attributes", {})
            if "POSITION" not in attr:
                continue
            accessor = gltf["accessors"][int(attr["POSITION"])]
            if accessor.get("type") != "VEC3" or int(accessor.get("componentType", 0)) != 5126:
                raise ValueError(f"unsupported POSITION accessor for {key}: {accessor}")
            if "sparse" in accessor:
                raise ValueError(f"sparse POSITION accessor is unsupported for {key}")
            view = gltf["bufferViews"][int(accessor["bufferView"])]
            if int(view.get("buffer", 0)) != 0:
                raise ValueError(f"POSITION accessor references non-zero buffer for {key}")
            count = int(accessor["count"])
            stride = int(view.get("byteStride", 12))
            offset = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
            if stride < 12 or offset < 0 or offset + max(0, count - 1) * stride + 12 > len(binary):
                raise ValueError(f"POSITION accessor exceeds BIN chunk for {key}")
            pos = np.ndarray((count, 3), dtype="<f4", buffer=binary,
                             offset=offset, strides=(stride, 4)).copy()
            # 2026-10-27: the converter can emit vertices no triangle uses (the
            # head LOD0 carries 284+308 of them). Blender drops loose vertices on
            # import, so compare only the referenced set — otherwise a perfectly
            # correct import is reported as a vertex-count mismatch.
            if "indices" in primitive:
                ia = gltf["accessors"][int(primitive["indices"])]
                iview = gltf["bufferViews"][int(ia["bufferView"])]
                dtype = {5121: "<u1", 5123: "<u2", 5125: "<u4"}.get(int(ia.get("componentType", 5123)))
                if dtype is not None:
                    ioffset = int(iview.get("byteOffset", 0)) + int(ia.get("byteOffset", 0))
                    icount = int(ia["count"])
                    if ioffset >= 0 and ioffset + icount * np.dtype(dtype).itemsize <= len(binary):
                        used = np.unique(np.frombuffer(binary, dtype=dtype, count=icount, offset=ioffset))
                        if len(used) < count:
                            pos = pos[used]
            # Same conversion used by the ASTRA reference import helper.
            converted = pos[:, [0, 2, 1]].copy()
            converted[:, 1] *= -1.0
            pieces.append(converted)
        if pieces:
            value = np.concatenate(pieces, axis=0) if len(pieces) > 1 else pieces[0]
            if key in expected:
                expected[key] = np.concatenate((expected[key], value), axis=0)
            else:
                expected[key] = value
    return expected, mesh_names, mesh_node_count


def validate_imported_objects(source_path, objects, *, tolerance=5e-5):
    """Compare imported Blender mesh vertices with original GLB POSITION arrays.

    Must run inside Blender after an import. Armature deformation is evaluated via
    the depsgraph; the importer should use guess_original_bind_pose=True so a model
    is compared in the neutral/original bind pose. The result is evidence, not a
    claim about animation or in-game cloth simulation.
    """
    source_path = Path(source_path)
    expected, mesh_names, mesh_node_count = glb_expected_positions(source_path)
    imported_meshes = [obj for obj in objects if getattr(obj, "type", None) == "MESH"]
    if mesh_node_count == 0:
        return {
            "source": source_path.name, "status": "SKIPPED_NO_GEOMETRY",
            "geometry_position_ok": True, "mesh_node_count": 0,
            "checks": [], "max_neutral_error": 0.0,
            "reason": "GLB contains no mesh nodes (for example, a skeleton-only sidecar).",
        }
    if not expected:
        return {
            "source": source_path.name, "status": "UNVERIFIABLE",
            "geometry_position_ok": False, "mesh_node_count": mesh_node_count,
            "checks": [], "max_neutral_error": None,
            "reason": "mesh nodes lack source_pak/source_submesh extras; no position provenance to compare.",
        }

    bpy = __import__("bpy")
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    actual_by_key = {}
    unkeyed = []
    for obj in imported_meshes:
        source_pak = obj.get("source_pak")
        source_submesh = obj.get("source_submesh")
        if source_pak is None or source_submesh is None:
            # Ignore only the known Blender 5.x add-on residue removed by callers;
            # any other unkeyed imported mesh invalidates a provenance-complete check.
            unkeyed.append(obj.name)
            continue
        key = (str(source_pak), int(source_submesh))
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            actual = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
            mesh.vertices.foreach_get("co", actual)
            actual = actual.reshape(-1, 3)
            matrix = np.asarray(evaluated.matrix_world, dtype=np.float64)
            actual = actual @ matrix[:3, :3].T + matrix[:3, 3]
        finally:
            evaluated.to_mesh_clear()
        actual_by_key.setdefault(key, []).append((obj.name, actual))

    checks = []
    for key, target in expected.items():
        rows = actual_by_key.get(key, [])
        if not rows:
            checks.append({"source_pak": key[0], "source_submesh": key[1],
                           "passed": False, "reason": "expected mesh not imported",
                           "expected_vertices": int(len(target)), "actual_vertices": 0,
                           "max_neutral_error": None})
            continue
        actual = np.concatenate([row[1] for row in sorted(rows, key=lambda row: row[0])], axis=0)
        if actual.shape != target.shape:
            checks.append({"source_pak": key[0], "source_submesh": key[1],
                           "passed": False, "reason": "vertex count mismatch",
                           "expected_vertices": int(len(target)), "actual_vertices": int(len(actual)),
                           "max_neutral_error": None})
            continue
        if not np.isfinite(actual).all():
            err = None
            passed = False
            reason = "imported vertices contain NaN/Inf"
        else:
            per_vertex = np.linalg.norm(actual - target.astype(np.float64), axis=1)
            err = float(per_vertex.max()) if len(per_vertex) else 0.0
            passed = err <= float(tolerance)
            reason = "" if passed else f"max neutral-position error exceeds tolerance {tolerance:g}"
        checks.append({"source_pak": key[0], "source_submesh": key[1],
                       "passed": bool(passed), "reason": reason,
                       "expected_vertices": int(len(target)), "actual_vertices": int(len(actual)),
                       "max_neutral_error": err})

    expected_keys = set(expected)
    unexpected = sorted(f"{key[0]}#{key[1]}" for key in actual_by_key if key not in expected_keys)
    max_errors = [c["max_neutral_error"] for c in checks if c.get("max_neutral_error") is not None]
    passed = (len(checks) == len(expected) and all(c["passed"] for c in checks)
              and not unexpected and not unkeyed)
    return {
        "source": source_path.name, "status": "PASS" if passed else "FAILED",
        "geometry_position_ok": bool(passed), "mesh_node_count": mesh_node_count,
        "expected_meshes": len(expected), "imported_keyed_meshes": len(actual_by_key),
        "unkeyed_mesh_objects": unkeyed, "unexpected_mesh_keys": unexpected,
        "tolerance": float(tolerance), "max_neutral_error": max(max_errors) if max_errors else None,
        "checks": checks,
        "reason": "" if passed else "One or more original mesh positions/provenance checks failed; see checks.",
    }
