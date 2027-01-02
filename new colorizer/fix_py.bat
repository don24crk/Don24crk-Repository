@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "FOUND_PY="
set "VENV_DIR=.venv-build"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"

echo [1/5] Suche Python / py-Launcher...
where python >nul 2>&1 && set "FOUND_PY=python"
if not defined FOUND_PY (
    where py >nul 2>&1 && set "FOUND_PY=py -3"
)
if not defined FOUND_PY (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*" "C:\Python3*") do (
        if exist "%%D\python.exe" (
            set "FOUND_PY=%%D\python.exe"
            goto :found_py
        )
    )
)

:found_py
if not defined FOUND_PY (
    echo Kein Python gefunden. Pruefe winget...
    where winget >nul 2>&1
    if errorlevel 1 (
        echo FEHLER: Weder Python noch winget gefunden. Bitte Python 3.11/3.12 manuell installieren.
        pause
        exit /b 1
    )
    winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "FOUND_PY=%%D\python.exe"
    )
)

if not defined FOUND_PY (
    echo FEHLER: Python konnte nicht automatisch bereitgestellt werden.
    pause
    exit /b 1
)

echo [2/5] Pruefe .venv-build...
if not exist "%VENV_PY%" (
    %FOUND_PY% -m venv "%VENV_DIR%" || (echo FEHLER: venv-Erstellung fehlgeschlagen. & pause & exit /b 1)
)

echo [3/5] Aktualisiere pip, wheel, setuptools und PyInstaller...
"%VENV_PY%" -m pip install --upgrade pip wheel setuptools pyinstaller || (echo FEHLER: pip-Update fehlgeschlagen. & pause & exit /b 1)

echo [4/5] Pruefe Kernpakete...
"%VENV_PY%" -c "import gradio, onnxruntime, cv2, numpy, PIL, safehttpx, groovy; print('Imports OK')" || (
    "%VENV_PY%" -m pip install gradio onnxruntime-gpu opencv-python numpy Pillow safehttpx groovy || (
        echo FEHLER: Paketinstallation fehlgeschlagen.
        pause
        exit /b 1
    )
)

echo [5/5] Schreibe build_py.cmd...
(
    echo @echo off
    echo set "VENV_PY=%~dp0.venv-build\Scripts\python.exe"
) > "build_py.cmd"

echo FERTIG: Python-Umgebung repariert.
pause
