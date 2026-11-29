@echo off
setlocal
cd /d "%~dp0"

call "%~dp0setup_env.bat"
if errorlevel 1 (
    echo.
    pause
    exit /b 1
)

call "%~dp0Installer_Bureau_Win11.bat" --ensure

echo Demarrage de Traducteur Video Multilingue...
"%PY%" app.py --open
if errorlevel 1 pause
