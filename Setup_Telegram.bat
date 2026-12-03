@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" -m pip install "Telethon==1.45.0"
if errorlevel 1 goto fail
".venv\Scripts\python.exe" telegram_callup.py
if errorlevel 1 goto fail
echo Setup finished. Start Jarvis as usual.
pause
exit /b 0
:fail
echo Setup incomplete. See the message above.
pause
exit /b 1
