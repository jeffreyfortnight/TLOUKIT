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
        # Failures are recorded instead of swallowed silently: a truncated or
        # corrupt page used to yield a partial item list with no message, and
        # a missing GEOMETRY_1 then blew up later as a cryptic None unpack.
        self.scan_errors = []
        for p, (start, size, _f) in enumerate(self.pages):
            br.seek(start + 12)
            try: pageSize = br.readUInt()
            except Exception as ex:
                self.scan_errors.append("page %d: %s" % (p, ex)); continue
            br.seek(2, 1)
            try: nEntries = br.readUShort()
            except Exception as ex:
                self.scan_errors.append("page %d: %s" % (p, ex)); continue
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
                except Exception as ex:
                    # the stream position inside this page is no longer
                    # trustworthy; note it and move to the next page
                    self.scan_errors.append("page %d: %s" % (p, ex))
                    break
        return self.res_items

