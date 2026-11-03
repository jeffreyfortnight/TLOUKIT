"""Build a mod that moves the shoes up by 3 cm — proof that written streams are used.

Everything is the vanilla data except the position stream of the shoes submesh:
it is re-quantised into a new page and the submesh is repointed at it. If the
game shows the shoes floating, both the container edit (new page + fixups) and
the vertex encoder are confirmed at once.
"""
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
sys.path.insert(0, str(ROOT / "src" / "app"))
sys.path.insert(0, str(ROOT / "src" / "app" / "vendor"))
sys.path.insert(0, str(ROOT / "docs" / "analysis" / "pak_roundtrip"))

from pak_edit import PakEditor                 # noqa: E402
from pak_low import Pak                       # noqa: E402
import pak_geo_low as G                       # noqa: E402
from stream_roundtrip import read_stream, decode, encode   # noqa: E402
import psarc_write as W                       # noqa: E402

PAK_PATH = "actor97/ellie-intergalactic-body.pak"
SHIFT = 0.03
# PAK space is Y-up (verified: pak y -0.003..0.150 == Blender z -0.003..0.15)
SHIFT_AXIS = 1
PAD = 32


def quantise(values, widths, scale, bias):
    """Encode with a new bbox and return (blob, scale, bias)."""
    out = np.zeros((values.shape[0], 4), dtype=np.float64)
    new_scale = list(scale)
    new_bias = list(bias)
    for k, w in enumerate(widths):
        if not w:
            continue
        lo = float(values[:, k].min())
        hi = float(values[:, k].max())
        step = (hi - lo) / ((1 << w) - 1) if hi > lo else 1.0
        new_scale[k] = step
        new_bias[k] = lo
        out[:, k] = values[:, k]
    st = dict(n=values.shape[0], bits=sum(widths), widths=tuple(widths),
              scale=tuple(new_scale), bias=tuple(new_bias))
    return encode(out, st), new_scale, new_bias


def main():
    src = ROOT / "docs" / "analysis" / "pak_roundtrip" / "vanilla_body.pak"
    data = src.read_bytes()
    pk = Pak(src)
    pk.parse_header()
    pk.scan_res_items()
    subs = G.parse_submeshes_192(pk)
    s = subs[0]
    st = read_stream(pk, s["pStream"], 0)
    pos = decode(pk, st)
    print("shoes submesh", s["i"], "nv", s["nv"], "widths", st["widths"])

    pos[:, SHIFT_AXIS] += SHIFT
    blob, scale, bias = quantise(pos, st["widths"], st["scale"], st["bias"])
    print("re-encoded", len(blob), "bytes (was", st["size"], ")")

    ed = PakEditor(data)
    _val, src_page = ed.pointer_field(s["pStream"])
    # The new page carries the flag of the page the buffer came from: that flag
    # describes what kind of data the page holds.
    flag = ed.pages[src_page][2]
    page = ed.add_page(b"\0" * PAD + blob, flag=flag)
    ed.repoint(s["pStream"], page, PAD)
    print("new page", page, "flag", flag, "(source page", src_page, "flag", flag, ")")

    # stream descriptor: new size, scale and bias (type/widths stay identical)
    desc = s["pStream"]
    ed.patch_u32(desc + 16, len(blob))
    import struct
    for k in range(4):
        struct.pack_into("<f", ed.data, desc + 32 + 4 * k, scale[k])
        struct.pack_into("<f", ed.data, desc + 48 + 4 * k, bias[k])
    # submesh bbox, so validators and the engine see the real extents
    mn, mx = pos[:, :3].min(axis=0), pos[:, :3].max(axis=0)
    for k in range(3):
        struct.pack_into("<f", ed.data, s["base"] + 4 * k, mn[k])
        struct.pack_into("<f", ed.data, s["base"] + 16 + 4 * k, mx[k])

    out = ed.build()
    print("pak rebuilt:", len(out), "bytes")

    # verify through our own reader
    import tempfile
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="tloukit-shift-")) / "v.pak"
    tmp.write_bytes(out)
    chk = Pak(tmp)
    chk.parse_header()
    chk.scan_res_items()
    s2 = G.parse_submeshes_192(chk)[0]
    st2 = read_stream(chk, s2["pStream"], 0)
    pos2 = decode(chk, st2)
    dz = float((pos2[:, SHIFT_AXIS] - pos[:, SHIFT_AXIS]).max())
    print("read back: nv", s2["nv"], "| max axis error vs intended", round(abs(dz), 6))

    image = W.build_psarc([(PAK_PATH, out)])
    mod = ROOT / "my_projects" / "tloukit_shoes_shift.psarc"
    mod.write_bytes(W.wrap_dsar(image, codec="lz4"))
    print("mod:", mod, mod.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
