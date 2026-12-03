@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" -c "import jarvis_ai; print('JARVIS AI', jarvis_ai.VERSION)"
if errorlevel 1 goto fail
".venv\Scripts\python.exe" ultron_start.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Jarvis AI Local failed. Check the message above.
pause
exit /b 1
