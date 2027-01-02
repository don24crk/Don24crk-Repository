import os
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
text = "\n".join(cleaned_lines) + "\n"

good_block = (
    'if "SPECPATH" in globals():\n'
    "    spec_root = Path(SPECPATH).resolve()\n"
    'elif "__file__" in globals():\n'
    "    spec_root = Path(__file__).resolve().parent\n"
    "else:\n"
    "    spec_root = Path.cwd().resolve()"
)
spec_root_pattern = re.compile(r"^spec_root\s*=.*$", flags=re.MULTILINE)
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
        '"cudnn_*.dll",\n        "cudnn*9*.dll",',
        1,
    )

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

cudnn_block = """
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
""".strip()

if "# --- CUDNN_9_INTERNAL ---" not in text:
    for marker in ("binaries = dedupe_entries(binaries)", "a = Analysis("):
        if marker in text:
            text = text.replace(marker, cudnn_block + "\n\n" + marker, 1)
            break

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
