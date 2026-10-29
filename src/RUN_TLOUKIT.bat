@echo off
setlocal
cd /d "%~dp0"
if exist "TLOUKIT.exe" (start "" "TLOUKIT.exe" & exit /b)
if exist "dist\TLOUKIT\TLOUKIT.exe" (start "" "dist\TLOUKIT\TLOUKIT.exe" & exit /b)
if exist ".venv\Scripts\pythonw.exe" (start "" ".venv\Scripts\pythonw.exe" "app\main.py" & exit /b)
echo Source package: run BUILD_TLOUKIT.bat first, or install requirements and run app\main.py.
pause
