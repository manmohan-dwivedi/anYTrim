@echo off
rem Launch anYTrim with no console window.
rem pythonw.exe is the GUI build of Python -- same interpreter, no terminal.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo anYTrim is not set up yet.
  echo Run setup.ps1 first:  powershell -ExecutionPolicy Bypass -File setup.ps1
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m anytrim
