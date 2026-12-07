import argparse
import hashlib
import json
import math
import os
import queue
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np


APP_NAME = "don24crk's Magic Video Colorizer"
APP_CREDIT = "Coded by don24crk"

CONDA_ENV_NAME = "colorsurge"
CONDA_PYTHON_VERSION = "3.12"
TORCH_VERSION = "2.6.0"
TORCHVISION_VERSION = "0.21.0"
TORCHAUDIO_VERSION = "2.6.0"
PYTORCH_CU118_INDEX_URL = "https://download.pytorch.org/whl/cu118"

SETUP_COMMANDS = (
    f"conda create -n {CONDA_ENV_NAME} python={CONDA_PYTHON_VERSION}",
    f"conda activate {CONDA_ENV_NAME}",
    (
        f"pip install torch=={TORCH_VERSION} torchvision=={TORCHVISION_VERSION} "
        f"torchaudio=={TORCHAUDIO_VERSION} --index-url {PYTORCH_CU118_INDEX_URL}"
    ),
    "pip install -r requirements.txt",
    "python3 setup.py develop  # install basicsr",
    "pip3 install openmim",
    "mim install mmcv>=2.0.0",
    "mim install mmengine",
)

MODEL_DIR = Path(
    os.environ.get("MAGIC_COLORIZER_MODEL_DIR", "").strip()
    or (Path.home() / ".cache" / "don24crk_magic_video_colorizer")
)

CONVNEXTV2_LARGE_FILENAME = "convnextv2_large_22k_384_ema.pt"
CONVNEXTV2_LARGE_URL = (
    "https://dl.fbaipublicfiles.com/convnext/convnextv2/im22k/convnextv2_large_22k_384_ema.pt"
)
CONVNEXTV2_LARGE_EXPECTED_SIZE = 795_000_000
_USER_AGENT = "magic-video-colorizer/2.16 (+https://github.com/ABTols/ColorSurge)"
SUPPORTED_REF_EXTENSIONS = (".png", ".jpg", ".jpeg")


# ---------------------------------------------------------------------------
# OpenMIM, MMCV (>=2.0.0), MMEngine, Conda & PyInstaller build helpers
# ---------------------------------------------------------------------------
def _parse_version_tuple(ver_str):
    parts = []
    for token in str(ver_str).replace("-", ".").split("."):
        digits = "".join(ch for ch in token if ch.isdigit())
        if digits:
            parts.append(int(digits))
        else:
            break
    return tuple(parts) if parts else (0,)


def openmim_is_available():
    """Return (available: bool, info_or_reason: str)."""
    try:
        import mim  # type: ignore
    except ImportError:
        return False, "openmim is not installed."
    version = getattr(mim, "__version__", "installed")
    return True, f"openmim {version}"


def mmcv_is_available(min_version="2.0.0"):
    """Return (available: bool, info_or_reason: str) requiring `mmcv>=2.0.0`."""
    try:
        import mmcv  # type: ignore
    except ImportError:
        return False, f"mmcv is not installed (requires >={min_version})."
    version = str(getattr(mmcv, "__version__", "0.0.0"))
    if _parse_version_tuple(version) < _parse_version_tuple(min_version):
        return False, f"mmcv {version} found, but >={min_version} is required."
    return True, f"mmcv {version}"


def _import_mmengine():
    """Return the `mmengine` module if installed, else None."""
    try:
        import mmengine  # type: ignore
        return mmengine
    except ImportError:
        return None


def mmengine_is_available():
    """Return (available: bool, info_or_reason: str)."""
    mmengine = _import_mmengine()
    if mmengine is None:
        return False, "mmengine is not installed."
    version = getattr(mmengine, "__version__", "installed")
    return True, f"mmengine {version}"


def ensure_openmim_and_mmcv(min_version="2.0.0", allow_install=False):
    """Ensure `mmcv>=2.0.0` and `mmengine` are available, optionally installing via `openmim`."""
    mmcv_ok, mmcv_info = mmcv_is_available(min_version=min_version)
    mm_ok, mm_info = mmengine_is_available()
    if mmcv_ok and mm_ok:
        return True, f"{mmcv_info}, {mm_info}"
    if not allow_install:
        return False, f"{mmcv_info}; {mm_info}"

    mim_ok, mim_info = openmim_is_available()
    if not mim_ok:
        try:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "openmim"],
                check=True,
            )
            mim_ok, mim_info = openmim_is_available()
        except Exception as exc:
            return False, f"openmim install failed ({mim_info}): {exc}"

    try:
        from mim.commands.install import install as mim_install  # type: ignore
        if not mmcv_ok:
            mim_install([f"mmcv>={min_version}"], is_yes=True)
        if not mm_ok:
            mim_install(["mmengine"], is_yes=True)
    except Exception as exc:
        return False, f"openmim install failed: {exc}"

    mmcv_ok, mmcv_info = mmcv_is_available(min_version=min_version)
    mm_ok, mm_info = mmengine_is_available()
    return (mmcv_ok and mm_ok), f"{mmcv_info}, {mm_info}"


def _resolve_spec_file(spec_path=None):
    """Locate the PyInstaller .spec file."""
    if spec_path:
        return Path(spec_path)
    candidates = []
    try:
        script_dir = Path(__file__).resolve().parent
        candidates.append(script_dir / "Magic Video Colorizer.spec")
    except (NameError, OSError):
        pass
    candidates.append(Path.cwd() / "Magic Video Colorizer.spec")
    for cand in candidates:
        if cand.is_file():
            return cand
    return candidates[0]


def build_pyinstaller_executable(spec_path=None, upgrade_setuptools=True,
                                   clean=True, noconfirm=True, extra_args=None):
    """Build the PyInstaller executable while avoiding Python 3.12 setuptools hook issues."""
    resolved_spec = _resolve_spec_file(spec_path)
    if not resolved_spec.is_file():
        raise FileNotFoundError(f"PyInstaller spec file not found: {resolved_spec}")

    if upgrade_setuptools:
        _log_info("Upgrading pip, setuptools, and wheel for PyInstaller compatibility…")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"],
            check=True,
        )

    cmd = [sys.executable, "-m", "PyInstaller"]
    if clean:
        cmd.append("--clean")
    if noconfirm:
        cmd.append("--noconfirm")
    cmd.extend(["--exclude-module", "setuptools", "--exclude-module", "pkg_resources"])
    if extra_args:
        cmd.extend(str(arg) for arg in extra_args)
    cmd.append(str(resolved_spec))

    _log_info("Running: " + " ".join(cmd))
    subprocess.run(cmd, cwd=str(resolved_spec.parent), check=True)
    return resolved_spec


def generate_setup_script(repo_dir=None):
    """Return shell script text implementing the full `colorsurge` conda setup commands."""
    target_dir = str(repo_dir or _find_colorsurge_repo() or Path.cwd())
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        f'cd "{target_dir}"',
        "",
        'eval "$(conda shell.bash hook)"',
        f'if ! conda env list | awk \'{{print $1}}\' | grep -qx "{CONDA_ENV_NAME}"; then',
        f"  conda create -n {CONDA_ENV_NAME} python={CONDA_PYTHON_VERSION} -y",
        "fi",
        f"conda activate {CONDA_ENV_NAME}",
        "",
        (
            f"pip install torch=={TORCH_VERSION} torchvision=={TORCHVISION_VERSION} "
            f"torchaudio=={TORCHAUDIO_VERSION} --index-url {PYTORCH_CU118_INDEX_URL}"
        ),
        'if [ -f "requirements.txt" ]; then',
        "  pip install -r requirements.txt",
        "fi",
        'if [ -f "setup.py" ]; then',
        "  python3 setup.py develop  # install basicsr",
        "fi",
        "pip3 install openmim",
        "mim install mmcv>=2.0.0",
        "mim install mmengine",
        "",
    ]
    return "\n".join(lines)


def write_setup_script(script_path=None, repo_dir=None):
    """Write the `colorsurge` setup shell script and return its Path."""
    out_path = Path(script_path) if script_path else (Path.cwd() / "setup_colorsurge_env.sh")
    out_path.write_text(generate_setup_script(repo_dir=repo_dir), encoding="utf-8")
    try:
        os.chmod(out_path, 0o755)
    except OSError:
        pass
    return out_path


def bootstrap_colorsurge_environment(repo_dir=None, dry_run=False):
    """Execute or preview the `colorsurge` conda + cu118 + basicsr + openmim/mmcv/mmengine setup."""
    repo = Path(repo_dir or _find_colorsurge_repo() or Path.cwd())
    conda_exe = shutil.which("conda")
    steps = [
        (["conda", "create", "-n", CONDA_ENV_NAME, f"python={CONDA_PYTHON_VERSION}", "-y"], repo),
        (
            [
                "conda", "run", "-n", CONDA_ENV_NAME,
                "pip", "install",
                f"torch=={TORCH_VERSION}",
                f"torchvision=={TORCHVISION_VERSION}",
                f"torchaudio=={TORCHAUDIO_VERSION}",
                "--index-url", PYTORCH_CU118_INDEX_URL,
            ],
            repo,
        ),
        (["conda", "run", "-n", CONDA_ENV_NAME, "pip", "install", "-r", "requirements.txt"], repo),
        (["conda", "run", "-n", CONDA_ENV_NAME, "python3", "setup.py", "develop"], repo),
        (["conda", "run", "-n", CONDA_ENV_NAME, "pip3", "install", "openmim"], repo),
        (["conda", "run", "-n", CONDA_ENV_NAME, "mim", "install", "mmcv>=2.0.0"], repo),
        (["conda", "run", "-n", CONDA_ENV_NAME, "mim", "install", "mmengine"], repo),
    ]

    if dry_run or not conda_exe:
        return {
            "ok": bool(conda_exe),
            "dry_run": dry_run or not bool(conda_exe),
            "conda_found": bool(conda_exe),
            "commands": list(SETUP_COMMANDS),
            "planned_invocations": [" ".join(cmd) for cmd, _cwd in steps],
        }

    for cmd, cwd in steps:
        if "requirements.txt" in cmd and not (cwd / "requirements.txt").is_file():
            _log_info("Skipping `pip install -r requirements.txt` (requirements.txt not found).")
            continue
        if "setup.py" in cmd and not (cwd / "setup.py").is_file():
            _log_info("Skipping `python3 setup.py develop` (setup.py not found).")
            continue
        _log_info("Running: " + " ".join(cmd))
        subprocess.run(cmd, cwd=str(cwd), check=True)

    return {
        "ok": True,
        "dry_run": False,
        "conda_found": True,
        "commands": list(SETUP_COMMANDS),
    }


def _log_info(message):
    mmengine = _import_mmengine()
    if mmengine is not None and hasattr(mmengine, "MMLogger"):
        try:
            logger = mmengine.MMLogger.get_current_instance()
            if logger is not None:
                logger.info(message)
                return
        except Exception:
            pass
    print(message)


def _load_checkpoint_state_dict(weights_path, torch_module):
    """Load a checkpoint state dict using MMEngine when available, with torch fallback."""
    mmengine = _import_mmengine()
    ckpt = None
    if mmengine is not None:
        try:
            from mmengine.runner import load_checkpoint  # type: ignore
            loaded = load_checkpoint(
                None,
                str(weights_path),
                map_location="cpu",
                strict=False,
            )
            if isinstance(loaded, dict):
                ckpt = loaded
        except Exception as exc:
            _log_info(f"MMEngine load_checkpoint fallback to torch.load ({weights_path}): {exc}")

    if ckpt is None:
        ckpt = torch_module.load(str(weights_path), map_location="cpu")

    if isinstance(ckpt, dict):
        for key in ("params", "params_ema", "state_dict", "model"):
            if key in ckpt and isinstance(ckpt[key], dict):
                ckpt = ckpt[key]
                break
    return ckpt


@dataclass(frozen=True)
class ModelSpec:
    """One checkpoint / pretrained backbone weight file."""

    key: str
    label: str
    filename: str
    model_type: str  # "Tiny" or "Large"
    decoder_name: str
    expected_size: int
    default_url: str = ""
    sha256: str = ""
    hint: str = ""

    @property
    def path(self):
        return MODEL_DIR / self.filename

    @property
    def pretty_size(self):
        return _human(self.expected_size)


MODEL_TYPES = ("Tiny", "Large")


def decoder_for_type(model_type):
    return "TinyColorDecoder" if str(model_type).strip().lower() == "tiny" else "LargeColorDecoder"


COLORSURGE_MODELS = {
    "colorsurge_large.pth": ModelSpec(
        key="colorsurge_large",
        label="ColorSurge Large (LargeColorDecoder)",
        filename="colorsurge_large.pth",
        model_type="Large",
        decoder_name="LargeColorDecoder",
        expected_size=950_000_000,
        default_url="",
        hint="Full ColorSurge checkpoint for rich, realistic colors",
    ),
    "colorsurge_tiny.pth": ModelSpec(
        key="colorsurge_tiny",
        label="ColorSurge Tiny (TinyColorDecoder)",
        filename="colorsurge_tiny.pth",
        model_type="Tiny",
        decoder_name="TinyColorDecoder",
        expected_size=250_000_000,
        default_url="",
        hint="Lightweight ColorSurge checkpoint for faster runs",
    ),
}

CONVNEXTV2_LARGE_SPEC = ModelSpec(
    key="convnextv2_large_22k_384_ema",
    label="ConvNeXt V2 Large (384 EMA)",
    filename=CONVNEXTV2_LARGE_FILENAME,
    model_type="Large",
    decoder_name="LargeColorDecoder",
    expected_size=CONVNEXTV2_LARGE_EXPECTED_SIZE,
    default_url=CONVNEXTV2_LARGE_URL,
    hint="Pretrained ConvNeXt V2 Large backbone weights",
)


def _env_url(name):
    return os.environ.get(name, "").strip()


def get_convnextv2_large_spec():
    override_url = _env_url("MAGIC_COLORIZER_CONVNEXTV2_URL")
    spec = ModelSpec(
        key=CONVNEXTV2_LARGE_SPEC.key,
        label=CONVNEXTV2_LARGE_SPEC.label,
        filename=CONVNEXTV2_LARGE_SPEC.filename,
        model_type=CONVNEXTV2_LARGE_SPEC.model_type,
        decoder_name=CONVNEXTV2_LARGE_SPEC.decoder_name,
        expected_size=CONVNEXTV2_LARGE_SPEC.expected_size,
        default_url=override_url or CONVNEXTV2_LARGE_SPEC.default_url,
        sha256=CONVNEXTV2_LARGE_SPEC.sha256,
        hint=CONVNEXTV2_LARGE_SPEC.hint,
    )
    urls = tuple(dict.fromkeys(u for u in (override_url, CONVNEXTV2_LARGE_URL) if u))
    return spec, urls


def get_model_spec(checkpoint_name=None, model_type=None):
    name = (
        checkpoint_name
        or os.environ.get("MAGIC_COLORIZER_COLORSURGE_MODEL", "").strip()
        or "colorsurge_large.pth"
    )
    if not name.endswith((".pth", ".pt")):
        name = f"{name}.pth"
    if name == CONVNEXTV2_LARGE_FILENAME:
        return get_convnextv2_large_spec()
    if name in COLORSURGE_MODELS:
        base_spec = COLORSURGE_MODELS[name]
        resolved_type = model_type if model_type in MODEL_TYPES else base_spec.model_type
        spec = ModelSpec(
            key=base_spec.key,
            label=base_spec.label,
            filename=base_spec.filename,
            model_type=resolved_type,
            decoder_name=decoder_for_type(resolved_type),
            expected_size=base_spec.expected_size,
            default_url=base_spec.default_url,
            sha256=base_spec.sha256,
            hint=base_spec.hint,
        )
    else:
        inferred_type = "Tiny" if "tiny" in name.lower() else "Large"
        resolved_type = model_type if model_type in MODEL_TYPES else inferred_type
        spec = ModelSpec(
            key=Path(name).stem,
            label=f"ColorSurge ({name})",
            filename=name,
            model_type=resolved_type,
            decoder_name=decoder_for_type(resolved_type),
            expected_size=0,
            default_url="",
            hint="Custom checkpoint from ABTols/ColorSurge",
        )
    override_url = _env_url("MAGIC_COLORIZER_COLORSURGE_URL")
    urls = tuple(
        dict.fromkeys(
            u for u in (override_url, spec.default_url) if u
        )
    )
    return spec, urls


def _human(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} GB"


def _sha256_of(path, chunk=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def _starts_like_text(path, sniff=400):
    """True when the file opens with an HTML/JSON/Python header."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(sniff)
    except OSError:
        return False
    lowered = head.lstrip().lower()
    return lowered.startswith(
        (b"<!doctype", b"<html", b"<?xml", b"{\"", b"[{\"", b"import ", b"#", b"\"\"\"")
    )


# ---------------------------------------------------------------------------
# Reference image discovery (.png / .jpg) & full vibrant realistic calibration
# ---------------------------------------------------------------------------
def collect_reference_images(reference_inputs):
    """Resolve `.png`, `.jpg`, and `.jpeg` reference files from paths or folders."""
    if not reference_inputs:
        return []
    if isinstance(reference_inputs, (str, os.PathLike)):
        raw_items = [str(reference_inputs)]
    else:
        raw_items = [str(item) for item in reference_inputs if item]

    resolved = []
    seen = set()
    for item in raw_items:
        for token in item.split(","):
            entry = token.strip()
            if not entry:
                continue
            path_obj = Path(entry)
            candidates = []
            if path_obj.is_dir():
                for child in sorted(path_obj.iterdir()):
                    if child.is_file() and child.suffix.lower() in SUPPORTED_REF_EXTENSIONS:
                        candidates.append(child)
            elif path_obj.is_file() and path_obj.suffix.lower() in SUPPORTED_REF_EXTENSIONS:
                candidates.append(path_obj)

            for cand in candidates:
                key = str(cand.resolve())
                if key not in seen:
                    seen.add(key)
                    resolved.append(key)
    return resolved


def compute_reference_palette_profile(reference_paths):
    """Compute global + luminance-banded CIELAB (a*, b*) and chroma stats from PNG/JPG refs."""
    valid_paths = collect_reference_images(reference_paths)
    if not valid_paths:
        return None

    all_l = []
    all_ab = []
    all_chroma = []
    for p in valid_paths:
        img = cv2.imread(p, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            continue
        if max(img.shape[:2]) > 720:
            scale = 720.0 / float(max(img.shape[:2]))
            img = cv2.resize(
                img,
                (max(1, int(round(img.shape[1] * scale))), max(1, int(round(img.shape[0] * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
        l_flat = lab[:, :, 0].reshape(-1)
        ab_flat = lab[:, :, 1:3].reshape(-1, 2)
        a_centered = ab_flat[:, 0] - 128.0
        b_centered = ab_flat[:, 1] - 128.0
        chroma_flat = np.sqrt(a_centered ** 2 + b_centered ** 2)

        valid_mask = (l_flat > 10.0) & (l_flat < 245.0)
        if np.any(valid_mask):
            all_l.append(l_flat[valid_mask])
            all_ab.append(ab_flat[valid_mask])
            all_chroma.append(chroma_flat[valid_mask])
        else:
            all_l.append(l_flat)
            all_ab.append(ab_flat)
            all_chroma.append(chroma_flat)

    if not all_ab:
        return None

    pooled_l = np.concatenate(all_l, axis=0)
    pooled_ab = np.vstack(all_ab)
    pooled_chroma = np.concatenate(all_chroma, axis=0)

    global_mean = np.mean(pooled_ab, axis=0).astype(np.float32)
    global_std = np.clip(np.std(pooled_ab, axis=0).astype(np.float32), 6.0, 56.0)

    bands = []
    for low, high in ((0.0, 85.0), (85.0, 170.0), (170.0, 256.0)):
        band_mask = (pooled_l >= low) & (pooled_l < high)
        if np.count_nonzero(band_mask) >= 64:
            band_ab = pooled_ab[band_mask]
            b_mean = np.mean(band_ab, axis=0).astype(np.float32)
            b_std = np.clip(np.std(band_ab, axis=0).astype(np.float32), 6.0, 56.0)
        else:
            b_mean, b_std = global_mean, global_std
        bands.append((b_mean, b_std))

    return {
        "count": len(valid_paths),
        "global_mean": global_mean,
        "global_std": global_std,
        "mean_chroma": float(np.mean(pooled_chroma)),
        "p80_chroma": float(np.percentile(pooled_chroma, 80)),
        "bands": bands,
    }


def estimate_auto_color_params(ref_profile, default_vibrancy=1.36, default_ref_strength=0.62):
    """Automatically derive full-vibrancy realistic `(vibrancy, ref_strength)` from reference pictures."""
    if ref_profile is None:
        return round(float(default_vibrancy), 3), 0.0

    mean_chroma = float(ref_profile.get("mean_chroma", 20.0))
    p80_chroma = float(ref_profile.get("p80_chroma", 32.0))
    ref_count = max(1, int(ref_profile.get("count", 1)))

    richness = float(np.clip((0.55 * mean_chroma + 0.45 * p80_chroma - 9.0) / 24.0, 0.0, 1.35))
    auto_vibrancy = float(np.clip(1.24 + 0.22 * richness, 1.24, 1.52))

    count_factor = float(np.clip(0.82 + 0.12 * math.log2(ref_count + 1), 0.82, 1.0))
    clarity_factor = float(np.clip(0.68 + 0.32 * min(richness, 1.0), 0.68, 1.0))
    auto_ref_strength = float(np.clip(0.78 * count_factor * clarity_factor, 0.38, 0.78))

    return round(auto_vibrancy, 3), round(auto_ref_strength, 3)


def apply_reference_palette(bgr_frame, ref_profile, strength=0.62):
    """Align a frame's CIELAB chroma (a*, b*) toward PNG/JPG reference statistics across luma bands."""
    if ref_profile is None or strength <= 1e-4:
        return bgr_frame

    strength = float(np.clip(strength, 0.0, 1.0))
    lab = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2LAB).astype(np.float32)
    l_chan = lab[:, :, 0]
    ab = lab[:, :, 1:3]

    src_mean = np.mean(ab, axis=(0, 1), keepdims=True)
    src_std = np.clip(np.std(ab, axis=(0, 1), keepdims=True), 6.0, 56.0)
    norm_ab = (ab - src_mean) / src_std

    w_shadow = np.clip((95.0 - l_chan) / 55.0, 0.0, 1.0)
    w_high = np.clip((l_chan - 165.0) / 55.0, 0.0, 1.0)
    w_mid = np.clip(1.0 - w_shadow - w_high, 0.0, 1.0)
    w_sum = np.maximum(w_shadow + w_mid + w_high, 1e-5)
    w_shadow = (w_shadow / w_sum)[:, :, np.newaxis]
    w_mid = (w_mid / w_sum)[:, :, np.newaxis]
    w_high = (w_high / w_sum)[:, :, np.newaxis]

    bands = ref_profile["bands"]
    target_mean = (
        w_shadow * bands[0][0].reshape(1, 1, 2)
        + w_mid * bands[1][0].reshape(1, 1, 2)
        + w_high * bands[2][0].reshape(1, 1, 2)
    )
    target_std = (
        w_shadow * bands[0][1].reshape(1, 1, 2)
        + w_mid * bands[1][1].reshape(1, 1, 2)
        + w_high * bands[2][1].reshape(1, 1, 2)
    )

    matched_ab = norm_ab * target_std + target_mean

    l_norm = l_chan[:, :, np.newaxis] / 255.0
    luma_mask = np.clip(1.0 - ((l_norm - 0.5) / 0.52) ** 4, 0.35, 1.0)
    blend_alpha = strength * luma_mask

    out_ab = np.clip((1.0 - blend_alpha) * ab + blend_alpha * matched_ab, 0.0, 255.0)
    merged = np.concatenate([l_chan[:, :, np.newaxis], out_ab], axis=-1).astype(np.uint8)
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def enhance_vibrancy_realistic(bgr_frame, vibrancy=1.36, contrast=1.08,
                                ref_profile=None, ref_strength=0.62):
    """Apply reference palette matching, full realistic vibrancy, and balanced contrast."""
    out = apply_reference_palette(bgr_frame, ref_profile, strength=ref_strength)

    if abs(vibrancy - 1.0) < 1e-3 and abs(contrast - 1.0) < 1e-3:
        return out

    lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB).astype(np.float32)
    l_chan = lab[:, :, 0]
    a_chan = lab[:, :, 1] - 128.0
    b_chan = lab[:, :, 2] - 128.0

    if abs(contrast - 1.0) >= 1e-3:
        l_chan = np.clip((l_chan - 128.0) * contrast + 128.0, 1.0, 254.0)

    l_norm = l_chan / 255.0
    luma_mask = np.clip(1.0 - ((l_norm - 0.52) / 0.50) ** 4, 0.38, 1.0)

    chroma = np.sqrt(a_chan ** 2 + b_chan ** 2)
    chroma_norm = np.clip(chroma / 86.0, 0.0, 1.0)
    gain = 1.0 + (vibrancy - 1.0) * (1.0 - 0.45 * chroma_norm) * luma_mask

    a_out = np.clip(a_chan * gain + 128.0, 0.0, 255.0)
    b_out = np.clip(b_chan * gain + 128.0, 0.0, 255.0)

    merged = np.stack([l_chan, a_out, b_out], axis=-1).astype(np.uint8)
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


class ModelDownloadError(RuntimeError):
    """A model or backbone weight file is missing and could not be downloaded or verified."""


class _Cancelled(ModelDownloadError):
    pass


class _Restart(Exception):
    pass


class _SkipURL(Exception):
    pass


class ModelDownloader:
    """Fetch, verify, and cache ColorSurge and ConvNeXt V2 weights."""

    CHUNK = 1 << 18
    REPORT_INTERVAL = 0.2

    def __init__(self, progress=None, cancel_event=None, timeout=60,
                 attempts=2, allow_download=True):
        self.progress = progress or (lambda kind, info: None)
        self.cancel_event = cancel_event
        self.timeout = timeout
        self.attempts = max(1, int(attempts))
        self.allow_download = allow_download
        self._last_report = 0.0

    def ensure(self, checkpoint_name=None, model_type=None):
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        spec, urls = get_model_spec(checkpoint_name, model_type=model_type)
        return self.ensure_spec(spec, urls)

    def ensure_convnextv2_large(self):
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        spec, urls = get_convnextv2_large_spec()
        return self.ensure_spec(spec, urls)

    def ensure_spec(self, spec, urls):
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        self._check_cancel()
        ok, reason = self.verify(spec)
        if ok:
            return spec.path
        if spec.path.exists():
            self.progress("info", {
                "message": f"Discarding {spec.path.name}: {reason}. Re-downloading."
            })
            self._discard(spec.path)
        if self._adopt_local_copy(spec):
            return spec.path
        if not self.allow_download or not urls:
            raise ModelDownloadError(
                self._manual_help(spec, urls, ["no direct download URL configured or downloads disabled"])
            )
        self._fetch(spec, urls)
        return spec.path

    def verify(self, spec):
        path = spec.path
        if not path.is_file():
            return False, "file is missing"
        try:
            stat = path.stat()
        except OSError as error:
            return False, f"cannot stat file ({error})"
        if stat.st_size < 1_000_000:
            return False, f"file too small ({_human(stat.st_size)})"
        if _starts_like_text(path):
            return False, "file contains text/HTML instead of checkpoint weights"
        if spec.sha256:
            stamps = self._load_stamps()
            stamp = stamps.get(spec.key) or {}
            if (
                stamp.get("sha256") == spec.sha256
                and stamp.get("size") == stat.st_size
                and stamp.get("mtime") == int(stat.st_mtime)
            ):
                return True, "ok (cached checksum)"
            digest = _sha256_of(path)
            if digest != spec.sha256:
                return False, f"checksum {digest[:16]}... mismatch"
            self._write_stamp(spec, stat, digest)
        return True, "ok"

    def _check_cancel(self):
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise _Cancelled("Download cancelled.")

    def _report(self, spec, done, total, force=False):
        now = time.monotonic()
        if force or (total and done >= total) or now - self._last_report >= self.REPORT_INTERVAL:
            self._last_report = now
            self.progress("bytes", {
                "label": spec.filename,
                "done": done,
                "total": total or spec.expected_size,
            })

    @staticmethod
    def _discard(path):
        try:
            path.unlink()
        except OSError:
            pass

    def _stamp_path(self):
        return MODEL_DIR / ".verified-colorsurge.json"

    def _load_stamps(self):
        try:
            with open(self._stamp_path(), encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_stamp(self, spec, stat, digest):
        stamps = self._load_stamps()
        stamps[spec.key] = {
            "sha256": digest,
            "size": stat.st_size,
            "mtime": int(stat.st_mtime),
        }
        try:
            tmp = self._stamp_path().with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(stamps, handle, indent=1, sort_keys=True)
            os.replace(tmp, self._stamp_path())
        except OSError:
            pass

    def _search_dirs(self):
        folders = [MODEL_DIR]
        for candidate_fn in (
            lambda: Path(__file__).resolve().parent,
            lambda: Path.cwd(),
        ):
            try:
                folders.append(candidate_fn())
            except (NameError, OSError):
                pass
        home = Path.home()
        repo = _find_colorsurge_repo()
        if repo is not None:
            folders.extend([repo / "pretrain_models", repo])
        folders.extend([
            home / "Downloads",
            home / "Desktop",
            home / "Documents",
            home / ".cache",
            home / "ColorSurge" / "pretrain_models",
            home / "ColorSurge-main" / "pretrain_models",
            home / "ColorSurge",
            home / "ColorSurge-main",
        ])
        unique = []
        for folder in folders:
            if folder not in unique:
                unique.append(folder)
        return unique

    def _adopt_local_copy(self, spec):
        for folder in self._search_dirs():
            candidate = folder / spec.filename
            try:
                if not candidate.is_file() or candidate.resolve() == spec.path.resolve():
                    continue
            except OSError:
                continue
            temp_spec = ModelSpec(
                key=spec.key,
                label=spec.label,
                filename=spec.filename,
                model_type=spec.model_type,
                decoder_name=spec.decoder_name,
                expected_size=spec.expected_size,
                default_url=spec.default_url,
                sha256=spec.sha256,
            )
            try:
                if candidate.stat().st_size >= 1_000_000 and not _starts_like_text(candidate):
                    self.progress("info", {
                        "message": f"Found {candidate.name} in {folder}; copying into cache."
                    })
                    shutil.copyfile(candidate, spec.path)
                    if self.verify(temp_spec)[0]:
                        return True
            except OSError:
                continue
        return False

    def _fetch(self, spec, urls):
        part = spec.path.with_name(spec.path.name + ".part")
        try:
            free = shutil.disk_usage(MODEL_DIR).free
        except OSError:
            free = None
        needed = (spec.expected_size or 250_000_000) + (32 << 20)
        if free is not None and free < needed:
            raise ModelDownloadError(
                f"Not enough free disk space in {MODEL_DIR}: "
                f"{_human(free)} available, {_human(needed)} needed."
            )

        errors = []
        for url in urls:
            for attempt in range(1, self.attempts + 1):
                self._check_cancel()
                if attempt == 1:
                    self.progress("file", {
                        "label": spec.filename,
                        "index": 1,
                        "total": 1,
                        "size": spec.expected_size,
                    })
                try:
                    self._download_once(spec, url, part)
                except _Cancelled:
                    self._discard(part)
                    raise
                except _SkipURL as error:
                    errors.append(f"{url}\n      {error}")
                    self._discard(part)
                    break
                except _Restart as error:
                    errors.append(f"{url} (attempt {attempt}/{self.attempts})\n      {error}")
                    continue
                except (urllib.error.URLError, socket.timeout, OSError,
                        ValueError, RuntimeError) as error:
                    reason = getattr(error, "reason", error)
                    errors.append(f"{url} (attempt {attempt}/{self.attempts})\n      {reason}")
                    continue

                ok, reason = self.verify(spec)
                if ok:
                    self.progress("verified", {
                        "label": spec.filename,
                        "path": str(spec.path),
                    })
                    return
                errors.append(f"{url}\n      failed verification: {reason}")
                self._discard(spec.path)
                self._discard(part)
                break

        raise ModelDownloadError(self._manual_help(spec, urls, errors))

    def _download_once(self, spec, url, part):
        offset = part.stat().st_size if part.is_file() else 0
        headers = {"User-Agent": _USER_AGENT, "Accept": "*/*"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        request = urllib.request.Request(url, headers=headers)
        try:
            response = urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403, 404, 410):
                raise _SkipURL(f"HTTP {error.code} {error.reason}") from None
            if error.code == 416:
                self._discard(part)
                raise _Restart("server rejected resume range") from None
            raise RuntimeError(f"HTTP {error.code} {error.reason}") from None

        with response:
            status = getattr(response, "status", None) or 200
            if offset and status != 206:
                offset = 0
            total = self._total_bytes(response, offset, spec.expected_size)
            self._report(spec, offset, total, force=True)
            written = offset
            with open(part, "ab" if offset else "wb") as handle:
                while True:
                    self._check_cancel()
                    try:
                        block = response.read(self.CHUNK)
                    except (socket.timeout, OSError) as error:
                        raise _Restart(f"connection dropped at {_human(written)} ({error})") from None
                    if not block:
                        break
                    handle.write(block)
                    written += len(block)
                    self._report(spec, written, total)
                handle.flush()
                os.fsync(handle.fileno())

        if total and written != total:
            raise _Restart(f"transfer stopped at {_human(written)} of {_human(total)}")
        if written < 1_000_000:
            self._discard(part)
            raise _SkipURL(f"downloaded file is unexpectedly small ({_human(written)})")

        os.replace(part, spec.path)
        if spec.sha256:
            digest = _sha256_of(spec.path)
            self._write_stamp(spec, spec.path.stat(), digest)

    @staticmethod
    def _total_bytes(response, offset, fallback):
        range_header = response.headers.get("Content-Range", "")
        if "/" in range_header:
            tail = range_header.rsplit("/", 1)[-1].strip()
            if tail.isdigit() and int(tail) > 0:
                return int(tail)
        length = response.headers.get("Content-Length")
        if length and length.isdigit():
            return offset + int(length)
        return fallback

    def _manual_help(self, spec, urls, errors):
        lines = [
            f"Could not locate or download {spec.filename}.",
            f"  Expected cache path : {spec.path}",
            f"  Pretrain folder     : pretrain_models/{CONVNEXTV2_LARGE_FILENAME}",
        ]
        for url in urls:
            lines.append(f"  URL                 : {url}")
        for err in errors:
            lines.append(f"  Problem             : {err}")
        lines.append(
            "Download the checkpoint from the URL above, place it in "
            "pretrain_models/ or ~/Downloads, or set MAGIC_COLORIZER_CONVNEXTV2_URL / "
            "MAGIC_COLORIZER_COLORSURGE_URL."
        )
        return "\n".join(lines)


def fetch_colorsurge_model(checkpoint_name=None, model_type=None, progress=None,
                           cancel_event=None, allow_download=True):
    return ModelDownloader(
        progress=progress,
        cancel_event=cancel_event,
        allow_download=allow_download,
    ).ensure(checkpoint_name=checkpoint_name, model_type=model_type)


def fetch_convnextv2_large_model(progress=None, cancel_event=None, allow_download=True):
    return ModelDownloader(
        progress=progress,
        cancel_event=cancel_event,
        allow_download=allow_download,
    ).ensure_convnextv2_large()


# ---------------------------------------------------------------------------
# ABTols/ColorSurge integration
# ---------------------------------------------------------------------------
def _find_colorsurge_repo():
    """Locate a local ABTols/ColorSurge checkout if present."""
    env_dir = os.environ.get("COLORSURGE_REPO_DIR", "").strip()
    search_roots = []
    if env_dir:
        search_roots.append(Path(env_dir))
    home = Path.home()
    search_roots.extend([
        Path.cwd() / "ColorSurge",
        Path.cwd() / "ColorSurge-main",
        Path.cwd().parent / "ColorSurge",
        Path.cwd().parent / "ColorSurge-main",
        home / "ColorSurge",
        home / "ColorSurge-main",
        home / "projects" / "ColorSurge",
        home / "git" / "ColorSurge",
    ])
    for root in search_roots:
        if (root / "basicsr" / "archs" / "colorsurge_arch.py").is_file():
            return root.resolve()
    return None


def _ensure_colorsurge_on_path():
    """Add a local ABTols/ColorSurge checkout to sys.path if not already importable."""
    repo = _find_colorsurge_repo()
    if repo is not None:
        repo_str = str(repo)
        if repo_str not in sys.path:
            sys.path.insert(0, repo_str)
    return repo


def _import_colorsurge_class():
    """Import ColorSurge from basicsr.archs.colorsurge_arch."""
    _ensure_colorsurge_on_path()
    try:
        from basicsr.archs.colorsurge_arch import ColorSurge  # type: ignore
        return ColorSurge
    except ImportError:
        return None


def colorsurge_is_available():
    """Return (available: bool, reason: str)."""
    try:
        import torch  # noqa: F401
    except ImportError:
        return False, "PyTorch (torch) is not installed."

    if not torch.cuda.is_available():
        return False, "ColorSurge's Encoder currently initializes tensors on CUDA (no GPU available)."

    if _import_colorsurge_class() is None:
        return (
            False,
            "ABTols/ColorSurge (basicsr.archs.colorsurge_arch.ColorSurge) is not installed or "
            "COLORSURGE_REPO_DIR is not set.",
        )
    return True, "ok"


class ColorSurgeColorizer:
    """Video colorizer backed by ABTols/ColorSurge + ConvNeXt V2 Large + MMCV + MMEngine."""

    def __init__(self, checkpoint_name=None, model_type=None, input_size=(384, 384),
                 clip_len=16, vibrancy=1.36, contrast=1.08,
                 reference_paths=None, ref_strength=0.62,
                 progress=None, cancel_event=None, allow_download=True):
        ok, reason = colorsurge_is_available()
        if not ok:
            raise RuntimeError(reason)

        import torch
        import torch.nn.functional as F

        self._torch = torch
        self._F = F

        mmcv_ok, mmcv_info = mmcv_is_available("2.0.0")
        if mmcv_ok:
            _log_info(f"Using {mmcv_info}")
        else:
            _log_info(f"MMCV check note: {mmcv_info}")

        spec, _ = get_model_spec(checkpoint_name, model_type=model_type)
        downloader = ModelDownloader(
            progress=progress,
            cancel_event=cancel_event,
            allow_download=allow_download,
        )
        self.backbone_path = downloader.ensure_convnextv2_large()
        weights_path = (
            self.backbone_path
            if spec.filename == CONVNEXTV2_LARGE_FILENAME
            else downloader.ensure(checkpoint_name=spec.filename, model_type=spec.model_type)
        )

        ColorSurge = _import_colorsurge_class()
        self.device = torch.device("cuda")
        if isinstance(input_size, int):
            self.input_size = [input_size, input_size]
        else:
            self.input_size = [int(input_size[0]), int(input_size[1])]
        self.clip_len = max(1, int(clip_len))
        self.vibrancy = float(vibrancy)
        self.contrast = float(contrast)
        self.ref_strength = float(ref_strength)
        self.ref_profile = compute_reference_palette_profile(reference_paths)
        self.model_type = spec.model_type
        self.decoder_name = spec.decoder_name

        try:
            self.model = ColorSurge(
                encoder_name="convnextv2-l",
                decoder_name=self.decoder_name,
                input_size=tuple(self.input_size),
                last_norm="Spectral",
                num_queries=100,
                backbone_ckpt=str(self.backbone_path),
            ).to(self.device)
        except TypeError:
            self.model = ColorSurge(
                encoder_name="convnextv2-l",
                decoder_name=self.decoder_name,
                input_size=tuple(self.input_size),
                last_norm="Spectral",
                num_queries=100,
            ).to(self.device)

        ckpt = _load_checkpoint_state_dict(weights_path, torch)
        self.model.load_state_dict(ckpt, strict=False)
        self.model.eval()

    def _prepare_frame(self, frame):
        """Return (orig_l_float_0_1, gray_rgb_tensor_1x3xHxW)."""
        orig_h, orig_w = frame.shape[:2]
        target_h, target_w = self.input_size
        if orig_w * orig_h < 100_000:
            target_h, target_w = max(target_h, 512), max(target_w, 512)

        img_norm = frame.astype(np.float32) / 255.0
        orig_l = cv2.cvtColor(img_norm, cv2.COLOR_BGR2Lab)[:, :, :1]

        resized = cv2.resize(img_norm, (target_w, target_h), interpolation=cv2.INTER_LANCZOS4)
        img_l = cv2.cvtColor(resized, cv2.COLOR_BGR2Lab)[:, :, :1]
        img_gray_lab = np.concatenate(
            (img_l, np.zeros_like(img_l), np.zeros_like(img_l)), axis=-1
        )
        img_gray_rgb = cv2.cvtColor(img_gray_lab, cv2.COLOR_LAB2RGB)
        tensor_gray_rgb = (
            self._torch.from_numpy(img_gray_rgb.transpose((2, 0, 1)))
            .float()
            .unsqueeze(0)
            .to(self.device)
        )
        return orig_l, tensor_gray_rgb

    def colorize_clip(self, frames):
        """Colorize a list of BGR frames together using ColorSurge's temporal forward pass."""
        if not frames:
            return []

        torch = self._torch
        F = self._F

        orig_ls = []
        gray_tensors = []
        for frame in frames:
            orig_l, gray_t = self._prepare_frame(frame)
            orig_ls.append(orig_l)
            gray_tensors.append(gray_t)

        batch_gray = torch.cat(gray_tensors, dim=0)
        frame_len = len(frames)

        with torch.no_grad():
            output_ab = self.model(batch_gray, frame_len).cpu()

        outputs = []
        for idx, orig_l in enumerate(orig_ls):
            h, w = orig_l.shape[:2]
            ab_resized = (
                F.interpolate(
                    output_ab[idx : idx + 1],
                    size=(h, w),
                    mode="bicubic",
                    align_corners=False,
                )[0]
                .float()
                .numpy()
                .transpose(1, 2, 0)
            )
            output_lab = np.concatenate((orig_l, ab_resized), axis=-1)
            output_bgr = cv2.cvtColor(output_lab, cv2.COLOR_LAB2BGR)
            output_img = (np.clip(output_bgr, 0.0, 1.0) * 255.0).round().astype(np.uint8)
            output_img = enhance_vibrancy_realistic(
                output_img,
                vibrancy=self.vibrancy,
                contrast=self.contrast,
                ref_profile=self.ref_profile,
                ref_strength=self.ref_strength,
            )
            outputs.append(output_img)
        return outputs

    def colorize_frame(self, frame):
        """Single-frame fallback if called for one frame."""
        return self.colorize_clip([frame])[0]


class ToneColorizer:
    """Fallback colorizer when ColorSurge / PyTorch / weights are unavailable."""

    note = (
        "ABTols/ColorSurge, CUDA, or its weights are unavailable here; using fallback tone "
        "colorization with reference palette matching. Install torch + ABTols/ColorSurge for full ColorSurge output."
    )

    _STOPS = (
        (0.00, (24, 16, 12)),
        (0.20, (58, 48, 50)),
        (0.40, (98, 102, 116)),
        (0.60, (148, 158, 178)),
        (0.80, (204, 212, 226)),
        (1.00, (248, 250, 253)),
    )

    def __init__(self, vibrancy=1.32, contrast=1.08, reference_paths=None, ref_strength=0.62):
        self.vibrancy = float(vibrancy)
        self.contrast = float(contrast)
        self.ref_strength = float(ref_strength)
        self.ref_profile = compute_reference_palette_profile(reference_paths)
        positions = np.array([stop[0] for stop in self._STOPS], dtype=np.float32)
        colours = np.array([stop[1] for stop in self._STOPS], dtype=np.float32)
        levels = np.linspace(0.0, 1.0, 256, dtype=np.float32)
        self._lut = np.stack(
            [np.interp(levels, positions, colours[:, channel]) for channel in range(3)],
            axis=1,
        ).astype(np.float32)
        self._clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))

    def colorize_clip(self, frames):
        return [self.colorize_frame(frame) for frame in frames]

    def colorize_frame(self, frame):
        grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        grey = self._clahe.apply(grey)
        toned = self._lut[grey]
        luminance = grey.astype(np.float32)[:, :, np.newaxis]
        result = np.clip(0.76 * toned + 0.24 * luminance, 0, 255).astype(np.uint8)
        return enhance_vibrancy_realistic(
            result,
            vibrancy=self.vibrancy,
            contrast=self.contrast,
            ref_profile=self.ref_profile,
            ref_strength=self.ref_strength,
        )


def create_colorizer(checkpoint_name=None, model_type=None, input_size=(384, 384),
                     clip_len=16, vibrancy=1.36, contrast=1.08,
                     reference_paths=None, ref_strength=0.62,
                     progress=None, cancel_event=None):
    """Return (colorizer, status_note), using ColorSurge when available."""
    available, reason = colorsurge_is_available()
    if not available:
        _log_info(f"ColorSurge unavailable: {reason}")
        return (
            ToneColorizer(
                vibrancy=vibrancy,
                contrast=contrast,
                reference_paths=reference_paths,
                ref_strength=ref_strength,
            ),
            ToneColorizer.note,
        )

    try:
        return (
            ColorSurgeColorizer(
                checkpoint_name=checkpoint_name,
                model_type=model_type,
                input_size=input_size,
                clip_len=clip_len,
                vibrancy=vibrancy,
                contrast=contrast,
                reference_paths=reference_paths,
                ref_strength=ref_strength,
                progress=progress,
                cancel_event=cancel_event,
            ),
            "",
        )
    except ModelDownloadError as error:
        if cancel_event is not None and cancel_event.is_set():
            raise
        _log_info(str(error))
        return (
            ToneColorizer(
                vibrancy=vibrancy,
                contrast=contrast,
                reference_paths=reference_paths,
                ref_strength=ref_strength,
            ),
            ToneColorizer.note,
        )
    except Exception as error:
        _log_info(f"Failed to initialize ColorSurge: {error}")
        return (
            ToneColorizer(
                vibrancy=vibrancy,
                contrast=contrast,
                reference_paths=reference_paths,
                ref_strength=ref_strength,
            ),
            ToneColorizer.note,
        )


# ---------------------------------------------------------------------------
# Audio restore (FFmpeg mux)
# ---------------------------------------------------------------------------
def _ffmpeg_timeout(frames, fps, minimum=150.0, maximum=1800.0):
    try:
        duration = float(frames) / float(fps) if fps else 0.0
    except (TypeError, ValueError, ZeroDivisionError):
        duration = 0.0
    if not math.isfinite(duration) or duration <= 0:
        duration = 30.0
    return max(minimum, min(maximum, duration * 8.0 + 60.0))


def _terminate_process_group(process):
    try:
        group = os.getpgid(process.pid)
    except OSError:
        group = None
    for sig in (signal.SIGTERM, signal.SIGKILL):
        if group:
            try:
                os.killpg(group, sig)
            except OSError:
                pass
        else:
            try:
                process.send_signal(sig)
            except OSError:
                pass
        try:
            process.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            continue
    try:
        process.kill()
        process.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _tail_of_file(path, lines=12):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return ""
    rows = [row.rstrip() for row in text.splitlines() if row.strip()]
    return "\n".join(rows[-lines:])


def _run_ffmpeg_logged(command, log_path, output_path, timeout,
                       stall_timeout=60.0, poll=0.25):
    try:
        log = open(log_path, "w", encoding="utf-8", errors="replace")
    except OSError as error:
        return -1, f"could not open FFmpeg log: {error}"

    try:
        log.write("command: " + " ".join(str(part) for part in command) + "\n")
        log.flush()
    except OSError:
        pass

    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    except OSError as error:
        log.close()
        return -1, f"FFmpeg could not be started: {error}"

    deadline = time.time() + timeout
    last_size = -1
    last_progress = time.time()
    kill_reason = ""

    try:
        while True:
            try:
                process.wait(timeout=poll)
                break
            except subprocess.TimeoutExpired:
                pass

            now = time.time()
            try:
                size = os.path.getsize(output_path)
            except OSError:
                size = 0
            if size != last_size:
                last_size = size
                last_progress = now

            if now > deadline:
                kill_reason = f"FFmpeg did not finish within {timeout:.0f} s"
            elif now - last_progress > stall_timeout:
                kill_reason = f"FFmpeg stopped producing output after {stall_timeout:.0f} s"
            if kill_reason:
                _terminate_process_group(process)
                log.write(f"\n[killed] {kill_reason}\n")
                break
    finally:
        if process.poll() is None:
            _terminate_process_group(process)
        try:
            log.close()
        except OSError:
            pass

    returncode = process.returncode
    if returncode is None:
        returncode = -9
    return returncode, kill_reason


def _has_audio_stream(ffmpeg, path):
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return True
    try:
        result = subprocess.run(
            [
                ffprobe, "-v", "error",
                "-select_streams", "a",
                "-show_entries", "stream=index",
                "-of", "csv=p=0",
                path,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return True
    if result.returncode != 0:
        return True
    return bool(result.stdout.strip())


def _restore_audio(ffmpeg, video_path, source, destination, frames=0, fps=25.0):
    log_path = destination + ".ffmpeg.log"
    timeout = _ffmpeg_timeout(frames, fps)
    attempts = (
        ("copying video stream", ["-c:v", "copy", "-c:a", "aac"]),
        (
            "re-encoding to H.264",
            [
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
            ],
        ),
    )

    notes = []
    for label, codec_args in attempts:
        try:
            os.remove(destination)
        except OSError:
            pass

        command = [
            ffmpeg, "-hide_banner", "-nostdin", "-y",
            "-i", video_path,
            "-i", source,
            "-map", "0:v:0",
            "-map", "1:a:0?",
            *codec_args,
            "-shortest",
            destination,
        ]

        started = time.time()
        returncode, kill_reason = _run_ffmpeg_logged(
            command, log_path, destination, timeout=timeout
        )
        elapsed = time.time() - started
        try:
            size = os.path.getsize(destination)
        except OSError:
            size = 0

        if returncode == 0 and size > 0:
            try:
                os.remove(log_path)
            except OSError:
                pass
            return True, ""

        detail = f"{label} failed after {elapsed:.1f} s (exit {returncode}"
        if kill_reason:
            detail += f"; {kill_reason}"
        detail += ")"
        notes.append(detail)

    tail = _tail_of_file(log_path)
    note = "; ".join(notes)
    if tail:
        note += "\n" + tail
    if os.path.exists(log_path):
        note += "\nFFmpeg log saved at:\n" + log_path
    return False, note


def colorize_video_file(source, destination, checkpoint_name="colorsurge_large.pth",
                        model_type="Large", input_size=(384, 384), clip_len=16,
                        vibrancy=None, contrast=1.08, reference_paths=None,
                        ref_strength=None, auto_params=True, on_status=None,
                        on_progress=None, on_download=None, cancel_event=None):
    """Colorize `source` B&W movie into `destination` with full vibrant realistic colors."""
    emit_status = on_status or (lambda _msg: None)
    emit_progress = on_progress or (lambda _pct: None)
    temp_path = None
    capture = None
    writer = None

    resolved_refs = collect_reference_images(reference_paths)
    ref_profile = compute_reference_palette_profile(resolved_refs)

    if auto_params or vibrancy is None or ref_strength is None:
        auto_vib, auto_ref = estimate_auto_color_params(
            ref_profile,
            default_vibrancy=1.36 if vibrancy is None else float(vibrancy),
            default_ref_strength=0.62 if ref_strength is None else float(ref_strength),
        )
        effective_vibrancy = auto_vib if (auto_params or vibrancy is None) else float(vibrancy)
        effective_ref_strength = (
            auto_ref if (auto_params or ref_strength is None) else float(ref_strength)
        )
    else:
        effective_vibrancy = float(vibrancy)
        effective_ref_strength = float(ref_strength)

    try:
        ref_note = (
            f" • vibrant={effective_vibrancy:.2f}x, ref_match={effective_ref_strength:.2f} "
            f"from {len(resolved_refs)} PNG/JPG ref(s)"
            if resolved_refs
            else f" • vibrant={effective_vibrancy:.2f}x"
        )
        emit_status(f"Loading ColorSurge ({model_type}), ConvNeXt V2, MMCV & MMEngine{ref_note}…")

        colorizer, note = create_colorizer(
            checkpoint_name=checkpoint_name,
            model_type=model_type,
            input_size=input_size,
            clip_len=clip_len,
            vibrancy=effective_vibrancy,
            contrast=contrast,
            reference_paths=resolved_refs,
            ref_strength=effective_ref_strength,
            progress=on_download,
            cancel_event=cancel_event,
        )
        if note:
            emit_status(note)

        if cancel_event is not None and cancel_event.is_set():
            return {"status": "cancelled", "output_path": destination}

        capture = cv2.VideoCapture(str(source))
        if not capture.isOpened():
            raise RuntimeError("OpenCV could not open the selected video.")

        fps = capture.get(cv2.CAP_PROP_FPS)
        if not fps or not np.isfinite(fps) or fps <= 0:
            fps = 25.0

        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames < 0:
            total_frames = 0

        temp_path = str(destination) + ".noaudio.tmp.mp4"
        writer = cv2.VideoWriter(
            temp_path,
            cv2.VideoWriter_fourcc(*"mp4v"),
            fps,
            (width, height),
        )
        if not writer.isOpened():
            raise RuntimeError("OpenCV could not create the output video file.")

        processed = 0
        clip_buffer = []
        emit_status("Colorizing frames in full vibrant realistic color…")

        def flush_clip(buf):
            nonlocal processed
            if not buf:
                return
            colored_frames = colorizer.colorize_clip(buf)
            for out_frame in colored_frames:
                writer.write(out_frame)
                processed += 1
                if total_frames:
                    percent = min(100.0, processed * 100.0 / total_frames)
                    emit_progress(percent)
                if processed % 25 == 0:
                    emit_status(f"Colorized {processed} frame(s)…")

        while True:
            if cancel_event is not None and cancel_event.is_set():
                return {"status": "cancelled", "output_path": destination}

            ok, frame = capture.read()
            if not ok:
                break

            clip_buffer.append(frame)
            if len(clip_buffer) >= clip_len:
                flush_clip(clip_buffer)
                clip_buffer.clear()

        if clip_buffer and (cancel_event is None or not cancel_event.is_set()):
            flush_clip(clip_buffer)
            clip_buffer.clear()

        if processed == 0:
            raise RuntimeError("The selected video contains no readable frames.")

        writer.release()
        writer = None
        capture.release()
        capture = None

        if cancel_event is not None and cancel_event.is_set():
            return {"status": "cancelled", "output_path": destination}

        ffmpeg = shutil.which("ffmpeg")
        has_audio = bool(ffmpeg) and _has_audio_stream(ffmpeg, str(source))
        audio_restored = False
        audio_note = ""

        if has_audio:
            emit_status("Restoring the original audio…")
            audio_restored, audio_note = _restore_audio(
                ffmpeg, temp_path, str(source), str(destination), frames=processed, fps=fps
            )
        elif ffmpeg:
            emit_status("Finishing the video (source has no audio track)…")
            shutil.move(temp_path, str(destination))
            temp_path = None
            audio_restored = False
        else:
            audio_note = "FFmpeg was not found on this computer."

        if audio_restored:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                temp_path = None
        elif temp_path and os.path.exists(temp_path):
            try:
                shutil.move(temp_path, str(destination))
            except OSError:
                shutil.copyfile(temp_path, str(destination))
            temp_path = None

        emit_progress(100.0)
        return {
            "status": "done",
            "output_path": str(destination),
            "frames": processed,
            "fps": fps,
            "references_used": len(resolved_refs),
            "vibrancy": effective_vibrancy,
            "ref_strength": effective_ref_strength,
            "audio_restored": audio_restored,
            "audio_note": audio_note,
        }

    finally:
        if writer is not None:
            writer.release()
        if capture is not None:
            capture.release()
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# FastAPI server integration
# ---------------------------------------------------------------------------
def create_fastapi_app():
    """Create and return the FastAPI application instance."""
    from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
    from fastapi.responses import FileResponse

    api = FastAPI(
        title=APP_NAME,
        description=f"{APP_CREDIT} — ColorSurge + ConvNeXt V2 Large + MMCV + MMEngine video colorization API",
        version="2.16.0",
    )

    @api.get("/health")
    def health():
        available, reason = colorsurge_is_available()
        mim_ok, mim_info = openmim_is_available()
        mmcv_ok, mmcv_info = mmcv_is_available("2.0.0")
        mm_ok, mm_info = mmengine_is_available()
        backbone_path = MODEL_DIR / CONVNEXTV2_LARGE_FILENAME
        return {
            "app": APP_NAME,
            "credit": APP_CREDIT,
            "conda_env": CONDA_ENV_NAME,
            "python_version": CONDA_PYTHON_VERSION,
            "pytorch_stack": {
                "torch": TORCH_VERSION,
                "torchvision": TORCHVISION_VERSION,
                "torchaudio": TORCHAUDIO_VERSION,
                "index_url": PYTORCH_CU118_INDEX_URL,
            },
            "setup_commands": list(SETUP_COMMANDS),
            "colorsurge_available": available,
            "reason": reason,
            "openmim_available": mim_ok,
            "openmim": mim_info,
            "mmcv_available": mmcv_ok,
            "mmcv": mmcv_info,
            "mmengine_available": mm_ok,
            "mmengine": mm_info,
            "supported_reference_formats": list(SUPPORTED_REF_EXTENSIONS),
            "auto_calibration_supported": True,
            "model_dir": str(MODEL_DIR),
            "convnextv2_large_url": CONVNEXTV2_LARGE_URL,
            "convnextv2_large_cached": backbone_path.is_file(),
        }

    @api.post("/colorize")
    def colorize_endpoint(
        background_tasks: BackgroundTasks,
        video: UploadFile = File(...),
        references: list[UploadFile] = File(default=[]),
        model_name: str = Form(default="colorsurge_large.pth"),
        model_type: str = Form(default="Large"),
        vibrancy: float | None = Form(default=None),
        contrast: float = Form(default=1.08),
        ref_strength: float | None = Form(default=None),
        auto_params: bool = Form(default=True),
        clip_len: int = Form(default=16),
        input_size: int = Form(default=384),
    ):
        if not video.filename:
            raise HTTPException(status_code=400, detail="Video filename is required.")

        work_dir = Path(tempfile.mkdtemp(prefix="magic_colorizer_api_"))
        input_suffix = Path(video.filename).suffix or ".mp4"
        input_file = work_dir / f"input{input_suffix}"
        output_file = work_dir / f"{Path(video.filename).stem}_colorized.mp4"

        try:
            with open(input_file, "wb") as out_vid:
                shutil.copyfileobj(video.file, out_vid)

            ref_paths = []
            for idx, ref_img in enumerate(references or []):
                if not ref_img.filename:
                    continue
                ref_suffix = Path(ref_img.filename).suffix.lower()
                if ref_suffix not in SUPPORTED_REF_EXTENSIONS:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Unsupported reference format '{ref_suffix}'. Use PNG or JPG.",
                    )
                ref_dest = work_dir / f"ref_{idx}{ref_suffix}"
                with open(ref_dest, "wb") as out_ref:
                    shutil.copyfileobj(ref_img.file, out_ref)
                ref_paths.append(str(ref_dest))

            result = colorize_video_file(
                source=str(input_file),
                destination=str(output_file),
                checkpoint_name=model_name,
                model_type=model_type,
                input_size=(int(input_size), int(input_size)),
                clip_len=max(1, int(clip_len)),
                vibrancy=vibrancy,
                contrast=float(contrast),
                reference_paths=ref_paths,
                ref_strength=ref_strength,
                auto_params=bool(auto_params),
            )
        except HTTPException:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        if result.get("status") != "done" or not output_file.is_file():
            shutil.rmtree(work_dir, ignore_errors=True)
            raise HTTPException(status_code=500, detail="Video colorization did not produce an output file.")

        background_tasks.add_task(shutil.rmtree, work_dir, True)
        return FileResponse(
            path=str(output_file),
            media_type="video/mp4",
            filename=output_file.name,
            background=background_tasks,
        )

    return api


try:
    app_api = create_fastapi_app()
except ImportError:
    app_api = None


class MagicVideoColorizerApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("660x475")
        self.root.minsize(580, 430)

        self.input_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.reference_paths = []
        self.reference_summary = tk.StringVar(value="None selected")
        self.model_choice = tk.StringVar(value="colorsurge_large.pth")
        self.model_type_choice = tk.StringVar(value="Large")
        self.auto_calibrate = tk.BooleanVar(value=True)
        self.vibrancy_choice = tk.DoubleVar(value=1.36)
        self.ref_strength_choice = tk.DoubleVar(value=0.62)
        self.status_text = tk.StringVar(value="Choose a black-and-white movie and optional PNG/JPG references.")
        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker = None

        self.model_choice.trace_add("write", self._on_model_choice_changed)
        self.vibrancy_choice.trace_add("write", self._on_vibrancy_changed)
        self.ref_strength_choice.trace_add("write", self._on_ref_strength_changed)
        self._build_interface()
        self.root.after(100, self._process_events)

    def _on_model_choice_changed(self, *_args):
        name = self.model_choice.get().strip()
        if name in COLORSURGE_MODELS:
            self.model_type_choice.set(COLORSURGE_MODELS[name].model_type)
        elif "tiny" in name.lower():
            self.model_type_choice.set("Tiny")
        elif "large" in name.lower():
            self.model_type_choice.set("Large")

    def _on_vibrancy_changed(self, *_args):
        if hasattr(self, "vibrancy_value_label"):
            self.vibrancy_value_label.configure(text=f"{self.vibrancy_choice.get():.2f}x")

    def _on_ref_strength_changed(self, *_args):
        if hasattr(self, "ref_strength_label"):
            self.ref_strength_label.configure(text=f"{self.ref_strength_choice.get():.2f}")

    def _sync_auto_from_refs(self):
        if not self.auto_calibrate.get():
            return
        profile = compute_reference_palette_profile(self.reference_paths)
        auto_vib, auto_ref = estimate_auto_color_params(profile)
        self.vibrancy_choice.set(auto_vib)
        self.ref_strength_choice.set(auto_ref)

    def _build_interface(self):
        container = ttk.Frame(self.root, padding=20)
        container.pack(fill="both", expand=True)

        title = ttk.Label(container, text=APP_NAME, font=("TkDefaultFont", 17, "bold"))
        title.pack(anchor="w")

        credit = ttk.Label(container, text=f"{APP_CREDIT} • ColorSurge + ConvNeXt V2 + MMCV + MMEngine + FastAPI")
        credit.pack(anchor="w", pady=(2, 12))

        input_row = ttk.Frame(container)
        input_row.pack(fill="x", pady=4)
        ttk.Label(input_row, text="Input black-and-white movie:").pack(anchor="w")
        input_controls = ttk.Frame(input_row)
        input_controls.pack(fill="x", pady=(3, 0))
        self.input_entry = ttk.Entry(input_controls, textvariable=self.input_path)
        self.input_entry.pack(side="left", fill="x", expand=True)
        self.browse_input_button = ttk.Button(input_controls, text="Browse…", command=self._choose_input)
        self.browse_input_button.pack(side="left", padx=(8, 0))

        output_row = ttk.Frame(container)
        output_row.pack(fill="x", pady=6)
        ttk.Label(output_row, text="Save colorized movie as:").pack(anchor="w")
        output_controls = ttk.Frame(output_row)
        output_controls.pack(fill="x", pady=(3, 0))
        self.output_entry = ttk.Entry(output_controls, textvariable=self.output_path)
        self.output_entry.pack(side="left", fill="x", expand=True)
        self.browse_output_button = ttk.Button(output_controls, text="Browse…", command=self._choose_output)
        self.browse_output_button.pack(side="left", padx=(8, 0))

        ref_row = ttk.Frame(container)
        ref_row.pack(fill="x", pady=6)
        ttk.Label(ref_row, text="Reference color pictures (PNG or JPG):").pack(anchor="w")
        ref_controls = ttk.Frame(ref_row)
        ref_controls.pack(fill="x", pady=(3, 0))
        self.ref_entry = ttk.Entry(ref_controls, textvariable=self.reference_summary, state="readonly")
        self.ref_entry.pack(side="left", fill="x", expand=True)
        self.browse_ref_button = ttk.Button(ref_controls, text="Add PNG/JPG…", command=self._choose_references)
        self.browse_ref_button.pack(side="left", padx=(8, 0))
        self.clear_ref_button = ttk.Button(ref_controls, text="Clear", command=self._clear_references)
        self.clear_ref_button.pack(side="left", padx=(6, 0))

        model_row = ttk.Frame(container)
        model_row.pack(fill="x", pady=(6, 4))
        ttk.Label(model_row, text="ColorSurge model:").pack(side="left")
        self.model_combo = ttk.Combobox(
            model_row,
            textvariable=self.model_choice,
            values=list(COLORSURGE_MODELS.keys()),
            state="readonly",
            width=22,
        )
        self.model_combo.pack(side="left", padx=(8, 0))

        ttk.Label(model_row, text="Decoder:").pack(side="left", padx=(10, 0))
        self.model_type_combo = ttk.Combobox(
            model_row,
            textvariable=self.model_type_choice,
            values=list(MODEL_TYPES),
            state="readonly",
            width=8,
        )
        self.model_type_combo.pack(side="left", padx=(6, 0))

        self.auto_check = ttk.Checkbutton(
            model_row,
            text="Auto Vibrancy & Ref Match",
            variable=self.auto_calibrate,
            command=self._sync_auto_from_refs,
        )
        self.auto_check.pack(side="left", padx=(12, 0))

        tone_row = ttk.Frame(container)
        tone_row.pack(fill="x", pady=(6, 2))
        ttk.Label(tone_row, text="Vibrancy:").pack(side="left")
        self.vibrancy_scale = ttk.Scale(
            tone_row,
            from_=1.0,
            to=1.6,
            variable=self.vibrancy_choice,
            orient="horizontal",
            length=125,
        )
        self.vibrancy_scale.pack(side="left", padx=(6, 4))
        self.vibrancy_value_label = ttk.Label(
            tone_row,
            text=f"{self.vibrancy_choice.get():.2f}x",
            width=6,
        )
        self.vibrancy_value_label.pack(side="left")

        ttk.Label(tone_row, text="Ref Match:").pack(side="left", padx=(12, 0))
        self.ref_strength_scale = ttk.Scale(
            tone_row,
            from_=0.0,
            to=1.0,
            variable=self.ref_strength_choice,
            orient="horizontal",
            length=125,
        )
        self.ref_strength_scale.pack(side="left", padx=(6, 4))
        self.ref_strength_label = ttk.Label(
            tone_row,
            text=f"{self.ref_strength_choice.get():.2f}",
            width=5,
        )
        self.ref_strength_label.pack(side="left")

        self.progress = ttk.Progressbar(container, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(14, 6))

        self.status_label = ttk.Label(container, textvariable=self.status_text, wraplength=615)
        self.status_label.pack(anchor="w", pady=(0, 10))

        button_row = ttk.Frame(container)
        button_row.pack(fill="x")
        self.start_button = ttk.Button(button_row, text="Colorize Movie", command=self._start_colorization)
        self.start_button.pack(side="left")
        self.cancel_button = ttk.Button(button_row, text="Cancel", command=self._cancel_colorization, state="disabled")
        self.cancel_button.pack(side="left", padx=(8, 0))

        note = ttk.Label(
            container,
            text="Automatically converts B&W movies into full vibrant realistic color using PNG/JPG reference pictures.",
            wraplength=615,
        )
        note.pack(anchor="w", pady=(14, 0))

    def _choose_input(self):
        path = filedialog.askopenfilename(
            title="Choose a black-and-white movie",
            filetypes=[
                ("Video files", "*.mp4 *.avi *.mov *.mkv *.m4v *.mpeg *.mpg *.wmv"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        self.input_path.set(path)
        source = Path(path)
        self.output_path.set(str(source.with_name(f"{source.stem}_colorized.mp4")))

    def _choose_output(self):
        path = filedialog.asksaveasfilename(
            title="Save colorized movie",
            defaultextension=".mp4",
            filetypes=[("MP4 video", "*.mp4"), ("All files", "*.*")],
        )
        if path:
            self.output_path.set(path)

    def _choose_references(self):
        paths = filedialog.askopenfilenames(
            title="Choose reference color picture(s) (PNG or JPG)",
            filetypes=[
                ("PNG and JPG images", "*.png *.jpg *.jpeg"),
                ("PNG images", "*.png"),
                ("JPG images", "*.jpg *.jpeg"),
            ],
        )
        if not paths:
            return
        self.reference_paths = collect_reference_images(paths)
        names = [Path(p).name for p in self.reference_paths]
        self.reference_summary.set(f"{len(names)} PNG/JPG ref(s): " + ", ".join(names))
        self._sync_auto_from_refs()

    def _clear_references(self):
        self.reference_paths = []
        self.reference_summary.set("None selected")
        self._sync_auto_from_refs()

    def _start_colorization(self):
        source = self.input_path.get().strip()
        destination = self.output_path.get().strip()

        if not source or not Path(source).is_file():
            messagebox.showerror("Missing input", "Choose a valid input movie.")
            return
        if not destination:
            messagebox.showerror("Missing output", "Choose where to save the movie.")
            return
        if os.path.abspath(source) == os.path.abspath(destination):
            messagebox.showerror("Invalid output", "The output path must be different from the input movie.")
            return

        self.cancel_event.clear()
        self.progress["value"] = 0
        self.status_text.set("Starting automatic full-vibrancy colorization…")
        self._set_running(True)

        auto_mode = bool(self.auto_calibrate.get())
        self.worker = threading.Thread(
            target=self._colorize_video,
            args=(
                source,
                destination,
                self.model_choice.get().strip(),
                self.model_type_choice.get().strip(),
                None if auto_mode else float(self.vibrancy_choice.get()),
                list(self.reference_paths),
                None if auto_mode else float(self.ref_strength_choice.get()),
                auto_mode,
            ),
            daemon=True,
        )
        self.worker.start()

    def _cancel_colorization(self):
        self.cancel_event.set()
        self.status_text.set("Cancellation requested…")

    def _set_running(self, running):
        normal_or_disabled = "disabled" if running else "normal"
        readonly_or_disabled = "disabled" if running else "readonly"
        self.input_entry.configure(state=normal_or_disabled)
        self.output_entry.configure(state=normal_or_disabled)
        self.browse_input_button.configure(state=normal_or_disabled)
        self.browse_output_button.configure(state=normal_or_disabled)
        self.browse_ref_button.configure(state=normal_or_disabled)
        self.clear_ref_button.configure(state=normal_or_disabled)
        self.model_combo.configure(state=readonly_or_disabled)
        self.model_type_combo.configure(state=readonly_or_disabled)
        self.auto_check.configure(state=normal_or_disabled)
        self.vibrancy_scale.configure(state=normal_or_disabled)
        self.ref_strength_scale.configure(state=normal_or_disabled)
        self.start_button.configure(state=normal_or_disabled)
        self.cancel_button.configure(state="normal" if running else "disabled")

    def _colorize_video(self, source, destination, checkpoint_name, model_type,
                        vibrancy, reference_paths, ref_strength, auto_params):
        try:
            result = colorize_video_file(
                source=source,
                destination=destination,
                checkpoint_name=checkpoint_name,
                model_type=model_type,
                input_size=(384, 384),
                clip_len=16,
                vibrancy=vibrancy,
                contrast=1.08,
                reference_paths=reference_paths,
                ref_strength=ref_strength,
                auto_params=auto_params,
                on_status=lambda msg: self.events.put(("status", msg)),
                on_progress=lambda pct: self.events.put(("progress", pct)),
                on_download=lambda stage, info: self.events.put(("download", (stage, info))),
                cancel_event=self.cancel_event,
            )
            if result.get("status") == "cancelled":
                self.events.put(("cancelled", None))
                return

            final_path = result["output_path"]
            if not result.get("audio_restored") and result.get("audio_note"):
                first_line = (result["audio_note"].strip().splitlines() or ["unknown problem"])[0]
                final_path = f"{final_path}  (saved WITHOUT audio: {first_line})"
            self.events.put(("done", final_path))

        except Exception as error:
            self.events.put(("error", str(error)))

    def _show_download(self, stage, info):
        if stage == "info":
            msg = info.get("message", "")
            if msg:
                self.status_text.set(msg)
        elif stage == "file":
            self.status_text.set(f"Downloading checkpoint: {info.get('label', 'model')}")
            self.progress["value"] = 0
        elif stage == "bytes":
            done = info.get("done") or 0
            total = info.get("total") or 0
            if total:
                self.status_text.set(
                    f"Downloading {info.get('label', 'checkpoint')}: "
                    f"{done / 1048576:.1f} / {total / 1048576:.1f} MB "
                    f"({min(100, done * 100 // total)}%)"
                )
            else:
                self.status_text.set(
                    f"Downloading {info.get('label', 'checkpoint')}: {done / 1048576:.1f} MB"
                )
        elif stage == "verified":
            self.status_text.set(f"Ready: {info.get('label', 'checkpoint')}.")

    def _process_events(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self.status_text.set(payload)
                elif kind == "progress":
                    self.progress["value"] = payload
                elif kind == "download":
                    self._show_download(*payload)
                elif kind == "done":
                    self.progress["value"] = 100
                    self.status_text.set(f"Finished: {payload}")
                    self._set_running(False)
                    messagebox.showinfo("Done", f"Saved to:\n{payload}")
                elif kind == "cancelled":
                    self.status_text.set("Colorization cancelled.")
                    self._set_running(False)
                elif kind == "error":
                    self.status_text.set("An error occurred.")
                    self._set_running(False)
                    messagebox.showerror("Error", payload)
        except Exception:
            pass
        finally:
            self.root.after(100, self._process_events)


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        description=f"{APP_NAME} — Automatically convert B&W movies with full vibrant realistic colors from PNG/JPG references."
    )
    parser.add_argument("--check", "--diagnose", action="store_true", dest="diagnose")
    parser.add_argument(
        "--install-mmcv", action="store_true",
        help="Install openmim, mmcv>=2.0.0, and mmengine in the active Python environment.",
    )
    parser.add_argument(
        "--bootstrap-env", action="store_true",
        help="Create/update the `colorsurge` conda environment with Python 3.12, PyTorch 2.6.0 cu118, basicsr, openmim, mmcv>=2.0.0, and mmengine.",
    )
    parser.add_argument(
        "--write-setup-script", nargs="?", const="setup_colorsurge_env.sh", default=None,
        help="Write shell setup script for the `colorsurge` conda environment (default: setup_colorsurge_env.sh).",
    )
    parser.add_argument(
        "--build-exe", nargs="?", const="", default=None,
        help="Build the PyInstaller executable from Magic Video Colorizer.spec with setuptools/pkg_resources exclusions.",
    )
    parser.add_argument("--serve", action="store_true", help="Run as a FastAPI HTTP server.")
    parser.add_argument("--host", default=os.environ.get("MAGIC_COLORIZER_HOST", "127.0.0.1"))
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("MAGIC_COLORIZER_PORT", "8000")),
    )
    parser.add_argument("-i", "--input", dest="input_video", help="Path to input B&W movie file.")
    parser.add_argument("-o", "--output", dest="output_video", help="Path to output colorized MP4.")
    parser.add_argument(
        "-r", "--refs", nargs="*", default=[],
        help="Reference color picture(s) or folder in PNG or JPG format.",
    )
    parser.add_argument("--model", default="colorsurge_large.pth", help="ColorSurge checkpoint filename.")
    parser.add_argument("--model-type", choices=list(MODEL_TYPES), default="Large")
    parser.add_argument("--vibrancy", type=float, default=None, help="Override vibrancy multiplier (auto if omitted).")
    parser.add_argument("--contrast", type=float, default=1.08, help="Contrast multiplier (default: 1.08).")
    parser.add_argument(
        "--ref-strength", type=float, default=None,
        help="Override reference palette match strength 0..1 (auto if omitted).",
    )
    parser.add_argument(
        "--no-auto", action="store_false", dest="auto_params", default=True,
        help="Disable automatic vibrancy and ref_strength estimation from reference pictures.",
    )
    parser.add_argument("--clip-len", type=int, default=16, help="Temporal clip length (default: 16).")
    args, _unknown = parser.parse_known_args(argv)
    return args


if __name__ == "__main__":
    cli_args = _parse_args(sys.argv[1:])

    if cli_args.write_setup_script is not None:
        script_file = write_setup_script(cli_args.write_setup_script)
        _log_info(f"Wrote setup script to {script_file}")
        if not (cli_args.bootstrap_env or cli_args.install_mmcv or cli_args.build_exe is not None or cli_args.diagnose or cli_args.serve or cli_args.input_video):
            raise SystemExit(0)

    if cli_args.bootstrap_env:
        boot_res = bootstrap_colorsurge_environment()
        _log_info(json.dumps(boot_res, indent=2))
        if not boot_res.get("ok"):
            raise SystemExit(1)

    if cli_args.install_mmcv:
        mmcv_ok, mmcv_info = ensure_openmim_and_mmcv("2.0.0", allow_install=True)
        _log_info(f"MMCV/MMEngine install check: {mmcv_info}")
        if not mmcv_ok:
            raise SystemExit(1)

    if cli_args.build_exe is not None:
        built_spec = build_pyinstaller_executable(spec_path=cli_args.build_exe or None)
        _log_info(f"Built executable from spec: {built_spec}")
        raise SystemExit(0)

    if cli_args.diagnose:
        mim_ok, mim_info = openmim_is_available()
        mmcv_ok, mmcv_info = mmcv_is_available("2.0.0")
        mm_ok, mm_info = mmengine_is_available()
        _log_info(f"OpenMIM check: {mim_info}")
        _log_info(f"MMCV check: {mmcv_info}")
        _log_info(f"MMEngine check: {mm_info}")
        ok, reason = colorsurge_is_available()
        if ok:
            _log_info("OK: CUDA, PyTorch, and ABTols/ColorSurge are available.")
            raise SystemExit(0)
        _log_info(f"ColorSurge check failed: {reason}")
        raise SystemExit(1)

    if cli_args.serve:
        try:
            import uvicorn
        except ImportError as exc:
            print("FastAPI server requires 'fastapi', 'python-multipart', and 'uvicorn'.", file=sys.stderr)
            raise SystemExit(1) from exc

        fastapi_instance = app_api or create_fastapi_app()
        uvicorn.run(fastapi_instance, host=cli_args.host, port=cli_args.port)
        raise SystemExit(0)

    if cli_args.input_video:
        src = Path(cli_args.input_video)
        if not src.is_file():
            print(f"Input movie not found: {src}", file=sys.stderr)
            raise SystemExit(1)
        dst = Path(cli_args.output_video) if cli_args.output_video else src.with_name(f"{src.stem}_colorized.mp4")
        refs = collect_reference_images(cli_args.refs)
        res = colorize_video_file(
            source=str(src),
            destination=str(dst),
            checkpoint_name=cli_args.model,
            model_type=cli_args.model_type,
            clip_len=cli_args.clip_len,
            vibrancy=cli_args.vibrancy,
            contrast=cli_args.contrast,
            reference_paths=refs,
            ref_strength=cli_args.ref_strength,
            auto_params=cli_args.auto_params,
            on_status=lambda m: print(f"[status] {m}"),
        )
        print(
            f"Saved colorized movie to {res['output_path']} "
            f"({res['frames']} frames, refs={res['references_used']}, "
            f"vibrancy={res['vibrancy']:.2f}x, ref_match={res['ref_strength']:.2f})."
        )
        raise SystemExit(0)

    root = tk.Tk()
    app = MagicVideoColorizerApp(root)
    root.mainloop()