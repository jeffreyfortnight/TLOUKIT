"""Textures inside a TLOU2 pak: record fields and payload layout.

A `VRAM_DESC` item is 16 bytes of item header, then the record. Fields that
matter here, as offsets from the item start:

    +56  u32  payload offset, relative to the end of the page table
    +64  u32  payload size in bytes
    +68  u32  texture dictionary id
    +72  u64  key (the same GUID that ends the name)
    +88  u32  DXGI format (0x47 BC1, 0x4D BC3, 0x50 BC4, 0x53 BC5, 0x62 BC7)
    +96  u32  mip count
    +100 u32  width
    +104 u32  height
    +128      the texture path, inline (`[BUILD_INTERMEDIATE]common/...`)

`+56` is not a fixup pointer: it is a plain 32-bit offset from `pages_end`, the
end of the last page. That is why the fixup table has no entry for it, and why
the payload can be moved by editing the record and the header's tail size
without touching a single pointer.

Layout of one payload, measured on the game's own data:

    row_bytes = max(width / 4 * block_bytes, 256)   a stored row is >= 256 B
    mip_bytes = max(512, ceil(height / 4) * row_bytes)

Mips follow each other in order, mip 0 first, and the record's size field is
their sum. Rows are `row_bytes / block_bytes * 4` pixels apart, so a 64x64 BC1
texture (128 B of pixels per row) is stored with a 128 px stride and the right
half of every row is zero.

Verified: the size formula reproduces the size field of 541 of 541 records with
a known format across 7 paks (vanilla and rebuilt, body, arms, shirt), and
decoding mip 1..3 with those strides gives images that correlate 0.98 / 0.81 /
0.65 with a downscale of mip 0.
"""
import struct

import numpy as np

import bc_codec

BLOCK_BYTES = {0x47: 8, 0x48: 8, 0x4D: 16, 0x4E: 16, 0x50: 8, 0x53: 16,
               0x62: 16, 0x63: 16}
FORMAT_NAMES = {0x47: 'BC1', 0x48: 'BC1', 0x4D: 'BC3', 0x4E: 'BC3',
                0x50: 'BC4', 0x53: 'BC5', 0x62: 'BC7', 0x63: 'BC7'}
MIN_ROW_BYTES = 256
MIN_MIP_BYTES = 512

# record field offsets from the item start
F_OFFSET = 56
F_SIZE = 64
F_KEY = 72
F_FORMAT = 88
F_MIPS = 96
F_WIDTH = 100
F_HEIGHT = 104
F_NAME = 128


class TextureError(ValueError):
    pass


# --------------------------------------------------------------- layout maths
def row_bytes(width, block_bytes):
    return max(width // 4 * block_bytes, MIN_ROW_BYTES)


def stride_px(width, block_bytes):
    """Distance between stored rows in pixels."""
    return row_bytes(width, block_bytes) // block_bytes * 4


def mip_size(width, height, block_bytes):
    return max(MIN_MIP_BYTES, ((height + 3) // 4) * row_bytes(width, block_bytes))


def mip_chain(width, height, mips, block_bytes):
    """[(offset, width, height, stride, bytes)] for the whole chain."""
    out = []
    off = 0
    w, h = width, height
    for _ in range(mips):
        size = mip_size(w, h, block_bytes)
        out.append((off, w, h, stride_px(w, block_bytes), size))
        off += size
        w = max(1, w // 2)
        h = max(1, h // 2)
    return out


def payload_size(width, height, mips, block_bytes):
    return sum(m[4] for m in mip_chain(width, height, mips, block_bytes))


def mip_count_for(width, height, max_mips=16):
    """Mips until both sides reach 1, capped."""
    n = 1
    w, h = width, height
    while (w > 1 or h > 1) and n < max_mips:
        w = max(1, w // 2)
        h = max(1, h // 2)
        n += 1
    return n


# ------------------------------------------------------------------- records
class TextureRecord:
    __slots__ = ('item', 'offset', 'size', 'dict_id', 'key', 'fmt', 'mips',
                 'width', 'height', 'path')

    def __init__(self, item, offset, size, dict_id, key, fmt, mips, width,
                 height, path):
        self.item = item
        self.offset = offset
        self.size = size
        self.dict_id = dict_id
        self.key = key
        self.fmt = fmt
        self.mips = mips
        self.width = width
        self.height = height
        self.path = path

    @property
    def format_name(self):
        return FORMAT_NAMES.get(self.fmt, '0x%02X' % self.fmt)

    @property
    def block_bytes(self):
        bb = BLOCK_BYTES.get(self.fmt)
        if bb is None:
            raise TextureError('unsupported format 0x%02X in %s' % (self.fmt, self.path))
        return bb

    def expected_size(self):
        return payload_size(self.width, self.height, self.mips, self.block_bytes)

    def __repr__(self):
        return '<%s %dx%d mips %d @%d+%d %s>' % (
            self.format_name, self.width, self.height, self.mips,
            self.offset, self.size, self.path.rsplit('/', 1)[-1])


def pak_pages(data):
    (magic, hdr_size, login_idx, login_off, page_ct, page_table,
     num_fix, fix_off) = struct.unpack_from('<8I', data, 0)
    if magic != 2681:
        raise TextureError('not a TLOU2 pak (magic %d)' % magic)
    return [struct.unpack_from('<3I', data, page_table + 12 * i) for i in range(page_ct)]


def payload_base(data):
    """Offset of the texture payload area: the end of the last page."""
    return max(a + b for a, b, _ in pak_pages(data))


def tail_size(data):
    return struct.unpack_from('<I', data, 32)[0]


def _cstr(data, off):
    end = data.find(b'\0', off)
    if end < 0:
        raise TextureError('unterminated string at 0x%X' % off)
    return data[off:end].decode('utf-8', 'replace')


def read_records(data):
    """Every VRAM_DESC item in the pak, in page order."""
    out = []
    for start, size, _flag in pak_pages(data):
        count = struct.unpack_from('<H', data, start + 18)[0]
        for i in range(count):
            _name_ptr, item_off, _ = struct.unpack_from('<QII', data, start + 20 + 16 * i)
            item = start + item_off
            type_ptr = struct.unpack_from('<Q', data, item + 8)[0]
            if _cstr(data, start + type_ptr) != 'VRAM_DESC':
                continue
            offset, _unk, psize, dict_id = struct.unpack_from(
                '<4I', data, item + F_OFFSET)
            key = struct.unpack_from('<Q', data, item + F_KEY)[0]
            fmt = struct.unpack_from('<I', data, item + F_FORMAT)[0]
            mips, width, height = struct.unpack_from('<3I', data, item + F_MIPS)
            out.append(TextureRecord(item, offset, psize, dict_id, key, fmt,
                                     mips, width, height, _cstr(data, item + F_NAME)))
    return out


# --------------------------------------------------------------- decode/encode
def _rows(blob, offset, width, height, stride, block_bytes):
    """Rows of a mip as a (blockrows, blocks_per_row) view of the blob."""
    bw = max(1, width // 4)
    bs = stride // 4
    rows = max(1, (height + 3) // 4)
    need = offset + (rows - 1) * bs * block_bytes + bw * block_bytes
    if need > len(blob):
        raise TextureError('mip needs %d B, payload has %d' % (need, len(blob)))
    src = np.frombuffer(blob, dtype=np.uint8, count=need).reshape(-1, block_bytes)
    idx = (np.arange(rows)[:, None] * bs + np.arange(bw)[None, :]).ravel()
    return src[idx].tobytes()


def _decode_mip(blob, offset, width, height, stride, fmt):
    """Decode one mip. Sides below 4 px still occupy a whole block, so the
    decode runs at the padded size and is cropped afterwards."""
    bb = BLOCK_BYTES[fmt]
    pw, ph = max(4, width), max(4, height)
    data = _rows(blob, offset, pw, ph, stride, bb)
    if fmt in (0x47, 0x48):
        image = bc_codec.decode_bc1(data, pw, ph)
    elif fmt in (0x4D, 0x4E):
        image = bc_codec.decode_bc3(data, pw, ph)
    elif fmt == 0x50:
        alpha = bc_codec.decode_bc4(data, pw, ph)
        image = np.dstack([alpha, alpha, alpha, np.full_like(alpha, 255)])
    elif fmt == 0x53:
        x, y = bc_codec.decode_bc5(data, pw, ph)
        image = np.dstack([x, y, np.zeros_like(x), np.full_like(x, 255)])
    elif fmt in (0x62, 0x63):
        # BC7 has no numpy decoder here; the texture browser's library does it
        import texture2ddecoder as td
        bgra = np.frombuffer(td.decode_bc7(data, pw, ph),
                             dtype=np.uint8).reshape(ph, pw, 4)
        image = bgra[:, :, [2, 1, 0, 3]]
    else:
        raise TextureError('no decoder for format 0x%02X' % fmt)
    return image[:height, :width]


def _encode_mip(image, fmt):
    height, width = image.shape[:2]
    pw, ph = max(4, width), max(4, height)
    if (pw, ph) != (width, height):
        padded = np.zeros((ph, pw, image.shape[2]), dtype=image.dtype)
        padded[:height, :width] = image
        image = padded
    if fmt in (0x47, 0x48):
        return bc_codec.encode_bc1(image)
    if fmt in (0x4D, 0x4E):
        return bc_codec.encode_bc3(image)
    if fmt == 0x50:
        return bc_codec.encode_bc4(image[..., 0])
    if fmt == 0x53:
        return bc_codec.encode_bc5(image[..., 0], image[..., 1])
    if fmt in (0x62, 0x63):
        return bc_codec.encode_bc7(image)
    raise TextureError('no encoder for format 0x%02X' % fmt)


def decode(blob, record):
    """All mips of a payload as [(width, height, RGBA uint8)]."""
    bb = record.block_bytes
    out = []
    for off, w, h, stride, _size in mip_chain(record.width, record.height,
                                              record.mips, bb):
        out.append((w, h, _decode_mip(blob, off, w, h, stride, record.fmt)))
    return out


def encode(images, fmt):
    """[(width, height, RGBA)] -> payload bytes with the game's row padding."""
    bb = BLOCK_BYTES.get(fmt)
    if bb is None:
        raise TextureError('unsupported format 0x%02X' % fmt)
    if not images:
        raise TextureError('no mip levels')
    width, height = images[0][0], images[0][1]
    chain = mip_chain(width, height, len(images), bb)
    out = bytearray(chain[-1][0] + chain[-1][4])
    for (off, w, h, stride, size), (_iw, _ih, image) in zip(chain, images):
        blocks = _encode_mip(image, fmt)
        row = row_bytes(w, bb)
        src = np.frombuffer(blocks, dtype=np.uint8).reshape(-1, bb)
        bw = max(1, w // 4)
        rows = max(1, (h + 3) // 4)
        src = src[:rows * bw].reshape(rows, bw, bb)
        dst = np.zeros((rows, row // bb, bb), dtype=np.uint8)
        dst[:, :bw] = src
        block = dst.tobytes()
        if len(block) < size:      # a mip has a 512-byte floor
            block = block.ljust(size, b'\0')
        out[off:off + size] = block
    return bytes(out)


def read_payload(data, record):
    base = payload_base(data)
    return data[base + record.offset:base + record.offset + record.size]


# -------------------------------------------------------------- payload rebuild
def rebuild_payload(data, replacements):
    """Return the pak with its texture payload area rebuilt.

    `replacements` maps a record's item offset to either the new payload bytes
    or a dict with `payload` plus any of `width`, `height`, `mips`, `fmt` that
    should change with it. Records whose payload is unchanged are copied byte
    for byte. Offsets and sizes are rewritten in place, and the header's tail
    size is updated, so nothing else in the file moves and no pointer or fixup
    changes.
    """
    records = sorted(read_records(data), key=lambda r: r.offset)
    base = payload_base(data)
    tail = tail_size(data)
    if base + tail != len(data):
        raise TextureError('pages_end + tail != file size (%d + %d != %d)'
                           % (base, tail, len(data)))
    for r in records:
        if r.offset + r.size > tail:
            raise TextureError('record outside the payload area: %r' % r)

    out = bytearray(data)
    cursor = 0
    for r in records:
        edit = replacements.get(r.item)
        if edit is None:
            payload = data[base + r.offset:base + r.offset + r.size]
        elif isinstance(edit, dict):
            payload = edit['payload']
            for key, field in (('width', F_WIDTH), ('height', F_HEIGHT),
                               ('mips', F_MIPS), ('fmt', F_FORMAT)):
                if key in edit:
                    struct.pack_into('<I', out, r.item + field, int(edit[key]))
        else:
            payload = edit
        new_off = cursor
        cursor += len(payload)
        if new_off != r.offset or len(payload) != r.size:
            struct.pack_into('<I', out, r.item + F_OFFSET, new_off)
            struct.pack_into('<I', out, r.item + F_SIZE, len(payload))
        out[base + new_off:base + new_off + len(payload)] = payload
    out[base + cursor:] = b''
    struct.pack_into('<I', out, 32, cursor)
    return bytes(out)


def resized_chain(image, width, height, mips):
    """`image` resized to every mip level, top level first."""
    from PIL import Image
    out = []
    w, h = width, height
    for _ in range(mips):
        if (w, h) == (image.shape[1], image.shape[0]):
            level = image
        else:
            level = np.asarray(Image.fromarray(image).resize((max(1, w), max(1, h)),
                                                             Image.BOX))
        out.append((max(1, w), max(1, h), level))
        w = max(1, w // 2)
        h = max(1, h // 2)
    return out


def replace(data, record, image, width=None, height=None, mips=None, fmt=None):
    """Put `image` into `record`'s slot; returns (new pak bytes, new record info).

    The size is kept unless `width`/`height` ask for another one, because a
    different size also changes the mip count and the record's fields. `fmt`
    switches the block format (BC7 has no encoder here, so a constant map is
    written as BC1 instead).
    """
    if image.ndim == 2:
        image = np.dstack([image, image, image, np.full_like(image, 255)])
    elif image.shape[2] == 3:
        image = np.dstack([image, np.full(image.shape[:2], 255, dtype=image.dtype)])
    width = int(width or record.width)
    height = int(height or record.height)
    mips = int(mips or mip_count_for(width, height))
    target = fmt or record.fmt
    chain = resized_chain(image, width, height, mips)
    payload = encode(chain, target)
    edit = dict(payload=payload, width=width, height=height, mips=mips, fmt=target)
    return rebuild_payload(data, {record.item: edit}), dict(
        width=width, height=height, mips=mips, size=len(payload),
        format=FORMAT_NAMES.get(target, '0x%02X' % target),
        was=dict(width=record.width, height=record.height, mips=record.mips,
                 size=record.size))


def find_record(data, needle):
    """The single record whose path contains `needle` (case-insensitive)."""
    hits = [r for r in read_records(data) if needle.lower() in r.path.lower()]
    if not hits:
        raise TextureError('no texture matching %r' % needle)
    if len(hits) > 1:
        exact = [r for r in hits if r.path.lower().endswith(needle.lower())]
        if len(exact) == 1:
            return exact[0]
        raise TextureError('%r matches %d textures: %s' % (
            needle, len(hits), '; '.join(r.path.rsplit('/', 1)[-1] for r in hits[:5])))
    return hits[0]


def read_image(path):
    """PNG/TGA/... -> RGBA uint8, via Pillow."""
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert('RGBA'))


# --------------------------------------------------------------------- rekeying
def key_offsets(data, key):
    """Every byte offset where the 64-bit texture key appears."""
    raw = struct.pack('<Q', key)
    out = []
    at = data.find(raw)
    while at >= 0:
        out.append(at)
        at = data.find(raw, at + 1)
    return out


def derive_key(record, salt=0):
    """A stable 64-bit key for `record` that is not the vanilla one."""
    import hashlib
    digest = hashlib.sha256(('%s|%d' % (record.path, salt)).encode('utf-8')).digest()
    key = struct.unpack('<Q', digest[:8])[0]
    return key or 1


def rekey(data, record, new_key=None, salt=0):
    """Give a texture a fresh 64-bit key in every place that references it.

    The key is the texture's identity: the engine looks it up in the dictionary
    paks (`texturedict3/*`), and a master found there wins over the copy inside
    the actor pak. A key with no master leaves the pak's own copy as the only
    one, which is what makes a replaced texture visible. The references are the
    record's own key field and the material bindings that name it.
    """
    raw_old = struct.pack('<Q', record.key)
    if record.key == 0 or len(set(raw_old)) == 1:
        # the guard fires BEFORE anything reads or scans the file: key_offsets()
        # would match every 8-zero-byte run (headers, padding) and rekey would
        # overwrite them all with the new key
        raise TextureError(
            'refusing to rekey: the old key 0x%016X is degenerate '
            '(all-zero or all-same bytes) — the byte scan would match padding '
            'and corrupt the pak' % record.key)
    records = read_records(data)
    if new_key is None:
        new_key = derive_key(record, salt)
        for _ in range(8):
            if new_key != record.key and not key_offsets(data, new_key):
                break
            salt += 1
            new_key = derive_key(record, salt)
        else:
            raise TextureError('could not derive an unused key')
    if new_key == record.key:
        raise TextureError('the new key equals the old one')
    hits = key_offsets(data, new_key)
    if hits:
        raise TextureError('key 0x%016X already appears at %s'
                           % (new_key, ', '.join('0x%X' % h for h in hits[:4])))
    raw_new = struct.pack('<Q', new_key)
    if len(set(raw_new)) == 1:
        raise TextureError('the derived key is degenerate; refusing to write it')
    sites = key_offsets(data, record.key)
    if record.item + F_KEY not in sites:
        raise TextureError('the record key field is not where it should be')
    out = bytearray(data)
    raw = struct.pack('<Q', new_key)
    for at in sites:
        out[at:at + 8] = raw
    if read_records(bytes(out))[[r.item for r in records].index(record.item)].key != new_key:
        raise TextureError('rekeying did not take')
    return bytes(out), dict(key='0x%016X' % new_key, sites=len(sites),
                            addresses=['0x%X' % s for s in sites])


def replace_and_rekey(data, record, image, width=None, height=None, mips=None,
                      salt=0, fmt=None):
    """Put `image` into the slot and give it a key with no dictionary master."""
    rekeyed, key_info = rekey(data, record, salt=salt)
    fresh = [r for r in read_records(rekeyed) if r.item == record.item][0]
    out, info = replace(rekeyed, fresh, image, width=width, height=height,
                        mips=mips, fmt=fmt)
    info.update(key_info)
    return out, info


# ------------------------------------------------------------- material slots
# The shader slot names the shoe material uses for the maps a replacement needs.
ROLE_SLOTS = {'color': 'g_tNdFetchBaseColor01Map',
              'normal': 'g_tNdFetchNormal01Map',
              'ao': 'g_tNdFetchAo01Map'}

# Not every material uses exactly those names. A jacket exposes BaseColor01Map on
# a "-sim" material but only BaseColor02/03 on a layered "-logo" one, and its
# AO/roughness slot is Pack_RO_AO_01Map. So a role is resolved by preference,
# never by a single hardcoded name.
ROLE_PATTERNS = {
    'color': ('g_tNdFetchBaseColor01Map', 'g_tNdFetchBaseColor02Map',
              'g_tNdFetchBaseColor03Map'),
    'normal': ('g_tNdFetchNormal01Map', 'g_tNdFetchNormal02Map',
               'g_tNdFetchNormal03Map'),
    'ao': ('g_tNdFetchAo01Map', 'g_tNdFetchPack_RO_AO_01Map',
           'g_tNdFetchRoughness01Map', 'g_tNdFetchRoughness02Map'),
}

# A hair card's strand mask is a separate single-channel texture: the base
# colour is BC1 and carries no alpha, so the coverage lives here. `alpha` is a
# role of its own and never a layer: blanking it to "opaque" turns every card
# into a solid quad (2026-11-10, owner's Grace hair).
ALPHA_SLOTS = ('g_tNdFetchTransparency01Map', 'g_tNdFetchTransparency02Map')


def resolve_slot(rows, role):
    """The binding a role should use, or None. Preference order, not one name."""
    have = {}
    for r in rows:
        have.setdefault(r['fetch'], r)
    for name in ROLE_PATTERNS.get(role, ()):
        if name in have:
            return have[name]
    return None




def material_bindings(data, material=None):
    """Texture bindings of the pak's materials, via texture_format.PakView.

    Each entry carries `material`, `slot`, `fetch` (the shader slot name),
    `role` and `key`, plus the address of the key field (`aux + 8`).
    """
    import texture_format as TF

    class _Reader:
        def __init__(self, blob):
            self.blob = blob
            self.size = len(blob)

        def read(self, off, n):
            return self.blob[off:off + n]

    view = TF.PakView(_Reader(data))
    rows = view.bindings()
    if material:
        rows = [r for r in rows if material.lower() in r['material'].lower()]
    return rows


def record_by_key(data, key):
    for r in read_records(data):
        if r.key == key:
            return r
    return None


def apply_slots(data, material, replace=None, neutralise=None, size=None,
                log=None, shared_ok=(), alpha_curve=None):
    """Write a per-slot plan: `replace` maps fetch->image, `neutralise` a list.

    A fetch name is the only unique key of a slot — the slot number repeats
    inside one material — so the plan is expressed in fetch names. A slot whose
    texture is bound by another material is refused instead of silently
    repainting that material — unless every sharing material is named in
    `shared_ok` (the multi-target fan-out: those materials receive the same
    map by design, and the rekey repoints exactly those bindings).

    `alpha_curve` ("smoothstep" or "gamma") remaps a coverage slot's mask on
    the way in — see curve_alpha; None writes the mask unchanged.
    """
    rows = material_bindings(data, material)
    if not rows:
        raise TextureError('no material matching %r' % material)
    owners = {}
    for r in material_bindings(data):
        owners.setdefault(int(r['key'], 16), set()).add(r['material'])
    by_fetch = {}
    for r in rows:
        by_fetch.setdefault(r['fetch'], r)
    replace = dict(replace or {})
    neutralise = list(neutralise or [])
    out = data
    report = []
    plan = [(f, 'replace') for f in replace] + [(f, 'neutralise') for f in neutralise]
    for fetch, action in plan:
        binding = by_fetch.get(fetch)
        if binding is None:
            raise TextureError('material %r has no slot %s' % (material, fetch))
        key = int(binding['key'], 16)
        shared = owners.get(key, set()) - {binding['material']}
        if shared and not all(m in shared_ok for m in shared):
            raise TextureError(
                'slot %s is shared with %s; changing it would repaint that '
                'material too' % (fetch, ', '.join(sorted(
                    m.split(',')[0] for m in shared))))
        record = record_by_key(out, key)
        if record is None:
            raise TextureError('no VRAM_DESC for key %s (slot %s)'
                               % (binding['key'], fetch))
        if action == 'replace':
            image = replace[fetch]
            if neutral_role(fetch) == 'opacity':
                # A coverage slot is one channel: take the strand mask out of
                # the chosen PNG instead of writing its (often flat) red.
                image = opacity_image(image)
                if alpha_curve:
                    image = curve_alpha(image, alpha_curve)
            elif fetch in SURFACE_SLOTS:
                # The surface slot is one channel of roughness inside a packed
                # map; the export may keep it in green (glTF) or in blue.
                rough, source = roughness_channel(image)
                if rough is not None and source != 'red of the surface map':
                    old = decode(read_payload(out, record), record)[0][2]
                    image = surface_image(old, rough[..., 0])
                    if log:
                        log('roughness taken from the %s' % source)
            w = h = size
            if size is None:
                w, h = image.shape[1], image.shape[0]
            out, info = replace_and_rekey(out, record, image, width=w, height=h)
        else:
            image = neutral_image(neutral_role(fetch), record.width, record.height)
            target = record.fmt if record.fmt in (0x47, 0x48, 0x4D, 0x4E, 0x50, 0x53) else 0x47
            out, info = replace_and_rekey(out, record, image, fmt=target)
        report.append(dict(action=action, slot=binding['slot'], fetch=fetch,
                           key=info['key'], size=info['size'],
                           width=info['width'], height=info['height']))
        if log:
            log('%s %-2s %-36s -> %s' % (action, binding['slot'], fetch, info['key']))
    return out, report


def apply_material(data, material, images, salt=0, size=None):
    """Write a set of maps into one material's slots, each with a fresh key.

    `images` maps a role from ROLE_SLOTS to an RGBA array. Only the slots that
    are named are touched, so a colour-only replacement leaves the normal and
    AO maps alone. `size` forces a square resolution (default: keep the map's).
    """
    rows = material_bindings(data, material)
    if not rows:
        raise TextureError('no material matching %r' % material)
    by_fetch = {}
    for r in rows:
        by_fetch.setdefault(r['fetch'], r)
    out = data
    report = []
    for role, image in images.items():
        if role not in ROLE_PATTERNS:
            raise TextureError('unknown texture role %r (use %s)'
                               % (role, ', '.join(sorted(ROLE_PATTERNS))))
        binding = resolve_slot(rows, role)
        if binding is None:
            raise TextureError('material %r has no slot for %r; looked for %s'
                               % (material, role,
                                  ', '.join(ROLE_PATTERNS[role])))
        fetch = binding['fetch']
        key = int(binding['key'], 16)
        record = record_by_key(out, key)
        if record is None:
            raise TextureError('no VRAM_DESC for key %s (slot %s)'
                               % (binding['key'], fetch))
        w = h = size
        if size is None:
            w, h = image.shape[1], image.shape[0]
        out, info = replace_and_rekey(out, record, image, width=w, height=h,
                                      salt=salt)
        report.append(dict(role=role, slot=binding['slot'], key=info['key'],
                           size=info['size'], width=info['width'],
                           height=info['height'], was_size=info['was']['size']))
    return out, report


# ------------------------------------------------------- neutralising the rest
# A TLOU2 material has one slot per shader input, and the shoe material has 26.
# A replacement brings three (colour, normal, roughness); the other 23 are
# layer maps — mud, dirt, snow, blood, burn, stitches, fabric blend — and they
# are all in the *original* mesh's UV space. Left alone they sample through the
# new UVs and paint eyelets and stitching where they do not belong, so they are
# overwritten with a value that contributes nothing.
MASK_WORDS = ('Mask', 'Blend')
COLOUR_WORDS = ('Color', 'Colour')
# A slot named "transparency" is a coverage/opacity map, not a layer mask: its
# neutral value is 1.0 (opaque), not 0. Blanking it to zero makes an alpha-tested
# part disappear instead of "adding nothing" (2026-11-10, hair cards).
OPACITY_WORDS = ('Transparency', 'Opacity', 'Alpha')


def neutral_role(fetch):
    """'normal' | 'opacity' | 'mask' | 'colour' for a shader slot name."""
    name = fetch.replace('g_tNdFetch', '')
    if 'Normal' in name:
        return 'normal'
    if any(w in name for w in OPACITY_WORDS):
        return 'opacity'
    if any(w in name for w in MASK_WORDS):
        return 'mask'
    if any(w in name for w in COLOUR_WORDS):
        return 'colour'
    return 'mask'


def neutral_image(role, width, height):
    """A map that adds nothing: flat normal, opaque alpha, zero mask, black colour."""
    shape = (height, width)
    if role == 'normal':
        data = np.dstack([np.full(shape, 128, np.uint8),
                          np.full(shape, 128, np.uint8),
                          np.full(shape, 255, np.uint8),
                          np.full(shape, 255, np.uint8)])
    elif role == 'colour':
        data = np.dstack([np.zeros(shape, np.uint8)] * 3
                         + [np.full(shape, 255, np.uint8)])
    elif role == 'opacity':
        data = np.dstack([np.full(shape, 255, np.uint8)] * 4)
    else:
        data = np.dstack([np.zeros(shape, np.uint8)] * 4)
    return data


def opacity_image(image):
    """The single channel a coverage slot stores, from whatever the modder has.

    Two conventions exist and both are common: a hair card's strand mask is the
    *alpha* of the base colour PNG (the RGB is flat white), while a hand-made
    mask is a grey image. Taking alpha when it varies and red otherwise serves
    both without asking the modder which one their file follows. Writing the
    red channel blindly put 255 (opaque) into every hair slot — solid cards
    (2026-11-10).
    """
    image = np.asarray(image)
    alpha = image[..., 3]
    channel = alpha if int(alpha.max()) - int(alpha.min()) > 2 else image[..., 0]
    channel = np.ascontiguousarray(channel, dtype=np.uint8)
    return np.dstack([channel, channel, channel,
                      np.full(channel.shape, 255, np.uint8)])


def curve_alpha(image, curve):
    """Remap a coverage image so thin strands read denser in game.

    The game draws hair by hybrid alpha blending with a bayer dither and the
    per-pixel coverage comes from the raw mask (proven in game 14.11: a solid
    mask draws solid cards, while g_transparencyMinMax01/03 change nothing).
    So the only lever for wispy hair is the mask content itself. Zeros stay
    zeros — the gaps between strands must remain gaps — and 255 stays 255;
    everything between rises:

    * `smoothstep` — the preview's owner-approved curve, 0.08..0.55 -> 0..1;
    * `gamma` — a harder mid-tone lift (`a**0.35`) for a denser result.
    """
    if curve not in ("smoothstep", "gamma"):
        raise ValueError("unknown coverage curve %r" % (curve,))
    image = np.asarray(image)
    if image.ndim != 3 or image.shape[2] < 4:
        raise ValueError("coverage image must be RGBA")
    c = image[..., 0].astype(np.float64) / 255.0
    if curve == "smoothstep":
        t = np.clip((c - 0.08) / (0.55 - 0.08), 0.0, 1.0)
        out = t * t * (3.0 - 2.0 * t)
    else:
        out = c ** 0.35
    chan = np.ascontiguousarray(np.round(out * 255.0), dtype=np.uint8)
    return np.dstack([chan, chan, chan,
                      np.full(chan.shape, 255, np.uint8)])


# The material's surface slot: the engine reads roughness from it, and falls
# back to AO when the material has no separate roughness slot (see
# KNOWLEDGE_BASE.md §4; the 2026-10 research notes were retired 10.11).
SURFACE_SLOTS = ('g_tNdFetchAo01Map', 'g_tNdFetchPack_RO_AO_01Map',
                 'g_tNdFetchRoughness01Map', 'g_tNdFetchRoughness02Map')


def _grey(channel):
    channel = np.ascontiguousarray(channel, dtype=np.uint8)
    return np.dstack([channel, channel, channel,
                      np.full(channel.shape, 255, np.uint8)])


def _varies(channel, threshold=12):
    return int(channel.max()) - int(channel.min()) > threshold


def roughness_channel(surface):
    """(grayscale image, where it came from) — the roughness the export carries.

    Three packings are in the wild and the game wants one channel:
    * a glTF metallic/roughness texture keeps roughness in green (this app's
      own exporter writes exactly that: `metallicRoughness.png` = 255, R, 0);
    * the source assets of this game pack it in blue with red and green flat —
      Grace's hair map is 255, 255, B, and blue is the strand roughness
      (mean 0.63, full 0..255 range);
    * a hand-made mask is a grey image in red.

    The order is a preference, not a guess: green first because it is the glTF
    convention, then blue, then red. Whatever was used is logged, so the modder
    can see where the number came from.

    Blue of the *normal* map is deliberately not a candidate: it is the normal's
    Z (it matches sqrt(1 - R² - G²) to within 0.5%), not roughness.
    """
    if surface is None:
        return None, ""
    s = np.asarray(surface)
    if s.ndim != 3 or s.shape[2] < 3:
        return None, ""
    for index, name in ((1, "green of the surface map"),
                        (2, "blue of the surface map"),
                        (0, "red of the surface map")):
        if _varies(s[..., index]):
            return _grey(s[..., index]), name
    return None, ""


def surface_image(old, roughness):
    """Put the roughness into the channel the game reads, keep the rest.

    The packed surface map is R = roughness, G = AO, B = spare (proved by
    round-tripping the game's own material: `roughness.png` is the red channel
    of `Pack_RO_AO_01Map`, `occlusion.png` its green). Only red is replaced, so
    the ambient occlusion that is already in the pak survives.
    """
    out = np.array(old, copy=True)
    if out.ndim != 3:
        return _grey(roughness)
    if out.shape[2] == 1:
        return _grey(roughness)
    if out.shape[:2] != roughness.shape[:2]:
        from PIL import Image
        out = np.array(Image.fromarray(out).resize(
            (roughness.shape[1], roughness.shape[0]), Image.LANCZOS), copy=True)
    out[..., 0] = roughness
    if out.shape[2] == 2:
        out[..., 1] = 255
    return out


def neutralise_material(data, material, keep=('color', 'normal', 'ao'), log=None,
                        only_exclusive=True):
    """Overwrite every slot that is not one of `keep` with a neutral map.

    A texture key is shared: the shoe material's snow, mud, dirt, stitch and
    burn maps are also bound by other materials in the same pak — Ellie's
    Jordan pants among them. Rekeying a shared texture rewrites the key in every
    binding, so neutralising one slot would repaint those other materials too
    (that is exactly how the pants turned green). With `only_exclusive` a slot
    is skipped unless its key belongs to this material alone.

    Each record keeps its own resolution, so the pak does not grow. BC7 has no
    encoder here, so a constant map that was BC7 is written as BC1.
    """
    rows = material_bindings(data, material)
    if not rows:
        raise TextureError('no material matching %r' % material)
    owners = {}
    for r in material_bindings(data):
        owners.setdefault(int(r['key'], 16), set()).add(r['material'])
    keep_fetch = {ROLE_SLOTS[r] for r in keep}
    seen = set()
    out = data
    report = []
    for binding in rows:
        fetch = binding['fetch']
        if fetch in keep_fetch or fetch in seen:
            continue
        seen.add(fetch)
        key = int(binding['key'], 16)
        shared = owners.get(key, set()) - {binding['material']}
        if only_exclusive and shared:
            report.append(dict(slot=binding['slot'], fetch=fetch, role=None,
                               key=binding['key'], size=None, was_format=None,
                               skipped=True, shared_with=sorted(
                                   m.split(',')[0] for m in shared)))
            if log:
                log('skip  %-2s %-38s shared with %s'
                    % (binding['slot'], fetch,
                       ', '.join(sorted(m.split(',')[0].rsplit('/', 1)[-1]
                                        for m in shared))))
            continue
        record = record_by_key(out, key)
        if record is None:
            raise TextureError('no VRAM_DESC for key %s (slot %s)'
                               % (binding['key'], fetch))
        role = neutral_role(fetch)
        image = neutral_image(role, record.width, record.height)
        target = record.fmt if record.fmt in (0x47, 0x48, 0x4D, 0x4E, 0x50, 0x53) else 0x47
        out, info = replace_and_rekey(out, record, image, fmt=target)
        report.append(dict(slot=binding['slot'], fetch=fetch, role=role,
                           key=info['key'], size=info['size'], skipped=False,
                           was_format=record.format_name))
        if log:
            log('neutral %-2s %-38s %s -> %s' % (binding['slot'], fetch, record.format_name, info['format']))
    return out, report


def describe_record(record):
    """One line for a report."""
    return ('%-4s %4dx%-4d mips %2d  offset %8d  size %7d  %s'
            % (record.format_name, record.width, record.height, record.mips,
               record.offset, record.size, record.path.rsplit('/', 1)[-1]))


# ------------------------------------------------------------ slot inspection
# Plain-language names so a modder can read the table without knowing the shader.
SLOT_LABELS = (
    ('BaseColor01Map', 'Colour'),
    ('BaseColor02Map', 'Colour, layer 2'),
    ('BaseColor03Map', 'Colour, layer 3'),
    ('Normal01Map', 'Surface relief (normal)'),
    ('Normal02Map', 'Surface relief, layer 2'),
    ('Normal03Map', 'Surface relief, layer 3'),
    ('Pack_RO_AO_01Map', 'Occlusion and roughness'),
    ('Ao01Map', 'Occlusion and roughness'),
    ('Transparency01Map', 'Transparency (strand mask)'),
    ('Transparency02Map', 'Transparency (strand mask)'),
    ('Roughness', 'Roughness'),
    ('LinearBlend', 'Material blending'),
    ('BaseColorAdjustMask', 'Colour blend mask'),
    ('WetnessMask', 'Layer: wetness'),
    ('SnowMask', 'Layer: snow'),
    ('ArtistMudMask', 'Layer: mud'),
    ('ArtistDetailMudMask', 'Layer: mud detail'),
    ('DirtMask', 'Layer: dust'),
    ('FabricBurnColor', 'Layer: burn, colour'),
    ('FabricBurnNormalRough', 'Layer: burn, relief'),
    ('NewBloodColor', 'Layer: blood, colour'),
    ('BloodNormal', 'Layer: blood, relief'),
    ('StitchesColor', 'Layer: stitches and eyelets'),
    ('StitchesNormal', 'Layer: stitches, relief'),
    ('SnowColor', 'Layer: snow, colour'),
    ('SnowNormal', 'Layer: snow, relief'),
    ('SnowThinMask', 'Layer: thin snow'),
    ('CharacterSnowThresholdMask', 'Layer: snow threshold'),
    ('SnowMaskDetails', 'Layer: snow detail'),
    ('MudColor', 'Layer: mud, colour'),
    ('MudNormal', 'Layer: mud, relief'),
    ('DirtNormal', 'Layer: dust, relief'),
    ('Var1Normal', 'Detail relief (variant)'),
    ('VarMask', 'Variant mask'),
    ('LinenANormal', 'Detail relief (fabric)'),
    ('ImperfectDetails2Normal', 'Detail relief (small flaws)'),
    ('ImperfectDetails2SoftLight', 'Soft light (small flaws)'),
    ('FabricSmallWrinklesNormal', 'Detail relief (wrinkles)'),
    ('BakedTangent', 'Baked tangents'),
    ('FabricKnitPlain', 'Knit fabric'),
)


def slot_label(fetch):
    name = fetch.replace('g_tNdFetch', '')
    for key, label in SLOT_LABELS:
        if name.startswith(key):
            return label
    return name


def material_report(data, material=None):
    """Every slot of a material, in the terms a modder needs.

    `editable` is False when another material binds the same texture key: the
    key is the texture's identity, so replacing it would repaint that material
    too. `recommend` says what the guided build would do with the slot.
    """
    rows = material_bindings(data, material) if material else material_bindings(data)
    owners = {}
    for r in material_bindings(data):
        owners.setdefault(int(r['key'], 16), set()).add(r['material'])
    keep = {v for v in ROLE_SLOTS.values()}
    out = []
    seen = set()
    for r in rows:
        ident = (r['material'], r['fetch'])
        if ident in seen:
            continue
        seen.add(ident)
        key = int(r['key'], 16)
        record = record_by_key(data, key)
        shared = sorted(m.split(',')[0] for m in owners.get(key, set())
                        - {r['material']})
        role = next((k for k, v in ROLE_SLOTS.items() if v == r['fetch']), None)
        if role is None:
            role = next((k for k, names in ROLE_PATTERNS.items()
                         if r['fetch'] in names), None)
        alpha = role is None and r['fetch'] in ALPHA_SLOTS
        if alpha:
            role = 'alpha'
        if role is not None and not alpha:
            recommend = 'replace'
        elif not shared:
            recommend = 'neutralise'
        else:
            recommend = 'keep'
        out.append(dict(
            material=r['material'], slot=r['slot'], fetch=r['fetch'],
            order=len(out),
            label=slot_label(r['fetch']), role=role,
            kind=neutral_role(r['fetch']),
            key='0x%016X' % key,
            format=record.format_name if record else '?',
            width=record.width if record else 0,
            height=record.height if record else 0,
            size=record.size if record else 0,
            path=record.path if record else '',
            shared_with=shared, editable=not shared, recommend=recommend))
    # The descriptor order is the material's own order; the raw `slot`
    # field is a per-material id, not an index, so it must not drive
    # the sort (it made rows jump between paks).
    out.sort(key=lambda r: (r['material'], r['order']))
    return out


def describe_material(data, material=None):
    """The report as lines of text — for the CLI and the log."""
    lines = []
    current = None
    for row in material_report(data, material):
        if row['material'] != current:
            current = row['material']
            lines.append(current)
        flag = ''
        if row['shared_with']:
            flag = '  [shared with: %s]' % ', '.join(
                s.rsplit('/', 1)[-1] for s in row['shared_with'])
        lines.append('  %2s  %-30s %-9s %4dx%-4d %-4s  %s%s' % (
            row['slot'], row['label'], row['format'], row['width'],
            row['height'], row['recommend'], row['fetch'].replace('g_tNdFetch', ''),
            flag))
    return lines
