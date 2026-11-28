# Start the AWI Transfer desktop app from source. Pass --demo for a simulated phone.
$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No .venv found. See README.md, 'Run the app'." }
$env:PYTHONPATH = Join-Path $PSScriptRoot "src"
& $python -m awi_transfer_gui @args
exit $LASTEXITCODE
