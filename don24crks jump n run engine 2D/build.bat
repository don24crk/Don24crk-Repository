@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "LOG_FILE=%~dp0build_test.log"
set "TEST_LOG=%~dp0test_run.log"
echo [BUILD] Starte Build in %CD% > "%LOG_FILE%"
set PY_CMD=
where py >nul 2>nul && py -3.12 -c "import sys" >nul 2>nul && set PY_CMD=py -3.12
if not defined PY_CMD where py >nul 2>nul && py -3 -c "import sys" >nul 2>nul && set PY_CMD=py -3
if not defined PY_CMD where python >nul 2>nul && set PY_CMD=python
if not defined PY_CMD (
    echo FEHLER: Kein Python 3 im PATH gefunden.>> "%LOG_FILE%"
    echo FEHLER: Kein Python 3 im PATH gefunden.
    exit /b 1
)
echo [BUILD] Nutze %PY_CMD%>> "%LOG_FILE%"
if "%~1"=="--test" (
    echo [TEST] Starte don24crks_giana.py --play --level levels\level_1.txt>> "%TEST_LOG%"
    %PY_CMD% -B don24crks_giana.py --play --level levels\level_1.txt >> "%TEST_LOG%" 2>&1
    set RC=!ERRORLEVEL!
    echo [TEST] Beendet mit Exit-Code !RC!>> "%TEST_LOG%"
    exit /b !RC!
)
%PY_CMD% -m PyInstaller --noconfirm --onedir --windowed --name "GianaSisters_don24crk_Edition" --icon "C:\Users\Elias\AppData\Local\Temp\_MEI00002a3c2\don24crk_maker.ico" --add-data "giana_assets;giana_assets" --add-data "levels;levels" --add-data "project_data.json;." don24crks_giana.py >> "%LOG_FILE%" 2>&1
set RC=!ERRORLEVEL!
if not exist "dist\GianaSisters_don24crk_Edition\giana_assets" mkdir "dist\GianaSisters_don24crk_Edition\giana_assets" >nul 2>nul
if not exist "dist\GianaSisters_don24crk_Edition\levels" mkdir "dist\GianaSisters_don24crk_Edition\levels" >nul 2>nul
xcopy /E /I /Y "giana_assets" "dist\GianaSisters_don24crk_Edition\giana_assets" >nul 2>nul
xcopy /E /I /Y "levels" "dist\GianaSisters_don24crk_Edition\levels" >nul 2>nul
copy /Y "project_data.json" "dist\GianaSisters_don24crk_Edition\project_data.json" >nul 2>nul
exit /b !RC!
