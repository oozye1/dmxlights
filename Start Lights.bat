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

echo Starting the lights...
echo.
echo   Keep this window open. Closing it stops the lights.
echo   To quit: press Ctrl+C in this window.
echo.

set "PYTHONPATH=%~dp0src"
rem open the control page once the app has had a moment to start
start "" /b cmd /c "ping -n 4 127.0.0.1 >nul & start http://127.0.0.1:8765/"
".venv\Scripts\python.exe" -m dmxlights run

echo.
echo The lights app has stopped. If you did not mean to stop it, read the message above,
echo then double-click Start Lights again.
pause
