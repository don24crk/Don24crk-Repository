# -*- mode: python ; coding: utf-8 -*-

import os
import site
import sys
from pathlib import Path
from PyInstaller.utils.hooks import (
    collect_all,
    collect_dynamic_libs,
    copy_metadata,
)

block_cipher = None
if "SPECPATH" in globals():
    spec_root = Path(SPECPATH).resolve()
elif "__file__" in globals():
    spec_root = Path(__file__).resolve().parent
else:
    spec_root = Path.cwd().resolve()

hiddenimports = [
    "cv2",
    "numpy",
    "PIL",
    "PIL.Image",
    "onnxruntime",
    "gradio",
    "gradio_client",
    "safehttpx",
    "groovy",
]

datas = []
binaries = []

# Gradio, Hilfspakete und ONNX Runtime vollstaendig einsammeln
for pkg in ("gradio", "gradio_client", "safehttpx", "groovy", "onnxruntime"):
    try:
        pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg)
        datas.extend(pkg_datas)
        binaries.extend(pkg_bins)
        hiddenimports.extend(pkg_hidden)
    except Exception:
        pass

# Paket-Metadaten mitkopieren
for meta_pkg in ("gradio", "gradio_client", "safehttpx", "groovy", "huggingface_hub"):
    try:
        datas.extend(copy_metadata(meta_pkg))
    except Exception:
        pass

# Expliziter Fallback fuer version.txt aus site-packages
site_roots = []
for sp in site.getsitepackages():
    if sp:
        site_roots.append(Path(sp))
try:
    user_sp = site.getusersitepackages()
    if user_sp:
        site_roots.append(Path(user_sp))
except Exception:
    pass

for pkg_name in ("safehttpx", "groovy"):
    for root in site_roots:
        ver_file = root / pkg_name / "version.txt"
        if ver_file.is_file():
            datas.append((str(ver_file), pkg_name))
            break

# Optionale Diffusers-Pipeline (nur einbinden, wenn installiert)
OPTIONAL_DIFFUSERS_PKGS = (
    "diffusers",
    "accelerate",
    "transformers",
    "safetensors",
    "huggingface_hub",
    "tokenizers",
)
has_diffusers = False
try:
    import diffusers  # noqa: F401
    has_diffusers = True
except ImportError:
    has_diffusers = False

if has_diffusers:
    for pkg in OPTIONAL_DIFFUSERS_PKGS:
        try:
            pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg)
            datas.extend(pkg_datas)
            binaries.extend(pkg_bins)
            hiddenimports.extend(pkg_hidden)
        except Exception:
            pass
    hiddenimports.extend(["torch", "torchvision"])


def collect_cuda_dlls() -> list:
    found = []
    search_roots = []

    for root in site_roots:
        if root.exists():
            search_roots.append(root / "nvidia")
            search_roots.append(root / "torch" / "lib")
            search_roots.append(root / "onnxruntime" / "capi")

    for env_var in ("CUDA_PATH", "CUDNN_PATH"):
        val = os.environ.get(env_var)
        if val:
            search_roots.append(Path(val) / "bin")

    dll_patterns = (
        "cudart64_*.dll",
        "cublas64_*.dll",
        "cublasLt64_*.dll",
        "cudnn64_*.dll",
        "cudnn_*.dll",
        "cudnn*9*.dll",
        "cufft64_*.dll",
        "curand64_*.dll",
        "cusparse64_*.dll",
        "cusolver64_*.dll",
        "nvrtc64_*.dll",
        "onnxruntime_providers_cuda.dll",
        "onnxruntime_providers_shared.dll",
    )

    seen = set()
    for root in search_roots:
        if not root.exists():
            continue
        for pat in dll_patterns:
            for dll in root.rglob(pat):
                key = dll.name.lower()
                if key not in seen and dll.is_file():
                    seen.add(key)
                    found.append((str(dll), "."))
    return found


if sys.platform.startswith("win"):
    binaries.extend(collect_cuda_dlls())
    try:
        binaries.extend(collect_dynamic_libs("torch"))
    except Exception:
        pass

models_dir = spec_root / "models"
if models_dir.exists():
    datas.append((str(models_dir), "models"))

for ffmpeg_candidate in (
    spec_root / "ffmpeg.exe",
    spec_root / "bin" / "ffmpeg.exe",
):
    if ffmpeg_candidate.exists():
        binaries.append((str(ffmpeg_candidate), "."))


def dedupe_entries(entries: list) -> list:
    seen = set()
    result = []
    for item in entries:
        try:
            key = item if isinstance(item, tuple) else repr(item)
            hash(key)
        except TypeError:
            result.append(item)
            continue
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


datas = dedupe_entries(datas)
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

binaries = dedupe_entries(binaries)
hiddenimports = sorted(set(hiddenimports))

a = Analysis(
    [str(spec_root / "app_de.py")],
    pathex=[str(spec_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(spec_root / "pyi_rth_cuda_ort.py")],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SuperMagicColorizerDE",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="SuperMagicColorizerDE",
)
