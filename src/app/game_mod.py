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


def weld_vertices(pos, uv0, uv1, joints, weights, indices, tol=1e-5):
    """Merge vertices that share a position (within `tol`) into one.

    The two halves of a split part duplicate their boundary vertices — the
    owner splits a too-big mesh in Blender because of the 65 536 limit, and
    the split keeps one copy of every boundary vertex per half. Left unwelded,
    the seam shades against itself (crown seam, owner report 14.11); welded,
    one vertex carries one attribute set. Welding first also frees vertex
    budget, so QEM thinning is often not needed at all — and QEM on the
    unwelded seam is another way to make the crack visible.

    uv/joints/weights of a group come from its first vertex in order;
    positions snap to that first copy. Returns the arrays plus the number of
    vertices merged away.
    """
    if len(pos) == 0:
        return pos, uv0, uv1, joints, weights, indices, 0
    key = np.round(np.asarray(pos, dtype=np.float64) / tol).astype(np.int64)
    _uniq, inverse = np.unique(key, axis=0, return_inverse=True)
    first = np.full(len(_uniq), len(pos), dtype=np.int64)
    np.minimum.at(first, inverse, np.arange(len(pos)))
    keep = np.sort(first)
    new_index = np.full(len(pos), -1, dtype=np.int64)
    new_index[keep] = np.arange(len(keep))
    remap = new_index[first[inverse]]
    return (pos[keep], uv0[keep], uv1[keep], joints[keep], weights[keep],
            remap[indices], int(len(pos) - len(keep)))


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


def has_cloth_item(pak_data):
    """True when the pak carries a cloth-simulation item.

    2026-11-12 (owner report: the vanilla hairstyle never disappears). A look
    attaches some parts as **cloth** (the look table's cloth list), and those
    paks carry a `COLLISION_DATA_CLOTH` item. The game's cloth simulation
    drives their vertices, so rewriting the submeshes of such a pak — new
    geometry, `nv=ni=0`, LODs, materials — does not change what is drawn.
    The Model Replacer ModKit README states the same limit ("Cloth parts
    (models ending in -cloth) export and build, but the game's cloth
    simulation still drives them"), and in game on 12.11 hiding or degenerating
    every hair submesh of `ellie-hair-cloth.pak` left the vanilla hairstyle
    untouched while the same edits in the plain PAKs took effect.

    Detection is by the game's own item type, never by a name: a part may be
    cloth-driven under any character or outfit name.
    """
    import tempfile
    with tempfile.TemporaryDirectory(prefix="tloukit-pak-") as td:
        tmp = pathlib.Path(td) / "in.pak"
        tmp.write_bytes(pak_data)
        pk = pak_low.Pak(tmp)
        pk.parse_header()
        pk.scan_res_items()
        return any(itype == "COLLISION_DATA_CLOTH"
                   for itype, _start, _off, _name in pk.res_items)


CLOTH_LIST_FIELD = 168      # look record: u32 pointer to the cloth name array
CLOTH_COUNT_FIELD = 176     # look record: u32 entry count
LOOK_TABLE = "dc1/look2/characters.bin"   # inside bin.psarc
#: the mod loader finds bin.psarc files under the archive name, not the
#: archive-internal path (its own merge list says `bin/dc1/look2/characters.bin`,
#: and the working community mod ships it that way)
LOOK_TABLE_MOD_PATH = "bin/dc1/look2/characters.bin"


def drop_cloth_attachments(look_table, part_names, log=print):
    """Remove `part_names` from every look's cloth list. Same file size.

    The cloth list is what binds a part to the cloth simulation, and the
    simulation is what keeps drawing the vanilla mesh when we rewrite the pak
    (see `has_cloth_item`). Dropping the binding is the only lever left: the
    pak itself is not consulted for such a part.

    An entry is 8 bytes (`u32 name offset, u32 0`). Removing one means shifting
    the rest of *this* array left by 8 bytes and decrementing the count — the
    table keeps its size, which the mod loader requires (it refuses a mod whose
    `characters.bin` differs in size from the game's own).

    Returns `(patched_bytes, [(look name, dropped part), ...])`.
    """
    import look_database as LD

    wanted = set()
    for name in part_names:
        token = str(name).casefold().strip()
        if token.endswith(".pak"):
            token = token[:-4]          # the look table stores the part name
        if token:
            wanted.add(token)
    db = LD.LookDatabase(look_table)
    buf = bytearray(look_table)
    dropped = []
    for look in db.looks():
        off = look["offset"]
        if off + CLOTH_COUNT_FIELD + 4 > db.pool_start:
            continue
        arr = struct.unpack_from("<I", buf, off + CLOTH_LIST_FIELD)[0]
        count = struct.unpack_from("<I", buf, off + CLOTH_COUNT_FIELD)[0]
        if not arr or not count or arr + count * 8 > db.pool_start:
            continue
        entries = []
        for i in range(count):
            at = arr + i * 8
            # An entry points at a part record whose +16 is the name offset;
            # `looks()` resolves it the same way (`_part_name`).
            ptr = struct.unpack_from("<I", buf, at)[0]
            name = db.name_at(ptr) or db._part_name(ptr)
            entries.append((at, ptr, name))
        keep = [e for e in entries if (e[2] or "").casefold() not in wanted]
        if len(keep) == len(entries):
            continue
        for i, (at, ptr, _name) in enumerate(keep):
            struct.pack_into("<II", buf, arr + i * 8, ptr,
                             struct.unpack_from("<I", buf, at + 4)[0])
        struct.pack_into("<I", buf, off + CLOTH_COUNT_FIELD, len(keep))
        for _at, _ptr, name in entries:
            if (name or "").casefold() in wanted:
                dropped.append((look["name"], name))
                log("look %s: cloth attachment %s removed" % (look["name"], name))
    return bytes(buf), dropped


def region_token(pak_names):
    """The shared region word of the target PAK names ('hair', 'jacket', ...).

    A shared FIRST word is the character prefix (`ellie-...`), so it is
    dropped before voting. It is dropped only when other words remain: a set
    named `hair-a.pak` / `hair-b.pak` has no character prefix, and stripping
    `hair` there would leave no region at all. The most frequent remaining
    token is the region the export actually replaces; a jacket mod therefore
    scans for jacket PAKs, not for hair. No character or part name is
    hard-coded.
    """
    from collections import Counter
    counts = Counter()
    firsts = set()
    for name in pak_names:
        parts = [p for p in re.split(r"[-_.]", pathlib.Path(str(name)).stem.lower())
                 if len(p) > 2]
        if not parts:
            continue
        firsts.add(parts[0])
        counts.update(parts)
    if not counts:
        return None
    if len(firsts) == 1:
        prefix = next(iter(firsts))
        if any(word != prefix for word in counts):
            counts.pop(prefix, None)
    for generic in ("skel", "lod", "shape"):
        counts.pop(generic, None)
    return counts.most_common(1)[0][0] if counts else None


def _name_words(name):
    return [w for w in re.split(r"[-_.]", pathlib.Path(str(name)).stem.lower())
            if w]


def read_look_table(game_root, log=print):
    """The game's look table bytes (`bin/dc1/look2/characters.bin`), or None.

    The table binds some parts to the cloth simulation. A build that replaces
    such a part must drop that binding, and the same table says which part a
    look lists last — the data the merge planner uses. A game without the file
    is not an error: the build keeps its previous behaviour.
    """
    try:
        _path, data = find_pak(game_root, LOOK_TABLE, log=log)
        return data
    except Exception as ex:
        log("look table unavailable (%s: %s)" % (type(ex).__name__, ex))
        return None


def cloth_attachments(look_table, pak_names, log=print):
    """Look-table cloth parts that belong to a part this build replaces.

    Read from the table, never guessed. A cloth attachment is the same part
    with a `-cloth` suffix, so its name without that word is a word subset of
    the target PAK name: `ellie-strand-hair-cloth` fits
    `ellie-strand-hair-tucked`, `ellie-hair-cloth` fits `ellie-hair-cloth` and
    also a bare `-tucked` export (the base style is still drawn there), while
    `ellie-seattle-hair-cloth` fits neither. Matching by region word alone
    unbinds every character's hair (`tommy-hair-cloth`, `dina-hair-cloth`, ...)
    and every other hair style of the same character — a hair mod must drop
    only the bindings of the parts it replaces (proven set: `ellie-hair-cloth`
    + `ellie-strand-hair-cloth`, 43 bindings, `FIX_CLOTH_3`).

    Returns names without `.pak`, in table order.
    """
    import look_database as LD

    targets = [_name_words(name) for name in pak_names]
    targets = [set(t) for t in targets if t]

    def ours(name):
        words = _name_words(name)
        if words and words[-1] == "cloth":
            words = words[:-1]
        return bool(words) and any(set(words) <= t for t in targets)

    out = []
    for look in LD.LookDatabase(look_table).looks():
        for name in look["cloth"]:
            if ours(name) and name not in out:
                out.append(name)
    if out:
        log("look table binds %d cloth part(s) of the replaced parts: %s"
            % (len(out), ", ".join(out)))
    return out


def cloth_bindings(cloth_paks, look_table, pak_names, log=print):
    """Every cloth part a build must unbind, as look-table names.

    The mod's own cloth PAKs are always included. The look table adds the
    parts it binds even when the export does not ship them: a hair mod that
    only rewrites `-tucked` still has to unbind its cloth attachments, or the
    game's cloth simulation keeps drawing the vanilla style (proven in game
    13.11). Names are returned without `.pak`.
    """
    names = set()
    for name in cloth_paks:
        token = str(name).casefold().strip()
        if token.endswith(".pak"):
            token = token[:-4]
        if token:
            names.add(token)
    if look_table is not None:
        names.update(cloth_attachments(look_table, pak_names, log=log))
    return sorted(names)


def material_has_alpha(pak_data, material, log=print):
    """True when the material binds a strand-mask (transparency) slot."""
    import pak_texture as PT
    try:
        rows = PT.material_bindings(pak_data, material)
    except Exception as ex:
        log("%s: material slots could not be read (%s: %s)"
            % (material, type(ex).__name__, ex))
        return False
    return any(r.get("fetch") in PT.ALPHA_SLOTS for r in rows)


def part_name(mesh):
    """The look-table name of the game part a target belongs to."""
    extras = mesh.get("extras") or {}
    name = str(extras.get("tloukit_part") or "").strip().casefold()
    if not name:
        name = pathlib.Path(str(extras.get("source_pak") or "")).stem.casefold()
    return name[:-4] if name.endswith(".pak") else name


def look_last_part(look_table, part_names, log=print):
    """The candidate part the game lists last in the most looks.

    One game submesh has one material. When every candidate part carries an
    alpha material, the look order is the only data that says which one is
    drawn outside the others. Looks that list fewer than two candidates do
    not vote.
    """
    import look_database as LD
    wanted = {str(n).casefold() for n in part_names}
    votes = {}
    for look in LD.LookDatabase(look_table).looks():
        present = [p.casefold() for p in look["parts"]
                   if p.casefold() in wanted]
        if len(present) < 2:
            continue
        votes[present[-1]] = votes.get(present[-1], 0) + 1
    if not votes:
        return None
    log("look order: %s" % ", ".join("%s=%d" % kv for kv in votes.items()))
    return sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def plan_merged_part(targets, pak_data_of, look_table=None, log=print,
                     weld_seams=True):
    """Merge the export's halves of one part into the single drawn submesh.

    2026-11-13 (proven in game, frames 117-119): the Bridge add-on writes one
    copy of the replacement per game part it covers ("one mesh -> all parts"),
    so a hair export can carry two distinct halves in 17 targets. One game
    submesh has one material, and a half in a non-alpha material renders as an
    opaque shell. The proven fix is ONE mesh: both halves concatenated
    (thinned below 65536 vertices when needed) in the one part the game draws
    last, with every other target hidden.

    The rule is data-driven, no character or part name is hard-coded:

    * every distinct geometry repeats in at least two targets (the fan-out
      signature — genuinely different parts do not repeat);
    * the PAK names share a region word (hair, jacket, shoes, ...);
    * every target is skinned to the same joint map;
    * the destination is a non-cloth PAK whose material has an alpha slot;
    * among those, the game's look table says which part it lists last.

    When any fact is missing, returns None and the build keeps the old
    per-target layout. Returns dict(part, mesh, members, verts, source_verts,
    simplified) where `members` are the targets to hide (destination excluded).
    """
    if len(targets) < 2:
        return None
    fps = [geometry_fingerprint(t) for t in targets]
    counts = {}
    for fp in fps:
        counts[fp] = counts.get(fp, 0) + 1
    if len(counts) < 2 or min(counts.values()) < 2:
        return None
    paks = [str((t.get("extras") or {}).get("source_pak") or "") for t in targets]
    region = region_token(paks)
    if not region:
        return None
    joint_maps = [t.get("joint_map") for t in targets]
    joint_map = joint_maps[0]
    for other in joint_maps[1:]:
        if joint_map is None and other is None:
            continue
        if (joint_map is None or other is None
                or other.shape != joint_map.shape
                or not np.array_equal(other, joint_map)):
            return None
    # Word match, not a substring: "hair" must not pull in an unrelated
    # "haircloth" part. Only targets of this region belong to the merge.
    inside = [t for t in targets if region in _name_words(str(
        (t.get("extras") or {}).get("source_pak") or ""))]
    if not inside:
        return None
    fp_by_id = {id(t): fp for t, fp in zip(targets, fps)}
    inside_ids = {id(t) for t in inside}
    inside_fps = {fp_by_id[i] for i in inside_ids}
    members = [t for t in targets
               if id(t) in inside_ids or fp_by_id[id(t)] in inside_fps]

    by_pak = {}
    for t in members:
        pak = str((t.get("extras") or {}).get("source_pak") or "")
        by_pak.setdefault(pak, []).append(t)
    candidates = []
    for pak, meshes in by_pak.items():
        low = min(meshes, key=lambda m: int(
            (m.get("extras") or {}).get("source_submesh", 0)))
        extras = low.get("extras") or {}
        try:
            data = pak_data_of(pak)
            if has_cloth_item(data):
                continue
            material = _material_of_submesh(
                data, int(extras.get("source_submesh", 0)), log=log)
        except Exception as ex:
            log("%s: merge check skipped (%s: %s)"
                % (pathlib.Path(pak).name, type(ex).__name__, ex))
            continue
        if material_has_alpha(data, material, log=log):
            candidates.append(low)
    if not candidates:
        log("merge not used: no %s part is a drawn, non-cloth part with an "
            "alpha material" % region)
        return None

    names = {}
    for candidate in candidates:
        names.setdefault(part_name(candidate), candidate)
    if len(candidates) == 1:
        destination = candidates[0]
    else:
        winner = look_last_part(look_table, names, log=log) \
            if look_table is not None else None
        destination = names.get(winner) if winner else None
        if destination is None:
            # Picking one by file order would put the mesh into a part the
            # game may never draw. Keep the old layout instead.
            log("merge not used: %d alpha parts (%s) and the look order does "
                "not name one" % (len(candidates), ", ".join(sorted(names))))
            return None

    # Only the halves of THIS part are concatenated. An export may also carry
    # a different part (shoes, jacket, ...); its geometry belongs to its own
    # PAK and must not be glued into the hair mesh.
    seen, representatives = set(), []
    for t in members:
        fp = fp_by_id[id(t)]
        if fp not in seen:
            seen.add(fp)
            representatives.append(t)
    prims = [p for t in representatives for p in (t.get("prims") or [])]
    try:
        pos, uv0, uv1, joints, weights, indices = merge_prims(prims)
    except ValueError as ex:
        log("merge not used: the halves carry different vertex shapes (%s)" % ex)
        return None
    # The halves duplicate their boundary vertices (the 65 536 split); weld
    # them before thinning — one seam vertex, and often no QEM needed at all.
    welded = 0
    if weld_seams:
        pos, uv0, uv1, joints, weights, indices, welded = weld_vertices(
            pos, uv0, uv1, joints, weights, indices)
    source_verts = int(pos.shape[0])
    simplified = False
    if source_verts > 65536:
        import mesh_lod as ML
        try:
            pos, uv0, uv1, joints, weights, indices, _info = ML.simplify(
                pos, uv0, uv1, joints, weights, indices, 65536 - 512)
            if len(pos) > 65536:
                pos, uv0, uv1, joints, weights, indices, _info = ML.simplify(
                    pos, uv0, uv1, joints, weights, indices, 65536 - 512,
                    method="cluster")
            if len(pos) > 65536:
                raise ValueError("%d vertices remain after thinning" % len(pos))
        except Exception as ex:
            log("merge not used: %d vertices do not fit 16-bit indices (%s)"
                % (source_verts, ex))
            return None
        prims = [dict(pos=pos, uv0=uv0, uv1=uv1, joints=joints,
                      weights=weights, indices=indices)]
        simplified = True
    extras = destination.get("extras") or {}
    mesh = dict(name="merged %s" % part_name(destination), prims=prims,
                joint_map=joint_map, extras=extras)
    rest = [t for t in members if t is not destination]
    log("merge: %d target(s) of %s -> one %d-vertex mesh in %s sub %d%s%s; "
        "%d other target(s) will be hidden"
        % (len(members), part_name(destination), int(len(pos)),
           pathlib.Path(str(extras.get("source_pak"))).name,
           int(extras.get("source_submesh", 0)),
           " (thinned from %d)" % source_verts if simplified else "",
           ", %d seam vertices welded" % welded if welded else "",
           len(rest)))
    return dict(part=part_name(destination), mesh=mesh, members=rest,
                verts=int(len(pos)), source_verts=source_verts,
                simplified=simplified)


def related_region_paks(game_root, pak_names, cache_dir=None, log=print):
    """Look-specific PAKs of the same region that the export does NOT cover.

    10.11 (owner report: "Ellie's hair did not disappear"): the game composes
    a look from the BASE outfit's parts AND the skin descriptor's own parts.
    A hair mod that only rewrites the five base PAKs leaves every look's own
    hair PAK vanilla — Grace's hair is drawn on top of Ellie's original hair.
    The look table (characters.bin via character_variants) is the game's own
    data, so the extra PAKs are measured, never guessed. Returns
    (sorted names, region token); an empty list means nothing can be proven.
    """
    region = region_token(pak_names)
    if not region:
        return [], None
    try:
        import settings as S
        import search_index as SI
        import character_variants as CV
        cache = pathlib.Path(cache_dir) if cache_dir else pathlib.Path(S.ensure_dirs()["cache"])
        index = SI.load(cache)
        if not index:
            # Headless builds without TLOUKIT_DATA_DIR resolve state to
            # src/TLOUKIT_Data. The portable install keeps its index beside
            # the app, so look there before giving up — never guess a drive.
            portable = (pathlib.Path(__file__).resolve().parents[2]
                        / "TLOUKIT_Data" / "Cache")
            if portable != cache and portable.is_dir():
                index = SI.load(portable)
        if not index:
            log("related PAK scan skipped: no content index in %s" % cache)
            return [], region
        if not CV.load_from_game(game_root, index, str(cache)):
            log("related PAK scan skipped: the game look table could not be read")
            return [], region
        targets = {pathlib.Path(str(n)).name.casefold() for n in pak_names}
        # The first token of a PAK name is the character. A look may also
        # reference another character's part; hiding that would be wrong.
        character = re.split(r"[-_.]", pathlib.Path(str(pak_names[0])).stem.lower())[0]
        related = set()
        for variant in CV.variants(only_verified=False):
            paths = [pathlib.Path(p.path).name.casefold() for p in variant.paks]
            if not any(t in paths for t in targets):
                continue
            for p in paths:
                if (p not in targets and p.endswith(".pak")
                        and p.startswith(character) and region in p
                        and not p.endswith("-skel.pak")):
                    related.add(p)
        return sorted(related), region
    except Exception as ex:
        log("related PAK scan failed (%s: %s); building only the export's PAKs"
            % (type(ex).__name__, ex))
        return [], region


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


def hide_submesh_families(pak_data, indices, keep=(), log=print, label=""):
    """Zero `indices` and their whole LOD families, keeping `keep`.

    A part ships one submesh per LOD and the game falls back to LODShape1..3
    when the camera pulls back, so hiding only LOD0 brings the old part back.
    A target outside every family can still be hidden on its own; a pak whose
    families differ in size gets that honest fallback for all of them.
    Returns (pak bytes, [hidden (index, name)]).
    """
    import pak_patch as PP
    subs = PP.list_submeshes_from_bytes(pak_data)
    wanted = {int(i) for i in indices}
    keep = {int(i) for i in keep}
    families = _lod_families(subs)
    by_index = {index: position for position, members in families.items()
                for index in members}
    if families:
        positions = {by_index[i] for i in wanted if i in by_index}
        hide = {i for i, _name, nv, _ni in subs
                if nv and by_index.get(i) in positions and i not in keep}
        hide |= {i for i in wanted - set(by_index) if i < len(subs)} - keep
    else:
        hide = {i for i in wanted if i < len(subs)} - keep
        if hide:
            log("%sthis pak's LOD groups have different sizes — only the named "
                "submeshes themselves are hidden"
                % (label + ": " if label else ""))
    if not hide:
        return pak_data, []
    return PP.hide_submeshes_bytes(pak_data, indices=sorted(hide))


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
              hide_unreplaced=False, hide_related=False,
              drop_cloth=False, only_drawn=False, weld_seams=True,
              alpha_curve=None,
              progress=None, cancel=None):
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
    single-target.     `material` is ambiguous with several targets and refused.

    `drop_cloth` removes the cloth-simulation attachment of the replaced cloth
    parts from the game's look table (`bin/dc1/look2/characters.bin`) and ships
    the patched table in the mod. Without it a cloth part keeps rendering its
    vanilla mesh no matter what the mod writes into its pak — the cloth
    simulation drives those vertices (verified in game 12.11: every edit inside
    `ellie-hair-cloth.pak` left the vanilla hairstyle untouched).

    `only_drawn` (opt-in, OFF by default) ships only the merged destination
    PAK plus the look table when a split part was merged. The other export
    PAKs are already silenced by `nv=ni=0`, so this changes the file list,
    not the geometry. It is the exact shape of the in-game-proven
    `FIX_CLOTH_3` mod and never adds files outside the export.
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
    cloth_paks = []
    entry_by_key = {}
    replaced_by_pak = {}
    sorted_paks = sorted(groups)
    region = region_token(sorted_paks)

    # Open every PAK once: the merge planner has to read the cloth item and
    # the material of each candidate, and the build loop must not read them a
    # second time.
    pak_cache = {}

    def pak_of(name):
        key = str(name).casefold()
        if key not in pak_cache:
            pak_cache[key] = find_pak(game_root, name, log=log)
        return pak_cache[key]

    look_table = read_look_table(game_root, log=log)
    merge = plan_merged_part(targets, lambda name: pak_of(name)[1],
                             look_table=look_table, log=log,
                             weld_seams=weld_seams)
    merged_mesh = (merge or {}).get("mesh")
    merge_keys = {_plan_key(t["extras"]) for t in (merge or {}).get("members", [])}
    if merged_mesh is not None:
        merge_keys.add(_plan_key(merged_mesh["extras"]))

    # One written copy per distinct mesh. The add-on duplicates the mesh for
    # every part it covers, and every copy would be drawn in the same place.
    # Targets the merge planner claims are written by that plan or hidden.
    unique_by_pak = {
        name: unique_geometry([t for t in groups[name]
                               if _plan_key(t["extras"]) not in merge_keys])
        for name in sorted_paks}
    written_by_pak = {}
    for name in sorted_paks:
        written = [mesh for mesh, _copies in unique_by_pak[name]]
        if merged_mesh is not None and \
                str(merged_mesh["extras"].get("source_pak")).casefold() == name.casefold():
            written.insert(0, merged_mesh)
        written_by_pak[name] = written
    total_written = sum(len(written) for written in written_by_pak.values())
    for pak_no, pak_name in enumerate(sorted_paks):
        unique = unique_by_pak[pak_name]
        written = written_by_pak[pak_name]
        copies = [mesh for _mesh, duplicates in unique for mesh in duplicates]
        report(3 + 40 * pak_no // max(len(groups), 1), "Locating %s…" % pak_name)
        pak_path, pak_data = pak_of(pak_name)
        found[pak_name] = pak_path
        # 2026-11-12: a cloth-simulated part is driven by the game's cloth
        # simulation, not by the submesh we rewrite. The build still writes the
        # geometry (the file is valid either way), but the modder must know
        # before launching the game that this part may keep its vanilla mesh.
        try:
            cloth = has_cloth_item(pak_data)
        except Exception as ex:
            cloth = False
            log("%s: cloth check skipped (%s: %s)" % (pak_name, type(ex).__name__, ex))
        if cloth:
            cloth_paks.append(pak_name)
            log("%s carries a cloth-simulation item — the game's cloth "
                "simulation drives this part, so a replacement written here "
                "may not be visible in game" % pak_name)
        for ti, mesh in enumerate(written):
            _check_cancel(cancel)
            submesh = int(mesh["extras"].get("source_submesh", 0))
            log("target %d/%d: %s submesh %d"
                % (sum(len(written_by_pak[k]) for k in sorted_paks[:pak_no]) + ti + 1,
                   total_written, pak_name, submesh))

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
        if merge is not None:
            # The merged plan puts the whole part in one drawn submesh; every
            # other target of the group — and its LOD family — must go silent,
            # or the game keeps drawing a half in a non-alpha material.
            hide = [int(t["extras"].get("source_submesh", 0))
                    for t in merge["members"]
                    if str(t["extras"].get("source_pak")).casefold() == pak_name.casefold()]
            if hide:
                pak_data, hidden = hide_submesh_families(
                    pak_data, hide,
                    keep={int(m["extras"].get("source_submesh", 0)) for m in written},
                    log=log, label=pak_name)
                stats.setdefault("merged_hidden", {})[pak_name] = hidden
                log("%s: %d merged target(s) and their LODs hidden"
                    % (pak_name, len(hidden)))
        if copies:
            # Zeroing nv/ni is the game's own way of dropping a submesh, and it
            # is the only honest option here: the copies are byte-identical, so
            # keeping any of them would draw the same triangles again. The whole
            # part goes, not just LOD0 — otherwise the game falls back to
            # LODShape1..3 of the same part and the old hair returns as soon as
            # the camera pulls back.
            pairs = []
            for mesh, duplicates in unique:
                keep = int(mesh["extras"].get("source_submesh", 0))
                pairs.extend((int(dup["extras"].get("source_submesh", 0)), keep)
                             for dup in duplicates)
            written_subs = {int(m["extras"].get("source_submesh", 0))
                            for m in written}
            pak_data, hidden = hide_submesh_families(
                pak_data, [i for i, _keep in pairs], keep=written_subs,
                log=log, label=pak_name)
            stats.setdefault("duplicates", {})[pak_name] = pairs
            log("%s: the export repeats the same mesh — %d copy(ies) hidden "
                "across their LODs, %d written: %s"
                % (pak_name, len(hidden), len(unique),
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

    if merge is not None:
        stats["merged"] = dict(
            part=merge["part"],
            destination="%s|%d" % (str(merged_mesh["extras"].get("source_pak")),
                                   int(merged_mesh["extras"].get("source_submesh", 0))),
            targets=len(merge["members"]) + 1,
            verts=merge["verts"], source_verts=merge["source_verts"],
            simplified=bool(merge["simplified"]))

    if textures or per_target_plans:
        report(80, "Applying material changes…")
        import pak_texture as PT
    for pak_name in sorted(groups):
        pak_path = found[pak_name]
        pak_data = new_paks[pak_path]
        written = written_by_pak[pak_name]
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
                    shared_ok=target_materials, alpha_curve=alpha_curve)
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

    # 10.11: a look is the BASE outfit plus the skin's own parts. Replacing
    # only the export's PAKs leaves each look's own hair/jacket PAK vanilla,
    # so the original part is still drawn together with the replacement.
    # Those PAKs come from the game's look table, and only submeshes whose
    # name carries the same region token are hidden — never the whole file
    # (the head PAK, for example, also holds the face).
    #
    # 12.11: OFF by default. The export's PAK list is the contract: a mod
    # must not silently gain files the modder never exported. Three 14-PAK
    # hair mods built with this ON lost the replacement geometry in game,
    # while the 5-PAK export-only mod drew it. The switch stays available
    # for an explicit "replace this part in every look" decision.
    related_entries = []
    if hide_related:
        import pak_patch as PP
        region_paks, region = related_region_paks(game_root, sorted(groups), log=log)
        for pak_name in region_paks:
            _check_cancel(cancel)
            try:
                pak_path, data = find_pak(game_root, pak_name,
                                          log=lambda *_a: None)
                subs = PP.list_submeshes_from_bytes(data)
                hide = [i for i, name, nv, _ni in subs
                        if nv and region in name.lower()]
                if not hide:
                    log("%s: no %s submeshes found — left untouched"
                        % (pak_name, region))
                    continue
                data, hidden = PP.hide_submeshes_bytes(data, indices=hide)
                related_entries.append((pak_path, data))
                stats.setdefault("related_hidden", {})[pak_name] = len(hidden or hide)
                log("%s: hid %d other-look %s submesh(es)"
                    % (pak_name, len(hidden or hide), region))
            except Exception as ex:
                log("%s: could not hide other-look parts (%s: %s) — left "
                    "untouched" % (pak_name, type(ex).__name__, ex))
        stats["related_paks"] = sorted(region_paks)

    _check_cancel(cancel)
    report(92, "Packing PSARC…")
    cloth_entries = []
    if drop_cloth:
        # The pak of a cloth part is not what draws it — the look's cloth
        # binding is. Drop that binding so the vanilla mesh stops rendering.
        # The look table also binds parts this export does not ship (a hair
        # mod that only rewrites `-tucked` still has to unbind `hair-cloth`),
        # so it is read even when the mod carries no cloth PAK at all.
        try:
            names = cloth_bindings(cloth_paks, look_table, sorted_paks, log=log)
        except Exception as ex:
            log("look table could not be read (%s: %s) — only the export's "
                "cloth PAK(s) can be unbound" % (type(ex).__name__, ex))
            names = cloth_bindings(cloth_paks, None, sorted_paks, log=log)
        if look_table is not None and names:
            try:
                patched, dropped = drop_cloth_attachments(look_table, names, log=log)
                if dropped:
                    cloth_entries.append((LOOK_TABLE_MOD_PATH, patched))
                    stats["cloth_dropped"] = [list(d) for d in dropped]
                    log("look table patched: %d cloth attachment(s) dropped — "
                        "the vanilla mesh of those parts will not render"
                        % len(dropped))
                else:
                    log("no look attaches %s as cloth — look table left untouched"
                        % ", ".join(names))
            except Exception as ex:
                log("could not patch the look table (%s: %s) — the cloth part(s) "
                    "will keep rendering their vanilla mesh"
                    % (type(ex).__name__, ex))
        elif names:
            log("look table unavailable — %s will keep rendering its vanilla "
                "mesh" % ", ".join(names))
    pak_entries = [(found[pak_name], new_paks[found[pak_name]])
                   for pak_name in sorted(groups)]
    if only_drawn and merge is not None:
        # 13.11: the proven hair recipe ships ONE pak plus the look table.
        # Every other export PAK is already silent (nv=ni=0), so leaving it
        # out changes only the file list, never the geometry. Opt-in, OFF by
        # default: the export's PAK list stays the contract otherwise.
        drawn = pathlib.Path(str(
            merged_mesh["extras"].get("source_pak") or "")).stem.casefold()
        kept = [e for e in pak_entries
                if pathlib.Path(e[0]).stem.casefold() == drawn]
        left_out = [pathlib.Path(e[0]).name for e in pak_entries
                    if pathlib.Path(e[0]).stem.casefold() != drawn]
        if kept:
            pak_entries = kept
            related_entries = []
            stats["only_drawn"] = dict(
                kept=[pathlib.Path(e[0]).name for e in kept],
                left_out=left_out)
            log("only the drawn PAK is shipped (%s); %d other PAK(s) left "
                "out — their geometry was already hidden"
                % (", ".join(pathlib.Path(e[0]).name for e in kept),
                   len(left_out)))
    image = W.build_psarc(pak_entries + related_entries + cloth_entries)
    blob = W.wrap_dsar(image, codec="lz4")
    _check_cancel(cancel)
    _check_cancel(cancel)
    out = _atomic_write(out_path, blob, log=log)
    stats.update(mod=str(out), mod_bytes=len(blob),
                 pak=", ".join(e[0] for e in pak_entries))
    if cloth_paks:
        stats["cloth_paks"] = sorted(cloth_paks)
        log("cloth-simulated part(s) in this mod: %s — the game's cloth "
            "simulation drives them, so their vanilla mesh may keep rendering"
            % ", ".join(sorted(cloth_paks)))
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


def read_mod_entries(mod_path):
    """A built mod (.psarc, DSAR-wrapped) as [(entry name, bytes)] — ALL entries.

    A mod is not only paks: FIX_CLOTH_3 ships `bin/dc1/look2/characters.bin`
    (the look table that unbinds the vanilla hair). Rebuilding a mod from a
    pak-only list silently drops such entries and reverts the looks they
    patch — 14.11 owner report. Anything that writes a mod back must use
    this, not read_mod_paks.
    """
    from archive_io import Archive
    a = Archive(str(mod_path))
    try:
        out = []
        for name in a.names():
            e = a.entry(name)
            out.append((name, e.read(0, e.size)))
    finally:
        a.close()
    return out


def read_mod_paks(mod_path):
    """A built mod as [(entry name, pak bytes)] — .pak entries only.

    Display/inspection helper. NEVER rebuild a mod from this list: it drops
    every non-pak entry (see read_mod_entries).
    """
    out = [(name, data) for name, data in read_mod_entries(mod_path)
           if name.lower().endswith(".pak")]
    if not out:
        raise ValueError("%s contains no .pak entries" % pathlib.Path(mod_path).name)
    return out


def write_mod_paks(out_path, entries):
    """Pack [(entry name, pak bytes)] back into a DSAR-wrapped .psarc."""
    image = W.build_psarc(entries)
    blob = W.wrap_dsar(image, codec="lz4")
    out = _atomic_write(out_path, blob)
    return out, len(blob)


def edit_mod_param(mod_path, out_path, material_needle, param_name, values,
                   log=print):
    """Change one float parameter of one material inside a built mod.

    Same-size in-place write: the PAK keeps its page layout, and every byte
    outside the value words stays identical — geometry, textures and all other
    materials are untouched, the same contract as edit_mod_texture.
    `material_needle` matches the material path string; among the matches the
    one that actually carries `param_name` wins. Returns a small info dict.
    """
    entries = read_mod_entries(mod_path)
    import material_params as MP
    hit = None
    for name, pak_data in entries:
        try:
            view = MP.view_over_bytes(pak_data)
        except Exception:
            continue
        for row in view.bindings():
            material = str(row.get("material", ""))
            if material_needle.casefold() not in material.casefold():
                continue
            loc = MP.locate_param(view, row["material_addr"], param_name)
            if loc is None:
                continue
            hit = (name, pak_data, loc, material)
            break
        if hit:
            break
    if hit is None:
        raise ValueError("no material matching %r with parameter %r in the mod"
                         % (material_needle, param_name))
    name, pak_data, loc, material = hit
    if loc["count"] != len(values):
        raise ValueError("parameter %r holds %d value(s), %d given"
                         % (param_name, loc["count"], len(values)))
    new_values = [float(v) for v in values]
    new_words = struct.pack("<%df" % loc["count"], *new_values)
    addr = loc["addr"]
    new_pak = pak_data[:addr] + new_words + pak_data[addr + len(new_words):]
    # A same-size patch must change exactly the value words and nothing else.
    if (new_pak[:addr] != pak_data[:addr]
            or new_pak[addr + len(new_words):] != pak_data[addr + len(new_words):]):
        raise RuntimeError("parameter patch touched bytes outside the value")
    new_entries = [(n, new_pak if n == name else p) for n, p in entries]
    out, blob_len = write_mod_paks(out_path, new_entries)
    log("parameter %r of %s: %s -> %s (in %s)"
        % (param_name, material, loc["values"], new_values, name))
    return dict(entry=name, material=material, param=param_name,
                old=loc["values"], new=new_values,
                mod=str(out), mod_bytes=blob_len)


def edit_mod_texture(mod_path, out_path, needle, png, size=None, log=print):
    """Swap one texture inside a built mod; the geometry stays untouched.

    `needle` matches a texture path inside any pak of the mod (the first pak
    that has it wins). The texture gets a fresh key, exactly as in a build,
    so the dictionary master still cannot shadow it. Non-pak entries (a look
    table, for one) are carried over — read_mod_entries, never read_mod_paks.
    """
    entries = read_mod_entries(mod_path)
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
