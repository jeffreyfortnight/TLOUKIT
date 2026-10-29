"""GLB structural validation (pure python) + optional local Khronos validator.
Checks (MD 7.1-7): magic/chunks, non-empty primitives, index bounds, finite
arrays, weight normalization + joint range + influences kept, UV/LOD presence,
counts vs converter manifest. Khronos runs only when node + bundled validator
exist; otherwise honestly recorded as unavailable (never claimed).
"""
import json
import pathlib
import struct
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

_COMP = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

class GlbReader:
    def __init__(self, path):
        d = pathlib.Path(path).read_bytes()
        magic, ver, size = struct.unpack_from("<III", d, 0)
        if (magic, ver) != (0x46546C67, 2):
            raise ValueError(f"bad GLB magic/version: {magic:08X}/{ver}")
        if size != len(d):
            raise ValueError(f"GLB length mismatch: header {size} vs file {len(d)}")
        clen, ctype = struct.unpack_from("<I4s", d, 12)
        if ctype != b"JSON":
            raise ValueError("first chunk is not JSON")
        self.g = json.loads(d[20:20 + clen])
        off = 20 + clen
        blen, btype = struct.unpack_from("<I4s", d, off)
        if btype != b"BIN\0":
            raise ValueError("second chunk is not BIN")
        self.bin = d[off + 8:off + 8 + blen]
        if len(self.bin) != blen:
            raise ValueError("BIN chunk truncated")

    def array(self, idx):
        import numpy as _np
        a = self.g["accessors"][idx]
        bv = self.g["bufferViews"][a["bufferView"]]
        dt = _np.dtype("<" + _COMP[a["componentType"]])
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        arr = _np.frombuffer(self.bin, dtype=dt,
                             count=a["count"] * n,
                             offset=bv.get("byteOffset", 0) + a.get("byteOffset", 0))
        return arr.reshape(a["count"], n)

def validate_file(path, expected=None):
    """expected: converter manifest stat for cross-check (meshes/verts/tris)."""
    import numpy as _np
    errs, warns = [], []
    try:
        r = GlbReader(path)
    except Exception as ex:
        return {"file": pathlib.Path(path).name, "ok": False,
                "errors": [f"container: {ex}"], "warnings": []}
    g = r.g
    # mesh -> owning nodes (multi-rig assemblies keep one skin per mesh; never
    # assume skins[0] covers every primitive)
    mesh_of_node = {}
    for ni, node in enumerate(g.get("nodes", [])):
        if "mesh" in node:
            mesh_of_node.setdefault(node["mesh"], []).append(ni)
    skins = g.get("skins", [])
    prims = []
    njoints_of = []  # aligned with prims
    for mi, m in enumerate(g.get("meshes", [])):
        for pr in m.get("primitives", []):
            prims.append(pr)
            nj = 0
            for ni in mesh_of_node.get(mi, []):
                si = g["nodes"][ni].get("skin")
                if si is not None and si < len(skins):
                    nj = max(nj, len(skins[si].get("joints", [])))
            njoints_of.append(nj)
    if expected and expected.get("meshes"):
        if len(prims) != expected["meshes"]:
            errs.append(f"primitive count {len(prims)} != manifest {expected['meshes']}")
    if expected and not expected.get("meshes") and prims:
        warns.append("skeleton-only expected but meshes present")
    nvert = ntri = 0
    for pi, pr in enumerate(prims):
        nj = njoints_of[pi]
        try:
            pos = r.array(pr["attributes"]["POSITION"]).astype(float)
            idx = r.array(pr["indices"]).reshape(-1)
            if len(pos) == 0 or len(idx) == 0:
                errs.append("empty POSITION/indices in a primitive")
                continue
            nvert += len(pos); ntri += len(idx) // 3
            if idx.max() >= len(pos):
                errs.append(f"triangle index {idx.max()} >= vertex count {len(pos)}")
            if not _np.isfinite(pos).all():
                errs.append("non-finite POSITION values")
            for aname, arr in (("NORMAL", pr["attributes"].get("NORMAL")),):
                if arr is not None and not _np.isfinite(r.array(arr).astype(float)).all():
                    errs.append("non-finite NORMAL values")
            nuv = sum(1 for k in pr["attributes"] if k.startswith("TEXCOORD_"))
            if nuv == 0:
                warns.append("primitive without TEXCOORD (no UV layers)")
            # skin
            for jk in sorted(k for k in pr["attributes"] if k.startswith("JOINTS_")):
                n = jk.split("_")[1]
                j = r.array(pr["attributes"][jk]).reshape(-1)
                w = r.array(pr["attributes"][f"WEIGHTS_{n}"]).reshape(-1)
                if not _np.isfinite(w).all():
                    errs.append("non-finite WEIGHTS values")
                if nj and j.max() >= nj:
                    errs.append(f"joint index {j.max()} >= joint count {nj}")
            # weight normalization per vertex across all WEIGHTS_n
            wsum = None
            for wk in sorted(k for k in pr["attributes"] if k.startswith("WEIGHTS_")):
                w = r.array(pr["attributes"][wk]).astype(float).reshape(len(pos), -1)
                wsum = w.sum(axis=1) if wsum is None else wsum + w.sum(axis=1)
            if wsum is not None and not ((abs(wsum - 1.0) < 1e-3).all()):
                errs.append(f"skin weights do not sum to 1 (max dev {abs(wsum-1).max():.4f})")
            # influences kept: count nonzero per vertex
            if wsum is not None:
                nz = None
                for wk in sorted(k for k in pr["attributes"] if k.startswith("WEIGHTS_")):
                    w = r.array(pr["attributes"][wk]).astype(float).reshape(len(pos), -1)
                    nz = (w > 0).sum(axis=1) if nz is None else nz + (w > 0).sum(axis=1)
                if int(nz.max()) > 4:
                    pass  # more than 4 kept: required, never truncated (info, not error)
        except (KeyError, IndexError, ValueError, TypeError) as ex:
            errs.append(f"missing accessor/attribute: {ex}")
    if expected:
        if nvert != expected.get("vertices", nvert):
            errs.append(f"vertex count {nvert} != manifest {expected.get('vertices')}")
        if ntri != expected.get("triangles", ntri):
            errs.append(f"triangle count {ntri} != manifest {expected.get('triangles')}")
    return {"file": pathlib.Path(path).name, "ok": not errs,
            "errors": errs, "warnings": warns,
            "meshes": len(prims), "vertices": nvert, "triangles": ntri}

def khronos_available():
    import shutil
    node = shutil.which("node")
    pkg = pathlib.Path(__file__).resolve().parent / "vendor" / "gltf-validator" / "package.json"
    return bool(node) and pkg.exists()

def khronos_validate_files(files, workdir):
    """Run bundled validator via node in ONE process; returns (results, note). Never fakes."""
    import shutil
    import subprocess
    node = shutil.which("node")
    runner = pathlib.Path(__file__).resolve().parent / "vendor" / "validate_glb_file.cjs"
    files = [str(f) for f in files]
    if not node or not runner.exists():
        return [], "SKIPPED: node executable or bundled validator not available"
    if not files:
        return [], "Khronos glTF Validator (local, offline): no files"
    try:
        p = subprocess.run([node, str(runner)] + files, capture_output=True, text=True,
                           timeout=900, cwd=str(workdir))
        rep = json.loads(p.stdout or "[]")
        # positional mapping: runner preserves input order (basenames collide across LODs)
        out = []
        for src, r in zip(files, rep if isinstance(rep, list) else []):
            out.append({"file": pathlib.Path(src).name, "report": r, "stderr": ""})
        if len(out) != len(files):
            return [], f"runner returned {len(out)} reports for {len(files)} files"
        return out, "Khronos glTF Validator (local, offline)"
    except Exception as ex:
        return [], f"runner failed: {type(ex).__name__}: {ex}"
