"""Header-only PAK classification (pak_caps.probe_entry) and the staging pre-filter.

2026-10-26 review. A whole-PSARC export expands to every `.pak` in the index:
sp-common.psarc alone is 4060 PAK / 30.10 GiB, of which 958 PAK (18.02 GiB,
mostly texturedict3 dictionaries) contain neither GEOMETRY_1 nor
JOINT_HIERARCHY. Staging them only to have the converter reject them wastes
disk and time, so the export classifies each PAK from its headers first.

The probe is proven against the authoritative parser on 3323 real PAKs with
0 mismatches (see docs/REVIEW_2026-10-26_...); these tests pin the contract on
committed real game bytes plus synthetic failure modes.
"""
import struct
import sys
from contextlib import closing
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1]
ROOT = SRC.parent
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

import pak_caps as CAPS  # noqa: E402
from archive_io import Archive, LocalReader  # noqa: E402
from vendor.astra_convert import Pak  # noqa: E402

VANILLA = ROOT / "data" / "vanilla_stage"
MESH = VANILLA / "ellie-body.pak"
SKELETON = VANILLA / "ellie-skel.pak"
NO_GEOMETRY = VANILLA / "aef-accessibility-phys.pak"


def _probe(path):
    with closing(LocalReader(path)) as r:
        return CAPS.probe_entry(r)


def test_mesh_pak_is_classified_as_geometry():
    res = _probe(MESH)
    assert res["ok"] and res["has_geometry"] is True
    assert "GEOMETRY_1" in res["types"]


def test_skeleton_pak_is_classified_as_skeleton():
    res = _probe(SKELETON)
    assert res["ok"] and res["has_geometry"] is False and res["has_skeleton"] is True


def test_data_pak_is_classified_as_neither():
    res = _probe(NO_GEOMETRY)
    assert res["ok"] and res["has_geometry"] is False and res["has_skeleton"] is False


@pytest.mark.parametrize("path", [MESH, SKELETON, NO_GEOMETRY])
def test_probe_agrees_with_the_authoritative_parser(path):
    truth = {item["type"] for item in Pak(path).items}
    res = _probe(path)
    assert res["has_geometry"] == ("GEOMETRY_1" in truth)
    assert res["has_skeleton"] == ("JOINT_HIERARCHY" in truth)


def test_texture_dictionary_container_is_not_droppable_by_accident(tmp_path):
    """magic 0x10A79 is a known container, so it is classified, not guessed."""
    p = tmp_path / "dict.pak"
    p.write_bytes(struct.pack("<11I", 0x10A79, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) + b"\0" * 8)
    res = _probe(p)
    assert res["ok"] is True and res["has_geometry"] is False
    assert res.get("container") == "texturedict"


def test_unknown_magic_is_fail_safe_not_dropped(tmp_path):
    p = tmp_path / "weird.pak"
    p.write_bytes(struct.pack("<11I", 0xDEAD, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) + b"\0" * 8)
    res = _probe(p)
    assert res["ok"] is False and "magic" in res["reason"]


def test_truncated_and_implausible_headers_are_fail_safe(tmp_path):
    small = tmp_path / "small.pak"
    small.write_bytes(b"\x79\x0a\0\0")
    assert _probe(small)["ok"] is False
    bogus = tmp_path / "bogus.pak"
    bogus.write_bytes(struct.pack("<11I", 0xA79, 0, 0, 0, 4000, 44, 0, 0, 0, 0, 0) + b"\0" * 8)
    assert _probe(bogus)["ok"] is False


def _make_psarc(path, files):
    """Minimal uncompressed PSARC (same writer the review regressions use)."""
    import hashlib
    import zlib
    contents = [("\n".join(files)).encode()] + list(files.values())
    bs = 65536
    blocks, payloads, entries, idx = [], [], [], 0
    for data in contents:
        pay = bytearray()
        start = idx
        for off in range(0, len(data), bs):
            raw = data[off:off + bs]
            c = zlib.compress(raw)
            if len(c) >= len(raw):
                c = raw
            blocks.append(0 if len(c) == bs else len(c))
            pay.extend(c)
            idx += 1
        entries.append((start, len(data), len(pay)))
        payloads.append(bytes(pay))
    toc = 32 + 30 * len(entries) + 2 * len(blocks)
    off = toc
    buf = bytearray(b"PSAR" + struct.pack(">I", 0x10004) + b"zlib"
                    + struct.pack(">5I", toc, 30, len(entries), bs, 0))
    for n, (zi, length, stored) in enumerate(entries):
        key = b"\0" * 16 if not n else hashlib.md5(list(files)[n - 1].encode()).digest()
        buf.extend(key + struct.pack(">I", zi) + length.to_bytes(5, "big")
                   + off.to_bytes(5, "big"))
        off += stored
    buf.extend(struct.pack(">" + str(len(blocks)) + "H", *blocks))
    buf.extend(b"".join(payloads))
    path.write_bytes(buf)


def test_whole_archive_filter_drops_only_unexportable_paks(tmp_path):
    """Real PAK bytes inside a real PSARC, exactly as a whole-archive export sees them."""
    from ui_main import Main

    archive = tmp_path / "sample.psarc"
    members = {"actor97/ellie-body.pak": MESH.read_bytes(),
               "actor97/ellie-skel.pak": SKELETON.read_bytes(),
               "pak68/aef-accessibility-phys.pak": NO_GEOMETRY.read_bytes()}
    _make_psarc(archive, members)
    inners = sorted(members)

    kept, dropped, dropped_bytes = Main._filter_stageable_paks(archive, inners, set())
    assert sorted(kept) == ["actor97/ellie-body.pak", "actor97/ellie-skel.pak"]
    assert dropped == 1 and dropped_bytes == len(members["pak68/aef-accessibility-phys.pak"])


def test_explicitly_picked_pak_is_never_filtered_out(tmp_path):
    from ui_main import Main

    archive = tmp_path / "sample.psarc"
    members = {"actor97/ellie-body.pak": MESH.read_bytes(),
               "pak68/aef-accessibility-phys.pak": NO_GEOMETRY.read_bytes()}
    _make_psarc(archive, members)
    explicit = {(archive, "pak68/aef-accessibility-phys.pak")}
    kept, dropped, _ = Main._filter_stageable_paks(archive, sorted(members), explicit)
    assert sorted(kept) == sorted(members) and dropped == 0
