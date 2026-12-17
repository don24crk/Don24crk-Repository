@echo off
title Auto Sprite & Tileset Cutter - EXE Builder
echo ==========================================
echo   Erstelle Standalone EXE (Python 3.12)
echo ==========================================
echo.

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [FEHLER] Python 3.12 wurde nicht im PATH gefunden!
    pause
    exit /b 1
)

echo [1/3] Installiere Pillow und PyInstaller...
python -m pip install --upgrade pip
python -m pip install pillow pyinstaller

echo.
echo [2/3] Kompiliere sprite_cutter.py zu sprite_cutter.exe...
python -m PyInstaller --noconfirm --onefile --console --name "sprite_cutter" "sprite_cutter.py"

echo.
echo [3/3] Bereinige Build-Dateien...
if exist "build" rmdir /s /q "build"
if exist "sprite_cutter.spec" del /q "sprite_cutter.spec"

echo.
echo ==========================================
echo   FERTIG!
echo   Die EXE liegt unter: dist\sprite_cutter.exe
echo ==========================================
pause
