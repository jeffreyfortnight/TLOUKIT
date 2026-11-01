> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# Format support matrix (honest status, no universal success)

Legend: `Implemented + tested` / `Implemented but unverified` / `Research needed` / `Unsupported`.
Each handler reports name, versions, ops, limits, checks, samples. Unknown files are saved raw, never marked converted.

| Adapter | Formats / versions | Extract | Export/convert | Inject / repack | Status | Evidence / limits |
|---|---|---|---|---|---|
| DSAR container | DSAR v? (magic `DSAR`, LZ4 type3, raw type0, pad type254) | list + point read + full stream | n/a (container) | n/a | Implemented + tested | shaders 1067/1067, sp-common 7885 names/53 joel, single joel-pants 1692720 B sha16 `6f522dc69b1549e5` OK; GDeflate type2 NOT met (would error honestly); steam.psarc 475 B TOC fails (Partial, investigated) |
| PSARC (PSAR v1.4) | PSAR 1.4, zlib blocks, manifest NUL-sep, MD5 paths | full archive + selected files, traversal-guarded, temp→final, counts/sizes verify | n/a | n/a (PSARC repack via ndarc proven externally 1067/1067 but NOT wired in app) | Implemented + tested (extract) | smoke `tests/smoke_psarc.py` PASS; reports manifest/validation/log per job |
| ND PAK inventory | TLOU2 PC magic 2681, GEOMETRY_1 v57, 192B submesh desc | census (res types, VRAM_DESC count, submeshes/LOD0) read-only | no GLB in M1 UI | no | Implemented + tested (inventory) | `pak_adapter.inventory` via vendored pak parser; 31 PAK load_sources OK |
| ND PAK → GLB export | TLOU2 `0xA79` / GEOMETRY_1 v57 / 192B desc, ASTRA rules + family rigs | n/a | parts per LOD + skeleton GLBs + complete-set assemblies | no | **Tested** | GUI flows: Joel 123/123 + Ellie arms/body/head (1074-bone rig auto-found, bone-count verified); Khronos 0/0; Blender 5.2.2 exact imports. Unsupported stays Unsupported: `(1,1)` skin flags (ellie-backpack, 246 zero-weight verts on bypass — no fabricated weights), non-LOD names, no-geometry PAKs, bad headers, missing skeletons. Neutral preview materials only (M4); assemblies only when complete |
| Skeleton/weights/UV | JOINT_HIERARCHY, skin up to 12 infl, TEXCOORD_0 | inspect (bones/roots/counts) | via ASTRA GLB (M3) | no | Implemented but unverified (in app) | joel-skel 893, player-backpack 246; no remap on mismatch (`bone index out of range`) |
| Texture decode | BC1/BC3/BC4/BC5/BC7 mip0 via texture2ddecoder; dict fallback fmt v1.56 (47 files) | payload point-read + PNG preview (scripts) | raw payload + PNG (scripts) | texture injection NOT in app | Implemented but unverified (in app) | Joel package: 175 PNG PASS, payloads 175 PASS, mapping 481 PASS; Y-flip INFERRED unresolved; in-app Texture/Material Browser = M4 (button disabled with reason) |
| Material refs | pMat→header(+272)→texDesc s48→aux vramHash→VRAM_DESC | inspect bindings (scripts) | mapping CSV/JSON (scripts) | no writer | Implemented but unverified (in app) | 1798 refs / 340 hashes; slotId/0x1B/0x1C/fetchMap/tail UNKNOWN; M4 browser pending |
| Animation / Audio | — | save raw if selected | no converter | no | Research needed | Shown as listed/extractable raw; never marked converted |
| GameModWriter (repack) | — | n/a | n/a | geometry/texture/PSARC repack | Unsupported (critical risk) | No button by design. Needs: copy-based round-trip (topology/names/pages/bones/LOD/materials), re-parse+re-export diff, game load test. Stages A–E in SPEC 15. |
| Other/unknown | *.* | save raw | no | no | Unsupported (as conversion) | Statuses `Unsupported/Unknown/Corrupt/Partial` with reason; file still saved if chosen |

Notes:
- 862/118 is STALE (see `research/joel_texture_validation/RECONCILIATION.md`); current: size-only 1758/40, gated 5-core 303/140 + 47/30 + 5.
- No `Success` on Partial/Cancelled. No 4-influence clamp. No LOD0-always-best. No first-texture-best. No screenshot/VRAM-capture as source.
- Offline: no CDN/telemetry/SDK. Licenses: see THIRD_PARTY_NOTICES.md (Low: no LICENSE found — local use, clarify before wide redistribution).
