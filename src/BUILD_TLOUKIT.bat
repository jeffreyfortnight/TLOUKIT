@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.12 -m venv .venv
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean TLOUKIT.spec
if errorlevel 1 goto fail
echo Ready: %~dp0dist\TLOUKIT\TLOUKIT.exe
pause
exit /b 0
:fail
echo Build failed. See the error above. Python 3.12 x64 and internet for dependencies are required.
pause
exit /b 1
