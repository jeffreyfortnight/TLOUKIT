@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   TLOUKIT - polnyy audit (Skeleton Audit Engine)
echo   Chast 1: vse skelety igry (~15-20 min)
echo   Chast 2: vse 1204 presetov (~4-6 ch, mozhno preryvat')
echo   Otchety: docs\evidence\audit_*.jsonl
echo ============================================
echo.
echo [1/2] Skelety...
src\.venv\Scripts\python.exe src\tools\audit_all_skeletons.py --out "docs\evidence\audit_skeletons_full.jsonl"
if errorlevel 1 echo    Vnimanie: est FAIL - smotri jsonl.
echo.
echo [2/2] Presety (dolgo; esli prervat' - zapusti snova, prodolzhit s togo zhe mesta)...
src\.venv\Scripts\python.exe src\tools\audit_presets.py --all --out "docs\evidence\audit_presets_full.jsonl"
echo.
echo === AUDIT ZAVERSHEN - skazhi agentu "audit gotov" ===
pause
