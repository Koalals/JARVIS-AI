@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements-dota.txt
if errorlevel 1 goto error
".venv\Scripts\python.exe" dota_check.py
if errorlevel 1 goto error
echo Dota dependencies installed. Restart Jarvis.
pause
exit /b 0
:error
echo Installation failed. See the messages above.
pause
exit /b 1
