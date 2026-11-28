@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else if exist "..\pyvideotrans\.venv\Scripts\python.exe" (
    set "PY=..\pyvideotrans\.venv\Scripts\python.exe"
) else (
    set "PY=python"
)

echo Demarrage de Traducteur Video EN -^> FR...
"%PY%" app.py --open
pause
