"""Real-data verification of the export scenarios the owner reported (2026-10-28).

Runs the REAL export code path (`Main._do_export_assets`) without Qt widgets, in
a throw-away data dir, against the mods that are actually installed:

  python tools/verify_export_scenarios.py mods   [--materials]
  python tools/verify_export_scenarios.py game   <variant label> [--materials]

Checks:
  * no "ambiguous skeleton by bone count" skip when a whole mod PSARC is exported;
  * one staged copy per game skeleton (no ellie-skel--2..13.pak duplicates);
  * a scene (.blend) is written in EVERY output folder of the job;
  * the counters (PAK with GLB / PAK skipped / submesh skips) add up.
"""
import argparse
import json
import os
import pathlib
import shutil
import sys
import tempfile

SRC = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

TMP = pathlib.Path(tempfile.mkdtemp(prefix="tloukit-verify-"))
USE_REAL_DATA = os.environ.get("TLOUKIT_VERIFY_REAL_DATA") == "1"
if not USE_REAL_DATA:
    os.environ["TLOUKIT_DATA_DIR"] = str(TMP)

import settings as S            # noqa: E402
import ui_main                  # noqa: E402
import character_variants as CV  # noqa: E402

REAL_MODS = SRC.parent / "TLOUKIT_Data" / "Mods" / "Source"


class Harness:
    """Minimal object carrying exactly what the export worker touches."""

    def __init__(self, mods_source, blender_path=""):
        self.paths = S.ensure_dirs()
        self.paths["mods_source"] = pathlib.Path(mods_source)
        if USE_REAL_DATA:
            # keep the real texture catalog (3.7 GB) but never write into the
            # owner's Output folders
            for key in ("output_mods", "output_game", "jobs"):
                sub = {"output_mods": "Output/Mods", "output_game": "Output/Game",
                       "jobs": "Temp/Jobs"}[key]
                self.paths[key] = TMP / sub
                self.paths[key].mkdir(parents=True, exist_ok=True)
        self.cfg = {"blender_path": blender_path}
        self.mode = "Mods"
        self.archives = []
        self.mods_files = []
        self._game_archive_paths = set()
        self._index_cache = {}
        self._selection_indexes = {}
        self._mods_index = {}
        self._skel_bones_cache = {}
        self.logs = []

    def log_msg(self, level, msg):
        self.logs.append((level, msg))
        print(f"[{level}] {msg}", flush=True)

    def _refresh_export_button(self):
        pass


for _name in ("_is_mods_arch", "_filter_stageable_paks", "_stage_mod_psarc",
              "_resolve_mod_skeletons", "_game_skeleton_fallback",
              "_probe_game_skeleton_bones", "_stage_verified_skeleton",
              "_stage_from_other", "_export_scene", "_do_export_assets",
              "_augment_with_materials", "_ensure_dict_sources_indexed",
              # 2026-10-30: the skeleton fallback patch moved dependency
              # resolution out of the staging loop into these two methods, so
              # the headless harness has to expose them too.
              "_resolve_game_skeleton_dependencies",
              "_resolve_loose_mod_skeleton_dependencies",
              "_cached_stage_skeleton_bone_count"):
    setattr(Harness, _name, getattr(ui_main.Main, _name))
# static helpers must stay static, otherwise self is passed as the first argument
for _name in ("_mesh_bone_counts", "_skeleton_bone_count", "_glb_ok", "_skeleton_manifest"):
    setattr(Harness, _name, staticmethod(getattr(ui_main.Main, _name)))


def real_index():
    """The content index the running app already built (TOC only, read-only)."""
    import search_index as SI
    return SI.load(SRC.parent / "TLOUKIT_Data" / "Cache")


def _log(level, msg):
    print(f"[{level}] {msg}", flush=True)


def run_mods(materials=False, blender="", scene="blend"):
    import psarc_adapter as PA
    h = Harness(REAL_MODS, blender)
    h._index_cache = real_index()
    print(f"index: {len(h._index_cache)} game archives")
    jobs = []
    for psarc in sorted(REAL_MODS.glob("*.psarc")):
        names = [n for n in PA.list_names(psarc) if str(n).lower().endswith(".pak")]
        print(f"{psarc.name}: {len(names)} PAK")
        for n in names:
            jobs.append((str(psarc), n, f"{psarc.name} > {n}"))
    h.mods_files = [{"path": str(p), "bytes": p.stat().st_size} for p in REAL_MODS.glob("*.psarc")]
    return _run(h, jobs, "Mods", materials, blender, scene)


def run_game(label, materials=False, blender="", scene="blend"):
    # 2026-11-01 (audit): detect the game like the app does instead of a
    # hard-coded Steam path.
    import game_locator as GL
    main, _how = GL.detect_root(os.environ.get("TLOUKIT_GAME_ROOT", ""))
    if main is None:
        return {"error": "game not found: set TLOUKIT_GAME_ROOT to the folder holding *.psarc"}
    h = Harness(REAL_MODS, blender)
    h.mode = "Game"
    h.archives = [{"path": str(p), "bytes": p.stat().st_size} for p in sorted(main.glob("*.psarc"))]
    h._game_archive_paths = {a["path"] for a in h.archives}
    import search_index as SI
    h._index_cache = real_index()
    if not h._index_cache:
        print("building content index (TOC only)…")
        h._index_cache = SI.build(h.archives, {}, log=_log)
    by_name = {pathlib.Path(a["path"]).name.casefold(): a["path"] for a in h.archives}
    # 2026-10-28: presets now come from the game's look table; load it the same
    # way the app does, otherwise only the old hand-written labels resolve.
    CV.load_from_game(str(main), h._index_cache)
    v = CV.variant_by_label(label)
    if v is None:
        print(f"preset not found: {label!r} (catalog source: {CV.catalog_source()})")
        return {"error": "preset not found"}
    jobs = []
    for ref in v.paks:
        arch = by_name.get((CV.archive_for_toc(ref.archive) or ref.archive).casefold())
        jobs.append((arch, ref.path, f"{pathlib.Path(arch).name if arch else '?'} > {ref.path}"))
    # Mirror the app: the applied preset decides which assembly is built.
    h._variant_applied = v.variant_id
    return _run(h, jobs, "Game", materials, blender, scene)


def _run(h, jobs, mode, materials, blender, scene="blend"):
    import time
    t0 = time.time()
    res = h._do_export_assets(jobs, "lod0", mode, materials=materials,
                              log=_log, scene_fmt=scene, blender_path=blender)
    print(f"\n--- {time.time() - t0:.1f}s ---")
    keys = ("result_status", "files", "glb_files", "paks_requested", "paks_with_glb",
            "paks_skipped", "submesh_skips", "ok", "skipped")
    for k in keys:
        print(f"{k}: {res.get(k)}")
    print("scene:", json.dumps(res.get("scene"), ensure_ascii=False)[:600])
    print("errors:", json.dumps(res.get("errors"), ensure_ascii=False)[:900])
    print("warnings:", json.dumps(res.get("warnings"), ensure_ascii=False)[:900])
    amb = [s for s in res.get("skipped_items", []) if "ambiguous" in str(s.get("reason", ""))]
    print(f"ambiguous-skeleton skips: {len(amb)}")
    for s in amb[:5]:
        print("   ", s.get("pak"), "|", s.get("reason")[:120])
    blends = sorted(str(p) for p in pathlib.Path(h.paths["output_mods"]).rglob("*.blend"))
    blends += sorted(str(p) for p in pathlib.Path(h.paths["output_game"]).rglob("*.blend"))
    print("scenes written:", len(blends))
    for b in blends:
        print("   ", b.replace(str(TMP), "<tmp>"))
    glbs = sorted(p for p in pathlib.Path(h.paths["output_mods"]).rglob("*.glb"))
    glbs += sorted(p for p in pathlib.Path(h.paths["output_game"]).rglob("*.glb"))
    print("glb files:", len(glbs))
    skels = sorted(p.name for p in pathlib.Path(h.paths["output_mods"]).rglob("skeletons/*.glb"))
    skels += sorted(p.name for p in pathlib.Path(h.paths["output_game"]).rglob("skeletons/*.glb"))
    print("skeleton GLB names:", skels)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["mods", "game"])
    ap.add_argument("label", nargs="?", default="Lev — Default + backpack")
    ap.add_argument("--materials", action="store_true")
    ap.add_argument("--blender", default="")
    ap.add_argument("--no-scene", action="store_true",
                    help="skip the .blend stage (materials/GLB check only)")
    a = ap.parse_args()
    try:
        if a.what == "mods":
            run_mods(a.materials, a.blender, "none" if a.no_scene else "blend")
        else:
            run_game(a.label, a.materials, a.blender, "none" if a.no_scene else "blend")
    finally:
        print("data dir:", TMP)


if __name__ == "__main__":
    main()
