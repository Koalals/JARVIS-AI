@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" -c "import pathlib,dota_control; p=pathlib.Path(dota_control.__file__).resolve(); assert p == pathlib.Path('dota_control.py').resolve() and getattr(dota_control,'DOTA_VERSION',None)=='R5', 'Wrong Dota module'; print('DOTA R5 ACTIVE:',p)"
if errorlevel 1 goto fail
".venv\Scripts\python.exe" jarvis.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Dota R5 startup check failed. Verify the project folder and Dota dependencies.
pause
exit /b 1
