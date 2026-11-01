@echo off
setlocal
cd /d "%~dp0"
echo ============================================================
echo   TLOUKIT: polnyy audit vseh 1208 presetov (FINALNYI kod 31.10:
echo   kity + fix ambiguiteta skeletov + cloth iz dannyh igry)
echo   Prognoz: neskol'ko chasov. Mozhno preryvat':
echo   zapustite etot fail snova - prodolzhit s togo zhe mesta.
echo   Otchet: docs\evidence\audit_presets_full_v2.jsonl
echo ============================================================
src\.venv\Scripts\python.exe src\tools\audit_presets.py --all --out "docs\evidence\audit_presets_full_v2.jsonl"
echo.
echo === AUDIT ZAVERSHEN - skazhite agentu "audit gotov" ===
pause
