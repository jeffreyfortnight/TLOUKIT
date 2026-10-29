# MODS PSARC support report — browsing, raw extraction and PAK export from mod containers

Date: 2026-10-12. Host: Windows 11 x64, Python 3.12.10, PySide6 6.11.0, Blender absent.
Implements `TLOUKIT_SOURCE_PATCH_AUDIT_AND_MOD_PSRAC_FIX.md` (all sections A–E) in the
`patch_src` lineage. The ASTRA converter is untouched; no vertex weights are invented;
no PSARC is ever modified or repacked.

## 1. Real contents of `ellie_nude_vanilla.psarc`

- Location: `TLOUKIT_Data/Mods/Source/ellie_nude_vanilla.psarc`
- Size: 130,015,193 bytes; SHA-256 `e83dcb87b7d70be5ffa5365bb5f50a2378856274f6b0a053b797a385a8a58f03`
- TOC: 26 records (manifest + 25 paths) → 14 `.pak`, 10 `.bin`, 1 manifest text.
- There is NO skeleton PAK (`ellie-skel.pak` or other) inside this container.

| Internal path | Bytes |
|---|---:|
| `actor97/ellie-astro-backpack.pak` | 2,366,384 |
| `actor97/ellie-backpack.pak` | 4,372,816 |
| `actor97/ellie-bandage-bicep-l.pak` | 901,072 |
| `actor97/ellie-bandage-forearm-r.pak` | 914,368 |
| `actor97/ellie-intergalactic-arms.pak` | 55,377,556 |
| `actor97/ellie-intergalactic-body.pak` | 6,694,560 |
| `actor97/ellie-intergalactic-fingerless-arms.pak` | 72,458,816 |
| `actor97/ellie-intergalactic-jacket.pak` | 115,090,836 |
| `actor97/ellie-intergalactic-l-bicep-bandage.pak` | 5,574,160 |
| `actor97/ellie-intergalactic-r-forearm-bandage.pak` | 25,392,720 |
| `actor97/ellie-intergalactic-wrap.pak` | 5,702,032 |
| `actor97/ellie-santa-barbara-backpack.pak` | 3,435,280 |
| `actor97/ellie-swim-body.pak` | 5,295,888 |
| `pak68/part-interaction-mud-character.pak` | 5,912,884 |
| `bin/dc1/...` (10 files) + `ellie_nude_vanilla-pak68.txt` | see manifest |

## 2. Supported / unsupported PAK inventory (proven, not guessed)

Probed with `app/pak_caps.py` on the real extracted bytes; all six decodable meshes
require **1074 bones**.

Supported layout (GEOMETRY_1 v57, skinned, LOD 0–3) — exportable once a
bone-compatible skeleton is staged:

| PAK | Submeshes | Max influences |
|---|---|---:|
| `actor97/ellie-astro-backpack.pak` | 9 | 8 |
| `actor97/ellie-bandage-bicep-l.pak` | 4 | 8 |
| `actor97/ellie-bandage-forearm-r.pak` | 4 | 7 |
| `actor97/ellie-intergalactic-arms.pak` | 30 | 12 |
| `actor97/ellie-intergalactic-fingerless-arms.pak` | 28 | 12 |
| `actor97/ellie-swim-body.pak` | 20 | 12 |

Unsupported (honest reasons preserved end-to-end, raw extraction still works):

| PAK | Reason |
|---|---|
| `actor97/ellie-backpack.pak` | skin descriptor `(version=1, unknown=1)`; parser accepts only `unknown=0` |
| `actor97/ellie-intergalactic-body.pak` | geometry decode assertion `(0, 0, 5)` |
| `actor97/ellie-intergalactic-jacket.pak` | geometry decode assertion `(0, 0, 3)` |
| `actor97/ellie-intergalactic-l-bicep-bandage.pak` | geometry decode assertion `(0, 0, 5)` |
| `actor97/ellie-intergalactic-r-forearm-bandage.pak` | geometry decode assertion `(0, 0, 3)` |
| `actor97/ellie-intergalactic-wrap.pak` | geometry decode assertion `(0, 0, 5)` |
| `actor97/ellie-santa-barbara-backpack.pak` | skin descriptor `(version=1, unknown=1)` |
| `pak68/part-interaction-mud-character.pak` | unknown LOD label `rubble_medium_2Shape_shader0_merged_partition0` |

The 8 unsupported PAKs are NOT solved by this change (same statement as the audit).
Raw extraction of every entry works regardless of converter support.

## 3. What was verified from code vs tested on the real Windows PC

From code (this patch):
- `app/ui_main.py` `reload_tree()` Mods branch previously listed containers flat and
  `_run_mods_copy()` copied them opaquely — the reported root cause, confirmed.
- `app/game_locator.py:is_mods_path()` classifies by a `mods` path component
  (a PSARC sitting directly in `build/pc/main` is Game — screenshot 10 explained).

Tested on this PC (Windows, real game at `C:\Games\The Last of Us - Part II Remastered`,
real mod container above, pytest + offscreen GUI + visible GUI run):
- Mods tree: container expands to `PSARC → folder → PAK/file` (25 leaves), re-expand
  stable with no duplicates, search `ellie-intergalactic` returns 7 PAKs with the PSARC
  parent, clearing search restores the full tree.
- Extract Archive on the container: 25/25 entries to
  `Output/Mods/ellie_nude_vanilla--<stable-id>/raw/` with manifest + validation;
  one entry verified byte-identical against the archive; source PSARC SHA unchanged.
- Extract Selected: single inner entry extraction works.
- Loose-file Copy preserved and labelled Copy; containers are refused by the copy path.
- Export of `actor97/ellie-bandage-bicep-l.pak`: 4 LOD GLBs + `skeletons/ellie-skel.glb`
  sidecar; manifest records mod PSARC path + inner TOC + skeleton source + 1074/1074
  bone evidence; result `Success` for the single supported PAK.
- Without an indexed game skeleton the same export yields `Needs skeleton` and `Failed`
  (never a silent unrigged model, never Success).
- Unsupported `ellie-backpack.pak` yields `Unsupported (unknown=1)` and `Failed`.
- Texture Browser: All Textures disables the asset selector with a
  `Global catalogue — not filtered by asset` label; Linked to Asset enables it with a
  `Linked to Asset — table filtered to: …` label; unindexed PAKs name the exact action.
- UI is English-only; the RU/EN toggle is removed (`settings.DEFAULTS.language = "en"`).

## 4. Skeleton dependency resolution results

- The mod container holds no skeleton. Mesh requirement: 1074 bones (all six meshes).
- Search over the indexed game catalog found `actor97/ellie-skel.pak` in
  `common.psarc` (archive 4,987,403,574 bytes; skeleton entry 4,507,808 bytes,
  1074 bones: `root … bow_string_top_41`).
- Candidate staging rule: same-archive skeleton first; otherwise indexed game archives
  searched by part-specific then character-family basename; a candidate is staged ONLY
  after its parsed bone count equals the mesh requirement. Mismatches are logged with
  both counts and never staged. Rebinding still goes through the converter's own
  bone-count assertion.
- Full six-PAK staging test (temporary directory, not the app job): 24 part GLBs
  (6 PAKs × LOD 0–3) + skeleton GLB, 8 honest skips — matches the inventory above.

## 5. Tests

New `tests/test_mods_psarc.py` (15 tests): 10 synthetic-PSARC/offscreen tests run
anywhere; 5 real-data tests skip cleanly without the mod container + installed game.
Full suite on this PC: **63 passed + 3 environmental errors** without fixtures
(`test_ellie_export_regression` needs the five Ellie PAK fixtures, absent from this
machine); **66 passed** with `TLOUKIT_ELLIE_FIXTURES` pointed at game-extracted bytes
of the same five names (all assertions, incl. 9/13 GLB counts and Khronos, green).
Legacy `tests/test_cache_state.py` script: PASS (language default updated to `en`).

## 6. Remaining limitations

- 8 mod PAKs stay Unsupported for the exact reasons in §2; no weight/geometry guessing.
- A successful GLB export from a mod PAK requires the game installed (skeleton source)
  and its content indexed; without it the honest result is `Needs skeleton`.
- Multi-container same-family selections in one export job are rejected as ambiguous
  by `export_guard.validate_contexts` — export each container separately.
- Blender was not installed here: Blender import smoke is SKIPPED (never claimed).
- Game archives themselves are never written to (SHA spot-checked unchanged).
