"""Frozen-EXE export smoke: joel-pants.pak + joel-skel.pak point-extract from
sp-common.psarc, convert, structurally validate. Proves numpy + vendored
converter + validator work inside the PyInstaller bundle. No Qt needed.
Usage: TLOUKIT.exe --export-smoke <outdir>  (prints JSON, exit 0/1)
"""
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "vendor"))

GAME_SP = None  # resolved from the installed game at run time (see _sp_archive)
WANT = {"actor97/joel-pants.pak", "actor97/joel-skel.pak"}


def _sp_archive():
    """Locate sp-common.psarc through the same detection the app uses.

    The old hard-coded ``C:\\Games\\...`` path stopped existing when the game
    moved, so the frozen smoke check could only ever report "archive missing".
    """
    import game_locator as GL
    root, _how = GL.detect_root("")
    if not root:
        return None
    found, _mods = GL.scan_psarcs(root)
    for entry in found:
        if pathlib.Path(entry["path"]).name.casefold() == "sp-common.psarc":
            return pathlib.Path(entry["path"])
    return None

def main(outdir: str) -> dict:
    import psarc_adapter as PA
    import glb_export as GX
    import glb_validate as GV
    out = pathlib.Path(outdir)
    stage = out / "stage"
    glb_out = out / "glb"
    stage.mkdir(parents=True, exist_ok=True)
    archive = _sp_archive()
    if archive is None or not archive.is_file():
        return {"ok": False, "error": "sp-common.psarc not found under the detected game root"}
    res = PA.extract_entries(archive, set(WANT), stage / "raw")
    if res["errors"]:
        return {"ok": False, "error": f"extract errors: {res['errors'][:5]}"}
    import shutil
    staged = []
    for inner in sorted(WANT):
        try:
            rel = PA._safe_rel(inner)
        except Exception as ex:
            return {"ok": False, "error": f"unsafe path {inner}: {ex}"}
        src = stage / "raw" / rel
        if not src.is_file():
            return {"ok": False, "error": f"staged file missing: {inner}"}
        dst = stage / pathlib.Path(inner).name
        dst.write_bytes(src.read_bytes())
        staged.append(dst.name)
    shutil.rmtree(stage / "raw", ignore_errors=True)
    exp = GX.export_paks_to_glb(stage, glb_out, selected_pak_names=staged)
    if exp.get("cancelled"):
        return {"ok": False, "error": "cancelled"}
    checks = []
    for g in exp["glbs"]:
        v = GV.validate_file(glb_out / g["file"], g)
        checks.append({"file": g["file"], "ok": v["ok"], "errors": v["errors"],
                       "meshes": v["meshes"], "vertices": v["vertices"],
                       "triangles": v["triangles"]})
    kh = None
    if GV.khronos_available():
        rep, note = GV.khronos_validate_files([glb_out / g["file"] for g in exp["glbs"]], glb_out)
        kh = {"note": note,
              "summary": [(r["file"], (r.get("report") or {}).get("errors"),
                           (r.get("report") or {}).get("warnings")) for r in rep]}
    ok = bool(checks) and all(c["ok"] for c in checks)
    pants_sha = hashlib.sha256((stage / "joel-pants.pak").read_bytes()).hexdigest()
    result = {"ok": ok, "staged": staged,
              "pants_sha256": pants_sha,
              "pants_sha_match_astra": pants_sha == "6f522dc69b1549e55e937f36fcf8b81d1361cd1674d7c17ad3ef462cad4e511f",
              "glbs": checks, "skipped": exp["skipped"],
              "assemblies_skipped": len(exp["assemblies_skipped"]), "khronos": kh,
              "report_file": str((out / "export_smoke.json").resolve())}
    # Persisted for windowed/frozen runs where stdout is unavailable.
    (out / "export_smoke.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result

if __name__ == "__main__":
    target = sys.argv[sys.argv.index("--export-smoke") + 1] if "--export-smoke" in sys.argv else None
    if not target:
        print(json.dumps({"ok": False, "error": "usage: --export-smoke <outdir>"}))
        sys.exit(2)
    result = main(target)
    (pathlib.Path(target) / "export_smoke.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))
    sys.exit(0 if result["ok"] else 1)
