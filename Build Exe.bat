@echo off
rem Rebuilds "DJ Lights.exe" after the software changes. Needs internet the first time.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install --quiet pyinstaller || goto :failed
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --console ^
  --name "DJ Lights" --paths src ^
  --add-data "%~dp0profiles;profiles" ^
  --add-data "%~dp0src\dmxlights\web\static;dmxlights\web\static" ^
  --collect-all pyaudiowpatch --collect-all ftd2xx --collect-submodules uvicorn ^
  --distpath "%~dp0." --workpath build --specpath build ^
  packaging\dj_lights.py || goto :failed
echo.
echo Built "DJ Lights.exe" in this folder.
exit /b 0
:failed
echo.
echo BUILD FAILED - see the messages above.
exit /b 1
