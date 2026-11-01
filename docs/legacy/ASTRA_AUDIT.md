> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# ASTRA audit — verified facts (2026-10-09)

Source: `ASTRA ULTRA HIGH OUTPUT/` (unpacked) + `ASTRA ULTRA HIGH OUTPUT.zip` 283710521 B. Originals untouched.

## Inventory
- `work/ASTRA_source/actor97/`: 31 `.pak` Joel (see manifest). Total-source run confirms 31 assets.
- `work/package/`: `models/` 6 assembled LOD0 (Default, Backpack, T1_Hospital, T1_Patrol, T1_Swim, Tracking),
  `parts/LOD0..3` (29/… per LOD0), `skeletons/`, `previews/`, `reports/`, `tools/`, `manifest.json`,
  `START_HERE_RU.md`, `ASTRA_AGENT_GUIDE_RU.md`, `IMPORT_COLLECTIONS.py`, `checksums.sha256`.
- `work/package/reports/`: `khronos_validation.json` (1119452 B), `roundtrip_validation.json` (37361 B),
  `source_audit.json` (1187927 B), `source_bind_matrices.json` (2361160 B), `research_versions.json` (699 B).
- `work/research/`: `README_gabe.md` (9580 B, Noesis plugin notes), `nd_pak.bt` (59390 B, 010 template),
  `fmt_nd_pak.py` / `fmt_nd_pak_gabe.py` (Noesis plugins, v1.53 / v1.56), `pak_inventory.json` (322227 B),
  `joel-skel.pak.bones.json`, `blender_gltf_*.py`, `gltf-validator` (npm 2.0.0-dev.3.10 tgz 110015 B).
- `work/`: `astra_convert.py`, `check_roundtrip.py`, `inspect_pak.py`, `probe.py`, `render_previews.py`,
  `validate_glb.cjs`, `package_outputs.py`.
- `work/converted/`: `source_audit.json`.

## Proven numbers (from real files, not hand-copied)
- 123 GLB, 31 PAK, 444 source submeshes, ~1.016M source vertices (per START_HERE_RU; manifest is source of truth at runtime).
- `astra_convert.load_sources(actor97)` just ran: **31 assets, 13 skeletons** (per-PAK mesh/LOD0 counts logged, e.g.
  joel-body 13/4, joel-head 38/12, joel-pants 4/1, joel-skel 0/0 skeleton-only). No sources modified.
- Skeletons: `joel-skel.pak` 893 bones (`root`, `root_helper`); cloth PAKs own hierarchies 26–295;
  `joel-player-backpack-jacket-cloth-skel.pak` 246 bones. Bonded only by `bone_count == len(names)`;
  wrong skeleton gives `bone index out of range` (README_gabe) — no silent remap.
- Weights: up to 12 influences/vertex preserved as float32 (per START_HERE_RU; ASTRA code path keeps JOINTS_n/WEIGHTS_n).
- Khronos glTF Validator 2.0.0-dev.3.10: 123 GLB, 0 errors, 0 warnings (per START_HERE_RU; `tools/validate_glb.cjs` via local Node).
- Geometry precision (per START_HERE_RU): pos error ~5.96e-10, normals ~2.98e-10, bind matrices ~1.46e-10 max, weight sums ~8.88e-16.
  Blender import reported clean by user observation; ASTRA checks pass; Blender re-export NOT proven here.

## Converter
- `tools/astra_convert.py "ASTRA_source/actor97" "<out>"` → GLB Formal (geometry/skin/UV, neutral `_preview` materials, NO textures).
- `tools/check_roundtrip.py "<out>" "ASTRA_source/actor97"` → `reports/roundtrip_validation.json`.
- `node tools/validate_glb.cjs "<out>"` → `reports/khronos_validation.json` (needs local Node, offline).
- Deps: Python 3.9+NumPy (verified here: Python 3.10.11 load_sources OK). Blender/Noesis NOT needed for conversion.
- Limits: materials neutral, textures not converted (see Joel validation package for texture path);
  LOD kept separate (140/114/101/89 meshes LOD0..3 per guide); no geometry injection.

## Key README warning (do not invert)
- `README_gabe.md`: Noesis plugin supports TLOU2 **extraction + texture injection only**;
  TLOU1 extraction only; Uncharted 4 fullest. Texture extraction ≠ geometry injection for TLOU2 Remastered.
  `nd_pak.bt` path `Page->GEOMETRY_1->Item->Geometry->SubmeshDescs->Material/TexHeaders` is for manual study.

## What to reuse
- `astra_convert.py` as-is (M3 GlbExporter/ModelAdapter) — do NOT rewrite working geometry path.
- `manifest.json` as runtime truth (counts read programmatically, never hard-coded).
- `nd_pak.bt` + `README_gabe.md` as research refs (vendored paths in Joel package).
- ASTRA set as immutable regression resource; test outputs go to `TLOUKIT_Data`, never into ASTRA or game.

## Texture/material baseline (from Joel validation, not re-run here)
- `research/joel_texture_validation/` is current truth: 1798 unique refs (31 PAK), 340 hashes;
  size-only 1758/40; gated 5-core 303/140 accepted, 47/30 diverged + 5 true-64; 862/118 STALE.
- Full maps often in `texturedict3/*.pak` inside `sp-common.psarc`/`common.psarc` (dict fallback fmt v1.56,
  base from page table, 47 files/47955 hashes). App must index/read single resources without full unpack (M1 does).
- Head BaseColor 2048 BC1 (`sp-common-dict-3.pak`), Normals BC5 OpenGL Y-flip INFERRED (unresolved final),
  jacket Normal BC1 kept, masks separate, alpha MASK for hair/beard/eyelashes.
