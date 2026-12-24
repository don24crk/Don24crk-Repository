@echo off
setlocal
cd /d "%~dp0"

rem  Build-Skript fuer don24crks Magic Video Effectizer
rem    build.bat        = volle Version inkl. KI-Kolorieren
rem    build.bat lite   = kleinere EXE ohne KI-Kolorieren
rem  Optional: upx.exe neben diese Datei legen, um die EXE weiter zu packen.

set "SRC=don24crks-Magic-Video-Effectizer.py"
set "NAME=Magic-Video-Effectizer"
set "VENV=.venv-build"
set "EXTRA=onnxruntime"
set "KI="
if /i "%~1"=="lite" (
    set "NAME=Magic-Video-Effectizer-Lite"
    set "VENV=.venv-build-lite"
    set "EXTRA="
    set "KI=--exclude-module onnxruntime"
)

if not exist "%SRC%" (
    echo FEHLER: %SRC% liegt nicht im selben Ordner.
    goto :fehler
)

echo [1/4] Saubere Build-Umgebung anlegen ...
if not exist "%VENV%\Scripts\python.exe" py -3.12 -m venv "%VENV%"
if errorlevel 1 goto :fehler
set "PY=%VENV%\Scripts\python.exe"

echo [2/4] Pakete installieren ...
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install pyinstaller numpy pillow opencv-python-headless %EXTRA%
if errorlevel 1 goto :fehler

echo [3/4] Ungenutzten Ballast entfernen ...
rem  Video laeuft ueber das externe FFmpeg, die OpenCV-FFmpeg-DLL wird nicht gebraucht.
del /q "%VENV%\Lib\site-packages\cv2\opencv_videoio_ffmpeg*.dll" 2>nul

set "UPX=--noupx"
if exist "upx.exe" set "UPX=--upx-dir . --upx-exclude vcruntime140.dll --upx-exclude python312.dll --upx-exclude onnxruntime.dll --upx-exclude onnxruntime_pybind11_state.pyd"

echo [4/4] EXE bauen ...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name "%NAME%" %UPX% %KI% ^
    --exclude-module PIL._avif --exclude-module PIL.AvifImagePlugin ^
    --exclude-module matplotlib --exclude-module scipy --exclude-module pandas ^
    --exclude-module IPython --exclude-module pytest --exclude-module sympy ^
    --exclude-module onnx --exclude-module onnxruntime.tools ^
    --exclude-module onnxruntime.transformers --exclude-module onnxruntime.quantization ^
    "%SRC%"
if errorlevel 1 goto :fehler

echo.
for %%F in ("dist\%NAME%.exe") do echo FERTIG: %%~fF  -  %%~zF Bytes
echo FFmpeg wird nicht eingepackt: ffmpeg.exe und ffprobe.exe muessen im PATH sein.
pause
exit /b 0

:fehler
echo.
echo Build fehlgeschlagen. Meldungen oben pruefen.
pause
exit /b 1
