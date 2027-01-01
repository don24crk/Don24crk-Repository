@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "DIST_DIR=dist\SuperMagicColorizerDE"
set "INTERNAL_DIR=%DIST_DIR%\_internal"
set "VENV_PY=%~dp0.venv-build\Scripts\python.exe"
set "BASE_PY="

echo [1/7] Ermittle Python-Interpreter...
if exist "build_py.cmd" (
    set "CANDIDATE_PY="
    call "build_py.cmd"
    if defined BUILD_PY set "CANDIDATE_PY=!BUILD_PY:"=!"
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

echo [2/7] Patche app_de.py...
if exist "patch_app_de.py" (
    "!BASE_PY!" "patch_app_de.py" || (
        echo FEHLER: patch_app_de.py fehlgeschlagen.
        pause
        exit /b 1
    )
) else (
    echo HINWEIS: patch_app_de.py nicht gefunden, ueberspringe.
)

echo [3/7] Patche SuperMagicColorizerDE.spec...
if exist "patch_spec.py" (
    "!BASE_PY!" "patch_spec.py" || (
        echo FEHLER: patch_spec.py fehlgeschlagen.
        pause
        exit /b 1
    )
) else (
    echo HINWEIS: patch_spec.py nicht gefunden, ueberspringe.
)

echo [4/7] Raeume alte Build-Artefakte auf...
if exist "build" rmdir /s /q "build"
if exist "%DIST_DIR%" rmdir /s /q "%DIST_DIR%"

echo [5/7] Kompiliere mit PyInstaller...
"!BASE_PY!" -m PyInstaller --noconfirm --clean "SuperMagicColorizerDE.spec"
if errorlevel 1 (
    echo FEHLER: PyInstaller-Build fehlgeschlagen.
    pause
    exit /b 1
)

if exist "models" (
    robocopy "models" "%DIST_DIR%\models" /E /NFL /NDL /NJH /NJS >nul
)
if exist "ffmpeg.exe" (
    copy /y "ffmpeg.exe" "%DIST_DIR%\ffmpeg.exe" >nul
)

echo [6/7] Pruefe version.txt (safehttpx, groovy)...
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
            if exist "!PKG_VER_TARGET!" (
                echo OK (Fallback): !PKG_VER_TARGET!
            ) else (
                echo FEHLER: Konnte %%P\version.txt nicht kopieren.
                pause
                exit /b 1
            )
        ) else (
            echo FEHLER: %%P\version.txt nicht gefunden.
            pause
            exit /b 1
        )
    )
)

echo [7/7] Pruefe cudnn64_9.dll im dist-Ordner...
if not exist "%INTERNAL_DIR%\cudnn64_9.dll" (
    for /f "delims=" %%D in ('"!BASE_PY!" -c "import os, pathlib, site; roots=[pathlib.Path(p) for p in site.getsitepackages() if p]; roots+=[pathlib.Path(os.environ[k])/'bin' for k in ('CUDA_PATH','CUDNN_PATH') if os.environ.get(k)]; hits=[str(f) for r in roots if r.exists() for f in r.rglob('cudnn*9*.dll')]; print('\n'.join(hits))" 2^>nul') do (
        if exist "%%D" copy /y "%%D" "%INTERNAL_DIR%\" >nul
    )
)
if exist "%INTERNAL_DIR%\cudnn64_9.dll" (
    echo OK: %INTERNAL_DIR%\cudnn64_9.dll
) else (
    echo WARNUNG: cudnn64_9.dll nicht gefunden. Bei Bedarf nvidia-cudnn-cu12 in .venv-build installieren.
)

echo.
echo FERTIG: %DIST_DIR%\SuperMagicColorizerDE.exe
pause