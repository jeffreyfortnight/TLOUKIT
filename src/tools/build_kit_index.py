"""Kit Index (2026-10-31): decode EVERY `*-kit.pak` in the game and map which
look parts live inside which kit. Evidence, not name heuristics.

For each kit PAK: point-extract from its PSARC, parse with the vendored
converter (AC.Pak), collect submesh names, and record part_name -> kit mapping.
Output: JSON index (Cache/kits_index.json) + JSONL evidence per kit.
Resumable. Read-only for the game.

Usage: python tools/build_kit_index.py [--out-cache PATH] [--limit N]
"""
import argparse
import json
import pathlib
import re
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

import psarc_adapter as PA   # noqa: E402
import game_locator as GL    # noqa: E402
import vendor.astra_convert as AC  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-cache", default=str(ROOT / "TLOUKIT_Data" / "Cache" / "kits_index.json"))
    ap.add_argument("--evidence", default=str(ROOT / "docs" / "evidence" / "kits_index_2026-10-31.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)

    root, _how = GL.detect_root("")
    if not root:
        raise SystemExit("game not found")
    archives, _mods = GL.scan_psarcs(root)
    kits = []
    for entry in archives:
        arch = pathlib.Path(entry["path"])
        try:
            names = PA.list_names(arch)
        except Exception as ex:
            print(f"WARN {arch.name}: {ex}")
            continue
        for n in names:
            b = str(n).replace("\\", "/").rsplit("/", 1)[-1].lower()
            if b.endswith("-kit.pak") and str(n).lower().startswith("actor97/"):
                kits.append((arch, str(n).replace("\\", "/")))
    if a.limit:
        kits = kits[:a.limit]
    print(f"kit PAKs found: {len(kits)}")

    out_cache = pathlib.Path(a.out_cache)
    out_cache.parent.mkdir(parents=True, exist_ok=True)
    evidence = pathlib.Path(a.evidence)
    evidence.parent.mkdir(parents=True, exist_ok=True)
    index = {}
    if out_cache.exists():
        try:
            index = json.loads(out_cache.read_text(encoding="utf-8"))
        except Exception:
            index = {}

    work = pathlib.Path(tempfile.mkdtemp(prefix="tloukit-kitidx-"))
    done = fails = 0
    try:
        for i, (arch, inner) in enumerate(kits, 1):
            base = inner.rsplit("/", 1)[-1]
            if base in index:
                done += 1
                continue
            row = {"kit": base, "archive": pathlib.Path(arch).name, "inner": inner,
                   "parts": [], "error": None}
            try:
                stage = work / "stage"
                stage.mkdir(parents=True, exist_ok=True)
                PA.extract_entries(arch, {inner}, work / "raw")
                src = None
                for hit in (work / "raw").rglob(base):
                    src = hit
                    break
                if src is None:
                    raise FileNotFoundError(base)
                (stage / base).write_bytes(src.read_bytes())
                raw = (stage / base).read_bytes()
                pak = AC.Pak(stage / base)
                # 2026-10-31 (probe on clicker-female-kit): kits register their
                # look-part names as ASCII pmCollection paths —
                # 'pmCollection0.clicker-female-torso.lod1' — inside the string
                # table. Render-submesh names are generic and CANNOT map look
                # parts; the string table is the real join.
                str_parts = set()
                for m in re.finditer(rb"[A-Za-z0-9_.\-]{8,}", raw):
                    for tok in m.group(0).decode("ascii", "replace").split("."):
                        t = tok.strip().lower()
                        if len(t) >= 6 and "-" in t and not t.startswith(("pmcollection", "collection")) \
                                and not t.isdigit() and "shader" not in t and "partition" not in t \
                                and not t.startswith("lod"):
                            str_parts.add(t)
                sub_names = sorted({sm.get("name", "") for sm in pak.meshes()})
                row["parts"] = sorted(str_parts)
                row["submeshes_generic"] = len(sub_names)
                for pn in str_parts:
                    index.setdefault(pn, {"kit": f"actor97/{base}",
                                          "archive": row["archive"]})
            except Exception as ex:
                row["error"] = f"{type(ex).__name__}: {ex}"
                fails += 1
            with evidence.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            out_cache.write_text(json.dumps(index, ensure_ascii=False, indent=0),
                                 encoding="utf-8")
            print(f"[{i}/{len(kits)}] {base:44} parts={len(row['parts']):3} "
                  f"{'ERR: ' + row['error'][:60] if row['error'] else 'ok'}", flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    out_cache.write_text(json.dumps(index, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"DONE: {len(kits)} kits, {fails} failures, index: {out_cache}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
