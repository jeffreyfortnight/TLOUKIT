"""Bisect the crash: same visible change, but written IN PLACE.

The previous mod added a page and repointed a pointer. This one keeps the file
layout untouched — the new position buffer is exactly the same size as the old
one, so it is written over it, and only the stream descriptor's scale/bias are
patched.

If the game renders this, the vertex encoder is fine and the fault is in the
page/pointer machinery. If it still crashes, the fault is in the data or the
descriptor.
"""
import pathlib
import struct
import sys

import numpy as np

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
sys.path.insert(0, str(ROOT / "src" / "app"))
sys.path.insert(0, str(ROOT / "src" / "app" / "vendor"))
sys.path.insert(0, str(ROOT / "docs" / "analysis" / "pak_roundtrip"))

from pak_low import Pak                       # noqa: E402
import pak_geo_low as G                       # noqa: E402
from stream_roundtrip import read_stream, decode, encode   # noqa: E402
import psarc_write as W                       # noqa: E402

PAK_PATH = "actor97/ellie-intergalactic-body.pak"
SHIFT = 0.03


def main():
    src = ROOT / "docs" / "analysis" / "pak_roundtrip" / "vanilla_body.pak"
    raw = bytearray(src.read_bytes())
    pk = Pak(src)
    pk.parse_header()
    pk.scan_res_items()
    s = G.parse_submeshes_192(pk)[0]
    st = read_stream(pk, s["pStream"], 0)
    pos = decode(pk, st)
    print("nv", s["nv"], "widths", st["widths"], "size", st["size"])

    pos[:, 2] += SHIFT
    scale = [0.0] * 4
    bias = [0.0] * 4
    vals = np.zeros((pos.shape[0], 4))
    for k, w in enumerate(st["widths"]):
        if not w:
            continue
        lo = float(pos[:, k].min())
        hi = float(pos[:, k].max())
        scale[k] = (hi - lo) / ((1 << w) - 1) if hi > lo else 1.0
        bias[k] = lo
        vals[:, k] = pos[:, k]
    blob = encode(vals, dict(n=pos.shape[0], bits=sum(st["widths"]),
                             widths=st["widths"], scale=tuple(scale), bias=tuple(bias)))
    print("new blob", len(blob), "bytes vs old", st["size"])
    assert len(blob) == st["size"], "in-place write needs an identical size"

    raw[st["off"]:st["off"] + st["size"]] = blob
    desc = s["pStream"]
    for k in range(4):
        struct.pack_into("<f", raw, desc + 32 + 4 * k, scale[k])
        struct.pack_into("<f", raw, desc + 48 + 4 * k, bias[k])

    out = bytes(raw)
    print("pak size unchanged:", len(out) == src.stat().st_size)

    image = W.build_psarc([(PAK_PATH, out)])
    mod = ROOT / "my_projects" / "tloukit_shoes_shift_inplace.psarc"
    mod.write_bytes(W.wrap_dsar(image, codec="lz4"))
    print("mod:", mod.name, mod.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
