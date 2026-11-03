"""Compare a vanilla pak with a pak rebuilt by a tool that replaces a texture.

Prints the page tables, then every differing region (grouped), then every
pointer field whose raw value changed. That tells us exactly which field the
tool repointed when it swapped texture data.
"""
import pathlib
import struct
import sys

from probe_vram import Pak, hexdump


def diff_ranges(a, b, min_gap=32):
    n = min(len(a), len(b))
    runs = []
    start = None
    i = 0
    while i < n:
        if a[i] != b[i]:
            if start is None:
                start = i
            i += 1
        else:
            if start is not None:
                runs.append((start, i))
                start = None
            i += 1
    if start is not None:
        runs.append((start, n))
    if len(a) != len(b):
        runs.append((n, max(len(a), len(b))))
    # merge runs separated by short identical gaps
    merged = []
    for s, e in runs:
        if merged and s - merged[-1][1] <= min_gap:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return merged


def main():
    pa = pathlib.Path(sys.argv[1])
    pb = pathlib.Path(sys.argv[2])
    a = pa.read_bytes()
    b = pb.read_bytes()
    A = Pak(a)
    B = Pak(b)
    for name, P, d in ((pa.name, A, a), (pb.name, B, b)):
        print(f'{name}: {len(d)} B, {P.page_ct} pages, {P.num_login} fixups, '
              f'hdr {P.hdr_size}, tail {P.tail}')
        for i, (st, sz, fl) in enumerate(P.pages):
            print(f'  page {i:2d}  start 0x{st:08X}  size 0x{sz:08X} ({sz:9d})  flags 0x{fl:X}')
        print()
    runs = diff_ranges(a, b)
    print(f'differing regions: {len(runs)}')
    for s, e in runs[:80]:
        print(f'  0x{s:08X}..0x{e:08X}  {e - s:8d} B')
    print()
    # pointer fields present in both (same absolute address) whose value changed
    print('pointer fields whose value changed (same address in both):')
    changed = 0
    for addr in sorted(set(A.by_addr) & set(B.by_addr)):
        va = struct.unpack_from('<q', a, addr)[0]
        vb = struct.unpack_from('<q', b, addr)[0]
        if va == vb:
            continue
        changed += 1
        p2a = A.by_addr[addr][0][1]
        p2b = B.by_addr[addr][0][1]
        ta = A.pages[p2a][0] + va if p2a < A.page_ct else None
        tb = B.pages[p2b][0] + vb if p2b < B.page_ct else None
        print(f'  0x{addr:08X}  val 0x{va:08X}->0x{vb:08X}  page {p2a}->{p2b}  '
              f'target 0x{ta:08X}->0x{tb:08X}')
    print(f'  total changed: {changed}')
    print()
    print('fixup entries only in the new pak (new pointer fields):')
    only = [e for e in B.fixups if e[3] not in A.by_addr]
    print(f'  {len(only)}')
    for p1, p2, off, addr in only[:40]:
        v = struct.unpack_from('<q', b, addr)[0]
        print(f'  field 0x{addr:08X} (page {p1} off 0x{off:X}) -> page {p2} val 0x{v:X}')


if __name__ == '__main__':
    main()
