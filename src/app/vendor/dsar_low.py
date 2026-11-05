"""Low Extractor - targeted single-file extract from DSAR+PSARC game archives.
KNOWN: DSAR block table maps uncompressed offsets; PSARC TOC via MD5(path).
Status: INFERRED (new code).
"""
import struct
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import lz4.block
import hashlib
import zlib
from psarc_low import parse_header as parse_psarc_header, parse_toc as parse_psarc_toc, _split_manifest

class DSARReader:
    def __init__(self, path: pathlib.Path):
        self.path = path
        self.f = open(path, 'rb')
        self.cache = {}
        self._file_size = pathlib.Path(path).stat().st_size
        magic = self.f.read(4)
        self.f.seek(0)
        self.raw_psarc = magic == b'PSAR'
        if self.raw_psarc:
            self.full_size = self._file_size
            self.blocks = []
            return
        try:
            magic, ver, n, hend, full = struct.unpack('<4sIIIQ', self.f.read(24))
            if magic != b'DSAR' or n > (self._file_size-32)//32:
                raise ValueError('Invalid DSAR header/block count')
        except Exception:
            self.f.close()
            raise
        self.f.read(8)
        assert magic == b'DSAR'
        self.blocks = []
        for _ in range(n):
            raw = self.f.read(32)
            ro, co, rs, cs, ct = struct.unpack('<QQIIB', raw[:25])
            if rs <= 0 or rs > 256*1024*1024 or co+cs > self._file_size or ro+rs > full:
                self.f.close()
                raise ValueError('Invalid DSAR block range')
            self.blocks.append((ro, co, rs, cs, ct))
        self.full_size = full
        self.cache = {}
        self.ros = [b[0] for b in self.blocks]
        if self.ros != sorted(self.ros):
            self.close()
            raise ValueError("Unsorted DSAR table")
    def read_range(self, off: int, size: int) -> bytes:
        if off < 0 or size < 0 or off+size > self.full_size:
            raise ValueError(f'DSAR read out of bounds: {off}+{size}/{self.full_size}')
        if self.raw_psarc:
            self.f.seek(off)
            data = self.f.read(size)
            if len(data) != size:
                raise ValueError('Short PSARC read')
            return data
        out = bytearray()
        end = off + size
        # find blocks overlapping [off, end)
        import bisect
        ros = self.ros
        i = bisect.bisect_right(ros, off) - 1
        if i < 0: i = 0
        while off < end:
            if i >= len(self.blocks):
                raise ValueError('DSAR range not covered by blocks')
            ro, co, rs, cs, ct = self.blocks[i]
            assert ro <= off < ro + rs, f"off {off} not in block {i} ro={ro} rs={rs}"
            if i not in self.cache:
                if cs == 0:
                    data = b"\x00" * rs
                elif ct == 0:
                    self.f.seek(co); data = self.f.read(cs)
                    assert len(data) == rs
                elif ct == 3:
                    self.f.seek(co); comp = self.f.read(cs)
                    data = lz4.block.decompress(comp, uncompressed_size=rs)
                elif ct == 2:
                    raise ValueError(f"GDeflate block {i} ro={ro}; install gdeflate support")
                else:
                    raise ValueError(f"unsupported DSAR type {ct} block {i}")
                if len(data) != rs:
                    raise ValueError('DSAR decoded size mismatch')
                self.cache[i] = data
                # Bound cached decoded bytes as well as block count; retain current block.
                while len(self.cache)>1 and (len(self.cache)>32 or sum(map(len,self.cache.values()))>64*1024*1024):
                    self.cache.pop(next(iter(self.cache)))
            data = self.cache[i]
            take = min(ro + rs - off, end - off)
            out.extend(data[off - ro: off - ro + take])
            off += take
            i += 1
        return bytes(out)
    def close(self):
        self.f.close()

def get_toc(reader: DSARReader):
    # read enough prefix for PSARC header + TOC: first read 64KB to get toc_len, then full TOC
    head = reader.read_range(0, 32)
    import io
    hdr = parse_psarc_header(io.BytesIO(head))
    if (hdr['toc_entry_size'] != 30 or hdr['block_size'] != 65536 or
            hdr['num_files'] < 1 or hdr['toc_len'] < 32+30*hdr['num_files'] or
            hdr['toc_len'] > min(reader.full_size,256*1024*1024) or
            (hdr['toc_len']-32-30*hdr['num_files'])%2):
        raise ValueError('Unsupported/invalid PSARC TOC layout')
    toc_raw = reader.read_range(32, hdr["toc_len"] - 32)
    import io as _io
    full_toc = head[:32]  # not needed
    # parse manually from toc_raw
    n, es = hdr["num_files"], hdr["toc_entry_size"]
    entries = []
    off = 0
    for i in range(n):
        e = toc_raw[off:off+es]
        md5 = e[0:16]
        zindex = struct.unpack('>I', e[16:20])[0]
        length = struct.unpack('>Q', b'\x00\x00\x00' + e[20:25])[0]
        offset = struct.unpack('>Q', b'\x00\x00\x00' + e[25:30])[0]
        entries.append({"i": i, "md5": md5, "zindex": zindex, "length": length, "offset": offset})
        off += es
    rest = toc_raw[off:]
    nblocks = len(rest) // 2
    blocks = list(struct.unpack('>%dH' % nblocks, rest)) if nblocks else []
    return hdr, entries, blocks

def extract_single(psarc_path: pathlib.Path, inner_path: str, dest: pathlib.Path):
    reader = DSARReader(psarc_path)
    try:
        hdr, entries, blocks = get_toc(reader)
        print(f"PSARC hdr: {hdr} entries={len(entries)} pblocks={len(blocks)}")
        # manifest
        e0 = entries[0]
        mdata = _read_psarc_entry(reader, e0, blocks, hdr["block_size"])
        paths = _split_manifest(mdata)
        print(f"manifest files: {len(paths)}")
        target = None
        want = hashlib.md5(inner_path.encode()).digest()
        for e in entries[1:]:
            if e["md5"] == want:
                target = e
                break
        if target is None:
            print(f"NOT FOUND: {inner_path}")
            # try filter
            cands = [p for p in paths if inner_path.lower() in p.lower()]
            print(f"candidates containing '{inner_path}': {cands[:20]}")
            return None
        print(f"found {inner_path} entry={target['i']} len={target['length']} off={target['offset']} z={target['zindex']}")
        data = _read_psarc_entry(reader, target, blocks, hdr["block_size"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"wrote {dest} ({len(data)} bytes)")
        return dest
    finally:
        reader.close()

def _read_psarc_entry(reader: DSARReader, entry, blocks, block_size: int) -> bytes:
    length = entry["length"]
    if length == 0:
        return b""
    out = bytearray()
    idx = entry["zindex"]
    # current compressed offset in uncompressed (.dec) space
    coff = entry["offset"]
    while len(out) < length:
        csize = blocks[idx]
        remain = length - len(out)
        if csize == 0:
            want = min(block_size, remain)
            out.extend(reader.read_range(coff, want))
            coff += want
        else:
            comp = reader.read_range(coff, csize)
            # 2026-11-05 (review): same strict rules as archive_io.EntryReader
            # — no silent raw fallback for a corrupt zlib stream
            want = min(block_size, remain)
            if len(comp) >= 2 and comp[0] == 0x78:
                data = zlib.decompress(comp)   # raises on corruption
            elif csize == want:
                data = comp                    # raw tail (TLOUKIT mod layout)
            else:
                raise ValueError(
                    f"block {idx}: {csize} B stored, {want} B logical, no zlib "
                    "header — corrupt block table or data")
            out.extend(data)
            coff += csize
        idx += 1
    assert len(out) == length, f"{len(out)} != {length}"
    return bytes(out)

if __name__ == "__main__":
    import json
    as_json = "--json" in sys.argv[1:]
    argv = [a for a in sys.argv[1:] if a != "--json"]
    psarc_path = pathlib.Path(argv[0])
    inner = argv[1]
    dest = pathlib.Path(argv[2])
    try:
        got = extract_single(psarc_path, inner, dest)
    except Exception as ex:
        got = None
        err = str(ex)
    else:
        err = None
    if as_json:
        import hashlib as _hl
        if got is not None and got.exists():
            print(json.dumps({"success": True, "path": str(got),
                              "size": got.stat().st_size,
                              "sha256": _hl.sha256(got.read_bytes()).hexdigest()}))
        else:
            print(json.dumps({"success": False, "error": err or f"NOT FOUND: {inner}"}))
        sys.exit(0 if got is not None else 1)
