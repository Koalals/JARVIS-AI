@echo off
setlocal
cd /d "%~dp0" || goto error
if not exist "requirements.txt" goto wrong_folder
if not exist "setup_model.py" goto wrong_folder
if not exist "jarvis.py" goto wrong_folder

rem Vosk provides a Windows x64 wheel. Use standard CPython 3.11-3.13.
set "CHECK_PY=import sys,sysconfig; sys.exit(0 if sys.version_info[:2] in ((3,11),(3,12),(3,13)) and sysconfig.get_platform() == 'win-amd64' and not sysconfig.get_config_var('Py_GIL_DISABLED') else 1)"
if exist ".venv\Scripts\python.exe" goto check_venv
if exist ".venv" goto bad_venv

set "PYTHON_EXE=python"
set "PYTHON_ARGS="
call :try_python
if not errorlevel 1 goto create_venv

set "PYTHON_EXE=py"
set "PYTHON_ARGS=-3.13"
call :try_python
if not errorlevel 1 goto create_venv
set "PYTHON_ARGS=-3.12"
call :try_python
if not errorlevel 1 goto create_venv
set "PYTHON_ARGS=-3.11"
call :try_python
if not errorlevel 1 goto create_venv

set "PYTHON_ARGS="
set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
call :try_python
if not errorlevel 1 goto create_venv
set "PYTHON_EXE=%ProgramFiles%\Python313\python.exe"
call :try_python
if not errorlevel 1 goto create_venv
set "PYTHON_EXE=python3"
call :try_python
if not errorlevel 1 goto create_venv

echo No supported Python interpreter found.
echo Standard 64-bit CPython 3.11, 3.12 or 3.13 is required.
echo Check Python PATH or its installation location.
echo.
where python 2>nul
where py 2>nul
goto error

:try_python
"%PYTHON_EXE%" %PYTHON_ARGS% -c "%CHECK_PY%" >nul 2>&1
exit /b %errorlevel%

:create_venv
echo Creating virtual environment...
"%PYTHON_EXE%" %PYTHON_ARGS% --version
"%PYTHON_EXE%" %PYTHON_ARGS% -m venv .venv
if errorlevel 1 goto error

:check_venv
".venv\Scripts\python.exe" -c "%CHECK_PY%"
if errorlevel 1 goto bad_venv
echo Using:
".venv\Scripts\python.exe" --version
".venv\Scripts\python.exe" -m pip --version
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m ensurepip --upgrade
  if errorlevel 1 goto error
)

echo Installing dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error

echo Checking imports...
".venv\Scripts\python.exe" -c "import tkinter, ttkbootstrap, vosk, sounddevice, win32com.client; print('Imports OK')"
if errorlevel 1 goto error

echo Installing Russian speech recognition model...
".venv\Scripts\python.exe" setup_model.py
if errorlevel 1 goto error
echo.
echo Setup complete. Run Start.bat.
pause
exit /b 0

:wrong_folder
echo Copy Setup.bat into the extracted Jarvis_clean folder, next to jarvis.py and Start.bat.
goto error

:bad_venv
echo Existing .venv is incomplete or incompatible.
echo Rename the .venv folder to .venv_old, then run Setup.bat again.
goto error

:error
echo.
echo Setup failed. Please send a screenshot of the errors above.
pause
exit /b 1
