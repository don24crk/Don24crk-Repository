import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
spec_path = BASE_DIR / "SuperMagicColorizerDE.spec"

if not spec_path.exists():
    raise FileNotFoundError(f"Spec-Datei nicht gefunden: {spec_path}")

text = spec_path.read_text(encoding="utf-8")

# Batch-Reste entfernen, falls eine .spec-Datei verunreinigt wurde
cleaned_lines = [
    line
    for line in text.splitlines()
    if "%%" not in line and not line.lstrip().startswith(("set ", "echo ", "if exist "))
]
text = "\n".join(cleaned_lines) + "\n"

# spec_root sicher ohne __file__-Vorabauswertung bestimmen
good_block = (
    'if "SPECPATH" in globals():\n'
    "    spec_root = Path(SPECPATH).resolve()\n"
    'elif "__file__" in globals():\n'
    "    spec_root = Path(__file__).resolve().parent\n"
    "else:\n"
    "    spec_root = Path.cwd().resolve()"
)
spec_root_pattern = re.compile(
    r"^spec_root\s*=.*$",
    flags=re.MULTILINE,
)
if spec_root_pattern.search(text):
    text = spec_root_pattern.sub(good_block, text, count=1)

# copy_metadata und collect_all-Pakete sicherstellen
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

# cuDNN-9-Muster in dll_patterns ergänzen
if "cudnn*9*.dll" not in text and '"cudnn_*.dll",' in text:
    text = text.replace(
        '"cudnn_*.dll",',
        '"cudnn_*.dll",\n        "cudnn*9*.dll",',
        1,
    )

# Runtime-Hook pyi_rth_cuda_ort.py in Analysis einhängen
hook_ref = 'str(spec_root / "pyi_rth_cuda_ort.py")'
if hook_ref not in text:
    if "runtime_hooks=[]," in text:
        text = text.replace("runtime_hooks=[],", f"runtime_hooks=[{hook_ref}],", 1)
    elif "runtime_hooks=[" in text:
        text = re.sub(
            r"runtime_hooks=\[([^\]]*)\]",
            lambda m: f"runtime_hooks=[{hook_ref}, {m.group(1)}]" if m.group(1).strip() else f"runtime_hooks=[{hook_ref}]",
            text,
            count=1,
        )

meta_block = """
for meta_pkg in ("gradio", "gradio_client", "safehttpx", "groovy", "huggingface_hub"):
    try:
        datas.extend(copy_metadata(meta_pkg))
    except Exception:
        pass
""".strip()

version_fallback = """
for pkg_name in ("safehttpx", "groovy"):
    for sp in list(site.getsitepackages()) + [site.getusersitepackages()]:
        if not sp:
            continue
        ver_file = Path(sp) / pkg_name / "version.txt"
        if ver_file.is_file():
            datas.append((str(ver_file), pkg_name))
            break
""".strip()

for marker in ("datas = dedupe_entries(datas)", "datas = list(dict.fromkeys(datas))"):
    if marker in text:
        insertions = []
        if "copy_metadata(meta_pkg)" not in text:
            insertions.append(meta_block)
        if 'for pkg_name in ("safehttpx", "groovy"):' not in text:
            insertions.append(version_fallback)
        if insertions:
            text = text.replace(marker, "\n\n".join(insertions) + "\n\n" + marker, 1)
        break

spec_path.write_text(text, encoding="utf-8")
print(f"Aktualisiert: {spec_path}")