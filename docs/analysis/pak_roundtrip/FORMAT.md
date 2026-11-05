# PAK format — verified facts for the writer (stage C)

Everything below was measured on real files, not inferred:

- `vanilla_body.pak` — `actor97/ellie-intergalactic-body.pak` from `sp-common.psarc`
  (6 694 560 B, 8 pages, 157 resource items, 26 submeshes).
- `vanilla_arms.pak` / `mod_arms.pak` — the same pak from the game and from the
  working community mod `ellie_nude_vanilla.psarc`.

## What the working mod actually does (ground truth)

| pak | mod vs vanilla |
|---|---|
| `ellie-intergalactic-body.pak` | **same size, 84 bytes differ**: in every submesh descriptor `nv` and `ni` are set to 0 → the vanilla body is hidden, not replaced |
| `ellie-intergalactic-arms.pak` | fully rebuilt: 6 pages → 34, 108 items → 259, 10 submeshes → 30, entirely different meshes (hair, eyes, lashes, tears) |
| `ellie-intergalactic-jacket.pak` | fully rebuilt (4.2 MB → 116 MB) |
| `ellie-swim-body.pak` | byte-identical (shipped untouched) |

Two conclusions that matter for us:

1. **Deleting a submesh is 4 bytes** — `nv = 0, ni = 0` at descriptor +136/+140.
   The game accepts it (proven by a mod that ships and works).
2. **A rebuilt pak is legal** — the game reads a pak whose geometry was written
   from scratch, so we are not limited to patching vanilla buffers.

## Container

Header (little-endian):

| off | field | note |
|---|---|---|
| 0 | magic `2681` | TLOU2 PC |
| 4 | hdrSize | |
| 8 | loginIdx | page that holds the login table |
| 12 | loginOff | offset inside that page |
| 16 | pageCt | |
| 20 | pageTable | absolute offset of the page table |
| 24 | numFix | |
| 28 | fixOff | absolute offset of the fixup block |

- **Page** = `(start, size, flags)`, 12 bytes each. `start` is an **absolute file
  offset**; all pointers are `offset + pages[pageId].start`. Data is not
  compressed at page level.
- **Fixups**: at `fixOff` → `(pe, do, numLogin)`; at `do` a table of
  `(u16 page, u16 page, u32 offset)` pairs. A pointer is valid only if
  `pointer_page[absolute_address]` exists — that map is what turns a relative
  offset into an absolute one. **Any new pointer we add needs a fixup entry.**
- **Resource items**: per page header at `start+12`: `pageSize`, `nEntries`, then
  `(u64 name_ptr, u32 item_off)`; `item_off` points at an item whose type string
  (`GEOMETRY_1`, `JOINT_HIERARCHY`, …) is read through `tname_off`.

## GEOMETRY_1

At `item + pad(48)`: `version(=57), flags, count, lods, …, ptr@+40 → submesh array`.

Submesh descriptor, **192 bytes**:

| off | field |
|---|---|
| 0 | bbox, 8 × f32 |
| 32 | name pointer (i64 + fixup) |
| 48 | `pStream` → stream descriptors |
| 64 | `pIdx` → index buffer |
| 72 | `pMat` |
| 88 | `skOff` → skinning |
| 120 | `nrmOff` |
| 136 | `nv`, `ni`, `nSrc`, `nDef` (4 × u32) |
| 152 | `u152`, `u156` |
| 168 | `u168`, `u172` |

## Vertex streams (64 bytes each, array at `pStream`)

| off | field |
|---|---|
| 0 | buffer pointer (i64 + fixup) |
| 8 | `n` (vertex count), `bits` (bits per vertex), `size` (bytes) |
| 20 | `typ`, `flags`, `stride`, `fmt` |
| 24 | `widths[4]` — component widths in bits |
| 32 | `scale[4]` (f32) |
| 48 | `bias[4]` (f32) |

Bit-packed types (64, 65, 75, 76): a continuous LSB-first bitstream, per vertex
the components are concatenated; `value = raw * scale[k] + bias[k]`.

**Verified: re-encoding is byte-identical.** 180 bit-packed streams across three
paks (vanilla body, vanilla arms, mod arms) — **0 mismatches**. Script:
`stream_roundtrip.py`.

What the five streams of the shoes submesh are:

| j | typ | bits | widths | reading |
|---|---|---|---|---|
| 0 | 64 | 46 | 15/17/14 | positions |
| 1 | 65 | 25 | 13/12 | UV0 |
| 2 | 130 | 32 | — | not decoded yet |
| 3 | 75 | 31 | 16/15 | UV1 |
| 4 | 12 | 32 | — | not decoded yet (only some submeshes) |

**The layout varies per submesh, not per pak** (measured 2026-11-03 on
`ellie-body.pak` and `ellie-intergalactic-body.pak`, probe:
`my_projects/first full pipeline/probe_shoe_streams.py`):

- widths and bits-per-vertex differ between LODs of the same part and between
  paks (positions 46 bits in intergalactic, 26 in ellie-body);
- stream 4 of the same shoes part is **type 12 (raw 4 B/vertex) on LODShape0/1
  but bit-packed type 76 (27/23 bits, 2 components) on LODShape2/3** of
  `ellie-body.pak`; in `ellie-intergalactic-body.pak` all four LODs use
  type 12. A writer must read the type from the descriptor instead of
  assuming an index→type map; `swap_submesh` handles 76 since 2026-11-03 by
  re-encoding the vanilla values at the nearest vertices;
- **some vanilla paks skip quantisation entirely**: `ellie-arms.pak` stores
  its streams uncompressed (measured 2026-11-03, submesh 0):

  | j | typ | bytes/vert | content |
  |---|-----|-----------|---------|
  | 0 | 0 | 12 | positions f32×3 |
  | 1 | 1 | 4 | UV0 f16×2 |
  | 2 | 2 | 4 | vertex colour RGBA8 (vanilla alpha = 0 here) |
  | 3 | 3 | 4 | per-vertex bytes centred on 128 (normals/tangents) |
  | 4 | 11 | 4 | UV1 f16×2 |

  `swap_submesh` classifies streams by descriptor type (never by index) and
  writes f32/f16 back directly; scale/bias stay untouched. Arms skinning is
  `unknown=0` with up to 8 influences per vertex (66% of vertices carry >4).

Normals are **not** in the streams — they live at `nrmOff`.

The mod's rebuilt meshes use a different, simpler layout: types `0` (f32 ×3
positions), `1`/`11` (f16 ×2), `2`, `3` — i.e. **the game accepts unquantized
float streams**, so a writer does not have to reproduce the quantizer.

## Skinning (at `skOff`)

```
ver(=1), nw, unknown, skflags
maps  = ptr(skin+16) → nv × 2 × u32: (count, offset)
pool  = ptr(skin+24)
```

- `unknown == 0`: each pool entry is `u32` = `(joint << 22) | (weight & 0x3FFFFF)`
  (22-bit fixed point).
- `unknown == 1`: pool holds interleaved `(f32 weight, u32 joint)` pairs.

`unknown == 1` is the mode the working mod uses (ASTRA's decoder already notes
this, verified against `ellie_nude_vanilla` backpacks) — and it is trivial to
write: no quantisation, plain floats.

## Index buffer

`pIdx` → plain `uint16` array of length `ni` (verified: max index 5745 for
`nv = 5746`).

## What this means for the writer

Feasible order of work:

1. **PSARC writer** (TOC + zlib blocks) — needed to ship any pak at all.
2. **Submesh hide** — patch `nv`/`ni` to 0 in a copy of the vanilla pak.
   Validates the whole chain (psarc → game) with a change the reference mod
   already proves safe.
3. **Geometry swap** — write positions/UVs (bit-packed, encoder proven) or the
   simpler float layout the mod uses, plus skinning in `unknown = 1` mode, plus a
   new page and fixups for the new pointers.

Open questions before step 3: the meaning of stream types `130` and `12`, and of
`nrmOff` (normal buffer layout).

## Page size limit — 1 MB

Measured over every page of `vanilla_body.pak`, `vanilla_arms.pak` and the
working community mod `ellie_nude_vanilla` (`mod_arms.pak`, 34 pages):

| pak | pages | largest page |
|---|---|---|
| `vanilla_body.pak` | 8 | 1 048 432 |
| `vanilla_arms.pak` | 6 | 1 048 112 |
| `mod_arms.pak` (works in game) | 34 | **1 048 576** |

Nothing is above 1 048 576 = 1 MB. A mod that put a 2.6 MB page in the pak
rendered the replaced mesh **exploded into shards** — the engine reads a page
only up to the cap, so every stream that started past the first megabyte came
back as garbage. Writing the same streams into four pages of <= 1 MB fixes the
layout constraint; `game_mod.MAX_PAGE` enforces it and the builder packs the
streams into as many pages as they need.

The **tail has no such limit**: `mod_arms.pak` carries a 37 MB tail, and the
texture payloads live there.

## Materials and textures (investigation, not finished)

The body pak carries 157 resource items; the relevant ones for materials:

| item | count | note |
|---|---|---|
| `EFFECT_TABLE` / `EFFECT` | 1 / 12 | shader assignments |
| `MATERIAL_TABLE_1` | 1 | the material array |
| `TEXTURE_TABLE` | 1 | texture lookup |
| `VRAM_DESC` | 117 | the actual texture descriptors |

The submesh points at its material through `pMat` (descriptor +72). The record
starts with two pointers, a 16-byte GUID and more pointers; at +24 there is a
pointer to a string that ends in `.tga`, i.e. the record references texture
paths, not texture data.

Texture paths found in the pak (real game strings):

```
art/objects/characters/ellie/textures/ellie-shoes-color.tga
                                        ellie-shoes-normal.tga
                                        ellie-shoes-ao.tga
                                        ellie-shoes-mud-mask.tga
                                        ellie-shoes-dirt-mask.tga
                                        ellie-shoes-fabric-blend.tga
                                        ellie-shoes-rubber-blend.tga
art/objects/characters/ellie/textures/wetmask/ellie-uvset3-seattle-wet-mask.tga
art/objects/characters/ellie-jordan/textures/ellie-jordan-shoes-snow-mask.tga
```

So the shoe material is **layered**: colour + normal + AO + several masks
(mud, dirt, wet, fabric, rubber) that the shader blends by UV and vertex data.

`VRAM_DESC` records are 128 bytes plus the name string, and the name they carry
is the authority — see "VRAM_DESC — decoded" below for the field map and the
payload layout.

Texture payloads are BC blocks (`c0 c0 c0 ff ab ab ab ff` is a flat BC1 block).
`bc_codec.py` now encodes and decodes BC1, BC3, BC4 and BC5 in numpy; BC7 is the
only format still read-only.

### Texture names: decoded

`TEXTURE_TABLE` holds a pointer to a name array. Reading it gives exactly **117
paths**, matching the 117 `VRAM_DESC` records — so the mapping is by index:

```
[0] art/missingtexture/356D0FBFC1737D41.ndb
[1] art/objects/characters/ellie/textures/ellie-shoes-color.tga/DA3DE5B409DBA8C2.ndb
[2] .../ellie-shoes-normal.tga/8AF9B5B8A4816362.ndb
[3] .../ellie-shoes-ao.tga/0F45518A8F69E59C.ndb
[4] .../wetmask/ellie-uvset3-seattle-wet-mask.tga/...
[5] art/objects/characters/ellie-jordan/textures/ellie-jordan-shoes-snow-mask.tga/...
```

Texture id 1 is therefore the shoe colour map.

**But do not index into that list to find a texture.** The `TEXTURE_TABLE` order
and the `VRAM_DESC` order are not the same, and the record carries its own name
— the record wins. `TEXTURE_TABLE` is useful only as a check that the pak holds
117 names.

### `VRAM_DESC` — decoded (2026-11-03, supersedes the notes above)

The record embeds its **own** texture name, and that name is **not** in the same
order as the `TEXTURE_TABLE` name list — the record is the authority.

Fields, as offsets from the **item** start (`item` = the address in the item
table, i.e. `start + item_off`):

| off | type | field |
|---|---|---|
| +56 | u32 | **payload offset**, relative to `pages_end` (end of the last page) |
| +64 | u32 | **payload size in bytes** |
| +68 | u32 | texture dictionary id (3 in every record here) |
| +72 | u64 | key — the same GUID that ends the name |
| +88 | u32 | DXGI format: `0x47` BC1, `0x4D` BC3, `0x50` BC4, `0x53` BC5, `0x62` BC7 |
| +96 | u32 | mip count |
| +100 | u32 | width |
| +104 | u32 | height |
| +120 | i64 | pointer to the name string |
| +128 | | the name string, inline |

`+56` is **not** a fixup pointer — it is a plain 32-bit offset from `pages_end`.
That is exactly why the fixup table has no entry for it, and why a texture can
be moved by editing the record and the header's tail size without touching a
single pointer or fixup.

### Texture payload layout (measured, then confirmed)

```
row_bytes = max(width / 4 * block_bytes, 256)    a stored row is at least 256 B
mip_bytes = max(512, ceil(height / 4) * row_bytes)
```

Mips follow each other in order, mip 0 first; the record's `+64` size is their
sum. Rows are `row_bytes / block_bytes * 4` pixels apart, so a 64x64 BC1 texture
(128 B of pixels per row) is stored with a **128 px stride** and the right half
of every row is zero. A 64x64 BC7 row is already 256 B and needs no padding.

Evidence:

- the formula reproduces the `+64` field of **541 of 541** records with a known
  format across 7 paks (body, arms, shirt — vanilla and rebuilt), byte exact;
- decoding mip 1..3 with those strides gives images that correlate 0.98 / 0.81 /
  0.65 with a downscale of mip 0;
- the records' payloads tile the tail with **no gaps**: for `vanilla_body.pak`
  the last `offset + size` equals the tail size exactly (1 104 384 B).

So the shoe colour map is **64x64 BC1, 7 mips, 9216 B** — not 256x256. The
earlier "32768" was the payload *offset*, not a size, and 64x64 is the real
texture size, not a streaming tile.

Shoe textures in `ellie-intergalactic-body.pak`:

| name | fmt | size | offset |
|---|---|---|---|
| `ellie-shoes-color` | BC1 | 9216 | 32768 |
| `ellie-shoes-normal` | BC5 | 9216 | 41984 |
| `ellie-shoes-ao` | BC4 | 9216 | 51200 |
| `ellie-uvset3-seattle-wet-mask` | BC4 | 9216 | 60416 |
| `ellie-jordan-shoes-snow-mask` | BC4 | 9216 | 69632 |
| `ellie-shoes-mud-mask` | BC4 | 9216 | 78848 |
| `ellie-shoes-dirt-mask` | BC4 | 9216 | 97280 |
| `ellie-shoes-fabric-blend` | BC4 | 9216 | 106496 |
| `ellie-shoes-rubber-blend` | BC4 | 9216 | 115712 |

### Writing a texture

No page is added and no pointer moves:

1. rebuild the payload area: for each record in offset order, copy the original
   block or the new one, and assign sequential offsets;
2. rewrite `+56` and `+64` (and `+88/+96/+100/+104` if the size or format
   changes) in place;
3. write the new tail size into the header at `0x20`.

`pages_end` does not move, so every `+56` stays relative to the same base. The
identity case — rebuild with no replacements — is **byte-identical** to the
input, which is the guard for this path. Implemented in `src/app/pak_texture.py`
(`rebuild_payload`, `replace`).

Writing the payload is only half of it: a key that also exists in the
dictionary will render the dictionary's copy. See the next section.

### The key, and why overwriting a texture is not enough

A texture's identity is its 64-bit key (`VRAM_DESC` `+72`), not its path. The
material names textures by key too: the shoe material
`objects/characters/ellie/shoes:default,...` binds slot 1 (BaseColor) to
`0x1CE626BFF146B62F` through `texDesc+24 -> aux+8`. In `vanilla_body.pak` that
key appears exactly three times:

| address | what |
|---|---|
| `item+72` | the `VRAM_DESC` record's own key |
| `0x367E8` | the shoe material's texture binding (`aux 0x367E0`, +8) |
| `0x43C08` | the `TEXTURE_TABLE` id/key slot for the same texture |

Every binding key of `vanilla_arms.pak` resolves inside that same pak
(53 of 53), so the material→key→`VRAM_DESC` lookup is local.

**But the dictionary is consulted by the same key.** `common-dict.pak` (1.9 GB,
inside `common.psarc`) holds `0x1CE626BFF146B62F` at 1024x1024 / 705 536 B,
while the actor pak's copy is 64x64 / 9216 B. Replacing the 64x64 copy and
shipping it as a mod **did not change the shoe in game** (mod mounted per
`modloader.log`, other mods off) — the master won.

What a working texture mod actually does: `ellie_nude_vanilla.psarc` carries 192
`VRAM_DESC` records of which **174 keys exist only in that pak** and 18 are
vanilla ones it leaves alone — it never overwrites a key that has a master. Its
new keys have no dictionary entry, so the pak's own copy is the only candidate.

So a visible replacement needs a **fresh key**, written in all three places.
`pak_texture.rekey` does that and refuses a key that is already used.

### Material slots (what a texture replacement has to fill)

A material record is reached through the submesh (`pMat`, descriptor +72). At
`mat+32` sits an array of 48-byte texture descriptors; each has a shader slot
name at +0, an `.ndb` name at +8, a pointer at +24 to an `aux` record whose
`+8` is the **texture key**, and a `(slot, const)` pair at +32.

The shoe material `objects/characters/ellie/shoes:default,77206a17-…,physical-character.fx`
has 26 slots. Three of them carry the maps a replacement needs:

| slot | shader name | format | role |
|---|---|---|---|
| 1 | `g_tNdFetchBaseColor01Map` | BC1 | base colour |
| 2 | `g_tNdFetchNormal01Map` | BC5 | normal (X in R, Y in G, Z rebuilt) |
| 3 | `g_tNdFetchAo01Map` | BC4 | **one channel, read as AO and as roughness** |

The other 23 are layer slots — wetness, snow, mud, dirt, blood, burn, stitches,
fabric — blended by masks. Leaving them alone keeps the character's dirt and
snow behaviour.

Slot 3 being one channel is the trap: the export writes `ellie-shoes-ao.tga`
twice, once as `Roughness` and once as `AO`, from the same single-channel map.
So whatever goes there sets both. A replacement with a real roughness map
(mean 190) keeps the vanilla baseline (185); plain white would force roughness
to 1.

`pak_texture.apply_material(pak, material, {'color':…, 'normal':…, 'ao':…})`
writes a set into those slots, each with a fresh key.

### The other 23 slots have to be neutralised

A source model brings three maps. The shoe material has **26** slots, and the
remaining 23 are layer maps that live in the *original* mesh's UV space:

| slots | what |
|---|---|
| 4–8 | wetness, snow, mud, mud-detail, dirt **masks** |
| 9–10 | `LinearBlend02/03` — fabric and rubber panel blend masks |
| 11–14 | burn colour, burn normal-rough, blood colour, blood normal |
| 15–16 | linen and `var1` detail normals (always on) |
| 17–18 | `stitches-holes` colour and normal (256x64 decal) |
| 19–23 | snow colour, normal, thin mask, threshold, details |
| 24–26 | mud colour, mud normal, dirt normal |

Left in place they sample through the new UVs and paint Ellie's eyelets,
stitching and fabric panels onto the new mesh. `pak_texture.neutralise_material`
overwrites each of them with a value that contributes nothing — flat normal
(128,128,255) for a normal slot, zero for a mask, black for a colour — keeping
each record's own resolution, so the pak does not grow. BC7 has no encoder, so
a constant map that was BC7 is written as BC1 instead.

**But a texture key is shared.** Of the shoe's 23 layer slots only **6** are the
shoe's alone; the other 17 are also bound by `ellie-jordan-pants`,
`ellie-jordan-tshirt`, `pants-skein-alpha` and `dina-bracelet`:

| slot | map | also used by |
|---|---|---|
| 4 | wetness mask | pants, t-shirt |
| 7 | mud detail mask | pants, t-shirt |
| 11–14 | burn colour / normal-rough, blood colour / normal | + bracelet, pants-skein |
| 16 | var1 detail normal | + bracelet, pants-skein |
| 17–26 | stitches, snow, mud, dirt | pants, t-shirt |

`rekey` rewrites the key in **every** binding, so neutralising a shared slot
repaints those other materials too — that is how Ellie's pants turned green and
flat. `neutralise_material` therefore skips any key another material also
binds; only slots 5, 6, 8, 9, 10 and 15 are neutralised.

### Vertex colour carries baked occlusion

Stream 2 (type 130) is a per-vertex RGBA colour, not a normal: mean
`[130.7, 128.4, 126.5, 181.6]`. It holds the baked occlusion of the original
part — Ellie's shoe has her **lace shadows** in it — so copying it from the
nearest vanilla vertex draws a ghost of the old laces on a new mesh.
`swap_submesh(..., vertex_colour="white")` writes 255 instead.

### Negative results (saves time later)

- The 1.1 MB tail of `ellie-intergalactic-body.pak` decoded as a plain BC1
  image looks like a font atlas — but that was a decode at the wrong stride.
  The tail is the texture payload area: 117 records tiling it exactly.
- **`-mat` paks do not exist as files.** They are logical streaming names from
  `paks.txt`; a search over all 100 indexed archives finds no `-mat.pak` entry.
  The textures really do live inside the geometry paks (the 117 `VRAM_DESC`).
- **`test_tex.psarc` (Model Replacer, texture build) is not ground truth.** Its
  `VRAM_DESC` records end up with the wrong formats and sizes against the wrong
  names (a colour map becomes BC5, a `-color` record gets 705 536 B), so the
  tool writes textures into slots by its own list order. It does confirm the
  *mechanism* — grow the tail, rewrite `+56/+64` — but not the assignment.
