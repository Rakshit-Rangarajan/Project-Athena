@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.11 or newer from https://www.python.org/downloads/ and rerun Setup.cmd.
  pause
  exit /b 1
)
py -3 -m app.setup %*
if errorlevel 1 pause
