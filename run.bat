@echo off
rem inbook - double click to start (ASCII only on purpose: Arabic text inside .bat files can make the window close by itself)
chcp 65001 >nul
set PYTHONUTF8=1
set KMP_DUPLICATE_LIB_OK=TRUE
title inbook
cd /d "%~dp0"

set PY=python
where python >nul 2>nul || set PY=py
where %PY% >nul 2>nul
if errorlevel 1 goto no_python

rem install Flask (the only library needed)
%PY% -m pip install -q -r requirements.txt
if errorlevel 1 goto no_flask

%PY% app.py
echo.
echo The server stopped. Read the messages above to see why.
pause
exit /b 0

:no_python
echo Python is not installed. Install it from https://www.python.org/downloads
echo and tick "Add Python to PATH", then double click this file again.
pause
exit /b 1
:no_flask
echo Could not install Flask. Check the internet connection.
pause
exit /b 1
