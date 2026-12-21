@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title don24crks 2D Jump n Run Maker - EXE Builder
cd /d "%~dp0"

set "SCRIPT_NAME=don24crk_maker.py"
if not exist "%~dp0%SCRIPT_NAME%" set "SCRIPT_NAME=don24crk_maker_16.py"
if not exist "%~dp0%SCRIPT_NAME%" set "SCRIPT_NAME=don24crk_maker_fixed.py"
if not exist "%~dp0%SCRIPT_NAME%" if exist "%~dp0don24crk_maker_6.py" set "SCRIPT_NAME=don24crk_maker_6.py"
if not exist "%~dp0%SCRIPT_NAME%" if exist "%~dp0don24crk_maker_3.py" set "SCRIPT_NAME=don24crk_maker_3.py"

rem Weitere Maker-Dateien automatisch erkennen (z. B. don24crk_maker(3).py).
if not exist "%~dp0%SCRIPT_NAME%" (
    for %%F in ("%~dp0don24crk_maker*.py") do (
        if exist "%%~fF" set "SCRIPT_NAME=%%~nxF"
    )
)
set "ENTRY_SCRIPT=%~dp0%SCRIPT_NAME%"
set "APP_NAME=don24crk_JumpNRun_Maker"

if not exist "%ENTRY_SCRIPT%" (
    echo FEHLER: Keine Maker-Python-Datei gefunden.
    exit /b 1
)

set "PY_CMD="
py -3.12 --version >nul 2>&1 && set "PY_CMD=py -3.12"
if not defined PY_CMD py -3 --version >nul 2>&1 && set "PY_CMD=py -3"
if not defined PY_CMD python --version >nul 2>&1 && set "PY_CMD=python"
if not defined PY_CMD (
    echo FEHLER: Python wurde nicht gefunden.
    exit /b 1
)

set "OUT_DIR=%~dp0dist"
set "WORK_DIR=%~dp0build\pyinstaller"
set "GIANA_SRC=%~dp0giana_assets"
if not exist "%GIANA_SRC%" mkdir "%GIANA_SRC%"

rem Testlauf-Modus: build.bat --test [--skip-title] [--level levels/datei.txt]
rem (ohne --level kommen alle Level aus project_data.json; nur so funktioniert der Live-Reload)
set "IS_TEST=0"
set "SKIP_TITLE=0"
set "LEVEL_ARG="
set "NEXT_IS_LEVEL=0"
for %%A in (%*) do (
    if "!NEXT_IS_LEVEL!"=="1" (
        set "LEVEL_ARG=%%~A"
        set "NEXT_IS_LEVEL=0"
    ) else if /I "%%~A"=="--test" (
        set "IS_TEST=1"
    ) else if /I "%%~A"=="--skip-title" (
        set "SKIP_TITLE=1"
    ) else if /I "%%~A"=="--level" (
        set "NEXT_IS_LEVEL=1"
    )
)

if "%IS_TEST%"=="1" (
    set "TEST_DIR=%~dp0_temp_giana_test_build"
    if not exist "!TEST_DIR!" mkdir "!TEST_DIR!"
    if not exist "!TEST_DIR!\giana_assets" mkdir "!TEST_DIR!\giana_assets"
    if not exist "!TEST_DIR!\giana_assets\sprites" mkdir "!TEST_DIR!\giana_assets\sprites"
    if not exist "!TEST_DIR!\giana_assets\tiles" mkdir "!TEST_DIR!\giana_assets\tiles"
    if not exist "!TEST_DIR!\giana_assets\sounds" mkdir "!TEST_DIR!\giana_assets\sounds"

    robocopy "%GIANA_SRC%" "!TEST_DIR!\giana_assets" /E /NFL /NDL /NJH /NJS /NC /NS >nul
    if errorlevel 8 echo WARNUNG: giana_assets konnte nicht vollstaendig kopiert werden.

    if exist "%~dp0levels" (
        robocopy "%~dp0levels" "!TEST_DIR!\levels" /E /NFL /NDL /NJH /NJS /NC /NS >nul
        if errorlevel 8 echo WARNUNG: levels konnte nicht vollstaendig kopiert werden.
    )

    rem Engine-Dateien nur uebernehmen, wenn sie den Revisions-Stempel tragen (veraltete Kopien werden ignoriert)
    for %%F in (don24crks_engine.py don24crks_giana.py) do (
        if exist "%~dp0%%F" (
            findstr /C:"SOURCE_REV" "%~dp0%%F" >nul 2>&1
            if not errorlevel 1 xcopy /Y /D /Q "%~dp0%%F" "!TEST_DIR!\" >nul
        )
        if exist "!TEST_DIR!\%%F" (
            findstr /C:"SOURCE_REV" "!TEST_DIR!\%%F" >nul 2>&1
            if errorlevel 1 del /Q "!TEST_DIR!\%%F" >nul 2>&1
        )
    )
    rem project_data.json nur kopieren, wenn neuer: der Maker schreibt es im Testordner live (Echtzeit-Update)
    for %%F in (don24crks_giana_live_watcher.py project_data.json don24crk_maker.ico) do (
        if exist "%~dp0%%F" xcopy /Y /D /Q "%~dp0%%F" "!TEST_DIR!\" >nul
    )

    if exist "%~dp0don24crk_maker.ico" copy /Y "%~dp0don24crk_maker.ico" "!TEST_DIR!\giana_assets\don24crk_maker.ico" >nul
    if exist "%~dp0build_assets\don24crk_maker.ico" if not exist "!TEST_DIR!\don24crk_maker.ico" copy /Y "%~dp0build_assets\don24crk_maker.ico" "!TEST_DIR!\don24crk_maker.ico" >nul

    call %PY_CMD% -c "import pygame" >nul 2>&1
    if errorlevel 1 (
        echo Installiere pygame...
        call %PY_CMD% -m pip install pygame
        if errorlevel 1 (
            echo FEHLER: pygame konnte nicht installiert werden.
            exit /b 1
        )
    )

    if not exist "!TEST_DIR!\don24crks_engine.py" (
        call %PY_CMD% -c "from pathlib import Path; import importlib.util; spec=importlib.util.spec_from_file_location('m', r'%ENTRY_SCRIPT%'); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); Path(r'!TEST_DIR!\don24crks_engine.py').write_text(mod.ENGINE_CORE_SOURCE, encoding='utf-8')" >nul 2>&1
    )
    if not exist "!TEST_DIR!\don24crks_giana.py" (
        call %PY_CMD% -c "from pathlib import Path; import importlib.util; spec=importlib.util.spec_from_file_location('m', r'%ENTRY_SCRIPT%'); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); Path(r'!TEST_DIR!\don24crks_giana.py').write_text(mod.GIANA_EDITION_SOURCE, encoding='utf-8')" >nul 2>&1
    )

    set "ENGINE_ENTRY=!TEST_DIR!\don24crks_giana.py"
    if not exist "!ENGINE_ENTRY!" (
        echo FEHLER: don24crks_giana.py konnte nicht bereitgestellt werden.
        exit /b 1
    )

    set "EXTRA_ARGS=--play"
    if "%SKIP_TITLE%"=="1" set "EXTRA_ARGS=!EXTRA_ARGS! --skip-title"
    if defined LEVEL_ARG set "EXTRA_ARGS=!EXTRA_ARGS! --level "!LEVEL_ARG!""

    echo Starte Testlauf aus "!TEST_DIR!" mit giana_assets...
    pushd "!TEST_DIR!"
    call %PY_CMD% "!ENGINE_ENTRY!" !EXTRA_ARGS! 1>"!TEST_DIR!\test_run.log" 2>&1
    set "TEST_RC=!ERRORLEVEL!"
    popd

    if not "!TEST_RC!"=="0" (
        echo FEHLER beim Testlauf (Exit-Code !TEST_RC!^):
        type "!TEST_DIR!\test_run.log"
        exit /b !TEST_RC!
    )
    exit /b 0
)

echo Verwende %PY_CMD%
call %PY_CMD% --version
call %PY_CMD% -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo Installiere PyInstaller und pygame...
    call %PY_CMD% -m pip install --upgrade pip pyinstaller pygame
    if errorlevel 1 (
        echo FEHLER: Installation von PyInstaller/pygame fehlgeschlagen.
        pause
        exit /b 1
    )
)

set "CONSOLE_FLAG=--windowed"
set "MODE_FLAG=--onefile"
for %%A in (%*) do (
    if /I "%%~A"=="--console" set "CONSOLE_FLAG=--console"
    if /I "%%~A"=="--onedir" set "MODE_FLAG=--onedir"
)

set "ICON_PATH="
if exist "%~dp0don24crk_maker.ico" set "ICON_PATH=%~dp0don24crk_maker.ico"
if not defined ICON_PATH if exist "%~dp0build_assets\don24crk_maker.ico" set "ICON_PATH=%~dp0build_assets\don24crk_maker.ico"

if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"
if not exist "%WORK_DIR%" mkdir "%WORK_DIR%"

set "ADD_DATA_ARGS=--add-data "%GIANA_SRC%;giana_assets""
if exist "%~dp0levels" set "ADD_DATA_ARGS=!ADD_DATA_ARGS! --add-data "%~dp0levels;levels""
if exist "%~dp0don24crks_engine.py" set "ADD_DATA_ARGS=!ADD_DATA_ARGS! --add-data "%~dp0don24crks_engine.py;.""
if exist "%~dp0don24crks_giana.py" set "ADD_DATA_ARGS=!ADD_DATA_ARGS! --add-data "%~dp0don24crks_giana.py;.""
if exist "%~dp0don24crks_giana_live_watcher.py" set "ADD_DATA_ARGS=!ADD_DATA_ARGS! --add-data "%~dp0don24crks_giana_live_watcher.py;.""
if exist "%~dp0project_data.json" set "ADD_DATA_ARGS=!ADD_DATA_ARGS! --add-data "%~dp0project_data.json;.""
if defined ICON_PATH set "ADD_DATA_ARGS=!ADD_DATA_ARGS! --add-data "!ICON_PATH!;.""

set "HIDDEN_IMPORTS=--hidden-import pygame --hidden-import don24crks_engine --hidden-import don24crks_giana"
if exist "%~dp0don24crks_giana_live_watcher.py" set "HIDDEN_IMPORTS=!HIDDEN_IMPORTS! --hidden-import don24crks_giana_live_watcher"

echo.
echo Baue %SCRIPT_NAME% als %APP_NAME%.exe (%MODE_FLAG% %CONSOLE_FLAG%) ...
if defined ICON_PATH (
    call %PY_CMD% -m PyInstaller --noconfirm %MODE_FLAG% %CONSOLE_FLAG% --clean --name "%APP_NAME%" --distpath "%OUT_DIR%" --workpath "%WORK_DIR%" --specpath "%WORK_DIR%" --collect-all pygame !HIDDEN_IMPORTS! !ADD_DATA_ARGS! --icon "%ICON_PATH%" "%ENTRY_SCRIPT%"
) else (
    call %PY_CMD% -m PyInstaller --noconfirm %MODE_FLAG% %CONSOLE_FLAG% --clean --name "%APP_NAME%" --distpath "%OUT_DIR%" --workpath "%WORK_DIR%" --specpath "%WORK_DIR%" --collect-all pygame !HIDDEN_IMPORTS! !ADD_DATA_ARGS! "%ENTRY_SCRIPT%"
)
if errorlevel 1 (
    echo.
    echo FEHLER: PyInstaller-Build fehlgeschlagen.
    pause
    exit /b 1
)

if exist "%OUT_DIR%\assets" rmdir /S /Q "%OUT_DIR%\assets"
robocopy "%GIANA_SRC%" "%OUT_DIR%\giana_assets" /E /NFL /NDL /NJH /NJS /NC /NS >nul
if errorlevel 8 echo WARNUNG: giana_assets konnte nicht vollstaendig kopiert werden.

if exist "%~dp0levels" (
    robocopy "%~dp0levels" "%OUT_DIR%\levels" /E /NFL /NDL /NJH /NJS /NC /NS >nul
    if errorlevel 8 echo WARNUNG: levels konnte nicht vollstaendig kopiert werden.
)

> "%OUT_DIR%\run_debug.bat" (
    echo @echo off
    echo cd /d "%%~dp0"
    echo set "PYTHONFAULTHANDLER=1"
    echo call "%APP_NAME%.exe" 1^> "crash.log" 2^>^&1
    echo echo Exit-Code: %%ERRORLEVEL%%
    echo type "crash.log"
    echo pause
)

> "%OUT_DIR%\run_test.bat" (
    echo @echo off
    echo cd /d "%%~dp0"
    echo call "%APP_NAME%.exe" --play 1^> "test_run.log" 2^>^&1
    echo pause
)

echo.
echo BUILD ERFOLGREICH: "%OUT_DIR%\%APP_NAME%.exe"
echo Testlauf-Skript: build.bat --test [--skip-title]
echo Debug-Build: build.bat --console
echo Startprotokoll: "%OUT_DIR%\run_debug.bat"
pause
endlocal