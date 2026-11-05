"""Independent check of the built-mod texture edit: geometry must not move.

Reads a real built mod, replaces one colour slot with a generated PNG of the
same resolution, writes it back and compares the two paks:

  * every header byte outside the texture's 8-byte key must be identical
    (that is the submesh table, the stream pointers, the index buffers and
    the page table);
  * the texture payload must differ (that is the point of the edit).

usage: python verify_edit_mod.py <mod.psarc>
"""
import pathlib
import struct
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "src" / "app"))
import game_mod as GM          # noqa: E402
import pak_texture as PT       # noqa: E402


def mask(blob, offsets):
    """Copy of `blob` with 8 zero bytes at every offset."""
    out = bytearray(blob)
    for off in offsets:
        out[off:off + 8] = b"\0" * 8
    return bytes(out)


def main(mod):
    mod = pathlib.Path(mod)
    name, pak = GM.read_mod_paks(str(mod))[0]
    base = PT.payload_base(pak)

    rows = PT.material_report(pak)
    colour = next(r for r in rows if r["role"] == "color")
    record = PT.record_by_key(pak, int(colour["key"], 16))
    print("slot      :", colour["label"], colour["fetch"])
    print("texture   :", record)
    print("key       :", colour["key"])

    size = record.width
    yy, xx = np.mgrid[0:size, 0:size]
    checker = (((xx // 64) + (yy // 64)) % 2).astype(np.uint8) * 255
    image = np.dstack([checker, 255 - checker, checker,
                       np.full((size, size), 255, np.uint8)])
    with tempfile.TemporaryDirectory() as tmp:
        png = pathlib.Path(tmp) / "checker.png"
        from PIL import Image
        Image.fromarray(image).save(png)
        loaded = GM._load_map(str(png), None)
        new_pak, info = PT.replace_and_rekey(pak, record, loaded,
                                             width=size, height=size)
        out = pathlib.Path(tmp) / "edited.psarc"
        GM.write_mod_paks(out, [(name, new_pak)])
        again = GM.read_mod_paks(str(out))[0][1]

    base_after = PT.payload_base(again)
    old_key = int(colour["key"], 16)
    new_key = int(info["key"], 16)
    old_offsets = PT.key_offsets(pak, old_key)
    new_offsets = PT.key_offsets(again, new_key)
    print("key bytes :", "%016X" % old_key, "->", "%016X" % new_key,
          "at", [hex(x) for x in old_offsets])

    header_before = mask(pak[:base], old_offsets)
    header_after = mask(again[:base_after], new_offsets)
    headers_equal = header_before == header_after
    payload_changed = pak[base:] != again[base_after:]
    print("header    :", len(header_before), "->", len(header_after),
          "identical apart from the key" if headers_equal else "CHANGED")
    print("payload   :", len(pak) - base, "->", len(again) - base_after,
          "changed" if payload_changed else "UNCHANGED")
    print("file      :", len(pak), "->", len(again))
    if not headers_equal:
        for i, (a, b) in enumerate(zip(header_before, header_after)):
            if a != b:
                print("first diff at 0x%X: %02X -> %02X" % (i, a, b))
                break

    rows2 = PT.material_report(again)
    colour2 = next(r for r in rows2 if r["fetch"] == colour["fetch"])
    print("row after :", colour2["key"], colour2["format"],
          "%dx%d" % (colour2["width"], colour2["height"]))

    ok = headers_equal and payload_changed and colour2["key"] != colour["key"]
    print("RESULT    :", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
