@echo off
setlocal
cd /d "%~dp0"
title don24crks_giana - Build (coded by don24crk)
echo ==========================================================
echo   don24crks_giana - EXE Build
echo   coded by don24crk
echo ==========================================================
set "PY="
py -3.12 --version >nul 2>&1 && set "PY=py -3.12"
if not defined PY ( python --version >nul 2>&1 && set "PY=python" )
if not defined PY (
    echo [FEHLER] Python 3.12 nicht gefunden: https://www.python.org/downloads/
    goto :fail
)
echo [1/3] Installiere pygame und pyinstaller ...
%PY% -m pip install --upgrade pip
%PY% -m pip install --upgrade pygame pyinstaller
if errorlevel 1 goto :fail
echo [2/3] Raeume alte Builds auf ...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
echo [3/3] Kompiliere EXE ...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name "don24crks_giana" don24crks_giana.py
if errorlevel 1 goto :fail
xcopy /e /i /y "giana_assets" "dist\\giana_assets" >nul
echo   Deine Giana-PNGs muessen in dist\\giana_assets\\ liegen!
echo.
echo ==========================================================
echo   FERTIG!  dist\don24crks_giana.exe
echo ==========================================================
pause
exit /b 0
:fail
echo.
echo [FEHLER] Build fehlgeschlagen - siehe Meldungen oben.
pause
exit /b 1
