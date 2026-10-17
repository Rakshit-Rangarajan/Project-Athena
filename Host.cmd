@echo off
cd /d "%~dp0"
py -3 -m app.host %*
if errorlevel 1 pause
