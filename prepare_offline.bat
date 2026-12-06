@echo off
rem Run ONCE on a machine with internet before copying the folder to a machine WITHOUT internet.
rem It downloads Flask into the "wheels" folder, and run.bat will install from there.
chcp 65001 >nul
cd /d "%~dp0"
set PY=python
where python >nul 2>nul || set PY=py
%PY% -m pip download -r requirements.txt -d wheels
if errorlevel 1 (
    echo Download failed. Check the internet connection.
    pause
    exit /b 1
)
echo Done. Copy the whole folder to the other machine and double click run.bat
pause
