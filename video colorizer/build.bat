@echo off
setlocal EnableExtensions EnableDelayedExpansion

title Build Magic Video Colorizer
cd /d "%~dp0"

rem ---- Edit this to match your actual Python filename ----
set "PY_FILE=magic_video_colorizer.py"
set "APP_NAME=Magic Video Colorizer"

echo.
echo Building %APP_NAME%...
echo.

rem If the configured file is missing, use the only .py file in this folder.
if not exist "%PY_FILE%" (
    set "FOUND="
    set "COUNT=0"
    for %%F in (*.py) do (
        set "FOUND=%%F"
        set /a COUNT+=1
    )
    if "!COUNT!"=="1" (
        echo NOTE: "%PY_FILE%" not found, using "!FOUND!" instead.
        set "PY_FILE=!FOUND!"
    ) else (
        echo ERROR: Could not find "%PY_FILE%" in:
        echo %CD%
        echo.
        echo Python files found here:
        dir /b *.py 2>nul
        echo.
        echo Edit PY_FILE at the top of this batch file to match your Python filename.
        pause
        exit /b 1
    )
)

py -3.12 --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3.12 was not found through the Windows py launcher.
    echo Install Python 3.12 and make sure the py launcher is available.
    pause
    exit /b 1
)

echo Upgrading pip, setuptools, wheel, and PyInstaller...
py -3.12 -m pip install --upgrade pip setuptools wheel pyinstaller
if errorlevel 1 (
    echo ERROR: Could not install or upgrade build dependencies.
    pause
    exit /b 1
)

echo.
echo Compiling "%PY_FILE%"...
py -3.12 -m PyInstaller --noconfirm --clean --onefile --windowed --exclude-module setuptools --exclude-module pkg_resources --name "%APP_NAME%" "%PY_FILE%"
if errorlevel 1 (
    echo.
    echo ERROR: The build failed. See the messages above for details.
    pause
    exit /b 1
)

echo.
echo Build complete.
echo Executable: "%CD%\dist\%APP_NAME%.exe"
pause
endlocal