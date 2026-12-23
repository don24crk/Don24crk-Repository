@echo off
setlocal
title don24crks ascii plain levels.txt creator - EXE Builder

echo ============================================================================
echo   don24crks ascii plain levels.txt creator - Windows EXE Builder
echo   coded by don24crk
echo ============================================================================
echo.

set "SCRIPT=ascii_level_creator.py"
set "EXE_NAME=don24crks_ascii_level_creator"

if not exist "%SCRIPT%" (
    echo [FEHLER] Die Datei "%SCRIPT%" wurde in diesem Ordner nicht gefunden!
    pause
    exit /b 1
)

:: Python 3.12 bevorzugen, falls installiert
py -3.12 --version >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py -3.12"
) else (
    python --version >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=python"
    ) else (
        echo [FEHLER] Python wurde nicht gefunden! Bitte Python 3.12 installieren.
        pause
        exit /b 1
    )
)

echo [1/4] Verwende Python: %PY_CMD%
%PY_CMD% --version
echo.

echo [2/4] Installiere/Pruefe Abhaengigkeiten (pyinstaller, pillow)...
%PY_CMD% -m pip install --upgrade pip pyinstaller pillow
if %errorlevel% neq 0 (
    echo [FEHLER] Paket-Installation fehlgeschlagen!
    pause
    exit /b 1
)
echo.

echo [3/4] Kompiliere %SCRIPT% zu %EXE_NAME%.exe ...
%PY_CMD% -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --console ^
    --name "%EXE_NAME%" ^
    --collect-all PIL ^
    "%SCRIPT%"

if %errorlevel% neq 0 (
    echo.
    echo [FEHLER] Kompilierung fehlgeschlagen!
    pause
    exit /b 1
)
echo.

echo [4/4] Raeume Build-Dateien auf und verschiebe EXE...
if exist "dist\%EXE_NAME%.exe" (
    move /y "dist\%EXE_NAME%.exe" ".\%EXE_NAME%.exe" >nul
)
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"
if exist "%EXE_NAME%.spec" del /f /q "%EXE_NAME%.spec"

echo.
echo ============================================================================
echo   ERFOLG! Fertige Datei: %EXE_NAME%.exe
echo   Starte sie per Doppelklick oder per CLI:
echo   %EXE_NAME%.exe --import-img level1.png level2.png --out levels.txt
echo ============================================================================
echo.
pause
