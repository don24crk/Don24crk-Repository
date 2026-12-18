@echo off
chcp 65001 >nul
title don24crks 2D Jump n Run Maker - EXE Builder

cd /d "%~dp0"

set "PY_CMD=py -3.12"
%PY_CMD% --version >nul 2>&1
if errorlevel 1 (
    set "PY_CMD=python"
)

echo Pruefe Python und PyInstaller...
%PY_CMD% --version
%PY_CMD% -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller nicht gefunden. Installiere PyInstaller...
    %PY_CMD% -m pip install --upgrade pip pyinstaller pygame
    if errorlevel 1 (
        echo FEHLER: Installation von PyInstaller/Pygame fehlgeschlagen.
        pause
        exit /b 1
    )
)

set "ICO_FILE=don24crk_maker.ico"
set "FALLBACK_ICO=build_assets\don24crk_maker.ico"
set "SRC_WEBP=ico.webp"
set "ICON_PATH="

if exist "%~dp0%ICO_FILE%" (
    set "ICON_PATH=%~dp0%ICO_FILE%"
) else if exist "%~dp0%FALLBACK_ICO%" (
    set "ICON_PATH=%~dp0%FALLBACK_ICO%"
) else if exist "%~dp0%SRC_WEBP%" (
    if not exist "%~dp0build_assets" mkdir "%~dp0build_assets"
    echo Wandle %SRC_WEBP% in %FALLBACK_ICO% um...
    %PY_CMD% -c "import io, struct, sys, pygame; pygame.init(); base = pygame.image.load(sys.argv[1]).convert_alpha(); sizes = [256, 64, 48, 32, 16]; pngs = []; [ (lambda b=io.BytesIO(): (pygame.image.save(pygame.transform.smoothscale(base, (s, s)), b, 'PNG'), pngs.append((s, b.getvalue()))))() for s in sizes ]; header = struct.pack('<HHH', 0, 1, len(pngs)); offset = 6 + 16 * len(pngs); entries = bytearray(); blobs = bytearray(); [ (entries.extend(struct.pack('<BBBBHHII', 0 if s>=256 else s, 0 if s>=256 else s, 0, 0, 1, 32, len(data), offset)), blobs.extend(data), globals().__setitem__('offset', offset + len(data))) for s, data in pngs ]; open(sys.argv[2], 'wb').write(header + entries + blobs)" "%~dp0%SRC_WEBP%" "%~dp0%FALLBACK_ICO%" >nul 2>&1
    if exist "%~dp0%FALLBACK_ICO%" set "ICON_PATH=%~dp0%FALLBACK_ICO%"
)

echo.
echo Kompiliere don24crk_maker.py zu einer .exe...
if defined ICON_PATH (
    %PY_CMD% -m PyInstaller --noconfirm --onefile --windowed --clean --icon "%ICON_PATH%" --add-data "%ICON_PATH%;." --name "don24crk_JumpNRun_Maker" "%~dp0don24crk_maker.py"
) else (
    echo HINWEIS: %ICO_FILE% nicht gefunden, baue EXE ohne eigenes Icon.
    %PY_CMD% -m PyInstaller --noconfirm --onefile --windowed --clean --name "don24crk_JumpNRun_Maker" "%~dp0don24crk_maker.py"
)

if errorlevel 1 (
    echo FEHLER: Kompilierung ist fehlgeschlagen.
    pause
    exit /b 1
)

echo.
echo FERTIG! Die EXE liegt im Ordner "%~dp0dist\don24crk_JumpNRun_Maker.exe".
pause