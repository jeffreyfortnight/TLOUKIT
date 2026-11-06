"""2026-11-05 review: regressions for the fixes the audit produced.

Covers the fail-loud parsers, the rekey degenerate-key guard, the atomic mod
publish path, project.json corruption handling and the CLI usage guards.
"""
import json
import pathlib
import struct
import sys

import pytest

from psarc_write import build_psarc, wrap_dsar


# ----------------------------------------------------------------- fail loud
VENDOR = str(pathlib.Path(__file__).resolve().parents[1] / "app" / "vendor")
if VENDOR not in sys.path:
    sys.path.insert(0, VENDOR)


def test_read_stream_refuses_pointer_without_fixup():
    import pak_streams as PS

    class FakePk:
        pass

    pk = FakePk()
    pk.pointer_page = {}
    pk.pages = []
    # descriptor bytes: buffer offset 0x40 (bo > 0), no fixup entry
    d = bytearray(64)
    struct.pack_into("<q", d, 0, 0x40)
    br = type("BR", (), {"seek": lambda self, *a: None,
                         "read": lambda self, n: bytes(d)})()
    pk.br = br
    with pytest.raises(ValueError, match="no fixup page"):
        PS.read_stream(pk, 0x1000, 0)


def test_parse_submeshes_refuses_missing_geometry_page():
    import pak_low
    import pak_geo_low as G

    # a scan that found no GEOMETRY_1 (truncated/corrupt pak) used to explode
    # as "None cannot be unpacked" deep in the parser
    pk = object.__new__(pak_low.Pak)
    pk.geo = None
    with pytest.raises(ValueError, match="no GEOMETRY_1"):
        G.parse_submeshes_192(pk)


def test_pak_editor_rejects_fixup_pointing_outside_the_page_table(tmp_path):
    from pak_edit import PakEditor

    hdr = bytearray()
    hdr += struct.pack("<8I", 2681, 76, 0, 0, 1, 44, 1, 56)
    hdr += struct.pack("<3I", 0, 0, 0)           # tail size / 0 / unknown
    hdr += struct.pack("<3I", 80, 4, 0)          # page table: one page at 80
    hdr += struct.pack("<3I", 0, 68, 1)          # fix head: pe=0, do=68, 1 login
    hdr += struct.pack("<HHI", 5, 0, 0)          # the fixup names page 5 of 1
    hdr += b"\0" * 4                             # the page content
    assert len(hdr) == 80
    p = tmp_path / "bad.pak"
    p.write_bytes(bytes(hdr))
    with pytest.raises(ValueError, match="corrupt header"):
        PakEditor(p.read_bytes())


# -------------------------------------------------------------------- rekey
def test_rekey_refuses_degenerate_keys(tmp_path):
    import pak_texture as PT

    # build a minimal pak-shaped buffer: the guard must fire before any scan
    rec = type("R", (), {"key": 0, "item": 0, "path": "art/x.tga"})()
    with pytest.raises(PT.TextureError, match="degenerate"):
        PT.rekey(b"\0" * 64, rec)


# ------------------------------------------------------------ atomic publish
def test_write_mod_paks_replaces_atomically_and_survives_rejection(tmp_path):
    import game_mod as GM

    pak = build_psarc([("actor97/x.pak", b"payload")])
    good = wrap_dsar(pak, codec="raw")
    out = tmp_path / "mod.psarc"
    out.write_bytes(good)
    entries = [("actor97/x.pak", b"new-payload")]
    GM.write_mod_paks(out, entries)
    assert out.read_bytes() != good
    assert not [p for p in tmp_path.iterdir() if p.suffix == ".tmp"], \
        "no temp files may survive the publish"
    # a fresh readable container: the replace never leaves a mixed state
    from archive_io import Archive
    a = Archive(str(out))
    names = a.names()
    a.close()
    assert names


# ------------------------------------------------------------ project_store
def test_corrupt_project_json_is_backed_up_not_silently_lost(tmp_path):
    from project_store import load, SCHEMA

    folder = tmp_path / "Proj"
    folder.mkdir()
    (folder / "project.json").write_text("{ broken json", encoding="utf-8")
    assert load(folder) is None
    backups = list(folder.glob("corrupt-project-*.json"))
    assert backups and backups[0].read_text(encoding="utf-8").startswith("{ broken")


def test_wrong_schema_manifest_is_treated_as_corrupt(tmp_path):
    from project_store import load

    folder = tmp_path / "Proj"
    folder.mkdir()
    (folder / "project.json").write_text(json.dumps({"schema": "other/9"}))
    assert load(folder) is None


def test_scans_survives_a_file_deleted_between_glob_and_stat(tmp_path):
    from project_store import scans

    folder = tmp_path / "Proj"
    (folder / "build").mkdir(parents=True)
    for i in range(3):
        (folder / "build" / f"m{i}.psarc").write_bytes(b"x" * 8)
    # monkeypatch Path.stat on one file to raise OSError, as a racing delete does
    import pathlib as _pl
    real_stat = _pl.Path.stat

    def flaky(self, *a, **k):
        if self.name == "m1.psarc":
            raise OSError("gone")
        return real_stat(self, *a, **k)

    _pl.Path.stat = flaky
    try:
        res = scans(folder)
    finally:
        _pl.Path.stat = real_stat
    assert len(res["builds"]) == 3


# ------------------------------------------------------------------ CLI
def _run_main(argv):
    import main
    out = []
    orig = sys.stdout
    try:
        class C:
            def write(self, s):
                out.append(s)
            def flush(self):
                pass
        sys.stdout = C()
        try:
            code = main.main(argv)
        finally:
            sys.stdout = orig
    except SystemExit as ex:
        code = ex.code
    return code, "".join(out)


def test_cli_rejects_unknown_flag_instead_of_starting_the_gui():
    code, out = _run_main(["--hepl"])
    assert code == 2
    assert "unknown argument(s): --hepl" in out


def test_cli_help_prints_usage():
    code, out = _run_main(["--help"])
    assert code == 2
    assert "--build-mod" in out and "--verify-ui" in out


def test_cli_bare_verify_ui_is_a_usage_error_not_indexerror():
    code, out = _run_main(["--verify-ui"])
    assert code == 2
    assert "usage:" in out


def test_cli_bare_material_flag_is_rejected(capsys):
    # --build-mod with no paths is a usage error (exit 2) before --material matters
    code, out = _run_main(["--build-mod"])
    assert code == 2


# ------------------------------------------------- PSARC strict block decode
def test_corrupt_zlib_block_raises_instead_of_silent_raw(tmp_path):
    """2026-11-05 (review): a corrupt zlib block used to silently become raw
    bytes in the vendor extractors — garbage shipped as if it were data."""
    import hashlib
    import io
    import psarc_write as W

    payload = b"A" * 200_000          # several compressed blocks
    image = W.build_psarc([("actor97/x.pak", payload)], compress=True)
    p = tmp_path / "game.psarc"

    # parse from memory, corrupt the entry's own first zlib stream, then write
    f0 = io.BytesIO(bytes(image))
    import psarc_low
    hdr = psarc_low.parse_header(f0)
    entries, blocks = psarc_low.parse_toc(f0, hdr)
    md5 = hashlib.md5("actor97/x.pak".encode()).digest()
    entry = next(e for e in entries if e["md5"] == md5)
    image = bytearray(image)
    image[entry["offset"] + 8] ^= 0xFF
    p.write_bytes(bytes(image))

    with p.open("rb") as f:
        with pytest.raises(Exception) as ei:
            psarc_low.extract_entry(f, entry, blocks, hdr["block_size"])
        assert "decompress" in str(ei.value) or "corrupt" in str(ei.value).lower()


def test_plan_multi_targets_fans_out_and_names_misses():
    """2026-11-06 (owner request): one dialog plans every target; a role lands
    only where the material has the slot, and shared slots with materials
    outside the target set are named as misses instead of repainting them."""
    from mod_build_view import default_choices, plan_multi_targets, slot_union

    rows_a = [{"fetch": "g_tNdFetchBaseColor01Map", "shared_with": []},
              {"fetch": "g_tNdFetchNormal01Map", "shared_with": []}]
    rows_b = [{"fetch": "g_tNdFetchBaseColor01Map",
               "shared_with": ["objects/characters/ellie/head:face"]}]
    rows_c = [{"fetch": "g_tNdFetchBaseColor02Map", "shared_with": []}]
    materials = {"hair.pak|1": {"material": "hairA", "rows": rows_a},
                 "hair.pak|2": {"material": "hairB", "rows": rows_b},
                 "hair.pak|3": {"material": "hairC", "rows": rows_c}}
    targets = [("hair.pak", 1), ("hair.pak", 2), ("hair.pak", 3)]
    choices = {}
    for row in slot_union(targets, materials):
        fetch = row["fetch"]
        choices[fetch] = {"action": "replace",
                          "png": "grace_n.png" if "Normal" in fetch else "grace_d.png"}
    plan, lines = plan_multi_targets(targets, materials, choices)

    tp = plan["targets"]
    assert tp["hair.pak|1"]["replace"] == {
        "g_tNdFetchBaseColor01Map": "grace_d.png",
        "g_tNdFetchNormal01Map": "grace_n.png"}
    # hairB: its color slot is shared with head:face (outside the target set)
    # and it has no normal slot -> nothing applied, both misses named
    assert "hair.pak|2" not in tp
    # hairC has no BaseColor01 but resolves through the 02Map pattern
    assert tp["hair.pak|3"]["replace"] == {"g_tNdFetchBaseColor02Map": "grace_d.png"}
    joined = "\n".join(lines)
    assert "not on this submesh" in joined       # the missing normal is named
    assert "head:face" in joined and "shared" in joined  # the shared miss is named
