@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "DIST_DIR=dist\SuperMagicColorizerDE"
set "INTERNAL_DIR=%DIST_DIR%\_internal"
set "VENV_PY=%~dp0.venv-build\Scripts\python.exe"
set "BASE_PY="

echo [1/8] Ermittle Python-Interpreter...
if exist "build_py.cmd" (
    set "CANDIDATE_PY="
    call "build_py.cmd"
    if defined VENV_PY set "CANDIDATE_PY=!VENV_PY:"=!"
    if not defined CANDIDATE_PY if defined BUILD_PY set "CANDIDATE_PY=!BUILD_PY:"=!"
    set "BUILD_PY="
    if defined CANDIDATE_PY (
        echo !CANDIDATE_PY! | findstr /I /E "\\python.exe" >nul
        if not errorlevel 1 if exist "!CANDIDATE_PY!" set "BASE_PY=!CANDIDATE_PY!"
    )
)

if not defined BASE_PY if exist "%VENV_PY%" set "BASE_PY=%VENV_PY%"
if not defined BASE_PY (
    where python >nul 2>&1 && set "BASE_PY=python"
)
if not defined BASE_PY (
    where py >nul 2>&1 && set "BASE_PY=py -3"
)
if not defined BASE_PY (
    echo FEHLER: Kein gueltiger Python-Interpreter gefunden. Bitte zuerst fix_py.bat ausfuehren.
    pause
    exit /b 1
)
echo OK: BASE_PY="!BASE_PY!"

echo [2/8] Patche app_de.py...
if exist "patch_app_de.py" (
    "!BASE_PY!" "patch_app_de.py" || (
        echo FEHLER: patch_app_de.py fehlgeschlagen.
        pause
        exit /b 1
    )
) else (
    echo HINWEIS: patch_app_de.py nicht gefunden, ueberspringe.
)

echo [3/8] Patche SuperMagicColorizerDE.spec...
if exist "patch_spec.py" (
    "!BASE_PY!" "patch_spec.py" || (
        echo FEHLER: patch_spec.py fehlgeschlagen.
        pause
        exit /b 1
    )
) else (
    echo HINWEIS: patch_spec.py nicht gefunden, ueberspringe.
)

echo [4/8] Raeume alte Build-Artefakte auf...
if exist "build" rmdir /s /q "build"
if exist "%DIST_DIR%" rmdir /s /q "%DIST_DIR%"

echo [5/8] Kompiliere mit PyInstaller...
"!BASE_PY!" -m PyInstaller --noconfirm --clean "SuperMagicColorizerDE.spec"
if errorlevel 1 (
    echo FEHLER: PyInstaller-Build fehlgeschlagen.
    pause
    exit /b 1
)

if exist "models" (
    robocopy "models" "%DIST_DIR%\models" /E /NFL /NDL /NJH /NJS >nul
    if errorlevel 8 (
        echo FEHLER: Kopieren von models fehlgeschlagen.
        pause
        exit /b 1
    )
)
if exist "ffmpeg.exe" (
    copy /y "ffmpeg.exe" "%DIST_DIR%\ffmpeg.exe" >nul
)

echo [6/8] Pruefe version.txt (safehttpx, groovy)...
for %%P in (safehttpx groovy) do (
    set "PKG_VER_TARGET=%INTERNAL_DIR%\%%P\version.txt"
    if exist "!PKG_VER_TARGET!" (
        echo OK: !PKG_VER_TARGET!
    ) else (
        set "PKG_VER_SOURCE="
        for /f "delims=" %%S in ('"!BASE_PY!" -c "import pathlib, %%P as m; p = pathlib.Path(m.__file__).parent / 'version.txt'; print(p if p.exists() else '')" 2^>nul') do (
            set "PKG_VER_SOURCE=%%S"
        )
        if defined PKG_VER_SOURCE (
            if not exist "%INTERNAL_DIR%\%%P" mkdir "%INTERNAL_DIR%\%%P"
            copy /y "!PKG_VER_SOURCE!" "!PKG_VER_TARGET!" >nul
            if not exist "!PKG_VER_TARGET!" (
                echo FEHLER: Konnte %%P\version.txt nicht kopieren.
                pause
                exit /b 1
            )
            echo OK (Fallback): !PKG_VER_TARGET!
        ) else (
            echo FEHLER: %%P\version.txt nicht gefunden.
            pause
            exit /b 1
        )
    )
)

echo [7/8] Integriere und pruefe cuDNN-9-DLLs in %INTERNAL_DIR%...
if not exist "%INTERNAL_DIR%" mkdir "%INTERNAL_DIR%"

set "CUDNN_FOUND="
for /f "delims=" %%D in ('"!BASE_PY!" -c "import os, pathlib, site; roots=[pathlib.Path(p) for p in site.getsitepackages() if p] + [p for p in (pathlib.Path.cwd()/'.venv-build'/'Lib'/'site-packages',) if p.exists()]; usp=site.getusersitepackages(); roots+=[pathlib.Path(usp)] if isinstance(usp,str) and usp else []; roots+=[pathlib.Path(os.environ[k])/'bin' for k in ('CUDA_PATH','CUDNN_PATH','CUDNN_ROOT') if os.environ.get(k)]; hits=[str(p) for r in roots if r.exists() for pat in ('cudnn64_9.dll','cudnn*9*.dll') for p in r.rglob(pat) if p.is_file()]; print('\n'.join(dict.fromkeys(hits)))" 2^>nul') do (
    if exist "%%D" (
        copy /y "%%D" "%INTERNAL_DIR%\" >nul
        if not defined CUDNN_FOUND if /I "%%~nxD"=="cudnn64_9.dll" set "CUDNN_FOUND=%%D"
    )
)

if exist "%INTERNAL_DIR%\cudnn64_9.dll" (
    for %%A in ("%INTERNAL_DIR%\cudnn64_9.dll") do (
        echo OK: %%A ^(%%~zA Bytes, Quelle: !CUDNN_FOUND!^)
    )
) else (
    echo FEHLER: cudnn64_9.dll konnte nicht in %INTERNAL_DIR% integriert werden.
    echo Hinweis: nvidia-cudnn-cu12 in .venv-build installieren oder CUDNN_PATH setzen.
    pause
    exit /b 1
)

echo [7/8] Integriere und pruefe cuDNN-9-DLLs in %INTERNAL_DIR%...
if not exist "%INTERNAL_DIR%" mkdir "%INTERNAL_DIR%"

set "CUDNN_COUNT=0"
set "CUDNN_FOUND="
for /f "delims=" %%D in ('"!BASE_PY!" -c "import os, pathlib, site; roots=[pathlib.Path(p) for p in site.getsitepackages() if p]; usp=site.getusersitepackages(); roots+=[pathlib.Path(usp)] if isinstance(usp,str) and usp else []; roots+=[pathlib.Path(os.environ[k])/'bin' for k in ('CUDA_PATH','CUDNN_PATH','CUDNN_ROOT') if os.environ.get(k)]; hits=[str(p) for r in roots if r.exists() for pat in ('cudnn64_9.dll','cudnn*9*.dll') for p in r.rglob(pat) if p.is_file()]; print('\n'.join(dict.fromkeys(hits)))" 2^>nul') do (
    if exist "%%D" (
        copy /y "%%D" "%INTERNAL_DIR%\" >nul && set /a CUDNN_COUNT+=1
        if not defined CUDNN_FOUND if /I "%%~nxD"=="cudnn64_9.dll" set "CUDNN_FOUND=%%D"
    )
)
echo Kopierte cuDNN-9-DLLs: !CUDNN_COUNT!

if exist "%INTERNAL_DIR%\cudnn64_9.dll" (
    for %%A in ("%INTERNAL_DIR%\cudnn64_9.dll") do (
        echo OK: %%A ^(%%~zA Bytes, Quelle: !CUDNN_FOUND!^)
    )
) else (
    echo FEHLER: cudnn64_9.dll konnte nicht in %INTERNAL_DIR% integriert werden.
    echo Hinweis: nvidia-cudnn-cu12 in .venv-build installieren oder CUDNN_PATH setzen.
    pause
    exit /b 1
)
if not exist "%INTERNAL_DIR%\cudnn_ops64_9.dll" (
    echo WARNUNG: cudnn_ops64_9.dll fehlt in %INTERNAL_DIR% - pruefe nvidia-cudnn-cu12.
)

echo [8/8] Smoke-Check der Zielstruktur...
for %%F in ("%DIST_DIR%\SuperMagicColorizerDE.exe" "%INTERNAL_DIR%\cudnn64_9.dll") do (
    if not exist "%%~F" (
        echo FEHLER: Fehlt im Build: %%~F
        pause
        exit /b 1
    )
)
if not exist "%DIST_DIR%\ffmpeg.exe" echo WARNUNG: ffmpeg.exe fehlt in %DIST_DIR%\
if not exist "%DIST_DIR%\models" echo WARNUNG: models-Ordner fehlt in %DIST_DIR%\

echo.
echo FERTIG: %DIST_DIR%\SuperMagicColorizerDE.exe
pause