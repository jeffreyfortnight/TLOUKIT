"""Is the exported skin self-consistent?

For every joint: world_matrix(joint) @ inverseBindMatrix(joint) must be identity.
That is the glTF contract — if it holds, the file is correct and any "mush" is a
DCC-side display/import issue; if it fails, the converter built a wrong hierarchy.

Also reports per-bone rest positions so face/hair groups can be compared with the
body: a collapsed group shows up as a tiny bounding box.

Usage: python tools/check_skin_bind.py <file.glb> [--group face]
"""
import argparse
import json
import pathlib
import struct
import sys

import numpy as np


def read_glb(path):
    raw = pathlib.Path(path).read_bytes()
    magic, _v, _l = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF":
        raise ValueError("not a GLB")
    off, doc, binchunk = 12, None, b""
    while off < len(raw):
        clen, ctype = struct.unpack_from("<II", raw, off)
        chunk = raw[off + 8: off + 8 + clen]
        if ctype == 0x4E4F534A:
            doc = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            binchunk = chunk
        off += 8 + clen
    return doc, binchunk


def accessor(g, blob, index):
    acc = g["accessors"][index]
    bv = g["bufferViews"][acc["bufferView"]]
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
    dtype = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "<u1"}[acc["componentType"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"] * ncomp
    arr = np.frombuffer(blob, dtype=dtype, count=count, offset=start).copy()
    return arr.reshape(acc["count"], ncomp) if ncomp > 1 else arr


def trs_matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
    m = np.eye(4)
    t = node.get("translation") or [0, 0, 0]
    r = node.get("rotation") or [0, 0, 0, 1]
    s = node.get("scale") or [1, 1, 1]
    x, y, z, w = r
    rot = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    m[:3, :3] = rot @ np.diag(s)
    m[:3, 3] = t
    return m


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("glb")
    ap.add_argument("--group", default="", help="substring filter for bone names")
    ap.add_argument("--top", type=int, default=8, help="worst bones to print")
    a = ap.parse_args(argv)

    g, blob = read_glb(a.glb)
    parent = {}
    for i, node in enumerate(g.get("nodes") or []):
        for c in node.get("children") or []:
            parent[c] = i

    def world(i):
        m = trs_matrix(g["nodes"][i])
        while i in parent:
            i = parent[i]
            m = trs_matrix(g["nodes"][i]) @ m
        return m

    print(f"{pathlib.Path(a.glb).name}: {len(g.get('nodes') or [])} nodes, "
          f"{len(g.get('skins') or [])} skin(s)")
    worst_all = []
    for skin in g.get("skins") or []:
        joints = skin["joints"]
        ibm = accessor(g, blob, skin["inverseBindMatrices"]).reshape(-1, 4, 4)
        ibm = np.transpose(ibm, (0, 2, 1))  # glTF stores column-major
        errs, pos = [], []
        for k, j in enumerate(joints):
            w = world(j)
            err = float(np.max(np.abs(w @ ibm[k] - np.eye(4))))
            errs.append(err)
            pos.append(w[:3, 3])
            worst_all.append((err, g["nodes"][j].get("name") or str(j)))
        errs = np.array(errs)
        pos = np.array(pos)
        print(f"  skin '{skin.get('name')}': {len(joints)} joints | "
              f"bind error max {errs.max():.2e}, median {np.median(errs):.2e}, "
              f">1e-4: {(errs > 1e-4).sum()}")
        print(f"  rest bbox {np.round(pos.min(0), 3)} .. {np.round(pos.max(0), 3)}")
        if a.group:
            idx = [k for k, j in enumerate(joints)
                   if a.group.lower() in (g["nodes"][j].get("name") or "").lower()]
            if idx:
                p = pos[idx]
                print(f"  group '{a.group}': {len(idx)} bones, bbox "
                      f"{np.round(p.min(0), 3)} .. {np.round(p.max(0), 3)}")
                print("    sample:", [g["nodes"][joints[k]].get("name") for k in idx[:5]])

    worst_all.sort(reverse=True)
    print("  worst bind errors:")
    for err, name in worst_all[:a.top]:
        print(f"    {err:.2e}  {name}")
    return 0 if (not worst_all or worst_all[0][0] < 1e-4) else 1


if __name__ == "__main__":
    sys.exit(main())
