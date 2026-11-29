@echo off
setlocal
cd /d "%~dp0"

echo === Installation de Traducteur Video sur Windows 11 ===

set "PY="
if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else if exist "..\pyvideotrans\.venv\Scripts\python.exe" (
    set "PY=..\pyvideotrans\.venv\Scripts\python.exe"
)

if not defined PY (
    where uv >nul 2>nul
    if %errorlevel%==0 (
        echo Installation des dependances avec uv...
        uv sync
        if errorlevel 1 goto :err
        set "PY=.venv\Scripts\python.exe"
    ) else (
        set "SYS_PY="
        where py >nul 2>nul && (py -3 --version >nul 2>nul && set "SYS_PY=py -3")
        if not defined SYS_PY (
            where python >nul 2>nul && (python --version >nul 2>nul && set "SYS_PY=python")
        )
        if not defined SYS_PY (
            echo Python 3.10+ introuvable. Installe Python depuis https://www.python.org/downloads/windows/
            goto :err
        )
        echo Creation de .venv et installation des dependances...
        %SYS_PY% -m venv .venv || goto :err
        set "PY=.venv\Scripts\python.exe"
        "%PY%" -m pip install --upgrade pip
        "%PY%" -m pip install -r requirements.txt || goto :err
    )
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "$desktop = [Environment]::GetFolderPath('Desktop'); if (-not $desktop) { throw 'Bureau Windows introuvable' }; $lnkPath = Join-Path $desktop 'Traducteur Video.lnk'; $ws = New-Object -ComObject WScript.Shell; $sc = $ws.CreateShortcut($lnkPath); $sc.TargetPath = '%~dp0Lancer_Traducteur.bat'; $sc.WorkingDirectory = '%~dp0'; $sc.IconLocation = '%~dp0static\app.ico'; $sc.Description = 'Traducteur Video Multilingue Local'; $sc.Save(); Write-Output ('Raccourci cree : ' + $lnkPath)"
if errorlevel 1 goto :err

echo.
echo Installation terminee ! Double-clique sur "Traducteur Video" sur ton Bureau pour lancer l'application.
if /i not "%~1"=="--no-pause" pause
exit /b 0

:err
echo.
echo Une erreur est survenue pendant l'installation.
if /i not "%~1"=="--no-pause" pause
exit /b 1
