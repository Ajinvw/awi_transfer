@echo off
rem Start AWI Transfer from source. Add --demo for a simulated phone.
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo No .venv found. See README.md, "Run from source".
  exit /b 1
)
set "PYTHONPATH=%~dp0src"
"%~dp0.venv\Scripts\python.exe" -m awi_transfer_gui %*
