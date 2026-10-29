"""PAK capability detection (read-only, honest statuses).
Uses the vendored PROVEN ASTRA decoder classes (no second parser):
- header magic 0xA79, GEOMETRY_1 v57, 192-byte submesh descriptor layout;
- anything else -> Unsupported with a precise reason (never silent reinterpretation).
"""
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "vendor"))
from vendor import astra_convert as AC  # noqa: E402  (needs numpy; bundled)

SUPPORTED_MAGIC = 0xA79
SUPPORTED_GEO_VERSION = 57

# 2026-10-26 review: header-only probe for archive members.
# The vendored AC.Pak reads the whole file (astra_convert.py:26 `read_bytes()`),
# which is fine for one mesh PAK but wasteful for a whole-archive export: a
# sp-common.psarc selection holds 4060 .pak / 30.1 GiB, including eleven
# texturedict3 PAKs (18.8 GiB) that can never yield a mesh. Classifying a PAK
# from its page table and item type strings lets the export skip those files
# before staging instead of copying and parsing 30 GiB.
#
# Layout facts proven on the shipped data (2026-10-26):
#   * page record = (start, size, flags); items hang off the page start;
#   * the 16-byte item record holds a u32 page-relative offset at +8;
#   * the item struct (name u64, type u64) and its strings sit near the page
#     END, not at the page start, so a fixed prefix window is not enough;
#   * a PAK is only "no geometry" when EVERY page was parsed completely.
MAX_PAGES = 4096                 # plausibility bound for a corrupt header
MAX_PAGE_READ = 8 * 1024 * 1024  # per-page read cap; bigger pages stay unparsed
_GEO_TYPE = "GEOMETRY_1"
_SKEL_TYPE = "JOINT_HIERARCHY"
DICT_MAGIC = 0x10A79             # texturedict3 container; AC.Pak rejects it


def probe_entry(reader) -> dict:
    """Classify an archive member from its headers only.

    `reader` is any random-access member reader with `.read(offset, size)` and
    `.size` (archive_io readers). Returns:
      {"ok": True,  "has_geometry": bool, "has_skeleton": bool, "types": [...]}
      {"ok": False, "reason": str}     -> caller must NOT treat it as droppable

    Fail-safe by design: a page that cannot be parsed completely returns
    ok=False, so the export keeps the PAK and reports it honestly instead of
    silently dropping a possible mesh resource. Parsing stops at the first
    GEOMETRY_1 page, so geometry PAKs cost one page, not the whole file.
    """
    import struct
    try:
        size = int(getattr(reader, "size", 0) or 0)
    except Exception:
        size = 0
    if size < 44:
        return {"ok": False, "reason": "file too small for PAK header"}
    head = reader.read(0, 44)
    if not head or len(head) < 44:
        return {"ok": False, "reason": "short read on PAK header"}
    magic = struct.unpack_from("<I", head, 0)[0]
    if magic == DICT_MAGIC:
        # Known texture-dictionary container: not a mesh PAK by construction,
        # and AC.Pak refuses it, so nothing can be exported from it.
        return {"ok": True, "types": [], "has_geometry": False, "has_skeleton": False,
                "container": "texturedict"}
    if magic != SUPPORTED_MAGIC:
        return {"ok": False, "reason": f"unsupported PAK header magic 0x{magic:X}"}
    h = struct.unpack_from("<11I", head, 0)
    npages, ptab = h[4], h[5]
    if not (0 < npages <= MAX_PAGES) or ptab < 44 or ptab + 12 * npages > size:
        return {"ok": False, "reason": "implausible page table"}
    pbuf = reader.read(ptab, 12 * npages)
    if not pbuf or len(pbuf) < 12 * npages:
        return {"ok": False, "reason": "short read on page table"}
    types = set()
    for i in range(npages):
        start, psize, _flags = struct.unpack_from("<III", pbuf, 12 * i)
        if start + 20 > size:
            return {"ok": False, "reason": "page start outside the file"}
        head20 = reader.read(start, 20)
        if not head20 or len(head20) < 20:
            return {"ok": False, "reason": "short read on page header"}
        n = struct.unpack_from("<H", head20, 18)[0]
        if n == 0:
            continue
        # Item structs and their strings live at the page tail, so the page is
        # read whole (capped). A larger page stays unparsed -> fail-safe keep.
        span = psize if 20 <= psize <= size - start else size - start
        span = min(span, MAX_PAGE_READ, size - start)
        if 20 + 16 * n > span:
            return {"ok": False, "reason": "item table outside the page"}
        blk = reader.read(start, span)
        if not blk or len(blk) < span:
            return {"ok": False, "reason": "short read on page"}
        for k in range(n):
            item_off = struct.unpack_from("<I", blk, 20 + k * 16 + 8)[0]
            if item_off + 16 > len(blk):
                return {"ok": False, "reason": "item record outside the page"}
            _name_off, type_off = struct.unpack_from("<QQ", blk, item_off)
            if type_off >= len(blk):
                return {"ok": False, "reason": "item type outside the page"}
            end = blk.find(b"\0", type_off)
            if end < 0:
                return {"ok": False, "reason": "unterminated item type string"}
            types.add(blk[type_off:end].decode("utf8", "replace"))
        if _GEO_TYPE in types:
            # Geometry found: nothing else can change the decision, and the
            # remaining pages may be the bulk of the file.
            return {"ok": True, "types": sorted(types),
                    "has_geometry": True, "has_skeleton": _SKEL_TYPE in types,
                    "partial": True}
    return {"ok": True, "types": sorted(types),
            "has_geometry": _GEO_TYPE in types,
            "has_skeleton": _SKEL_TYPE in types}


def probe(pak_path: pathlib.Path) -> dict:
    """Return capability dict; never raises (errors become status fields)."""
    p = pathlib.Path(pak_path)
    try:
        size = p.stat().st_size
    except OSError as ex:
        return {"file": p.name, "supported": False, "status": "Unknown",
                "reason": f"unreadable file: {ex}", "bytes": 0}
    try:
        with p.open("rb") as fh:
            data = fh.read(44)
    except OSError as ex:
        return {"file": p.name, "supported": False, "status": "Unknown",
                "reason": f"read failed: {ex}", "bytes": size}
    if len(data) < 44:
        return {"file": p.name, "supported": False, "status": "Unsupported",
                "reason": "file too small for PAK header", "bytes": size}
    import struct
    magic = struct.unpack_from("<I", data, 0)[0]
    if magic == DICT_MAGIC:
        # 2026-10-26 review: classify the dictionary container without reading
        # 1.9 GiB into memory just to reject it (nine such PAKs in sp-common).
        return {"file": p.name, "supported": False, "status": "Unsupported",
                "reason": "texture dictionary container (magic 0x10A79); not a mesh PAK",
                "bytes": size, "container": "texturedict"}
    if magic != SUPPORTED_MAGIC:
        return {"file": p.name, "supported": False, "status": "Unsupported",
                "reason": f"unsupported PAK header magic 0x{magic:X} (need 0x{SUPPORTED_MAGIC:X}); "
                          "not the observed TLOU2 layout", "bytes": size}
    try:
        pak = AC.Pak(p)
    except Exception as ex:
        return {"file": p.name, "supported": False, "status": "Unsupported",
                "reason": f"header parse failed: {type(ex).__name__}: {ex}", "bytes": size}
    types = sorted({i["type"] for i in pak.items})
    has_skel = any(i["type"] == "JOINT_HIERARCHY" for i in pak.items)
    has_geo = any(i["type"] == "GEOMETRY_1" for i in pak.items)
    if not has_geo:
        kind = "skeleton-only" if has_skel else "no-geometry"
        return {"file": p.name, "supported": kind == "skeleton-only",
                "status": "Supported" if kind == "skeleton-only" else "Unsupported",
                "reason": ("skeleton-only resource (exports skeleton GLB)" if kind == "skeleton-only"
                           else "no GEOMETRY_1 resource in PAK; raw extract only"),
                "bytes": size, "res_types": types, "has_skeleton": has_skel,
                "has_geometry": False}
    # geometry present: full decode check via the proven meshes() path
    try:
        meshes = pak.meshes()
    except Exception as ex:
        msg = str(ex)
        if isinstance(ex, AssertionError) and msg.strip() == "(1, 1)":
            reason = ("unsupported skin descriptor flags (version=1, unknown=1); the currently "
                      "validated ASTRA parser only accepts unknown=0. Kept Unsupported until this "
                      "weight layout is independently decoded and validated.")
        elif "GEOMETRY_1" in msg or "version" in msg.lower() or "assert" in msg.lower():
            reason = (f"unsupported GEOMETRY layout ({type(ex).__name__}: {msg[:160]}); "
                      f"need v{SUPPORTED_GEO_VERSION}/192-byte descriptors")
        else:
            reason = f"geometry decode failed: {type(ex).__name__}: {msg[:160]}"
        return {"file": p.name, "supported": False, "status": "Unsupported",
                "reason": reason, "bytes": size, "res_types": types,
                "has_skeleton": has_skel, "has_geometry": True}
    lods = sorted({m["lod"] for m in meshes})
    skinned = sum(1 for m in meshes if m["weights"] is not None)
    static = len(meshes) - skinned
    max_inf = 0
    bone_counts = set()
    for m in meshes:
        if m["weights"] is not None:
            max_inf = max(max_inf, int(m["weights"].shape[1]))
            try:
                bone_counts.add(int(m["bone_count"]))
            except (KeyError, TypeError, ValueError):
                pass
    return {"file": p.name, "supported": True, "status": "Supported",
            "reason": f"GEOMETRY_1 v{SUPPORTED_GEO_VERSION} layout; "
                      f"{len(meshes)} submeshes / LODs {lods} / skinned {skinned} / static {static}",
            "bytes": size, "res_types": types, "has_skeleton": has_skel,
            "has_geometry": True, "submeshes": len(meshes), "lods": lods,
            "skinned": skinned, "static": static, "max_influences": max_inf,
            "bone_counts": sorted(bone_counts),
            "uv_layers": sorted({u for m in meshes for u in m["uvs"]})}
