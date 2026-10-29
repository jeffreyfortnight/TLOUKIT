"""Reproducible evidence probe for TASK_AGENT2 (no Noesis/Blender required).

Run from the unpacked task root:
    python src/tools/agent2_position_diagnostics.py --output AGENT2_EXPERIMENTS.json
The supplied 115 MB jacket PAK is extracted to a temporary directory and removed
when the script exits. No game files or the user's original ASTRA tree are edited.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC / "app"))

from vendor.astra_convert import Pak, export, load_sources, normals  # noqa: E402
from vendor.dsar_low import extract_single  # noqa: E402


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bbox(positions: np.ndarray) -> np.ndarray:
    return np.stack((positions[:, :3].min(axis=0), positions[:, :3].max(axis=0)))


def _mesh_descriptors(pak: Pak):
    for item in pak.items:
        if item["type"] != "GEOMETRY_1":
            continue
        geom = item["offset"] + 48
        count = pak.unpack("I", geom + 8)[0]
        start = pak.ptr(geom + 40)
        for index in range(count):
            addr = start + 192 * index
            name = pak.string(pak.ptr(addr + 32)).split("|")[-1]
            nv, ni, ns, nd, nb, flags = pak.unpack("6I", addr + 136)
            streams = pak.ptr(addr + 48)
            stored_bbox = np.array(pak.unpack("8f", addr)).reshape(2, 4)[:, :3]
            yield {"name": name, "addr": addr, "index": index, "nv": nv,
                   "ni": ni, "ns": ns, "streams": streams,
                   "stored_bbox": stored_bbox}


def _stream_for_type(pak: Pak, descriptor, typ: int):
    for j in range(descriptor["ns"]):
        stream_desc = descriptor["streams"] + 64 * j
        if pak.unpack("B", stream_desc + 20)[0] == typ:
            off = pak.ptr(stream_desc)
            n, bits, size = pak.unpack("3I", stream_desc + 8)
            raw = pak.d[off:off + size]
            scale = np.array(pak.unpack("4f", stream_desc + 32))
            bias = np.array(pak.unpack("4f", stream_desc + 48))
            meta = pak.unpack("8B", stream_desc + 20)
            return {"desc": stream_desc, "n": n, "bits": bits, "size": size,
                    "raw": raw, "scale": scale, "bias": bias, "meta": meta,
                    "j": j}
    return None


def _normal_candidates(raw: bytes):
    b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 4)
    unorm = b.astype(np.float64) / 255.0
    snorm = np.clip(b.view(np.int8).astype(np.float64) / 127.0, -1.0, 1.0)

    def oct_decode(a, c):
        x = 2.0 * np.asarray(a, dtype=np.float64) - 1.0
        y = 2.0 * np.asarray(c, dtype=np.float64) - 1.0
        z = 1.0 - np.abs(x) - np.abs(y)
        mask = z < 0
        ox, oy = x.copy(), y.copy()
        x[mask] = (1.0 - np.abs(oy[mask])) * np.sign(ox[mask])
        y[mask] = (1.0 - np.abs(ox[mask])) * np.sign(oy[mask])
        result = np.stack((x, y, z), axis=1)
        result /= np.maximum(np.linalg.norm(result, axis=1, keepdims=True), 1e-15)
        return result

    q = np.frombuffer(raw, dtype="<u4").astype(np.uint32)
    comp_unsigned = np.stack([((q >> s) & 1023).astype(np.float64) / 1023.0 * 2.0 - 1.0
                              for s in (0, 10, 20)], axis=1)
    def signed10(value):
        v = (value & 1023).astype(np.int32)
        v[v & 512 != 0] -= 1024
        return np.clip(v.astype(np.float64) / 511.0, -1.0, 1.0)
    comp_signed = np.stack([signed10((q >> s) & 1023) for s in (0, 10, 20)], axis=1)
    return {
        "unorm8_xyz_remap": unorm[:, :3] * 2.0 - 1.0,
        "snorm8_xyz": snorm[:, :3],
        "oct_unorm_bytes_01": oct_decode(unorm[:, 0], unorm[:, 1]),
        "oct_unorm_bytes_12": oct_decode(unorm[:, 1], unorm[:, 2]),
        "oct_unorm_bytes_02": oct_decode(unorm[:, 0], unorm[:, 2]),
        "packed_unorm_10_10_10": comp_unsigned,
        "packed_snorm_10_10_10": comp_signed,
    }


def _normal_metrics(candidate: np.ndarray, reference: np.ndarray):
    candidate = np.asarray(candidate, dtype=np.float64)
    reference = np.asarray(reference, dtype=np.float64)
    cn = np.linalg.norm(candidate, axis=1)
    rn = np.linalg.norm(reference, axis=1)
    ok = ((cn > 1e-8) & (rn > 1e-8) & np.isfinite(candidate).all(axis=1)
          & np.isfinite(reference).all(axis=1))
    if not np.any(ok):
        return {"n": 0, "median_deg": None, "p95_deg": None,
                "median_abs_deg": None, "p95_abs_deg": None}
    c = candidate[ok] / cn[ok, None]
    r = reference[ok] / rn[ok, None]
    dots = np.clip(np.sum(c * r, axis=1), -1.0, 1.0)
    angle = np.degrees(np.arccos(dots))
    abs_angle = np.degrees(np.arccos(np.clip(np.abs(dots), -1.0, 1.0)))
    return {"n": int(ok.sum()), "median_deg": round(float(np.median(angle)), 3),
            "p95_deg": round(float(np.percentile(angle, 95)), 3),
            "median_abs_deg": round(float(np.median(abs_angle)), 3),
            "p95_abs_deg": round(float(np.percentile(abs_angle, 95)), 3)}


def _boundary_stats(positions: np.ndarray, triangles: np.ndarray):
    tris = triangles.astype(np.int64, copy=False)
    edges = np.concatenate((tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]), axis=0)
    edges.sort(axis=1)
    unique, counts = np.unique(edges, axis=0, return_counts=True)
    boundary = unique[counts == 1]
    degree = {}
    for a, b in boundary:
        degree.setdefault(int(a), set()).add(int(b))
        degree.setdefault(int(b), set()).add(int(a))
    seen = set()
    components = []
    for vertex in degree:
        if vertex in seen:
            continue
        todo = [vertex]
        seen.add(vertex)
        vertices = []
        while todo:
            current = todo.pop()
            vertices.append(current)
            for neighbor in degree[current]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    todo.append(neighbor)
        xyz = positions[vertices]
        edge_count = sum(len(degree[v]) for v in vertices) // 2
        components.append({"vertices": len(vertices), "edges": edge_count,
                           "bbox_min": xyz.min(axis=0).round(6).tolist(),
                           "bbox_max": xyz.max(axis=0).round(6).tolist()})
    components.sort(key=lambda row: row["edges"], reverse=True)
    return {"boundary_edges": int(len(boundary)),
            "boundary_vertices": int(len(degree)),
            "connected_components": len(components),
            "largest_components": components[:6]}


def _find_mesh(decoded, predicate):
    for mesh in decoded:
        if predicate(mesh["name"]):
            return mesh
    return None


def _normal_diagnostic_for(pak: Pak, decoded_meshes, name: str):
    mesh = _find_mesh(decoded_meshes, lambda n: n == name)
    desc = next((d for d in _mesh_descriptors(pak) if d["name"] == name), None)
    if mesh is None or desc is None:
        return {"name": name, "available": False}
    stream = _stream_for_type(pak, desc, 130)
    if stream is None:
        return {"name": name, "available": False, "reason": "no type=130 stream"}
    raw = stream["raw"]
    if len(raw) != len(mesh["positions"]) * 4:
        return {"name": name, "available": False,
                "reason": f"type=130 bytes {len(raw)} != 4*vertices {len(mesh['positions'])*4}"}
    ref = normals(mesh["positions"], mesh["triangles"])
    results = {key: _normal_metrics(candidate, ref)
               for key, candidate in _normal_candidates(raw).items()}
    best = min(results, key=lambda key: results[key]["p95_abs_deg"]
               if results[key]["p95_abs_deg"] is not None else float("inf"))
    return {"name": name, "available": True, "vertices": len(mesh["positions"]),
            "triangles": len(mesh["triangles"]), "type130_format": stream["meta"][3],
            "type130_bits": stream["bits"], "best_candidate": best,
            "candidate_metrics": results}


def _quant_and_topology(pak: Pak, mesh_name: str, decoded_meshes):
    mesh = _find_mesh(decoded_meshes, lambda n: n == mesh_name)
    desc = next((d for d in _mesh_descriptors(pak) if d["name"] == mesh_name), None)
    if mesh is None or desc is None:
        return {"available": False, "name": mesh_name}
    pos_stream = _stream_for_type(pak, desc, 64)
    if pos_stream is None:
        return {"available": False, "name": mesh_name, "reason": "no type=64 stream"}
    scale = pos_stream["scale"][:3]
    bias = pos_stream["bias"][:3]
    positions = mesh["positions"]
    triangles = mesh["triangles"].astype(np.int64, copy=False)
    q = (positions - bias) / scale
    residual = np.abs(q - np.rint(q))
    edge_pairs = np.concatenate((triangles[:, [0, 1]], triangles[:, [1, 2]],
                                 triangles[:, [2, 0]]), axis=0)
    triangle_edge_lengths = np.linalg.norm(positions[edge_pairs[:, 0]] - positions[edge_pairs[:, 1]], axis=1)
    sorted_edges = edge_pairs.copy()
    sorted_edges.sort(axis=1)
    unique_edges, edge_incidence = np.unique(sorted_edges, axis=0, return_counts=True)
    unique_edge_lengths = np.linalg.norm(positions[unique_edges[:, 0]] - positions[unique_edges[:, 1]], axis=1)
    boundary_vertices = np.unique(unique_edges[edge_incidence == 1])
    boundary_grid_residual = residual[boundary_vertices]
    p0, p1, p2 = positions[triangles[:, 0]], positions[triangles[:, 1]], positions[triangles[:, 2]]
    twice_area = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    alternate, _ = pak.stream(pos_stream["desc"], component_bit_order="msb")
    default_aabb_error = float(np.max(np.abs(_bbox(positions) - desc["stored_bbox"])))
    alternate_aabb_error = float(np.max(np.abs(_bbox(alternate) - desc["stored_bbox"])))
    return {"available": True, "name": mesh_name,
            "vertices": len(positions), "triangles": len(triangles),
            "position_stream_bits": pos_stream["bits"], "position_stream_size_bytes": pos_stream["size"],
            "position_stream_widths": pos_stream["meta"][4:],
            "bbox_min": positions.min(0).round(8).tolist(),
            "bbox_max": positions.max(0).round(8).tolist(),
            "stored_aabb_error_m": round(default_aabb_error, 9),
            "alternate_msb_aabb_error_m_if_interpreted": round(alternate_aabb_error, 9),
            "scale": scale.tolist(), "bias": bias.tolist(),
            "grid_residual_abs_median": np.median(residual, axis=0).tolist(),
            "grid_residual_abs_p95": np.percentile(residual, 95, axis=0).tolist(),
            "grid_residual_abs_max": residual.max(axis=0).tolist(),
            "degenerate_triangles_area_le_2e_12": int(np.count_nonzero(twice_area <= 2e-12)),
            "triangle_edge_incidence_median_p95_p99_max_m": [round(float(np.percentile(triangle_edge_lengths, qv)), 9)
                                                            for qv in (50, 95, 99, 100)],
            "unique_edge_median_p95_p99_max_m": [round(float(np.percentile(unique_edge_lengths, qv)), 9)
                                                 for qv in (50, 95, 99, 100)],
            "boundary_grid_residual_abs_median_p95_max": {
                "median": np.median(boundary_grid_residual, axis=0).tolist(),
                "p95": np.percentile(boundary_grid_residual, 95, axis=0).tolist(),
                "max": boundary_grid_residual.max(axis=0).tolist()},
            "topology": _boundary_stats(positions, triangles)}


def _bit_order_diagnostic(pak: Pak):
    rows = []
    for d in _mesh_descriptors(pak):
        stream = _stream_for_type(pak, d, 64)
        if not stream or stream["bits"] != 47:
            continue
        default, meta = pak.stream(stream["desc"])
        alternate, _ = pak.stream(stream["desc"], component_bit_order="msb")
        default_error = float(np.max(np.abs(_bbox(default) - d["stored_bbox"])))
        alternate_error = float(np.max(np.abs(_bbox(alternate) - d["stored_bbox"])))
        _desc, _chosen, _meta, chosen_order = pak._position_stream_for_aabb(
            d["streams"], d["ns"], d["stored_bbox"])
        rows.append({"name": d["name"], "vertices_in_stream": stream["n"],
                     "descriptor_nv": d["nv"], "descriptor_ni": d["ni"],
                     "default_lsb_aabb_error_m": round(default_error, 9),
                     "alternate_msb_aabb_error_m": round(alternate_error, 9),
                     "selected_order": chosen_order})
    corrected = [r for r in rows if r["selected_order"] == "msb"]
    return {"streams_47bit": len(rows), "selected_alternate_count": len(corrected),
            "alternate_streams": corrected, "all_streams": rows}


def _glb_chunks(path: Path):
    raw = path.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError(f"not a GLB: {path}")
    json_len, json_kind = struct.unpack_from("<I4s", raw, 12)
    chunks = [(json_kind, raw[20:20 + json_len])]
    offset = 20 + json_len
    while offset + 8 <= len(raw):
        length, kind = struct.unpack_from("<I4s", raw, offset)
        chunks.append((kind, raw[offset + 8:offset + 8 + length]))
        offset += 8 + length
    return raw, chunks


def _normalise_matrices(value):
    """Replace only matrix arrays for separating geometry payload from float roundoff."""
    if isinstance(value, dict):
        return {key: ("<matrix-values>" if key == "matrix" else _normalise_matrices(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [_normalise_matrices(item) for item in value]
    return value


def _reference_parity(output: Path):
    reference_dir = ROOT / "astra_reference" / "ASTRA_Blender_GLB"
    sha_file = ROOT / "astra_reference" / "REFERENCE_SHA256.txt"
    results = []
    for line in sha_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected_sha, rel = line.split(None, 1)
        rel = rel.strip()
        ref_path = reference_dir / rel
        got_path = output / rel
        _ref_raw, ref_chunks = _glb_chunks(ref_path)
        _got_raw, got_chunks = _glb_chunks(got_path)
        ref_bin = [(data, len(data)) for kind, data in ref_chunks if kind == b"BIN\0"]
        got_bin = [(data, len(data)) for kind, data in got_chunks if kind == b"BIN\0"]
        ref_json = json.loads(next(data for kind, data in ref_chunks if kind == b"JSON").decode("utf-8"))
        got_json = json.loads(next(data for kind, data in got_chunks if kind == b"JSON").decode("utf-8"))
        bin_equal = len(ref_bin) == len(got_bin) and all(a == b for (a, _), (b, _) in zip(ref_bin, got_bin))
        json_equal_ignoring_matrices = _normalise_matrices(ref_json) == _normalise_matrices(got_json)
        results.append({"path": rel, "exact_glb_sha256": _sha256(got_path) == expected_sha,
                        "reference_sha256": expected_sha, "actual_sha256": _sha256(got_path),
                        "identical_bin_chunks": bin_equal,
                        "json_equal_ignoring_matrices": json_equal_ignoring_matrices})
    return {"reference_files": len(results),
            "exact_glb_sha256_matches": sum(r["exact_glb_sha256"] for r in results),
            "identical_bin_payloads": sum(r["identical_bin_chunks"] for r in results),
            "json_equal_ignoring_matrices": sum(r["json_equal_ignoring_matrices"] for r in results),
            "mismatches": [r for r in results if not r["exact_glb_sha256"] or
                           not r["identical_bin_chunks"] or not r["json_equal_ignoring_matrices"]]}


def run(output_path: Path, do_full_export: bool = True):
    result = {"task": "TASK_AGENT2", "root": str(ROOT), "findings": {}}
    ellie_path = ROOT / "data" / "vanilla_stage" / "ellie-body.pak"
    joel_path = ROOT / "astra_reference" / "ASTRA_source" / "actor97" / "joel-body.pak"
    ellie = Pak(ellie_path)
    joel = Pak(joel_path)
    ellie_decoded = ellie.meshes()
    joel_decoded = joel.meshes()
    shirt_names = [m["name"] for m in ellie_decoded if "innershirt_tuck_lod0" in m["name"]]
    joel_shirt_names = [m["name"] for m in joel_decoded if "default_shirt_lod0" in m["name"]]
    result["findings"]["ellie_26bit_shirt"] = _quant_and_topology(
        ellie, shirt_names[0], ellie_decoded) if shirt_names else {"available": False}
    result["findings"]["normal_tests"] = {
        "ellie_26bit_shirt_partitions": [_normal_diagnostic_for(ellie, ellie_decoded, n)
                                         for n in shirt_names],
        "joel_48bit_shirt_partitions": [_normal_diagnostic_for(joel, joel_decoded, n)
                                        for n in joel_shirt_names],
    }
    mod_archive = ROOT / "data" / "mod" / "ellie_nude_vanilla.psarc"
    with tempfile.TemporaryDirectory(prefix="tloukit-agent2-") as td:
        pth = Path(td) / "ellie-intergalactic-jacket.pak"
        with contextlib.redirect_stdout(io.StringIO()):
            extract_single(mod_archive, "actor97/ellie-intergalactic-jacket.pak", pth)
        mod = Pak(pth)
        result["findings"]["hybrid_47bit_decoding"] = _bit_order_diagnostic(mod)
        mod_decoded = mod.meshes()
        hybrid_names = [m["name"] for m in mod_decoded if m["name"].startswith("hybrid_")]
        result["findings"]["normal_tests"]["decodable_hybrid_meshes"] = [
            _normal_diagnostic_for(mod, mod_decoded, n) for n in hybrid_names
            if "top_p0" in n or "shorts_p1" in n or "hardware_p1" in n][:10]
        result["findings"]["hybrid_export_status"] = {
            "decoded_mesh_count": len(mod_decoded),
            "partial_skip_count": len(mod.partial_skips),
            "hybrid_skips": [dict(name=n, reason=r) for n, r in mod.partial_skips if n.startswith("hybrid_")],
        }
    result["findings"]["type130_source_note"] = (
        "The included community fmt_nd_pak_ref.py binds type=2 as normals and type=3 as tangents; "
        "type=130 is not bound as a normal stream. Candidate encodings are therefore experimental, not a verified format."
    )
    if do_full_export:
        source = ROOT / "astra_reference" / "ASTRA_source" / "actor97"
        with tempfile.TemporaryDirectory(prefix="tloukit-joel-parity-") as td:
            out = Path(td)
            assets, skeletons = load_sources(source)
            export(assets, skeletons, out)
            result["findings"]["joel_glb_parity"] = _reference_parity(out)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {output_path}")
    print(json.dumps({
        "shirt_bbox_error_m": result["findings"]["ellie_26bit_shirt"].get("stored_aabb_error_m"),
        "shirt_boundary_edges": result["findings"]["ellie_26bit_shirt"].get("topology", {}).get("boundary_edges"),
        "47bit_alternate_selected": result["findings"]["hybrid_47bit_decoding"].get("selected_alternate_count"),
        "hybrid_decoded_meshes": result["findings"]["hybrid_export_status"]["decoded_mesh_count"],
        "hybrid_skips": result["findings"]["hybrid_export_status"]["partial_skip_count"],
        "joel_ref_files": result["findings"].get("joel_glb_parity", {}).get("reference_files"),
        "joel_exact_sha": result["findings"].get("joel_glb_parity", {}).get("exact_glb_sha256_matches"),
        "joel_identical_bin_payloads": result["findings"].get("joel_glb_parity", {}).get("identical_bin_payloads"),
        "joel_json_equal_ignoring_matrices": result["findings"].get("joel_glb_parity", {}).get("json_equal_ignoring_matrices"),
    }, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "AGENT2_EXPERIMENTS.json")
    parser.add_argument("--skip-full-export", action="store_true")
    args = parser.parse_args()
    run(args.output, do_full_export=not args.skip_full_export)
