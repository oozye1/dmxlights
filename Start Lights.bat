@echo off
title DJ Lights - keep this window open
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Cannot find .venv\Scripts\python.exe
    echo This file must stay in the DMX LIGHTS folder.
    pause
    exit /b 1
)

netstat -ano | findstr /c:"127.0.0.1:8765 " | findstr LISTENING >nul
if not errorlevel 1 (
    echo The lights app is already running. Opening the control page.
    start "" http://127.0.0.1:8765/
    timeout /t 5 >nul
    exit /b 0
)

set "PYTHONPATH=%~dp0src"
".venv\Scripts\python.exe" -m dmxlights.launcher

echo.
echo The lights app has stopped. If you did not mean to stop it, read the message above,
echo then double-click Start Lights again.
pause
