@echo off
setlocal EnableExtensions EnableDelayedExpansion

title Build Magic Video Colorizer (DeOldify ONNX + cuDNN 9)
cd /d "%~dp0"

rem ---- Configuration ----
set "APP_NAME=MagicVideoColorizer-ONNX"
set "ENTRY_SCRIPT=deoldify_onnx_colorizer_complete.py"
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

set "BUILD_TEMP=%TEMP%\mvc_onnx_build_%RANDOM%_%RANDOM%"
set "PIP_CACHE_DIR=%BUILD_TEMP%\pip_cache"

echo.
echo Building %APP_NAME% executable (with cuDNN 9 detection & bundling)...
echo.

if not exist "%ENTRY_SCRIPT%" (
    if exist "magic_video_colorizer.py" (
        echo NOTE: "%ENTRY_SCRIPT%" not found, using "magic_video_colorizer.py" instead.
        set "ENTRY_SCRIPT=magic_video_colorizer.py"
    ) else if exist "magic_video_colorizer_3.py" (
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

rem ---- Locate cuDNN 9 (cudnn64_9*.dll) & optional bundled ONNX models ----
echo.
echo Searching for cuDNN 9 DLLs...
set "CUDNN_FOUND=0"
set "CUDNN_BIN_DIR="
set "EXTRA_ADD_DATA="

for %%K in (CUDNN_PATH CUDNN_DIR CUDA_PATH CUDA_PATH_V12_6 CUDA_PATH_V12_8 CUDA_PATH_V13_0 CUDA_PATH_V13_2) do (
    if defined %%K (
        set "VAL=!%%K!"
        set "VAL=!VAL:"=!"
        if exist "!VAL!\bin\cudnn64_9.dll" (
            if "!CUDNN_FOUND!"=="0" (
                set "CUDNN_FOUND=1"
                set "CUDNN_BIN_DIR=!VAL!\bin"
            )
            set "EXTRA_ADD_DATA=!EXTRA_ADD_DATA! --add-binary "!VAL!\bin\cudnn64_9*.dll;.""
        ) else if exist "!VAL!\bin\x64\cudnn64_9.dll" (
            if "!CUDNN_FOUND!"=="0" (
                set "CUDNN_FOUND=1"
                set "CUDNN_BIN_DIR=!VAL!\bin\x64"
            )
            set "EXTRA_ADD_DATA=!EXTRA_ADD_DATA! --add-binary "!VAL!\bin\x64\cudnn64_9*.dll;.""
        ) else if exist "!VAL!\cudnn64_9.dll" (
            if "!CUDNN_FOUND!"=="0" (
                set "CUDNN_FOUND=1"
                set "CUDNN_BIN_DIR=!VAL!"
            )
            set "EXTRA_ADD_DATA=!EXTRA_ADD_DATA! --add-binary "!VAL!\cudnn64_9*.dll;.""
        )
    )
)

for %%D in (
    "%ROOT_DIR%"
    "%MODEL_CACHE_DIR%"
    "%ENV_DIR%"
    "%USERPROFILE%\AppData\Roaming\Python"
    "C:\Program Files\NVIDIA\CUDNN"
    "C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA"
) do (
    set "SCAN_ROOT=%%~D"
    if exist "!SCAN_ROOT!" (
        for /f "delims=" %%F in ('where /r "!SCAN_ROOT!" cudnn64_9.dll 2^>nul') do (
            set "DLL_PATH=%%~fF"
            set "DLL_DIR=%%~dpF"
            if "!DLL_DIR:~-1!"=="\" set "DLL_DIR=!DLL_DIR:~0,-1!"
            if "!CUDNN_FOUND!"=="0" (
                set "CUDNN_FOUND=1"
                set "CUDNN_BIN_DIR=!DLL_DIR!"
            )
            echo Found cuDNN 9 DLL: "!DLL_PATH!"
            set "EXTRA_ADD_DATA=!EXTRA_ADD_DATA! --add-binary "!DLL_DIR!\cudnn64_9*.dll;.""
        )
    )
)

if "!CUDNN_FOUND!"=="1" (
    echo cuDNN 9 detected in: "!CUDNN_BIN_DIR!"
    echo Prepending "!CUDNN_BIN_DIR!" to PATH for build/runtime checks.
    set "PATH=!CUDNN_BIN_DIR!;%PATH%"
) else (
    echo NOTE: cudnn64_9.dll was not found on this machine.
    echo The built executable will still run and automatically fall back to DirectML or CPU.
)

for %%M in ("%ROOT_DIR%\*.onnx") do (
    if exist "%%~fM" (
        echo Bundling local model: "%%~nxM"
        set "EXTRA_ADD_DATA=!EXTRA_ADD_DATA! --add-data "%%~fM;.""
    )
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
    !EXTRA_ADD_DATA! ^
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
echo Model cache folder: "%MODEL_CACHE_DIR%"
if "!CUDNN_FOUND!"=="1" (
    echo cuDNN 9 status: Bundled from "!CUDNN_BIN_DIR!"
) else (
    echo cuDNN 9 status: Not found ^(automatic DirectML/CPU fallback active^)
)
echo.
echo Usage:
echo   dist\%APP_NAME%.exe                  ^(launches GUI^)
echo   dist\%APP_NAME%.exe doctor           ^(checks ONNX Runtime providers and FFmpeg^)
echo   dist\%APP_NAME%.exe video input.mp4 -o output_colorized.mp4 -r ref1.png -r ref2.jpg --overwrite
echo   dist\%APP_NAME%.exe image photo.jpg -o photo_colorized.jpg -r ref.png --render-factor 21
echo   dist\%APP_NAME%.exe to-fp16 model.onnx -o model_fp16.onnx
pause
endlocal