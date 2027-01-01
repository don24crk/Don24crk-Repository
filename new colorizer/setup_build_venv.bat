@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "VENV_DIR=.venv-build"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "BASE_PY="

echo [1/4] Suche Basis-Python...
where python >nul 2>&1 && set "BASE_PY=python"
if not defined BASE_PY (
    where py >nul 2>&1 && set "BASE_PY=py -3"
)
if not defined BASE_PY (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "BASE_PY=%%D\python.exe"
    )
)
if not defined BASE_PY (
    echo FEHLER: Weder python noch py -3 gefunden.
    echo Bitte Python installieren oder den Ordner mit python.exe in den PATH aufnehmen.
    pause
    exit /b 1
)
echo Gefunden: %BASE_PY%

if not exist "%VENV_PY%" (
    echo [2/4] Erstelle %VENV_DIR%...
    %BASE_PY% -m venv "%VENV_DIR%" || (echo FEHLER: venv konnte nicht erstellt werden. & pause & exit /b 1)
) else (
    echo [2/4] %VENV_DIR% existiert bereits.
)

echo [3/4] Aktualisiere pip, wheel und setuptools...
"%VENV_PY%" -m pip install --upgrade pip wheel setuptools || (echo FEHLER: pip-Upgrade fehlgeschlagen. & pause & exit /b 1)

echo [4/4] Installiere Build-Abhaengigkeiten...
if exist "requirements-build.txt" (
    "%VENV_PY%" -m pip install -r "requirements-build.txt" || (echo FEHLER: Installation fehlgeschlagen. & pause & exit /b 1)
) else (
    "%VENV_PY%" -m pip install gradio onnxruntime-gpu opencv-python numpy Pillow pyinstaller || (echo FEHLER: Installation fehlgeschlagen. & pause & exit /b 1)
)

echo.
echo FERTIG: Build-Umgebung bereit unter %VENV_DIR%.
pause