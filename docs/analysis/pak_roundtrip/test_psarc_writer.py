"""Round-trip test for the PSARC/DSAR writer.

Takes the reference mod that works in the game, rebuilds its container from the
extracted files, and checks that every file comes back byte-identical.
"""
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE")
sys.path.insert(0, str(ROOT / "src" / "app"))
sys.path.insert(0, str(ROOT / "src" / "app" / "vendor"))

from archive_io import Archive          # noqa: E402
import psarc_write as W                 # noqa: E402

SRC = ROOT / "comunity mods" / "ellie_nude_vanilla.psarc"


def main():
    a = Archive(SRC)
    names = a.names()
    print("source entries:", len(names))
    files = []
    for name in names:
        e = a.entry(name)
        files.append((name, e.read(0, e.size)))
    a.close()
    print("extracted:", len(files), "files,",
          sum(len(d) for _, d in files) // (1 << 20), "MB")

    image = W.build_psarc(files)
    print("rebuilt PSARC:", len(image) // (1 << 20), "MB")

    blob = W.wrap_dsar(image, codec="lz4")
    print("rebuilt DSAR:", len(blob) // (1 << 20), "MB")

    out = pathlib.Path(tempfile.mkdtemp(prefix="tloukit-psarc-")) / "rebuilt.psarc"
    out.write_bytes(blob)

    b = Archive(out)
    got = b.names()
    print("reopened entries:", len(got), "order preserved:", got == names)
    bad = 0
    for name, data in files:
        e = b.entry(name)
        again = e.read(0, e.size)
        if again != data:
            bad += 1
            print("  MISMATCH", name, len(data), "vs", len(again))
    b.close()
    print("byte-identical files:", len(files) - bad, "of", len(files))

    # the raw image must be readable as a plain PSARC as well
    plain = pathlib.Path(out).with_name("plain.psarc")
    plain.write_bytes(image)
    c = Archive(plain)
    print("plain PSARC readable:", len(c.names()), "entries",
          "| identical:", c.names() == names)
    c.close()
    print("OK" if bad == 0 else "FAILED")


if __name__ == "__main__":
    main()
