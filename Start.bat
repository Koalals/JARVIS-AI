@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" jarvis.py
if errorlevel 1 (
  echo Jarvis stopped with an error. Check jarvis.log and this console.
  pause
  exit /b 1
)
