@echo off
setlocal
pushd "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Run Install-Athena.ps1 first.
    popd
    exit /b 1
)
".venv\Scripts\pythonw.exe" -m companion.office_windows %*
set "ATHENA_EXIT=%errorlevel%"
popd
exit /b %ATHENA_EXIT%
