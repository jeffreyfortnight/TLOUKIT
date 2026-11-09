"""Build glTF 2.0 PBR materials for exported TLOU2 meshes.

Design (2026-10-26):
* one material per mesh, built from the game material descriptor + texture
  bindings that are already in the catalogue (no hardcoded character names);
* channel packing follows ``material_map`` (R=roughness, G=AO, B=metalness for
  TLOU2 pack maps; glTF expects G=roughness, B=metalness, R=occlusion, so the
  channels are re-packed into dedicated images);
* the original preview materials are *replaced*, not appended, so Blender's
  material list contains no grey leftovers;
* every decision is recorded in ``material_manifest.json`` and in each
  material's ``extras``: chosen resolution, source kind (dict/inline), slot and
  the reason. Unproven slots stay unresolved with an explicit reason.
"""
from pathlib import Path
from contextlib import closing
import copy
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import tempfile
from PIL import Image, ImageDraw, ImageFilter
from glb_validate import GlbReader, validate_file
from texture_catalog import Catalog, image_for, fingerprint
from texture_format import canonical_path
from archive_io import Archive
from settings import atomic_write_json
import material_map as MM


DEFAULT_PREVIEW_RGB = (0.57, 0.59, 0.62)

# Measured on the shipped ``ellie-eyes-iris-color.tga`` (512x512 BC1): the iris
# disc fills 0.448 of the frame, centred. The game shader samples it on UV2 with
# a parallax height; we paste it into the sclera's placeholder disc instead,
# whose position and radius are measured from ``iris-height.tga`` (a clean disc,
# 87 px of 512 at 0.504/0.500).
IRIS_DISC_FRACTION = 0.448
DEFAULT_IRIS_DISC_FRACTION = 0.17


def safe_name(value, stem_cap: int = 70):
    stem = re.sub(r'[^\w.-]+', '_', value, flags=re.UNICODE).strip('._')[:stem_cap] or 'resource'
    return stem + '--' + hashlib.sha256(value.encode()).hexdigest()[:10]


def write_glb(path, g, data):
    data = bytes(data) + b'\0' * (-len(data) % 4)
    g['buffers'][0]['byteLength'] = len(data)
    j = json.dumps(g, separators=(',', ':'), ensure_ascii=False).encode()
    j += b' ' * (-len(j) % 4)
    raw = (struct.pack('<III', 0x46546C67, 2, 28 + len(j) + len(data))
           + struct.pack('<I4s', len(j), b'JSON') + j
           + struct.pack('<I4s', len(data), b'BIN\0') + data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.glb.tmp')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw)
        Path(tmp).replace(path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _mesh_arrays(g, r, mesh_index):
    """POSITION/TEXCOORD_0/indices numpy arrays of a GLB mesh (primitives merged)."""
    import numpy as np
    comp = {5120: 'b', 5121: 'B', 5122: 'h', 5123: 'H', 5125: 'I', 5126: 'f'}
    ncomp = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}

    def arr(ai):
        a = r.g['accessors'][ai]
        bv = r.g['bufferViews'][a['bufferView']]
        dt = np.dtype('<' + comp[a['componentType']])
        return np.frombuffer(r.bin, dtype=dt, count=a['count'] * ncomp[a['type']],
                             offset=bv.get('byteOffset', 0) + a.get('byteOffset', 0)
                             ).reshape(a['count'], ncomp[a['type']]).astype(np.float64)

    pos = []
    uv = []
    idx = []
    base = 0
    for pr in r.g['meshes'][mesh_index]['primitives']:
        p = arr(pr['attributes']['POSITION'])
        u = arr(pr['attributes']['TEXCOORD_0']) if 'TEXCOORD_0' in pr['attributes'] else None
        i = arr(pr['indices']).astype(np.int64).reshape(-1)
        pos.append(p)
        uv.append(u if u is not None else np.zeros((len(p), 2)))
        idx.append(i + base)
        base += len(p)
    return np.vstack(pos), np.vstack(uv), np.concatenate(idx)


def normal_orientation(pos, uv, idx, img, limit=900):
    """Data-driven tangent-space normal orientation (kept from the previous build).

    Builds an approximate per-triangle tangent frame from positions+UVs and
    compares bilinearly sampled map normals (4 conventions: Y stored/flipped x
    U normal/flipped) with smooth geometric normals. Returns the convention
    with the highest median cosine; margins are reported so callers can see
    whether the test actually discriminated.
    """
    import numpy as np
    w, h = img.size
    # Keep the converted image alive: numpy wraps PIL's buffer without owning
    # it, and a temporary here would leave a dangling array (crash at GC).
    rgb_img = img.convert('RGB')
    px = np.asarray(rgb_img, dtype=np.float32) / 255.0
    tris = idx.reshape(-1, 3)
    if len(tris) > limit:
        tris = tris[np.random.default_rng(3).choice(len(tris), limit, replace=False)]
    p0, p1, p2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
    u0, u1, u2 = uv[tris[:, 0]], uv[tris[:, 1]], uv[tris[:, 2]]
    gn = np.cross(p1 - p0, p2 - p0)
    gn /= np.maximum(np.linalg.norm(gn, axis=1, keepdims=True), 1e-12)
    e1, e2 = p1 - p0, p2 - p0
    du1, dv1 = u1 - u0, u2 - u0
    det = du1[:, 0] * dv1[:, 1] - du1[:, 1] * dv1[:, 0]
    ok = np.abs(det) > 1e-12
    if not ok.any():
        return 'stored', 0.0
    r_ = 1.0 / det[ok]
    T = (e1[ok] * dv1[ok][:, 1:2] - e2[ok] * du1[ok][:, 1:2]) * r_[:, None]
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    B = np.cross(gn[ok], T)
    B /= np.maximum(np.linalg.norm(B, axis=1, keepdims=True), 1e-12)
    N = gn[ok]
    cent = (u0[ok] + u1[ok] + u2[ok]) / 3.0
    cu, cv = cent[:, 0], cent[:, 1]
    results = {}
    for u_flip in (False, True):
        x = np.clip(cu if not u_flip else 1.0 - cu, 0, 0.9999) * (w - 1)
        y = np.clip(1.0 - cv, 0, 0.9999) * (h - 1)  # UV origin bottom-left -> image top-down
        xi, yi = x.astype(np.int32), y.astype(np.int32)
        rgb = px[yi, xi]
        n = np.zeros((len(rgb), 3), dtype=np.float64)
        n[:, 0] = rgb[:, 0] * 2 - 1
        for y_flip in (False, True):
            n2 = n.copy()
            n2[:, 1] = (rgb[:, 1] * 2 - 1) * (-1 if y_flip else 1)
            n2[:, 2] = np.sqrt(np.maximum(0, 1 - n2[:, 0] ** 2 - n2[:, 1] ** 2))
            world = n2[:, 0:1] * T + n2[:, 1:2] * B + n2[:, 2:3] * N
            results[('flipU' if u_flip else 'u', 'flipY' if y_flip else 'y')] = \
                float(np.median((world * gn[ok]).sum(1)))
    best = max(results, key=results.get)
    ordered = sorted(results.values(), reverse=True)
    margin = ordered[0] - ordered[1]
    # Green bias alone is always orthogonal to the geometric normal on smooth
    # regions, so only flip when the sampled map normals demonstrably track
    # the mesh slope (median cosine > 0.5) with a clear convention margin.
    if best[1] == 'flipY' and ordered[0] > 0.5 and margin > 0.15:
        return 'flip', margin
    return 'stored', margin


# ---------------------------------------------------------------- resolution

def texture_kind(t):
    inner = (t.get('inner_path') or '').replace('\\', '/').lower()
    if 'texturedict' in inner:
        return 'dict'
    if inner:
        return 'inline'
    return 'payload'


def pick_texture(cands, cap=None):
    """Maximum shipped resolution, optionally capped; dict master wins ties."""
    pool = list(cands)
    downscale = False
    if cap:
        under = [c for c in pool if max(int(c['width']), int(c['height'])) <= int(cap)]
        if under:
            pool = under
        else:
            pool = [min(pool, key=lambda c: int(c['width']) * int(c['height']))]
            downscale = True
    best = max(pool, key=lambda c: (int(c['width']) * int(c['height']),
                                    texture_kind(c) == 'dict',
                                    int(json.loads(c['data']).get('mips') or 0)))
    return best, downscale


PROMOTE_P99_MAX = 12.0      # 99th percentile of per-pixel difference, 0..255
PROMOTE_OUTLIER_SHARE = 0.001  # share of pixels differing by more than 24 levels


def promote_if_same_image(cat, t, im, sha, cap=None, cache=None):
    """Use a bigger file with the same art name ONLY when it is provably the same picture.

    The game sometimes ships one art asset twice under two different texture keys
    (different resolutions). Measured 2026-11-01:

    * ``ellie-arms-clean-color`` 1024 vs 2048 — p99 difference 8 levels, 0.00% of
      pixels differ by more than 24 → one picture at two sizes;
    * ``ellie-head-seattle-color`` 1024 vs ``ellie-head-color`` 2048 — p99 39,
      3.27% of pixels differ → the 2K file is a CLEANER head (no baked dirt), a
      different state. Substituting it would quietly remove the grime.

    So the test is local, not global: a whole-image correlation cannot tell dirt
    from resolution. Nothing is ever invented — either the pixels match or the
    bound texture stays.
    """
    import numpy as np
    cache = cache if cache is not None else {}
    sibs = cat.larger_siblings(t)
    if not sibs:
        return t, im, sha, None
    best = sibs[0]
    if cap and max(int(best['width']), int(best['height'])) > int(cap):
        return t, im, sha, None
    ck = (t['id'], best['id'])
    if ck in cache:
        return cache[ck]
    try:
        sib_im, sib_sha = image_for(best, 'stored')
        w = min(im.width, sib_im.width)
        h = min(im.height, sib_im.height)
        a = np.asarray(im.convert('RGB').resize((w, h)), dtype=np.float32)
        b = np.asarray(sib_im.convert('RGB').resize((w, h)), dtype=np.float32)
        diff = np.abs(a - b).max(axis=2)
        p99 = float(np.percentile(diff, 99))
        share = float((diff > 24).mean())
        mse = float(((a - b) ** 2).mean())
        psnr = 10.0 * math.log10(255.0 ** 2 / max(mse, 1e-9))
    except Exception:
        cache[ck] = (t, im, sha, None)
        return cache[ck]
    if p99 <= PROMOTE_P99_MAX and share <= PROMOTE_OUTLIER_SHARE:
        proof = dict(from_size=[im.width, im.height],
                     to_size=[sib_im.width, sib_im.height],
                     psnr=round(psnr, 2), p99_diff=round(p99, 1),
                     outlier_share=round(share, 5),
                     rule='same picture at a higher resolution (local difference test); '
                          'the game ships both, so the bigger one is used')
        res = (best, sib_im, sib_sha, proof)
    else:
        res = (t, im, sha, None)
    cache[ck] = res
    return res


def _channel_image(im, channel):
    if channel == 'rgb':
        return im.convert('RGB')
    if channel == 'a':
        src = im if im.mode == 'RGBA' else im.convert('RGBA')
        return src.getchannel('A')
    import numpy as np
    # Hold the converted image: np.asarray does not keep PIL's buffer owner alive.
    rgb = im.convert('RGB')
    arr = np.asarray(rgb)
    return Image.fromarray(arr[:, :, {'r': 0, 'g': 1, 'b': 2}[channel]].copy(), 'L')


def _fit(im, size):
    if tuple(im.size) == tuple(size):
        return im
    return im.resize(size, Image.LANCZOS)


def _solid(size, value=255):
    return Image.new('L', size, value)


# ---------------------------------------------------------------- embedding

class _GlbWriter:
    """Appends PNG payloads to the GLB and deduplicates identical images."""

    def __init__(self, g, data):
        self.g = g
        self.data = data
        self.cache = {}

    def embed(self, name, im):
        buf = io.BytesIO()
        im.save(buf, format='PNG')
        raw = buf.getvalue()
        key = (im.mode, im.size, hashlib.sha256(raw).hexdigest())
        if key in self.cache:
            return self.cache[key]
        self.data.extend(b'\0' * (-len(self.data) % 4))
        view = len(self.g.setdefault('bufferViews', []))
        self.g['bufferViews'].append(dict(buffer=0, byteOffset=len(self.data), byteLength=len(raw)))
        self.data.extend(raw)
        image = len(self.g.setdefault('images', []))
        self.g['images'].append(dict(bufferView=view, mimeType='image/png', name=name))
        tex = len(self.g.setdefault('textures', []))
        self.g['textures'].append(dict(source=image))
        self.cache[key] = tex
        return tex


# ---------------------------------------------------------------- material

def _submesh_bindings(bindings, mesh_name):
    """Exact submesh match first, then a case-insensitive fallback."""
    exact = [b for b in bindings if mesh_name in (json.loads(b['data']).get('submeshes') or [])]
    if exact:
        return exact
    low = mesh_name.lower()
    return [b for b in bindings
            if any(str(s).lower() == low for s in (json.loads(b['data']).get('submeshes') or []))]


def _game_base_color(material_params):
    """(rgb, param_name) from `g_baseColorNN` for a material with no colour map."""
    for p in material_params or []:
        name = str(p.get("name") or "")
        if not name.startswith("g_baseColor") or name.startswith("g_baseColorOverlay"):
            continue
        vals = p.get("values") or []
        if len(vals) >= 3 and not p.get("suspicious"):
            try:
                rgb = [max(0.0, min(1.0, float(v))) for v in vals[:3]]
            except (TypeError, ValueError):
                continue
            return rgb, name
    return None


def _material_name(subs, mesh_name):
    if not subs:
        return mesh_name
    data = json.loads(subs[0]['data'])
    return data.get('material') or mesh_name


_GROUP_RE = re.compile(r'(\d{2})(?:Map)?$')


def _group_of(name):
    m = _GROUP_RE.search(str(name or ''))
    return m.group(1) if m else ''


def _game_roughness_constant(material_params, chosen=None):
    """(value, param_name) for a material whose group ships no roughness map.

    ``g_roughnessNN`` is a scalar in the parameter table. Over 2976 actor97 PAKs
    it coexists with a same-group roughness map in 11 of 512 mapped groups, i.e.
    it is the constant the shader reads when there is no map. The group is taken
    from the base-colour slot when there is one (that is the material's main
    group), otherwise group 01, otherwise the lowest group present.
    """
    values = {}
    for p in material_params or []:
        name = str(p.get('name') or '')
        if not name.startswith('g_roughness') or 'Range' in name:
            continue
        group = _group_of(name)
        vals = p.get('values') or []
        if group and vals and not p.get('suspicious'):
            try:
                values[group] = float(vals[0])
            except (TypeError, ValueError):
                continue
    if not values:
        return None
    group = ''
    for role in (MM.BASE_COLOR, MM.NORMAL):
        src = (chosen or {}).get(role) or {}
        group = _group_of(src.get('slot'))
        if group:
            break
    if group not in values:
        group = '01' if '01' in values else sorted(values)[0]
    value = max(0.0, min(1.0, values[group]))
    return round(value, 4), f'g_roughness{group}'


def _shader_name(material):
    return material.rsplit(',', 1)[-1] if ',' in material else ''


# ---------------------------------------------------------------- eyes

def _iris_disc(height_img=None):
    """(cx, cy, r) of the iris disc in sclera UV space, as fractions."""
    if height_img is not None:
        import numpy as np
        arr = np.asarray(height_img.convert('L'), dtype=np.float32) / 255.0
        mask = arr > 0.5
        if mask.any():
            ys, xs = np.nonzero(mask)
            h, w = arr.shape
            return (float(xs.mean()) / w, float(ys.mean()) / h,
                    float(np.sqrt(len(xs) / np.pi) / w))
    return 0.5, 0.5, DEFAULT_IRIS_DISC_FRACTION


def _composite_iris(sclera, iris, height_img=None):
    """Paste the iris disc over the sclera's placeholder disc (UV0 space).

    The game composites the iris on UV2 with a parallax height; a glTF base
    colour cannot do that, so the iris is placed where the sclera itself
    reserves room for it. Geometry comes from the shipped data (iris-height
    disc), and the result is flagged as an approximation in the metadata.
    """
    cx, cy, r = _iris_disc(height_img)
    size = sclera.size
    target_r = r * min(size)
    src_disc = IRIS_DISC_FRACTION * min(iris.size)
    if target_r < 2 or src_disc < 2:
        return sclera, dict(applied=False, reason='iris disc not measurable')
    scale = target_r / src_disc
    w = max(3, int(round(iris.width * scale)))
    h = max(3, int(round(iris.height * scale)))
    disc = iris.convert('RGB').resize((w, h), Image.LANCZOS)
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).ellipse((1, 1, w - 2, h - 2), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(1, int(min(w, h) * 0.01))))
    out = sclera.convert('RGB').copy()
    out.paste(disc, (int(round(cx * size[0] - w / 2)),
                     int(round(cy * size[1] - h / 2))), mask)
    return out, dict(applied=True, disc_centre=[round(cx, 4), round(cy, 4)],
                     disc_radius=round(r, 4), scale=round(scale, 4),
                     note='iris pasted into the sclera placeholder disc (UV0); '
                          'the game composites it on UV2 with parallax height')


def _link_into_slot_dir(png_rel, output_root, slot_dir, slot):
    """Hard-link a layer PNG as ``<material>/<slot>.png`` (copy if linking fails).

    Re-writing an existing target uses a plain copy over it instead of
    unlink-then-link: the file is never missing mid-write, and a repeated export
    does not churn the disk (and does not look like a bulk delete to file
    guards).
    """
    if not slot_dir:
        return None
    try:
        src = Path(output_root) / png_rel
        slot_dir.mkdir(parents=True, exist_ok=True)
        dst = slot_dir / (re.sub(r'[^\w.-]+', '_', str(slot)) + '.png')
        if dst.exists():
            shutil.copy2(src, dst)
        else:
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
        return str(dst.relative_to(output_root))
    except OSError:
        return None


def _export_layers(cat, layers, output_root, ctx, cap, slot_dir=None):
    """Decode every layer slot once, write shared PNGs, return records+images."""
    out = []
    images = {}
    shared = ctx.setdefault('shared', {})
    cache = shared.setdefault('layer_cache', {})
    folder = Path(output_root) / 'Textures' / '_layers'
    for item in layers:
        ndb = item.get('ndb') or ''
        if not ndb:
            out.append(dict(item, png=None, reason='binding has no art path'))
            continue
        canon = canonical_path(ndb)
        rec = dict(item, canon=canon)
        if canon in cache:
            cached = cache[canon]
            rec.update({k: v for k, v in cached.items() if k != 'image'})
            out.append(rec)
            if item['role'] == MM.IRIS_HEIGHT and cached.get('image') is not None:
                images[MM.IRIS_HEIGHT] = cached['image']
            continue
        cands = cat.candidates_by_path(ndb)
        if not cands:
            rec.update(png=None, reason='no indexed copy of this art path')
            out.append(rec)
            continue
        t, _down = pick_texture(cands, cap)
        try:
            im, _sha = image_for(t, 'stored')
        except Exception as ex:
            rec.update(png=None, reason=f'decode failed: {type(ex).__name__}')
            out.append(rec)
            continue
        name = (re.sub(r'[^\w.-]+', '_', canon.rsplit('/', 1)[-1])[:56] or 'layer')
        name += '--' + hashlib.sha256(canon.encode()).hexdigest()[:8] + '.png'
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / name
        im.save(p, format='PNG')
        cached = dict(png=str(p.relative_to(output_root)), width=im.width,
                      height=im.height, format=t['format'],
                      source=t.get('inner_path') or t.get('path'))
        if item['role'] == MM.IRIS_HEIGHT:
            cached['image'] = im
            images[MM.IRIS_HEIGHT] = im
        cache[canon] = cached
        # 'image' is a live PIL object kept only for the iris-height bake; it
        # must never reach the GLB JSON.
        rec.update({k: v for k, v in cached.items() if k != 'image'})
        out.append(rec)
    for rec in out:
        if rec.get('png'):
            rec['slot_png'] = _link_into_slot_dir(rec['png'], output_root, slot_dir,
                                                  rec.get('slot') or rec.get('role'))
    return out, images


def _bake_iris_normal(cat, output_root, size, iris_meta, cap, writer, mat,
                      save_png, record, layers):
    """Bake iris-normal.tga into a neutral normal map inside the iris disc.

    The game samples the iris normal on UV2 and only inside the iris, but glTF
    has one normal map for the whole primitive. Pasting the disc into a flat
    (128,128,255) normal keeps the sclera untouched and applies the game's own
    relief where the iris is — no invented values, only a neutral outside.
    """
    if not iris_meta or not iris_meta.get('applied'):
        return dict(applied=False, reason='no iris disc geometry')
    ndb = next((L.get('ndb') for L in (layers or [])
                if L.get('role') == MM.IRIS_NORMAL and L.get('ndb')), None)
    if not ndb:
        return dict(applied=False, reason='material binds no iris normal')
    cands = cat.candidates_by_path(ndb)
    if not cands:
        return dict(applied=False, reason='iris normal not indexed')
    t, _down = pick_texture(cands, cap)
    im, sha = image_for(t, 'stored')
    cx, cy = iris_meta['disc_centre']
    r = iris_meta['disc_radius']
    target_r = r * min(size)
    src_disc = IRIS_DISC_FRACTION * min(im.size)
    if target_r < 2 or src_disc < 2:
        return dict(applied=False, reason='iris disc not measurable')
    scale = target_r / src_disc
    w = max(3, int(round(im.width * scale)))
    h = max(3, int(round(im.height * scale)))
    disc = im.convert('RGB').resize((w, h), Image.LANCZOS)
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).ellipse((1, 1, w - 2, h - 2), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(1, int(min(w, h) * 0.01))))
    base = Image.new('RGB', size, (128, 128, 255))
    base.paste(disc, (int(round(cx * size[0] - w / 2)),
                      int(round(cy * size[1] - h / 2))), mask)
    tex = writer.embed(f'normal_iris:{mat["name"]}', base)
    mat['normalTexture'] = {'index': tex}
    source = dict(role=MM.NORMAL, channel='rgb', slot='g_tNdFetchIrisNormalMap',
                  evidence='iris relief from the game normal map, baked into a neutral '
                           'normal (game samples it on UV2 inside the iris disc)',
                  texture=t, ndb=ndb, downscaled=False, manual=False, payload_sha256=sha)
    rec = record(MM.NORMAL, tex, base, source)
    rec['png'] = str(save_png(base, 'normal_iris.png').relative_to(output_root))
    rec['applied_as'] = 'iris normal inside the disc; neutral (flat) elsewhere'
    return dict(applied=True, source=ndb, texture=t.get('inner_path') or t.get('path'),
                note='neutral normal outside the iris disc')



_OVERRIDES_CACHE = {}


def _material_overrides():
    """Explicit, user-editable colour overrides for materials with no colour map.

    The game tints a few materials (hair tie, lashes, tear film) with a shader
    constant that is not stored per material. Instead of inventing a value we
    read ``material_overrides.json`` from the data folder; every entry names its
    source, so a community-derived colour is never presented as game data.
    """
    if "data" in _OVERRIDES_CACHE:
        return _OVERRIDES_CACHE["data"]
    data = []
    try:
        import settings as S
        # ensure_dirs() has no "data" key; the data root is the parent of State/.
        path = Path(S.ensure_dirs()["state"]).parent.parent / "material_overrides.json"
        if path.is_file():
            payload = json.loads(path.read_text(encoding="utf-8"))
            data = payload.get("overrides") or []
    except Exception:
        data = []
    _OVERRIDES_CACHE["data"] = data
    return data


def _override_for(material_name):
    low = (material_name or "").lower()
    for entry in _material_overrides():
        match = str(entry.get("match") or "").lower()
        if match and match in low:
            return entry
    return None


def gore_base_layer(layer_records):
    """The layer a gore-decal shader uses as its albedo, or None.

    `bloater-gore-cap`, `bloater-gore-cap-head` and `stalker-fungus` ship no
    `g_tNdFetchBaseColor01Map`: the game names one of their layers
    `g_tNdFetchBaseGoreDecalBaseColorMap` and that layer is the surface colour.
    The Blender builder has read it this way since the beginning; the glTF path
    did not, so those meshes exported pure white.
    """
    return next((l for l in (layer_records or [])
                 if 'basegoredecalbasecolor' in str(l.get('slot') or '').lower()
                 and l.get('png')), None)


def build_material(cat, mesh_name, subs, writer, output_root, cap, ctx):
    """Return (gltf material, record dict) for one mesh."""
    maps = []
    unresolved = []
    layers = []
    chosen = {}          # role -> record (first proven binding wins)
    conflicts = []
    normal_meta = {}
    # Manual choices are rare; skip the per-binding lookup entirely when the
    # table is empty (it is on a normal export).
    has_choices = bool(cat.db.execute('SELECT 1 FROM choices LIMIT 1').fetchone())

    for b in sorted(subs, key=lambda x: (x['material'], x['slot'])):
        data = json.loads(b['data'])
        ndb = data.get('ndb') or ''
        slot = b['slot']
        plan = list(MM.slot_plan(slot))
        manual = cat.assignment(b) if has_choices else None
        if manual and manual.get('manual'):
            ch = 'r' if manual['role'] in (MM.ROUGHNESS, MM.AO, MM.TRANSPARENCY) else 'rgb'
            plan = [(manual['role'], ch, 'explicit manual choice')]
        if not plan:
            lp = MM.layer_plan(slot)
            if lp:
                # Blended overlay (blood/burn/mud/fabric layer). Exported as a
                # PNG for the user, never written into the PBR material.
                layers.append(dict(slot=slot, ndb=ndb, role=lp[0][0],
                                   note=lp[0][2]))
                continue
            extra = MM.unknown_pack_channels(slot)
            unresolved.append(dict(slot=slot, ndb=ndb,
                                   reason='slot is not a proven PBR channel'
                                          + (f' (unmapped pack channels: {", ".join(extra)})' if extra else '')))
            continue
        for role, channel, evidence in plan:
            if role in chosen:
                conflicts.append(dict(slot=slot, role=role,
                                      kept=chosen[role]['slot'],
                                      reason='second binding for the same role'))
                continue
            if not ndb:
                unresolved.append(dict(slot=slot, reason='binding has no art path'))
                continue
            if manual and manual.get('manual'):
                cands = [manual['texture']]
                match = 'manual'
            else:
                cache = ctx.setdefault('pick_cache', {})
                # The binding key is part of the cache key: two bindings that
                # name the same art path but different keys are different
                # textures (that is exactly how a mod copy differs).
                key = (b.get('key'), ndb, role, cap)
                if key in cache:
                    t, downscale, match = cache[key]
                    cands = None
                else:
                    cands, match = cat.candidates_for_binding(b)
            if cands is not None and not cands:
                unresolved.append(dict(slot=slot, ndb=ndb,
                                       reason='no indexed copy of this texture key or art path '
                                              'is readable'))
                continue
            if cands is not None:
                t, downscale = pick_texture(cands, cap)
                if not (manual and manual.get('manual')):
                    cache[key] = (t, downscale, match)
            im, sha = image_for(t, 'stored')
            if downscale:
                k = float(cap) / max(im.width, im.height)
                im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))),
                               Image.LANCZOS)
            promoted = None
            if not downscale and not (manual and manual.get('manual')):
                # Same art name, higher resolution, same pixels → use it.
                t, im, sha, promoted = promote_if_same_image(
                    cat, t, im, sha, cap, ctx.setdefault('promote_cache', {}))
            chosen[role] = dict(role=role, channel=channel, slot=slot, evidence=evidence,
                                texture=t, image=im, payload_sha256=sha, ndb=ndb,
                                downscaled=downscale, match=match, promoted=promoted,
                                manual=bool(manual and manual.get('manual')))

    # ---- roughness derived from the occlusion map (cloth)
    # The engine binds the very same ``-ao.tga`` to g_tNdFetchRoughness01Map and
    # g_tNdFetchAo01Map on objects/characters/ellie/shirt-skein (both slots,
    # same ndb), so for a material that ships AO but no roughness slot the R
    # channel is the roughness the shader reads. Flagged as derived, never
    # presented as a standalone authored map.
    if MM.ROUGHNESS not in chosen and MM.AO in chosen:
        ao_src = chosen[MM.AO]
        ao_name = (ao_src.get('ndb') or '').lower()
        if ao_name.endswith('-ao.tga') or '-shadow-ao' in ao_name or '/ao-' in ao_name:
            chosen[MM.ROUGHNESS] = dict(
                ao_src, role=MM.ROUGHNESS, channel='r', derived_from=MM.AO,
                evidence='no roughness slot in this material; the engine binds '
                         'the same -ao.tga to g_tNdFetchRoughness01Map and '
                         'g_tNdFetchAo01Map (proven on ellie-shirt-skein)')

    # ---- normal orientation proof (per mesh, before packing)
    normal = chosen.get(MM.NORMAL)
    if normal is not None:
        try:
            pos, uv, idx = ctx['mesh_arrays']()
            orient, margin = normal_orientation(pos, uv, idx, normal['image'])
            normal_meta = dict(convention=orient, margin=margin,
                               proven=bool(margin is not None and margin >= 0.05))
            if margin is not None and margin < 0.05:
                # Dense meshes carry no per-triangle slope signal at pore scale,
                # so the geometric test cannot decide. Say so instead of
                # pretending the stored convention was proved.
                normal_meta['note'] = ('inconclusive on this mesh; stored (glTF/OpenGL) '
                                       'kept after a Blender A/B render check')
            if orient == 'flip':
                import numpy as np
                rgb = normal['image'].convert('RGB')
                arr = np.asarray(rgb).copy()
                arr[:, :, 1] = 255 - arr[:, :, 1]
                normal['image'] = Image.fromarray(arr, 'RGB')
        except Exception as ex:
            normal_meta = dict(convention='stored', margin=None, proven=False,
                               note=f'orientation test unavailable: {type(ex).__name__}')

    mat_name = _material_name(subs, mesh_name)
    shader = _shader_name(mat_name)
    # 2026-10-27: the game's own material parameters. The "unknown hashes" turned
    # out to be page-relative pointers to the parameter name strings; resolved
    # through the PAK fixups they give real names and values (g_baseColorTint01
    # [0.922, 0.882, 0.882], g_specular03 0.7, ...). Exported as data, wired in
    # Blender only where the meaning is unambiguous.
    material_params = []
    params_read_error = None
    try:
        if subs:
            import material_params as MP
            material_params = MP.params_for_binding(cat, subs[0])
    except Exception as ex:
        # an unreadable parameter block is not the same as "no parameters":
        # recording the difference keeps the manifest honest about provenance
        material_params = []
        params_read_error = "%s: %s" % (type(ex).__name__, ex)
    # 2026-11-01 (audit, Joel Guitar lineup): the folder name is part of every
    # PNG path. With a 70-char stem the longest game material names produced
    # ~265-char absolute paths on a normal install, past the Windows MAX_PATH
    # limit that Blender's Python still enforces: the exporter (long-path aware)
    # wrote the PNGs, the .blend builder could not stat them and every such
    # material rendered white. 48 + hash keeps the worst case ≈240 chars.
    folder = Path(output_root) / 'Textures' / safe_name(mat_name, stem_cap=48)
    # ---- blended layers: exported as PNG beside the GLB, never as PBR.
    # Each layer is also hard-linked into the material folder under its fetch
    # slot name, so "same textures in the same slots" is checkable by eye and
    # costs no extra disk.
    layer_records, layer_images = _export_layers(cat, layers, output_root, ctx, cap,
                                                 slot_dir=folder)
    # Gore-decal shaders (bloater-gore-cap, stalker-fungus) ship no PBR colour
    # map: their albedo is the layer the game itself names
    # `g_tNdFetchBaseGoreDecalBaseColorMap`. The Blender builder already reads it
    # that way; the glTF path did not, so those meshes came out pure white.
    gore_layer = gore_base_layer(layer_records)
    mat = {
        'name': mat_name,
        'doubleSided': True,
        'pbrMetallicRoughness': {'metallicFactor': 1.0, 'roughnessFactor': 1.0},
    }

    def record(role, tex_index, im, source, extra=None):
        rec = dict(role=role, channel=source['channel'], slot=source['slot'],
                   evidence=source['evidence'], texture_id=source['texture']['id'],
                   key=source['texture']['key'], width=im.width, height=im.height,
                   format=source['texture']['format'],
                   # The shipped mip0 of the chosen key. `width`/`height` above
                   # are what actually reached the file; native_* is the source.
                   native_width=int(source['texture']['width']),
                   native_height=int(source['texture']['height']),
                   mips=json.loads(source['texture']['data']).get('mips'),
                   source=source['texture']['path'],
                   virtual_path=source['texture']['inner_path'],
                   source_kind=texture_kind(source['texture']),
                   canon=source['ndb'], downscaled=source['downscaled'],
                   matched_by=source.get('match'),
                   manual=source['manual'], payload_sha256=source['payload_sha256'],
                   gltf_texture=tex_index)
        if source.get('derived_from'):
            rec['derived_from'] = source['derived_from']
        if source.get('promoted'):
            rec['promoted'] = source['promoted']
        # Honesty note, not a substitution: a bigger file with the same art name
        # exists, but it is another resource (different key), so it is NOT used.
        try:
            bigger = cat.larger_siblings(source['texture'])
            if bigger:
                rec['larger_sibling'] = bigger[0]
        except Exception:
            pass
        rec.update(extra or {})
        maps.append(rec)
        return rec

    def save_png(im, name):
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / name
        im.save(p, format='PNG')
        return p

    # ---- base colour (+ alpha)
    base = chosen.get(MM.BASE_COLOR)
    alpha = chosen.get(MM.TRANSPARENCY)
    iris = chosen.get(MM.IRIS)
    iris_meta = {}
    base_image = None
    sclera_rec = None
    if base is not None:
        base_image = base['image'].convert('RGB')
        if iris is not None:
            # Keep the untouched sclera beside the composite: Blender rebuilds
            # the eye from sclera + iris + iris normal/height instead of the
            # baked baseColor.
            sclera_rec = record(MM.BASE_COLOR, None, base_image, base,
                                {'applied_as': 'raw sclera (eye rebuild source)'})
            sclera_rec['png'] = str(save_png(base_image, 'sclera.png').relative_to(output_root))
            sclera_rec['role'] = 'Sclera'
            # Eye material: sclera colour + iris colour. The game composites the
            # iris on UV2; a glTF base colour is a single UV0 texture, so the
            # iris is pasted into the sclera's own placeholder disc.
            try:
                base_image, iris_meta = _composite_iris(
                    base_image, iris['image'], layer_images.get(MM.IRIS_HEIGHT))
            except Exception as ex:
                iris_meta = dict(applied=False,
                                 reason=f'composite failed: {type(ex).__name__}')
    elif gore_layer is not None:
        # The game names this layer "base gore decal colour" and ships no PBR
        # colour map for the material, so the layer IS the albedo. Same rule the
        # Blender builder applies; recorded as its own source kind so nobody
        # reads it as an authored base map.
        try:
            base_image = Image.open(Path(output_root) / gore_layer['png']).convert('RGB')
        except Exception:
            base_image = None
        if base_image is not None:
            mat['extras'] = {'tloukit': {'color_source':
                'g_tNdFetchBaseGoreDecalBaseColorMap (gore-decal shader, '
                'no PBR colour map in the game data)'}}
    elif alpha is not None:
        # 2026-11-01 (audit): this placeholder used to be a bare (24, 22, 21)
        # constant with no provenance, unlike every other colour branch. It is
        # a neutral near-black canvas sized to the transparency map so the
        # alpha channel can be embedded (glTF carries opacity in baseColor);
        # the game's real colour lives in g_baseColorNN which is applied
        # separately. Record that in extras instead of looking like data.
        base_image = Image.new('RGB', alpha['image'].size, (24, 22, 21))
        mat['extras'] = {'tloukit': {'color_source':
            'alpha-only placeholder (transparency carrier, not game data)'}}
    if base_image is not None:
        if alpha is not None:
            # glTF carries opacity in the base colour's alpha channel, so a
            # transparency map of a different size has to be resampled. That is
            # a container requirement, not a source resolution: record it
            # instead of letting it look like the game shipped this size.
            a_src = alpha['image'].convert('L')
            alpha_resample = None
            if a_src.size != base_image.size:
                alpha_resample = dict(
                    native=[a_src.width, a_src.height], packed=[base_image.width, base_image.height],
                    filter='LANCZOS',
                    direction='upscale' if a_src.width * a_src.height < base_image.width * base_image.height
                    else 'downscale')
            a = _fit(a_src, base_image.size)
            rgba = base_image.convert('RGBA')
            rgba.putalpha(a)
            base_image = rgba
        tex = writer.embed(f'baseColor:{mat_name}', base_image)
        mat['pbrMetallicRoughness']['baseColorTexture'] = {'index': tex}
        if base is not None:
            rec = record(MM.BASE_COLOR, tex, base_image, base)
            rec['png'] = str(save_png(base_image, 'baseColor.png').relative_to(output_root))
        elif gore_layer is not None:
            maps.append(dict(
                role=MM.BASE_COLOR, channel='rgb', slot=gore_layer.get('slot'),
                evidence='gore-decal shader: the game names this layer '
                         '"base gore decal colour" and ships no PBR colour map',
                width=base_image.width, height=base_image.height, format='PNG',
                gltf_texture=tex, source=gore_layer.get('png'),
                source_kind='layer', canon=gore_layer.get('canon'),
                manual=False, downscaled=False,
                png=str(save_png(base_image, 'baseColor.png').relative_to(output_root))))
        if alpha is not None:
            rec = record(MM.TRANSPARENCY, tex, base_image, alpha,
                         {'applied_as': 'baseColor alpha channel',
                          'alpha_resample': alpha_resample})
            rec['png'] = str(save_png(alpha['image'].convert('L'), 'alpha.png').relative_to(output_root))
            # Lashes/hair strands are alpha-tested; a tear film is a blend.
            blend = any(k in mat_name.lower() for k in ('tear', 'glass', 'window'))
            mat['alphaMode'] = 'BLEND' if blend else 'MASK'
            if mat['alphaMode'] == 'MASK':
                mat['alphaCutoff'] = 0.5
    if 'baseColorTexture' not in mat['pbrMetallicRoughness']:
        # 2026-10-27 (user request: no invented values): a material that IS
        # bound but ships no colour map gets an untinted white base and an
        # explicit note, instead of the old arbitrary preview grey. Meshes with
        # no binding at all keep the neutral grey so "unknown" stays visible.
        override = _override_for(mat_name) if subs else None
        if override and override.get('baseColor'):
            rgb = [float(c) for c in override['baseColor'][:3]]
            mat['pbrMetallicRoughness']['baseColorFactor'] = rgb + [1.0]
            mat['extras'] = {'tloukit': {
                'color_source': 'material_overrides.json: ' + str(override.get('source') or 'no source given')}}
        elif subs:
            # 2026-10-28 (owner request: "цвета без данных — добей"): materials
            # like `ellie/eyelashes:default` ship no colour map, but the game does
            # store their colour as `g_baseColorNN` (eyelashes: 0.325, 0.220,
            # 0.145). That is data, not a guess, so it beats a white default.
            game_rgb = _game_base_color(material_params)
            if game_rgb is not None:
                rgb, param_name = game_rgb
                mat['pbrMetallicRoughness']['baseColorFactor'] = list(rgb) + [1.0]
                mat['extras'] = {'tloukit': {
                    'color_source': f'{param_name} (game material constant; '
                                    'this material ships no colour map)'}}
            else:
                mat['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 1.0, 1.0, 1.0]
                mat['extras'] = {'tloukit': {'color_source': 'none in game data; '
                                                           'white = no tint applied'}}
        else:
            mat['pbrMetallicRoughness']['baseColorFactor'] = list(DEFAULT_PREVIEW_RGB) + [1.0]

    # ---- metallic-roughness (glTF: G=roughness, B=metalness)
    rough_source_note = None
    rough = chosen.get(MM.ROUGHNESS)
    metal = chosen.get(MM.METALNESS)
    if rough is not None or metal is not None:
        ref = rough or metal
        size = ref['image'].size
        if rough is not None and metal is not None:
            size = (max(rough['image'].width, metal['image'].width),
                    max(rough['image'].height, metal['image'].height))
        g_ch = _fit(_channel_image(rough['image'], rough['channel']), size) if rough else _solid(size, 255)
        b_ch = _fit(_channel_image(metal['image'], metal['channel']), size) if metal else _solid(size, 0)
        mr = Image.merge('RGB', (_solid(size, 255), g_ch, b_ch))
        tex = writer.embed(f'metallicRoughness:{mat_name}', mr)
        mat['pbrMetallicRoughness']['metallicRoughnessTexture'] = {'index': tex}
        if rough is not None:
            record(MM.ROUGHNESS, tex, mr, rough,
                   {'png': str(save_png(g_ch, 'roughness.png').relative_to(output_root))})
        if metal is not None:
            record(MM.METALNESS, tex, mr, metal,
                   {'png': str(save_png(b_ch, 'metalness.png').relative_to(output_root))})
        save_png(mr, 'metallicRoughness.png')
    else:
        # glTF defaults metallicFactor to 1.0 (fully metal). Without a map that
        # turns skin and cloth into chrome, so pin a dielectric response.
        mat['pbrMetallicRoughness']['metallicFactor'] = 0.0
        # 2026-10-28: the game stores the roughness constant it uses for a group
        # that has no roughness map in `g_roughnessNN`. Measured over 2976
        # actor97 PAKs (6320 material groups): a roughness map and a same-group
        # `g_roughnessNN` coexist in 11 cases out of 512 mapped groups, so the
        # scalar is the value the shader reads when the map is absent. Using it
        # beats an invented 0.6 — and it is labelled as the game's own number.
        rough_const = _game_roughness_constant(material_params, chosen)
        if rough_const is not None:
            value, param_name = rough_const
            mat['pbrMetallicRoughness']['roughnessFactor'] = value
            rough_source_note = (f'{param_name} (game material constant; '
                                 'this group ships no roughness map)')
        else:
            mat['pbrMetallicRoughness']['roughnessFactor'] = 0.6

    # ---- occlusion (glTF: R)
    ao = chosen.get(MM.AO)
    if ao is not None:
        r_ch = _channel_image(ao['image'], ao['channel'])
        occ = Image.merge('RGB', (r_ch, _solid(r_ch.size, 255), _solid(r_ch.size, 255)))
        tex = writer.embed(f'occlusion:{mat_name}', occ)
        mat['occlusionTexture'] = {'index': tex, 'strength': 1.0}
        record(MM.AO, tex, occ, ao,
               {'png': str(save_png(r_ch, 'occlusion.png').relative_to(output_root))})

    # ---- normal (glTF: +Y / OpenGL, PNG RGB)
    if normal is not None:
        im = normal['image'].convert('RGB')
        tex = writer.embed(f'normal:{mat_name}', im)
        mat['normalTexture'] = {'index': tex}
        rec = record(MM.NORMAL, tex, im, normal, dict(normal_meta))
        rec['png'] = str(save_png(im, 'normal.png').relative_to(output_root))

    # ---- emissive (no such slot exists in shipped data; handled if present)
    emissive = chosen.get(MM.EMISSIVE)
    if emissive is not None:
        im = emissive['image'].convert('RGB')
        tex = writer.embed(f'emissive:{mat_name}', im)
        mat['emissiveTexture'] = {'index': tex}
        mat['emissiveFactor'] = [1.0, 1.0, 1.0]
        record(MM.EMISSIVE, tex, im, emissive)

    iris = chosen.get(MM.IRIS)
    if iris is not None:
        # The iris relief lives in iris-normal.tga, which the game samples on
        # UV2 inside the iris disc only. glTF has a single normal map, so the
        # disc is pasted into a *neutral* (128,128,255) normal: outside the
        # disc nothing is perturbed, inside it the game's own normals apply.
        iris_normal_rec = None
        try:
            iris_normal_rec = _bake_iris_normal(cat, output_root, base_image.size,
                                                iris_meta, cap, writer, mat,
                                                save_png, record, layers)
        except Exception as ex:
            iris_normal_rec = dict(applied=False, reason=f'{type(ex).__name__}')
        im = iris['image'].convert('RGB')
        rec = record(MM.IRIS, None, im, iris,
                     {'applied_as': ('composited into baseColor' if iris_meta.get('applied')
                                     else 'exported PNG only; the game composites iris on UV2')})
        rec['png'] = str(save_png(im, 'iris.png').relative_to(output_root))

    status = 'textured' if any(m['role'] != MM.IRIS for m in maps) else 'unresolved'
    if status == 'unresolved' and not unresolved:
        if layers:
            unresolved.append(dict(reason='only blended layer maps are bound '
                                          '(blood/burn/fabric); the game ships no colour, '
                                          'normal or roughness for this material and tints '
                                          'it by shader constant'))
        else:
            unresolved.append(dict(reason='no texture-producing role resolved'))
    if not subs:
        unresolved.append(dict(reason='no material binding for this submesh in the selected PAKs'))

    # 2026-10-30 (review): the provisional extras above may carry a
    # `color_source` provenance for baseColorFactor; keep it in the final
    # document instead of silently dropping it.
    _prev_tloukit = (mat.get('extras') or {}).get('tloukit') or {}
    _final_tloukit = {
        'status': status,
        'game_material': mat_name,
        'shader': shader,
        'alpha_mode': mat.get('alphaMode', 'OPAQUE'),
        'normal': normal_meta,
        'iris': (dict(iris_meta, normal_bake=iris_normal_rec)
                 if iris_meta else iris_meta),
        'maps': maps,
        'layers': layer_records,
        'params': material_params,
        **({'params_read_error': params_read_error}
           if params_read_error else {}),
        'roughness_source': rough_source_note,
        'unresolved': unresolved,
        'conflicts': conflicts,
        'texture_policy': f'max<={cap}' if cap else 'maximum available',
    }
    if _prev_tloukit.get('color_source'):
        _final_tloukit['color_source'] = _prev_tloukit['color_source']
    mat['extras'] = {
        'tloukit': _final_tloukit,
        # Kept for the Texture Browser / .blend reader (schema tloukit-materials/1).
        'tloukit_assignments': maps,
    }
    # ---- slot document (WolvenKit-style: the material as data, not just images)
    try:
        slots = []
        for m in maps:
            slots.append({'slot': m.get('slot'), 'role': m.get('role'),
                          'file': m.get('slot_png') or m.get('png'),
                          'width': m.get('width'), 'height': m.get('height'),
                          'source': m.get('canon') or m.get('ndb')})
        for L in layer_records:
            slots.append({'slot': L.get('slot'), 'role': L.get('role'),
                          'file': L.get('slot_png') or L.get('png'),
                          'width': L.get('width'), 'height': L.get('height'),
                          'source': L.get('canon')})
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'slots.json').write_text(json.dumps({
            'schema': 'tloukit-material-slots/1',
            'material': mat_name,
            'shader': shader,
            'note': 'one entry per fetch slot the game binds; "file" is the PNG in '
                    'this folder, named after the slot. Scalar shader parameters are '
                    'not decoded yet and are not listed here.',
            'slots': slots,
            'params': material_params,
        }, ensure_ascii=False, indent=1), encoding='utf-8')
    except OSError:
        pass

    if status == 'unresolved':
        mat['name'] = f'{mesh_name} [unresolved]'
    rec = dict(submesh=mesh_name, material=mat_name, status=status, maps=maps,
               layers=layer_records, params=material_params,
               iris=(dict(iris_meta, normal_bake=iris_normal_rec) if iris_meta else iris_meta),
               unresolved=unresolved, conflicts=conflicts)
    return mat, rec


# ---------------------------------------------------------------- entry point

def _strip_previous_textures(g, materials, base_images, base_textures):
    """Drop images/textures inherited from the input GLB (defensive net).

    A fresh converter GLB has none. Since the 2026-11-01 guard in augment_glb
    this cannot be reached with our own augmented files (they are refused
    before any work starts): the JSON side is cleaned here so a foreign GLB
    that happens to carry images cannot leak orphaned entries into the
    manifest. The old binary payload cannot be removed without rebuilding the
    geometry prefix, which is exactly why re-augmentation is refused upstream.
    """
    if not base_images and not base_textures:
        return
    for mat in materials:
        pbr = mat.get('pbrMetallicRoughness') or {}
        for holder in (pbr, mat):
            for key in ('baseColorTexture', 'metallicRoughnessTexture',
                        'occlusionTexture', 'normalTexture', 'emissiveTexture'):
                ref = holder.get(key)
                if isinstance(ref, dict) and isinstance(ref.get('index'), int):
                    ref['index'] -= base_textures
    if base_images:
        del g['images'][:base_images]
        for tex in (g.get('textures') or [])[base_textures:]:
            if isinstance(tex.get('source'), int):
                tex['source'] -= base_images
    if base_textures:
        del g['textures'][:base_textures]


def _scene_manifest(applied, output_root=None):
    """Per-mesh map inventory for the Blender material builder.

    ``base`` is the folder every ``png`` path is relative to (the GLB folder).
    Without it the Blender builder resolved the paths against the wrong root and
    the scene ended up with zero images.
    """
    out = []
    for rec in applied:
        roles = {m['role'] for m in rec.get('maps', [])}
        maps = {}
        for m in rec.get('maps', []):
            if m.get('png'):
                maps[m['role']] = m['png']
        out.append({
            'mesh': rec.get('submesh'),
            'material': rec.get('material'),
            'status': rec.get('status'),
            'alpha': 'Transparency' in roles,
            'maps': maps,
            'layers': [{'role': L.get('role'), 'png': L.get('png'), 'slot': L.get('slot')}
                       for L in (rec.get('layers') or []) if L.get('png')],
            'params': rec.get('params') or [],
            'eye': rec.get('iris') or None,
        })
    return {'schema': 'tloukit-scene-materials/1',
            'base': str(output_root) if output_root else '',
            'meshes': out}


def _apply_material_overrides(catalog, bindings, overrides, unresolved=None):
    """Replace exact game materials with a look alias's ordered skin list.

    The alias table addresses a source PAK, not an arbitrary material name. Keep
    that source constraint here: two PAKs may legally reuse the same default
    material while only one of them belongs to the skin descriptor.

    2026-10-29 (real data): a record is applied **per material**, not per file.
    `ellie-seattle-yellow` names `seattle-jacket-yellow:default` for three PAKs,
    but `ellie-seattle-hoodie-nocloth.pak` does not contain that material at all
    (it only has `seattle-jacket:default`); the same name in another PAK of the
    same skin has a different slot layout (37 rows, different fetch slots), so it
    cannot be borrowed. Failing the whole file there cost every texture on that
    GLB, so a record that cannot be resolved now leaves the default material in
    place and is appended to ``unresolved`` for the caller to report. Nothing is
    replaced silently: the caller puts each entry into the export warnings.
    """
    result = list(bindings)
    unresolved = unresolved if unresolved is not None else []
    sources = {b.get('source') for b in result}
    for override in overrides or ():
        get = override.get if isinstance(override, dict) else lambda k, d=None: getattr(override, k, d)
        sid = get('source_id')
        if sid not in sources:
            continue
        defaults = tuple(get('defaults', ()) or ())
        skins = tuple(get('skins', ()) or ())
        provenance = str(get('source', '') or '')
        if len(defaults) != len(skins) or not defaults:
            raise ValueError('Invalid ordered material override for ' + str(sid))
        found = catalog.named_materials(sid, skins)
        for default, skin in zip(defaults, skins):
            originals = [b for b in result if b.get('source') == sid
                         and str(b.get('material', '')).split(',', 1)[0] == default]
            if not originals:
                unresolved.append({'default': default, 'skin': skin, 'source': provenance,
                                   'reason': 'default material is not used by its source PAK'})
                continue
            skin_rows = found.get(skin)
            if not skin_rows:
                unresolved.append({'default': default, 'skin': skin, 'source': provenance,
                                   'reason': 'skin material is absent from its source PAK'})
                continue
            contexts = []
            seen = set()
            for row in originals:
                data = json.loads(row['data'])
                context = {k: data[k] for k in
                           ('submesh', 'submeshes', 'source_path', 'index', 'lod', 'lods')
                           if k in data}
                marker = json.dumps(context, sort_keys=True)
                if marker not in seen:
                    seen.add(marker)
                    contexts.append(context)
            result = [b for b in result if b not in originals]
            for skin_row in skin_rows:
                for context in contexts:
                    row = dict(skin_row)
                    data = json.loads(skin_row['data'])
                    data.update(context)
                    data['material_override'] = {
                        'default': default, 'skin': skin, 'source': provenance,
                    }
                    row['data'] = json.dumps(data, ensure_ascii=False)
                    result.append(row)
    return result


def augment_glb(source, dest, catalog, asset_id, output_root, cancel=None, tex_cap=None,
                material_overrides=None):
    r = GlbReader(source)
    g = copy.deepcopy(r.g)
    # 2026-11-01 (audit): re-applying materials to an already-augmented GLB kept
    # the old PNG payload as dead bytes in the BIN chunk (the strip below can
    # only clean the JSON, the geometry prefix of the binary must stay), so the
    # file grew by the full texture size on every pass. No current caller
    # legitimately re-augments: every entry point starts from fresh converter
    # geometry. Refuse such input loudly instead of growing the file silently.
    if any(isinstance(m.get('extras'), dict) and 'tloukit' in m['extras']
           for m in (g.get('materials') or [])):
        raise ValueError(
            'GLB is already material-augmented (tloukit extras present): ' + str(source)
            + '. Re-applying materials would keep the previous texture payload in '
              'the binary and grow the file; export fresh geometry instead.')
    data = bytearray(r.bin)
    base_images = len(g.get('images') or [])
    base_textures = len(g.get('textures') or [])
    asset_ids = [asset_id] if isinstance(asset_id, str) else list(asset_id or [])
    bindings = []
    for aid in asset_ids:
        bindings.extend(catalog.bindings(aid))
    override_unresolved = []
    bindings = _apply_material_overrides(catalog, bindings, material_overrides,
                                        unresolved=override_unresolved)
    writer = _GlbWriter(g, data)
    applied = []
    unresolved = []
    materials = []
    # Shared across meshes: layer PNGs are deduplicated by canonical art path,
    # so a texture bound by ten materials is decoded and written once.
    shared = {}
    for mesh_i, mesh in enumerate(g.get('meshes', [])):
        if cancel and cancel():
            raise InterruptedError('Material export cancelled')
        subs = _submesh_bindings(bindings, mesh['name'])
        ctx = {'shared': shared}
        if any(MM.slot_plan(b['slot']) and MM.NORMAL in [p[0] for p in MM.slot_plan(b['slot'])]
               for b in subs):
            ctx['mesh_arrays'] = (lambda i=mesh_i: _mesh_arrays(g, r, i))
        mat, rec = build_material(catalog, mesh['name'], subs, writer, output_root,
                                  tex_cap, ctx)
        idx = len(materials)
        materials.append(mat)
        for prim in mesh['primitives']:
            if 'TEXCOORD_0' not in prim['attributes'] and rec['status'] == 'textured':
                raise ValueError('Cannot assign textures without UV0: ' + mesh['name'])
            prim['material'] = idx
        applied.append(rec)
        unresolved.extend(dict(submesh=mesh['name'], **u) for u in rec['unresolved'])
    # Replace the neutral preview materials instead of appending beside them.
    g['materials'] = materials
    _strip_previous_textures(g, materials, base_images, base_textures)
    for key in ('nodes', 'skins', 'accessors', 'scenes'):
        if g.get(key) != r.g.get(key):
            raise ValueError('Geometry/rig mutation: ' + key)
    assert g['bufferViews'][:len(r.g['bufferViews'])] == r.g['bufferViews']
    assert bytes(data[:len(r.bin)]) == r.bin
    for before, after in zip(r.g.get('meshes', []), g.get('meshes', [])):
        assert ([{k: v for k, v in p.items() if k != 'material'} for p in before['primitives']]
                == [{k: v for k, v in p.items() if k != 'material'} for p in after['primitives']])
    write_glb(dest, g, data)
    # 2026-10-27: a scene manifest beside the GLB. The Blender builder needs the
    # PNG paths and roles (including the eye disc geometry and the layer masks),
    # which the glTF material itself cannot carry.
    try:
        Path(dest).with_suffix('.materials.json').write_text(
            json.dumps(_scene_manifest(applied, output_root), ensure_ascii=False, indent=1),
            encoding='utf-8')
    except OSError:
        pass
    check = GlbReader(dest)
    if check.bin[:len(r.bin)] != r.bin:
        raise ValueError('Output BIN prefix changed')
    return dict(file=str(Path(dest).relative_to(output_root)), assigned=applied,
                unresolved=unresolved, geometry_preserved=True,
                original_bin_sha256=hashlib.sha256(r.bin).hexdigest(),
                validation=validate_file(dest), images=len(g.get('images', [])),
                materials=len(materials),
                skin_overrides_unresolved=override_unresolved,
                textured=sum(1 for m in applied if m['status'] == 'textured'))


def export_asset(db_path, asset_id, output_root, lod_policy='all', progress=None, cancel=None, log=None):
    import glb_export as GX
    from skeleton_candidates import find_skeleton_candidates
    root = Path(output_root)
    root.mkdir(parents=True, exist_ok=True)
    result = dict(ok=0, errors=[], cancelled=False, files=[], status='Failed')
    with closing(Catalog(db_path)) as c:
        s = c.db.execute('SELECT * FROM sources WHERE id=?', (asset_id,)).fetchone()
        if not s:
            raise ValueError('Indexed asset not found')
        if fingerprint(s['path']) != s['fingerprint']:
            raise ValueError('Asset changed; reindex first')
        name = Path(s['inner_path'] or s['path']).name
        import uuid
        dest = root / (safe_name(name) + '--' + asset_id[:10] + '--' + uuid.uuid4().hex[:8])
        dest.mkdir(parents=True, exist_ok=True)
        job = Path(tempfile.mkdtemp(prefix='export-', dir=dest))
        try:
            stage = job / 'stage'
            stage.mkdir()
            if s['kind'] == 'archive':
                with closing(Archive(s['path'])) as a:
                    names = a.names()
                    wanted = [s['inner_path']] + find_skeleton_candidates(s['inner_path'], names)
                    for inner in wanted:
                        r = a.entry(inner)
                        with (stage / Path(inner.replace('\\', '/')).name).open('wb') as f:
                            for off in range(0, r.size, 1024 * 1024):
                                if cancel and cancel():
                                    raise InterruptedError('Cancelled during staging')
                                f.write(r.read(off, min(1024 * 1024, r.size - off)))
            else:
                path = Path(s['path'])
                shutil.copy2(path, stage / name)
                siblings = {p.name: p for p in path.parent.glob('*.pak')}
                candidates = {}
                for other in c.db.execute('SELECT path FROM sources WHERE kind="pak" AND status="Success"'):
                    p = Path(other[0])
                    candidates.setdefault(p.name, []).append(p)
                for hit in find_skeleton_candidates(name, set(siblings) | set(candidates)):
                    if hit in siblings:
                        chosen = siblings[hit]
                    else:
                        options = candidates[hit]
                        if len({hashlib.sha256(p.read_bytes()).hexdigest() for p in options}) != 1:
                            raise ValueError('Ambiguous cross-folder skeleton: ' + hit
                                             + '. Place the exact skeleton beside the model PAK.')
                        chosen = options[0]
                    shutil.copy2(chosen, stage / hit)
            exp = GX.export_paks_to_glb(stage, job / 'geometry', selected_pak_names=[name],
                                        lod_policy=lod_policy, build_assemblies='off',
                                        progress=progress, cancel=cancel)
            result['errors'].extend(x['reason'] for x in exp['skipped'])
            for glb in exp['glbs']:
                if cancel and cancel():
                    raise InterruptedError('Cancelled')
                rec = augment_glb(job / 'geometry' / glb['file'], dest / glb['file'], c, asset_id, dest, cancel)
                result['files'].append(rec)
                if not rec['validation']['ok']:
                    result['errors'].append('GLB structure failed: ' + glb['file'])
                else:
                    result['ok'] += 1
            result['status'] = 'Failed' if not result['ok'] else 'Partial' if result['errors'] else 'Success'
            result['material_status'] = 'Partially confirmed: unresolved slots remain unassigned'
        except InterruptedError as ex:
            result['cancelled'] = True
            result['status'] = 'Cancelled'
            result['errors'].append(str(ex))
        finally:
            if job.resolve().parent == dest.resolve():
                shutil.rmtree(job)
            result['output'] = str(dest)
            atomic_write_json(dest / 'material_manifest.json', dict(schema='tloukit-materials/1', **result))
    # 2026-11-01 (audit): params views must not outlive the job (Windows locks).
    try:
        import material_params as _MP
        _MP.close_views()
    except Exception:
        pass
    return result


def export_png(db_path, texture_id, output_root, progress=None, cancel=None, log=None):
    with closing(Catalog(db_path)) as c:
        t = c.texture(texture_id)
        im, sha = image_for(t)
    if cancel and cancel():
        return dict(ok=0, status='Cancelled', cancelled=True)
    dest = Path(output_root) / 'Textures' / texture_id[:16]
    dest.mkdir(parents=True, exist_ok=True)
    png = dest / (t['key'][2:] + '.png')
    im.save(png)
    atomic_write_json(dest / 'provenance.json',
                      dict(texture=t, payload_sha256=sha,
                           png_sha256=hashlib.sha256(png.read_bytes()).hexdigest(),
                           dimensions=im.size, mode=im.mode))
    return dict(ok=1, status='Success', output=str(dest), png=str(png))
