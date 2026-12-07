@echo off
setlocal EnableExtensions EnableDelayedExpansion

title Build Magic Video Colorizer (DeOldify ONNX)
cd /d "%~dp0"

rem ---- Configuration ----
set "APP_NAME=MagicVideoColorizer-ONNX"
set "ENTRY_SCRIPT=magic_video_colorizer.py"
set "ROOT_DIR=%CD%"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"

set "ENV_DIR=%ROOT_DIR%\.venv-deoldify-onnx"
if not exist "%ENV_DIR%\Scripts\python.exe" (
    if exist "%ROOT_DIR%\.venv-colorsurge\Scripts\python.exe" (
        set "ENV_DIR=%ROOT_DIR%\.venv-colorsurge"
    )
)

set "BUILD_TEMP=%TEMP%\mvc_onnx_build_%RANDOM%_%RANDOM%"
set "PIP_CACHE_DIR=%BUILD_TEMP%\pip_cache"

echo.
echo Building %APP_NAME% executable...
echo.

if not exist "%ENTRY_SCRIPT%" (
    if exist "magic_video_colorizer_3.py" (
        echo NOTE: "%ENTRY_SCRIPT%" not found, using "magic_video_colorizer_3.py" instead.
        set "ENTRY_SCRIPT=magic_video_colorizer_3.py"
    ) else (
        echo ERROR: Could not find "%ENTRY_SCRIPT%" in:
        echo %ROOT_DIR%
        echo.
        echo Python files found here:
        dir /b *.py 2>nul
        pause
        exit /b 1
    )
)

rem ---- Resolve Python interpreter cleanly ----
set "PY_EXE="
set "PY_ARGS="

if exist "%ENV_DIR%\Scripts\python.exe" (
    set "PY_EXE=%ENV_DIR%\Scripts\python.exe"
    echo Using virtual environment: "%ENV_DIR%"
) else (
    echo NOTE: No local .venv-deoldify-onnx found; checking system Python...
    where py >nul 2>nul
    if not errorlevel 1 (
        py -3.12 --version >nul 2>&1
        if not errorlevel 1 (
            set "PY_EXE=py"
            set "PY_ARGS=-3.12"
        ) else (
            py -3 --version >nul 2>&1
            if not errorlevel 1 (
                set "PY_EXE=py"
                set "PY_ARGS=-3"
            )
        )
    )
    if not defined PY_EXE (
        where python >nul 2>nul
        if not errorlevel 1 (
            python --version >nul 2>&1
            if not errorlevel 1 (
                set "PY_EXE=python"
                set "PY_ARGS="
            )
        )
    )
    if not defined PY_EXE (
        echo ERROR: Python 3 was not found. Install Python 3.10-3.12 or create "%ENV_DIR%".
        pause
        exit /b 1
    )
)

mkdir "%BUILD_TEMP%" >nul 2>nul

echo.
echo Checking required Python packages (numpy, opencv-python, onnx, onnxruntime, onnxconverter-common)...
"%PY_EXE%" %PY_ARGS% -c "import cv2, numpy, onnx, onnxruntime, onnxconverter_common" >nul 2>nul
if errorlevel 1 (
    echo Installing missing ONNX Runtime / OpenCV dependencies...
    "%PY_EXE%" %PY_ARGS% -m pip install --no-input --cache-dir "%PIP_CACHE_DIR%" numpy opencv-python onnx onnxruntime-gpu onnxconverter-common
    if errorlevel 1 (
        echo NOTE: Falling back to CPU onnxruntime / --user install...
        "%PY_EXE%" %PY_ARGS% -m pip install --no-input --user --cache-dir "%PIP_CACHE_DIR%" numpy opencv-python onnx onnxruntime onnxconverter-common
        if errorlevel 1 (
            echo ERROR: Could not install ONNX dependencies.
            echo Check Windows Defender / Controlled Folder Access for "%ROOT_DIR%" and "%BUILD_TEMP%".
            if exist "%BUILD_TEMP%" rmdir /s /q "%BUILD_TEMP%" >nul 2>nul
            pause
            exit /b 1
        )
    )
) else (
    echo Core ONNX dependencies are already installed.
)

echo.
echo Checking PyInstaller availability...
"%PY_EXE%" %PY_ARGS% -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo Installing PyInstaller...
    "%PY_EXE%" %PY_ARGS% -m pip install --no-input --cache-dir "%PIP_CACHE_DIR%" pyinstaller
    if errorlevel 1 (
        "%PY_EXE%" %PY_ARGS% -m pip install --no-input --user --cache-dir "%PIP_CACHE_DIR%" pyinstaller
        if errorlevel 1 (
            echo ERROR: Could not install PyInstaller.
            echo Check Windows Defender / Controlled Folder Access or run as Administrator.
            if exist "%BUILD_TEMP%" rmdir /s /q "%BUILD_TEMP%" >nul 2>nul
            pause
            exit /b 1
        )
    )
) else (
    echo PyInstaller is already available.
)

echo.
echo Compiling "%ENTRY_SCRIPT%" into "%ROOT_DIR%\dist\%APP_NAME%.exe"...
"%PY_EXE%" %PY_ARGS% -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --console ^
    --workpath "%BUILD_TEMP%\build" ^
    --specpath "%BUILD_TEMP%\spec" ^
    --distpath "%ROOT_DIR%\dist" ^
    --paths "%ROOT_DIR%" ^
    --collect-all onnxruntime ^
    --collect-submodules onnx ^
    --collect-submodules onnxconverter_common ^
    --hidden-import tkinter ^
    --hidden-import tkinter.filedialog ^
    --hidden-import tkinter.messagebox ^
    --hidden-import tkinter.ttk ^
    --exclude-module torch ^
    --exclude-module torchvision ^
    --exclude-module basicsr ^
    --exclude-module mmcv ^
    --exclude-module mmengine ^
    --exclude-module setuptools ^
    --exclude-module pkg_resources ^
    --name "%APP_NAME%" ^
    "%ENTRY_SCRIPT%"
if errorlevel 1 (
    echo.
    echo ERROR: The PyInstaller build failed. See the messages above for details.
    if exist "%BUILD_TEMP%" rmdir /s /q "%BUILD_TEMP%" >nul 2>nul
    pause
    exit /b 1
)

if exist "%BUILD_TEMP%" rmdir /s /q "%BUILD_TEMP%" >nul 2>nul

echo.
echo Build complete!
echo Executable: "%ROOT_DIR%\dist\%APP_NAME%.exe"
echo.
echo Usage:
echo   dist\%APP_NAME%.exe                  ^(launches GUI^)
echo   dist\%APP_NAME%.exe doctor           ^(checks ONNX Runtime providers and FFmpeg^)
echo   dist\%APP_NAME%.exe video input.mp4 -o output_colorized.mp4 --render-factor 21 --overwrite
echo   dist\%APP_NAME%.exe image photo.jpg -o photo_colorized.jpg --render-factor 21
echo   dist\%APP_NAME%.exe to-fp16 model.onnx -o model_fp16.onnx
pause
endlocal