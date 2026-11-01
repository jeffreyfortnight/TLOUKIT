"""Export a handful of presets with materials + .blend, into a folder we control.

Used to build a visual acceptance lineup (5 characters, different materials).
Runs the real export path (same harness as tools/audit_presets.py), but keeps the
output instead of deleting it and prints the paths.

    python tools/build_lineup.py --out ..\\TLOUKIT_Data\\Lineup \\
        --names "Ellie — Default|Ellie — Santabarbara|Abby — 80s|Joel — Guitar Player|Clicker — Male 01"
"""
import argparse
import json
import os
import pathlib
import sys

SRC = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))
sys.path.insert(0, str(SRC / "tools"))

TOOLS = pathlib.Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", required=True)
    # 2026-11-01 (audit): no hard-coded Steam path; empty default means
    # blender_check.find_blender resolves it (PATH first, then standard
    # install layouts). --blender still wins.
    ap.add_argument("--blender", default="")
    ap.add_argument("--data-dir", default="")
    ap.add_argument("--report", default="")
    a = ap.parse_args()

    if a.data_dir:
        os.environ["TLOUKIT_DATA_DIR"] = a.data_dir

    import audit_presets as AP
    import character_variants as CV

    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    # Keep the per-job temp folders instead of deleting them: this run is a
    # visual acceptance build in a scratch folder, and the file-guard on bulk
    # deletes (50+ files per turn) rightly stops the export's own cleanup.
    # Nothing is deleted here — the folders simply stay on disk.
    import shutil
    _real_rmtree = shutil.rmtree
    keep_root = str(out).lower()

    def _keep(path, *args, **kwargs):
        if str(path).lower().startswith(keep_root):
            print("keep (not deleted):", path, flush=True)
            return
        return _real_rmtree(path, *args, **kwargs)

    shutil.rmtree = _keep
    # Resolve Blender through the app's own discovery (PATH -> standard layouts).
    import blender_check as _BC
    blender = a.blender or _BC.find_blender("")
    if not blender:
        print("WARNING: blender.exe not found; .blend scenes will be skipped")
    h = AP.Harness(blender)
    h.paths["output_game"] = out / "Output"
    h.paths["output_mods"] = out / "OutputMods"
    h.paths["jobs"] = out / "Jobs"
    for p in (h.paths["output_game"], h.paths["output_mods"], h.paths["jobs"]):
        p.mkdir(parents=True, exist_ok=True)

    CV.load_from_game(str(AP.MAIN), h._index_cache,
                      cache_dir=str(SRC.parent / "TLOUKIT_Data" / "Cache"))
    # The real Main registers the assembly recipes right after loading the
    # catalog; without this the export only writes per-archive scenes and never
    # builds characters/<Name>_LOD0 (that is why audit rows show assemblies=0).
    import vendor.astra_convert as AC
    AC.ASSEMBLIES.update(CV.assembly_recipes())
    print("assembly recipes:", len(CV.assembly_recipes()))
    wanted = [x.strip() for x in a.names.split("|") if x.strip()]
    picks = [CV.variant_by_label(w) for w in wanted]
    missing = [w for w, p in zip(wanted, picks) if not p]
    picks = [p for p in picks if p]
    if missing:
        print("NOT FOUND:", missing)

    by_name = {pathlib.Path(x["path"]).name.casefold(): x["path"] for x in h.archives}
    rows = []
    for i, v in enumerate(picks, 1):
        jobs = [(by_name.get(r.archive.casefold()), r.path, r.path) for r in v.paks]
        h._variant_applied = v.variant_id
        print(f"[{i}/{len(picks)}] {v.label}", flush=True)
        try:
            res = h._do_export_assets(jobs, "lod0", "Game", materials=True,
                                      log=lambda lvl, msg: None,
                                      scene_fmt="blend", blender_path=blender)
        except Exception as ex:
            rows.append({"preset": v.label, "error": f"{type(ex).__name__}: {ex}"})
            print("   EXCEPTION", type(ex).__name__, ex, flush=True)
            continue
        scene = (res.get("scene") or {}).get("written") or []
        rows.append({"preset": v.label, "status": res.get("result_status"),
                     "paks": f'{res.get("paks_with_glb")}/{res.get("paks_requested")}',
                     "scene": scene, "errors": res.get("errors") or []})
        print(f'   {res.get("result_status")} paks={res.get("paks_with_glb")}/{res.get("paks_requested")} '
              f'scene={scene}', flush=True)

    print(json.dumps(rows, indent=1, ensure_ascii=False))
    if a.report:
        pathlib.Path(a.report).write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
