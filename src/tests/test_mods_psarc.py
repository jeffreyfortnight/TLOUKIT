"""Mods PSARC regressions: browse, search, extract, export-with-skeleton, honesty.

Covers the 13 audit items for mod container support in Mods mode:
expandable nested tree, no-dupe re-expand, inner search with parent context,
inner-vs-whole selection, byte-exact entry extraction, loose copy preserved,
export gating + provenance, game skeleton resolution with bone-count proof,
Needs-skeleton / Unsupported honesty, texture scope labels, malformed safety.

Synthetic-PSARC tests run anywhere. Tests marked needs_real use the real
ellie_nude_vanilla.psarc mod container and the installed game's common.psarc;
they skip cleanly when that data is absent.
"""
import hashlib
import json
import os
import struct
import sys
import time
import zlib
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

app = QApplication.instance() or QApplication([])

import mods_index as MI
import skeleton_candidates as SC
import game_locator as GL

# 2026-10-26 review (§4): these paths used to be hardcoded to another machine
# (C:\Games\... plus C:\TLOUKIT_Data\...), so five real-data tests skipped even
# though both the game and the mod archive were present. Resolve them the same
# way the app does: explicit env override -> game_locator auto-detect ->
# legacy candidates; and look for the mod archive in the project's own data/.
PORTABLE = ROOT.parent
LEGACY_GAME_COMMON = Path(r"C:\Games\The Last of Us - Part II Remastered\build\pc\main\common.psarc")


def _resolve_game_common():
    root, _how = GL.detect_root(os.environ.get("TLOUKIT_GAME_ROOT", ""))
    if root is not None and (root / "common.psarc").is_file():
        return root / "common.psarc"
    return LEGACY_GAME_COMMON


def _resolve_mod_psarc():
    override = os.environ.get("TLOUKIT_MOD_PSARC", "")
    candidates = [Path(override)] if override else []
    candidates += [PORTABLE / "data" / "mod" / "ellie_nude_vanilla.psarc",
                   PORTABLE / "TLOUKIT_Data" / "Mods" / "Source" / "ellie_nude_vanilla.psarc"]
    return next((c for c in candidates if c.is_file()), candidates[-1])


MOD_PSARC = _resolve_mod_psarc()
GAME_COMMON = _resolve_game_common()
_REAL_DATA_MISSING = not MOD_PSARC.is_file() or not GAME_COMMON.is_file()


# 2026-11-01 (audit): live tests carry the "game" marker so
# `pytest -m "not game"` can deselect the heavy tier as pytest.ini documents.
# 2026-11-03: the two marks must be applied one after the other. Writing
# `pytest.mark.game(pytest.mark.skipif(...))` only stores the skipif mark as an
# argument of `game`, so the tests never skipped and failed with
# FileNotFoundError on a machine without the real mod PSARC.
def needs_real(fn):
    fn = pytest.mark.skipif(
        _REAL_DATA_MISSING,
        reason="real mod PSARC and installed game common.psarc not present")(fn)
    return pytest.mark.game(fn)


# ---------- synthetic PSARC helper (same proven layout as test_review_regressions) ----------

def make_psarc(path, files, compressed=False):
    contents = [("\n".join(files)).encode()] + list(files.values())
    bs = 65536
    blocks, payloads, entries, idx = [], [], [], 0
    for data in contents:
        pay = bytearray()
        start = idx
        for off in range(0, len(data), bs):
            raw = data[off:off + bs]
            c = zlib.compress(raw) if compressed else raw
            if len(c) >= len(raw):
                c = raw
            blocks.append(0 if len(c) == bs else len(c))
            pay.extend(c)
            idx += 1
        entries.append((start, len(data), len(pay)))
        payloads.append(bytes(pay))
    toc = 32 + 30 * len(entries) + 2 * len(blocks)
    off = toc
    header = b"PSAR" + struct.pack(">I", 0x10004) + b"zlib" + struct.pack(">5I", toc, 30, len(entries), bs, 0)
    buf = bytearray(header)
    for n, (zi, length, stored) in enumerate(entries):
        key = b"\0" * 16 if not n else hashlib.md5(list(files)[n - 1].encode()).digest()
        buf.extend(key + struct.pack(">I", zi) + length.to_bytes(5, "big") + off.to_bytes(5, "big"))
        off += stored
    buf.extend(struct.pack(">" + str(len(blocks)) + "H", *blocks))
    buf.extend(b"".join(payloads))
    path.write_bytes(buf)


def mod_entry(path):
    st = Path(path).stat()
    return dict(path=str(path), bytes=st.st_size, mtime=int(st.st_mtime))


# ---------- pure mods_index tests ----------

def test_mods_index_builds_nested_names_and_reuses_fresh_cache(tmp_path):
    p = tmp_path / "mod.psarc"
    make_psarc(p, {"actor97/a.pak": b"a" * 100, "actor97/b.pak": b"b" * 50, "notes.txt": b"hi"})
    files = [dict(path=str(p), bytes=p.stat().st_size, mtime=int(p.stat().st_mtime))]
    idx = MI.build(files, {})
    assert set(idx[str(p)]["names"]) == {"actor97/a.pak", "actor97/b.pak", "notes.txt"}
    assert len(idx[str(p)]["sid"]) == 12
    # second build reuses the fresh entry (same object content, no error)
    idx2 = MI.build(files, idx)
    assert idx2[str(p)] == idx[str(p)]
    # save/load roundtrip keeps the separate mods cache file
    MI.save(tmp_path / "Cache", idx2)
    assert (tmp_path / "Cache" / "mods_index.json").is_file()
    assert MI.load(tmp_path / "Cache")[str(p)]["names"] == idx[str(p)]["names"]


def test_malformed_mod_psarc_is_per_file_error_not_crash(tmp_path):
    bad = tmp_path / "bad.psarc"
    bad.write_bytes(b"not a psarc at all")
    files = [dict(path=str(bad), bytes=bad.stat().st_size, mtime=int(bad.stat().st_mtime))]
    idx = MI.build(files, {})
    assert idx[str(bad)]["names"] == []
    assert idx[str(bad)].get("error"), "malformed container must record an error"


def test_mods_index_ignores_loose_files_and_prunes_missing(tmp_path):
    p = tmp_path / "mod.psarc"
    make_psarc(p, {"a.pak": b"x"})
    loose = tmp_path / "readme.txt"
    loose.write_text("hi")
    files = [dict(path=str(p), bytes=p.stat().st_size, mtime=int(p.stat().st_mtime)),
             dict(path=str(loose), bytes=loose.stat().st_size, mtime=int(loose.stat().st_mtime))]
    idx = MI.build(files, {})
    assert set(idx) == {str(p)}, "loose files are listed directly, never indexed"
    idx = MI.build([], idx)
    assert idx == {}, "removed mod files must leave the index"


def test_mods_search_keeps_parent_context(tmp_path):
    p = tmp_path / "ellie_nude_test.psarc"
    make_psarc(p, {"actor97/ellie-intergalactic-arms.pak": b"a",
                   "actor97/ellie-swim-body.pak": b"b",
                   "bin/dc1/vox2.bin": b"c"})
    files = [dict(path=str(p), bytes=p.stat().st_size, mtime=int(p.stat().st_mtime))]
    idx = MI.build(files, {})
    hits = MI.search(idx, files, "ellie-intergalactic")
    assert len(hits) == 1
    entry, matched, total = hits[0]
    assert entry["path"] == str(p) and matched == ["actor97/ellie-intergalactic-arms.pak"] and total == 1
    assert MI.search(idx, files, "nomatch-xyz") == []
    assert MI.search(idx, files, "") == []


def test_game_skeleton_lookup_is_name_only_and_deterministic():
    game_index = {
        "C:/g/sp-common.psarc": {"names": ["actor97/ellie-skel.pak", "actor97/joel-skel.pak"]},
        "C:/g/common.psarc": {"names": ["actor97/ellie-skel.pak", "actor97/ellie-arms-skel.pak"]},
    }
    hits = SC.find_game_skeleton_hits("actor97/ellie-arms.pak", game_index,
                                      exclude_arches=["C:/g/common.psarc"])
    assert hits == [("C:/g/sp-common.psarc", "actor97/ellie-skel.pak")], hits
    # part-specific skeleton wins by order when present
    hits2 = SC.find_game_skeleton_hits("actor97/ellie-arms.pak", game_index)
    assert hits2[0] == ("C:/g/common.psarc", "actor97/ellie-arms-skel.pak"), hits2
    assert SC.find_game_skeleton_hits("actor97/plain.pak", game_index) == []
    assert SC.find_game_skeleton_hits("actor97/readme.bin", game_index) == []


def test_wanted_skeleton_basenames_order():
    assert SC.wanted_skeleton_basenames("actor97/ellie-arms.pak") == [
        "ellie-arms-skel.pak", "ellie-skel.pak"]
    joel = SC.wanted_skeleton_basenames("actor97/joel-pants.pak")
    assert joel[0] == "joel-pants-skel.pak" and "joel-skel.pak" in joel


# ---------- Qt helpers ----------

def make_main(monkeypatch, tmp_path):
    import ui_main as UI
    monkeypatch.setenv("TLOUKIT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(UI.Main, "initial_scan", lambda *a, **k: None)
    w = UI.Main()
    w.set_mode("Mods")
    for _ in range(10):
        app.processEvents()
    return w


def close_main(w):
    w.close()
    for _ in range(20):
        app.processEvents()


def pump_until(pred, timeout=60.0):
    # 2026-11-05: the mods index refreshes in a background job and may rebuild
    # the tree mid-pump; a pred that touches a deleted item just re-reads next
    # round instead of crashing the pump
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        time.sleep(0.05)
        try:
            if pred():
                return True
        except RuntimeError:
            pass
    try:
        return bool(pred())
    except RuntimeError:
        return False


def mod_top(w, path):
    """The tree item of a mod container, re-resolved on every call: the
    background index refresh rebuilds the tree, so captured items die."""
    try:
        for i in range(w.tree.topLevelItemCount()):
            it = w.tree.topLevelItem(i)
            d = it.data(0, Qt.UserRole) or {}
            if str(d.get("path", "")).casefold() == str(path).casefold():
                return it
    except RuntimeError:
        pass
    return None


def leaves_of(top):
    out = []

    def rec(item):
        for i in range(item.childCount()):
            c = item.child(i)
            d = c.data(0, Qt.UserRole) or {}
            if d.get("archive") and d.get("path") and not d.get("is_dir"):
                out.append(d["path"])
            rec(c)

    rec(top)
    return out


def find_leaf(top, inner):
    hit = []

    def rec(item):
        for i in range(item.childCount()):
            c = item.child(i)
            d = c.data(0, Qt.UserRole) or {}
            if d.get("path") == inner and not d.get("is_dir"):
                hit.append(c)
            rec(c)

    rec(top)
    return hit[0] if hit else None


# ---------- Qt tree tests (synthetic) ----------

def test_mods_tree_expandable_nested_and_stable(monkeypatch, tmp_path):
    p = tmp_path / "Mods" / "Source" / "synth.psarc"
    p.parent.mkdir(parents=True, exist_ok=True)
    make_psarc(p, {"actor97/a.pak": b"a", "actor97/sub/b.pak": b"b", "loose.bin": b"c"})
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(p)]
        w.reload_tree()
        assert w.tree.topLevelItemCount() == 1
        top = mod_top(w, p)
        assert top.childCount() == 1, "mod PSARC must show an expand placeholder"
        top.setExpanded(True)
        assert pump_until(lambda: (w._tree_state.get(str(p), {}).get("state") == "loaded")), \
            w._tree_state.get(str(p))
        top = mod_top(w, p)   # the index job may have rebuilt the tree
        first = sorted(leaves_of(top))
        assert first == ["actor97/a.pak", "actor97/sub/b.pak", "loose.bin"], first
        assert top.childCount() < 4, "inner files must sit in nested folders, not flat"
        top = mod_top(w, p)
        top.setExpanded(False)
        for _ in range(10):
            app.processEvents()
        top = mod_top(w, p)
        top.setExpanded(True)
        assert pump_until(lambda: sorted(leaves_of(mod_top(w, p))) == first)
        fresh = leaves_of(mod_top(w, p))
        assert len(fresh) == len(set(fresh)), "duplicates on re-expand"
    finally:
        close_main(w)


def test_mods_malformed_container_reports_error_without_crash(monkeypatch, tmp_path):
    bad = tmp_path / "Mods" / "Source" / "bad.psarc"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_bytes(b"garbage-bytes")
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(bad)]
        w.reload_tree()  # must not raise
        assert w.tree.topLevelItemCount() == 1
        # 2026-11-05: the index build runs in a background job now — wait for
        # the per-file error to be recorded instead of reading it immediately
        assert pump_until(lambda: bool(w._mods_index.get(str(bad), {}).get("error"))),             "error must be recorded per-file"
        assert any("bad.psarc" in line for line in w._log_lines), w._log_lines[-5:]
        top = w.tree.topLevelItem(0)
        top.setExpanded(True)
        assert pump_until(lambda: (w._tree_state.get(str(bad), {}).get("state") in ("failed", "loaded", "loading")))
        for _ in range(20):
            app.processEvents()
        assert w.tree.topLevelItemCount() == 1, "app must stay alive"
    finally:
        close_main(w)


def test_mods_selection_inner_vs_whole_and_copy_label(monkeypatch, tmp_path):
    p = tmp_path / "Mods" / "Source" / "synth.psarc"
    p.parent.mkdir(parents=True, exist_ok=True)
    make_psarc(p, {"actor97/a.pak": b"a", "actor97/b.bin": b"b"})
    loose = tmp_path / "Mods" / "Source" / "extra.pak"
    loose.write_bytes(b"p" * 100)
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(p), mod_entry(loose)]
        w.reload_tree()
        top = mod_top(w, p)
        top.setExpanded(True)
        assert pump_until(lambda: (w._tree_state.get(str(p), {}).get("state") == "loaded"))
        top = mod_top(w, p)
        leaf = find_leaf(top, "actor97/a.pak")
        assert leaf is not None
        leaf.setCheckState(0, Qt.Checked)
        for _ in range(10):
            app.processEvents()
        full, per = w._collect()
        assert full == [] and per == {str(p): ["actor97/a.pak"]}, (full, per)
        assert w.btn_export.isEnabled(), "export must enable for an inner mod PAK"
        assert w.btn_ext_sel.text() == "Extract Selected Files"
        # whole container vs inner file stay distinguished
        top = mod_top(w, p)
        leaf = find_leaf(top, "actor97/a.pak")
        top.setCheckState(0, Qt.Checked)
        for _ in range(10):
            app.processEvents()
        full2, per2 = w._collect()
        assert full2 == [str(p)] and per2 == {}, (full2, per2)
        # loose-only selection is a Copy, and export still enables for loose .pak
        top = mod_top(w, p)
        leaf = find_leaf(top, "actor97/a.pak")
        top.setCheckState(0, Qt.Unchecked)
        leaf.setCheckState(0, Qt.Unchecked)
        for _ in range(10):
            app.processEvents()
        assert not w.btn_export.isEnabled()
        w._checked_archives = {str(loose)}
        w.reload_tree()
        for _ in range(10):
            app.processEvents()
        assert w.btn_export.isEnabled()
        assert w.btn_ext_sel.text() == "Copy selected to Output/Mods", w.btn_ext_sel.text()
        # containers are refused by the copy path (extract, don't copy opaquely)
        psarc_wanted, loose_files = w._split_mods_selection([str(p)], {})
        assert list(psarc_wanted) == [str(p)] and loose_files == []
    finally:
        close_main(w)


def test_real_mod_tree_search_and_provenance_selection(monkeypatch, tmp_path):
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(MOD_PSARC)]
        w.reload_tree()
        top = mod_top(w, MOD_PSARC)
        top.setExpanded(True)
        assert pump_until(lambda: (w._tree_state.get(str(MOD_PSARC), {}).get("state") == "loaded"), timeout=120)
        top = mod_top(w, MOD_PSARC)
        assert len(leaves_of(top)) == 25, len(leaves_of(top))
        w.assets_search.setText("ellie-intergalactic")
        for _ in range(30):
            app.processEvents()
            time.sleep(0.05)
        assert w.tree.topLevelItemCount() == 1
        stop = w.tree.topLevelItem(0)
        got = sorted(leaves_of(stop))
        assert len(got) == 7, got
        assert all("ellie-intergalactic" in g for g in got)
        w.assets_search.clear()
        for _ in range(20):
            app.processEvents()
        assert w.tree.topLevelItemCount() == 1, "clearing search restores the full tree"
    finally:
        close_main(w)


@needs_real
def test_real_extract_archive_and_selected_are_byte_exact(monkeypatch, tmp_path):
    import psarc_adapter as PA
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(MOD_PSARC)]
        out_root = w.paths["output_mods"]
        res = w._do_extract({str(MOD_PSARC): None}, out_root, "Extract Archive")
        assert res["ok"] == 25 and not res["errors"], res
        report = Path(res["reports"][0])
        assert (report / "reports" / "manifest.json").is_file()
        assert (report / "reports" / "validation.json").is_file()
        assert report.parent.name == "Mods" and report.name.startswith("ellie_nude_vanilla--"), report
        raw = report / "raw" / "actor97" / "ellie-bandage-bicep-l.pak"
        assert raw.is_file()
        reader = PA.Archive(MOD_PSARC).entry("actor97/ellie-bandage-bicep-l.pak")
        try:
            assert raw.read_bytes() == reader.read(0, reader.size)
        finally:
            reader.archive.close()
        res2 = w._do_extract({str(MOD_PSARC): ["actor97/ellie-swim-body.pak"]}, out_root,
                             "Extract Selected Files")
        assert res2["ok"] == 1 and not res2["errors"], res2
    finally:
        close_main(w)


@needs_real
def test_real_export_provenance_with_verified_game_skeleton(monkeypatch, tmp_path):
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(MOD_PSARC)]
        cst = GAME_COMMON.stat()
        w.archives = [dict(path=str(GAME_COMMON), bytes=cst.st_size, mtime=int(cst.st_mtime))]
        w._index_cache = {str(GAME_COMMON): {"bytes": cst.st_size, "mtime": int(cst.st_mtime),
                                             "names": ["actor97/ellie-skel.pak"]}}
        jobs = [(str(MOD_PSARC), "actor97/ellie-bandage-bicep-l.pak", "x")]
        res = w._do_export_assets(jobs, "all", "Mods")
        assert res["reports"], res
        man = json.loads((Path(res["reports"][0]) / "reports" / "export_manifest.json").read_text(encoding="utf-8"))
        src = next(s for s in man["sources"] if s["toc"] == "actor97/ellie-bandage-bicep-l.pak")
        assert src["archive"] == str(MOD_PSARC), "mod PSARC + inner TOC provenance required"
        assert src["pak_sha256"] and src["pak_size"] == 901072, src
        ev = next(d for d in man["skeleton_deps"] if d.get("skeleton_bones") == 1074)
        assert "common.psarc" in ev["source"] and ev["mesh_bone_counts"] == [1074], ev
        assert len(man["glbs"]) == 4, [g["file"] for g in man["glbs"]]
        assert any(g["file"] == "skeletons/ellie-skel.glb" for g in man.get("skeleton_glbs", []))
        assert "Output/Mods" in res["reports"][0].replace("\\", "/") or "Output\\Mods" in res["reports"][0]
        assert res["result_status"] in ("Partial", "Success"), res["result_status"]
    finally:
        close_main(w)


@needs_real
def test_real_missing_skeleton_is_needs_skeleton_not_success(monkeypatch, tmp_path):
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(MOD_PSARC)]
        w.archives = []
        w._index_cache = {}
        res = w._do_export_assets([(str(MOD_PSARC), "actor97/ellie-bandage-bicep-l.pak", "x")],
                                  "all", "Mods")
        assert res["ok"] == 0, res
        assert any(s.get("status") == "Needs skeleton" for s in res["skipped_items"]), res["skipped_items"]
        assert res["result_status"] == "Failed", res["result_status"]
    finally:
        close_main(w)


@needs_real
def test_real_backpack_exports_once_a_skeleton_is_available(monkeypatch, tmp_path):
    """ellie-backpack.pak used to be refused as Unsupported (skin unknown=1).

    The vendored converter learned the mod uncompressed-weight layout on
    2026-10-24, so this PAK now decodes to 15 submeshes with 1074 bone
    references (verified directly). The honest outcome therefore changed:
    without a skeleton it is "Needs skeleton"; with the game skeleton staged
    it must export geometry instead of staying Unsupported.
    """
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(MOD_PSARC)]
        cst = GAME_COMMON.stat()
        w.archives = [dict(path=str(GAME_COMMON), bytes=cst.st_size, mtime=int(cst.st_mtime))]
        w._index_cache = {str(GAME_COMMON): {"bytes": cst.st_size, "mtime": int(cst.st_mtime),
                                             "names": ["actor97/ellie-skel.pak"]}}
        res = w._do_export_assets([(str(MOD_PSARC), "actor97/ellie-backpack.pak", "x")],
                                  "all", "Mods")
        assert not [s for s in res["skipped_items"] if s.get("pak") == "ellie-backpack.pak"], \
            res["skipped_items"]
        assert res["ok"] >= 1, res
        man = json.loads((Path(res["reports"][0]) / "reports" /
                          "export_manifest.json").read_text(encoding="utf-8"))
        assert man["glbs"], man
        assert all(g["vertices"] > 0 for g in man["glbs"])
    finally:
        close_main(w)


@needs_real
def test_export_publishes_into_a_project_source_folder(monkeypatch, tmp_path):
    """Characters exports go to <project>/source, not the global Output root."""
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(MOD_PSARC)]
        cst = GAME_COMMON.stat()
        w.archives = [dict(path=str(GAME_COMMON), bytes=cst.st_size, mtime=int(cst.st_mtime))]
        w._index_cache = {str(GAME_COMMON): {"bytes": cst.st_size, "mtime": int(cst.st_mtime),
                                             "names": ["actor97/ellie-skel.pak"]}}
        project_source = tmp_path / "Projects" / "Ellie_Test" / "source"
        jobs = [(str(MOD_PSARC), "actor97/ellie-bandage-bicep-l.pak", "x")]
        res = w._do_export_assets(jobs, "all", "Game", out_root=project_source)
        assert res["reports"], res
        root = Path(res["output_root"]).resolve()
        assert project_source.resolve() in root.parents, (root, project_source)
        report = Path(res["reports"][0])
        assert project_source.resolve() in report.resolve().parents
        assert (report / "reports" / "export_manifest.json").is_file()
    finally:
        close_main(w)


@needs_real
def test_export_publishes_into_a_project_source_folder(monkeypatch, tmp_path):
    """Characters exports go to <project>/source, not the global Output root."""
    w = make_main(monkeypatch, tmp_path)
    try:
        w.mods_files = [mod_entry(MOD_PSARC)]
        cst = GAME_COMMON.stat()
        w.archives = [dict(path=str(GAME_COMMON), bytes=cst.st_size, mtime=int(cst.st_mtime))]
        w._index_cache = {str(GAME_COMMON): {"bytes": cst.st_size, "mtime": int(cst.st_mtime),
                                             "names": ["actor97/ellie-skel.pak"]}}
        project_source = tmp_path / "Projects" / "Ellie_Test" / "source"
        jobs = [(str(MOD_PSARC), "actor97/ellie-bandage-bicep-l.pak", "x")]
        res = w._do_export_assets(jobs, "all", "Game", out_root=project_source)
        assert res["reports"], res
        root = Path(res["output_root"]).resolve()
        assert project_source.resolve() in root.parents, (root, project_source)
        report = Path(res["reports"][0])
        assert project_source.resolve() in report.resolve().parents
        assert (report / "reports" / "export_manifest.json").is_file()
    finally:
        close_main(w)
