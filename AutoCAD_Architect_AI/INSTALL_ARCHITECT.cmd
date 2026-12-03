@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist "..\mark2_services.py" goto wrongfolder
if not exist "..\.venv\Scripts\python.exe" goto wrongfolder
echo Close JARVIS before installing ARCHITECT.
"..\.venv\Scripts\python.exe" "%~dp0install_architect.py"
if errorlevel 1 goto failed
echo.
echo SUCCESS. Start JARVIS normally and select ARCHITECT.
pause
exit /b 0
:wrongfolder
echo Put the AutoCAD_Architect_AI folder directly into the JARVIS MARK II folder.
echo It must be next to Start_AI_Local.bat, mark2_services.py and .venv.
:failed
echo Installation not completed. Read the message above.
pause
exit /b 1
