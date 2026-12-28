@echo off
setlocal
cd /d "%~dp0"

rem  Build-Skript fuer don24crks Magic Super Video Editor Pro
rem    build.bat full   = mit KI-Kolorieren (onnxruntime-directml, nutzt die Grafikkarte)
rem    build.bat lite   = kleinere EXE ohne KI-Kolorieren
rem  Ohne Angabe wird "full" gebaut. UPX wird bei Bedarf heruntergeladen.

set "SRC=don24crks-Magic-Super-Video-Editor-Pro.py"
set "MODUS=%~1"
if "%MODUS%"=="" set "MODUS=full"
set "UPXVER=5.0.2"
set "UPXDIR=upx-%UPXVER%-win64"
set "UPXSHA=1cff6d6ee01c404d4a1ae56003056bd4cfa28d0a5cea1d0950daaf872a4facc9"

if /i "%MODUS%"=="full" (
    set "NAME=Magic-Super-Video-Editor-Pro"
    set "VENV=.venv-build-full"
    set "EXTRA=onnxruntime-directml"
    set "KI="
) else if /i "%MODUS%"=="lite" (
    set "NAME=Magic-Super-Video-Editor-Pro-Lite"
    set "VENV=.venv-build-lite"
    set "EXTRA="
    set "KI=--exclude-module onnxruntime"
) else (
    echo Aufruf: build.bat [full^|lite]
    exit /b 1
)

if not exist "%SRC%" (
    echo FEHLER: %SRC% liegt nicht im selben Ordner.
    goto :fehler
)

echo [1/5] Build-Umgebung anlegen ...
if not exist "%VENV%\Scripts\python.exe" py -3.12 -m venv "%VENV%"
if errorlevel 1 goto :fehler
set "PY=%VENV%\Scripts\python.exe"

echo [2/5] Pakete installieren ...
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install pyinstaller numpy pillow opencv-python-headless %EXTRA%
if errorlevel 1 goto :fehler

echo [3/5] UPX bereitstellen ...
if exist "%UPXDIR%\upx.exe" goto :upxda
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/upx/upx/releases/download/v%UPXVER%/%UPXDIR%.zip' -OutFile 'upx.zip'; if ((Get-FileHash 'upx.zip' -Algorithm SHA256).Hash -ne '%UPXSHA%') { Remove-Item 'upx.zip'; throw 'UPX-Pruefsumme falsch' }; Expand-Archive -Force 'upx.zip' '.'; Remove-Item 'upx.zip'"
if errorlevel 1 goto :fehler
:upxda

echo [4/5] Ballast entfernen ...
rem  Video laeuft ueber das externe FFmpeg, diese OpenCV-DLL wird nicht gebraucht.
del /q "%VENV%\Lib\site-packages\cv2\opencv_videoio_ffmpeg*.dll" 2>nul

echo [5/5] EXE bauen (%MODUS%) ...
set "BEILAGEN="
if exist "Starjedi.ttf" set "BEILAGEN=--add-data Starjedi.ttf;."
if exist "sternenwallpaper.jpg" set "BEILAGEN=%BEILAGEN% --add-data sternenwallpaper.jpg;."
rem  Laufzeit-DLLs werden nicht gepackt, weil UPX sie beschaedigen kann.
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name "%NAME%" %KI% %BEILAGEN% ^
    --upx-dir "%UPXDIR%" ^
    --upx-exclude vcruntime140.dll --upx-exclude vcruntime140_1.dll ^
    --upx-exclude python3.dll --upx-exclude python312.dll ^
    --upx-exclude onnxruntime.dll --upx-exclude onnxruntime_pybind11_state.pyd ^
    --upx-exclude DirectML.dll ^
    --exclude-module PIL._avif --exclude-module PIL.AvifImagePlugin ^
    --exclude-module matplotlib --exclude-module scipy --exclude-module pandas ^
    --exclude-module IPython --exclude-module pytest --exclude-module sympy ^
    --exclude-module onnx --exclude-module onnxruntime.tools ^
    --exclude-module onnxruntime.transformers --exclude-module onnxruntime.quantization ^
    "%SRC%"
if errorlevel 1 goto :fehler

echo.
for %%F in ("dist\%NAME%.exe") do echo FERTIG: %%~fF  -  %%~zF Bytes
echo Nicht enthalten: ffmpeg.exe, ffprobe.exe (PATH) und die KI-Modelle (neben die EXE legen).
exit /b 0

:fehler
echo.
echo Build fehlgeschlagen. Meldungen oben pruefen.
exit /b 1
