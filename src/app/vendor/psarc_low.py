"""Low Extractor - PSARC (PSAR) parser/extractor.
KNOWN: header BE struct verified on local .dec files (PSAR v1.4 zlib).
  Spec sources: psdevwiki table, RocksmithToolkit PSARC.cs, rs-utils psarc.py.
  Entry: md5[16] + zIndex BE32 + length 5B BE40 + offset 5B BE40 = 30B.
  Block table: uint16 per block (blocksize 64k -> bNum=2).
  Entry0 = manifest (newline separated paths).
Status: KNOWN for header; INFERRED for extraction until tested on local .dec.
"""
import struct
import pathlib
import zlib
import hashlib

ENTRY_SIZE = 30

def parse_header(f):
    f.seek(0)
    hdr = f.read(32)
    assert len(hdr) == 32, "short header"
    magic = hdr[0:4]
    assert magic == b"PSAR", f"bad magic {magic!r}"
    ver = struct.unpack(">I", hdr[4:8])[0]
    comp = hdr[8:12]
    toc_len, toc_entry_size, num_files, block_size, flags = struct.unpack(">IIIII", hdr[12:32])
    return {
        "magic": magic, "ver": ver, "comp": comp,
        "toc_len": toc_len, "toc_entry_size": toc_entry_size,
        "num_files": num_files, "block_size": block_size, "flags": flags,
    }

def read_u40be(b5: bytes) -> int:
    return struct.unpack(">Q", b"\x00\x00\x00" + b5)[0]

def parse_toc(f, hdr):
    toc_len = hdr["toc_len"]
    n = hdr["num_files"]
    es = hdr["toc_entry_size"]
    assert es == ENTRY_SIZE, f"unexpected entry size {es}"
    f.seek(32)
    toc_raw = f.read(toc_len - 32)
    assert len(toc_raw) == toc_len - 32
    # NOTE: flags 0x0C observed; bit 2 (value 4) would mean encrypted in some tools,
    # but local files show plaintext manifest paths, so treat as NOT encrypted.
    # Status: INFERRED (needs validation: if manifest fails to decompress, revisit).
    entries = []
    off = 0
    for i in range(n):
        e = toc_raw[off:off+es]
        md5 = e[0:16]
        zindex = struct.unpack(">I", e[16:20])[0]
        length = read_u40be(e[20:25])
        offset = read_u40be(e[25:30])
        entries.append({"i": i, "md5": md5, "zindex": zindex, "length": length, "offset": offset})
        off += es
    # remaining bytes = block size table (uint16 since block_size==65536 -> bNum=2)
    rest = toc_raw[off:]
    assert len(rest) % 2 == 0, f"block table odd len {len(rest)}"
    blocks = list(struct.unpack(">%dH" % (len(rest)//2), rest)) if rest else []
    return entries, blocks

def extract_entry(f, entry, blocks, block_size):
    length = entry["length"]
    if length == 0:
        return b""
    zindex = entry["zindex"]
    offset = entry["offset"]
    out = bytearray()
    idx = zindex
    f.seek(offset)
    # KNOWN: local mod archives store blocks RAW (block table mostly 0).
    # INFERRED general rule (from rs-utils/reiso logic + local proof):
    #   csize==0 -> full raw block_size;
    #   csize!=0 -> read csize bytes; if zlib-decompressible use it, else raw.
    #   This handles both uncompressed mod psarcs and compressed game psarcs.
    while len(out) < length:
        if idx >= len(blocks):
            raise ValueError(f"block index {idx} out of range (have {len(blocks)})")
        csize = blocks[idx]
        remain = length - len(out)
        if csize == 0:
            want = min(block_size, remain)
            data = f.read(want)
            if len(data) != want:
                raise ValueError("short raw read")
            out.extend(data)
        else:
            comp = f.read(csize)
            if len(comp) != csize:
                raise ValueError("short compressed read")
            # 2026-11-05 (review): same strict rules as archive_io.EntryReader
            # (the canonical decoder): raw only for the exact-size tail
            # without a zlib header; a corrupt zlib stream raises instead of
            # silently becoming raw garbage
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
        idx += 1
    if len(out) != length:
        raise ValueError(f"length mismatch: got {len(out)} want {length}")
    return bytes(out)

def _split_manifest(manifest_bytes: bytes):
    # KNOWN: local mod manifests are NUL-separated (not newline).
    # Support both: split on NUL, fall back to whitespace/newlines.
    if b"\x00" in manifest_bytes:
        parts = [p.decode("utf-8", errors="strict") for p in manifest_bytes.split(b"\x00")]
        return [p for p in parts if p != ""]
    text = manifest_bytes.decode("utf-8", errors="replace")
    return [p for p in text.splitlines() if p != ""]

def list_manifest(dec_path: pathlib.Path):
    with open(dec_path, "rb") as f:
        hdr = parse_header(f)
        entries, blocks = parse_toc(f, hdr)
        manifest_bytes = extract_entry(f, entries[0], blocks, hdr["block_size"])
        paths = _split_manifest(manifest_bytes)
        return hdr, entries, blocks, paths, manifest_bytes

def map_entries(entries, paths):
    # KNOWN: TOC entries are NOT in manifest order; match via MD5(path).
    # Verified 22/22 and 23/23 on local mod archives.
    bymd5 = {}
    for e in entries[1:]:
        bymd5[e["md5"].hex()] = e
    mapped = []
    for rel in paths:
        h = hashlib.md5(rel.encode("utf-8")).hexdigest()
        e = bymd5.get(h)
        if e is None:
            raise ValueError(f"no TOC entry for manifest path {rel!r} md5={h}")
        mapped.append((e, rel))
    return mapped

def extract_all(dec_path: pathlib.Path, out_dir: pathlib.Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(dec_path, "rb") as f:
        hdr = parse_header(f)
        entries, blocks = parse_toc(f, hdr)
        manifest_bytes = extract_entry(f, entries[0], blocks, hdr["block_size"])
        paths = _split_manifest(manifest_bytes)
        assert len(paths) == len(entries) - 1, f"manifest {len(paths)} vs entries {len(entries)-1}"
        (out_dir / "_manifest.txt").write_text("\n".join(paths) + "\n", encoding="utf-8")
        (out_dir / "_header.txt").write_text(repr(hdr) + "\n", encoding="utf-8")
        for e, rel in map_entries(entries, paths):
            # sanitize: strip leading slashes
            rel_s = rel.lstrip("/\\")
            dest = out_dir / rel_s
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = extract_entry(f, e, blocks, hdr["block_size"])
            # verify md5 of path matches entry md5 (KNOWN check from spec)
            calc = hashlib.md5(rel.encode("utf-8")).digest()
            md5ok = (calc == e["md5"])
            dest.write_bytes(data)
            print(f"[{e['i']}] {rel} len={e['length']} md5ok={md5ok} -> {dest}")
    return paths

if __name__ == "__main__":
    import sys
    dec = pathlib.Path(sys.argv[1])
    if len(sys.argv) > 2 and sys.argv[2] == "--list":
        hdr, entries, blocks, paths, _ = list_manifest(dec)
        print("HDR:", hdr)
        print(f"entries={len(entries)} blocks={len(blocks)}")
        for e, p in map_entries(entries, paths):
            print(f"  [{e['i']}] z={e['zindex']} len={e['length']} off={e['offset']} {p}")
    else:
        out = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else dec.with_suffix(".extracted")
        extract_all(dec, out)
