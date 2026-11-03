"""Build the Jordan mod with the sneaker's own maps.

Source model: Cyberpunk 2077 mod by drcatherwood, `airjordan_euro`.
  textures/airjordan_euro_lambert_r_d.png   2048x2048  base colour
  textures/airjordan_euro_lambert_r_n.png   2048x2048  normal, two channels (B=0)
  textures/airjordan_euro_lambert_r_r.png   2048x2048  roughness
  mesh/s1_drc_airjordan_euro_ma.Material.json  the binding, both sides identical

TLOU2's shoe material (`objects/characters/ellie/shoes:default`) takes
  slot 1  g_tNdFetchBaseColor01Map   BC1
  slot 2  g_tNdFetchNormal01Map      BC5  (X in R, Y in G, Z rebuilt)
  slot 3  g_tNdFetchAo01Map          BC4  (one channel)

Slot 3 is one channel and the game reads it for **both** AO and roughness (the
export writes `ellie-shoes-ao.tga` twice, as Roughness and as AO). So the
Cyberpunk roughness map goes there: it is data about this shoe, and its mean
(190) is close to the vanilla map's (185), so the baseline stays right.
The source has no AO map at all; using roughness as the shared channel is the
closest honest fit, and the alternative — white — would force roughness to 1.

usage: python build_jordan_material.py <out.psarc> [size]
"""
import json
import pathlib
import sys

import numpy as np
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'src' / 'app'))

import pak_texture as T          # noqa: E402
import psarc_write as W          # noqa: E402
from archive_io import Archive   # noqa: E402

SRC = pathlib.Path(r"C:\Users\ItcyP\Downloads\cybermods\video\source\raw"
                   r"\drcatherwood\feet\airjordan_euro")
JORDAN = pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\common"
                      r"\The Last of Us Part II\mods\tloukit_jordan_shoes.psarc.disabled")
MATERIAL = "ellie/shoes"


def load(name, size):
    with Image.open(SRC / 'textures' / name) as im:
        return np.array(im.convert('RGBA').resize((size, size), Image.LANCZOS))


def main():
    out_path = pathlib.Path(sys.argv[1])
    size = int(sys.argv[2]) if len(sys.argv) > 2 else 1024

    a = Archive(str(JORDAN))
    name = a.names()[0]
    e = a.entry(name)
    pak = e.read(0, e.size)
    a.close()
    print('jordan pak: %d B' % len(pak))

    colour = load('airjordan_euro_lambert_r_d.png', size)
    normal = load('airjordan_euro_lambert_r_n.png', size)
    rough = load('airjordan_euro_lambert_r_r.png', size)
    colour[..., 3] = 255
    # slot 3 is a single channel: the game reads it as AO and as roughness
    ao = np.dstack([rough[..., 0]] * 3 + [np.full((size, size), 255, np.uint8)])

    print('colour mean %s  normal mean %s  roughness mean %.1f'
          % (colour[..., :3].reshape(-1, 3).mean(0).round(1),
             normal[..., :3].reshape(-1, 3).mean(0).round(1),
             rough[..., 0].mean()))

    images = {'color': colour, 'normal': normal, 'ao': ao}
    new_pak, report = T.apply_material(pak, MATERIAL, images, size=size)
    for row in report:
        print('  %-6s slot %2s  %dx%d  %8d B  key %s (was %d B)'
              % (row['role'], row['slot'], row['width'], row['height'],
                 row['size'], row['key'], row['was_size']))

    # every record must still agree with the layout
    for r in T.read_records(new_pak):
        if r.fmt in T.BLOCK_BYTES:
            assert r.size == r.expected_size(), r
    print('all %d record sizes agree with the layout' % len(T.read_records(new_pak)))

    image = W.build_psarc([(name, new_pak)])
    blob = W.wrap_dsar(image, codec='lz4')
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    print('mod: %s  %.1f MB  (pak %d -> %d B)'
          % (out_path, len(blob) / 2 ** 20, len(pak), len(new_pak)))

    # preview what the game will sample
    rec = T.find_record(new_pak, 'ellie-shoes-color')
    back = T.decode(T.read_payload(new_pak, rec), rec)[0][2]
    Image.fromarray(back[..., :3]).save(out_path.with_suffix('.png'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
