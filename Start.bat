@echo off
rem Startet den Forever DE-Sniper ohne Konsolenfenster (mit dem mitgelieferten Python im Ordner "python").
cd /d "%~dp0"
if exist "%~dp0python\pythonw.exe" (
  start "" "%~dp0python\pythonw.exe" "%~dp0de_sniper.pyw"
  exit /b
)
where pythonw >nul 2>nul && (start "" pythonw "%~dp0de_sniper.pyw" & exit /b)
echo Der Ordner "python" fehlt. Er gehoert zum Tool - bitte die ZIP komplett neu entpacken.
pause
