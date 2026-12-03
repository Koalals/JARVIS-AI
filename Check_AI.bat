@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" jarvis_ai.py --diagnose
if errorlevel 1 goto fail
pause
exit /b 0
:fail
echo Ollama check failed. See the message above and ai_debug.json if present.
pause
exit /b 1
