"""PakAdapter (M1, read-only): inventory + submesh/material census for Joel PAKs.
Reuses vendored Low pak parser. No geometry/texture export here (M3/M4, explicit status).
"""
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from vendor import pak_low as PAK  # noqa: E402
from vendor import pak_geo_low as GEO  # noqa: E402

def inventory(pak_path: pathlib.Path) -> dict:
    pk = PAK.Pak(pak_path)
    pk.parse_header()
    pk.scan_res_items()
    from collections import Counter
    tc = Counter(t for t, _s, _o, _n in pk.res_items)
    vram = {}
    try:
        # scan_vram lives in extract_textures, not vendored; do local census via res_items
        vram_count = sum(1 for t, _s, _o, _n in pk.res_items if t == "VRAM_DESC")
    except Exception:
        vram_count = 0
    try:
        subs = GEO.parse_submeshes_192(pk)
    except Exception as ex:
        subs = []
        sub_err = str(ex)
    else:
        sub_err = ""
    lod0 = [s for s in subs if "LODShape0" in s.get("name", "")]
    return {
        "file": pak_path.name, "bytes": pak_path.stat().st_size,
        "res_types": {k: int(v) for k, v in tc.items()},
        "vram_desc": int(vram_count),
        "submeshes": len(subs), "lod0": len(lod0),
        "submesh_error": sub_err,
        "note": "M1 read-only inventory. GLB/texture export: see Format Matrix (M3/M4).",
    }
