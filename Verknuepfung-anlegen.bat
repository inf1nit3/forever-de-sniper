@echo off
rem Legt auf dem Desktop eine Verknuepfung "DE-Sniper" mit eigenem Icon an.
cd /d "%~dp0"
set "PY=%~dp0python\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0de_sniper.pyw" --verknuepfung
pause
