"""Combine the verified Jordan geometry mod with a recoloured shoe texture.

One launch, two independent signals:

  * Jordan shoes appear  -> the geometry path still works after the rebuild;
  * shoes are red        -> the texture write path works in game;
  * Jordan but not red   -> geometry fine, the engine takes the dictionary
                            master instead of the pak's own copy.

usage: python build_jordan_red.py <out.psarc> [WxH]
"""
import pathlib
import sys

import numpy as np
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'src' / 'app'))

import pak_texture as T          # noqa: E402
import psarc_write as W          # noqa: E402
from archive_io import Archive   # noqa: E402

JORDAN = pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\common"
                      r"\The Last of Us Part II\mods\tloukit_jordan_shoes.psarc.disabled")


def tint(image):
    rgb = image[..., :3].astype(np.float32)
    lum = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    lum = (lum - lum.min()) / max(1e-6, lum.max() - lum.min())
    lo = np.array([60, 0, 0], dtype=np.float32)
    hi = np.array([255, 120, 40], dtype=np.float32)
    out = lo + (hi - lo) * lum[..., None]
    return np.dstack([np.clip(out, 0, 255), np.full(lum.shape, 255.0)]).astype(np.uint8)


def main():
    out_path = pathlib.Path(sys.argv[1])
    size = int(sys.argv[2]) if len(sys.argv) > 2 else 1024
    a = Archive(str(JORDAN))
    name = a.names()[0]
    e = a.entry(name)
    pak = e.read(0, e.size)
    a.close()
    print('jordan pak: %d B' % len(pak))

    rec = T.find_record(pak, 'ellie-shoes-color')
    mips = T.decode(T.read_payload(pak, rec), rec)
    red = tint(mips[0][2])
    new_pak, info = T.replace_and_rekey(pak, rec, red, width=size, height=size)
    print('texture: %dx%d, %d mips, %d B (was %dx%d, %d B)'
          % (info['width'], info['height'], info['mips'], info['size'],
             info['was']['width'], info['was']['height'], info['was']['size']))
    print('key: %s -> %s  (%d references rewritten)'
          % ('0x%016X' % rec.key, info['key'], info['sites']))

    check = T.find_record(new_pak, 'ellie-shoes-color')
    assert check.size == check.expected_size(), check
    back = T.decode(T.read_payload(new_pak, check), check)[0][2]
    print('read back %r, mean rgb %s'
          % (check, back[..., :3].reshape(-1, 3).mean(axis=0).round(0)))
    print('geometry page kept: %d -> %d B' % (len(pak), len(new_pak)))

    image = W.build_psarc([(name, new_pak)])
    blob = W.wrap_dsar(image, codec='lz4')
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    print('mod: %s  %.1f MB' % (out_path, len(blob) / 2 ** 20))
    Image.fromarray(back).resize((512, 512), Image.LANCZOS).save(
        out_path.with_suffix('.png'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
