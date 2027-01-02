from __future__ import annotations

import py_compile
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

FILES: dict[str, str] = {
    "pyi_rth_cuda_ort.py": """import os
import sys
from pathlib import Path

if sys.platform.startswith("win"):
    roots = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        internal_dir = Path(getattr(sys, "_MEIPASS", exe_dir / "_internal")).resolve()
        roots.extend([exe_dir, internal_dir, exe_dir / "_internal"])
    else:
        roots.append(Path(__file__).resolve().parent)

    candidate_dirs = []
    for root in roots:
        if not root.exists():
            continue
        candidate_dirs.append(root)
        for rel in (
            Path("onnxruntime") / "capi",
            Path("nvidia") / "cudnn" / "bin",
            Path("nvidia") / "cublas" / "bin",
            Path("nvidia") / "cuda_runtime" / "bin",
        ):
            p = root / rel
            if p.is_dir():
                candidate_dirs.append(p)
        nvidia_dir = root / "nvidia"
        if nvidia_dir.is_dir():
            for bin_dir in nvidia_dir.rglob("bin"):
                if bin_dir.is_dir():
                    candidate_dirs.append(bin_dir)

    seen = set()
    path_prefix = []
    for d in candidate_dirs:
        key = str(d).lower()
        if key in seen:
            continue
        seen.add(key)
        path_prefix.append(str(d))
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(str(d))
            except OSError:
                pass

    if path_prefix:
        os.environ["PATH"] = (
            os.pathsep.join(path_prefix) + os.pathsep + os.environ.get("PATH", "")
        )
""",
    "patch_app_de.py": """import re
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
app_path = BASE_DIR / "app_de.py"

if not app_path.exists():
    raise FileNotFoundError(f"app_de.py nicht gefunden: {app_path}")

backup_path = app_path.with_suffix(".py.bak")
if not backup_path.exists():
    shutil.copy2(app_path, backup_path)

text = app_path.read_text(encoding="utf-8")
changes: list[str] = []

if "import onnxruntime as ort" not in text and "import onnxruntime" not in text:
    text = "import onnxruntime as ort\\n" + text
    changes.append("import onnxruntime as ort")

helper_marker = "# --- PYINSTALLER_PATH_HELPER ---"
if helper_marker not in text:
    helper_code = f\"\"\"{helper_marker}
def _get_app_roots() -> list[Path]:
    roots: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        meipass = Path(getattr(sys, "_MEIPASS", exe_dir / "_internal")).resolve()
        roots.extend([exe_dir, meipass, exe_dir / "_internal"])
    roots.append(Path(__file__).resolve().parent)
    unique: list[Path] = []
    seen: set[str] = set()
    for r in roots:
        key = str(r).lower()
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique
\"\"\"
    anchor = re.search(
        r"^(?:import |from ).*(?:\\r?\\n(?:import |from ).*)*",
        text,
        flags=re.MULTILINE,
    )
    if anchor:
        insert_pos = anchor.end()
        text = text[:insert_pos] + "\\n\\n" + helper_code + text[insert_pos:]
        changes.append("_get_app_roots() helper")

fallback_marker = "# --- CUDNN_CPU_FALLBACK ---"
if fallback_marker not in text:
    run_pattern = re.compile(
        r"([ \\t]+)outputs\\s*=\\s*self\\.session\\.run\\(\\s*None\\s*,\\s*\\{([^}]+)\\}\\s*\\)",
        flags=re.MULTILINE,
    )
    match = run_pattern.search(text)
    if match:
        indent = match.group(1)
        feed_expr = match.group(2).strip()
        replacement = (
            f"{indent}try:\\n"
            f"{indent}    outputs = self.session.run(None, {{{feed_expr}}})\\n"
            f"{indent}except Exception as exc:\\n"
            f"{indent}    {fallback_marker}\\n"
            f"{indent}    msg = str(exc).lower()\\n"
            f"{indent}    is_cudnn_error = any(\\n"
            f'{indent}        token in msg for token in ("cudnn", "requirecudnnhandle", "loadlibrary", "cudnn64_9.dll")\\n'
            f"{indent}    )\\n"
            f'{indent}    active_providers = getattr(self.session, "get_providers", lambda: [])()\\n'
            f'{indent}    if not is_cudnn_error or active_providers == ["CPUExecutionProvider"]:\\n'
            f"{indent}        raise\\n"
            f"{indent}    sess_opts = ort.SessionOptions()\\n"
            f"{indent}    sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL\\n"
            f'{indent}    self.session = ort.InferenceSession(str(self.path), sess_options=sess_opts, providers=["CPUExecutionProvider"])\\n'
            f"{indent}    if hasattr(self, 'input_name') and self.session.get_inputs():\\n"
            f"{indent}        self.input_name = self.session.get_inputs()[0].name\\n"
            f"{indent}    outputs = self.session.run(None, {{{feed_expr}}})"
        )
        text = run_pattern.sub(replacement, text, count=1)
        changes.append("infer_bgr cuDNN CPU fallback")

cleaned_launch = re.sub(
    r",?\\s*prevent_thread_lock\\s*=\\s*True\\s*,?",
    lambda m: ", " if (m.group(0).startswith(",") and m.group(0).endswith(",")) else "",
    text,
)
cleaned_launch = re.sub(r"\\(\\s*,\\s*", "(", cleaned_launch)
cleaned_launch = re.sub(r",\\s*\\)", ")", cleaned_launch)
if cleaned_launch != text:
    text = cleaned_launch
    changes.append("remove prevent_thread_lock=True")

app_path.write_text(text, encoding="utf-8")
print(f"Aktualisiert: {app_path} (Backup: {backup_path.name})")
print("Angewendete Patches:", ", ".join(changes) if changes else "keine neuen Änderungen nötig")

verify_text = app_path.read_text(encoding="utf-8")
remaining_matches = [
    (idx, line.strip())
    for idx, line in enumerate(verify_text.splitlines(), start=1)
    if "prevent_thread_lock" in line
]
if remaining_matches:
    print("WARNUNG: prevent_thread_lock noch vorhanden in app_de.py:")
    for line_no, content in remaining_matches:
        print(f"  Zeile {line_no}: {content}")
else:
    print("OK: Keine prevent_thread_lock-Referenzen in app_de.py gefunden.")

compile(verify_text, str(app_path), "exec")
print("OK: py_compile / Syntaxprüfung bestanden.")
""",
    "patch_spec.py": """import os
import re
import site
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
spec_path = BASE_DIR / "SuperMagicColorizerDE.spec"

if not spec_path.exists():
    raise FileNotFoundError(f"Spec-Datei nicht gefunden: {spec_path}")

text = spec_path.read_text(encoding="utf-8")

cleaned_lines = [
    line
    for line in text.splitlines()
    if "%%" not in line and not line.lstrip().startswith(("set ", "echo ", "if exist "))
]
text = "\\n".join(cleaned_lines) + "\\n"

good_block = (
    'if "SPECPATH" in globals():\\n'
    "    spec_root = Path(SPECPATH).resolve()\\n"
    'elif "__file__" in globals():\\n'
    "    spec_root = Path(__file__).resolve().parent\\n"
    "else:\\n"
    "    spec_root = Path.cwd().resolve()"
)
spec_root_pattern = re.compile(r"^spec_root\\s*=.*$", flags=re.MULTILINE)
if spec_root_pattern.search(text):
    text = spec_root_pattern.sub(good_block, text, count=1)

old_import = (
    "from PyInstaller.utils.hooks import "
    "collect_all, collect_data_files, collect_dynamic_libs"
)
if "copy_metadata" not in text and old_import in text:
    text = text.replace(old_import, old_import + ", copy_metadata", 1)

old_pkgs = 'for pkg in ("gradio", "gradio_client", "onnxruntime"):'
if '"groovy"' not in text and old_pkgs in text:
    text = text.replace(
        old_pkgs,
        'for pkg in ("gradio", "gradio_client", "safehttpx", "groovy", "onnxruntime"):',
        1,
    )

if "cudnn*9*.dll" not in text and '"cudnn_*.dll",' in text:
    text = text.replace(
        '"cudnn_*.dll",',
        '"cudnn_*.dll",\\n        "cudnn*9*.dll",',
        1,
    )

hook_ref = 'str(spec_root / "pyi_rth_cuda_ort.py")'
if hook_ref not in text:
    if "runtime_hooks=[]," in text:
        text = text.replace("runtime_hooks=[],", f"runtime_hooks=[{hook_ref}],", 1)
    elif "runtime_hooks=[" in text:
        text = re.sub(
            r"runtime_hooks=\\[([^\\]]*)\\]",
            lambda m: f"runtime_hooks=[{hook_ref}, {m.group(1)}]" if m.group(1).strip() else f"runtime_hooks=[{hook_ref}]",
            text,
            count=1,
        )

cudnn_block = \"\"\"
# --- CUDNN_9_INTERNAL ---
_cudnn_roots = []
for _sp in list(site.getsitepackages()) + ([site.getusersitepackages()] if site.getusersitepackages() else []):
    if _sp:
        _cudnn_roots.append(Path(_sp) / "nvidia" / "cudnn" / "bin")
        _cudnn_roots.append(Path(_sp) / "nvidia")
for _env in ("CUDNN_PATH", "CUDNN_ROOT", "CUDA_PATH"):
    _val = os.environ.get(_env)
    if _val:
        _cudnn_roots.append(Path(_val) / "bin")

for _root in _cudnn_roots:
    if not _root.exists():
        continue
    for _pat in ("cudnn64_9.dll", "cudnn*9*.dll"):
        _hits = list(_root.rglob(_pat))
        if _hits:
            for _dll in _hits:
                if _dll.is_file():
                    binaries.append((str(_dll), "."))
            break
\"\"\".strip()

if "# --- CUDNN_9_INTERNAL ---" not in text:
    for marker in ("binaries = dedupe_entries(binaries)", "a = Analysis("):
        if marker in text:
            text = text.replace(marker, cudnn_block + "\\n\\n" + marker, 1)
            break

meta_block = \"\"\"
for meta_pkg in ("gradio", "gradio_client", "safehttpx", "groovy", "huggingface_hub"):
    try:
        datas.extend(copy_metadata(meta_pkg))
    except Exception:
        pass
\"\"\".strip()

version_fallback = \"\"\"
for pkg_name in ("safehttpx", "groovy"):
    for sp in list(site.getsitepackages()) + [site.getusersitepackages()]:
        if not sp:
            continue
        ver_file = Path(sp) / pkg_name / "version.txt"
        if ver_file.is_file():
            datas.append((str(ver_file), pkg_name))
            break
\"\"\".strip()

for marker in ("datas = dedupe_entries(datas)", "datas = list(dict.fromkeys(datas))"):
    if marker in text:
        insertions = []
        if "copy_metadata(meta_pkg)" not in text:
            insertions.append(meta_block)
        if 'for pkg_name in ("safehttpx", "groovy"):' not in text:
            insertions.append(version_fallback)
        if insertions:
            text = text.replace(marker, "\\n\\n".join(insertions) + "\\n\\n" + marker, 1)
        break

spec_path.write_text(text, encoding="utf-8")
print(f"Aktualisiert: {spec_path}")
""",
    "fix_py.bat": """@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "FOUND_PY="
set "VENV_DIR=.venv-build"
set "VENV_PY=%VENV_DIR%\\Scripts\\python.exe"

echo [1/5] Suche Python / py-Launcher...
where python >nul 2>&1 && set "FOUND_PY=python"
if not defined FOUND_PY (
    where py >nul 2>&1 && set "FOUND_PY=py -3"
)
if not defined FOUND_PY (
    for /d %%D in ("%LocalAppData%\\Programs\\Python\\Python3*" "C:\\Python3*") do (
        if exist "%%D\\python.exe" (
            set "FOUND_PY=%%D\\python.exe"
            goto :found_py
        )
    )
)

:found_py
if not defined FOUND_PY (
    echo Kein Python gefunden. Pruefe winget...
    where winget >nul 2>&1
    if errorlevel 1 (
        echo FEHLER: Weder Python noch winget gefunden. Bitte Python 3.11/3.12 manuell installieren.
        pause
        exit /b 1
    )
    winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
    for /d %%D in ("%LocalAppData%\\Programs\\Python\\Python3*") do (
        if exist "%%D\\python.exe" set "FOUND_PY=%%D\\python.exe"
    )
)

if not defined FOUND_PY (
    echo FEHLER: Python konnte nicht automatisch bereitgestellt werden.
    pause
    exit /b 1
)

echo [2/5] Pruefe .venv-build...
if not exist "%VENV_PY%" (
    %FOUND_PY% -m venv "%VENV_DIR%" || (echo FEHLER: venv-Erstellung fehlgeschlagen. & pause & exit /b 1)
)

echo [3/5] Aktualisiere pip, wheel, setuptools und PyInstaller...
"%VENV_PY%" -m pip install --upgrade pip wheel setuptools pyinstaller || (echo FEHLER: pip-Update fehlgeschlagen. & pause & exit /b 1)

echo [4/5] Pruefe Kernpakete...
"%VENV_PY%" -c "import gradio, onnxruntime, cv2, numpy, PIL, safehttpx, groovy; print('Imports OK')" || (
    "%VENV_PY%" -m pip install gradio onnxruntime-gpu opencv-python numpy Pillow safehttpx groovy || (
        echo FEHLER: Paketinstallation fehlgeschlagen.
        pause
        exit /b 1
    )
)

echo [5/5] Schreibe build_py.cmd...
(
    echo @echo off
    echo set "VENV_PY=%~dp0.venv-build\\Scripts\\python.exe"
) > "build_py.cmd"

echo FERTIG: Python-Umgebung repariert.
pause
""",
    "build.bat": """@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "DIST_DIR=dist\\SuperMagicColorizerDE"
set "INTERNAL_DIR=%DIST_DIR%\\_internal"
set "VENV_PY=%~dp0.venv-build\\Scripts\\python.exe"
set "BASE_PY="

echo [1/7] Ermittle Python-Interpreter...
if exist "build_py.cmd" (
    set "CANDIDATE_PY="
    call "build_py.cmd"
    if defined VENV_PY set "CANDIDATE_PY=!VENV_PY:"=!"
    if not defined CANDIDATE_PY if defined BUILD_PY set "CANDIDATE_PY=!BUILD_PY:"=!"
    set "BUILD_PY="
    if defined CANDIDATE_PY (
        echo !CANDIDATE_PY! | findstr /I /E "\\\\python.exe" >nul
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
)

echo [3/7] Patche SuperMagicColorizerDE.spec...
if exist "patch_spec.py" (
    "!BASE_PY!" "patch_spec.py" || (
        echo FEHLER: patch_spec.py fehlgeschlagen.
        pause
        exit /b 1
    )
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
    robocopy "models" "%DIST_DIR%\\models" /E /NFL /NDL /NJH /NJS >nul
)
if exist "ffmpeg.exe" (
    copy /y "ffmpeg.exe" "%DIST_DIR%\\ffmpeg.exe" >nul
)

echo [6/7] Pruefe version.txt (safehttpx, groovy)...
for %%P in (safehttpx groovy) do (
    set "PKG_VER_TARGET=%INTERNAL_DIR%\\%%P\\version.txt"
    if exist "!PKG_VER_TARGET!" (
        echo OK: !PKG_VER_TARGET!
    ) else (
        set "PKG_VER_SOURCE="
        for /f "delims=" %%S in ('"!BASE_PY!" -c "import pathlib, %%P as m; p = pathlib.Path(m.__file__).parent / 'version.txt'; print(p if p.exists() else '')" 2^>nul') do (
            set "PKG_VER_SOURCE=%%S"
        )
        if defined PKG_VER_SOURCE (
            if not exist "%INTERNAL_DIR%\\%%P" mkdir "%INTERNAL_DIR%\\%%P"
            copy /y "!PKG_VER_SOURCE!" "!PKG_VER_TARGET!" >nul
            if not exist "!PKG_VER_TARGET!" (
                echo FEHLER: Konnte %%P\\version.txt nicht kopieren.
                pause
                exit /b 1
            )
            echo OK (Fallback): !PKG_VER_TARGET!
        ) else (
            echo FEHLER: %%P\\version.txt nicht gefunden.
            pause
            exit /b 1
        )
    )
)

echo [7/7] Integriere und pruefe cudnn64_9.dll in %INTERNAL_DIR%...
if not exist "%INTERNAL_DIR%" mkdir "%INTERNAL_DIR%"

set "CUDNN_FOUND="
for /f "delims=" %%D in ('"!BASE_PY!" -c "import os, pathlib, site; roots=[pathlib.Path(p) for p in site.getsitepackages() if p]; usp=site.getusersitepackages(); roots+=[pathlib.Path(usp)] if isinstance(usp,str) and usp else []; roots+=[pathlib.Path(os.environ[k])/'bin' for k in ('CUDA_PATH','CUDNN_PATH','CUDNN_ROOT') if os.environ.get(k)]; hits=[str(p) for r in roots if r.exists() for pat in ('cudnn64_9.dll','cudnn*9*.dll') for p in r.rglob(pat) if p.is_file()]; print('\\n'.join(dict.fromkeys(hits)))" 2^>nul') do (
    if exist "%%D" (
        copy /y "%%D" "%INTERNAL_DIR%\\" >nul
        if not defined CUDNN_FOUND if /I "%%~nxD"=="cudnn64_9.dll" set "CUDNN_FOUND=%%D"
    )
)

if exist "%INTERNAL_DIR%\\cudnn64_9.dll" (
    for %%A in ("%INTERNAL_DIR%\\cudnn64_9.dll") do (
        echo OK: %%A ^(%%~zA Bytes, Quelle: !CUDNN_FOUND!^)
    )
) else (
    echo FEHLER: cudnn64_9.dll konnte nicht in %INTERNAL_DIR% integriert werden.
    pause
    exit /b 1
)

echo.
echo FERTIG: %DIST_DIR%\\SuperMagicColorizerDE.exe
pause
""",
}


def main() -> None:
    updated: list[str] = []
    for filename, content in FILES.items():
        target = BASE_DIR / filename
        if target.exists():
            bak = target.with_suffix(target.suffix + ".bak")
            if not bak.exists():
                shutil.copy2(target, bak)
        target.write_text(content, encoding="utf-8")
        updated.append(filename)
        if filename.endswith(".py"):
            py_compile.compile(str(target), doraise=True)

    print("Aktualisiert und syntaktisch geprüft:", ", ".join(updated))
    patch_app = BASE_DIR / "patch_app_de.py"
    if (BASE_DIR / "app_de.py").exists() and patch_app.exists():
        import subprocess

        subprocess.run([sys.executable, str(patch_app)], check=True)
    patch_spec = BASE_DIR / "patch_spec.py"
    if (BASE_DIR / "SuperMagicColorizerDE.spec").exists() and patch_spec.exists():
        import subprocess

        subprocess.run([sys.executable, str(patch_spec)], check=True)


if __name__ == "__main__":
    main()