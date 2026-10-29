"""Audit the export for many presets at once, without Qt.

The owner exported several characters and every result was wrong while the dialog
showed no error. This tool runs the REAL export path for a sample of presets
(playable looks and NPCs) and compares what the game says a look contains with
what actually landed on disk:

    expected parts   = the look's mesh list + its skeleton (from characters.bin)
    published parts  = GLB files written for the job
    assemblies       = how many assembly GLBs were built (should be <= 1 per preset)

Usage:
    python tools/audit_presets.py [--limit N] [--materials] [--blender PATH]
"""
import argparse
import json
import os
import pathlib
import sys
import tempfile

SRC = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

TMP = pathlib.Path(tempfile.mkdtemp(prefix="tloukit-audit-"))
os.environ.setdefault("TLOUKIT_DATA_DIR", str(TMP))

import settings as S              # noqa: E402
import ui_main                    # noqa: E402
import character_variants as CV   # noqa: E402
import search_index as SI         # noqa: E402

GAME = pathlib.Path(r"C:/Program Files (x86)/Steam/steamapps/common/The Last of Us Part II")
MAIN = GAME / "build" / "pc" / "main"


class Harness:
    def __init__(self, blender=""):
        self.paths = S.ensure_dirs()
        for key, sub in (("output_game", "Output/Game"), ("output_mods", "Output/Mods"),
                         ("jobs", "Temp/Jobs")):
            self.paths[key] = TMP / sub
            self.paths[key].mkdir(parents=True, exist_ok=True)
        self.cfg = {"blender_path": blender}
        self.mode = "Game"
        self.archives = [{"path": str(p), "bytes": p.stat().st_size}
                         for p in sorted(MAIN.glob("*.psarc"))]
        self.mods_files = []
        self._game_archive_paths = {a["path"] for a in self.archives}
        self._index_cache = SI.load(SRC.parent / "TLOUKIT_Data" / "Cache")
        self._selection_indexes = {}
        self._mods_index = {}
        self._variant_applied = None
        self.logs = []

    def log_msg(self, level, msg):
        self.logs.append((level, msg))


# The audit must run the REAL export path, so bind Main's worker methods.
for _name in ("_is_mods_arch", "_filter_stageable_paks", "_stage_mod_psarc",
              "_resolve_mod_skeletons", "_game_skeleton_fallback",
              "_probe_game_skeleton_bones", "_stage_verified_skeleton",
              "_stage_from_other", "_export_scene", "_do_export_assets",
              "_augment_with_materials", "_ensure_dict_sources_indexed"):
    setattr(Harness, _name, getattr(ui_main.Main, _name))
for _name in ("_mesh_bone_counts", "_skeleton_bone_count", "_glb_ok", "_skeleton_manifest"):
    setattr(Harness, _name, staticmethod(getattr(ui_main.Main, _name)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--materials", action="store_true")
    ap.add_argument("--blender", default="")
    ap.add_argument("--names", default="")
    a = ap.parse_args()

    CV.load_from_game(str(MAIN.parent.parent.parent), Harness()._index_cache)
    variants = CV.variants()
    if a.names:
        wanted = [x.strip() for x in a.names.split("|") if x.strip()]
        picks = [CV.variant_by_label(w) for w in wanted]
        picks = [p for p in picks if p]
    else:
        # a spread: playable looks of several characters plus NPC families
        seen, picks = set(), []
        for v in variants:
            if v.character in seen and v.character not in ("Ellie", "Militia"):
                continue
            seen.add(v.character)
            picks.append(v)
            if len(picks) >= a.limit:
                break

    by_name = {pathlib.Path(x["path"]).name.casefold(): x["path"] for x in Harness().archives}
    h = Harness(a.blender)
    print(f"catalog: {len(variants)} presets; auditing {len(picks)}\n")
    rows = []
    for v in picks:
        jobs = []
        for ref in v.paks:
            arch = by_name.get(ref.archive.casefold())
            jobs.append((arch, ref.path, ref.path))
        h._variant_applied = v.variant_id
        try:
            res = h._do_export_assets(jobs, "lod0", "Game", materials=a.materials,
                                      log=lambda lvl, msg: None,
                                      scene_fmt="blend" if a.blender else "none",
                                      blender_path=a.blender or None)
        except Exception as ex:
            rows.append({"preset": v.label, "error": f"{type(ex).__name__}: {ex}"})
            continue
        expected = len(v.paks)
        assemblies = res.get("assemblies_built") or []
        scenes = (res.get("scene") or {}).get("written") or []
        rows.append({
            "preset": v.label,
            "expected_paks": expected,
            "requested": res.get("paks_requested"),
            "with_glb": res.get("paks_with_glb"),
            "skipped": res.get("paks_skipped"),
            "submesh_skips": res.get("submesh_skips"),
            "glb_files": res.get("glb_files"),
            "assemblies": len(assemblies),
            "scenes": len(scenes),
            "errors": res.get("errors") or [],
            "skip_reasons": sorted({str(s.get("reason") or s.get("status") or "")[:90]
                                    for s in (res.get("skipped_items") or [])})[:4],
            "status": res.get("result_status"),
        })
    print(json.dumps(rows, indent=1, ensure_ascii=False))
    bad = [r for r in rows if r.get("error") or r.get("errors")
           or (r.get("with_glb") or 0) < (r.get("expected_paks") or 0)
           or (r.get("assemblies") or 0) > 1]
    print(f"\nproblem presets: {len(bad)}/{len(rows)}")
    for r in bad:
        print("  ", r.get("preset"), "|", {k: r.get(k) for k in
              ("expected_paks", "with_glb", "skipped", "assemblies", "errors")})
    print("data dir:", TMP)


if __name__ == "__main__":
    main()
