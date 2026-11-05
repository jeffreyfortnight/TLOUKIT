"""Vertex stream codec for TLOU2 PAK geometry.

A stream descriptor is 64 bytes:

    0   pointer to the buffer (i64, resolved through the fixup page)
    8   n (vertex count), bits (bits per vertex), size (bytes)
    20  typ, flags, stride, fmt
    24  widths[4] — component widths in bits
    32  scale[4] (f32)
    48  bias[4] (f32)

Types 64/65/75/76 are bit-packed: one continuous LSB-first bitstream, per vertex
the components are concatenated, and value = raw * scale[k] + bias[k].

`encode` is the exact inverse of `decode`: re-encoding vanilla data reproduces
the original bytes (verified on 180 streams across three paks).
"""
import struct

import numpy as np


def read_stream(pk, p_stream, j):
    """Read descriptor `j` of the stream array at `p_stream`.

    An unresolved buffer pointer raises loudly: silently reading from offset 0
    used to decode the pak header as vertex data and write that garbage into a
    mod (the vendor parser's own rule: no guessing).
    """
    br = pk.br
    br.seek(p_stream + 64 * j)
    d = br.read(64)
    bo = struct.unpack('<q', d[0:8])[0]
    pid = pk.pointer_page.get(p_stream + 64 * j)
    if bo > 0 and pid is None:
        raise ValueError(
            "stream descriptor at 0x%X (buffer offset %d) has no fixup page — "
            "refusing to read vertex data from an unknown place"
            % (p_stream + 64 * j, bo))
    off = bo + pk.pages[pid][0] if bo > 0 else 0
    n, bits, size = struct.unpack('<3I', d[8:20])
    typ, flags, stride, fmt = d[20], d[21], d[22], d[23]
    widths = tuple(d[24:28])
    scale = struct.unpack('<4f', d[32:48])
    bias = struct.unpack('<4f', d[48:64])
    return dict(off=off, n=n, bits=bits, size=size, typ=typ, flags=flags,
                stride=stride, fmt=fmt, widths=widths, scale=scale, bias=bias,
                field=p_stream + 64 * j)


def decode(pk, st):
    """Stream -> (n, 4) float array.

    Bit-packed types (64/65/75/76) unpack LSB-first against widths/scale/bias.
    Uncompressed paks (ellie-arms) store plain floats: type 0 is f32
    (positions), types 1/11 are f16 pairs (UV0/UV1) — no scale/bias applies.
    """
    n = st['n']
    if st['typ'] == 0:
        comps = st['size'] // max(n * 4, 1)
        raw = np.frombuffer(pk.data, dtype='<f4', count=n * comps, offset=st['off'])
        out = np.zeros((n, 4), dtype=np.float64)
        out[:, :comps] = raw.reshape(n, comps)
        for k in range(comps, 4):
            out[:, k] = st['bias'][k]
        return out
    if st['typ'] in (1, 11):
        raw = np.frombuffer(pk.data, dtype='<f2', count=n * 2, offset=st['off'])
        out = np.zeros((n, 4), dtype=np.float64)
        out[:, :2] = raw.reshape(n, 2)
        for k in (2, 3):
            out[:, k] = st['bias'][k]
        return out
    raw = np.frombuffer(pk.data, dtype=np.uint8, count=st['size'], offset=st['off'])
    bits, widths = st['bits'], st['widths']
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
    """(n, 4) values -> bytes, the exact inverse of decode().

    The vertex count comes from `values`, not from the stream descriptor, so a
    replacement mesh with a different `n` encodes onto the same quantisation
    grid (the vanilla scale/bias are kept).
    """
    n = values.shape[0]
    if st.get('typ') == 0:
        comps = st['size'] // max(st['n'] * 4, 1)
        return np.asarray(values[:, :comps], dtype='<f4').tobytes()
    if st.get('typ') in (1, 11):
        return np.asarray(values[:, :2], dtype='<f2').tobytes()
    widths = st['widths']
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


def quantise(values, widths, pad_value=1.0):
    """Fit `values` into the bit grid: returns (blob, scale, bias).

    scale/bias are recomputed from the data's own extent, so the mesh is stored
    with the full precision the vanilla layout allows.
    """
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
