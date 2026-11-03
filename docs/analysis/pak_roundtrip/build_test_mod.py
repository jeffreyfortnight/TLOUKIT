"""Build the first TLOUKIT-made mod: hide the Intergalactic shoes.

This exercises the whole chain we just built — PAK patch, PSARC, DSAR — with a
change the reference mod already proves is safe (nv/ni = 0).
"""
import pathlib
import sys

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
sys.path.insert(0, str(ROOT / "src" / "app"))
sys.path.insert(0, str(ROOT / "src" / "app" / "vendor"))

from archive_io import Archive      # noqa: E402
import pak_patch as PP              # noqa: E402
import psarc_write as W             # noqa: E402

GAME = pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\common\The Last of Us Part II\build\pc\main")
PAK_PATH = "actor97/ellie-intergalactic-body.pak"
OUT = ROOT / "my_projects" / "tloukit_hide_shoes.psarc"


def main():
    a = Archive(GAME / "sp-common.psarc")
    e = a.entry(PAK_PATH)
    original = e.read(0, e.size)
    a.close()
    print("vanilla pak:", len(original), "bytes")

    patched, hidden = PP.hide_submeshes_bytes(original, match="shoes")
    print("hidden submeshes:", len(hidden))
    for i, n in hidden:
        print("  ", i, n[:60])
    assert len(patched) == len(original), "patch must not change the file size"

    image = W.build_psarc([(PAK_PATH, patched)])
    blob = W.wrap_dsar(image, codec="lz4")
    OUT.write_bytes(blob)
    print("mod written:", OUT, len(blob) // 1024, "KB",
          "(inner PSARC", len(image) // 1024, "KB)")

    # verify through our own reader
    b = Archive(OUT)
    print("entries in mod:", b.names())
    entry = b.entry(PAK_PATH)
    got = entry.read(0, entry.size)
    b.close()
    print("pak identical after round-trip:", got == patched)
    subs = PP.list_submeshes_from_bytes(got)
    print("shoes after patch:", [(i, nv, ni) for i, n, nv, ni in subs if "shoes" in n.lower()])
    print("other submeshes untouched:", all(nv > 0 for i, n, nv, ni in subs if "shoes" not in n.lower()))


if __name__ == "__main__":
    main()
