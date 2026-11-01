> Исторический документ из входного ZIP. Его PASS не является результатом текущей проверки. Актуальные результаты: ../archive/2026-10/TEST_RESULTS.md.

# Milestones (realistic, app stays runnable after each)

- M0 Audit — DONE (this stage): ASTRA inventory + converter run (31/13), tools audit, TEST_DATA_MAP
  (shaders 1067/1067 + sp-common point read hash match), docs + matrix + repack risk logged. No 862/118.
- M1 Shell + index — DONE (this stage): PySide6 dark RU/EN, Game|Mods (mods excluded), auto-detect+Browse,
  lazy tree, search/filters, tri-state select, details, log/progress/cancel, Output open, cache clears,
  settings persist, portable EXE + RUN/BUILD bat. No UI-thread long work.
- M2 Reliable extract — DONE (this stage, minimal): Extract Archive + Extract Selected (streaming, traversal guard,
  temp→final, counts/verify, manifest/validation/log, Partial not Success). Proven on shaders + joel-pants.
- M3 ASTRA GLB export + preview — DONE 2026-10-10 (converter + GUI wiring + validation):
  Export Assets dialog (PAK list, LOD all/LOD0, skeleton hints, Blender picker), point-staging
  (no full PSARC unpack), Temp/Jobs staging, Output assets+reports, structural+Khronos+Blender
  validation, manifest v1, cancel/status contract; 123/123 regression identical; Blender 5.2.2 PASS.
  Preview cache + character-set auto-build remain future work; repack injector still out.
- M4 Texture/Material Browser — NEXT: dict-aware point reads (base+off, no full unpack), native meta/mips/format,
  material→texture→archive mapping (reuse Joel 1758/303 logic), PNG preview + raw payload save, missing-refs report.
  Y-flip stays INFERRED until light test. No channel packing without evidence.
- M5 Other resources — backlog: per-type adapters (anim/audio/…) with matrix + tests; unknown stays raw+Unsupported.
- M6 Repack / Blender bridge — RISK, no button: copy-based round-trip stages A–E (SPEC 15), names/pages/bones/LOD/materials,
  re-parse diff, game load test. Texture injection (TLOU2, per README_gabe) before geometry; never claim from Uncharted rules.
- M7 Packaging/regression — per change: tests + smoke + keep last working EXE; clean-install + offline-run checks;
  user guide (open game, select, export, clear cache, find results).
