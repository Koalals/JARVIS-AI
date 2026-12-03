@echo off
setlocal
set "JARVIS_R4_SOURCE=%~dp0"
echo Close all running Jarvis windows before installing.
echo Select your existing Jarvis folder in the dialog.
powershell.exe -NoProfile -STA -Command "$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Windows.Forms; $d=New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description='Select the existing Jarvis project folder (Start.bat and jarvis.py)'; $d.ShowNewFolderButton=$false; if($d.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK){exit 2}; $folder=$d.SelectedPath; $python=Join-Path $folder '.venv\Scripts\python.exe'; if(!(Test-Path -LiteralPath $python -PathType Leaf)){throw 'Choose the existing Jarvis project folder with .venv.'}; & $python (Join-Path $env:JARVIS_R4_SOURCE 'install_update.py') $folder; exit $LASTEXITCODE"
if errorlevel 1 (
  echo Update not installed. Check the message above and try again.
  pause
  exit /b 1
)
echo Open the installed Start_Dota_R4.bat from the selected Jarvis folder.
pause
exit /b 0
