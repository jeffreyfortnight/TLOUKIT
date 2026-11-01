> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# Test data map (real game sources, no manual PSARC hunting by user)

Game root (auto): `C:\Games\The Last of Us - Part II Remastered\build\pc\main` (how=auto; 40 PSARC in root, 100 recursive; Mods excluded — `Mods/` absent today, rule stays case-insensitive).
Version: unknown (exe-probe method recorded in app log; no invented `1.6.10721.0105` constant).
Method: `game_locator.detect_root` best-effort + Browse fallback; no full-disk scan without consent.

## Minimal end-to-end set (checked in, small + targeted)

| Purpose | Archive | Inner | Bytes / entries | Hash / markers | Why |
|---|---|---|---|---|---|
| Full Extract Archive test (fast) | `build/pc/main/shaders.psarc` | (all) | 6721710 B, 1068 TOC entries → 1067 files + manifest | extract 1067/1067, 8235614 B, 0 errors (smoke 2026-10-09) | Smallest real multi-file archive; matches external ndarc 1067/1067 reference |
| Selected-file + Joel proof (no 21 GB unpack) | `build/pc/main/sp-common.psarc` | `actor97/joel-pants.pak` | PSARC 21342874463 B / 7886 entries (7885 names); inner 1692720 B | inner sha256 starts `6f522dc69b1549e5…` = ASTRA copy = Joel package | Proves lazy index + point read; 53 `joel` hits, 31 `actor97/joel-*.pak` = ASTRA |
| Texture dictionaries (no binary ship) | `sp-common.psarc` → `texturedict3/sp-common-dict[-1..8].pak + sp-common-dict.pak`; `common.psarc` (4987403574 B / 2461 entries) → `texturedict3/common-dict[-1].pak + common-dict.pak` | e.g. head BaseColor 2048 via `sp-common-dict-3.pak` base 1169344 | 1.3–2.0 GB each; 47 files / 47955 hashes indexed | Full maps live here, not only in mesh PAK (Joel: 1758 size-upgrades) | Architecture reads single payloads via base+off (no full unpack); payloads vendored per-hash in Joel package |
| Negative / edge | `build/pc/main/steam.psarc` | n/a | 475 B | TOC fails (`list index out of range`) → status Partial, honest error | Proves no fake Success on odd files |
| ASTRA baseline | `ASTRA ULTRA HIGH OUTPUT/work/ASTRA_source/actor97/` | 31 PAK (128603872 B total per prior audit) | manifest-driven (123 GLB) | Regression truth; `load_sources` 31/13 OK | Never modified; outputs to `TLOUKIT_Data` |

## Sources excluded
- Any path with component `mods` (case-insensitive) excluded from Game table (today: no `Mods/` dir; earlier `Mods\ellie_nude_empty.psarc` 130019785 B was excluded the same way).
- 21 GB / 5 GB / 2 GB binaries: size+TOC+live reads only, no full SHA (documented, not hidden).

## How to re-verify
- `python tests/smoke_psarc.py` (shaders 1067/1067; sp-common names 7885/53 joel; single joel-pants hash match).
- In app: Game mode → expand `shaders.psarc` (lazy) → Extract Archive → check `Output/Game/shaders--<id>/reports/{manifest,validation.json,log.txt}` → Open Output.
- Then: expand `sp-common.psarc` → select `actor97/joel-pants.pak` → Extract Selected Files → compare size/SHA above.
