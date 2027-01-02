import re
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
    text = "import onnxruntime as ort\n" + text
    changes.append("import onnxruntime as ort")

helper_marker = "# --- PYINSTALLER_PATH_HELPER ---"
if helper_marker not in text:
    helper_code = f"""{helper_marker}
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
"""
    anchor = re.search(
        r"^(?:import |from ).*(?:\r?\n(?:import |from ).*)*",
        text,
        flags=re.MULTILINE,
    )
    if anchor:
        insert_pos = anchor.end()
        text = text[:insert_pos] + "\n\n" + helper_code + text[insert_pos:]
        changes.append("_get_app_roots() helper")

fallback_marker = "# --- CUDNN_CPU_FALLBACK ---"
if fallback_marker not in text:
    run_pattern = re.compile(
        r"([ \t]+)outputs\s*=\s*self\.session\.run\(\s*None\s*,\s*\{([^}]+)\}\s*\)",
        flags=re.MULTILINE,
    )
    match = run_pattern.search(text)
    if match:
        indent = match.group(1)
        feed_expr = match.group(2).strip()
        replacement = (
            f"{indent}try:\n"
            f"{indent}    outputs = self.session.run(None, {{{feed_expr}}})\n"
            f"{indent}except Exception as exc:\n"
            f"{indent}    {fallback_marker}\n"
            f"{indent}    msg = str(exc).lower()\n"
            f"{indent}    is_cudnn_error = any(\n"
            f'{indent}        token in msg for token in ("cudnn", "requirecudnnhandle", "loadlibrary", "cudnn64_9.dll")\n'
            f"{indent}    )\n"
            f'{indent}    active_providers = getattr(self.session, "get_providers", lambda: [])()\n'
            f'{indent}    if not is_cudnn_error or active_providers == ["CPUExecutionProvider"]:\n'
            f"{indent}        raise\n"
            f"{indent}    sess_opts = ort.SessionOptions()\n"
            f"{indent}    sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL\n"
            f'{indent}    self.session = ort.InferenceSession(str(self.path), sess_options=sess_opts, providers=["CPUExecutionProvider"])\n'
            f"{indent}    if hasattr(self, 'input_name') and self.session.get_inputs():\n"
            f"{indent}        self.input_name = self.session.get_inputs()[0].name\n"
            f"{indent}    outputs = self.session.run(None, {{{feed_expr}}})"
        )
        text = run_pattern.sub(replacement, text, count=1)
        changes.append("infer_bgr cuDNN CPU fallback")

cleaned_launch = re.sub(
    r",?\s*prevent_thread_lock\s*=\s*True\s*,?",
    lambda m: ", " if (m.group(0).startswith(",") and m.group(0).endswith(",")) else "",
    text,
)
cleaned_launch = re.sub(r"\(\s*,\s*", "(", cleaned_launch)
cleaned_launch = re.sub(r",\s*\)", ")", cleaned_launch)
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
