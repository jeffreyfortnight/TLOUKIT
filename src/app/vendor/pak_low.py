"""Low Extractor - ND .pak reader (pure python, no Noesis).
Basis: fmt_nd_pak.py v1.53 by alphaZomega (KNOWN reference).
Covers TLOU2 PC (magic 2681) header/pages/pointers/login/ResItems,
JOINT_HIERARCHY (bones) and GEOMETRY_1 header (submeshes/streams/skin).
Status per field: KNOWN where verified on local files, else INFERRED/UNKNOWN.
"""
import struct
import pathlib

class BitReader:
    """LE byte stream with bit-level reads (mimics NoeBitStream for our needs)."""
    def __init__(self, data: bytes):
        self.data = data
        self.byte_pos = 0
        self.bit_pos = 0  # 0..7 bit offset within current byte for readBits
    def tell(self): return self.byte_pos
    def seek(self, pos, whence=0):
        if whence == 0: self.byte_pos = pos
        elif whence == 1: self.byte_pos += pos
        elif whence == 2: self.byte_pos = len(self.data) + pos
        self.bit_pos = 0
        return self.byte_pos
    def _need(self, n):
        if self.byte_pos + n > len(self.data):
            raise ValueError(f"read past end: pos={self.byte_pos} need={n} size={len(self.data)}")
    def read(self, n):
        self._need(n); self.bit_pos = 0
        b = self.data[self.byte_pos:self.byte_pos+n]; self.byte_pos += n
        return b
    def readUByte(self): self._need(1); v = self.data[self.byte_pos]; self.byte_pos += 1; self.bit_pos=0; return v
    def readUInt(self): return struct.unpack('<I', self.read(4))[0]
    def readInt(self): return struct.unpack('<i', self.read(4))[0]
    def readUInt64(self): return struct.unpack('<Q', self.read(8))[0]
    def readInt64(self): return struct.unpack('<q', self.read(8))[0]
    def readUShort(self): return struct.unpack('<H', self.read(2))[0]
    def readFloat(self): return struct.unpack('<f', self.read(4))[0]
    def readHalf(self):
        import struct as _s
        h = self.readUShort()
        return _s.unpack('<e', _s.pack('<H', h))[0] if hasattr(_s, 'unpack') else float(h)
    def readString(self):
        # NUL-terminated ascii
        start = self.byte_pos
        while self.byte_pos < len(self.data) and self.data[self.byte_pos] != 0:
            self.byte_pos += 1
        s = self.data[start:self.byte_pos]
        if self.byte_pos < len(self.data): self.byte_pos += 1
        self.bit_pos = 0
        try: return s.decode('ascii')
        except Exception: return s.decode('utf-8', errors='replace')
    def readBits(self, n):
        # LSB-first bit reader across bytes (matches Noesis readBits for quantized streams;
        #  Status INFERRED - validate against known vertex data).
        if n == 0: return 0
        val = 0
        for i in range(n):
            if self.byte_pos >= len(self.data):
                raise ValueError("readBits past end")
            bit = (self.data[self.byte_pos] >> self.bit_pos) & 1
            val |= (bit << i)
            self.bit_pos += 1
            if self.bit_pos == 8:
                self.bit_pos = 0; self.byte_pos += 1
        return val

def read_string_at(br: BitReader, abs_off: int) -> str:
    cur = br.tell(); br.seek(abs_off); s = br.readString(); br.seek(cur); return s
def read_uint_at(br: BitReader, abs_off: int) -> int:
    cur = br.tell(); br.seek(abs_off); v = br.readUInt(); br.seek(cur); return v

class Pak:
    def __init__(self, path: pathlib.Path):
        self.path = path
        self.data = path.read_bytes()
        self.br = BitReader(self.data)
        self.pages = []          # (addr, size, flag)
        self.pointer_page = {}   # readAddr -> pageId
        self.login = []          # (page, offset)
        self.res_items = []      # (type, start, offset)
        self.joint = None        # (offset, start)
        self.geo = None
        self.is_tlou2 = True     # INFERRED default for our files; verified below
        self.pad = 48
        self.bones = []
        self.submeshes = []

    # ---- header ----
    def parse_header(self):
        br = self.br
        br.seek(0)
        magic = br.readUInt()
        assert magic == 2681, f"unexpected magic {magic} (want 2681 TLOU2 PC)"
        hdrSize = br.readUInt()
        loginIdx = br.readUInt(); loginOff = br.readUInt()
        pageCt = br.readUInt(); pageTable = br.readUInt()
        numFix = br.readUInt(); fixOff = br.readUInt()
        self.hdr = dict(magic=magic, hdrSize=hdrSize, loginIdx=loginIdx, loginOff=loginOff,
                        pageCt=pageCt, pageTable=pageTable, numFix=numFix, fixOff=fixOff)
        br.seek(pageTable)
        for _ in range(pageCt):
            a = br.readUInt(); b = br.readUInt(); c = br.readUInt()
            self.pages.append((a, b, c))
        br.seek(fixOff)
        _pe = br.readUInt(); _do = br.readUInt(); numLogin = br.readUInt()
        self.fix_head = (_pe, _do, numLogin)
        br.seek(_do)
        for _ in range(numLogin):
            p1 = br.readUShort(); p2 = br.readUShort(); po = br.readUInt()
            abs_addr = self.pages[p1][0] + po if p1 < len(self.pages) else po
            self.pointer_page[abs_addr] = p2
        # login table
        start0 = self.pages[loginIdx][0]
        login_abs = start0 + loginOff
        # isTLOU2 check: uint at login+32 == 74565
        v = read_uint_at(br, login_abs + 32)
        self.is_tlou2 = (v == 74565)
        self.pad = 48 if self.is_tlou2 else 32
        br.seek(login_abs + self.pad)
        count = br.readUInt()
        br.seek(4, 1)
        for _ in range(count):
            pg = br.readUInt(); off = br.readUInt()
            self.login.append((pg, off))
        return self.hdr

    def ptr(self):
        """readPointerFixup at current pos -> absolute file offset or raw offset."""
        br = self.br
        addr = br.tell()
        off = br.readInt64()
        if off > 0:
            pid = self.pointer_page.get(addr)
            if pid is not None:
                return off + self.pages[pid][0]
            # UNKNOWN pointer: raise loudly (no guessing per RE principle)
            raise ValueError(f"pointer at 0x{addr:X} off={off} has no fixup page (UNKNOWN)")
        return off

    def scan_res_items(self):
        br = self.br
        # TLOU2 path: iterate pages' page-header entries (fmt_nd_pak else-branch)
        for p, (start, size, _f) in enumerate(self.pages):
            br.seek(start + 12)
            try: pageSize = br.readUInt()
            except Exception: continue
            br.seek(2, 1)
            try: nEntries = br.readUShort()
            except Exception: continue
            for _ in range(nEntries):
                try:
                    name_ptr = br.readUInt64()
                    item_off = br.readUInt()
                    place = br.tell() + 4
                    iname = read_string_at(br, name_ptr + start)
                    br.seek(item_off + start)
                    iname_off = br.readUInt64(); tname_off = br.readUInt64()
                    itype = read_string_at(br, tname_off + start)
                    self.res_items.append((itype, start, item_off, iname))
                    if itype == "JOINT_HIERARCHY": self.joint = (item_off, start)
                    elif itype == "GEOMETRY_1": self.geo = (item_off, start)
                    br.seek(place)
                except Exception:
                    break
        return self.res_items

    # ---- joints ----
    def parse_joints(self):
        if not self.joint: return []
        br = self.br
        off, start = self.joint
        br.seek(off + start + 20 + self.pad)
        boneCount = br.readUInt()
        br.seek(8, 1)
        xformsOff = self.ptr()
        br.readUInt64(); br.readUInt64()  # flags, ukn
        namesOff = self.ptr()
        br.seek(xformsOff + 16)
        nodeCount = br.readUShort(); xformCount = br.readUShort()
        uknCount = br.readUShort(); br.readUShort()
        br.readUInt(); br.readUInt()
        headerSize = br.readUInt()
        br.readUInt(); br.readUInt()
        br.readUInt(); br.readUInt(); br.readUInt(); br.readUInt()
        hierarchyOff = br.readUInt()
        mats = []
        br.seek(xformsOff + headerSize)
        for _ in range(xformCount):
            sx, sy, sz = br.readFloat(), br.readFloat(), br.readFloat(); br.seek(4, 1)
            qx, qy, qz, qw = br.readFloat(), br.readFloat(), br.readFloat(), br.readFloat()
            px, py, pz = br.readFloat(), br.readFloat(), br.readFloat(); br.seek(4, 1)
            mats.append(dict(scale=(sx, sy, sz), quat=(qx, qy, qz, qw), pos=(px, py, pz)))
        br.seek(xformsOff + hierarchyOff + 20)
        hs = br.readUInt()
        br.seek(hs - 24, 1)
        parents = []
        for _ in range(boneCount):
            parents.append((br.readInt(), br.readInt(), br.readInt(), br.readInt()))
        names = []
        br.seek(namesOff)
        for _ in range(boneCount):
            br.seek(8, 1)
            np = self.ptr()  # ptr() already returns ABSOLUTE file offset (page base included)
            # BUG FIXED 2026-10-08: was read_string_at(br, np + start) -> double page base,
            # names came out as fragments ('t', 'er', '1', 'lper'). Measured on joel-skel:
            # np alone gives root/spinea/spineb/spinec/spined/neck. Null pointer -> no name.
            names.append(read_string_at(br, np) if np else "")
        self.bones = [dict(i=i, name=names[i], parent=parents[i][1],
                           group=parents[i][0], child=parents[i][2], chain=parents[i][3],
                           xform=mats[i] if i < len(mats) else None)
                      for i in range(boneCount)]
        self.joint_extra = dict(boneCount=boneCount, nodeCount=nodeCount, xformCount=xformCount)
        return self.bones

    # ---- geometry header ----
    def parse_geometry(self):
        if not self.geo: return []
        br = self.br
        off, start = self.geo
        br.seek(off + start + self.pad)
        ver = br.readUInt(); fg = br.readUInt()
        nSub = br.readUInt(); nLOD = br.readUInt(); nMat = br.readUInt()
        u4 = br.readUInt(); nSh = br.readUInt(); u6 = br.readUInt(); u7 = br.readUInt(); u8 = br.readUInt()
        subOff = self.ptr()
        uknStruct = self.ptr(); papT = self.ptr(); texD = self.ptr(); shD = self.ptr(); matD = self.ptr()
        self.geo_head = dict(version=ver, numSub=nSub, numLOD=nLOD, numMat=nMat, numShaders=nSh)
        subs = []
        for i in range(nSub):
            br.seek(subOff + 176 * i)
            bbox = [[br.readFloat() for _ in range(4)], [br.readFloat() for _ in range(4)]]
            npos = self.ptr()
            # name string at pointer
            sname_full = read_string_at(br, (npos or start) ) if npos else ""
            sname = sname_full.split("|")[-1] if sname_full else f"submesh_{i}"
            br.readUInt64()  # ukn64_0
            pStream = self.ptr()
            br.readUInt64()  # ukn64_1
            facesAddr = br.tell()
            pIdx = self.ptr()
            pMat = self.ptr()
            br.readUInt64(); skOff = self.ptr()
            br.readUInt64(); br.readUInt64()
            nrmAddr = br.tell(); nrmOff = self.ptr()
            br.readUInt64()
            nv = br.readUInt(); ni = br.readUInt(); nSrc = br.readUInt(); nDef = br.readUInt()
            # streams
            streams = []
            for j in range(nSrc):
                br.seek(pStream + 64 * j)
                buffAddr = br.tell()
                bOff = self.ptr()
                nVerts = br.readUInt(); uknI = br.readUInt(); bufSize = br.readUInt()
                ct = br.readUByte(); u2 = br.readUByte()
                b3 = br.readUByte(); stride = br.readUByte()  # packed nibbles? fmt reads bits(4)+bits(4): low=stride?
                # NOTE: fmt_nd_pak reads m_unk3=bits(4), m_stride=bits(4) from one byte.
                # Our readUByte split: need bit-exact. Status INFERRED.
                u4b = br.readUByte()
                sizes = [br.readUByte(), br.readUByte(), br.readUByte(), br.readUByte()]
                br.readUInt()
                qs = (br.readFloat(), br.readFloat(), br.readFloat(), br.readFloat())
                qo = (br.readFloat(), br.readFloat(), br.readFloat(), br.readFloat())
                br.readFloat()
                streams.append(dict(idx=j, compType=ct, stride_b=stride, sizes=sizes,
                                    qScale=qs, qOffs=qo, numVerts=nVerts, bufSize=bufSize,
                                    bufOff=bOff, bufAddr=buffAddr))
            # skin
            skin = None
            if skOff:
                cur = br.tell()
                br.seek(skOff)
                s0 = br.readUInt(); nW = br.readUInt(); s2 = br.readUInt(); s3 = br.readUInt()
                bIdx = self.ptr(); wOff = self.ptr()
                skin = dict(numWeights=nW, mapOff=bIdx, wOff=wOff)
                br.seek(cur)
            subs.append(dict(i=i, name=sname, numVerts=nv, numIdx=ni, facesOff=pIdx,
                             facesAddr=facesAddr, streams=streams, skin=skin, bbox=bbox,
                             matPtr=pMat, subOff=subOff + 176*i))
        self.submeshes = subs
        return subs
