@echo off
setlocal
cd /d "%~dp0"

set "PY="
if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else if exist "..\pyvideotrans\.venv\Scripts\python.exe" (
    set "PY=..\pyvideotrans\.venv\Scripts\python.exe"
)

if defined PY goto :check_deps

echo Premiere installation : creation de l'environnement et telechargement des dependances...
where uv >nul 2>nul
if %errorlevel%==0 (
    echo Utilisation de uv sync...
    uv sync
    if errorlevel 1 (
        echo Echec de l'installation via uv.
        pause
        exit /b 1
    )
    set "PY=.venv\Scripts\python.exe"
    goto :check_deps
)

set "SYS_PY="
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 --version >nul 2>nul && set "SYS_PY=py -3"
)
if not defined SYS_PY (
    where python >nul 2>nul
    if %errorlevel%==0 (
        python --version >nul 2>nul && set "SYS_PY=python"
    )
)
if not defined SYS_PY (
    echo Python 3.10+ introuvable. Installe Python depuis https://www.python.org/downloads/windows/
    pause
    exit /b 1
)

echo Creation de .venv avec %SYS_PY%...
%SYS_PY% -m venv .venv
if errorlevel 1 (
    echo Impossible de creer l'environnement virtuel .venv.
    pause
    exit /b 1
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo Echec du telechargement des dependances.
    pause
    exit /b 1
)

:check_deps
"%PY%" -c "import fastapi, faster_whisper, transformers, piper" >nul 2>nul
if errorlevel 1 (
    echo Dependances manquantes detectees : installation depuis requirements.txt...
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Echec de l'installation des dependances.
        pause
        exit /b 1
    )
)

echo Demarrage de Traducteur Video Multilingue...
"%PY%" app.py --open
if errorlevel 1 pause
