@echo off
setlocal
title AS-Core Predator Launcher

set "SCRIPT_DIR=%~dp0"
set "PS_SCRIPT=%SCRIPT_DIR%run.ps1"

if not exist "%PS_SCRIPT%" (
    echo [ERROR] No se encontro "%PS_SCRIPT%".
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] AS-Core finalizo con codigo %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
