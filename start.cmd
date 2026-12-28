@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install.bat first to create the local Python environment.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m mediadhob %*
