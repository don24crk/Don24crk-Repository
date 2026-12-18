@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title don24crks 2D Jump n Run Maker - EXE Builder
cd /d "%~dp0"

rem Immer zuerst die reparierte Maker-Version verwenden.
set "SCRIPT_NAME=don24crk_maker_fixed.py"
if not exist "%~dp0%SCRIPT_NAME%" set "SCRIPT_NAME=don24crk_maker.py"
if not exist "%~dp0%SCRIPT_NAME%" if exist "%~dp0don24crk_maker_6.py" set "SCRIPT_NAME=don24crk_maker_6.py"
set "ENTRY_SCRIPT=%~dp0%SCRIPT_NAME%"
set "APP_NAME=don24crk_JumpNRun_Maker"

if not exist "%ENTRY_SCRIPT%" (
    echo FEHLER: Keine Maker-Python-Datei gefunden.
    pause
    exit /b 1
)

set "PY_CMD="
py -3.12 --version >nul 2>&1 && set "PY_CMD=py -3.12"
if not defined PY_CMD py -3 --version >nul 2>&1 && set "PY_CMD=py -3"
if not defined PY_CMD python --version >nul 2>&1 && set "PY_CMD=python"
if not defined PY_CMD (
    echo FEHLER: Python wurde nicht gefunden.
    pause
    exit /b 1
)

echo Verwende %PY_CMD%
%PY_CMD% --version
%PY_CMD% -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo Installiere PyInstaller und pygame...
    %PY_CMD% -m pip install --upgrade pip pyinstaller pygame
    if errorlevel 1 (
        echo FEHLER: Installation von PyInstaller/pygame fehlgeschlagen.
        pause
        exit /b 1
    )
)

set "CONSOLE_FLAG=--windowed"
if /I "%~1"=="--console" set "CONSOLE_FLAG=--console"
set "ICON_PATH="
if exist "%~dp0don24crk_maker.ico" set "ICON_PATH=%~dp0don24crk_maker.ico"
if not defined ICON_PATH if exist "%~dp0build_assets\don24crk_maker.ico" set "ICON_PATH=%~dp0build_assets\don24crk_maker.ico"

set "OUT_DIR=%~dp0dist"
set "WORK_DIR=%~dp0build\pyinstaller"
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"
if not exist "%WORK_DIR%" mkdir "%WORK_DIR%"

echo.
echo Baue %SCRIPT_NAME% als %APP_NAME%.exe ...
if defined ICON_PATH (
    %PY_CMD% -m PyInstaller --noconfirm --onefile %CONSOLE_FLAG% --clean --name "%APP_NAME%" --distpath "%OUT_DIR%" --workpath "%WORK_DIR%" --specpath "%WORK_DIR%" --collect-all pygame --hidden-import pygame --icon "%ICON_PATH%" "%ENTRY_SCRIPT%"
) else (
    %PY_CMD% -m PyInstaller --noconfirm --onefile %CONSOLE_FLAG% --clean --name "%APP_NAME%" --distpath "%OUT_DIR%" --workpath "%WORK_DIR%" --specpath "%WORK_DIR%" --collect-all pygame --hidden-import pygame "%ENTRY_SCRIPT%"
)
if errorlevel 1 (
    echo.
    echo FEHLER: PyInstaller-Build fehlgeschlagen.
    pause
    exit /b 1
)

for %%D in (giana_assets assets levels) do (
    if exist "%~dp0%%D" (
        robocopy "%~dp0%%D" "%OUT_DIR%\%%D" /E /NFL /NDL /NJH /NJS /NC /NS >nul
        if errorlevel 8 echo WARNUNG: %%D konnte nicht vollstaendig kopiert werden.
    )
)

> "%OUT_DIR%\run_debug.bat" (
    echo @echo off
    echo cd /d "%%~dp0"
    echo set "PYTHONFAULTHANDLER=1"
    echo "%APP_NAME%.exe" 1^> "crash.log" 2^>^&1
    echo echo Exit-Code: %%ERRORLEVEL%%
    echo type "crash.log"
    echo pause
)

echo.
echo BUILD ERFOLGREICH: "%OUT_DIR%\%APP_NAME%.exe"
echo Debug-Build: build.bat --console
echo Startprotokoll: "%OUT_DIR%\run_debug.bat"
pause
endlocal
