"""Build a game mod from an exported GLB or .tloumesh: replace a game submesh.

The file must come from the TLOUKIT Bridge add-on, because it carries the target
identity in its extras:

    source_pak      "ellie-intergalactic-body.pak"
    source_submesh  0
    source_lod      0

Two containers are accepted, and the reader is chosen by the file suffix:

* `.glb` — the classic export. glTF carries four influences per vertex
  (`JOINTS_0` / `WEIGHTS_0`), so anything above four is lost before the builder
  ever sees it;
* `.tloumesh` — the raw-weight export (add-on: "Export raw weights"). Same
  geometry, same extras, but `joints`/`weights` are (nv, 8) and come straight
  from the vertex groups, so a mesh can carry as many influences as the game's
  own skinning does.

What the builder does (all of it verified against the game):

1. reads positions, UV0, UV1, joints and weights from the file;
2. finds the vanilla pak in the game archives and parses the target submesh;
3. writes a new page into the pak with
     - positions / UV0 / UV1 re-quantised into the vanilla bit layout,
     - the attributes we cannot synthesise (stream types 130 and 12) copied
       from the nearest vanilla vertex,
     - skinning maps + pool in the vanilla (joint << 22) | weight format,
     - the index buffer;
4. points the submesh and its streams at the new page, updates nv/ni/bbox;
5. wraps the result into PSARC + DSAR, which is what the mod loader reads.

Nothing is invented: the mesh comes from your file, the untouched data stays
byte-identical, and the new page is inserted before the pak tail so the
`pages_end + tail == file_size` invariant keeps holding.
"""
import json
import pathlib
import re
import struct

import numpy as np

from vendor import pak_geo_low as G
from vendor import pak_low
import pak_streams as PS
import psarc_write as W
from pak_edit import PakEditor
from jobs import JobCancelled

# No page in any vanilla pak or in the working community mod exceeds 1 MB
# (the largest seen is 1 048 576). A bigger page is read only up to the cap.
MAX_PAGE = 1024 * 1024

# Raw-weight container written by the Bridge add-on ("Export raw weights").
# Layout: magic, u32 version, u32 json length, JSON header, array blob.
RAW_MESH_SUFFIX = ".tloumesh"
RAW_MAGIC = b"TLOUMESH"
RAW_VERSION = 1
RAW_DTYPES = ("<f4", "<u4", "<u2")


# ------------------------------------------------------------------ glb input
def _parse_glb(path):
    """(json, accessor reader) of a glTF binary; the reader decodes to arrays."""
    data = pathlib.Path(path).read_bytes()
    off = 12
    chunks = []
    while off < len(data):
        clen, ctype = struct.unpack_from("<II", data, off)
        chunks.append((ctype, off + 8, clen))
        off += 8 + clen
    j = json.loads(data[chunks[0][1]:chunks[0][1] + chunks[0][2]].decode("utf-8"))
    bin_off = chunks[1][1]

    def acc(i):
        a = j["accessors"][i]
        bv = j["bufferViews"][a["bufferView"]]
        start = bin_off + bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        comp = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[a["componentType"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        arr = np.frombuffer(data, dtype=np.dtype(comp).newbyteorder("<"),
                            count=a["count"] * n, offset=start)
        return arr.reshape(a["count"], n) if n > 1 else arr

    return j, acc


def _prims_of(selected_mesh, acc):
    prims = []
    for pr in selected_mesh["primitives"]:
        at = pr["attributes"]
        missing = [k for k in ("POSITION", "JOINTS_0", "WEIGHTS_0") if k not in at]
        if missing:
            raise ValueError(
                "a mesh primitive is missing %s — it was not skinned to the "
                "game armature (use the add-on's 'Bind to skeleton' first)"
                % ", ".join(missing))
        prims.append(dict(
            pos=acc(at["POSITION"]).astype(np.float64),
            uv0=acc(at["TEXCOORD_0"]).astype(np.float64) if "TEXCOORD_0" in at else None,
            uv1=acc(at["TEXCOORD_1"]).astype(np.float64) if "TEXCOORD_1" in at else None,
            joints=acc(at["JOINTS_0"]).astype(np.int64),
            weights=acc(at["WEIGHTS_0"]).astype(np.float64),
            indices=acc(pr["indices"]).astype(np.int64),
        ))
    return prims


def _skin_joint_map(j, node):
    skin_index = node.get("skin")
    if skin_index is None and j.get("skins"):
        if len(j["skins"]) == 1:
            skin_index = 0
        else:
            raise ValueError("selected mesh has no skin index in a multi-skin GLB")
    if skin_index is not None and not (0 <= int(skin_index) < len(j.get("skins", []))):
        raise ValueError("selected mesh points to an invalid skin index")
    skin = j.get("skins", [])[int(skin_index)] if skin_index is not None else None
    joint_map = np.zeros(len(skin["joints"]), dtype=np.int64) if skin else None
    if joint_map is not None:
        for ji, node_i in enumerate(skin["joints"]):
            ex = j["nodes"][node_i].get("extras") or {}
            joint_map[ji] = int(ex.get("source_bone_index", ji))
    return joint_map


def read_glb_mesh(path, mesh_name=None, require_target=False):
    """Read one GLB mesh by name (or the first mesh for legacy callers).

    Part GLBs can contain several PAK submeshes. Selecting a node by its
    exported name is essential: the first mesh may target a different PAK
    submesh than the one selected in the Outfits tree. ``require_target`` is
    used by single-target consumers to select the only node carrying Bridge
    target extras.
    """
    path = pathlib.Path(path)
    if require_target:
        parts = tuple(part.casefold() for part in path.parts)
        if any(parts[i:i + 2] == ("parts", "lod0") for i in range(len(parts) - 1)):
            raise ValueError("parts/LOD0 GLBs are source geometry, not edited Bridge exports")
    j, acc = _parse_glb(path)

    mesh_nodes = [n for n in j.get("nodes", []) if n.get("mesh") is not None]
    if require_target:
        mesh_nodes = [n for n in mesh_nodes
                      if (n.get("extras") or {}).get("source_pak") is not None
                      and (n.get("extras") or {}).get("source_submesh") is not None]
        if len(mesh_nodes) != 1:
            raise ValueError("Bridge GLB must contain exactly one target mesh node")
    if mesh_name is None:
        if not mesh_nodes:
            raise ValueError("GLB has no mesh nodes")
        selected_node = mesh_nodes[0]
    else:
        matches = [n for n in mesh_nodes
                   if n.get("name") == mesh_name
                   or j.get("meshes", [])[n["mesh"]].get("name") == mesh_name]
        if not matches:
            raise ValueError("mesh %r was not found in %s" % (mesh_name, pathlib.Path(path).name))
        # Do not silently choose between duplicate names: that could build a
        # mod for a different game submesh than the one the user selected.
        if len(matches) != 1:
            raise ValueError("mesh name %r is ambiguous in %s" % (mesh_name, pathlib.Path(path).name))
        selected_node = matches[0]
    mesh_index = int(selected_node["mesh"])
    if mesh_index < 0 or mesh_index >= len(j.get("meshes", [])):
        raise ValueError("GLB node points to an invalid mesh index")
    selected_mesh = j["meshes"][mesh_index]

    return dict(prims=_prims_of(selected_mesh, acc),
                extras=selected_node.get("extras") or {},
                joint_map=_skin_joint_map(j, selected_node))


def read_glb_targets(path):
    """Every Bridge target node of a GLB, in file order.

    A Bridge export marks each replacement mesh with source_pak/source_submesh
    extras; a multi-part replacement ships several of those in one file and
    the builder swaps each in its own pak, packing everything into a single
    .psarc. Nodes without both extras are skipped. Whether N targets are
    acceptable is the caller's decision (the CLI asks for --multi, the UI
    confirms), so an assembled preview with 28 targets is not silently built.

    Kept as the historical entry point: a .tloumesh is delegated to
    `read_raw_mesh` so callers that predate the raw format (the CLI's --multi
    guard, the Outfits view) keep working with either container.
    """
    if pathlib.Path(path).suffix.lower() == RAW_MESH_SUFFIX:
        return read_raw_mesh(path)
    j, acc = _parse_glb(path)
    targets = []
    for node in j.get("nodes", []):
        if node.get("mesh") is None:
            continue
        extras = node.get("extras") or {}
        if extras.get("source_pak") is None or extras.get("source_submesh") is None:
            continue
        mesh_index = int(node["mesh"])
        if mesh_index < 0 or mesh_index >= len(j.get("meshes", [])):
            raise ValueError("GLB node points to an invalid mesh index")
        targets.append(dict(name=node.get("name") or "",
                            prims=_prims_of(j["meshes"][mesh_index], acc),
                            extras=extras,
                            joint_map=_skin_joint_map(j, node)))
    return targets


# ----------------------------------------------------------- .tloumesh input
def _raw_head(data, name=""):
    """(header dict, json length) of a .tloumesh container."""
    if len(data) < 16 or data[:8] != RAW_MAGIC:
        raise ValueError("%s is not a .tloumesh file (magic mismatch)" % (name or "file"))
    version, json_len = struct.unpack_from("<II", data, 8)
    if version != RAW_VERSION:
        raise ValueError("%s: .tloumesh version %d, this build reads %d"
                         % (name or "file", version, RAW_VERSION))
    if 16 + json_len > len(data):
        raise ValueError("%s: the .tloumesh header is truncated" % (name or "file"))
    try:
        header = json.loads(data[16:16 + json_len].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as ex:
        raise ValueError("%s: the .tloumesh header is not valid JSON (%s)"
                         % (name or "file", ex))
    if str(header.get("format", "")).lower() != "tloumesh":
        raise ValueError("%s: header says format=%r, expected 'tloumesh'"
                         % (name or "file", header.get("format")))
    return header, json_len


def read_raw_header(path):
    """The JSON header of a .tloumesh file — no geometry is read or decoded.

    The Outfits view asks every candidate file for its target identity, so this
    must not pull a 20 MB mesh off the disk to answer.
    """
    path = pathlib.Path(path)
    with path.open("rb") as stream:
        head = stream.read(16)
        if len(head) < 16:
            raise ValueError("%s is too short to be a .tloumesh file" % path.name)
        version, json_len = struct.unpack_from("<II", head, 8)
        if head[:8] != RAW_MAGIC:
            raise ValueError("%s is not a .tloumesh file (magic mismatch)" % path.name)
        if version != RAW_VERSION:
            raise ValueError("%s: .tloumesh version %d, this build reads %d"
                             % (path.name, version, RAW_VERSION))
        raw = stream.read(json_len)
    if len(raw) != json_len:
        raise ValueError("%s: the .tloumesh header is truncated" % path.name)
    header = json.loads(raw.decode("utf-8"))
    if str(header.get("format", "")).lower() != "tloumesh":
        raise ValueError("%s: header says format=%r, expected 'tloumesh'"
                         % (path.name, header.get("format")))
    return header


def _raw_array(blob, arrays, key, path):
    """One array of the blob, validated against its own header entry."""
    entry = arrays.get(key)
    if entry is None:
        raise ValueError("%s: the .tloumesh has no %r array" % (path.name, key))
    dtype = str(entry.get("dtype", ""))
    if dtype not in RAW_DTYPES:
        raise ValueError("%s: array %r has dtype %r, expected one of %s"
                         % (path.name, key, dtype, ", ".join(RAW_DTYPES)))
    shape = tuple(int(x) for x in (entry.get("shape") or ()))
    if not shape or any(x < 0 for x in shape):
        raise ValueError("%s: array %r has an invalid shape %s"
                         % (path.name, key, shape))
    offset = int(entry.get("offset", 0))
    nbytes = int(entry.get("nbytes", 0))
    count = int(np.prod(shape))
    if count * np.dtype(dtype).itemsize != nbytes:
        raise ValueError("%s: array %r declares %d bytes, its shape needs %d"
                         % (path.name, key, nbytes,
                            count * np.dtype(dtype).itemsize))
    if offset < 0 or offset + nbytes > len(blob):
        raise ValueError("%s: array %r (%d..%d B) points outside the %d-byte blob"
                         % (path.name, key, offset, offset + nbytes, len(blob)))
    flat = np.frombuffer(blob, dtype=np.dtype(dtype), count=count, offset=offset)
    return flat.reshape(shape)


def read_raw_mesh(path):
    """Every Bridge target of a .tloumesh export, in file order.

    Same result shape as `read_glb_targets`, so `merge_prims` and `swap_submesh`
    take it unchanged:

        [dict(name, prims=[dict(pos, uv0, uv1, joints, weights, indices)],
              extras, joint_map)]

    `joint_map[i]` is the game bone index (`source_bone_index`) of slot `i`;
    `joints` hold slot numbers, exactly like a glTF skin. The only difference is
    the width: (nv, K) with K up to 8 instead of (nv, 4).
    """
    path = pathlib.Path(path)
    data = path.read_bytes()
    header, json_len = _raw_head(data, path.name)
    blob = memoryview(data)[16 + json_len:]
    targets = []
    for record in header.get("meshes", []):
        extras = record.get("extras") or {}
        if extras.get("source_pak") is None or extras.get("source_submesh") is None:
            continue
        nv = int(record.get("nv") or 0)
        ni = int(record.get("ni") or 0)
        if nv <= 0:
            raise ValueError("%s: mesh %r has no vertices"
                             % (path.name, record.get("name") or "?"))
        arrays = record.get("arrays") or {}
        pairs = record.get("joint_map") or []
        joint_map = np.asarray([int(pair[1]) for pair in pairs], dtype=np.int64)

        pos = _raw_array(blob, arrays, "pos", path)
        if pos.shape != (nv, 3):
            raise ValueError("%s: pos is %s, the header says (%d, 3)"
                             % (path.name, pos.shape, nv))
        uvs = []
        for key in ("uv0", "uv1"):
            uv = _raw_array(blob, arrays, key, path) if key in arrays else None
            if uv is not None and uv.shape != (nv, 2):
                raise ValueError("%s: %s is %s, the header says (%d, 2)"
                                 % (path.name, key, uv.shape, nv))
            uvs.append(uv)
        joints = _raw_array(blob, arrays, "joints", path)
        weights = _raw_array(blob, arrays, "weights", path)
        if joints.shape != weights.shape or joints.ndim != 2 or joints.shape[0] != nv:
            raise ValueError("%s: joints/weights are %s / %s, expected (%d, K)"
                             % (path.name, joints.shape, weights.shape, nv))
        indices = _raw_array(blob, arrays, "indices", path)
        if indices.shape != (ni,):
            raise ValueError("%s: indices is %s, the header says (%d,)"
                             % (path.name, indices.shape, ni))
        joints = joints.astype(np.int64)
        weights = weights.astype(np.float64)
        indices = indices.astype(np.int64)
        if indices.size and int(indices.max()) >= nv:
            raise ValueError("%s: index %d is outside the %d vertices"
                             % (path.name, int(indices.max()), nv))
        if joints.size and int(joints.max()) >= len(joint_map):
            raise ValueError("%s: joint slot %d is outside joint_map (%d entries)"
                             % (path.name, int(joints.max()), len(joint_map)))
        sums = weights.sum(axis=1)
        bad = np.nonzero(np.abs(sums - 1.0) > 1e-3)[0]
        if len(bad):
            raise ValueError("%s: vertex %d sums to %.6f, the file promises "
                             "normalised weights" % (path.name, int(bad[0]),
                                                     float(sums[bad[0]])))
        targets.append(dict(name=record.get("name") or "",
                            prims=[dict(pos=pos.astype(np.float64),
                                        uv0=uvs[0], uv1=uvs[1],
                                        joints=joints, weights=weights,
                                        indices=indices)],
                            extras=extras,
                            joint_map=joint_map))
    return targets


def read_targets(path):
    """Targets of a Bridge export; the container is chosen by the suffix."""
    path = pathlib.Path(path)
    if path.suffix.lower() == RAW_MESH_SUFFIX:
        return read_raw_mesh(path)
    return read_glb_targets(path)


def merge_prims(prims):
    """One game submesh has one material, so the primitives are merged."""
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


def geometry_fingerprint(mesh):
    """A hash of everything swap_submesh writes for one target.

    Equal fingerprints mean the same triangles in the same place, skinned to
    the same bones, so the game would draw them exactly on top of each other.
    """
    import hashlib
    digest = hashlib.sha256()
    for prim in mesh.get("prims") or []:
        for name in ("pos", "uv0", "uv1", "joints", "weights", "indices"):
            value = prim.get(name)
            if value is None:
                digest.update(b"\xff")
                continue
            digest.update(np.ascontiguousarray(value).tobytes())
        digest.update(b"|")
    return digest.hexdigest()


def unique_geometry(meshes):
    """[(mesh, [identical copies])] — one entry per distinct replacement mesh.

    2026-11-10 (owner report: "Grace's hair over Ellie's hair"). The add-on's
    "One mesh -> all parts" writes a *copy* of the same mesh for every game part
    it covers, so the 17-submesh hair export carried two distinct meshes and 15
    duplicates. Every copy was written into its own submesh, which puts N
    identical meshes in the same place: z-fighting and N different materials on
    one surface. Identical geometry cannot be meant to render twice, so the
    first copy is the one that is written and the others are hidden.

    Grouping is per pak: the same mesh in two paks is two assets, and each pak
    must keep its own copy or the outfit loses the part when the game loads the
    other pak. Order is the file's own, so the builder and the Materials dialog
    always agree on which copy stays.
    """
    order, groups = [], {}
    for mesh in meshes:
        pak = str((mesh.get("extras") or {}).get("source_pak") or "").casefold()
        key = (pak, geometry_fingerprint(mesh))
        if key not in groups:
            groups[key] = (mesh, [])
            order.append(key)
        else:
            groups[key][1].append(mesh)
    return [groups[key] for key in order]


# --------------------------------------------------------------- game archives
def find_pak(game_root, pak_name, log=print):
    """Locate a pak by its file name; returns (path inside the archive, bytes).

    The GLB carries only the file name ("ellie-intergalactic-body.pak"), while
    the archive stores it as "actor97/ellie-intergalactic-body.pak" — and the
    mod must keep that full path, otherwise the game will not find it.
    """
    from archive_io import Archive
    main = pathlib.Path(game_root)
    psarcs = sorted(main.glob("*.psarc"), key=lambda p: (p.name != "sp-common.psarc", p.name))
    want = pak_name.lower()
    unreadable = []
    for psarc in psarcs:
        try:
            a = Archive(psarc)
        except Exception as ex:
            unreadable.append("%s: %s" % (psarc.name, ex))
            continue
        try:
            names = a.names()
        except Exception as ex:
            a.close()
            unreadable.append("%s: %s" % (psarc.name, ex))
            continue
        hit = next((n for n in names
                    if n.lower() == want or n.lower().endswith("/" + want)), None)
        if hit is None:
            a.close()
            continue
        e = a.entry(hit)
        data = e.read(0, e.size)
        a.close()
        log("found %s in %s (%d bytes)" % (hit, psarc.name, len(data)))
        return hit, data
    raise FileNotFoundError("pak %r not found in %s%s"
                            % (pak_name, main,
                               "\narchives that failed to open:\n  "
                               + "\n  ".join(unreadable) if unreadable else ""))


# --------------------------------------------------------------------- builder
def _align(buf, n=16):
    while len(buf) % n:
        buf += b"\0"
    return buf


def _atomic_write(out_path, blob, log=None):
    """Write bytes to the destination atomically.

    A failed write (no disk space, cancelled build, crash) must never leave a
    truncated .psarc at the user's destination — or destroy a previously valid
    mod that already sits there. Every path that publishes a mod file goes
    through this helper.
    """
    import os
    import uuid
    out = pathlib.Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_name(out.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_bytes(blob)
        os.replace(temporary, out)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
    if log:
        log("mod written: %s (%.1f MB)" % (out, len(blob) / 2 ** 20))
    return out


def _check_cancel(cancel):
    if cancel and cancel():
        raise JobCancelled("Mod build cancelled at a safe checkpoint")


def _lod_families(subs):
    """{(stem, k): [submesh indices, one per LODShape]} for a pak.

    A part ships one submesh per LOD. The name carries the LOD number but the
    shader index inside it is not stable across LODs (`..._LODShape0_shader1_`
    becomes `..._LODShape1_shader0_`), so the name alone cannot join them, and
    plain position cannot either: a lower LOD may drop a part and shift every
    later index. The stable key is the part's stem plus its order among the
    submeshes that share that stem in the same LOD — a strand hair pak has three
    variants of one stem, and each keeps its order in every LOD.
    """
    groups = {}
    for index, name, _nv, _ni in subs:
        match = re.search(r"LODShape(\d+)", name)
        if match:
            groups.setdefault(int(match.group(1)), []).append((index, name))
    if len(groups) < 2:
        return {}
    families = {}
    for members in groups.values():
        seen = {}
        for index, name in sorted(members):
            stem = name.split("LODShape")[0].lower()
            position = seen.get(stem, 0)
            seen[stem] = position + 1
            families.setdefault((stem, position), []).append(index)
    return families


def lod_siblings(subs, submesh_index):
    """[(index, nv, ni)] for the lower LODs of ONE replaced part.

    A pak can carry several LODShape0 parts with the same stem (strand hair
    has three). They are separate parts drawn together, not LODs, and must
    never be overwritten when the first part's LODs are generated.
    """
    plain = [(x["i"], x["name"], x["nv"], x["ni"]) for x in subs]
    family = next((members for members in _lod_families(plain).values()
                   if submesh_index in members), None)
    return [(x["i"], x["nv"], x["ni"]) for x in subs
            if family is not None and x["i"] in family
            and x["i"] != submesh_index and x["nv"]]


def _nearest(src, dst, step=256, cancel=None, progress=None):
    """Index of the closest `src` vertex for every `dst` vertex (chunked).

    The distance tensor is kept small twice over: destination rows come in
    `step`-sized blocks and the source is walked in fixed windows, so a dense
    100k-vertex vanilla submesh costs a bounded slice of memory instead of a
    gigabyte-scale broadcast. float32 keeps the halves exact enough for
    "closest vertex" purposes and halves that again.
    """
    out = np.empty(dst.shape[0], dtype=np.int64)
    total = 0.0
    count = max(1, dst.shape[0])
    src32 = np.ascontiguousarray(src[:, :3], dtype=np.float32)
    origin = src32[0] if src32.shape[0] else np.zeros(3, dtype=np.float32)
    src32 = src32 - origin
    WINDOW = 16384
    for i in range(0, dst.shape[0], step):
        _check_cancel(cancel)
        block = dst[i:i + step, :3].astype(np.float32) - origin
        dmin = None
        argmin = None
        for w0 in range(0, src32.shape[0], WINDOW):
            chunk = src32[w0:w0 + WINDOW]
            d2 = ((block[:, None, :] - chunk[None, :, :]) ** 2).sum(axis=2)
            local = d2.argmin(axis=1)
            val = d2.min(axis=1)
            if dmin is None:
                dmin = val
                argmin = local.astype(np.int64) + w0
            else:
                upd = val < dmin
                argmin[upd] = local[upd].astype(np.int64) + w0
                dmin = np.minimum(dmin, val)
        out[i:i + step] = argmin
        total += float(np.sqrt(dmin.astype(np.float64)).sum())
        if progress:
            progress(min(i + len(block), count), count, "Matching source vertices")
    return out, total / max(1, dst.shape[0])


def swap_submesh(pak_data, submesh_index, mesh, joint_map, log=print,
                 vertex_colour="nearest", cancel=None, progress=None):
    """Replace one submesh of a pak with `mesh`. Returns (new_pak, stats).

    `vertex_colour="white"` drops the baked per-vertex occlusion taken from
    the vanilla mesh, which otherwise draws a ghost of the original part.
    """
    import tempfile
    _check_cancel(cancel)
    with tempfile.TemporaryDirectory(prefix="tloukit-swap-") as td:
        return _swap_submesh_in(pak_data, submesh_index, mesh, joint_map,
                                pathlib.Path(td), log=log,
                                vertex_colour=vertex_colour,
                                cancel=cancel, progress=progress)


def _swap_submesh_in(pak_data, submesh_index, mesh, joint_map, work_dir, log=print,
                     vertex_colour="nearest", cancel=None, progress=None):
    """The body of swap_submesh, run inside a temporary directory that is
    always cleaned up (the working pak copy lives there)."""
    tmp = work_dir / "in.pak"
    tmp.write_bytes(pak_data)
    pk = pak_low.Pak(tmp)
    pk.parse_header()
    pk.scan_res_items()
    subs = G.parse_submeshes_192(pk)
    if submesh_index >= len(subs):
        raise ValueError("submesh %d out of range (%d present)" % (submesh_index, len(subs)))
    s = subs[submesh_index]
    if not s["pStream"]:
        raise ValueError("submesh %d has no stream pointer (broken pak layout)"
                         % submesh_index)
    streams = [PS.read_stream(pk, s["pStream"], j) for j in range(s["nSrc"])]
    # The same attributes arrive in two encodings: bit-packed in most paks,
    # uncompressed floats in others (ellie-arms: f32 positions, f16 UVs).
    # Classify by descriptor type, never by index.
    role_of = {}
    for j, st in enumerate(streams):
        for role, types in (("pos", (0, 64)), ("uv0", (1, 65)),
                            ("uv1", (11, 75)), ("col", (2, 130)),
                            ("extra", (3, 12, 76))):
            if st["typ"] in types and role not in role_of:
                role_of[role] = j
    for role in ("pos", "uv0", "uv1"):
        if role not in role_of:
            raise ValueError("no %s stream (descriptor types: %s)"
                             % (role, [st["typ"] for st in streams]))
    vpos = PS.decode(pk, streams[role_of["pos"]])[:, :3]
    log("target: %s, %d verts, %d streams" % (s["name"][:40], s["nv"], s["nSrc"]))

    pos, uv0, uv1, joints, weights, indices = merge_prims(mesh["prims"])
    nv = pos.shape[0]
    if nv == 0 or indices.size == 0:
        raise ValueError("the replacement mesh has no vertices/indices")
    if int(indices.max()) >= 65536:
        raise ValueError("mesh needs 32-bit indices (%d verts)" % nv)

    nearest, mean_d = _nearest(vpos, pos, cancel=cancel, progress=progress)
    _check_cancel(cancel)
    log("nearest vanilla vertex: mean distance %.4f m" % mean_d)

    blobs = {}
    scales = {}

    def put(role, blob, scale=None, bias=None):
        blobs[role] = blob
        if scale is not None:
            scales[role] = (scale, bias)

    st_pos = streams[role_of["pos"]]
    if st_pos["typ"] == 0:
        put("pos", np.asarray(pos, dtype="<f4").tobytes())
    else:
        put("pos", *PS.quantise(pos, st_pos["widths"]))
    st_u0 = streams[role_of["uv0"]]
    if st_u0["typ"] == 1:
        put("uv0", np.asarray(uv0, dtype="<f2").tobytes())
    else:
        put("uv0", *PS.quantise(uv0, st_u0["widths"]))
    st_u1 = streams[role_of["uv1"]]
    if st_u1["typ"] == 11:
        put("uv1", np.asarray(uv1, dtype="<f2").tobytes())
    else:
        put("uv1", *PS.quantise(uv1, st_u1["widths"]))
    # attributes we cannot synthesise: take the game's own values at the closest
    # point instead of inventing them. The colour stream (types 130/2) is a
    # per-vertex RGBA that carries baked occlusion — Ellie's shoe has her lace
    # shadows in it, and copying those onto a different mesh draws a ghost of
    # the old laces. "white" drops that ghost. The extra stream (bytes in types
    # 12/3, bit-packed type 76) carries per-vertex data we never invent —
    # always the vanilla values at the closest vertex.
    if "col" in role_of:
        st_c = streams[role_of["col"]]
        raw = pk.data[st_c["off"]:st_c["off"] + st_c["size"]]
        if len(raw) % 4:
            raise ValueError("colour stream size %d is not a multiple of 4"
                             % len(raw))
        table = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 4)
        if table.shape[0] < int(st_pos["n"]):
            raise ValueError("colour stream has %d rows for %d vertices"
                             % (table.shape[0], st_pos["n"]))
        if vertex_colour == "white":
            blobs["col"] = np.full((nv, 4), 255, dtype=np.uint8).tobytes()
        else:
            blobs["col"] = table[nearest].tobytes()
    if "extra" in role_of:
        st_x = streams[role_of["extra"]]
        if st_x["typ"] in (64, 65, 75, 76):
            vals = PS.decode(pk, st_x)
            blobs["extra"] = PS.encode(vals[nearest], st_x)
        else:
            raw = pk.data[st_x["off"]:st_x["off"] + st_x["size"]]
            if len(raw) % 4:
                raise ValueError("extra stream size %d is not a multiple of 4"
                                 % len(raw))
            table = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 4)
            if table.shape[0] < int(st_pos["n"]):
                raise ValueError("extra stream has %d rows for %d vertices"
                                 % (table.shape[0], st_pos["n"]))
            blobs["extra"] = table[nearest].tobytes()
    blobs["idx"] = indices.astype("<u2").tobytes()

    counts = np.maximum((weights > 1e-6).sum(axis=1), 1).astype(np.uint32)
    order = np.argsort(weights, axis=1)[:, ::-1]
    weights = np.take_along_axis(weights, order, axis=1)
    joints = np.take_along_axis(joints, order, axis=1)
    sums = weights.sum(axis=1, keepdims=True)
    weights = weights / np.where(sums > 0, sums, 1.0)
    fixed = np.rint(weights * 0x3FFFFF).astype(np.uint32)
    bone = joint_map[joints] if joint_map is not None else joints
    if int(bone.max()) >= 1024:
        raise ValueError("bone index %d does not fit the 22-bit weight packing" % int(bone.max()))
    packed = (bone.astype(np.uint32) << np.uint32(22)) | (fixed & np.uint32(0x3FFFFF))
    maps = np.zeros((nv, 2), dtype=np.uint32)
    pool = []
    off_bytes = 0
    for i in range(nv):
        if i % 4096 == 0:
            _check_cancel(cancel)
        c = int(counts[i])
        maps[i, 0] = c
        maps[i, 1] = off_bytes
        pool.append(packed[i, :c])
        off_bytes += 4 * c
    pool_arr = np.concatenate(pool) if pool else np.zeros(0, dtype=np.uint32)
    blobs["maps"] = maps.tobytes()
    blobs["pool"] = pool_arr.tobytes()

    # A page must stay within MAX_PAGE. Every page of every vanilla pak and of
    # the working community mod (34 pages) is at most 1 048 576 bytes; a single
    # 2.6 MB page made the game read only the first megabyte, and the mesh
    # exploded into shards. So the streams are packed into as many pages as
    # they need, each one under the cap.
    pages = [bytearray(b"\0" * 32)]
    where = {}
    for key in ("pos", "uv0", "col", "uv1", "extra", "maps", "pool", "idx"):
        if key not in blobs:
            continue
        blob = blobs[key]
        if len(blob) + 32 > MAX_PAGE:
            raise ValueError("stream %s is %d B, over the %d B page limit"
                             % (key, len(blob), MAX_PAGE))
        if len(pages[-1]) + len(blob) + 32 > MAX_PAGE:
            pages.append(bytearray(b"\0" * 32))
        current = pages[-1]
        while len(current) % 16:
            current += b"\0"
        where[key] = (len(pages) - 1, len(current))
        current += blob
    pages = [bytes(_align(p)) for p in pages]

    ed = PakEditor(pak_data)
    _v, src_page = ed.pointer_field(s["pStream"])
    page_ids = [ed.add_page(p, flag=ed.pages[src_page][2]) for p in pages]

    def patch_stream(j, key, scale=None, bias=None):
        addr = s["pStream"] + 64 * j
        index, offset = where[key]
        ed.repoint(addr, page_ids[index], offset)
        ed.patch_u32(addr + 8, nv)
        ed.patch_u32(addr + 16, len(blobs[key]))
        if scale is not None:
            for k in range(4):
                struct.pack_into("<f", ed.data, addr + 32 + 4 * k, scale[k])
                struct.pack_into("<f", ed.data, addr + 48 + 4 * k, bias[k])

    for role in ("pos", "uv0", "col", "uv1", "extra"):
        if role not in role_of:
            continue
        if role in scales:
            sc, bi = scales[role]
            patch_stream(role_of[role], role, sc, bi)
        else:
            patch_stream(role_of[role], role)

    ed.repoint(s["base"] + 64, page_ids[where["idx"][0]], where["idx"][1])
    sk = s["skOff"]
    ed.repoint(sk + 16, page_ids[where["maps"][0]], where["maps"][1])
    ed.repoint(sk + 24, page_ids[where["pool"][0]], where["pool"][1])
    ed.patch_u32(sk + 4, int(pool_arr.size))

    ed.patch_u32(s["base"] + 136, nv)
    ed.patch_u32(s["base"] + 140, int(indices.shape[0]))
    mn, mx = pos.min(axis=0), pos.max(axis=0)
    for k in range(3):
        struct.pack_into("<f", ed.data, s["base"] + 4 * k, float(mn[k]))
        struct.pack_into("<f", ed.data, s["base"] + 16 + 4 * k, float(mx[k]))

    out = ed.build()
    # What still points at the old geometry: the other LODs of THIS part.
    # A strand-hair pak has three LODShape0 parts with the SAME stem — they
    # are separate parts drawn together, not LODs of each other. Matching the
    # stem alone used to overwrite the second half of a two-piece replacement
    # with a simplified copy of the first half. _lod_families groups by
    # (stem, position among same-stem parts), which is the stable LOD key.
    siblings = lod_siblings(subs, submesh_index)
    stats = dict(submesh=s["name"], nv=nv, ni=int(indices.shape[0]),
                 page_bytes=sum(len(p) for p in pages), pages=len(pages),
                 pak_in=len(pak_data), pak_out=len(out),
                 nearest_mean_m=round(mean_d, 4), siblings=siblings)
    return out, stats


def _load_map(path, size):
    """A PNG on disk as an RGBA array, optionally resized to `size` square."""
    import pak_texture as PT
    image = PT.read_image(path)
    if size and (image.shape[1] != size or image.shape[0] != size):
        from PIL import Image
        image = np.asarray(Image.fromarray(image).resize((size, size), Image.LANCZOS))
    return image


def _plan_key(extras):
    """A slot plan binds to one target: 'pak|submesh'."""
    return "%s|%s" % (str(extras.get("source_pak", "")).casefold(),
                      int(extras.get("source_submesh", 0)))


def build_mod(glb_path, out_path, game_root, log=print, textures=None,
              material=None, size=None, neutralise=False,
              vertex_colour="nearest", slot_plan=None, lods=False,
              hide_unreplaced=False, progress=None, cancel=None):
    """Bridge export (.glb or .tloumesh) -> mod psarc. Returns a stats dict.

    `textures` maps a role ('color', 'normal', 'ao') to a PNG path; each one is
    written into the matching slot of `material` (default: the material the
    replaced submesh uses) with a fresh key, so the game renders it instead of
    the dictionary master. `size` resizes them (default: keep the map's own).
    `neutralise` overwrites the material's other slots — the layer maps for
    mud, dirt, snow, blood, burn, stitches and fabric blend — with values that
    contribute nothing, because they live in the original mesh's UV space.

    An export may carry several Bridge target nodes (a multi-part replacement):
    every target is swapped in its own pak, and one .psarc ships all the
    modified paks. `slot_plan` then binds per target with keys "pak|submesh"
    ({"targets": {"ellie-body.pak|1": {...}}}); an unkeyed plan stays
    single-target. `material` is ambiguous with several targets and refused.
    """
    def report(done, name):
        if progress:
            progress(int(done), 100, name)

    _check_cancel(cancel)
    report(1, "Reading Bridge export…")
    targets = read_targets(glb_path)
    if not targets:
        raise ValueError("the file has no Bridge target node (source_pak + "
                         "source_submesh extras) — export it from the TLOUKIT "
                         "Bridge add-on")
    if material is not None and len(targets) > 1:
        raise ValueError("--material is ambiguous with %d targets" % len(targets))
    seen_targets = set()
    for t in targets:
        key = _plan_key(t["extras"])
        if key in seen_targets:
            raise ValueError("the export has two target nodes for %s — the "
                             "export carries a duplicate replacement" % key)
        seen_targets.add(key)
    per_target_plans = {}
    if slot_plan:
        if "targets" in slot_plan:
            per_target_plans = {str(k): v
                                for k, v in (slot_plan["targets"] or {}).items()}
        elif len(targets) > 1:
            raise ValueError("a shared slot plan is ambiguous with %d targets; "
                             "bind it per target" % len(targets))
        else:
            per_target_plans[_plan_key(targets[0]["extras"])] = slot_plan

    groups = {}
    for t in targets:
        pak_name = t["extras"].get("source_pak")
        if not pak_name:
            raise ValueError("a target node has no source_pak extra")
        groups.setdefault(pak_name, []).append(t)

    stats = dict(targets=[])
    new_paks = {}
    found = {}
    entry_by_key = {}
    replaced_by_pak = {}
    sorted_paks = sorted(groups)
    # One written copy per distinct mesh. The add-on duplicates the mesh for
    # every part it covers, and every copy would be drawn in the same place.
    unique_by_pak = {name: unique_geometry(groups[name]) for name in sorted_paks}
    for pak_no, pak_name in enumerate(sorted_paks):
        unique = unique_by_pak[pak_name]
        written = [mesh for mesh, _copies in unique]
        copies = [mesh for _mesh, duplicates in unique for mesh in duplicates]
        report(3 + 40 * pak_no // max(len(groups), 1), "Locating %s…" % pak_name)
        pak_path, pak_data = find_pak(game_root, pak_name, log=log)
        found[pak_name] = pak_path
        for ti, mesh in enumerate(written):
            _check_cancel(cancel)
            submesh = int(mesh["extras"].get("source_submesh", 0))
            done_before = sum(len(unique_by_pak[k]) for k in sorted_paks[:pak_no])
            log("target %d/%d: %s submesh %d"
                % (done_before + ti + 1, len(written) + len(copies), pak_name,
                   submesh))

            def nearest_progress(done, total, name):
                report(5 + 60 * (pak_no + done / max(total, 1))
                       / max(len(groups), 1), name)

            replaced_by_pak.setdefault(pak_name, set()).add(submesh)
            new_pak, st = swap_submesh(pak_data, submesh, mesh, mesh["joint_map"],
                                       log=log, vertex_colour=vertex_colour,
                                       cancel=cancel, progress=nearest_progress)
            report(65, "Base mesh replaced (%d/%d)" % (ti + 1, len(written)))

            if lods:
                # A part has four LOD submeshes and the game switches with distance;
                # replacing only LODShape0 shows the original mesh as soon as the camera
                # pulls back. The others are generated from the same mesh at their own
                # vertex budget.
                import mesh_lod as ML
                pos, uv0, uv1, joints, weights, indices = merge_prims(mesh["prims"])
                st["lods"] = []
                siblings = st.get("siblings") or []
                for lod_no, (index, target_nv, target_ni) in enumerate(siblings):
                    _check_cancel(cancel)
                    report(65 + 12 * lod_no / max(len(siblings), 1),
                           "Generating LOD %d/%d…" % (lod_no + 1, len(siblings)))
                    # the vertex count alone is the wrong budget: a dense shell loses
                    # two triangles per collapse, so matching `nv` destroys the mesh.
                    # The vanilla LOD's triangle count is the honest density target.
                    s_pos, s_uv0, s_uv1, s_j, s_w, s_i, info = ML.simplify(
                        pos, uv0, uv1, joints, weights, indices, 4,
                        target_tris=max(1, target_ni // 3))
                    sub = dict(prims=[dict(pos=s_pos, uv0=s_uv0, uv1=s_uv1, joints=s_j,
                                           weights=s_w, indices=s_i)],
                               joint_map=mesh["joint_map"])
                    new_pak, _sub = swap_submesh(
                        new_pak, index, sub, mesh["joint_map"], log=log,
                        vertex_colour=vertex_colour, cancel=cancel)
                    _check_cancel(cancel)
                    st["lods"].append(dict(index=index, **info))
                    log("LOD %d: %d -> %d verts, %d -> %d triangles"
                        % (index, info["in_verts"], info["out_verts"],
                           info["in_tris"], info["out_tris"]))
            pak_data = new_pak
            entry = dict(pak=pak_name, name=mesh.get("name") or "",
                         submesh=st["submesh"], nv=st["nv"], ni=st["ni"],
                         pages=st["pages"], page_bytes=st["page_bytes"],
                         nearest_mean_m=st["nearest_mean_m"],
                         siblings=st["siblings"])
            if st.get("lods"):
                entry["lods"] = st["lods"]
                replaced_by_pak[pak_name].update(
                    s[0] if isinstance(s, tuple) else int(s.get("index"))
                    for s in (st.get("siblings") or []))
            stats["targets"].append(entry)
            entry_by_key[_plan_key(mesh["extras"])] = entry
            if len(targets) == 1:
                stats.update(st)
        if copies:
            # Zeroing nv/ni is the game's own way of dropping a submesh, and it
            # is the only honest option here: the copies are byte-identical, so
            # keeping any of them would draw the same triangles again. The whole
            # part goes, not just LOD0 — otherwise the game falls back to
            # LODShape1..3 of the same part and the old hair returns as soon as
            # the camera pulls back.
            import pak_patch as PP
            pairs = []
            for mesh, duplicates in unique:
                keep = int(mesh["extras"].get("source_submesh", 0))
                pairs.extend((int(dup["extras"].get("source_submesh", 0)), keep)
                             for dup in duplicates)
            subs = PP.list_submeshes_from_bytes(pak_data)
            written_subs = {int(m["extras"].get("source_submesh", 0))
                            for m in written}
            families = _lod_families(subs)
            by_index = {index: position for position, members in families.items()
                        for index in members}
            positions = {by_index[i] for i, _keep in pairs if i in by_index}
            hide = {i for i, _name, nv, _ni in subs
                    if nv and by_index.get(i) in positions and i not in written_subs}
            if not families:
                # No reliable LOD map: hiding the target alone is all the data
                # supports, and saying so is better than guessing.
                hide = {i for i, _keep in pairs if i < len(subs)} - written_subs
                log("%s: this pak's LOD groups have different sizes — only the "
                    "duplicate submeshes themselves are hidden" % pak_name)
            pak_data, hidden = PP.hide_submeshes_bytes(pak_data, indices=sorted(hide))
            stats.setdefault("duplicates", {})[pak_name] = pairs
            log("%s: the export repeats the same mesh — %d copy(ies) hidden "
                "across their LODs, %d written: %s"
                % (pak_name, len(hidden or hide), len(unique),
                   ", ".join("%d→%d" % pair for pair in pairs[:12])))
        if hide_unreplaced:
            # 2026-11-05 (owner brief: the tool must handle "my mesh replaces a
            # whole region"): the pak's parts the export does NOT cover would
            # still render and clip through the replacement (hair case: one
            # replacement mesh, several original hair parts). Zeroing nv/ni is
            # the proven in-game mechanism (the community mod was built on it).
            import pak_patch as PP
            replaced = replaced_by_pak.get(pak_name) or set()
            subs = PP.list_submeshes_from_bytes(pak_data)
            hide = [i for (i, _name, nv, _ni) in subs if nv and i not in replaced]
            if hide:
                pak_data, _hidden = PP.hide_submeshes_bytes(pak_data, indices=hide)
                hidden_names = [(i, name) for (i, name, nv, _ni) in subs
                                if i in set(hide)]
                stats.setdefault("hidden", {})[pak_name] = hidden_names
                log("hidden %d unreplaced submesh(es) in %s: %s"
                    % (len(hide), pak_name,
                       ", ".join(name[:28] for _i, name in hidden_names[:8])))
        new_paks[pak_path] = pak_data

    if textures or per_target_plans:
        report(80, "Applying material changes…")
        import pak_texture as PT
    for pak_name in sorted(groups):
        pak_path = found[pak_name]
        pak_data = new_paks[pak_path]
        written = [mesh for mesh, _copies in unique_by_pak[pak_name]]
        # Materials of every submesh this pak's targets name — written or
        # hidden. A hidden duplicate is still a material in the file, so a
        # texture it shares may be rewritten safely: nothing renders it.
        try:
            target_materials = {
                _material_of_submesh(pak_data,
                                     int(m["extras"].get("source_submesh", 0)))
                for m in groups[pak_name]}
        except Exception as ex:
            target_materials = set()
            log("material resolution for shared slots failed: %s" % ex)
        for mesh in written:
            submesh = int(mesh["extras"].get("source_submesh", 0))
            key = _plan_key(mesh["extras"])
            entry = entry_by_key[key]
            target = material or _material_of_submesh(pak_data, submesh, log=log)
            plan = per_target_plans.get(key)
            if plan:
                # a per-slot plan from the material dialog: fetch name -> PNG,
                # and the slots the modder chose to blank
                repl = {fetch: _load_map(path, size)
                        for fetch, path in (plan.get("replace") or {}).items()}
                _check_cancel(cancel)
                pak_data, done = PT.apply_slots(
                    pak_data, target, replace=repl,
                    neutralise=plan.get("neutralise") or [], size=size,
                    log=lambda m: log("  " + m),
                    shared_ok=target_materials)
                _check_cancel(cancel)
                log("%d slot(s) written from the plan" % len(done))
                entry["slots"] = done
            if textures:
                images = {role: _load_map(path, size) for role, path in textures.items()}
                pak_data, tex_report = PT.apply_material(pak_data, target, images)
                for row in tex_report:
                    log("map %-6s slot %2s -> %s, %dx%d, %d B (was %d B)"
                        % (row["role"], row["slot"], row["key"], row["width"],
                           row["height"], row["size"], row["was_size"]))
                entry["textures"] = tex_report
                if neutralise and not plan:
                    pak_data, neutral = PT.neutralise_material(
                        pak_data, target, log=lambda m: log("  " + m))
                    done = [x for x in neutral if not x.get("skipped")]
                    entry["neutralised"] = len(done)
                    entry["neutralise_skipped"] = len(neutral) - len(done)
                    log("%d layer slot(s) neutralised, %d left alone because another "
                        "material shares them" % (len(done), len(neutral) - len(done)))
            entry["material"] = target
        new_paks[pak_path] = pak_data

    if len(targets) == 1:
        for k in ("material", "slots", "textures", "neutralised",
                  "neutralise_skipped"):
            if k in stats["targets"][0]:
                stats[k] = stats["targets"][0][k]

    _check_cancel(cancel)
    report(92, "Packing PSARC…")
    image = W.build_psarc([(found[pak_name], new_paks[found[pak_name]])
                           for pak_name in sorted(groups)])
    blob = W.wrap_dsar(image, codec="lz4")
    _check_cancel(cancel)
    _check_cancel(cancel)
    out = _atomic_write(out_path, blob, log=log)
    stats.update(mod=str(out), mod_bytes=len(blob),
                 pak=", ".join(found[p] for p in sorted(groups)))
    report(100, "Mod ready")
    return stats


def _material_of_submesh(pak_data, submesh_index, log=print):
    """Name of the material the given submesh points at."""
    import pak_texture as PT
    rows = PT.material_bindings(pak_data)
    if not rows:
        raise ValueError("the pak has no material bindings")
    for r in rows:
        if r.get("index") == submesh_index:
            return r["material"]
    names = []
    for r in rows:
        if r["material"] not in names:
            names.append(r["material"])
    if len(names) == 1:
        return names[0]
    log("materials in the pak: %s" % ", ".join(names))
    raise ValueError("cannot pick a material automatically; pass --material")


# -------------------------------------------------------------------- textures
def swap_texture(pak_name, texture, image_path, out_path, game_root,
                 width=None, height=None, rekey=False, log=print):
    """Put a PNG into one texture slot of a pak and ship it as a mod psarc.

    The texture lives in the pak's payload area (after the last page), not in a
    page, so this edits the record's offset/size fields and the header's tail
    size — no page, no fixup, no pointer. See app/pak_texture.py.

    `rekey` gives the texture a fresh 64-bit key (and rewrites the material
    bindings that name it). The key is the texture's identity: the engine looks
    it up in the dictionary paks and a master there wins over the pak's own
    copy, so a fresh key is what makes the replacement visible.
    """
    import pak_texture as PT
    pak_path, pak_data = find_pak(game_root, pak_name, log=log)
    record = PT.find_record(pak_data, texture)
    log("target texture: %s" % PT.describe_record(record))
    image = PT.read_image(image_path)
    if rekey:
        new_pak, info = PT.replace_and_rekey(pak_data, record, image,
                                             width=width, height=height)
        log("key: 0x%016X -> %s (%d references)"
            % (record.key, info["key"], info["sites"]))
    else:
        new_pak, info = PT.replace(pak_data, record, image,
                                   width=width, height=height)
    check = PT.find_record(new_pak, texture)
    if check.size != check.expected_size():
        raise ValueError("texture size does not match the layout: %r" % check)
    log("texture written: %dx%d, %d mips, %d B (was %dx%d, %d B)"
        % (info["width"], info["height"], info["mips"], info["size"],
           info["was"]["width"], info["was"]["height"], info["was"]["size"]))
    image_psarc = W.build_psarc([(pak_path, new_pak)])
    blob = W.wrap_dsar(image_psarc, codec="lz4")
    out = _atomic_write(out_path, blob, log=log)
    return dict(pak=pak_path, texture=check.path, mod=str(out),
                mod_bytes=len(blob), pak_in=len(pak_data), pak_out=len(new_pak),
                **info)


# ------------------------------------------------------- editing a built mod
def mods_folders(paths):
    """[(label, folder)] — the game's mods folder and TLOUKIT's own source.

    Both the Outfits browser and the Mod Build workspace list the same two
    places, so the rule for "where do mods live" exists once.
    """
    out = []
    try:
        import game_locator as GL
        root, _detail = GL.detect_root("")
        game = pathlib.Path(root).parents[2]      # build/pc/main -> game root
        folder = game / "mods"
        if not folder.is_dir():
            folder = game
        if folder.is_dir():
            out.append(("Game mods", folder))
    except Exception:
        pass
    src = pathlib.Path((paths or {}).get("mods_source") or "")
    if src.is_dir() and all(str(src).casefold() != str(f).casefold()
                            for _label, f in out):
        out.append(("TLOUKIT source", src))
    return out


def read_mod_paks(mod_path):
    """A built mod (.psarc, DSAR-wrapped) as [(entry name, pak bytes)].

    The Archives workspace already reads these containers; the same reader
    feeds the texture editor, so a finished mod can be reopened without
    rebuilding its geometry.
    """
    from archive_io import Archive
    a = Archive(str(mod_path))
    try:
        out = []
        for name in a.names():
            if not name.lower().endswith(".pak"):
                continue
            e = a.entry(name)
            out.append((name, e.read(0, e.size)))
    finally:
        a.close()
    if not out:
        raise ValueError("%s contains no .pak entries" % pathlib.Path(mod_path).name)
    return out


def write_mod_paks(out_path, entries):
    """Pack [(entry name, pak bytes)] back into a DSAR-wrapped .psarc."""
    image = W.build_psarc(entries)
    blob = W.wrap_dsar(image, codec="lz4")
    out = _atomic_write(out_path, blob)
    return out, len(blob)


def edit_mod_texture(mod_path, out_path, needle, png, size=None, log=print):
    """Swap one texture inside a built mod; the geometry stays untouched.

    `needle` matches a texture path inside any pak of the mod (the first pak
    that has it wins). The texture gets a fresh key, exactly as in a build,
    so the dictionary master still cannot shadow it.
    """
    entries = read_mod_paks(mod_path)
    import pak_texture as PT
    image = _load_map(png, size)
    hit = None
    for name, pak_data in entries:
        try:
            record = PT.find_record(pak_data, needle)
        except PT.TextureError:
            continue
        hit = (name, pak_data, record)
        break
    if hit is None:
        raise ValueError("no texture matching %r in the mod" % needle)
    name, pak_data, record = hit
    w = size or record.width
    h = size or record.height
    new_pak, info = PT.replace_and_rekey(pak_data, record, image,
                                         width=w, height=h)
    new_entries = [(n, new_pak if n == name else p) for n, p in entries]
    out, blob_len = write_mod_paks(out_path, new_entries)
    log("texture %r in %s -> key %s (%dx%d, %d B)"
        % (needle, name, info["key"], info["width"], info["height"],
           info["size"]))
    return dict(entry=name, texture=record.path, key=info["key"],
                width=info["width"], height=info["height"], size=info["size"],
                mod=str(out), mod_bytes=blob_len)
