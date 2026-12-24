@echo off
setlocal EnableDelayedExpansion

title Build don24crk magic audio voice synchron dubber (coded by don24crk)

set "APP_NAME=don24crk_dubber"
set "ENTRY_SCRIPT=don24crk_dubber.py"
set "PY_CMD=py -3.12"

where py >nul 2>nul
if errorlevel 1 (
    set "PY_CMD=python"
)

echo Pruefe %ENTRY_SCRIPT%...
if not exist "%ENTRY_SCRIPT%" (
    echo [FEHLER] %ENTRY_SCRIPT% wurde im aktuellen Ordner nicht gefunden.
    pause
    exit /b 1
)

echo Pruefe tkinter in %PY_CMD%...
%PY_CMD% -c "import tkinter, _tkinter" >nul 2>nul
if errorlevel 1 (
    echo [FEHLER] tkinter/_tkinter fehlt in %PY_CMD%.
    echo Bitte Python 3.12 mit "tcl/tk and IDLE" installieren/reparieren oder das richtige venv aktivieren.
    pause
    exit /b 1
)

echo Pruefe PyInstaller...
%PY_CMD% -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo Installiere PyInstaller...
    %PY_CMD% -m pip install --upgrade pyinstaller
    if errorlevel 1 (
        echo [FEHLER] PyInstaller konnte nicht installiert werden.
        pause
        exit /b 1
    )
)

rem Optional: UPX nutzen, falls upx.exe im PATH liegt
set "UPX_ARGS=--noupx"
where upx >nul 2>nul
if not errorlevel 1 (
    echo UPX gefunden - aktiviere EXE-Komprimierung.
    set "UPX_ARGS="
)

echo Starte verkleinerten EXE-Build fuer %APP_NAME% (coded by don24crk)...
%PY_CMD% -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --console ^
    --strip ^
    %UPX_ARGS% ^
    --name "%APP_NAME%" ^
    --hidden-import tkinter ^
    --hidden-import tkinter.ttk ^
    --hidden-import tkinter.filedialog ^
    --hidden-import tkinter.messagebox ^
    --exclude-module faster_whisper ^
    --exclude-module ctranslate2 ^
    --exclude-module torch ^
    --exclude-module torchaudio ^
    --exclude-module demucs ^
    --exclude-module numpy ^
    --exclude-module scipy ^
    --exclude-module pandas ^
    --exclude-module matplotlib ^
    --exclude-module PIL ^
    --exclude-module cv2 ^
    --exclude-module IPython ^
    --exclude-module pytest ^
    --exclude-module unittest ^
    --exclude-module pydoc ^
    --exclude-module xmlrpc ^
    "%ENTRY_SCRIPT%"

if errorlevel 1 (
    echo [FEHLER] Build fehlgeschlagen.
    pause
    exit /b 1
)

echo.
echo Fertig! Verkleinerte EXE liegt unter: dist\%APP_NAME%.exe
echo Hinweis: ffmpeg.exe / ffprobe.exe (und optional demucs/faster-whisper) muessen extern installiert sein.
pause
endlocal