# Create the virtual environment and install Audible Renamer with dev deps.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Write-Host ""
Write-Host "Done. Start the app with run_gui.bat or:"
Write-Host "  .\.venv\Scripts\audible-renamer.exe"
