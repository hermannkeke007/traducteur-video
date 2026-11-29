@echo off
setlocal
cd /d "%~dp0"

if /i "%~1"=="--ensure" goto :ensure_shortcut

echo === Installation de Traducteur Video sur Windows 11 ===

call "%~dp0setup_env.bat"
if errorlevel 1 goto :err

:ensure_shortcut
powershell -NoProfile -ExecutionPolicy Bypass -Command "$desktop = [Environment]::GetFolderPath('Desktop'); if (-not $desktop) { throw 'Bureau Windows introuvable' }; $lnkPath = Join-Path $desktop 'Traducteur Video.lnk'; if ('%~1' -eq '--ensure' -and (Test-Path $lnkPath)) { exit 0 }; $ws = New-Object -ComObject WScript.Shell; $sc = $ws.CreateShortcut($lnkPath); $sc.TargetPath = '%~dp0Lancer_Traducteur.bat'; $sc.WorkingDirectory = '%~dp0'; $sc.IconLocation = '%~dp0static\app.ico'; $sc.Description = 'Traducteur Video Multilingue Local'; $sc.Save(); Write-Output ('Raccourci cree : ' + $lnkPath)"
if errorlevel 1 goto :err

if /i "%~1"=="--ensure" exit /b 0

echo.
echo Installation terminee ! Double-clique sur "Traducteur Video" sur ton Bureau pour lancer l'application.
if /i not "%~1"=="--no-pause" pause
exit /b 0

:err
if /i "%~1"=="--ensure" exit /b 0
echo.
echo Une erreur est survenue pendant l'installation.
if /i not "%~1"=="--no-pause" pause
exit /b 1
