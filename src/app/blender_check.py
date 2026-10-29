"""Blender discovery + headless glTF import smoke (runs INSIDE Blender).
Discovery never requires Blender for TLOUKIT itself; absence is SKIPPED, not PASS.
"""
import pathlib
import shutil
import subprocess

CANDIDATES = [
    pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"),
    pathlib.Path(r"C:\Program Files\Blender Foundation\Blender\blender.exe"),
]

def find_blender(explicit: str = "") -> str:
    if explicit and pathlib.Path(explicit).is_file():
        return explicit
    w = shutil.which("blender") or shutil.which("blender.exe")
    if w:
        return w
    for c in CANDIDATES:
        if c.is_file():
            return str(c)
    for base in CANDIDATES:
        parent = base.parent
        if parent.is_dir():
            for sub in sorted(parent.glob("*")):
                cand = sub / "blender.exe"
                if cand.is_file():
                    return str(cand)
    return ""

def blender_version(blender: str) -> str:
    try:
        p = subprocess.run([blender, "--version"], capture_output=True, text=True, timeout=60)
        return (p.stdout or "").splitlines()[0][:120] if p.returncode == 0 else f"exit {p.returncode}"
    except Exception as ex:
        return f"unavailable: {type(ex).__name__}: {ex}"

def run_import_smoke(blender: str, smoke_script: str, glb_path: str, timeout=300) -> dict:
    """Run tests/blender_import_smoke.py inside Blender background mode."""
    import json
    try:
        p = subprocess.run(
            [blender, "--background", "--python", smoke_script, "--", str(glb_path)],
            capture_output=True, text=True, timeout=timeout)
    except Exception as ex:
        return {"ok": False, "error": f"blender run failed: {type(ex).__name__}: {ex}"}
    out = (p.stdout or "").strip().splitlines()
    payload = None
    for line in reversed(out):
        if line.startswith("TLOUKIT_SMOKE:"):
            try:
                payload = json.loads(line[len("TLOUKIT_SMOKE:"):])
            except Exception:
                pass
            break
    if p.returncode != 0 or payload is None:
        tail = "\n".join(out[-15:])
        return {"ok": False, "error": f"blender exit {p.returncode}; no smoke payload; tail: {tail[:800]}"}
    return {"ok": True, "result": payload, "stderr": (p.stderr or "")[-500:]}

def select_blender_smoke_targets(glbs, limit: int = 8) -> list[dict]:
    """Choose representative GLBs for Blender import validation.

    The old ``glbs[:3]`` policy tested three LODs from the first PAK and could
    miss an import failure in every other selected mod PAK. This policy first
    chooses LOD0 (or the highest-geometry fallback) from distinct source PAKs,
    prioritizing high influence counts and complex mesh sets. If capacity remains,
    it adds other LODs so small jobs still receive more than one check.

    This is a bounded smoke sample, not a claim that every GLB was imported.
    """
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = 0
    candidates = [g for g in (glbs or [])
                  if int(g.get("meshes", 0) or 0) > 0 and g.get("file")]
    if not limit or not candidates:
        return []

    def complexity(g):
        # Negative values make larger/more complex GLBs sort first.
        return (-int(g.get("max_influences", 0) or 0),
                -int(g.get("meshes", 0) or 0),
                -int(g.get("vertices", 0) or 0),
                str(g.get("source_pak", "")).casefold(),
                str(g.get("file", "")).casefold())

    groups = {}
    for g in candidates:
        key = str(g.get("source_pak") or g.get("file")).casefold()
        groups.setdefault(key, []).append(g)

    representatives = []
    for key, rows in groups.items():
        # Prefer LOD0; if absent, use the most detailed/largest remaining LOD.
        rows = sorted(rows, key=lambda g: (
            0 if g.get("lod") == 0 else 1,
            int(g.get("lod", 999) if g.get("lod") is not None else 999),
            complexity(g)))
        representatives.append(rows[0])
    representatives.sort(key=complexity)
    selected = list(representatives[:limit])
    selected_files = {str(g.get("file")) for g in selected}

    # If fewer source PAKs than the cap, include extra LODs for coverage. Select
    # the best-separated levels first, then complexity; never duplicate a file.
    if len(selected) < limit:
        extras = [g for g in candidates if str(g.get("file")) not in selected_files]
        source_reps = {str(g.get("source_pak") or g.get("file")).casefold(): g
                       for g in selected}
        def extra_key(g):
            key = str(g.get("source_pak") or g.get("file")).casefold()
            base = source_reps.get(key, {})
            lod = int(g.get("lod", 0) or 0)
            base_lod = int(base.get("lod", 0) or 0)
            return (0 if lod != base_lod else 1, abs(lod - base_lod), complexity(g))
        extras.sort(key=extra_key)
        selected.extend(extras[:limit - len(selected)])
    return selected[:limit]
