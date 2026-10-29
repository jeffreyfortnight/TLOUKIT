# Required-scenario results (2026-10-13, target Windows PC, real data)

Blender 5.2.2 LTS (Steam). Game PSARC reads only; mod PSARC SHA unchanged
(`e83dcb87…`). All GUI logic driven through the real `Main` window object
(offscreen Qt: same widgets/signals/jobs, no pixels) plus one short
self-closing visible run with widget-grab screenshots.

## 1. Checkbox responsiveness on large PSARC (bin.psarc, 8004 entries)

Expanded to 8004 leaves; each op timed around `setCheckState` + event pump:

- single leaf check — 0.30 s; `_collect` returns exactly 1 path; export stays
  disabled for the non-PAK leaf (honest gating);
- whole-root check (8004 files) — 0.39 s, compact root (no key expansion);
- uncheck under checked root (exclusion) — 0.30 s; `_collect` expands to 8003
  only at action time;
- folder check (`dc1/`, 8004 files) — 0.40 s; index `assert_consistent` passes.
- uncheck whole root afterwards — clean.

## 2. State persistence after restart

Whole `sp-common.psarc` + one exclusion saved as 0 explicit / 1 whole /
1 excluded (`unchecked` key); after restart the root shows Partial, the
excluded leaf unchecked, siblings checked. Explicit single-leaf selections
restore identically.

## 3. Export of the screenshot-20 PAKs

`joel-backpack/body/hair-cloth/head` from `sp-common.psarc`, `lod0` (as in the
user job): 5 GLBs (4 LOD0 parts + skeleton), manifest with provenance,
result Success. In-job Blender smoke then reported Failed — correctly — because
of the head submeshes below (§6); the export itself is complete.

## 4. Blender smoke per LOD0 from different PAKs

New sampler covers distinct source PAKs first (verified: 6/6 mod PAKs, 8/8
checks). Per-file results:

| LOD0 GLB | meshes | verts | UV | bones | position_ok | max err |
|---|---:|---:|---:|---:|:---:|---:|
| joel-backpack | 3 | 16098 | 8 | 893 | true | 4.8e-07 |
| joel-body | 4 | 18805 | 10 | 893 | true | 4.8e-07 |
| joel-hair-cloth | 10 | 34133 | 27 | 214¹ | true | 7.2e-07 |
| joel-head | 12 | 32986 | 26 | 893 | **false** | 6.0e-07² |

¹ part-specific cloth rig (same-archive rule working). ² overall flag false
because of two count-mismatched submeshes; all comparable verts ≤6e-07.

## 5. Full Joel assembly + reimport

Staged body/pants/head/jacket-nocloth/hair-cloth + skel: export Success (22
GLBs), `models/Joel_Default_LOD0.glb` built (29 meshes, 104614 verts).
Reimport: 29 meshes, 2 armatures (893 + 214), 103998 verts
(delta exactly the 616 compacted head verts); 27/29 submeshes exact
(max ~7e-07); the same 2 honest flags as §4. Incomplete 4-part sets are
reported as components, never as a complete character.

## 6. Neutral pose / UV / skeleton / weights — per-submesh verdict

- UV layers present on every part GLB (8/10/27/26); vertex groups carry full
  bone counts (893, 214 cloth); armatures match (893 expected joints).
- 25/27 head+assembly submeshes exact to ~7e-07 in Blender world space.
- `joel-head.pak` submeshes **9** (`…shader8_merged_partition0`) and **10**
  (`…_partition1`): GLB stores 8444/3195 POSITION verts, triangles reference
  8137/2886 (source index holds one out-of-range entry + unreferenced verts);
  Blender compacts on import. Nearest-vertex proof: all kept verts within
  **4.8e-07** of GLB data — geometry correct. Evaluated (deformed) comparison
  shifts ≤0.08 only here, localized to head/neck-helper bones (guessed bind
  pose residuals). The checker names exactly these two submeshes; nothing is
  masked by nonzero totals.

## 7. `.blend` export + reopen

`joel-body` material export ok=4; `export_blend` Partial (2 images skipped,
honest), geometry report PASS 4/4 LODs; `scene.blend` published atomically
(previous scene retained on failure by design). Reopened in Blender 5.2.2:
13 source-tagged meshes, 35710 verts, 4×893 armatures, 24 images.

## 8. Visible run

Self-closing run (~10 s): pre-expanded Game tree, leaf/root/exclusion clicks,
search filter, rich completion dialog on the real assembly job (Success 5/23,
assembly-completeness section). Widget-grab screenshots: `v2_exclusion.png`,
`v2_search.png`, `v2_completion_dialog.png`, `v2_final.png`.
