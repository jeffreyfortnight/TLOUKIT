"""Put the owner's Jordan mesh in place of the Intergalactic shoes.

Input:  my_projects/test_output/selection.glb  (TLOUKIT Bridge export)
        vanilla ellie-intergalactic-body.pak
Output: my_projects/tloukit_jordan_shoes.psarc

What is written into a new page of the pak:
  positions  - re-quantised to the vanilla 15/17/14 bit layout, new scale/bias
  UV0, UV1   - re-quantised the same way
  type 130   - copied per vertex from the nearest vanilla vertex (attribute we
               do not synthesise; the game's own data for the closest point)
  type 12    - same
  skinning   - maps + pool in the vanilla format: (joint << 22) | weight
  indices    - uint16

The submesh keeps its material: the game shader stays Ellie's shoe material.
"""
import json
import pathlib
import struct
import sys

import numpy as np

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
sys.path.insert(0, str(ROOT / "src" / "app"))
sys.path.insert(0, str(ROOT / "src" / "app" / "vendor"))
sys.path.insert(0, str(ROOT / "docs" / "analysis" / "pak_roundtrip"))

from pak_low import Pak                    # noqa: E402
import pak_geo_low as G                    # noqa: E402
from stream_roundtrip import read_stream, decode, encode   # noqa: E402
from pak_edit import PakEditor             # noqa: E402
import psarc_write as W                    # noqa: E402

PAK_PATH = "actor97/ellie-intergalactic-body.pak"
GLB = ROOT / "my_projects" / "test_output" / "selection.glb"
OUT = ROOT / "my_projects" / "tloukit_jordan_shoes.psarc"
PAD = 32
ALIGN = 16


# ------------------------------------------------------------------ glb input
def read_glb(path):
    d = pathlib.Path(path).read_bytes()
    off = 12
    chunks = []
    while off < len(d):
        clen, ctype = struct.unpack_from("<II", d, off)
        chunks.append((ctype, off + 8, clen))
        off += 8 + clen
    j = json.loads(d[chunks[0][1]:chunks[0][1] + chunks[0][2]].decode("utf-8"))
    bin_off = chunks[1][1]

    def acc(i):
        a = j["accessors"][i]
        bv = j["bufferViews"][a["bufferView"]]
        start = bin_off + bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        comp = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[a["componentType"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        arr = np.frombuffer(d, dtype=np.dtype(comp).newbyteorder("<"),
                            count=a["count"] * n, offset=start)
        return arr.reshape(a["count"], n) if n > 1 else arr

    prims = []
    for pr in j["meshes"][0]["primitives"]:
        at = pr["attributes"]
        prims.append(dict(
            pos=acc(at["POSITION"]).astype(np.float64),
            uv0=acc(at["TEXCOORD_0"]).astype(np.float64) if "TEXCOORD_0" in at else None,
            uv1=acc(at["TEXCOORD_1"]).astype(np.float64) if "TEXCOORD_1" in at else None,
            joints=acc(at["JOINTS_0"]).astype(np.int64),
            weights=acc(at["WEIGHTS_0"]).astype(np.float64),
            indices=acc(pr["indices"]).astype(np.int64),
        ))
    # glTF joint index -> bone index inside the pak
    joint_map = np.zeros(len(j["skins"][0]["joints"]), dtype=np.int64)
    for ji, node_i in enumerate(j["skins"][0]["joints"]):
        ex = j["nodes"][node_i].get("extras") or {}
        joint_map[ji] = int(ex.get("source_bone_index", ji))
    return prims, joint_map


def merge(prims):
    pos, uv0, uv1, joints, weights, idx = [], [], [], [], [], []
    base = 0
    for p in prims:
        n = p["pos"].shape[0]
        pos.append(p["pos"])
        uv0.append(p["uv0"] if p["uv0"] is not None else np.zeros((n, 2)))
        uv1.append(p["uv1"] if p["uv1"] is not None else np.zeros((n, 2)))
        joints.append(p["joints"])
        weights.append(p["weights"])
        idx.append(p["indices"] + base)
        base += n
    return (np.vstack(pos), np.vstack(uv0), np.vstack(uv1),
            np.vstack(joints), np.vstack(weights), np.concatenate(idx))


def quantise(values, widths, pad_value=1.0):
    """Per-component min/max -> scale/bias, values clamped into the grid."""
    scale = [0.0] * 4
    bias = [0.0] * 4
    grid = np.zeros((values.shape[0], 4), dtype=np.float64)
    for k, w in enumerate(widths):
        if not w:
            grid[:, k] = pad_value
            continue
        lo = float(values[:, k].min())
        hi = float(values[:, k].max())
        if hi <= lo:
            hi = lo + 1.0
        scale[k] = (hi - lo) / ((1 << w) - 1)
        bias[k] = lo
        grid[:, k] = values[:, k]
    st = dict(n=values.shape[0], bits=sum(widths), widths=tuple(widths),
              scale=tuple(scale), bias=tuple(bias))
    return encode(grid, st), scale, bias


def align(buf, n=ALIGN):
    while len(buf) % n:
        buf += b"\0"
    return buf


def main():
    prims, joint_map = read_glb(GLB)
    pos, uv0, uv1, joints, weights, indices = merge(prims)
    nv = pos.shape[0]
    print("mesh:", nv, "verts,", indices.shape[0], "indices, max", int(indices.max()))

    base = ROOT / "docs" / "analysis" / "pak_roundtrip"
    src = base / "vanilla_body.pak"
    raw = src.read_bytes()
    pk = Pak(src)
    pk.parse_header()
    pk.scan_res_items()
    s = G.parse_submeshes_192(pk)[0]
    streams = [read_stream(pk, s["pStream"], j) for j in range(s["nSrc"])]
    vpos = decode(pk, streams[0])[:, :3]
    print("vanilla shoes:", s["nv"], "verts")

    # nearest vanilla vertex for the attributes we do not synthesise
    # (brute force in chunks: 50k x 5.7k distances is fine this way)
    nearest = np.empty(nv, dtype=np.int64)
    dist_sum = 0.0
    step = 256
    for i in range(0, nv, step):
        block = pos[i:i + step, :3]
        d2 = ((block[:, None, :] - vpos[None, :, :]) ** 2).sum(axis=2)
        nearest[i:i + step] = d2.argmin(axis=1)
        dist_sum += float(np.sqrt(d2.min(axis=1)).sum())
    print("nearest mapping done, mean distance", round(dist_sum / nv, 4))

    t130_raw = pk.data[streams[2]["off"]:streams[2]["off"] + streams[2]["size"]]
    t12_raw = pk.data[streams[4]["off"]:streams[4]["off"] + streams[4]["size"]]
    t130 = np.frombuffer(t130_raw, dtype=np.uint8).reshape(-1, 4)[nearest]
    t12 = np.frombuffer(t12_raw, dtype=np.uint8).reshape(-1, 4)[nearest]

    pos_blob, pos_scale, pos_bias = quantise(pos, streams[0]["widths"])
    uv0_blob, uv0_scale, uv0_bias = quantise(uv0, streams[1]["widths"])
    uv1_blob, uv1_scale, uv1_bias = quantise(uv1, streams[3]["widths"])
    t130_blob = t130.tobytes()
    t12_blob = t12.tobytes()
    idx_blob = indices.astype("<u2").tobytes()

    # skinning: (count, byte offset) per vertex + pool of (joint<<22)|weight
    counts = (weights > 1e-6).sum(axis=1).astype(np.uint32)
    counts = np.maximum(counts, 1)
    order = np.argsort(weights, axis=1)[:, ::-1]
    weights = np.take_along_axis(weights, order, axis=1)
    joints = np.take_along_axis(joints, order, axis=1)
    sums = weights.sum(axis=1, keepdims=True)
    weights = weights / np.where(sums > 0, sums, 1.0)
    fixed = np.rint(weights * 0x3FFFFF).astype(np.uint32)
    bone = joint_map[joints]
    assert int(bone.max()) < 1024, "bone index does not fit the 22-bit packing: %d" % int(bone.max())
    packed = (bone.astype(np.uint32) << np.uint32(22)) | (fixed & np.uint32(0x3FFFFF))
    maps = np.zeros((nv, 2), dtype=np.uint32)
    pool = []
    off_bytes = 0
    for i in range(nv):
        c = int(counts[i])
        maps[i, 0] = c
        maps[i, 1] = off_bytes
        pool.append(packed[i, :c])
        off_bytes += 4 * c
    pool_arr = np.concatenate(pool) if pool else np.zeros(0, dtype=np.uint32)
    print("skin: pool entries", pool_arr.size, "maps bytes", maps.nbytes)

    # ---- page layout
    page = bytearray(b"\0" * PAD)
    where = {}
    for name, blob in (("pos", pos_blob), ("uv0", uv0_blob), ("t130", t130_blob),
                       ("uv1", uv1_blob), ("t12", t12_blob),
                       ("maps", maps.tobytes()), ("pool", pool_arr.tobytes()),
                       ("idx", idx_blob)):
        page = align(page)
        where[name] = len(page)
        page += blob
    page = align(page)
    print("new page:", len(page), "bytes")

    ed = PakEditor(raw)
    _v, src_page = ed.pointer_field(s["pStream"])
    flag = ed.pages[src_page][2]
    page_id = ed.add_page(bytes(page), flag=flag)

    def patch_stream(j, key, blob_len, scale=None, bias=None):
        addr = s["pStream"] + 64 * j
        ed.repoint(addr, page_id, where[key])
        ed.patch_u32(addr + 8, nv)            # n
        ed.patch_u32(addr + 16, blob_len)     # size
        if scale is not None:
            for k in range(4):
                struct.pack_into("<f", ed.data, addr + 32 + 4 * k, scale[k])
                struct.pack_into("<f", ed.data, addr + 48 + 4 * k, bias[k])

    patch_stream(0, "pos", len(pos_blob), pos_scale, pos_bias)
    patch_stream(1, "uv0", len(uv0_blob), uv0_scale, uv0_bias)
    patch_stream(2, "t130", len(t130_blob))
    patch_stream(3, "uv1", len(uv1_blob), uv1_scale, uv1_bias)
    patch_stream(4, "t12", len(t12_blob))

    ed.repoint(s["base"] + 64, page_id, where["idx"])   # pIdx field, not its target

    # skinning: the maps table and the weight pool move to the new page too
    sk = s["skOff"]
    ed.repoint(sk + 16, page_id, where["maps"])
    ed.repoint(sk + 24, page_id, where["pool"])
    ed.patch_u32(sk + 4, int(pool_arr.size))            # nw = pool entry count
    ed.patch_u32(s["base"] + 136, nv)
    ed.patch_u32(s["base"] + 140, int(indices.shape[0]))
    mn, mx = pos.min(axis=0), pos.max(axis=0)
    for k in range(3):
        struct.pack_into("<f", ed.data, s["base"] + 4 * k, float(mn[k]))
        struct.pack_into("<f", ed.data, s["base"] + 16 + 4 * k, float(mx[k]))
    print("bbox", np.round(mn, 3).tolist(), np.round(mx, 3).tolist())

    out = ed.build()
    print("pak:", len(raw), "->", len(out))

    # ---- verify through our own reader
    import tempfile
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="tloukit-swap-")) / "v.pak"
    tmp.write_bytes(out)
    chk = Pak(tmp)
    chk.parse_header()
    chk.scan_res_items()
    s2 = G.parse_submeshes_192(chk)[0]
    st2 = [read_stream(chk, s2["pStream"], j) for j in range(s2["nSrc"])]
    pos2 = decode(chk, st2[0])[:, :3]
    print("read back: nv", s2["nv"], "ni", s2["ni"],
          "| max pos error", float(np.abs(pos2 - pos).max()))
    uv2 = decode(chk, st2[1])[:, :2]
    print("uv0 max error", float(np.abs(uv2 - uv0).max()))

    image = W.build_psarc([(PAK_PATH, out)])
    OUT.write_bytes(W.wrap_dsar(image, codec="lz4"))
    print("mod:", OUT.name, OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
