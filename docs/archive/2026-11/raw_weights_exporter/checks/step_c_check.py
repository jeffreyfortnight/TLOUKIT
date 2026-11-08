"""Step C: compare the two exports and build a mod from each (plain Python)."""
import pathlib
import struct
import sys

import numpy as np

SB = pathlib.Path(r"C:\Users\ItcyP\AppData\Local\Temp\tloukit_raw_sandbox")
sys.path.insert(0, str(SB / "src" / "app"))

import game_mod as GM            # noqa: E402
import pak_streams as PS         # noqa: E402
import psarc_write as W          # noqa: E402
from vendor import pak_low       # noqa: E402
from vendor import pak_geo_low as G  # noqa: E402

OUT = SB / "out"
VANILLA = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE\data\vanilla_stage\ellie-body.pak")


def key_rows(pos, uv):
    return sorted((round(float(p[0]), 5), round(float(p[1]), 5), round(float(p[2]), 5),
                   round(float(u[0]), 4), round(float(u[1]), 4))
                  for p, u in zip(pos, uv))


glb = GM.read_glb_targets(OUT / "selection.glb")[0]
raw = GM.read_raw_mesh(OUT / "selection.tloumesh")[0]
print("extras GLB      :", dict(sorted(glb["extras"].items())))
print("extras tloumesh :", dict(sorted(raw["extras"].items())))
assert glb["extras"] == raw["extras"], "the two exports must carry the same identity"

g_prim = glb["prims"][0]
r_prim = raw["prims"][0]
print("verts GLB %d, tloumesh %d; indices %d / %d"
      % (len(g_prim["pos"]), len(r_prim["pos"]),
         len(g_prim["indices"]), len(r_prim["indices"])))
print("joints width GLB %s, tloumesh %s" % (g_prim["joints"].shape, r_prim["joints"].shape))
assert key_rows(g_prim["pos"], g_prim["uv0"]) == key_rows(r_prim["pos"], r_prim["uv0"]), \
    "positions/UVs must match the GLB corner for corner"
print("geometry identical to the GLB: positions + UV0 of every corner")

print("influences per vertex, tloumesh:",
      dict(zip(*[list(x) for x in np.unique((r_prim["weights"] > 0).sum(axis=1),
                                            return_counts=True)])))
print("influences per vertex, GLB     :",
      dict(zip(*[list(x) for x in np.unique((g_prim["weights"] > 0).sum(axis=1),
                                            return_counts=True)])))
print("weight row sums: min %.7f max %.7f"
      % (r_prim["weights"].sum(axis=1).min(), r_prim["weights"].sum(axis=1).max()))

game = SB / "game" / "build" / "pc" / "main"
game.mkdir(parents=True, exist_ok=True)
(game / "sp-common.psarc").write_bytes(
    W.build_psarc([("actor97/ellie-body.pak", VANILLA.read_bytes())]))

submesh = int(raw["extras"]["source_submesh"])


def decode(pak_bytes, tag):
    tmp = SB / ("check_%s.pak" % tag)
    tmp.write_bytes(pak_bytes)
    pk = pak_low.Pak(tmp)
    pk.parse_header()
    pk.scan_res_items()
    s = G.parse_submeshes_192(pk)[submesh]
    sk = s["skOff"]
    nv = s["nv"]

    def deref(addr):
        bo = struct.unpack_from("<q", pk.data, addr)[0]
        pid = pk.pointer_page.get(addr)
        return bo + pk.pages[pid][0] if (bo > 0 and pid is not None) else 0

    maps = np.frombuffer(pk.data, dtype="<u4", count=nv * 2,
                         offset=deref(sk + 16)).reshape(-1, 2)
    pool = np.frombuffer(pk.data, dtype="<u4",
                         count=struct.unpack_from("<I", pk.data, sk + 4)[0],
                         offset=deref(sk + 24))
    counts = maps[:, 0]
    sums, bones = [], set()
    for i in range(nv):
        row = pool[int(maps[i, 1]) // 4: int(maps[i, 1]) // 4 + int(counts[i])]
        bones.update((row >> 22).tolist())
        sums.append(float((row & 0x3FFFFF).sum()) / 0x3FFFFF)
    print("%s: nv %d, counts %s, weight sums %.6f..%.6f, bones %s"
          % (tag, nv, sorted(set(counts.tolist())), min(sums), max(sums),
             sorted(bones)))
    return counts, sums, bones


for tag, source in (("from GLB", OUT / "selection.glb"),
                    ("from tloumesh", OUT / "selection.tloumesh")):
    out = OUT / ("mod_%s.psarc" % tag.split()[-1])
    stats = GM.build_mod(str(source), str(out), str(game), vertex_colour="white",
                         log=lambda m: None)
    from archive_io import Archive
    a = Archive(str(out))
    entry = a.entry("actor97/ellie-body.pak")
    data = entry.read(0, entry.size)
    a.close()
    counts, sums, bones = decode(data, tag)
    assert max(sums) < 1.00001 and min(sums) > 0.9999
    assert max(bones) < 1024
print("both builds finished; the pak carries whatever the file had")
