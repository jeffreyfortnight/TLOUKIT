"""List every VRAM_DESC item in a pak with the layout texture_format.PakView uses.

b = item + 16
  b+40   u32 payload offset (relative to pages_end)
  b+44   u32 constant 9216 (0x2400)
  b+48   u32 size?
  b+52   u32 dict id
  b+56   u64 key
  b+72   u32 format
  b+80   u32 mips, b+84 width, b+88 height
  b+112  name string (inline)
"""
import pathlib
import struct
import sys


class Pak:
    def __init__(self, data):
        self.data = data
        (self.magic, self.hdr_size, self.login_idx, self.login_off,
         self.page_ct, self.page_table, self.num_fix, self.fix_off) = \
            struct.unpack_from('<8I', data, 0)
        self.pages = [struct.unpack_from('<3I', data, self.page_table + 12 * i)
                      for i in range(self.page_ct)]
        self.payload_base = max(a + b for a, b, _ in self.pages)
        self.tail = struct.unpack_from('<I', data, 32)[0]
        self.items = []
        for start, size, _flag in self.pages:
            count = struct.unpack_from('<H', data, start + 18)[0]
            for i in range(count):
                name_off, item_off, _ = struct.unpack_from('<QII', data, start + 20 + 16 * i)
                addr = start + item_off
                np_ = struct.unpack_from('<Q', data, addr)[0]
                tp = struct.unpack_from('<Q', data, addr + 8)[0]
                self.items.append((self.cstr(start + np_), self.cstr(start + tp), addr))

    def cstr(self, off):
        end = self.data.find(b'\0', off)
        return self.data[off:end].decode('utf-8', 'replace')


def main():
    path = pathlib.Path(sys.argv[1])
    data = path.read_bytes()
    p = Pak(data)
    print(f'{path.name}: {len(data)} B, pages_end 0x{p.payload_base:X}, tail {p.tail} '
          f'(payload_base+tail = {p.payload_base + p.tail})')
    types = {}
    for name, typ, addr in p.items:
        types[typ] = types.get(typ, 0) + 1
    print('item types:', dict(sorted(types.items(), key=lambda kv: -kv[1])))
    print()
    rows = []
    for name, typ, addr in p.items:
        if typ != 'VRAM_DESC':
            continue
        b = addr + 16
        off, c2400, sz, dict_id = struct.unpack_from('<4I', data, b + 40)
        key = struct.unpack_from('<Q', data, b + 56)[0]
        fmt = struct.unpack_from('<I', data, b + 72)[0]
        mips, w, h = struct.unpack_from('<3I', data, b + 80)
        nm = p.cstr(b + 112)
        rows.append((off, addr, c2400, sz, dict_id, fmt, mips, w, h, key, nm))
    rows.sort()
    print(f'{len(rows)} VRAM_DESC records, sorted by payload offset')
    print(f'{"off":>8} {"end?":>8} {"+64":>6} {"+48":>6} {"dict":>5} {"fmt":>4} {"mip":>3} '
          f'{"w":>5} {"h":>5}  {"item":>8}  name')
    for off, addr, c2400, sz, dict_id, fmt, mips, w, h, key, nm in rows:
        print(f'{off:8d} {off + c2400:8d} {c2400:6d} {sz:6d} {dict_id:5d} {fmt:4d} '
              f'{mips:3d} {w:5d} {h:5d}  0x{addr:06X}  {nm[-70:]}')


if __name__ == '__main__':
    main()
