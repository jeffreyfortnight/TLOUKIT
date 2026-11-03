"""Find BC texture blobs inside a pak by their block statistics.

Real BC1 data does not look like random bytes:

  * the encoder writes color0 > color1 for four-colour blocks (and the opposite
    for the one-bit-alpha mode), so the two u16 endpoints are almost always
    ordered — random data is ordered 50 % of the time;
  * flat areas produce blocks whose four index bytes are identical (0x00, 0xAA,
    0xFF), which random bytes almost never do.

The scanner slides a window over the file, scores each block, and reports the
regions where both signals are strong. Those are the texture payloads.
"""
import pathlib
import sys

import numpy as np

BLOCK = 8


def block_signals(data):
    n = len(data) // BLOCK
    b = np.frombuffer(data[:n * BLOCK], dtype=np.uint8).reshape(n, BLOCK)
    c0 = b[:, 0].astype(np.uint16) | (b[:, 1].astype(np.uint16) << 8)
    c1 = b[:, 2].astype(np.uint16) | (b[:, 3].astype(np.uint16) << 8)
    ordered = c0 > c1
    idx = b[:, 4:8]
    flat = (idx[:, 0] == idx[:, 1]) & (idx[:, 1] == idx[:, 2]) & (idx[:, 2] == idx[:, 3])
    return ordered, flat


def scan(data, window_blocks=512, step_blocks=64):
    ordered, flat = block_signals(data)
    n = len(ordered)
    win = window_blocks
    out = []
    for start in range(0, max(1, n - win), step_blocks):
        o = ordered[start:start + win].mean()
        f = flat[start:start + win].mean()
        # ordered alone is 0.5 for noise; require it high AND some flat blocks
        score = (o - 0.5) * 2.0 + f * 4.0
        out.append((score, start * BLOCK, o, f))
    out.sort(reverse=True)
    return out


def main():
    path = pathlib.Path(sys.argv[1])
    data = path.read_bytes()
    print(f'{path.name}: {len(data)} bytes, {len(data)//BLOCK} blocks')
    top = scan(data)
    print('top regions (score, offset, ordered%, flat%):')
    seen = []
    for score, off, o, f in top[:400]:
        if any(abs(off - s) < 8192 for s in seen):
            continue
        seen.append(off)
        print(f'  {score:6.3f}  {off:9d} (0x{off:07X})  ordered {o*100:5.1f}%  flat {f*100:5.1f}%')
        if len(seen) >= 12:
            break


if __name__ == '__main__':
    main()
