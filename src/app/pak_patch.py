"""PAK patching for mods — the part of stage C that needs no new geometry.

Proven by a working community mod (`ellie_nude_vanilla.psarc`): setting a
submesh descriptor's `nv` and `ni` to zero removes that mesh from the game.
Four bytes per submesh, the file size never changes, nothing else is touched.
"""
import pathlib
import struct
import tempfile

import pak_low
import pak_geo_low


def _submeshes(path):
    pk = pak_low.Pak(pathlib.Path(path))
    pk.parse_header()
    pk.scan_res_items()
    return pk, pak_geo_low.parse_submeshes_192(pk)


def list_submeshes(path):
    """[(index, name, nv, ni)] — what a mod author needs to pick a target."""
    _, subs = _submeshes(path)
    return [(s['i'], s['name'], s['nv'], s['ni']) for s in subs]


def hide_submeshes(src, dst, match=None, indices=None):
    """Zero `nv`/`ni` of the matching submeshes and write the result to `dst`.

    `match` is a case-insensitive substring of the submesh name, `indices` an
    explicit list. Returns [(index, name)] of what was hidden.
    """
    pk, subs = _submeshes(src)
    wanted = []
    for s in subs:
        hit = False
        if indices is not None:
            hit = s['i'] in indices
        if match:
            hit = hit or match.casefold() in s['name'].casefold()
        if hit and s['nv']:
            wanted.append(s)
    if not wanted:
        return []
    data = bytearray(pk.data)
    for s in wanted:
        struct.pack_into('<I', data, s['base'] + 136, 0)   # nv
        struct.pack_into('<I', data, s['base'] + 140, 0)   # ni
    pathlib.Path(dst).write_bytes(bytes(data))
    return [(s['i'], s['name']) for s in wanted]


def list_submeshes_from_bytes(data: bytes):
    """list_submeshes() for a pak that only exists in memory."""
    with tempfile.TemporaryDirectory(prefix='tloukit-pak-') as td:
        tmp = pathlib.Path(td) / 'in.pak'
        tmp.write_bytes(data)
        return list_submeshes(tmp)


def hide_submeshes_bytes(data: bytes, match=None, indices=None):
    """Same, in memory (writes a temp file because the parser is path based)."""
    with tempfile.TemporaryDirectory(prefix='tloukit-pak-') as td:
        src = pathlib.Path(td) / 'in.pak'
        dst = pathlib.Path(td) / 'out.pak'
        src.write_bytes(data)
        hidden = hide_submeshes(src, dst, match=match, indices=indices)
        out = dst.read_bytes() if dst.is_file() else data
        return out, hidden
