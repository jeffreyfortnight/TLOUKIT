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
import game_locator as GL         # noqa: E402

# 2026-11-01 (audit): the game root is detected the same way the app does it
# instead of a hard-coded Steam path; TLOUKIT_GAME_ROOT overrides for a machine
# with several installs.
GAME, _how = GL.detect_root(os.environ.get("TLOUKIT_GAME_ROOT", ""))
if GAME is None:
    raise SystemExit("game not found: set TLOUKIT_GAME_ROOT to the folder holding *.psarc")
MAIN = GAME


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
              "_augment_with_materials", "_ensure_dict_sources_indexed",
              # 2026-10-30: the skeleton fallback patch moved dependency
              # resolution out of the staging loop into these three methods,
              # so the audit harness has to expose them too (same list as
              # tools/verify_export_scenarios.py).
              "_resolve_game_skeleton_dependencies",
              "_resolve_loose_mod_skeleton_dependencies",
              "_cached_stage_skeleton_bone_count"):
    setattr(Harness, _name, getattr(ui_main.Main, _name))
for _name in ("_mesh_bone_counts", "_skeleton_bone_count", "_glb_ok", "_skeleton_manifest"):
    setattr(Harness, _name, staticmethod(getattr(ui_main.Main, _name)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--all", action="store_true",
                    help="every preset in the catalog (1204); long run, resumable with --out")
    ap.add_argument("--materials", action="store_true")
    ap.add_argument("--blender", default="")
    ap.add_argument("--names", default="")
    ap.add_argument("--out", default="",
                    help="JSONL file, one line per preset; the run resumes from it")
    ap.add_argument("--restart", action="store_true", help="ignore an existing --out file")
    ap.add_argument("--progress-every", type=int, default=10)
    ap.add_argument("--keep-output", action="store_true",
                    help="keep the exported GLB of every preset (default: delete after "
                         "measuring; a full run would otherwise leave ~20 GB in %%TEMP%%)")
    a = ap.parse_args()

    CV.load_from_game(str(MAIN), Harness()._index_cache,
                      cache_dir=str(SRC.parent / "TLOUKIT_Data" / "Cache"))
    variants = CV.variants()
    if a.names:
        wanted = [x.strip() for x in a.names.split("|") if x.strip()]
        picks = [CV.variant_by_label(w) for w in wanted]
        picks = [p for p in picks if p]
    elif a.all:
        picks = list(variants)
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

    out = pathlib.Path(a.out) if a.out else None
    done = set()
    if out and out.is_file() and not a.restart:
        for line in out.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                done.add(json.loads(line)["preset"])
            except Exception:
                pass
        print(f"resume: {len(done)} preset(s) already in {out}")
    todo = [v for v in picks if v.label not in done]

    by_name = {pathlib.Path(x["path"]).name.casefold(): x["path"] for x in Harness().archives}
    h = Harness(a.blender)
    print(f"catalog: {len(variants)} presets; auditing {len(todo)}"
          + (f" (skipping {len(picks) - len(todo)} done)" if done else "") + "\n", flush=True)
    rows = []
    for i, v in enumerate(todo, 1):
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
            row = {"preset": v.label, "character": v.character,
                   "error": f"{type(ex).__name__}: {ex}"}
            rows.append(row)
            if out:
                with out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"[{i}/{len(todo)}] {v.label} -> EXCEPTION {row['error'][:80]}", flush=True)
            continue
        expected = len(v.paks)
        assemblies = res.get("assemblies_built") or []
        scenes = (res.get("scene") or {}).get("written") or []
        row = {
            "preset": v.label,
            "character": v.character,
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
        }
        rows.append(row)
        if out:
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        if not a.keep_output:
            # One preset leaves ~18 MB of GLB in %TEMP%; 1204 of them would be
            # ~20 GB. The row above already holds every counter we compare.
            import shutil
            for key in ("output_game", "output_mods", "jobs"):
                folder = pathlib.Path(h.paths[key])
                shutil.rmtree(folder, ignore_errors=True)
                folder.mkdir(parents=True, exist_ok=True)
        if i % max(a.progress_every, 1) == 0 or i == len(todo):
            bad_here = sum(1 for r in rows
                           if r.get("error") or r.get("errors")
                           or (r.get("with_glb") or 0) < (r.get("expected_paks") or 0))
            print(f"[{i}/{len(todo)}] {v.label} -> "
                  f"{row.get('with_glb')}/{row.get('expected_paks')} paks, "
                  f"bad so far {bad_here}", flush=True)
    print(json.dumps(rows, indent=1, ensure_ascii=False))
    # The summary covers the whole --out file, not only this run, so a resumed
    # five-hour audit still reports one honest total at the end.
    all_rows = rows
    if out and out.is_file():
        all_rows = []
        for line in out.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                all_rows.append(json.loads(line))
            except Exception:
                pass
    bad = [r for r in all_rows if r.get("error") or r.get("errors")
           or (r.get("with_glb") or 0) < (r.get("expected_paks") or 0)
           or (r.get("assemblies") or 0) > 1]
    print(f"\nproblem presets: {len(bad)}/{len(all_rows)}")
    for r in bad:
        print("  ", r.get("preset"), "|", {k: r.get(k) for k in
              ("expected_paks", "with_glb", "skipped", "assemblies", "errors")})
    if out:
        print("jsonl:", out)
    print("data dir:", TMP)


if __name__ == "__main__":
    main()
