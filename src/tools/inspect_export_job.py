"""Show which game material every glTF material in an exported job came from.

Why: a crossover skin is only correct when the *exported file* names the skin
material and its texture, not when the log says "applied". This reads the GLB
JSON chunks and prints, per material, the game material path, the texture roles
with resolution and the canonical art path of the BaseColor map.

Usage:
    python tools/inspect_export_job.py <job folder or Output/Game>
    python tools/inspect_export_job.py <job folder> --material fantavision
    python tools/inspect_export_job.py <job folder> --check fantavision \
        --forbid ellie-shirt-01:default

`--check` exits 1 when no material contains the substring, `--forbid` exits 1
when one does — that is the pass/fail gate for a skin export.
"""
import argparse
import json
import pathlib
import struct
import sys


def read_glb(path):
    raw = pathlib.Path(path).read_bytes()
    magic, _version, _length = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF":
        raise ValueError(f"not a GLB: {path}")
    off, doc = 12, None
    while off < len(raw):
        clen, ctype = struct.unpack_from("<II", raw, off)
        chunk = raw[off + 8: off + 8 + clen]
        if ctype == 0x4E4F534A:  # 'JSON'
            doc = json.loads(chunk.decode("utf-8"))
        off += 8 + clen
    return doc


def materials_of(glb):
    """[(game_material, {role: (w, h, canon)})] for every glTF material."""
    out = []
    for mat in glb.get("materials") or []:
        info = (mat.get("extras") or {}).get("tloukit") or {}
        maps = {}
        for m in info.get("maps") or []:
            maps[m.get("role")] = (m.get("width"), m.get("height"),
                                   (m.get("canon") or m.get("path") or ""))
        out.append((info.get("game_material") or mat.get("name") or "", maps))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("job", help="job folder, or an Output/Game folder with jobs inside")
    ap.add_argument("--material", default="", help="only print materials containing this")
    ap.add_argument("--check", default="", help="fail unless a material contains this")
    ap.add_argument("--forbid", default="", help="fail if a material contains this")
    ap.add_argument("--max", type=int, default=0, help="stop after N GLB files")
    a = ap.parse_args(argv)

    root = pathlib.Path(a.job)
    if not root.is_dir():
        print("no such folder:", root)
        return 2
    if (root / "job.json").is_file():
        job = root
    else:
        jobs = sorted((p for p in root.rglob("job.json")), key=lambda p: p.stat().st_mtime)
        if not jobs:
            print("no job.json under", root)
            return 2
        job = jobs[-1].parent
    glbs = sorted(job.rglob("*.glb"))
    print(f"job: {job.name} | {len(glbs)} GLB")

    seen_check = seen_forbid = False
    shown = 0
    for glb_path in glbs:
        if a.max and shown >= a.max:
            break
        try:
            glb = read_glb(glb_path)
        except Exception as ex:
            print(f"  ! {glb_path.name}: {ex}")
            continue
        mats = materials_of(glb)
        if a.check and any(a.check in gm for gm, _ in mats):
            seen_check = True
        if a.forbid and any(a.forbid in gm for gm, _ in mats):
            seen_forbid = True
            print(f"  FORBIDDEN {a.forbid} in {glb_path.relative_to(job)}")
        if not a.material:
            continue
        hits = [(gm, mp) for gm, mp in mats if a.material in gm]
        if not hits:
            continue
        shown += 1
        print(f"\n== {glb_path.relative_to(job)}")
        for gm, mp in hits:
            print("   material:", gm.split(",")[0])
            for role, (w, h, canon) in sorted(mp.items()):
                print(f"     {role:12s} {w}x{h} {canon.split('/')[-1]}")

    if a.check and not seen_check:
        print(f"FAIL: no material contains {a.check!r}")
        return 1
    if a.forbid and seen_forbid:
        print(f"FAIL: material {a.forbid!r} is still present")
        return 1
    if a.check:
        print(f"OK: {a.check!r} present" + (f", {a.forbid!r} absent" if a.forbid else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
