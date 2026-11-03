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
def decode_bc1(data, w, h, four_colour=True):
    """BC1 bytes -> (h, w, 4) uint8, alpha 255."""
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
