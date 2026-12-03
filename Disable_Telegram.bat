@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" telegram_callup.py --disable
if errorlevel 1 goto fail
pause
exit /b 0
:fail
echo Could not disable automatically. Revoke the session in Telegram Settings - Devices.
pause
exit /b 1
