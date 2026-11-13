"""Does `g_roughnessRangeNN` describe the roughness map it sits next to?

Hypotheses under test (KNOWLEDGE_BASE.md §4; the 2026-10 notes were retired):

  H1 window:  the pair is [low, high] of a linear remap of the map. Then the pair
              should look like a bracket around the map's own distribution —
              ideally [min, max] or the 1st/99th percentile of the decoded map.
  H2 bias/scale: the pair is (bias, scale) applied to the map; then no relation
              to the map's min/max is expected, but `scale` should cluster near 1
              for materials that are not deliberately re-tuned.

Only materials that have BOTH a `...RoughnessNNMap` slot and `g_roughnessRangeNN`
for the same group can answer this. Textures are decoded from the shipped game
through the same catalog the exporter uses (read-only).

Usage: python tools/analyse_roughness_range.py [max_materials]
"""
import sys
import pathlib
import statistics

SRC = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))

import settings as S                      # noqa: E402
from contextlib import closing            # noqa: E402
from texture_catalog import Catalog, image_for   # noqa: E402
from archive_io import Archive            # noqa: E402
from texture_format import PakView        # noqa: E402
import material_params as MP              # noqa: E402
import game_locator as GL                 # noqa: E402
import os as _os                          # noqa: E402

# 2026-11-01 (audit): detected like the app instead of a hard-coded Steam path.
MAIN, _how = GL.detect_root(_os.environ.get("TLOUKIT_GAME_ROOT", ""))
if MAIN is None:
    raise SystemExit("game not found: set TLOUKIT_GAME_ROOT to the folder holding *.psarc")
SP = MAIN / "sp-common.psarc"

# (pak, material substring, group) picked from the survey: map + range coexist
CASES = [
    ("actor97/abby-arm.pak", "abby-arms:default", "04"),
    ("actor97/abby-backpack.pak", "backpack:default", "03"),
    ("actor97/abby-arm-straps.pak", "leather-strap-wrist-bind:default", "01"),
    ("actor97/abby-80s-body.pak", "abby-arms:default", "04"),
    ("actor97/abby-80s-head.pak", "abby-80s-head:default", "05"),
    ("actor97/abby-80s-head.pak", "abby-80s-head:default", "06"),
    ("actor97/abby-badlands-head.pak", "abby-badlands-head:default", "05"),
    ("actor97/abby-badlands-head.pak", "abby-badlands-head:default", "06"),
]


def stats(img):
    import numpy as np
    arr = np.asarray(img.convert("L"), dtype=np.float32) / 255.0
    flat = arr.reshape(-1)
    return dict(min=float(flat.min()), p01=float(np.percentile(flat, 1)),
                p50=float(np.percentile(flat, 50)), p99=float(np.percentile(flat, 99)),
                max=float(flat.max()), mean=float(flat.mean()))


def main(limit=8):
    db = S.ensure_dirs().get("textures")
    if not db or not pathlib.Path(db).exists():
        print("texture catalog not built (open Texture Browser once)")
        return
    rows = []
    with closing(Catalog(db)) as cat, closing(Archive(SP)) as archive:
        for pak, mat_sub, group in CASES[:limit]:
            try:
                view = PakView(archive.entry(pak))
                binds = view.bindings()
            except Exception as ex:
                print(f"!! {pak}: {type(ex).__name__}: {ex}")
                continue
            target = next((b for b in binds if mat_sub in b["material"]), None)
            if target is None:
                print(f"!! {pak}: material {mat_sub} not found")
                continue
            params = {p["name"]: p["values"] for p in
                      MP.read_material_params(str(SP), pak, target["material_addr"], view=view)}
            pair = params.get(f"g_roughnessRange{group}")
            slot_name = next((b["fetch"] for b in binds
                              if b["material_addr"] == target["material_addr"]
                              and b["fetch"].lower().endswith(f"roughness{group}map")), "")
            if not pair or not slot_name:
                print(f"!! {pak} g{group}: pair={pair} slot={slot_name}")
                continue
            ndb = next(b["ndb"] for b in binds
                       if b["material_addr"] == target["material_addr"]
                       and b["fetch"] == slot_name)
            cands = cat.candidates_by_path(ndb)
            if not cands:
                print(f"!! {pak} g{group}: no indexed copy of {ndb}")
                continue
            t = sorted(cands, key=lambda c: -int(c["width"]))[0]
            img, _sha = image_for(t, "stored")
            st = stats(img)
            rows.append((pak, mat_sub.split(":")[0], group, pair, st, t["width"], t["height"]))
            print(f"\n{pak} :: {mat_sub.split(':')[0]}  group {group}")
            print(f"   g_roughnessRange{group} = [{pair[0]:.3f}, {pair[1]:.3f}]")
            print(f"   map {t['width']}x{t['height']}: min {st['min']:.3f} p01 {st['p01']:.3f} "
                  f"p50 {st['p50']:.3f} p99 {st['p99']:.3f} max {st['max']:.3f} mean {st['mean']:.3f}")
    print("\n--- summary ---")
    if not rows:
        print("no cases")
        return
    d_lo = [abs(r[3][0] - r[4]["p01"]) for r in rows]
    d_hi = [abs(r[3][1] - r[4]["p99"]) for r in rows]
    print(f"|v0 - p01(map)| median {statistics.median(d_lo):.3f}")
    print(f"|v1 - p99(map)| median {statistics.median(d_hi):.3f}")
    print(f"pairs ascending (v0<v1): {sum(1 for r in rows if r[3][0] < r[3][1])}/{len(rows)}")
    print(f"map inside the pair: {sum(1 for r in rows if r[4]['min'] >= min(r[3]) and r[4]['max'] <= max(r[3]))}/{len(rows)}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
