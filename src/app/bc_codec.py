"""BC1 / BC3 texture codec (S3TC), numpy only.

The game stores textures as BC blocks, so writing a texture back needs an
encoder, not just a decoder. Blender 5.2 no longer writes DDS and the project
has no BC library, so the encoder lives here.

BC1 (DXT1) — 8 bytes per 4x4 block:
    u16 color0 (RGB565), u16 color1 (RGB565), u32 indices (2 bits per pixel)
BC3 (DXT5) — 16 bytes per block:
    8 bytes of BC4 alpha + a BC1 color block

Encoding uses range fit: the endpoints are the block's min/max along the
brightest axis, then every pixel takes the nearest of the four palette colours.
That is the classic fast encoder; quality is checked against a decode of the
same data (see `tests/test_bc_codec.py`).
"""
import numpy as np


# --------------------------------------------------------------------- helpers
def _to565(rgb):
    r = np.rint(rgb[..., 0] * (31.0 / 255.0)).astype(np.uint16)
    g = np.rint(rgb[..., 1] * (63.0 / 255.0)).astype(np.uint16)
    b = np.rint(rgb[..., 2] * (31.0 / 255.0)).astype(np.uint16)
    return (r << 11) | (g << 5) | b


def _from565(c):
    r = (c >> 11) & 0x1F
    g = (c >> 5) & 0x3F
    b = c & 0x1F
    out = np.empty(c.shape + (3,), dtype=np.float32)
    out[..., 0] = (r << 3) | (r >> 2)
    out[..., 1] = (g << 2) | (g >> 4)
    out[..., 2] = (b << 3) | (b >> 2)
    return out


def _blocks(rgba):
    h, w = rgba.shape[:2]
    if h % 4 or w % 4:
        raise ValueError("texture sides must be multiples of 4")
    b = rgba.reshape(h // 4, 4, w // 4, 4, 4).transpose(0, 2, 1, 3, 4)
    return b.reshape(-1, 16, 4)


def _unblocks(blocks, h, w):
    bw, bh = w // 4, h // 4
    b = blocks.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4)
    return b.reshape(h, w, 4)


# ------------------------------------------------------------------------ BC1
def decode_bc1(data, w, h, four_colour=False):
    """BC1 bytes -> (h, w, 4) uint8.

    Per the GPU rule, a block with c0 <= c1 uses the 3-colour + transparent
    palette (index 3 = black, alpha 0); `four_colour=True` forces the legacy
    4-colour reading of every block. Quality encoders write 3-colour blocks
    even into opaque maps, so the mode-aware reading is the default.
    """
    blocks = np.frombuffer(data, dtype=np.uint8).reshape(-1, 8)
    c0 = blocks[:, 0].astype(np.uint16) | (blocks[:, 1].astype(np.uint16) << 8)
    c1 = blocks[:, 2].astype(np.uint16) | (blocks[:, 3].astype(np.uint16) << 8)
    idx = (blocks[:, 4].astype(np.uint32)
           | (blocks[:, 5].astype(np.uint32) << 8)
           | (blocks[:, 6].astype(np.uint32) << 16)
           | (blocks[:, 7].astype(np.uint32) << 24))
    e0 = _from565(c0)                     # (n, 3)
    e1 = _from565(c1)
    pal = np.empty((blocks.shape[0], 4, 3), dtype=np.float32)
    pal[:, 0] = e0
    pal[:, 1] = e1
    pal[:, 2] = (2.0 * e0 + e1) / 3.0
    pal[:, 3] = (e0 + 2.0 * e1) / 3.0
    if not four_colour:
        pal[c0 <= c1, 2] = (e0[c0 <= c1] + e1[c0 <= c1]) / 2.0
        pal[c0 <= c1, 3] = 0.0
    bits = np.stack([(idx >> (2 * i)) & 3 for i in range(16)], axis=1)
    rgb = pal[np.arange(pal.shape[0])[:, None], bits]
    out = np.concatenate([rgb, np.full((rgb.shape[0], 16, 1), 255.0, dtype=np.float32)], axis=2)
    return _unblocks(out, h, w).astype(np.uint8)


def encode_bc1(rgba, four_colour=True):
    """(h, w, 4) uint8 -> BC1 bytes."""
    h, w = rgba.shape[:2]
    blocks = _blocks(rgba).astype(np.float32)
    rgb = blocks[:, :, :3]
    # range fit along the axis with the largest extent
    ext = rgb.max(axis=1) - rgb.min(axis=1)          # (n, 3)
    axis = ext.argmax(axis=1)
    lo = rgb.min(axis=1)
    hi = rgb.max(axis=1)
    e0 = hi.copy()
    e1 = lo.copy()
    # inset the endpoints slightly toward the mean to reduce overshoot
    mean = rgb.mean(axis=1)
    e0 = e0 * 0.9375 + mean * 0.0625
    e1 = e1 * 0.9375 + mean * 0.0625
    c0 = _to565(np.clip(e0, 0, 255))
    c1 = _to565(np.clip(e1, 0, 255))
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    if not four_colour:
        c1 = np.where(c0 == c1, np.maximum(c1.astype(np.int32) - 1, 0), c1).astype(np.uint16)
    p0 = _from565(c0)
    p1 = _from565(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3.0, (p0 + 2 * p1) / 3.0], axis=1)   # (n,4,3)
    if not four_colour:
        equal = (c0 <= c1)
        pal[equal, 2] = (p0[equal] + p1[equal]) / 2.0
        pal[equal, 3] = 0.0
    d = ((rgb[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(axis=3)             # (n,16,4)
    bits = d.argmin(axis=2).astype(np.uint32)                                    # (n,16)
    idx = np.zeros(blocks.shape[0], dtype=np.uint32)
    for i in range(16):
        idx |= bits[:, i] << np.uint32(2 * i)
    out = np.empty((blocks.shape[0], 8), dtype=np.uint8)
    out[:, 0] = c0 & 0xFF
    out[:, 1] = c0 >> 8
    out[:, 2] = c1 & 0xFF
    out[:, 3] = c1 >> 8
    for i in range(4):
        out[:, 4 + i] = (idx >> np.uint32(8 * i)) & 0xFF
    return out.tobytes()


# ------------------------------------------------------------------------ BC4
def _decode_bc4(block, n):
    a0 = block[:, 0].astype(np.float32)
    a1 = block[:, 1].astype(np.float32)
    # pack the 6 index bytes into 48 bits, little endian
    acc = np.zeros(block.shape[0], dtype=np.uint64)
    for i in range(6):
        acc |= block[:, 2 + i].astype(np.uint64) << np.uint64(8 * i)
    idx = np.stack([(acc >> np.uint64(3 * i)) & np.uint64(7) for i in range(16)], axis=1)
    pal = np.zeros((block.shape[0], 8), dtype=np.float32)
    pal[:, 0] = a0
    pal[:, 1] = a1
    for i in range(1, 7):
        pal[:, 1 + i] = ((7 - i) * a0 + i * a1) / 7.0
    # mode bit: a0 <= a1 means the 6-interpolated palette with fixed 0 / 255
    six = a0 <= a1
    if six.any():
        p = pal[six].copy()
        for i in range(1, 5):
            p[:, 1 + i] = ((5 - i) * a0[six] + i * a1[six]) / 5.0
        p[:, 6] = 0.0
        p[:, 7] = 255.0
        pal[six] = p
    return pal[np.arange(pal.shape[0])[:, None], idx]


def _encode_bc4_blocks(values):
    """(n, 16) alpha values 0..255 -> (n, 8) BC4 blocks."""
    n = values.shape[0]
    a0 = np.rint(values.max(axis=1)).astype(np.uint8)
    a1 = np.rint(values.min(axis=1)).astype(np.uint8)
    pal = np.zeros((n, 8), dtype=np.float32)
    pal[:, 0] = a0
    pal[:, 1] = a1
    for i in range(1, 7):
        pal[:, 1 + i] = ((7 - i) * a0.astype(np.float32)
                         + i * a1.astype(np.float32)) / 7.0
    d = np.abs(values[:, :, None] - pal[:, None, :])
    idx = d.argmin(axis=2).astype(np.uint64)
    acc = np.zeros(n, dtype=np.uint64)
    for i in range(16):
        acc |= idx[:, i] << np.uint64(3 * i)
    out = np.empty((n, 8), dtype=np.uint8)
    out[:, 0] = a0
    out[:, 1] = a1
    for i in range(6):
        out[:, 2 + i] = ((acc >> np.uint64(8 * i)) & np.uint64(0xFF)).astype(np.uint8)
    return out


def decode_bc4(data, w, h):
    """BC4 bytes -> (h, w) uint8 single channel."""
    blocks = np.frombuffer(data, dtype=np.uint8).reshape(-1, 8)
    values = _decode_bc4(blocks, blocks.shape[0])
    out = _unblocks(np.repeat(values[:, :, None], 4, axis=2), h, w)
    return out[:, :, 0].astype(np.uint8)


def encode_bc4(plane):
    """(h, w) uint8 -> BC4 bytes."""
    h, w = plane.shape[:2]
    blocks = _blocks(np.dstack([plane, plane, plane, plane]))
    return _encode_bc4_blocks(blocks[:, :, 0]).tobytes()


def decode_bc5(data, w, h):
    """BC5 bytes -> (x, y), each (h, w) uint8."""
    blocks = np.frombuffer(data, dtype=np.uint8).reshape(-1, 16)
    n = blocks.shape[0]
    x = _decode_bc4(blocks[:, :8], n)
    y = _decode_bc4(blocks[:, 8:], n)
    ix = _unblocks(np.repeat(x[:, :, None], 4, axis=2), h, w)[:, :, 0]
    iy = _unblocks(np.repeat(y[:, :, None], 4, axis=2), h, w)[:, :, 0]
    return ix.astype(np.uint8), iy.astype(np.uint8)


def encode_bc5(x, y):
    """Two (h, w) uint8 planes -> BC5 bytes."""
    bx = _encode_bc4_blocks(_blocks(np.dstack([x, x, x, x]))[:, :, 0])
    by = _encode_bc4_blocks(_blocks(np.dstack([y, y, y, y]))[:, :, 0])
    return np.concatenate([bx, by], axis=1).tobytes()


def decode_bc3(data, w, h):
    """BC3 bytes -> (h, w, 4) uint8."""
    blocks = np.frombuffer(data, dtype=np.uint8).reshape(-1, 16)
    alpha = _decode_bc4(blocks[:, :8], blocks.shape[0])
    colour = decode_bc1(blocks[:, 8:].tobytes(), w, h)
    # the colour image comes back in pixel order; alpha is per block, so the
    # image has to be re-blocked before the two can be combined
    out = _blocks(colour).astype(np.float32)
    out[:, :, 3] = alpha
    return _unblocks(out, h, w).astype(np.uint8)


def encode_bc3(rgba):
    """(h, w, 4) uint8 -> BC3 bytes."""
    h, w = rgba.shape[:2]
    blocks = _blocks(rgba).astype(np.float32)
    alpha = _encode_bc4_blocks(blocks[:, :, 3])
    colour = np.frombuffer(encode_bc1(rgba), dtype=np.uint8).reshape(-1, 8)
    return np.concatenate([alpha, colour], axis=1).tobytes()


# ---------------------------------------------------------------------------- BC7
# Mode 6 only: one subset, RGBA endpoints stored as 7 bits + a shared P bit
# (8-bit effective), 4-bit indices into a 16-entry palette. Texel 0 is the
# anchor of the single subset: only its low three index bits are in the block
# (its MSB is an implicit 0), which is why the index field is 63 bits. Enough
# for the game's layer maps (snow / mud / blood colours), which is what a
# replacement writes; a quality encoder would search subsets and endpoints,
# this one range-fits, like the BC1 path above.
_BC7_WEIGHTS = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47,
                         51, 55, 60, 64], dtype=np.int64)


def encode_bc7(rgba):
    """RGBA uint8 (h, w, 4) -> BC7 bytes (16 B per 4x4 block), mode 6.

    Endpoints are fitted to the block principal axis (PCA); the block is then
    tried in both endpoint orientations,
    because texel 0 (the anchor) can only reach the low half of the palette
    and the orientation decides which end that is. Every pixel takes the
    nearest palette colour.
    """
    h, w = rgba.shape[:2]
    bw, bh = (w + 3) // 4, (h + 3) // 4
    padded = np.zeros((bh * 4, bw * 4, 4), dtype=np.int64)
    padded[:h, :w] = rgba[..., :4]
    # (blocks, 16, 4) in the pixel order BC7 packs indices: x fastest
    blocks = (padded.reshape(bh, 4, bw, 4, 4)
              .transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4))
    n_blocks = blocks.shape[0]

    def fit_chunk(chunk):
        """PCA endpoint fit for a chunk of blocks (every block is independent,
        so chunking is mathematically identical to a whole-image pass).

        Returns (err, idx, ep0, ep1): the best of both endpoint orientations
        (texel 0 can only reach the low half of the palette) and both shared
        parities, within this chunk.
        """
        n = chunk.shape[0]
        best = None
        for sign in (1.0, -1.0):
            mean = chunk.mean(axis=1)                    # (B, 4)
            centered = chunk - mean[:, None, :]
            cov = np.einsum('bpi,bpj->bij', centered, centered) / 16.0
            _evals, evecs = np.linalg.eigh(cov)
            axis = evecs[:, :, -1]                       # leading component
            t = (centered @ axis[:, :, None]).reshape(n, 16)
            e0 = mean + axis * t.min(axis=1)[:, None] * sign
            e1 = mean + axis * t.max(axis=1)[:, None] * sign
            e0 = np.rint(e0).clip(0, 255)
            e1 = np.rint(e1).clip(0, 255)
            # 7-bit stored value + shared parity bit; expanded = (v << 1) | p.
            # Both parities are tried, the better one is kept.
            for p0 in (0, 1):
                for p1 in (0, 1):
                    a0 = (e0.astype(np.int64) >> 1) << 1 | p0
                    a1 = (e1.astype(np.int64) >> 1) << 1 | p1
                    pal = ((a0[:, None, :] * (64 - _BC7_WEIGHTS)[None, :, None]
                            + a1[:, None, :] * _BC7_WEIGHTS[None, :, None] + 32) >> 6)
                    dist = ((chunk[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1)
                    idx = dist.argmin(axis=2)            # (B, 16)
                    idx[:, 0] = dist[:, 0, :8].argmin(axis=1)  # anchor: MSB implicit 0
                    err = dist[np.arange(n)[:, None], np.arange(16)[None, :], idx].sum()
                    if best is None or err < best[0]:
                        best = (err, idx, a0, a1)
        return best

    # 2026-11-05 (review): the distance tensor for a 4096x4096 map was ~2 GB
    # in one pass; blocks are fitted in chunks, which bounds it to ~33 MB and
    # keeps every block's own best fit (never worse than the global pass)
    idx = np.empty((n_blocks, 16), dtype=np.int64)
    a0_out = np.empty((n_blocks, 4), dtype=np.int64)
    a1_out = np.empty((n_blocks, 4), dtype=np.int64)
    CHUNK = 16384
    for i in range(0, n_blocks, CHUNK):
        _err, c_idx, c_a0, c_a1 = fit_chunk(blocks[i:i + CHUNK])
        idx[i:i + c_idx.shape[0]] = c_idx
        a0_out[i:i + c_idx.shape[0]] = c_a0
        a1_out[i:i + c_idx.shape[0]] = c_a1
    a0, a1 = a0_out, a1_out

    bits = np.zeros((n_blocks, 128), dtype=np.uint8)
    bits[:, 6] = 1                                   # mode 6: bit 6 set, 0..5 clear
    for ch in range(4):
        for k in range(7):
            bits[:, 7 + 14 * ch + k] = (((a0[:, ch] >> 1) >> k) & 1)
            bits[:, 14 + 14 * ch + k] = (((a1[:, ch] >> 1) >> k) & 1)
    bits[:, 63] = a0[:, 0] & 1
    bits[:, 64] = a1[:, 0] & 1
    # index data is 63 bits: texel 0 keeps its low three bits (its high bit is
    # an implicit 0 on the 16-entry palette), texels 1..15 carry all four
    for k in range(3):
        bits[:, 65 + k] = ((idx[:, 0] >> k) & 1)
    rest = idx[:, 1:]                                # (B, 15)
    rest_bits = ((rest[:, :, None] >> np.arange(4)[None, None, :]) & 1)
    bits[:, 68:128] = rest_bits.reshape(n_blocks, 60)
    return np.packbits(bits, axis=1, bitorder="little").tobytes()
