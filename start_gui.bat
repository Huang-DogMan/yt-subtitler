@echo off
cd /d "%~dp0"
set "PY=python"
set "PYW=pythonw"
%PY% -c "import sys; sys.exit(not (3, 11) <= sys.version_info < (3, 15))" >nul 2>&1 || (
    set "PY=py -3"
    set "PYW=pyw -3"
)
%PY% -c "import sys; sys.exit(not (3, 11) <= sys.version_info < (3, 15))" >nul 2>&1 || (
    echo yt-subtitler needs Python 3.11 to 3.14, which was not found on this computer.
    echo.
    echo 1. Search for Python 3.14 and download it from its official website.
    echo 2. In the installer, select "Add python.exe to PATH".
    echo 3. Start this file again.
    echo.
    pause
    exit /b 1
)
rem pythonw has no console to show errors in, so check here that the program loads.
%PY% -c "import gui"
if errorlevel 1 (
    pause
    exit /b 1
)
start "" %PYW% gui.py
