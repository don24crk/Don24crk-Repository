@echo off
setlocal
cd /d "%~dp0"

set "SCRIPT=don24crks-Magic-Video-Effectizer.py"
set "APPNAME=don24crks-Magic-Video-Effectizer"

if not exist "%SCRIPT%" (
    echo [FEHLER] %SCRIPT% wurde nicht im aktuellen Ordner gefunden!
    pause
    exit /b 1
)

echo ========================================================
echo  Kompiliere %APPNAME%.exe
echo ========================================================

echo [1/3] Pruefe und installiere Abhaengigkeiten...
py -3.12 -m pip install --upgrade pip pyinstaller opencv-python numpy Pillow
if errorlevel 1 (
    echo [FEHLER] Installation der Pakete fehlgeschlagen. Ist Python 3.12 installiert?
    pause
    exit /b 1
)

echo [2/3] Bereinige alte Build-Artefakte...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist "%APPNAME%.spec" del /f /q "%APPNAME%.spec"

echo [3/3] Starte PyInstaller...
py -3.12 -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name "%APPNAME%" ^
    --collect-data cv2 ^
    --hidden-import PIL._tkinter_finder ^
    "%SCRIPT%"

if errorlevel 1 (
    echo.
    echo [FEHLER] Kompilierung fehlgeschlagen!
    pause
    exit /b 1
)

echo.
echo ========================================================
echo  FERTIG! Die EXE liegt unter: dist\%APPNAME%.exe
echo ========================================================
pause