"""Dump material parameters + texture slots for research (no invented meaning).

Fixes the three defects recorded in docs/archive/2026-11/RESEARCH_MATERIAL_PARAMS.md §5:
  * PSARC-hosted PAKs pass the inner TOC path to the param reader;
  * texture slots are read from the *material* struct, not from a submesh row;
  * every material referenced by any GEOMETRY_1 item is dumped, and the ones
    that are only reachable through a submesh of another LOD are not lost.

Usage:
  python tools/dump_material_params.py <archive.psarc> [inner/path.pak ...]
  python tools/dump_material_params.py <single.pak>
  python tools/dump_material_params.py <archive.psarc> --survey   # one line per material
  python tools/dump_material_params.py <archive.psarc> --json out.json
"""
import argparse
import json
import pathlib
import re
import sys

SRC = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

from archive_io import Archive          # noqa: E402
from texture_format import PakView      # noqa: E402
import material_params as MP            # noqa: E402

GROUP = re.compile(r"(\d{2})(?:Map)?$")


def group_of(name: str):
    """Trailing two-digit material group of a slot or parameter name."""
    m = GROUP.search(str(name or ""))
    return m.group(1) if m else ""


def read_one(archive_path, inner_path, archive=None):
    """Return [{material, addr, params{name: values}, slots[{fetch, ndb}]}].

    ``archive`` lets a survey reuse one open PSARC: re-opening a 21 GB archive
    per PAK re-reads its TOC every time and made a 3000-PAK survey take hours.
    """
    own = archive is None
    if own:
        archive = Archive(pathlib.Path(archive_path))
    try:
        entry = archive.entry(inner_path) if inner_path else archive
        view = PakView(entry)
        rows = view.bindings()
        mats = {}
        for r in rows:
            mats.setdefault(r["material_addr"], {"material": r["material"], "slots": []})
        for r in rows:
            slot = {"fetch": r.get("fetch", ""), "ndb": r.get("ndb", "")}
            if slot not in mats[r["material_addr"]]["slots"]:
                mats[r["material_addr"]]["slots"].append(slot)
        out = []
        for addr, info in mats.items():
            params = MP.read_material_params(archive_path, inner_path, addr, view=view)
            out.append({"material": info["material"], "addr": addr,
                        "params": {p["name"]: p["values"] for p in params if p["name"]},
                        "raw_params": params, "slots": info["slots"]})
        return out
    finally:
        if own:
            archive.close()


ROUGH_MAP = re.compile(r"roughness", re.I)
SPEC_MAP = re.compile(r"specular", re.I)


def survey(archive_path, inners, verbose=False, rows_out=""):
    """Statistics: does a group carry BOTH a roughness map and g_roughnessNN?

    The open question in docs/archive/2026-11/RESEARCH_MATERIAL_PARAMS.md §2 is whether
    ``g_roughnessNN`` is a map centre, a scale or a fallback constant. A group
    that has a roughness map *and* a same-group scalar would let us compare the
    number with the map; a strict either/or split across hundreds of materials
    says the scalar is the value used when the map is absent.
    """
    from collections import Counter, defaultdict
    stats = Counter()
    values = defaultdict(list)
    both = []
    rows = []
    shared = Archive(pathlib.Path(archive_path))
    try:
        _survey_loop(shared, archive_path, inners, stats, values, both, verbose, rows)
    finally:
        shared.close()
    if rows_out:
        pathlib.Path(rows_out).write_text(json.dumps(rows, indent=0, ensure_ascii=False),
                                          encoding="utf-8")
        print(f"wrote {rows_out} ({len(rows)} rows)")


def _survey_loop(shared, archive_path, inners, stats, values, both, verbose, rows=None):
    for n, inner in enumerate(inners, 1):
        try:
            mats = read_one(archive_path, inner, archive=shared)
        except Exception as ex:
            stats["pak_error"] += 1
            if verbose:
                print(f"!! {inner}: {type(ex).__name__}: {ex}")
            continue
        if n % 100 == 0:
            print(f"… {n}/{len(inners)}", flush=True)
        for m in mats:
            maps = {}
            for s in m["slots"]:
                g = group_of(s["fetch"])
                if g:
                    maps.setdefault(g, []).append(s["fetch"])
            rough_params = {group_of(k): v for k, v in m["params"].items()
                            if k.startswith("g_roughness") and group_of(k)}
            spec_params = {group_of(k): v for k, v in m["params"].items()
                           if k.startswith("g_specular") and group_of(k)}
            if rows is not None:
                for g in sorted(set(maps) | set(rough_params) | set(spec_params)):
                    files = maps.get(g, [])
                    rows.append({
                        "pak": inner, "material": m["material"].split(",")[0], "group": g,
                        "rough_map": any(ROUGH_MAP.search(f) for f in files),
                        "spec_map": any(SPEC_MAP.search(f) for f in files),
                        "rough_param": rough_params.get(g),
                        "spec_param": spec_params.get(g),
                        "maps": files,
                        "all_params": m["params"],
                    })
            for g, files in maps.items():
                has_r = any(ROUGH_MAP.search(f) for f in files)
                has_s = any(SPEC_MAP.search(f) for f in files)
                if has_r:
                    stats["group_with_rough_map"] += 1
                    if g in rough_params:
                        stats["rough_map_AND_param"] += 1
                        both.append((inner, m["material"], g, rough_params[g], files))
                    else:
                        stats["rough_map_NO_param"] += 1
                if has_s:
                    stats["group_with_spec_map"] += 1
                    if g in spec_params:
                        stats["spec_map_AND_param"] += 1
                    else:
                        stats["spec_map_NO_param"] += 1
            for g, v in rough_params.items():
                if g not in maps:
                    stats["rough_param_NO_map"] += 1
                    values[g].append(v[0] if v else None)
            stats["materials"] += 1
    print("\n--- summary ---")
    for k in sorted(stats):
        print(f"{k}: {stats[k]}")
    if values:
        print("\ng_roughnessNN values where the group has NO map:")
        for g in sorted(values):
            vals = [v for v in values[g] if v is not None]
            if not vals:
                continue
            print(f"  group {g}: n={len(vals)} min={min(vals):.3f} max={max(vals):.3f} "
                  f"distinct={len(set(vals))}")
    if both:
        print(f"\ngroups with BOTH a roughness map and a scalar: {len(both)}")
        for inner, mat, g, v, files in both[:20]:
            print(f"  {inner} :: {mat.split(',')[0]} group {g} g_roughness{g}={v} "
                  f"maps={files}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("archive")
    ap.add_argument("inners", nargs="*")
    ap.add_argument("--survey", action="store_true")
    ap.add_argument("--json", default="")
    ap.add_argument("--list", default="", help="file with one inner TOC path per line")
    ap.add_argument("--prefix", default="", help="survey every .pak under this TOC prefix")
    ap.add_argument("--rows", default="", help="write every (material, group) row as JSON")
    a = ap.parse_args()
    arc = pathlib.Path(a.archive)
    inners = list(a.inners)
    if a.list:
        inners += [ln.strip() for ln in pathlib.Path(a.list).read_text(encoding="utf-8").splitlines()
                   if ln.strip()]
    if a.prefix or not inners:
        archive = Archive(arc)
        try:
            inners += [n for n in archive.names()
                       if str(n).lower().endswith(".pak")
                       and str(n).lower().startswith(a.prefix.lower())]
        finally:
            archive.close()
    if a.survey:
        return survey(arc, inners, rows_out=a.rows)
    data = []
    for inner in inners:
        try:
            data.extend(read_one(arc, inner if str(arc).lower().endswith(".psarc") else ""))
        except Exception as ex:
            print(f"!! {inner}: {type(ex).__name__}: {ex}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(data, indent=1, ensure_ascii=False),
                                        encoding="utf-8")
        print(f"wrote {a.json} ({len(data)} materials)")
        return
    for m in data:
        print(f"\n=== {m['material']}  @0x{m['addr']:X}")
        for name, vals in m["params"].items():
            print(f"   {name} = {vals}")
        for s in m["slots"]:
            print(f"   slot {s['fetch']} -> {s['ndb']}")


if __name__ == "__main__":
    main()
