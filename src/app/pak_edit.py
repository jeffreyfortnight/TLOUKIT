"""Edit an existing PAK in place: append a page, repoint a pointer, patch a field.

The recipe is taken from a rebuilt pak made by a working tool (Model Replacer
ModKit): the header grows by one page-table entry, every page start shifts by
the same amount, and the pointer fields that move to the new page get their
fixup page id rewritten. Nothing else in the file changes, so every structure
we do not understand stays byte-identical.

Layout of the header (all little-endian u32 unless noted):

    0   magic (2681)
    4   hdrSize
    8   loginIdx
    12  loginOff
    16  pageCt
    20  pageTable      (44 in every pak seen so far)
    24  numFix
    28  fixOff         (== pageTable + 12 * pageCt)
    pageTable: pageCt * (u32 start, u32 size, u32 flags)
    fixOff:    u32 pe, u32 do, u32 numLogin
    do:        numLogin * (u16 page_of_field, u16 page_of_value, u32 offset)
    hdrSize == do + numLogin * 8
"""
import struct

HEADER = 44
PAGE_ENTRY = 12
FIX_HEAD = 12
FIX_ENTRY = 8


def _align16(value):
    return (value + 15) & ~15


class PakEditor:
    def __init__(self, data):
        self.data = bytearray(data)
        (self.magic, self.hdr_size, self.login_idx, self.login_off,
         self.page_ct, self.page_table, self.num_fix, self.fix_off) = \
            struct.unpack_from('<8I', self.data, 0)
        if self.magic != 2681:
            raise ValueError('not a TLOU2 pak (magic %d)' % self.magic)
        self.pages = [struct.unpack_from('<3I', self.data, self.page_table + PAGE_ENTRY * i)
                      for i in range(self.page_ct)]
        self.pe, self.do, self.num_login = struct.unpack_from('<3I', self.data, self.fix_off)
        self.fixups = []
        for i in range(self.num_login):
            p1, p2, off = struct.unpack_from('<HHI', self.data, self.do + FIX_ENTRY * i)
            if p1 >= len(self.pages):
                raise ValueError('fixup %d names page %d of %d — corrupt header'
                                 % (i, p1, len(self.pages)))
            addr = self.pages[p1][0] + off
            self.fixups.append([p1, p2, off, addr, self.do + FIX_ENTRY * i])
        self.new_pages = []
        # Bytes 0x20..0x2B: (tail size, 0, unknown). The tail is the data that
        # follows the last page and is not covered by the page table; the header
        # records its size, so `pages_end + tail == file size` is an invariant.
        # New pages must therefore be inserted BEFORE the tail, not appended.
        self.tail_size = struct.unpack_from('<I', self.data, 32)[0]
        self.pages_end = self.pages[-1][0] + self.pages[-1][1] if self.pages else self.hdr_size
        if self.tail_size:
            self.tail_start = len(self.data) - self.tail_size
        else:
            self.tail_start = len(self.data)
        if self.tail_start < self.pages_end:
            # explicit raise, not assert: this guard must survive `python -O`,
            # it protects the write path against a corrupt header
            raise ValueError('corrupt pak header: tail (%d) starts before the '
                             'last page ends (%d)' % (self.tail_start, self.pages_end))

    # ------------------------------------------------------------------ pages
    def add_page(self, payload, flag=None):
        """Queue a page at the end of the file; returns its future page id."""
        if flag is None:
            flag = self.pages[-1][2]
        page_id = self.page_ct + len(self.new_pages)
        self.new_pages.append((bytes(payload), flag))
        return page_id

    def page_payload(self, page_id):
        if page_id >= self.page_ct:
            return self.new_pages[page_id - self.page_ct][0]
        start, size, _ = self.pages[page_id]
        return bytes(self.data[start:start + size])

    # --------------------------------------------------------------- pointers
    def pointer_field(self, addr):
        """(raw value, page id or None) of the 8-byte pointer at `addr`."""
        value = struct.unpack_from('<q', self.data, addr)[0]
        for _p1, p2, _off, field, _pos in self.fixups:
            if field == addr:
                return value, p2
        return value, None

    def repoint(self, addr, page_id, value):
        """Make the pointer at `addr` point at `value` inside `page_id`."""
        for entry in self.fixups:
            if entry[3] == addr:
                entry[1] = page_id
                struct.pack_into('<q', self.data, addr, value)
                return True
        raise ValueError('no fixup for pointer field 0x%X' % addr)

    def patch_u32(self, addr, value):
        struct.pack_into('<I', self.data, addr, value)

    def read_u32(self, addr):
        return struct.unpack_from('<I', self.data, addr)[0]

    # ------------------------------------------------------------------ build
    def build(self):
        old_hdr = self.hdr_size
        page_ct = self.page_ct + len(self.new_pages)
        fix_off = self.page_table + PAGE_ENTRY * page_ct
        do = _align16(self.do + PAGE_ENTRY * len(self.new_pages))
        hdr_size = do + self.num_login * FIX_ENTRY
        delta = hdr_size - old_hdr

        starts = [start + delta for start, _size, _flag in self.pages]
        # New pages go right after the last existing page; the tail moves by
        # their total size, so `pages_end + tail_size == file size` still holds.
        cursor = self.pages_end + delta
        extra = []
        for payload, flag in self.new_pages:
            starts.append(cursor)
            extra.append((cursor, len(payload), flag))
            cursor += len(payload)
        new_total = cursor - (self.pages_end + delta)

        pages = [(starts[i], size, flag)
                 for i, (_start, size, flag) in enumerate(self.pages)] + extra

        # The header is rebuilt from the original bytes, not from scratch: the
        # 12 bytes between the fixed fields and the page table (0x20..0x2B) are
        # not documented, and zeroing them made the game crash on load.
        out = bytearray(self.data[:self.page_table])
        for start, size, flag in pages:
            out += struct.pack('<3I', start, size, flag)
        struct.pack_into('<8I', out, 0, self.magic, hdr_size, self.login_idx,
                         self.login_off, page_ct, self.page_table, self.num_fix, fix_off)
        out += struct.pack('<3I', self.pe, do, self.num_login)
        out += self.data[self.fix_off + FIX_HEAD:self.do]      # original gap
        if len(out) < do:
            out += b'\0' * (do - len(out))
        # A fixup entry says "the pointer field at pages[p1].start + off belongs
        # to page p2". The field moved with its page, so `off` stays valid and
        # only the page ids are rewritten — which is exactly what lets us send a
        # pointer into the newly appended page.
        for p1, p2, off, _addr, _pos in self.fixups:
            out += struct.pack('<HHI', p1, p2, off)
        if len(out) != hdr_size:
            raise ValueError('rebuilt header size %d != expected %d'
                             % (len(out), hdr_size))

        # pages (shifted by the header growth), then the new pages, then the
        # untouched tail — which is exactly where the header says it is.
        out += self.data[old_hdr:self.tail_start]
        for payload, _flag in self.new_pages:
            out += payload
        out += self.data[self.tail_start:]
        if len(out) != len(self.data) + delta + new_total:
            raise ValueError('rebuilt pak size %d != expected %d'
                             % (len(out), len(self.data) + delta + new_total))
        return bytes(out)
