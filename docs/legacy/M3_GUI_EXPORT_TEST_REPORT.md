> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# M3 GUI export — test report (2026-10-10, real game bytes, Blender 5.2.2)

> 2026-10-10 fix update: Ellie family rigs (1074 bones) auto-resolve via
> `app/skeleton_candidates.py` + bone-count verification; `ellie-backpack.pak`
> stays Unsupported (`(version=1, unknown=1)`); single-dispatch + terminal dialog
> fixed (incl. PySide6 instance-enum crash). Details: `docs/M3_EXPORT_FAILURE_ANALYSIS.md`.

Tools: Python 3.10.11, PySide6 6.11.0, numpy 1.26.4, texture2ddecoder n/a (M3 geometry only),
PyInstaller 6.22.3, Node v24.15.0 + bundled Khronos validator 2.0.0-dev.3.10 (offline),
Blender 5.2.2 LTS (`C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe`).
Game: `build\pc\main\sp-common.psarc` (21342874463 B). Converter: vendored ASTRA
(origin sha256 `a8477353…0192`, logic unchanged, CLI re-verified 123 GLB).

## A. Full ASTRA regression via app modules (31 PAK, `glb_export.export_paks_to_glb`)
- Convert 10 s: 117 part/skeleton GLBs + 6 assemblies = 123 outputs, skipped=0.
- Manifest vs ASTRA baseline (`work/package/manifest.json`): 123/123 files,
  meshes/vertices/triangles identical, 0 mismatches.
- Structural (`glb_validate.validate_file`, checks 1–7 + multi-skin joint mapping):
  123/123 ok (incl. multi-rig Backpack/Tracking assemblies — per-mesh skins kept, no remap).
- Khronos (one node call, all files): 123 files, errors=0, warnings=0.
- Assemblies built 6/6 (complete sets); max influences kept = 12 (never clamped to 4).

## B. GUI fixture: `actor97/joel-pants.pak` from sp-common through app flow
- Search `joel-pants` → check leaf → `_collect`/`plan_pak_jobs` → origin
  `(sp-common.psarc, actor97/joel-pants.pak)` preserved exactly (D).
- `_do_export_assets`: staged pants (SHA-256
  `6f522dc69b1549e55e937f36fcf8b81d1361cd1674d7c17ad3ef462cad4e511f` = ASTRA copy)
  + auto `actor97/joel-skel.pak` from same archive; manifest `tloukit-export-manifest/1`
  with TOC paths, SHAs, skeleton reasons, LOD policy, converter rev, job id.
- Products: LOD0 7743/10822, LOD1 4338/5410, LOD2 1982/2164, LOD3 603/540
  (+ `skeletons/joel-skel.glb`); structural 5/5 ok; Khronos 5× 0/0.
- Blender (headless, `blender --background --python tests/blender_import_smoke.py -- <glb>`):
  PASS 5.2.2 on LOD0/1/2 (1 mesh, exact verts/polys, 3 UV layers, 893 vertex groups,
  893-bone `joel-skel_Armature`); 1 more bounded-skipped with explicit reason.
- Status Success; rows kept; `Output/Game/sp-common--<jobid>/` with
  `assets/GLB/**`, `reports/{export_manifest.json,validation.json,log.txt}`.

## C. Type matrix (point-extracts from sp-common + crafted)
- `joel-body.pak` / `joel-head.pak`: Supported (13 / 38 submeshes, LODs 0–3, all skinned).
- `joel-skel.pak`: Supported skeleton-only → `skeletons/joel-skel.glb`.
- `actor97/abby-collision-no-backpack.pak`: Unsupported (`no GEOMETRY_1`; raw extract only).
- Crafted `bad.pak`: Unsupported (magic, precise reason).
- `joel-t1-head.pak` staged alone: `Needs skeleton` (no file claimed, hint recorded).
- Cancel mid-export (`glb_export`, direct): `cancelled=True`, propagates.
- Re-export: unique `…--<jobid>` dirs, never silent overwrite (two GUI runs → two dirs).
- Mods: `joel-pants.pak` + `joel-skel.pak` in `Mods/Source` → `Output/Mods/mods--<jobid>/`, ok≥4.
  (Renamed copies lose the `joel-` prefix rule → honestly `Needs skeleton`; hint shown.)
- lod0-missing-under-lod0-policy path: implemented + unit shape covered by code review;
  not exercised on a real LOD0-less mesh (no such mesh among Joel PAKs — all have LOD0).

## Frozen bundle proof
- `TLOUKIT.exe --export-smoke <dir>` → `export_smoke.json`: ok true, pants SHA match,
  4 LOD + skeleton GLBs all ok (proves bundled numpy + converter + validator in EXE).
- Visible launches: catalog/index/export-button states/screenshots in `handoff/m3_*.png`;
  settings roundtrip incl. new `blender_path` key shape.

## Visible Ellie runs on common.psarc (new EXE, 2026-10-10)
- Game SHA-256 before/after: `d79b9204632d09af…` identical (nothing written to the game).
- arms+backpack+body, All LODs: dialog closes → progress + start line immediately;
  `ellie-skel.pak` auto-staged, 1074-bone match; arms/body LOD0–LOD3 (8 GLB) + skeleton GLB;
  terminal dialog `Partial, 9 GLB / 1 skipped`; log+manifest explain `(version=1, unknown=1)`
  and why no backpack GLB was generated. Output e.g. `Output/Game/common--<jobid>/`.
- head solo: `ellie-skel.pak` auto-included, 4 LOD + skeleton GLB, Success dialog.
- `base-male-collision.pak` (no GEOMETRY_1): Failed dialog, 0 GLB, report dir present.
- Blender 5.2.2 on run outputs: arms LOD0 (2 meshes, 13574v/24382p, 4 UV, 1074 groups/bones),
  head LOD0 (9 meshes, 20795v/33670p, 19 UV, 1074 groups/bones); no 4-clamp (12 influences
  retained per ASTRA checks; groups exact).
- Screenshots: `handoff/ellie_progress.png`, `ellie_finish_s1/s2/s3.png`, `ellie_final.png`,
  `handoff/fix_main.png`.

## Skipped / not claimed
- Blender on all 123 ASTRA GLBs (bounded: representatives import-tested; structural+Khronos on all).
- Texture/material conversion (M4); game load of any mod (separate stage E);
  geometry repack injector (no button, unchanged); PSARC repack.
