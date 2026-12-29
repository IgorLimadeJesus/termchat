$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$buildPython = Join-Path $PSScriptRoot '.venv-build\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $buildPython)) {
    python -m venv (Join-Path $PSScriptRoot '.venv-build')
}
& $buildPython -m pip install 'pyinstaller==6.22.3'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $buildPython -m PyInstaller --onefile --console --clean --noconfirm --name TermChat client_windows.py
exit $LASTEXITCODE
