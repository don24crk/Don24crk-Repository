from __future__ import annotations

import py_compile
import re
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def backup_once(path: Path) -> None:
    bak = path.with_suffix(path.suffix + ".bak")
    if path.exists() and not bak.exists():
        shutil.copy2(path, bak)


def update_build_bat() -> None:
    build_path = BASE_DIR / "build.bat"
    if not build_path.exists():
        raise FileNotFoundError(f"build.bat nicht gefunden: {build_path}")

    backup_once(build_path)
    text = build_path.read_text(encoding="utf-8")

    new_cudnn_block = """echo [7/8] Integriere und pruefe cuDNN-9-DLLs in %INTERNAL_DIR%...
if not exist "%INTERNAL_DIR%" mkdir "%INTERNAL_DIR%"

set "CUDNN_COUNT=0"
set "CUDNN_FOUND="
for /f "delims=" %%D in ('"!BASE_PY!" -c "import os, pathlib, site; roots=[pathlib.Path(p) for p in site.getsitepackages() if p]; usp=site.getusersitepackages(); roots+=[pathlib.Path(usp)] if isinstance(usp,str) and usp else []; roots+=[pathlib.Path(os.environ[k])/'bin' for k in ('CUDA_PATH','CUDNN_PATH','CUDNN_ROOT') if os.environ.get(k)]; hits=[str(p) for r in roots if r.exists() for pat in ('cudnn64_9.dll','cudnn*9*.dll') for p in r.rglob(pat) if p.is_file()]; print('\\n'.join(dict.fromkeys(hits)))" 2^>nul') do (
    if exist "%%D" (
        copy /y "%%D" "%INTERNAL_DIR%\\" >nul && set /a CUDNN_COUNT+=1
        if not defined CUDNN_FOUND if /I "%%~nxD"=="cudnn64_9.dll" set "CUDNN_FOUND=%%D"
    )
)
echo Kopierte cuDNN-9-DLLs: !CUDNN_COUNT!

if exist "%INTERNAL_DIR%\\cudnn64_9.dll" (
    for %%A in ("%INTERNAL_DIR%\\cudnn64_9.dll") do (
        echo OK: %%A ^(%%~zA Bytes, Quelle: !CUDNN_FOUND!^)
    )
) else (
    echo FEHLER: cudnn64_9.dll konnte nicht in %INTERNAL_DIR% integriert werden.
    echo Hinweis: nvidia-cudnn-cu12 in .venv-build installieren oder CUDNN_PATH setzen.
    pause
    exit /b 1
)
if not exist "%INTERNAL_DIR%\\cudnn_ops64_9.dll" (
    echo WARNUNG: cudnn_ops64_9.dll fehlt in %INTERNAL_DIR% - pruefe nvidia-cudnn-cu12.
)"""

    pattern = re.compile(
        r"echo \[7/8\][^\r\n]*\r?\n.*?if exist \"%INTERNAL_DIR%\\cudnn64_9\.dll\"[\s\S]*?exit /b 1\r?\n\)",
        flags=re.MULTILINE,
    )
    if pattern.search(text):
        text = pattern.sub(new_cudnn_block, text, count=1)
    else:
        marker = "echo [8/8] Smoke-Check der Zielstruktur..."
        if marker in text:
            text = text.replace(marker, new_cudnn_block + "\n\n" + marker, 1)
        else:
            text = text.rstrip() + "\n\n" + new_cudnn_block + "\n"

    build_path.write_text(text, encoding="utf-8")
    print(f"Aktualisiert: {build_path}")


def update_app_de() -> None:
    app_path = BASE_DIR / "app_de.py"
    if not app_path.exists():
        raise FileNotFoundError(f"app_de.py nicht gefunden: {app_path}")

    backup_once(app_path)
    text = app_path.read_text(encoding="utf-8")

    helper_marker = "# --- ORT_SESSION_CUDNN_GUARD ---"
    if helper_marker not in text:
        helper_code = f"""{helper_marker}
def _create_ort_session(model_path: Path) -> ort.InferenceSession:
    sess_opts = ort.SessionOptions()
    sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

    search_dirs = [
        Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent / "_internal")),
        Path(sys.executable).resolve().parent / "_internal",
        Path(sys.executable).resolve().parent,
    ]
    has_cudnn9 = any((d / "cudnn64_9.dll").is_file() for d in search_dirs if d.exists())
    available = set(ort.get_available_providers())

    providers: list[str] = []
    if has_cudnn9 and "CUDAExecutionProvider" in available:
        providers.append("CUDAExecutionProvider")
    providers.append("CPUExecutionProvider")

    return ort.InferenceSession(str(model_path), sess_options=sess_opts, providers=providers)
"""
        anchor = re.search(
            r"^(?:import |from ).*(?:\r?\n(?:import |from ).*)*",
            text,
            flags=re.MULTILINE,
        )
        if anchor:
            pos = anchor.end()
            text = text[:pos] + "\n\n" + helper_code + text[pos:]
        else:
            text = helper_code + "\n\n" + text

    # Direkte InferenceSession-Aufrufe auf _create_ort_session umstellen
    text = re.sub(
        r"ort\.InferenceSession\(\s*str\(([^)]+)\)\s*,\s*sess_options=[^,\n]+,\s*providers=\[[^\]]+\]\s*\)",
        r"_create_ort_session(Path(\1))",
        text,
    )

    # Altlasten von prevent_thread_lock=True entfernen
    text = re.sub(
        r",?\s*prevent_thread_lock\s*=\s*True\s*,?",
        lambda m: ", " if (m.group(0).startswith(",") and m.group(0).endswith(",")) else "",
        text,
    )
    text = re.sub(r"\(\s*,\s*", "(", text)
    text = re.sub(r",\s*\)", ")", text)

    app_path.write_text(text, encoding="utf-8")
    py_compile.compile(str(app_path), doraise=True)
    print(f"Aktualisiert und geprüft: {app_path}")


def main() -> None:
    update_build_bat()
    update_app_de()


if __name__ == "__main__":
    main()