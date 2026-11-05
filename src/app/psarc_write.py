"""Write PSARC containers and wrap them into DSAR (the format mods ship in).

Both formats were reverse-engineered from a mod that works in the game
(`comunity mods/ellie_nude_vanilla.psarc`), not from documentation:

DSAR
    24 bytes  '<4sIIIQ' = b'DSAR', version 0x00010003, block count,
              header end, uncompressed size
    8 bytes   b'PADDING*'
    n * 32    (ro u64, co u64, rs u32, cs u32, ct u8) — offset in the
              uncompressed image, offset in this file, raw size, stored size,
              codec (0 = raw, 3 = LZ4 block). The rest of the 32 bytes is zero.
    data      blocks, in the order of the table
    The first block of the reference is exactly the PSARC TOC, the rest are
    256 KiB chunks.

PSARC (inside)
    32-byte header  b'PSAR', version 0x00010004, b'zlib', toc_len,
                    entry size 30, file count, block size 65536, flags 12
    n * 30          md5[16], first block index (u32 BE), length (u40 BE),
                    offset (u40 BE). The md5 is the hash of the PATH, not of the
                    data (verified against the reference mod); entry 0 (the
                    manifest) carries sixteen zero bytes.
    blocks * 2      u16 BE per block: 0 = a full raw block, otherwise the
                    stored size of the tail block
    data            entry 0 is the manifest: paths separated by NUL

The reference stores PSARC blocks raw (the DSAR layer does the compression),
so `build_psarc` writes raw blocks too — that is both faster and what a
working mod proves.
"""
import hashlib
import struct
import zlib

PSARC_VERSION = 0x00010004
DSAR_VERSION = 0x00010003
ENTRY_SIZE = 30
BLOCK = 65536
DSAR_BLOCK = 262144
PADDING_MARK = b"PADDING*"


def _u40(value: int) -> bytes:
    if value < 0 or value >= (1 << 40):
        raise ValueError("value does not fit in 40 bits: %d" % value)
    return value.to_bytes(5, "big")


def _be16(value: int) -> bytes:
    return struct.pack(">H", value)


def build_manifest(paths):
    """NUL-separated path list, the way entry 0 is stored."""
    return b"".join(p.encode("utf-8") + b"\0" for p in paths)


def build_psarc(files, compress=False, block_size=BLOCK, flags=12):
    """files: [(path, bytes)] in the order they should appear. Returns bytes.

    Entry 0 is the manifest and is generated from the paths, so it is always in
    sync with the table.
    """
    paths = [p for p, _ in files]
    entries = [("", build_manifest(paths))] + [(p, d) for p, d in files]

    blocks = []          # stored sizes for the block table
    payload = bytearray()
    table = []           # (md5, first_block_index, length, offset)
    for path, data in entries:
        offset = block_size * 0 + len(payload)
        first = len(blocks)
        for start in range(0, len(data), block_size):
            chunk = data[start:start + block_size]
            if compress:
                packed = zlib.compress(chunk, 6)
                if len(packed) < len(chunk):
                    blocks.append(len(packed))
                    payload += packed
                    continue
            # raw: a full block is written as 0, a tail carries its own size
            blocks.append(0 if len(chunk) == block_size else len(chunk))
            payload += chunk
        # md5 is the hash of the path — that is how the game looks entries up.
        key = b"\0" * 16 if not path else hashlib.md5(path.encode("utf-8")).digest()
        table.append((key, first, len(data), offset))

    toc_len = 32 + ENTRY_SIZE * len(entries) + 2 * len(blocks)
    header = (b"PSAR" + struct.pack(">I", PSARC_VERSION) + b"zlib"
              + struct.pack(">IIIII", toc_len, ENTRY_SIZE, len(entries),
                            block_size, flags))
    out = bytearray(header)
    for md5, first, length, offset in table:
        out += md5 + struct.pack(">I", first) + _u40(length) + _u40(offset + toc_len)
    for size in blocks:
        out += _be16(size)
    out += payload
    if len(out) != toc_len + len(payload):
        # explicit raise, not assert: must survive `python -O` on the write path
        raise ValueError("psarc size %d != toc %d + payload %d"
                         % (len(out), toc_len, len(payload)))
    return bytes(out)


def wrap_dsar(image, codec="lz4", block_size=DSAR_BLOCK, toc_len=None):
    """Wrap a PSARC image into DSAR. codec: 'lz4' (what the reference uses) or 'raw'."""
    if codec == "lz4":
        import lz4.block
        ct = 3

        def pack(chunk):
            return lz4.block.compress(bytes(chunk), store_size=False)
    elif codec == "raw":
        ct = 0

        def pack(chunk):
            return bytes(chunk)
    else:
        raise ValueError("unknown codec %r" % codec)

    ranges = []
    pos = 0
    if toc_len:
        # the reference keeps the whole TOC in its own first block
        ranges.append((0, min(toc_len, len(image))))
        pos = ranges[0][1]
    while pos < len(image):
        ranges.append((pos, min(pos + block_size, len(image))))
        pos = ranges[-1][1]
    if not ranges:
        ranges = [(0, 0)]

    table = []
    payload = bytearray()
    header_end = 32 + 32 * len(ranges)
    for start, end in ranges:
        chunk = image[start:end]
        packed = pack(chunk)
        table.append((start, header_end + len(payload), end - start, len(packed), ct))
        payload += packed

    out = bytearray(struct.pack("<4sIIIQ", b"DSAR", DSAR_VERSION, len(ranges),
                                header_end, len(image)))
    out += PADDING_MARK
    for ro, co, rs, cs, c in table:
        out += struct.pack("<QQIIB", ro, co, rs, cs, c) + b"\0" * 7
    if len(out) != header_end:
        raise ValueError("dsar header %d != expected %d" % (len(out), header_end))
    out += payload
    return bytes(out)


def write_mod(path, files, codec="lz4"):
    """Build PSARC + DSAR and write it. Returns (psarc_size, file_size).

    The destination is written atomically: a failed write must not leave a
    truncated .psarc (or destroy a previously valid mod at the same path).
    """
    import os
    import pathlib
    import uuid
    image = build_psarc(files)
    blob = wrap_dsar(image, codec=codec)
    target = pathlib.Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_bytes(blob)
        os.replace(temporary, target)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
    return len(image), len(blob)
