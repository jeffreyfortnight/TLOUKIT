"""Inspect Naughty Dog PAK material parameters with pointer fixups applied.

Usage:
    python probe_params_resolved.py ellie-arms.pak
    python probe_params_resolved.py ellie-arms.pak --out ellie-arms-material-params

The per-entry 24-byte record is read as:
    +0x00  relocatable pointer to the parameter-name string
    +0x08  relocatable pointer to parameter value bytes
    +0x10  u64 element count (community nd_pak.bt labels this numFloats)

The tool preserves raw words and offers an f32 interpretation. It does not
claim every entry is necessarily float-typed: the record itself has no explicit
per-parameter type tag, and suspicious f32 interpretations are flagged.
"""
from __future__ import annotations
import argparse
import csv
import json
import math
import struct
from pathlib import Path
from astra_convert import Pak

MAX_PARAMS = 4096
MAX_VALUES_PER_PARAM = 256


def read_materials(path: str | Path) -> list[dict]:
    pak = Pak(path)
    materials: list[dict] = []
    seen: set[int] = set()
    for item in pak.items:
        if item['type'] != 'GEOMETRY_1':
            continue
        geo = item['offset'] + 48
        _version, _foreground, submesh_count, _lods = pak.unpack('4I', geo)
        submeshes = pak.ptr(geo + 40)
        for i in range(submesh_count):
            desc = submeshes + 192 * i
            mat = pak.ptr(desc + 72)
            if not mat or mat in seen:
                continue
            seen.add(mat)
            try:
                material_name = pak.string(pak.ptr(mat)).split(',')[0]
            except Exception:
                material_name = f'<unresolved material @0x{mat:X}>'
            try:
                shader_name = pak.string(pak.ptr(mat + 8))
            except Exception:
                shader_name = '<unresolved shader>'
            param_count, texture_count, name_count, fetch_count = pak.unpack('4I', mat + 272)
            if param_count > MAX_PARAMS:
                raise ValueError(f'Implausible param_count={param_count} at 0x{mat:X}')
            param_table = pak.ptr(mat + 24)
            params = []
            for j in range(param_count):
                entry = param_table + 24 * j
                raw_name_offset, raw_value_offset, count = pak.unpack('3Q', entry)
                record = {
                    'index': j,
                    'entry_address': f'0x{entry:X}',
                    'raw_name_pointer_offset': f'0x{raw_name_offset:X}',
                    'name_address': None,
                    'name': None,
                    'raw_value_pointer_offset': f'0x{raw_value_offset:X}',
                    'value_address': None,
                    'count': count,
                    'raw_words_u32': [],
                    'float32_interpretation': [],
                    'float32_interpretation_suspicious': False,
                    'parse_note': None,
                }
                try:
                    name_addr = pak.ptr(entry)
                    record['name_address'] = f'0x{name_addr:X}'
                    record['name'] = pak.string(name_addr)
                except Exception as ex:
                    record['parse_note'] = f'name pointer unresolved: {type(ex).__name__}: {ex}'
                try:
                    if count > MAX_VALUES_PER_PARAM:
                        raise ValueError(f'count {count} exceeds safety cap {MAX_VALUES_PER_PARAM}')
                    if count == 0:
                        value_addr = pak.ptr(entry + 8)
                        record['value_address'] = f'0x{value_addr:X}' if value_addr else None
                    else:
                        value_addr = pak.ptr(entry + 8)
                        record['value_address'] = f'0x{value_addr:X}'
                        if not value_addr or value_addr + count * 4 > len(pak.d):
                            raise ValueError('value range is outside PAK')
                        raw_words = list(pak.unpack(f'{count}I', value_addr))
                        floats = list(pak.unpack(f'{count}f', value_addr))
                        record['raw_words_u32'] = [f'0x{x:08X}' for x in raw_words]
                        record['float32_interpretation'] = floats
                        record['float32_interpretation_suspicious'] = any(
                            (not math.isfinite(v)) or abs(v) > 1.0e10 for v in floats
                        )
                except Exception as ex:
                    note = f'value decode incomplete: {type(ex).__name__}: {ex}'
                    record['parse_note'] = f"{record['parse_note']}; {note}" if record['parse_note'] else note
                params.append(record)
            materials.append({
                'material_address': f'0x{mat:X}',
                'material_name': material_name,
                'shader_name': shader_name,
                'param_count': param_count,
                'texture_count': texture_count,
                'name_count': name_count,
                'fetch_map_count': fetch_count,
                'parameters': params,
            })
    return materials


def write_outputs(materials: list[dict], base: Path) -> None:
    json_path = base.with_suffix('.json')
    csv_path = base.with_suffix('.csv')
    json_path.write_text(json.dumps(materials, ensure_ascii=False, indent=2), encoding='utf-8')
    with csv_path.open('w', encoding='utf-8-sig', newline='') as f:
        cols = [
            'material_address', 'material_name', 'shader_name', 'index', 'entry_address',
            'raw_name_pointer_offset', 'name_address', 'name', 'raw_value_pointer_offset',
            'value_address', 'count', 'raw_words_u32', 'float32_interpretation',
            'float32_interpretation_suspicious', 'parse_note',
        ]
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for mat in materials:
            for p in mat['parameters']:
                row = {**p, 'material_address': mat['material_address'],
                       'material_name': mat['material_name'], 'shader_name': mat['shader_name']}
                row['raw_words_u32'] = json.dumps(row['raw_words_u32'])
                row['float32_interpretation'] = json.dumps(row['float32_interpretation'])
                writer.writerow({k: row.get(k) for k in cols})
    print(f'JSON: {json_path}')
    print(f'CSV:  {csv_path}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pak', help='input .pak file')
    parser.add_argument('--out', help='output basename (without extension); defaults to <pak-stem>-resolved-params')
    args = parser.parse_args()
    materials = read_materials(args.pak)
    for mat in materials:
        print(f"\n== {mat['material_name']} [{mat['shader_name']}] @ {mat['material_address']} "
              f"params={mat['param_count']} textures={mat['texture_count']} "
              f"name_count={mat['name_count']} fetch_map_count={mat['fetch_map_count']}")
        for p in mat['parameters']:
            values = [round(v, 7) if math.isfinite(v) else repr(v)
                      for v in p['float32_interpretation']]
            suspicious = ' [CHECK TYPE: f32 view suspicious]' if p['float32_interpretation_suspicious'] else ''
            print(f"  [{p['index']:2}] {p['name'] or '<unresolved>'}: count={p['count']} "
                  f"value_ptr={p['value_address']} f32_view={values} "
                  f"raw={p['raw_words_u32']}{suspicious}")
    base = Path(args.out) if args.out else Path(args.pak).with_name(Path(args.pak).stem + '-resolved-params')
    write_outputs(materials, base)


if __name__ == '__main__':
    main()
