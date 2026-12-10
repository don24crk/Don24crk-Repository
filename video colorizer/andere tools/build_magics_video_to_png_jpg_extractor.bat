@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title Build: Magics Video to PNG JPG Extractor - Coded by don24crk

echo ====================================================================
echo   Build-Skript: Magics Video to PNG JPG Extractor (FFmpeg)
echo   Coded by don24crk
echo ====================================================================

cd /d "%~dp0"

set "ENTRY_SCRIPT=magics_video_to_png_jpg_extractor.py"
if not exist "%ENTRY_SCRIPT%" (
    echo [FEHLER] Datei "%ENTRY_SCRIPT%" nicht gefunden!
    pause
    exit /b 1
)

where py >nul 2>nul
if %errorlevel%==0 (
    set "PYTHON_CMD=py -3"
) else (
    where python >nul 2>nul
    if %errorlevel%==0 (
        set "PYTHON_CMD=python"
    ) else (
        echo [FEHLER] Python wurde nicht gefunden. Bitte installiere Python 3 und fuege es zum PATH hinzu.
        pause
        exit /b 1
    )
)

echo [INFO] Nutze Python: %PYTHON_CMD%
echo [INFO] Pruefe / installiere PyInstaller...
%PYTHON_CMD% -m pip install --upgrade pip >nul 2>nul
%PYTHON_CMD% -m pip install --upgrade pyinstaller
if %errorlevel% neq 0 (
    echo [FEHLER] PyInstaller konnte nicht installiert werden.
    pause
    exit /b 1
)

echo [INFO] Starte PyInstaller-Build fuer "%ENTRY_SCRIPT%"...
%PYTHON_CMD% -m PyInstaller --noconfirm --onefile --windowed ^
    --name "MagicsVideoToPngJpgExtractor" ^
    "%ENTRY_SCRIPT%"

if %errorlevel% neq 0 (
    echo [FEHLER] Build fehlgeschlagen!
    pause
    exit /b 1
)

echo ====================================================================
echo   FERTIG! EXE erstellt unter: dist\MagicsVideoToPngJpgExtractor.exe
echo   Hinweis: FFmpeg muss im System-PATH oder als FFMPEG_PATH vorliegen.
echo   Coded by don24crk
echo ====================================================================
pause