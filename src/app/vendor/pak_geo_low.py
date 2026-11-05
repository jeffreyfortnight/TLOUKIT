"""Low Extractor - ND TLOU2 Remastered PC geometry decoder (pure python).
Basis: fmt_nd_pak.py v1.53 (alphaZomega). Differences found vs v1.53:
  - submesh desc stride 192 (not 176) for Remastered PC. Status: KNOWN (3 descs verified).
  - desc+136=numVerts, +140=numIdx, +144=numStreams. Status: KNOWN (sub1/sub2 match streams).
    sub0 has desc nv=0 vs streams 1883 -> edge case, trust streams (INFERRED).
  - stream desc 64B T2 layout per fmt. Status: KNOWN.
  - quantized bit order LSB-first. Status: INFERRED (validate via bbox).
"""
import struct
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from pak_low import Pak, read_string_at

DESC_STRIDE = 192  # KNOWN for Remastered PC (was 176 in fmt v1.53 era)

def parse_submeshes_192(pk: Pak):
    if not pk.geo:
        raise ValueError("no GEOMETRY_1 found while scanning the pak — the file "
                         "is truncated, corrupt, or an unsupported layout")
    off, start = pk.geo
    br = pk.br
    br.seek(off + start + pk.pad + 40)
    base_addr = br.tell()
    subOff = struct.unpack('<q', br.read(8))[0] + pk.pages[pk.pointer_page[base_addr]][0]
    # geo head numbers
    br.seek(off + start + pk.pad)
    ver = br.readUInt(); fg = br.readUInt()
    nSub = br.readUInt(); nLOD = br.readUInt(); nMat = br.readUInt()
    subs = []
    for i in range(nSub):
        base = subOff + DESC_STRIDE * i
        br.seek(base)
        d = br.read(DESC_STRIDE)
        bbox = struct.unpack('<8f', d[:32])
        def ptr_at(k):
            # v == 0 is a legitimate "no pointer here"; anything else must
            # resolve through the fixup page or the pak layout is broken —
            # returning 0 here used to feed garbage offsets into swaps.
            v = struct.unpack('<q', d[k:k+8])[0]
            pid = pk.pointer_page.get(base + k)
            if v == 0:
                return 0
            if v < 0 or pid is None:
                raise ValueError(
                    f"submesh {i}: pointer field +{k} (raw {v}) has no fixup "
                    "page — refusing to guess the offset")
            return v + pk.pages[pid][0]
        nameptr = ptr_at(32)
        sname = read_string_at(br, nameptr).split("|")[-1] if nameptr else f"submesh_{i}"
        pStream = ptr_at(48)
        pIdx = ptr_at(64)
        pMat = ptr_at(72)
        skOff = ptr_at(88)
        nrmOff = ptr_at(120)
        nv, ni, nSrc, nDef = struct.unpack('<4I', d[136:152])
        u152, u156 = struct.unpack('<2I', d[152:160])
        u168, u172 = struct.unpack('<2I', d[168:176])
        subs.append(dict(i=i, base=base, name=sname, bbox=bbox, pStream=pStream,
                         pIdx=pIdx, pMat=pMat, skOff=skOff, nrmOff=nrmOff,
                         nv=nv, ni=ni, nSrc=nSrc, nDef=nDef,
                         u152=u152, u156=u156, u168=u168, u172=u172))
    return subs

def parse_streams(pk: Pak, pStream: int, nSrc: int):
    br = pk.br
    out = []
    for j in range(nSrc):
        br.seek(pStream + 64 * j)
        d = br.read(64)
        bo = struct.unpack('<q', d[0:8])[0]
        pid = pk.pointer_page.get(pStream + 64 * j)
        bOff = bo + pk.pages[pid][0] if (bo > 0 and pid is not None) else 0
        nv, ukn, bufSize = struct.unpack('<3I', d[8:20])
        # byte 20: compType, 21: unk2, 22: packed nibbles (unk3|stride)? fmt: readUByte, readUByte, readBits(4), readBits(4)
        ct = d[20]; u2 = d[21]; packed = d[22]; u4b = d[23]
        unk3 = packed & 0x0F; stride = (packed >> 4) & 0x0F  # INFERRED order; fmt reads unk3 then stride from same byte (bits low->high?) - validate
        sizes = (d[24], d[25], d[26], d[27])
        br.seek(pStream + 64 * j + 32)
        # qScale/qOffs at +32? fmt: after sizes, uknInt0 uint, then qScale 4f, qOffs 4f, +1 float
        # Our offset: d[28:32]=uknInt0, d[32:48]=qScale, d[48:64]=qOffs? but 64B desc ends at 64, no room for extra float. fmt reads 4+16+16+4=40 bytes after sizes(4)+... total 64? 8+12+1+1+1+1+4+4+4+16+16+4 = 72? Hmm recount.
        # Let's just parse per fmt sequential reads instead of fixed offsets.
        out.append(dict(j=j, bufOff=bOff, numVerts=nv, bufSize=bufSize, compType=ct,
                        stride=stride, unk3=unk3, sizes=sizes, raw=d.hex(' ')))
    return out

if __name__ == "__main__":
    import sys as _s
    pak_path = pathlib.Path(_s.argv[1])
    pk = Pak(pak_path); pk.parse_header(); pk.scan_res_items()
    subs = parse_submeshes_192(pk)
    print(f"submeshes: {len(subs)}")
    for s in subs[:12]:
        print(f"[{s['i']}] {s['name'][:80]} nv={s['nv']} ni={s['ni']} nSrc={s['nSrc']} u152={s['u152']} u168={s['u168']} u172={s['u172']}")
    # streams for first few with nSrc>0
    for s in subs[:6]:
        if s['nSrc'] and s['nSrc'] < 16 and s['pStream']:
            print(f"--- streams sub{s['i']} nSrc={s['nSrc']}")
            for st in parse_streams(pk, s['pStream'], min(s['nSrc'], 8)):
                print(f"   j={st['j']} nv={st['numVerts']} bufSize={st['bufSize']} type={st['compType']} stride={st['stride']} sizes={st['sizes']} bufOff=0x{st['bufOff']:X}")
