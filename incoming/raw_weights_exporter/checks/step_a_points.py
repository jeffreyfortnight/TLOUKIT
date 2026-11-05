"""Step A: sample real game-space points from a vanilla pak (plain Python)."""
import json
import pathlib
import sys

import numpy as np

SRC = pathlib.Path(sys.argv[1])          # sandbox src
OUT = pathlib.Path(sys.argv[2])          # points.json
sys.path.insert(0, str(SRC / "app"))

import pak_streams as PS  # noqa: E402
from vendor import pak_low  # noqa: E402
from vendor import pak_geo_low as G  # noqa: E402

pak_path = pathlib.Path(sys.argv[3])
tmp = OUT.parent / "vanilla.pak"
tmp.write_bytes(pak_path.read_bytes())
pk = pak_low.Pak(tmp)
pk.parse_header()
pk.scan_res_items()
subs = G.parse_submeshes_192(pk)
target = next(s for s in subs
              if s["nv"] and PS.read_stream(pk, s["pStream"], 0)["typ"] in (64, 65, 75, 76))
vpos = PS.decode(pk, PS.read_stream(pk, target["pStream"], 0))[:, :3]
rng = np.random.default_rng(4)
count = 24
pos = vpos[rng.integers(0, vpos.shape[0], count)]
indices = []
for start in range(0, count - 2, 2):     # triangles that share vertices
    indices += [start, start + 1, start + 2]
indices = np.asarray(indices, dtype=np.int64)
OUT.write_text(json.dumps(dict(submesh=int(target["i"]), name=target["name"],
                               positions=pos.tolist(), indices=indices.tolist())))
print("submesh %d %s, %d points" % (target["i"], target["name"], count))
