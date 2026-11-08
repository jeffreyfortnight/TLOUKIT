"""Raw-weight export container (.tloumesh) — Blender side, no bpy required.

Why this file exists
--------------------
glTF carries four influences per vertex (`JOINTS_0` / `WEIGHTS_0`). The game's
own skinning carries as many as a vertex needs: in the vanilla jacket 60 % of
the vertices have five or more, `ellie-arms.pak` reaches eight. The pak writer
(`app/game_mod.py`, `swap_submesh`) already builds `maps`/`pool` from however
many influences a vertex has — the GLB is the only place where 5..8 die.

So the add-on gets a second export path that writes this container instead of a
GLB. Everything here is a plain function over numpy arrays: the Blender operator
collects the scene data and calls it, and the tests call the same functions
without Blender.

Container layout (little endian)
--------------------------------
    offset 0    magic      8 bytes   b"TLOUMESH"
    offset 8    version    u32       1
    offset 12   json_len   u32
    offset 16   json       json_len bytes, UTF-8, space-padded to 8 bytes
    offset 16+json_len     blob       the arrays, offsets below are blob-relative

JSON header
-----------
    {"format": "tloumesh", "version": 1, "generator": "...",
     "max_influences": 8, "blob_bytes": N,
     "meshes": [{"name": "...",
                 "extras": {...},            # the six Bridge properties
                 "nv": N, "ni": N,
                 "joint_map": [["bone name", 12], ...],
                 "arrays": {"pos":     {"dtype": "<f4", "shape": [nv, 3],
                                        "offset": 0, "nbytes": 12 * nv},
                            "uv0": ..., "uv1": ...,
                            "joints":  {"dtype": "<u4", "shape": [nv, 8], ...},
                            "weights": {"dtype": "<f4", "shape": [nv, 8], ...},
                            "indices": {"dtype": "<u2", "shape": [ni],   ...}},
                 "stats": {...}}]}

`joint_map` is the name -> game bone index map, stored as an ordered list of
pairs: slot `i` of `joints` refers to `joint_map[i][1]`. `uv0` / `uv1` are
absent from `arrays` when the mesh has no such UV layer (the reader then returns
None, exactly like the GLB reader does for a missing TEXCOORD).
"""
import json
import os
import pathlib
import struct

import numpy as np

MAGIC = b"TLOUMESH"
FORMAT_VERSION = 1
SUFFIX = ".tloumesh"
# The game's skinning record packs the bone into 22 bits of the pool word and
# `swap_submesh` refuses bone >= 1024; catching it at export time names the mesh
# instead of failing in the middle of a build.
MAX_BONE = 1024
MAX_INFLUENCES = 8
# Same cutoff as `swap_submesh` (`weights > 1e-6`): an influence the builder
# would drop must not be written here either, or the two paths disagree.
WEIGHT_EPS = 1e-6
# Bridge properties that the GLB carries in node extras and the builder reads.
EXTRAS = ("tloukit_part", "source_pak", "source_submesh", "source_lod",
          "source_path", "tloukit_replaces")


class RawExportError(ValueError):
    """The mesh cannot be exported honestly; the message says why."""


# ------------------------------------------------------------------ influences
def collect_influences(per_vertex, group_names, max_influences=MAX_INFLUENCES,
                       eps=WEIGHT_EPS):
    """Blender vertex groups -> (joints, weights) in the game's terms.

    `per_vertex` is one iterable of (group index, weight) per vertex, i.e.
    ``[[(g.group, g.weight) for g in v.groups] for v in mesh.vertices]``;
    `group_names` maps a group index to its name (the bone name).

    Per vertex: groups with weight > `eps`, strongest first, at most
    `max_influences`, then normalised to 1 — the same policy as the add-on's
    "Limit influences" operator (`vertex_group_limit_total` + `normalize_all`).
    Vertices that lose influences are counted in `clipped`; vertices with no
    influence at all are listed in `unweighted` (the caller decides what to do,
    the writer refuses them).

    Returns dict(names=[...], joints=(nv, 8) uint32, weights=(nv, 8) float32,
                 clipped=int, unweighted=[vertex index, ...], max_used=int).
    """
    per_vertex = list(per_vertex)
    nv = len(per_vertex)
    limit = int(max_influences)
    if limit < 1 or limit > MAX_INFLUENCES:
        raise RawExportError("max_influences must be 1..%d, got %d"
                             % (MAX_INFLUENCES, limit))
    picked = []
    used = set()
    clipped = 0
    unweighted = []
    for i, groups in enumerate(per_vertex):
        items = [(float(w), int(g)) for g, w in groups if float(w) > eps]
        if not items:
            unweighted.append(i)
            picked.append(())
            continue
        # strongest first; the group index breaks ties so two runs over the
        # same mesh always write the same bytes
        items.sort(key=lambda item: (-item[0], item[1]))
        if len(items) > limit:
            clipped += 1
            items = items[:limit]
        total = sum(w for w, _ in items)
        row = tuple((group_names[g], w / total) for w, g in items)
        used.update(name for name, _ in row)
        picked.append(row)
    order = sorted(used)
    slot = {name: i for i, name in enumerate(order)}
    joints = np.zeros((nv, limit), dtype=np.uint32)
    weights = np.zeros((nv, limit), dtype=np.float32)
    for i, row in enumerate(picked):
        for k, (name, weight) in enumerate(row):
            joints[i, k] = slot[name]
            weights[i, k] = weight
    return dict(names=order, joints=joints, weights=weights, clipped=clipped,
                unweighted=unweighted,
                max_used=int((weights > 0).sum(axis=1).max()) if nv else 0)


def resolve_joint_map(names, bone_index):
    """[group name, source_bone_index] pairs for every used group, in order.

    `bone_index` is {bone name: source_bone_index} read from the game armature.
    A group that carries weight but has no such bone is an export error, not a
    silent skip: the built mod would otherwise skin that part to bone 0.
    """
    missing = [name for name in names if name not in bone_index]
    if missing:
        shown = ", ".join(missing[:12])
        more = "" if len(missing) <= 12 else " (+%d more)" % (len(missing) - 12)
        raise RawExportError(
            "%d vertex group(s) have no source_bone_index on the armature: %s%s. "
            "Every weighted group must name a bone of the game skeleton; a GLB "
            "import carries source_bone_index on each bone, a hand-made rig does not"
            % (len(missing), shown, more))
    out = []
    for name in names:
        value = int(bone_index[name])
        if value < 0 or value >= MAX_BONE:
            raise RawExportError(
                "group %r maps to bone %d — the game packs the bone into 22 bits "
                "and the builder accepts 0..%d" % (name, value, MAX_BONE - 1))
        out.append([name, value])
    return out


# --------------------------------------------------------------------- writer
def _check_arrays(mesh):
    """Validate one mesh record; raises RawExportError with the mesh name."""
    name = str(mesh.get("name") or "?")
    pos = np.asarray(mesh["pos"])
    if pos.ndim != 2 or pos.shape[1] != 3:
        raise RawExportError("%s: positions must be (nv, 3), got %s"
                             % (name, pos.shape))
    nv = pos.shape[0]
    if nv == 0:
        raise RawExportError("%s: the mesh has no vertices" % name)
    if nv > 65535:
        raise RawExportError("%s: %d vertices — the game index buffer is uint16, "
                             "so a submesh cannot exceed 65 535" % (name, nv))
    for key in ("uv0", "uv1"):
        arr = mesh.get(key)
        if arr is None:
            continue
        arr = np.asarray(arr)
        if arr.shape != (nv, 2):
            raise RawExportError("%s: %s must be (nv, 2) = (%d, 2), got %s"
                                 % (name, key, nv, arr.shape))
    joints = np.asarray(mesh["joints"])
    weights = np.asarray(mesh["weights"])
    if joints.shape != weights.shape or joints.ndim != 2 or joints.shape[0] != nv:
        raise RawExportError("%s: joints/weights must both be (nv, K) = (%d, K), "
                             "got %s / %s" % (name, nv, joints.shape, weights.shape))
    limit = int(joints.shape[1])
    if limit < 1 or limit > MAX_INFLUENCES:
        raise RawExportError("%s: %d influences per vertex, the format allows 1..%d"
                             % (name, limit, MAX_INFLUENCES))
    if joints.size and int(joints.max()) >= len(mesh["joint_map"]):
        raise RawExportError("%s: joint slot %d is outside joint_map (%d entries)"
                             % (name, int(joints.max()), len(mesh["joint_map"])))
    sums = weights.astype(np.float64).sum(axis=1)
    bad = np.nonzero(np.abs(sums - 1.0) > 1e-3)[0]
    if len(bad):
        raise RawExportError("%s: %d vertex/vertices are not normalised to 1 "
                             "(vertex %d sums to %.6f) — the file promises "
                             "normalised weights" % (name, len(bad), int(bad[0]),
                                                     float(sums[bad[0]])))
    indices = np.asarray(mesh["indices"])
    if indices.ndim != 1:
        raise RawExportError("%s: indices must be a flat array, got %s"
                             % (name, indices.shape))
    if indices.size:
        if int(indices.max()) >= nv:
            raise RawExportError("%s: index %d is outside the %d vertices"
                                 % (name, int(indices.max()), nv))
        if indices.size % 3:
            raise RawExportError("%s: %d indices is not a whole number of triangles"
                                 % (name, indices.size))
    return nv, int(indices.size), limit


def _put(blob, arrays, key, arr, dtype):
    arr = np.ascontiguousarray(arr, dtype=np.dtype(dtype))
    while len(blob) % 4:
        blob += b"\0"
    raw = arr.tobytes()
    arrays[key] = dict(dtype=dtype, shape=[int(x) for x in arr.shape],
                       offset=len(blob), nbytes=len(raw))
    blob += raw


def write_tloumesh(path, meshes, generator=""):
    """Write the container; returns a small summary dict.

    `meshes` are dicts with name, extras, pos, uv0, uv1, indices, joints,
    weights, joint_map (as returned by `resolve_joint_map`) and optional stats.
    The file is written to a temporary name and renamed, so a failed export
    never leaves a truncated .tloumesh where the builder would pick it up.
    """
    out = pathlib.Path(path)
    records = []
    blob = bytearray()
    summary = []
    for mesh in meshes:
        nv, ni, _limit = _check_arrays(mesh)
        arrays = {}
        _put(blob, arrays, "pos", mesh["pos"], "<f4")
        if mesh.get("uv0") is not None:
            _put(blob, arrays, "uv0", mesh["uv0"], "<f4")
        if mesh.get("uv1") is not None:
            _put(blob, arrays, "uv1", mesh["uv1"], "<f4")
        _put(blob, arrays, "joints", mesh["joints"], "<u4")
        _put(blob, arrays, "weights", mesh["weights"], "<f4")
        _put(blob, arrays, "indices", mesh["indices"], "<u2")
        stats = dict(mesh.get("stats") or {})
        records.append(dict(name=str(mesh.get("name") or ""),
                            extras=dict(mesh.get("extras") or {}),
                            nv=nv, ni=ni,
                            joint_map=[[str(n), int(i)] for n, i in mesh["joint_map"]],
                            arrays=arrays, stats=stats))
        summary.append(dict(name=records[-1]["name"], nv=nv, ni=ni,
                            joints=len(records[-1]["joint_map"]), **stats))
    header = dict(format="tloumesh", version=FORMAT_VERSION, generator=generator,
                  max_influences=MAX_INFLUENCES, blob_bytes=len(blob),
                  meshes=records)
    js = json.dumps(header, ensure_ascii=False, sort_keys=True).encode("utf-8")
    js += b" " * ((-len(js)) % 8)
    payload = MAGIC + struct.pack("<II", FORMAT_VERSION, len(js)) + js + bytes(blob)
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_name(out.name + ".tmp")
    try:
        temporary.write_bytes(payload)
        os.replace(temporary, out)
    finally:
        try:
            temporary.unlink()
        except OSError:
            pass
    return dict(path=str(out), bytes=len(payload), meshes=summary)
