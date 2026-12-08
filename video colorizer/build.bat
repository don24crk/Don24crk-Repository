@echo off
setlocal EnableExtensions EnableDelayedExpansion

title Build Magic Video Colorizer (DeOldify ONNX - Compact EXE)
cd /d "%~dp0"

rem ---- Configuration ----
set "APP_NAME=MagicVideoColorizer-ONNX"
set "ENTRY_SCRIPT=magic_video_colorizer_5_5.py"
set "ROOT_DIR=%CD%"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"

set "MODEL_CACHE_DIR=%MAGIC_COLORIZER_MODEL_DIR%"
if not defined MODEL_CACHE_DIR (
    set "MODEL_CACHE_DIR=%USERPROFILE%\.cache\don24crk_magic_video_colorizer_onnx"
)

set "ENV_DIR=%ROOT_DIR%\.venv-deoldify-onnx"
if not exist "%ENV_DIR%\Scripts\python.exe" (
    if exist "%ROOT_DIR%\.venv-colorsurge\Scripts\python.exe" (
        set "ENV_DIR=%ROOT_DIR%\.venv-colorsurge"
    )
)

rem Set SKIP_CUDNN=0 if you want to pack cuDNN DLLs inside the EXE (increases size significantly)
if not defined SKIP_CUDNN set "SKIP_CUDNN=1"
rem Set BUNDLE_ONNX_MODELS=1 if you want to embed *.onnx files directly inside the EXE
if not defined BUNDLE_ONNX_MODELS set "BUNDLE_ONNX_MODELS=0"

set "BUILD_TEMP=%TEMP%\mvc_onnx_build_%RANDOM%_%RANDOM%"
set "PIP_CACHE_DIR=%BUILD_TEMP%\pip_cache"

echo.
echo Building compact %APP_NAME% executable...
echo.

if not exist "%ENTRY_SCRIPT%" (
    for %%F in (magic_video_colorizer_5_5.py magic_video_colorizer_5_5_2.py deoldify_onnx_colorizer_complete.py magic_video_colorizer.py magic_video_colorizer_3.py) do (
        if exist "%%F" (
            echo NOTE: "%ENTRY_SCRIPT%" not found, using "%%F" instead.
            set "ENTRY_SCRIPT=%%F"
            goto :found_script
        )
    )
    echo ERROR: Could not find a Python entry script in:
    echo %ROOT_DIR%
    dir /b *.py 2>nul
    pause
    exit /b 1
)
:found_script

rem ---- Resolve Python interpreter cleanly ----
set "PY_EXE="
set "PY_ARGS="

if exist "%ENV_DIR%\Scripts\python.exe" (
    set "PY_EXE=%ENV_DIR%\Scripts\python.exe"
    echo Using virtual environment: "%ENV_DIR%"
) else (
    echo NOTE: No local venv found; checking system Python...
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
echo Checking core Python packages (numpy, opencv-python, onnx, onnxruntime)...
"%PY_EXE%" %PY_ARGS% -c "import cv2, numpy, onnx, onnxruntime" >nul 2>nul
if errorlevel 1 (
    echo Installing missing ONNX Runtime / OpenCV dependencies...
    "%PY_EXE%" %PY_ARGS% -m pip install --no-input --cache-dir "%PIP_CACHE_DIR%" numpy opencv-python onnx onnxruntime
    if errorlevel 1 (
        "%PY_EXE%" %PY_ARGS% -m pip install --no-input --user --cache-dir "%PIP_CACHE_DIR%" numpy opencv-python onnx onnxruntime
        if errorlevel 1 (
            echo ERROR: Could not install core dependencies.
            if exist "%BUILD_TEMP%" rmdir /s /q "%BUILD_TEMP%" >nul 2>nul
            pause
            exit /b 1
        )
    )
) else (
    echo Core dependencies are already installed.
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
            if exist "%BUILD_TEMP%" rmdir /s /q "%BUILD_TEMP%" >nul 2>nul
            pause
            exit /b 1
        )
    )
) else (
    echo PyInstaller is already available.
)

set "EXTRA_ADD_DATA="
set "CUDNN_BIN_DIR="

if "%SKIP_CUDNN%"=="0" (
    echo Searching for cuDNN 9 DLLs to bundle...
    for %%K in (CUDNN_PATH CUDNN_DIR CUDA_PATH CUDA_PATH_V12_6 CUDA_PATH_V12_8 CUDA_PATH_V13_0 CUDA_PATH_V13_2) do (
        if defined %%K (
            set "VAL=!%%K!"
            set "VAL=!VAL:"=!"
            if exist "!VAL!\bin\cudnn64_9.dll" (
                if not defined CUDNN_BIN_DIR set "CUDNN_BIN_DIR=!VAL!\bin"
                set "EXTRA_ADD_DATA=!EXTRA_ADD_DATA! --add-binary "!VAL!\bin\cudnn64_9*.dll;.""
            ) else if exist "!VAL!\bin\x64\cudnn64_9.dll" (
                if not defined CUDNN_BIN_DIR set "CUDNN_BIN_DIR=!VAL!\bin\x64"
                set "EXTRA_ADD_DATA=!EXTRA_ADD_DATA! --add-binary "!VAL!\bin\x64\cudnn64_9*.dll;.""
            )
        )
    )
) else (
    echo Skipping cuDNN bundling ^(SKIP_CUDNN=1^) to keep EXE size small; runtime uses DirectML/CPU or system CUDA/cuDNN.
)

if "%BUNDLE_ONNX_MODELS%"=="1" (
    for %%M in ("%ROOT_DIR%\*.onnx") do (
        if exist "%%~fM" (
            echo Bundling model into EXE: "%%~nxM"
            set "EXTRA_ADD_DATA=!EXTRA_ADD_DATA! --add-data "%%~fM;.""
        )
    )
) else (
    echo Keeping *.onnx models external in "%MODEL_CACHE_DIR%" or "%ROOT_DIR%" ^(BUNDLE_ONNX_MODELS=0^).
)

set "UPX_FLAG=--noupx"
where upx >nul 2>nul
if not errorlevel 1 (
    set "UPX_FLAG="
    echo UPX detected: enabling executable compression.
)

echo.
echo Compiling "%ENTRY_SCRIPT%" into compact "%ROOT_DIR%\dist\%APP_NAME%.exe"...
"%PY_EXE%" %PY_ARGS% -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    !UPX_FLAG! ^
    --workpath "%BUILD_TEMP%\build" ^
    --specpath "%BUILD_TEMP%\spec" ^
    --distpath "%ROOT_DIR%\dist" ^
    --paths "%ROOT_DIR%" ^
    --collect-binaries onnxruntime ^
    --collect-data onnxruntime ^
    --hidden-import onnxruntime ^
    --hidden-import onnx ^
    --hidden-import tkinter ^
    --hidden-import tkinter.filedialog ^
    --hidden-import tkinter.messagebox ^
    --hidden-import tkinter.ttk ^
    !EXTRA_ADD_DATA! ^
    --exclude-module onnxconverter_common ^
    --exclude-module google.protobuf ^
    --exclude-module scipy ^
    --exclude-module pandas ^
    --exclude-module matplotlib ^
    --exclude-module PIL ^
    --exclude-module IPython ^
    --exclude-module jupyter ^
    --exclude-module pytest ^
    --exclude-module unittest ^
    --exclude-module pydoc ^
    --exclude-module xmlrpc ^
    --exclude-module http.server ^
    --exclude-module torch ^
    --exclude-module torchvision ^
    --exclude-module torchaudio ^
    --exclude-module tensorflow ^
    --exclude-module keras ^
    --exclude-module basicsr ^
    --exclude-module mmcv ^
    --exclude-module mmengine ^
    --exclude-module setuptools ^
    --exclude-module pkg_resources ^
    --exclude-module pip ^
    --exclude-module wheel ^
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
echo Compact build complete!
echo Executable: "%ROOT_DIR%\dist\%APP_NAME%.exe"
echo Model folder: "%MODEL_CACHE_DIR%"
echo.
pause
endlocal