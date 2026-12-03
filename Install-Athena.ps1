[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$wheels = Join-Path $root 'runtime/wheels'
if (-not (Test-Path -LiteralPath $wheels -PathType Container)) {
    $wheels = Join-Path $root 'dist/windows-x64/wheels'
}
if (-not (Test-Path -LiteralPath $wheels -PathType Container)) {
    throw 'Open this script from the extracted Athena Office package.'
}

$pythonInstall = Join-Path $env:LOCALAPPDATA 'Programs/Python/Athena312'
$python = Join-Path $pythonInstall 'python.exe'
$launcher = Get-Command py.exe -ErrorAction SilentlyContinue
if ($launcher) {
    $existing = & $launcher.Source -3.12 -c 'import sys,sysconfig; print(sys.executable if sysconfig.get_platform()=="win-amd64" else "")' 2>$null
    if ($LASTEXITCODE -eq 0 -and $existing) { $python = $existing.Trim() }
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $installer = Join-Path $root 'runtime/python-3.12.10-amd64.exe'
    if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) {
        $installer = Join-Path $root 'dist/windows-x64/python-3.12.10-amd64.exe'
    }
    if ((Get-AuthenticodeSignature -LiteralPath $installer).Status -ne 'Valid') {
        throw 'The bundled Python installer signature could not be verified.'
    }
    $result = Start-Process -FilePath $installer -ArgumentList @(
        '/quiet','InstallAllUsers=0','PrependPath=0','Include_launcher=0',
        'Include_tcltk=1','Include_pip=1','Include_test=0',("TargetDir=`"$pythonInstall`"")
    ) -Wait -PassThru -WindowStyle Hidden
    if ($result.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw "Python setup failed (exit code $($result.ExitCode))."
    }
}

$venv = Join-Path $root '.venv'
$venvPython = Join-Path $venv 'Scripts/python.exe'
if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
    & $python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Athena Python environment.' }
}
& $venvPython -m pip install --disable-pip-version-check --no-index --find-links $wheels -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Offline dependency installation failed.' }
& $venvPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'The installed Python dependencies are inconsistent.' }
Write-Host 'Athena is ready. Open Start-Athena.cmd to launch the office workspace.'
