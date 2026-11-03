"""Dump a VRAM_DESC record and list every pointer field inside it.

A pointer field is exactly what the fixup table says it is: an entry
(u16 field_page, u16 value_page, u32 offset) means the 8 bytes at
pages[field_page].start + offset hold a pointer into pages[value_page].
So instead of guessing which qwords are pointers, we ask the pak.
"""
import pathlib
import struct
import sys

import numpy as np


class Pak:
    def __init__(self, data):
        self.data = data
        (self.magic, self.hdr_size, self.login_idx, self.login_off,
         self.page_ct, self.page_table, self.num_fix, self.fix_off) = \
            struct.unpack_from('<8I', data, 0)
        assert self.magic == 2681, self.magic
        self.pages = [struct.unpack_from('<3I', data, self.page_table + 12 * i)
                      for i in range(self.page_ct)]
        self.pe, self.do, self.num_login = struct.unpack_from('<3I', data, self.fix_off)
        self.fixups = []
        for i in range(self.num_login):
            p1, p2, off = struct.unpack_from('<HHI', data, self.do + 8 * i)
            addr = self.pages[p1][0] + off
            self.fixups.append((p1, p2, off, addr))
        self.by_addr = {}
        for p1, p2, off, addr in self.fixups:
            self.by_addr.setdefault(addr, []).append((p1, p2, off))
        self.tail = struct.unpack_from('<I', data, 32)[0]

    def target(self, addr):
        value = struct.unpack_from('<q', self.data, addr)[0]
        fx = self.by_addr.get(addr)
        if not fx:
            return value, None, None
        p2 = fx[0][1]
        if p2 >= len(self.pages):
            return value, p2, None
        return value, p2, self.pages[p2][0] + value

    def cstr(self, addr, limit=200):
        end = self.data.find(b'\0', addr, addr + limit)
        if end < 0:
            end = addr + limit
        return self.data[addr:end]


def hexdump(data, base, width=16, limit=None):
    out = []
    n = len(data) if limit is None else min(limit, len(data))
    for i in range(0, n, width):
        chunk = data[i:i + width]
        hx = ' '.join('%02x' % b for b in chunk)
        asc = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        out.append('%08X  %-*s  |%s|' % (base + i, width * 3 - 1, hx, asc))
    return '\n'.join(out)


def main():
    path = pathlib.Path(sys.argv[1])
    rec = int(sys.argv[2], 0)
    length = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x140
    data = path.read_bytes()
    pak = Pak(data)
    print(f'{path.name}: {len(data)} B, {pak.page_ct} pages, {pak.num_login} fixups, tail {pak.tail}')
    print('pages:')
    for i, (st, sz, fl) in enumerate(pak.pages):
        print(f'  {i:2d}  start 0x{st:08X}  size 0x{sz:08X} ({sz:9d})  flags 0x{fl:X}')
    print()
    print(f'record @ 0x{rec:X}:')
    print(hexdump(data[rec:rec + length], rec))
    print()
    print('pointer fields inside the record (from the fixup table):')
    for off in range(0, length, 4):
        addr = rec + off
        if addr not in pak.by_addr:
            continue
        value, p2, tgt = pak.target(addr)
        desc = ''
        if tgt is not None:
            s = pak.cstr(tgt)
            if s and all(32 <= c < 127 for c in s):
                desc = '  "' + s.decode()[:100] + '"'
            else:
                desc = '  ' + data[tgt:tgt + 16].hex()
        print(f'  +0x{off:03X}  val 0x{value:08X}  page {p2}  -> 0x{tgt:08X}{desc}' if tgt is not None
              else f'  +0x{off:03X}  val 0x{value:08X}  page {p2}  -> out of range')
    print()
    print('all u32 in the record that look like offsets/sizes:')
    for off in range(0, length, 4):
        v = struct.unpack_from('<I', data, rec + off)[0]
        if v == 0:
            continue
        print(f'  +0x{off:03X}  {v:10d}  0x{v:08X}')


if __name__ == '__main__':
    main()
