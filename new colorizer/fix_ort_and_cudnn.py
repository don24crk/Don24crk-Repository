from __future__ import annotations

import py_compile
import re
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def fix_app_de() -> None:
    app_path = BASE_DIR / "app_de.py"
    if not app_path.exists():
        raise FileNotFoundError(f"app_de.py nicht gefunden: {app_path}")

    bak = app_path.with_suffix(".py.bak")
    if not bak.exists():
        shutil.copy2(app_path, bak)

    text = app_path.read_text(encoding="utf-8")

    # _create_ort_session-Block vorübergehend herauslösen, damit Imports sicher oben stehen
    block_match = re.search(
        r"# --- ORT_SESSION_CUDNN_GUARD ---[\s\S]*?return ort\.InferenceSession\([^\n]+\)\n?",
        text,
    )
    helper_block = block_match.group(0).strip() if block_match else ""
    if block_match:
        text = text[: block_match.start()] + text[block_match.end() :]

    # Fehlende Basis-Imports ergänzen (nach __future__ / Docstring)
    required_imports = [
        ("import sys", r"^\s*import\s+sys\b"),
        ("from pathlib import Path", r"^\s*from\s+pathlib\s+import\s+Path\b"),
        ("import onnxruntime as ort", r"^\s*import\s+onnxruntime\s+as\s+ort\b"),
    ]

    lines = text.splitlines(keepends=True)
    insert_idx = 0
    if lines and lines[0].lstrip().startswith(('"""', "'''")):
        quote = lines[0].lstrip()[:3]
        if lines[0].count(quote) >= 2:
            insert_idx = 1
        else:
            for i in range(1, len(lines)):
                if quote in lines[i]:
                    insert_idx = i + 1
                    break
    while insert_idx < len(lines) and lines[insert_idx].lstrip().startswith("from __future__"):
        insert_idx += 1

    existing = "".join(lines)
    missing = [stmt for stmt, pat in required_imports if not re.search(pat, existing, flags=re.MULTILINE)]
    if missing:
        addition = "".join(f"{stmt}\n" for stmt in missing)
        lines.insert(insert_idx, addition)
        text = "".join(lines)

    # Helper nach dem Import-Block sauber einfügen
    if not helper_block:
        helper_block = """# --- ORT_SESSION_CUDNN_GUARD ---
def _create_ort_session(model_path: Path):
    sess_opts = ort.SessionOptions()
    sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

    search_dirs = [
        Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent / "_internal")),
        Path(sys.executable).resolve().parent / "_internal",
        Path(sys.executable).resolve().parent,
    ]
    has_cudnn9 = any((d / "cudnn64_9.dll").is_file() for d in search_dirs if d.exists())
    available = set(ort.get_available_providers())

    providers = []
    if has_cudnn9 and "CUDAExecutionProvider" in available:
        providers.append("CUDAExecutionProvider")
    providers.append("CPUExecutionProvider")

    return ort.InferenceSession(str(model_path), sess_options=sess_opts, providers=providers)"""
    else:
        helper_block = helper_block.replace("def _create_ort_session(model_path: Path) -> ort.InferenceSession:", "def _create_ort_session(model_path: Path):")

    anchor = re.search(r"^(?:import |from ).*(?:\r?\n(?:import |from ).*)*", text, flags=re.MULTILINE)
    if anchor:
        pos = anchor.end()
        text = text[:pos] + "\n\n" + helper_block + "\n\n" + text[pos:].lstrip("\r\n")
    else:
        text = helper_block + "\n\n" + text

    app_path.write_text(text, encoding="utf-8")
    py_compile.compile(str(app_path), doraise=True)
    print(f"OK: {app_path} repariert und kompiliert.")


def fix_build_bat() -> None:
    bat_path = BASE_DIR / "build.bat"
    if not bat_path.exists():
        return
    text = bat_path.read_text(encoding="utf-8")
    # Auch .venv-build site-packages in der cuDNN-Suche berücksichtigen
    old_roots = "roots=[pathlib.Path(p) for p in site.getsitepackages() if p]"
    new_roots = (
        "roots=[pathlib.Path(p) for p in site.getsitepackages() if p] + "
        "[p for p in (pathlib.Path.cwd()/'.venv-build'/'Lib'/'site-packages',) if p.exists()]"
    )
    if old_roots in text and new_roots not in text:
        text = text.replace(old_roots, new_roots, 1)
        bat_path.write_text(text, encoding="utf-8")
        print(f"OK: {bat_path} erweitert.")


if __name__ == "__main__":
    fix_app_de()
    fix_build_bat()