@echo off
setlocal
pushd "%~dp0"
if /I "%~1"=="--installed" if not defined ASSISTANT_DATA_DIR set "ASSISTANT_DATA_DIR=%LOCALAPPDATA%\AthenaOffice\data"
if not exist ".venv\Scripts\python.exe" (
    echo Run Install-Athena.ps1 first.
    popd
    exit /b 1
)
set "ATHENA_OPEN_BROWSER=1"
".venv\Scripts\python.exe" -m app.web
set "ATHENA_EXIT=%errorlevel%"
popd
exit /b %ATHENA_EXIT%
