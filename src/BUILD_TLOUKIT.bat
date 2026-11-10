@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.12 -m venv .venv
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
if errorlevel 1 goto fail
rem Build into a fresh dist_/build_ pair. --clean and reusing an existing dist
rem both fail on the removal guard; -noconfirm must never touch a working build.
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HHmm"') do set "STAMP=%%i"
set "DIST=dist_%STAMP%"
set "WORK=build_%STAMP%"
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --distpath "%DIST%" --workpath "%WORK%" TLOUKIT.spec
if errorlevel 1 goto fail
echo Ready: %~dp0%DIST%\TLOUKIT\TLOUKIT.exe
echo Next: back up the current exe to backups\, copy the new exe to the project root, restart the app.
exit /b 0
:fail
echo Build failed. See the error above. Python 3.12 x64 and internet for dependencies are required.
exit /b 1
