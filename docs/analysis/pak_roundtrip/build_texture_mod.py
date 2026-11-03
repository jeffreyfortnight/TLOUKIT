"""Build a texture-swap mod: replace one texture inside a pak, ship a psarc.

This is the proof harness for `app/pak_texture.py`. It reads the pak from the
game (read only), replaces the named texture's whole mip chain, rebuilds the
payload area and writes a mod psarc into the project — never into the game.

    python build_texture_mod.py <pak-name> <texture-substring> <out.psarc> [tint]

`tint` is `red` (default), `green`, `blue` or `checker`.
"""
import pathlib
import sys

import numpy as np
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'src' / 'app'))

import game_mod as G          # noqa: E402
import pak_texture as T       # noqa: E402
import psarc_write as W       # noqa: E402


def tint_image(image, mode):
    rgb = image[..., :3].astype(np.float32)
    lum = (rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32))
    lum = (lum - lum.min()) / max(1e-6, lum.max() - lum.min())
    if mode == 'checker':
        h, w = lum.shape
        yy, xx = np.mgrid[0:h, 0:w]
        cell = max(4, min(h, w) // 8)
        mask = ((yy // cell + xx // cell) % 2).astype(np.float32)
        out = np.stack([255 * mask, 40 * (1 - mask), 220 * (1 - mask)], axis=2)
    else:
        ramp = {'red': ((60, 0, 0), (255, 120, 40)),
                'green': ((0, 50, 0), (120, 255, 80)),
                'blue': ((0, 10, 60), (80, 180, 255))}[mode]
        lo, hi = (np.array(c, dtype=np.float32) for c in ramp)
        out = lo + (hi - lo) * lum[..., None]
    rgba = np.dstack([np.clip(out, 0, 255), np.full(lum.shape, 255.0)]).astype(np.uint8)
    return rgba


def build(pak_name, want, out_path, mode='red'):
    root, how = G.__dict__['pathlib'] and (None, None)
    import game_locator
    root, how = game_locator.detect_root()
    if root is None:
        raise SystemExit('game root not found')
    pak_path, pak_data = G.find_pak(root, pak_name)
    records = T.read_records(pak_data)
    hits = [r for r in records if want.lower() in r.path.lower()]
    if not hits:
        raise SystemExit('no texture matching %r; %d records' % (want, len(records)))
    if len(hits) > 1:
        print('warning: %d matches, using the first' % len(hits))
    rec = hits[0]
    print('target:', T.describe_record(rec))

    mips = T.decode(T.read_payload(pak_data, rec), rec)
    base_w, base_h = rec.width, rec.height
    top = tint_image(mips[0][2], mode)
    chain = [(base_w, base_h, top)]
    for w, h, _img in mips[1:]:
        chain.append((w, h, np.asarray(
            Image.fromarray(top).resize((w, h), Image.BOX))))
    payload = T.encode(chain, rec.fmt)
    print('new payload: %d B (was %d), %d mips' % (len(payload), rec.size, len(chain)))

    new_pak = T.rebuild_payload(pak_data, {rec.item: payload})
    check = T.read_records(new_pak)
    again = [r for r in check if r.item == rec.item][0]
    back = T.decode(T.read_payload(new_pak, again), again)
    diff = np.abs(back[0][2][..., :3].astype(int) - top[..., :3].astype(int)).mean()
    print('read back: %s, mean |diff| vs the image we wrote: %.1f' % (again, diff))

    image = W.build_psarc([(pak_path, new_pak)])
    blob = W.wrap_dsar(image, codec='lz4')
    out = pathlib.Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(blob)
    print('mod: %s  %.1f MB  (pak %d -> %d B)'
          % (out, len(blob) / 2 ** 20, len(pak_data), len(new_pak)))
    preview = out.with_suffix('.png')
    Image.fromarray(top).resize((base_w * 4, base_h * 4), Image.NEAREST).save(preview)
    print('preview:', preview)
    return out


if __name__ == '__main__':
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    build(sys.argv[1], sys.argv[2], sys.argv[3],
          sys.argv[4] if len(sys.argv) > 4 else 'red')
