Save this as **`build_exe.bat`** beside `kodi_live_tv_addons_generator.py`, then double-click it. It installs PyInstaller if needed and builds a standalone console executable in the `dist` folder. Python 3.12 must be installed.

:::CODE_START:::
@echo off
setlocal
cd /d "%~dp0"

set "SCRIPT=kodi_live_tv_addons_generator.py"
set "APP_NAME=KodiLiveTVAddonsGenerator"

if not exist "%SCRIPT%" (
    echo Error: "%SCRIPT%" was not found beside this batch file.
    pause
    exit /b 1
)

where py >nul 2>nul
if not errorlevel 1 (
    set "PYTHON=py -3.12"
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo Error: Python 3.12 was not found. Install it and try again.
        pause
        exit /b 1
    )
    set "PYTHON=python"
)

echo Installing or updating PyInstaller...
%PYTHON% -m pip install --upgrade pyinstaller
if errorlevel 1 (
    echo Error: Could not install PyInstaller.
    pause
    exit /b 1
)

echo.
echo Building %APP_NAME%.exe...
%PYTHON% -m PyInstaller --onefile --console --clean --name "%APP_NAME%" "%SCRIPT%"
if errorlevel 1 (
    echo Error: The executable build failed.
    pause
    exit /b 1
)

echo.
echo Build complete: "%~dp0dist\%APP_NAME%.exe"
pause
endlocal
:::CODE_END:::