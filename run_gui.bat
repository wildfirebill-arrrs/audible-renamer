@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m audible_renamer
) else (
    start "" pythonw -m audible_renamer
)
