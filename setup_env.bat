@echo off
REM Prepare ou installe Python + dependances dans .venv et definit la variable PY.
set "PY="

if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
    goto :verify_deps
)
if exist "..\pyvideotrans\.venv\Scripts\python.exe" (
    set "PY=..\pyvideotrans\.venv\Scripts\python.exe"
    goto :verify_deps
)

echo.
echo === Configuration initiale de Traducteur Video ===
echo.

call :find_uv
if defined UV_EXE goto :install_with_uv

call :find_python
if defined SYS_PY goto :install_with_pip

echo [!] Python 3.10+ n'est pas encore installe sur cet ordinateur.
echo.
choice /c ON /n /m "Voulez-vous installer automatiquement Python et toutes les dependances maintenant ? (O = Oui / N = Non) : "
if errorlevel 2 (
    echo Installation annulee. Vous pouvez installer Python depuis https://www.python.org/downloads/windows/
    exit /b 1
)

where winget >nul 2>nul
if %errorlevel%==0 (
    echo.
    echo Telechargement et installation de Python 3.11 via Windows (winget)...
    winget install -e --id Python.Python.3.11 --accept-package-agreements --accept-source-agreements
    call :find_python
    if defined SYS_PY goto :install_with_pip
)

echo.
echo Tentative d'installation automatique via uv (Python + dependances)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
call :find_uv
if defined UV_EXE (
    "%UV_EXE%" python install 3.10
    goto :install_with_uv
)

echo.
echo Impossible d'installer Python automatiquement.
echo Ouverture de la page officielle de telechargement Python...
start "" "https://www.python.org/downloads/windows/"
echo Installez Python 3.10 ou 3.11 (en cochant "Add Python to PATH"), puis relancez ce script.
exit /b 1

:install_with_uv
echo Installation des dependances du projet via uv...
"%UV_EXE%" sync
if errorlevel 1 (
    echo Echec de l'installation via uv.
    exit /b 1
)
set "PY=.venv\Scripts\python.exe"
goto :verify_deps

:install_with_pip
echo Creation de l'environnement virtuel .venv avec %SYS_PY%...
%SYS_PY% -m venv .venv
if errorlevel 1 (
    echo Impossible de creer .venv.
    exit /b 1
)
set "PY=.venv\Scripts\python.exe"
echo Telechargement et installation des dependances (cela peut prendre quelques minutes)...
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo Echec du telechargement des dependances.
    exit /b 1
)

:verify_deps
"%PY%" -c "import fastapi, faster_whisper, transformers, piper" >nul 2>nul
if errorlevel 1 (
    echo Dependances manquantes detectees : installation depuis requirements.txt...
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Echec de l'installation des dependances.
        exit /b 1
    )
)
exit /b 0

:find_uv
set "UV_EXE="
for /f "delims=" %%I in ('where uv 2^>nul') do (
    if not defined UV_EXE set "UV_EXE=%%I"
)
if not defined UV_EXE if exist "%USERPROFILE%\.local\bin\uv.exe" (
    set "UV_EXE=%USERPROFILE%\.local\bin\uv.exe"
)
exit /b 0

:find_python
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
    for %%V in (Python312 Python311 Python310) do (
        if not defined SYS_PY if exist "%LOCALAPPDATA%\Programs\Python\%%V\python.exe" (
            set "SYS_PY=%LOCALAPPDATA%\Programs\Python\%%V\python.exe"
        )
    )
)
exit /b 0
