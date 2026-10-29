"""Audit physical-character.fx material parameters and texture bindings in a raw TLOU2 PAK.

Usage:
  python material_semantics_audit.py ellie-arms.pak [audit.json]

This opens an already-extracted .pak directly. It does not require an outer PSARC/DSAR
container. It enumerates material structs referenced by fixups to the physical-character.fx
shader string, resolves each parameter name/value pointer, and resolves texture slot keys.
BC4 primary roughness textures are decoded directly to obtain mip-0 stats. Other formats
are reported but not decoded by this small research script. No parameter meaning/formula is
inferred.
"""
from __future__ import annotations
import json
import struct
import sys
from pathlib import Path
import numpy as np
from texture_format import PakView

class FileReader:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.file = self.path.open("rb")
        self.size = self.path.stat().st_size
    def read(self, offset: int, size: int) -> bytes:
        if offset < 0 or size < 0 or offset + size > self.size:
            raise ValueError(f"read outside source: {offset:#x}+{size:#x}/{self.size:#x}")
        self.file.seek(offset)
        data = self.file.read(size)
        if len(data) != size:
            raise ValueError("short read")
        return data
    def close(self):
        self.file.close()

def decode_bc4_mip0(raw: bytes, width: int, height: int) -> np.ndarray:
    """Decode unsigned BC4/R8 mip0, honoring the observed zero-padded row layout."""
    bw, bh = (width + 3) // 4, (height + 3) // 4
    # Observed 64-wide BC4 TLOU2 PAKs use 256-byte pitch for a 128-byte logical row.
    if width == 64 and height in (64, 128) and len(raw) >= 256 * bh:
        chunks = [raw[i * 128:(i + 1) * 128] for i in range(2 * bh)]
        if all(not any(c) for c in chunks[1::2]) and any(any(c) for c in chunks[::2]):
            raw = b"".join(chunks[::2])
    need = bw * bh * 8
    if len(raw) < need:
        raise ValueError(f"BC4 mip0 requires {need} bytes, got {len(raw)}")
    pixels = []
    for block_index in range(bw * bh):
        block = raw[block_index * 8:block_index * 8 + 8]
        a0, a1 = block[0], block[1]
        if a0 > a1:
            palette = [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
        else:
            palette = [a0, a1] + [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255]
        indices = int.from_bytes(block[2:8], "little")
        pixels.extend(palette[(indices >> (3 * i)) & 7] for i in range(16))
    return np.asarray(pixels, dtype=np.uint8).reshape(bh * 4, bw * 4)[:height, :width]

def find_physical_character_materials(view: PakView):
    """Find 304-byte material structs whose shader pointer resolves to physical-character.fx."""
    found = {}
    shader_bytes = b"physical-character.fx\0"
    for ptr_field, page_base in view.fix.items():
        try:
            target = view.unpack("Q", ptr_field)[0] + page_base
            if target < 0 or target + len(shader_bytes) > view.reader.size:
                continue
            if view.reader.read(target, len(shader_bytes)) != shader_bytes:
                continue
            mat = ptr_field - 8  # this pointer field is material + 8 (shader-name pointer)
            if mat not in view.fix:
                continue
            name = view.string(view.ptr(mat))
            shader = view.string(view.ptr(mat + 8))
            param_count, texture_count, name_count, fetch_count = view.unpack("4I", mat + 272)
            if shader != "physical-character.fx" or not (0 < param_count <= 256 and texture_count <= 256):
                continue
            # Validate key pointers before accepting a candidate material.
            param_table = view.ptr(mat + 24)
            tex_table = view.ptr(mat + 32)
            if param_table >= view.reader.size or (texture_count and tex_table >= view.reader.size):
                continue
            found[mat] = {
                "material_addr": mat, "material_full_name": name, "shader": shader,
                "parameter_count": param_count, "texture_count": texture_count,
                "name_count": name_count, "fetch_count": fetch_count,
            }
        except Exception:
            continue
    return [found[k] for k in sorted(found)]

def read_params(view: PakView, reader: FileReader, material: dict):
    mat = material["material_addr"]
    table = view.ptr(mat + 24)
    params = []
    for i in range(material["parameter_count"]):
        entry = table + 24 * i
        try:
            name = view.string(view.ptr(entry))
            value_addr = view.ptr(entry + 8)
            count = int(view.unpack("Q", entry + 16)[0])
            if not 0 < count <= 64:
                params.append({"name": name, "count": count, "values": [], "raw_u32": [], "status": "count_out_of_expected_range"})
                continue
            blob = reader.read(value_addr, 4 * count)
            raw = list(struct.unpack("<%dI" % count, blob))
            values = list(struct.unpack("<%df" % count, blob))
            suspicious = any(not np.isfinite(v) or abs(v) > 1e6 for v in values)
            params.append({"name": name, "count": count, "value_addr": value_addr,
                           "values_float32": values, "raw_u32_hex": [f"0x{x:08X}" for x in raw],
                           "float32_suspicious": bool(suspicious)})
        except Exception as exc:
            params.append({"name": "", "status": "read_error", "error": str(exc)})
    return params

def read_texture_slots(view: PakView, material: dict, textures_by_key: dict, reader: FileReader):
    mat = material["material_addr"]
    table = view.ptr(mat + 32)
    result = []
    for i in range(material["texture_count"]):
        e = table + 48 * i
        try:
            fetch_ptr, ndb_ptr, aux_ptr = view.ptr(e), view.ptr(e + 8), view.ptr(e + 24)
            fetch = view.string(fetch_ptr) if fetch_ptr else ""
            ndb = view.string(ndb_ptr) if ndb_ptr else ""
            key = view.unpack("Q", aux_ptr + 8)[0] if aux_ptr else 0
            t = textures_by_key.get(f"0x{key:016X}")
            row = {"slot_index": i, "fetch": fetch, "art_path": ndb,
                   "texture_key": f"0x{key:016X}", "vram_match": t}
            if t and t["format"] == "BC4" and "roughness" in (fetch + " " + ndb).lower():
                im = decode_bc4_mip0(reader.read(t["offset"], t["size"]), t["width"], t["height"])
                a = im.astype(np.float64) / 255.0
                row["mip0_stats"] = {
                    "decoder": "native unsigned BC4, padded-row handling copied from observed texture layout",
                    "width": int(t["width"]), "height": int(t["height"]),
                    "min": float(a.min()), "p05": float(np.quantile(a, .05)),
                    "median": float(np.median(a)), "mean": float(a.mean()),
                    "p95": float(np.quantile(a, .95)), "max": float(a.max()),
                    "unique_8bit_values": int(len(np.unique(im))),
                }
            result.append(row)
        except Exception as exc:
            result.append({"slot_index": i, "status": "read_error", "error": str(exc)})
    return result

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(2)
    src = Path(sys.argv[1])
    reader = FileReader(src)
    try:
        view = PakView(reader)
        textures = {t["key"]: t for t in view.textures()}
        materials = find_physical_character_materials(view)
        for material in materials:
            material["parameters"] = read_params(view, reader, material)
            material["textures"] = read_texture_slots(view, material, textures, reader)
            names = {p.get("name") for p in material["parameters"]}
            material["semantic_probe"] = {
                "roughness_parameter_names": sorted(n for n in names if n and "roughness" in n.lower()),
                "specular_parameter_names": sorted(n for n in names if n and "specular" in n.lower()),
                "roughness_range_parameters": sorted(n for n in names if n and "roughnessrange" in n.lower()),
                "roughness_texture_fetches": [t.get("fetch") for t in material["textures"] if "roughness" in t.get("fetch", "").lower()],
            }
        out = {"source_file": src.name, "material_shader_filter": "physical-character.fx",
               "materials_found": len(materials), "texture_descriptors_found": len(textures),
               "interpretation_note": "This audit reports stored names/values and decoded texture statistics. It does not infer shader formulas.",
               "materials": materials}
        target = Path(sys.argv[2]) if len(sys.argv) > 2 else src.with_name(src.stem + "-material-semantics-audit.json")
        target.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Found {len(materials)} physical-character.fx material(s); wrote {target}")
        for m in materials:
            rough = [t for t in m["textures"] if t.get("mip0_stats")]
            print(f"- {m['material_full_name'].split(',')[0]} @ {m['material_addr']:#x}: "
                  f"{m['parameter_count']} params, {m['texture_count']} textures, "
                  f"{len(rough)} decoded BC4 roughness map(s)")
            for t in rough:
                st = t["mip0_stats"]
                print(f"  {t['fetch']}: median={st['median']:.6f}, max={st['max']:.6f}, art={t['art_path']}")
    finally:
        reader.close()
if __name__ == "__main__":
    main()
