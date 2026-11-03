"""Can we re-encode a vanilla vertex stream byte-for-byte?

If yes, a PAK writer is possible: the encoder is the exact inverse of the
decoder ASTRA uses (bit-packed unsigned components, value = raw*scale + bias).

Run:  python stream_roundtrip.py <pak> [submesh_index]
"""
import pathlib
import struct
import sys

import numpy as np

sys.path.insert(0, r"C:\TLOUKIT_WINDOWS_PORTABLE\src\app\vendor")
from pak_low import Pak            # noqa: E402
import pak_geo_low as G            # noqa: E402


def read_stream(pk, pStream, j):
    """64-byte stream descriptor -> dict (same layout ASTRA's stream() reads)."""
    br = pk.br
    br.seek(pStream + 64 * j)
    d = br.read(64)
    bo = struct.unpack('<q', d[0:8])[0]
    pid = pk.pointer_page.get(pStream + 64 * j)
    off = bo + pk.pages[pid][0] if (bo > 0 and pid is not None) else 0
    n, bits, size = struct.unpack('<3I', d[8:20])
    typ, flags, stride, fmt = d[20], d[21], d[22], d[23]
    widths = tuple(d[24:28])
    scale = struct.unpack('<4f', d[32:48])
    bias = struct.unpack('<4f', d[48:64])
    return dict(off=off, n=n, bits=bits, size=size, typ=typ, widths=widths,
                scale=scale, bias=bias)


def decode(pk, st):
    raw = np.frombuffer(pk.data, dtype=np.uint8, count=st['size'], offset=st['off'])
    n, bits, widths = st['n'], st['bits'], st['widths']
    bitvec = np.unpackbits(raw, bitorder='little')[:n * bits].reshape(n, bits)
    out = np.zeros((n, 4), dtype=np.float64)
    cur = 0
    for k, w in enumerate(widths):
        if w:
            weights = (np.uint64(1) << np.arange(w, dtype=np.uint64))
            vals = bitvec[:, cur:cur + w].astype(np.uint64) @ weights
            out[:, k] = vals * st['scale'][k] + st['bias'][k]
        else:
            out[:, k] = st['bias'][k]
        cur += w
    return out


def encode(values, st):
    """Exact inverse of decode(): quantise, pack LSB-first, one bitstream."""
    n, bits, widths = st['n'], st['bits'], st['widths']
    ints = np.zeros(n, dtype=np.uint64)
    cur = 0
    for k, w in enumerate(widths):
        if w:
            q = np.rint((values[:, k] - st['bias'][k]) / st['scale'][k])
            q = np.clip(q, 0, (1 << w) - 1).astype(np.uint64)
            ints |= q << np.uint64(cur)
            cur += w
    bit_index = np.arange(cur, dtype=np.uint64)
    bits_arr = ((ints[:, None] >> bit_index) & np.uint64(1)).astype(np.uint8)
    return np.packbits(bits_arr.reshape(-1), bitorder='little').tobytes()


def main():
    pak_path = pathlib.Path(sys.argv[1])
    sub = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    pk = Pak(pak_path)
    pk.parse_header()
    pk.scan_res_items()
    subs = G.parse_submeshes_192(pk)
    s = subs[sub]
    print(f'pak {pak_path.name}: {len(subs)} submeshes, size {len(pk.data)}')
    print(f'submesh {sub}: {s["name"][:50]} nv={s["nv"]} ni={s["ni"]} nSrc={s["nSrc"]}')
    for j in range(s['nSrc']):
        st = read_stream(pk, s['pStream'], j)
        if st['typ'] not in (64, 65, 75, 76):
            print(f'  stream {j}: type {st["typ"]} (not bit-packed) — skipped')
            continue
        vals = decode(pk, st)
        again = encode(vals, st)
        orig = pk.data[st['off']:st['off'] + st['size']]
        same = again == orig
        diff = sum(1 for a, b in zip(again, orig) if a != b) if not same else 0
        print(f'  stream {j}: type {st["typ"]} n={st["n"]} bits={st["bits"]} '
              f'widths={st["widths"]} size={st["size"]} reencoded={len(again)} '
              f'-> {"BYTE-IDENTICAL" if same else f"{diff} bytes differ"}')
        if not same:
            first = next(i for i, (a, b) in enumerate(zip(again, orig)) if a != b)
            print(f'     first difference at byte {first}: {again[first]:02X} != {orig[first]:02X}')
            print(f'     x range {vals[:, 0].min():.4f}..{vals[:, 0].max():.4f} '
                  f'scale {st["scale"][0]:.6g} bias {st["bias"][0]:.6g}')


if __name__ == '__main__':
    main()
