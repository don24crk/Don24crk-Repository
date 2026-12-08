#!/usr/bin/env python3
"""Magic Video Colorizer remade around instant-high/deoldify-onnx (ONNX Runtime)
with full reference-picture-guided colorization for black-and-white movies
and automatic fallback when cuDNN 9.29 (cudnn64_9.dll) is unavailable.
"""

import argparse
import ctypes
import math
import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np


APP_NAME = "Magic Video Colorizer (DeOldify ONNX)"
APP_CREDIT = "Powered by instant-high/deoldify-onnx & ONNX Runtime"
DEOLDIFY_ONNX_REPO_URL = "https://github.com/instant-high/deoldify-onnx.git"
DEOLDIFY_DRIVE_FOLDER_URL = (
    "https://drive.google.com/drive/folders/1bU9Zj7zGVEujIzvDTb1b9cyWU3s__WQR?usp=sharing"
)

MODEL_DIR = Path(
    os.environ.get("MAGIC_COLORIZER_MODEL_DIR", "").strip()
    or (Path.home() / ".cache" / "don24crk_magic_video_colorizer_onnx")
)

SUPPORTED_REF_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


@dataclass(frozen=True)
class OnnxModelPreset:
    key: str
    label: str
    default_filename: str
    render_factor: int
    fp16_default: bool
    description: str


MODEL_PRESETS = {
    "video_fp16": OnnxModelPreset(
        key="video_fp16",
        label="DeOldify Video ONNX (FP16)",
        default_filename="deoldify_video_fp16.onnx",
        render_factor=21,
        fp16_default=True,
        description="FP16 ONNX model from instant-high/deoldify-onnx for fast GPU/CPU inference",
    ),
    "video_fp32": OnnxModelPreset(
        key="video_fp32",
        label="DeOldify Video ONNX (FP32)",
        default_filename="deoldify_video.onnx",
        render_factor=21,
        fp16_default=False,
        description="Full-precision FP32 ONNX model from instant-high/deoldify-onnx",
    ),
    "artistic_fp16": OnnxModelPreset(
        key="artistic_fp16",
        label="DeOldify Artistic ONNX (FP16)",
        default_filename="deoldify_artistic_fp16.onnx",
        render_factor=24,
        fp16_default=True,
        description="Rich palette ONNX variant converted to FP16",
    ),
    "artistic_fp32": OnnxModelPreset(
        key="artistic_fp32",
        label="DeOldify Artistic ONNX (FP32)",
        default_filename="deoldify_artistic.onnx",
        render_factor=24,
        fp16_default=False,
        description="Rich palette ONNX variant in FP32",
    ),
}


def find_deoldify_onnx_repo():
    """Locate a local checkout of instant-high/deoldify-onnx if present."""
    env_dir = os.environ.get("DEOLDIFY_ONNX_REPO_DIR", "").strip()
    roots = []
    if env_dir:
        roots.append(Path(env_dir))
    home = Path.home()
    roots.extend([
        Path.cwd() / "deoldify-onnx",
        Path.cwd() / "deoldify-onnx-main",
        Path.cwd().parent / "deoldify-onnx",
        home / "deoldify-onnx",
        home / "deoldify-onnx-main",
        home / "projects" / "deoldify-onnx",
        home / "git" / "deoldify-onnx",
    ])
    for root in roots:
        if (root / "video.py").is_file() or (root / "image.py").is_file():
            return root.resolve()
    return None


def resolve_onnx_model_path(model_path=None, preset="video_fp16"):
    """Find an `.onnx` checkpoint on disk or raise a clear setup message."""
    if model_path:
        p = Path(model_path).expanduser()
        if p.is_file():
            return p.resolve()
        if (MODEL_DIR / p).is_file():
            return (MODEL_DIR / p).resolve()
        repo = find_deoldify_onnx_repo()
        if repo is not None and (repo / p).is_file():
            return (repo / p).resolve()
        raise FileNotFoundError(f"ONNX model file not found: {p}")

    env_model = os.environ.get("DEOLDIFY_ONNX_MODEL", "").strip()
    if env_model:
        return resolve_onnx_model_path(env_model, preset=preset)

    spec = MODEL_PRESETS.get(preset, MODEL_PRESETS["video_fp16"])
    search_dirs = [MODEL_DIR, Path.cwd()]
    try:
        search_dirs.append(Path(__file__).resolve().parent)
    except (NameError, OSError):
        pass
    repo = find_deoldify_onnx_repo()
    if repo is not None:
        search_dirs.extend([repo, repo / "models", repo / "weights"])

    for folder in search_dirs:
        if not folder or not folder.is_dir():
            continue
        candidate = folder / spec.default_filename
        if candidate.is_file():
            return candidate.resolve()
        for onnx_file in sorted(folder.glob("*.onnx")):
            return onnx_file.resolve()

    raise FileNotFoundError(
        f"No .onnx model found for preset '{preset}' ({spec.default_filename}).\n"
        f"Download models from instant-high/deoldify-onnx ({DEOLDIFY_DRIVE_FOLDER_URL}) "
        f"and place the .onnx file in:\n  {MODEL_DIR}\nor pass --model /path/to/model.onnx."
    )


def convert_onnx_to_fp16(source_onnx, output_onnx=None):
    """Convert an FP32 ONNX model to FP16 using onnx + onnxconverter_common."""
    src = Path(source_onnx).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Source ONNX model not found: {src}")

    if output_onnx:
        dst = Path(output_onnx).expanduser().resolve()
    else:
        dst = src.with_name(f"{src.stem}_fp16{src.suffix}")

    import onnx
    from onnxconverter_common import float16

    model = onnx.load(str(src))
    model_fp16 = float16.convert_float_to_float16(
        model,
        min_positive_val=1e-7,
        max_finite_val=1e4,
        keep_io_types=False,
        disable_shape_infer=False,
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    onnx.save(model_fp16, str(dst))
    return dst


def collect_reference_images(reference_inputs):
    """Resolve reference picture files from individual paths, comma lists, or folders."""
    if not reference_inputs:
        return []
    if isinstance(reference_inputs, (str, os.PathLike)):
        raw_items = [str(reference_inputs)]
    else:
        raw_items = [str(item) for item in reference_inputs if item]

    resolved = []
    seen = set()
    for item in raw_items:
        for token in item.split(";"):
            for sub_token in token.split(","):
                entry = sub_token.strip().strip('"').strip("'")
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


def _extract_dominant_lab_clusters(ab_samples, k=8):
    """Extract dominant realistic CIELAB chroma centers sorted by frequency."""
    if ab_samples is None or len(ab_samples) == 0:
        return np.array([[128.0, 128.0]], dtype=np.float32)
    samples = np.asarray(ab_samples, dtype=np.float32)
    if len(samples) > 12000:
        step = max(1, len(samples) // 12000)
        samples = samples[::step]
    actual_k = min(max(1, int(k)), len(samples))
    if actual_k == 1 or len(samples) < 16:
        return np.median(samples, axis=0, keepdims=True).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 25, 0.5)
    _, labels, centers = cv2.kmeans(
        samples,
        actual_k,
        None,
        criteria,
        4,
        cv2.KMEANS_PP_CENTERS,
    )
    if centers is None or len(centers) == 0:
        return np.median(samples, axis=0, keepdims=True).astype(np.float32)
    counts = np.bincount(labels.flatten(), minlength=actual_k)
    order = np.argsort(-counts)
    return centers[order].astype(np.float32)


def compute_reference_palette_profile(reference_paths, bank_size=128):
    """Build a realistic multi-band CIELAB palette & luminance-conditioned lookup bank
    from reference pictures while filtering extreme oversaturation/clipping noise.
    """
    valid_paths = collect_reference_images(reference_paths)
    if not valid_paths:
        return None

    all_l = []
    all_ab = []
    all_chroma = []
    per_image_profiles = []
    patch_entries = []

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

        realistic_mask = (l_flat > 10.0) & (l_flat < 245.0) & (chroma_flat < 82.0)
        if np.count_nonzero(realistic_mask) >= 64:
            l_sel = l_flat[realistic_mask]
            ab_sel = ab_flat[realistic_mask]
            ch_sel = chroma_flat[realistic_mask]
        else:
            valid_mask = (l_flat > 6.0) & (l_flat < 249.0)
            l_sel = l_flat[valid_mask] if np.any(valid_mask) else l_flat
            ab_sel = ab_flat[valid_mask] if np.any(valid_mask) else ab_flat
            ch_sel = chroma_flat[valid_mask] if np.any(valid_mask) else chroma_flat

        all_l.append(l_sel)
        all_ab.append(ab_sel)
        all_chroma.append(ch_sel)

        thumb = cv2.resize(lab, (24, 24), interpolation=cv2.INTER_AREA)
        thumb_l = thumb[:, :, 0].reshape(-1)
        thumb_ab = np.clip(thumb[:, :, 1:3].reshape(-1, 2), 64.0, 192.0)
        img_clusters = _extract_dominant_lab_clusters(ab_sel, k=6)
        img_mean_ab = np.median(ab_sel, axis=0).astype(np.float32)
        img_std_ab = np.clip(np.std(ab_sel, axis=0).astype(np.float32), 6.0, 42.0)

        per_image_profiles.append({
            "path": p,
            "mean_l": float(np.mean(l_sel)),
            "std_l": float(max(np.std(l_sel), 1.0)),
            "mean_ab": img_mean_ab,
            "std_ab": img_std_ab,
            "clusters": img_clusters,
        })
        for idx in range(len(thumb_l)):
            patch_entries.append((float(thumb_l[idx]), thumb_ab[idx]))

    if not all_ab:
        return None

    pooled_l = np.concatenate(all_l, axis=0)
    pooled_ab = np.vstack(all_ab)
    pooled_chroma = np.concatenate(all_chroma, axis=0)

    global_mean = np.median(pooled_ab, axis=0).astype(np.float32)
    global_std = np.clip(np.std(pooled_ab, axis=0).astype(np.float32), 6.0, 42.0)
    dominant_palette = _extract_dominant_lab_clusters(pooled_ab, k=10)

    bands = []
    for low, high in ((0.0, 85.0), (85.0, 170.0), (170.0, 256.0)):
        band_mask = (pooled_l >= low) & (pooled_l < high)
        if np.count_nonzero(band_mask) >= 64:
            band_ab = pooled_ab[band_mask]
            b_mean = np.median(band_ab, axis=0).astype(np.float32)
            b_std = np.clip(np.std(band_ab, axis=0).astype(np.float32), 6.0, 42.0)
        else:
            b_mean, b_std = global_mean, global_std
        bands.append((b_mean, b_std))

    lut_ab = np.repeat(global_mean.reshape(1, 2), 256, axis=0).astype(np.float32)
    if patch_entries:
        patch_l = np.array([item[0] for item in patch_entries], dtype=np.float32)
        patch_ab = np.array([item[1] for item in patch_entries], dtype=np.float32)
        bins = np.linspace(0.0, 255.0, min(bank_size, 64))
        bin_centers = []
        bin_ab = []
        for idx in range(len(bins) - 1):
            mask = (patch_l >= bins[idx]) & (patch_l < bins[idx + 1] + (1.0 if idx == len(bins) - 2 else 0.0))
            if np.any(mask):
                bin_centers.append(0.5 * (bins[idx] + bins[idx + 1]))
                bin_ab.append(np.median(patch_ab[mask], axis=0))
        if len(bin_centers) >= 2:
            centers_arr = np.array(bin_centers, dtype=np.float32)
            ab_arr = np.array(bin_ab, dtype=np.float32)
            levels = np.arange(256, dtype=np.float32)
            lut_ab[:, 0] = np.interp(levels, centers_arr, ab_arr[:, 0])
            lut_ab[:, 1] = np.interp(levels, centers_arr, ab_arr[:, 1])
            kernel = np.ones((9,), dtype=np.float32) / 9.0
            lut_ab[:, 0] = np.convolve(np.pad(lut_ab[:, 0], 4, mode="edge"), kernel, mode="valid")
            lut_ab[:, 1] = np.convolve(np.pad(lut_ab[:, 1], 4, mode="edge"), kernel, mode="valid")

    return {
        "count": len(per_image_profiles),
        "paths": [item["path"] for item in per_image_profiles],
        "global_mean": global_mean,
        "global_std": global_std,
        "dominant_palette": dominant_palette,
        "mean_chroma": float(np.mean(pooled_chroma)),
        "p80_chroma": float(np.percentile(pooled_chroma, 80)),
        "bands": bands,
        "lut_ab": lut_ab,
        "images": per_image_profiles,
    }


def estimate_auto_color_params(ref_profile, default_vibrancy=1.22, default_ref_strength=0.65):
    """Estimate realistic `(vibrancy, ref_strength)` from reference pictures or defaults."""
    if ref_profile is None:
        return round(float(default_vibrancy), 3), 0.0
    mean_chroma = float(ref_profile.get("mean_chroma", 20.0))
    p80_chroma = float(ref_profile.get("p80_chroma", 32.0))
    ref_count = max(1, int(ref_profile.get("count", 1)))
    richness = float(np.clip((0.55 * mean_chroma + 0.45 * p80_chroma - 9.0) / 24.0, 0.0, 1.25))
    auto_vib = float(np.clip(1.12 + 0.16 * richness, 1.12, 1.32))
    count_factor = float(np.clip(0.86 + 0.10 * math.log2(ref_count + 1), 0.86, 1.0))
    auto_ref = float(np.clip(0.78 * count_factor * (0.72 + 0.28 * min(richness, 1.0)), 0.42, 0.82))
    return round(auto_vib, 3), round(auto_ref, 3)


def apply_reference_guided_color(bgr_frame, ref_profile, strength=0.65,
                                 prev_ema_state=None, temporal_smooth=0.25):
    """Transfer realistic color statistics, dominant reference tones, and luminance-conditioned
    chroma from reference pictures onto a frame while preserving natural lighting.
    """
    if ref_profile is None or strength <= 1e-4:
        return bgr_frame, prev_ema_state

    strength = float(np.clip(strength, 0.0, 1.0))
    lab = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2LAB).astype(np.float32)
    l_chan = lab[:, :, 0]
    ab = lab[:, :, 1:3]

    target_bands = ref_profile["bands"]
    images = ref_profile.get("images") or []
    if len(images) > 1:
        frame_mean_l = float(np.mean(l_chan))
        frame_std_l = float(max(np.std(l_chan), 1.0))
        weights = []
        for item in images:
            dist = abs(item["mean_l"] - frame_mean_l) / 64.0 + abs(item["std_l"] - frame_std_l) / 48.0
            weights.append(1.0 / (0.15 + dist))
        w_arr = np.array(weights, dtype=np.float32)
        w_arr /= np.sum(w_arr)
        blended_mean = np.zeros((2,), dtype=np.float32)
        blended_std = np.zeros((2,), dtype=np.float32)
        for w_val, item in zip(w_arr, images):
            blended_mean += w_val * item["mean_ab"]
            blended_std += w_val * item["std_ab"]
        target_bands = [
            (0.55 * b_mean + 0.45 * blended_mean, 0.55 * b_std + 0.45 * blended_std)
            for b_mean, b_std in target_bands
        ]

    src_mean = np.mean(ab, axis=(0, 1), keepdims=True)
    src_std = np.clip(np.std(ab, axis=(0, 1), keepdims=True), 6.0, 42.0)
    norm_ab = (ab - src_mean) / src_std

    w_shadow = np.clip((95.0 - l_chan) / 55.0, 0.0, 1.0)
    w_high = np.clip((l_chan - 165.0) / 55.0, 0.0, 1.0)
    w_mid = np.clip(1.0 - w_shadow - w_high, 0.0, 1.0)
    w_sum = np.maximum(w_shadow + w_mid + w_high, 1e-5)
    w_shadow = (w_shadow / w_sum)[:, :, np.newaxis]
    w_mid = (w_mid / w_sum)[:, :, np.newaxis]
    w_high = (w_high / w_sum)[:, :, np.newaxis]

    target_mean = (
        w_shadow * target_bands[0][0].reshape(1, 1, 2)
        + w_mid * target_bands[1][0].reshape(1, 1, 2)
        + w_high * target_bands[2][0].reshape(1, 1, 2)
    )
    target_std = (
        w_shadow * target_bands[0][1].reshape(1, 1, 2)
        + w_mid * target_bands[1][1].reshape(1, 1, 2)
        + w_high * target_bands[2][1].reshape(1, 1, 2)
    )

    current_state = np.concatenate([target_mean.reshape(-1), target_std.reshape(-1)])
    if prev_ema_state is not None and prev_ema_state.shape == current_state.shape and temporal_smooth > 0:
        alpha_t = float(np.clip(temporal_smooth, 0.0, 0.85))
        smoothed_state = alpha_t * prev_ema_state + (1.0 - alpha_t) * current_state
        half = smoothed_state.size // 2
        target_mean = smoothed_state[:half].reshape(target_mean.shape)
        target_std = smoothed_state[half:].reshape(target_std.shape)
        next_ema_state = smoothed_state
    else:
        next_ema_state = current_state

    stat_matched_ab = norm_ab * target_std + target_mean

    dominant_palette = ref_profile.get("dominant_palette")
    if dominant_palette is not None and len(dominant_palette) > 0:
        h_s, w_s = stat_matched_ab.shape[:2]
        small_ab = cv2.resize(stat_matched_ab, (max(1, w_s // 4), max(1, h_s // 4)), interpolation=cv2.INTER_AREA)
        flat_s = small_ab.reshape(-1, 2)
        dists = np.linalg.norm(flat_s[:, np.newaxis, :] - dominant_palette[np.newaxis, :, :], axis=2)
        nearest_idx = np.argmin(dists, axis=1)
        snapped_small = dominant_palette[nearest_idx].reshape(small_ab.shape)
        snapped_ab = cv2.resize(snapped_small, (w_s, h_s), interpolation=cv2.INTER_LINEAR)
        stat_matched_ab = 0.72 * stat_matched_ab + 0.28 * snapped_ab

    lut_ab = ref_profile.get("lut_ab")
    if lut_ab is not None:
        l_idx = np.clip(np.rint(l_chan).astype(np.int32), 0, 255)
        lut_guided_ab = lut_ab[l_idx]
        matched_ab = 0.76 * stat_matched_ab + 0.24 * lut_guided_ab
    else:
        matched_ab = stat_matched_ab

    l_norm = l_chan[:, :, np.newaxis] / 255.0
    luma_mask = np.clip(1.0 - ((l_norm - 0.5) / 0.52) ** 4, 0.35, 1.0)
    blend_alpha = strength * luma_mask

    out_ab = np.clip((1.0 - blend_alpha) * ab + blend_alpha * matched_ab, 52.0, 204.0)
    merged = np.concatenate([l_chan[:, :, np.newaxis], out_ab], axis=-1).astype(np.uint8)
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR), next_ema_state


def apply_post_color_adjustments(bgr_frame, vibrancy=1.22, contrast=1.04,
                                   ref_profile=None, ref_strength=0.65,
                                   prev_ema_state=None, temporal_smooth=0.25):
    """Apply realistic reference-picture color grading, natural vibrancy, and balanced contrast."""
    out, next_ema = apply_reference_guided_color(
        bgr_frame,
        ref_profile=ref_profile,
        strength=ref_strength,
        prev_ema_state=prev_ema_state,
        temporal_smooth=temporal_smooth,
    )

    if abs(vibrancy - 1.0) >= 1e-3 or abs(contrast - 1.0) >= 1e-3:
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB).astype(np.float32)
        l_chan = lab[:, :, 0]
        a_chan = lab[:, :, 1] - 128.0
        b_chan = lab[:, :, 2] - 128.0
        if abs(contrast - 1.0) >= 1e-3:
            l_chan = np.clip((l_chan - 128.0) * contrast + 128.0, 1.0, 254.0)
        l_norm = l_chan / 255.0
        luma_mask = np.clip(1.0 - ((l_norm - 0.52) / 0.50) ** 4, 0.38, 1.0)
        chroma = np.sqrt(a_chan ** 2 + b_chan ** 2)
        gain = 1.0 + (vibrancy - 1.0) * (1.0 - 0.55 * np.clip(chroma / 72.0, 0.0, 1.0)) * luma_mask
        a_out = np.clip(a_chan * gain + 128.0, 52.0, 204.0)
        b_out = np.clip(b_chan * gain + 128.0, 52.0, 204.0)
        out = cv2.cvtColor(np.stack([l_chan, a_out, b_out], axis=-1).astype(np.uint8), cv2.COLOR_LAB2BGR)

    return out, next_ema


def _is_cudnn_error(exc):
    msg = str(exc).lower()
    return (
        "cudnn64_9.dll" in msg
        or "requirecudnnHandle".lower() in msg
        or ("cudnn" in msg and ("loadlibrary" in msg or "unavailable" in msg or "disabled" in msg))
    )


def _register_cudnn_dll_dirs():
    """Register known cuDNN 9.29 / CUDA bin folders on Windows so cudnn64_9.dll can load if installed."""
    if os.name != "nt":
        return
    candidates = []
    for env_key in (
        "CUDNN_PATH",
        "CUDNN_DIR",
        "CUDA_PATH",
        "CUDA_PATH_V12_6",
        "CUDA_PATH_V12_8",
        "CUDA_PATH_V13_0",
        "CUDA_PATH_V13_2",
        "CUDA_PATH_V13_4",
        "CUDNN_9_29_PATH",
    ):
        val = os.environ.get(env_key, "").strip()
        if val:
            p = Path(val)
            candidates.extend([p / "bin", p / "bin" / "x64", p / "lib" / "x64", p])
    for base in (
        Path(sys.prefix),
        Path.home() / "AppData" / "Roaming" / "Python",
        Path("C:/Program Files/NVIDIA/CUDNN/v9.29"),
        Path("C:/Program Files/NVIDIA/CUDNN"),
    ):
        if base.is_dir():
            for dll in base.rglob("cudnn64_9.dll"):
                candidates.append(dll.parent)
    seen = set()
    for folder in candidates:
        try:
            key = str(folder.resolve())
        except OSError:
            key = str(folder)
        if key not in seen and folder.is_dir():
            seen.add(key)
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(key)
                except OSError:
                    pass
            os.environ["PATH"] = key + os.pathsep + os.environ.get("PATH", "")


def _can_load_cudnn9():
    """Check whether cudnn64_9.dll loads cleanly without raising OSError."""
    if os.name != "nt":
        return True
    _register_cudnn_dll_dirs()
    try:
        ctypes.WinDLL("cudnn64_9.dll")
        return True
    except OSError:
        return False


def _is_fp16_onnx_model(model_path):
    """Detect whether an ONNX model uses float16 tensors/weights."""
    if not model_path:
        return False
    name_l = Path(model_path).name.lower()
    if "fp16" in name_l or "half" in name_l:
        return True
    try:
        import onnx
        m = onnx.load(str(model_path), load_external_data=False)
        for vi in list(m.graph.input) + list(m.graph.initializer):
            t_str = str(
                vi.type.tensor_type.elem_type
                if vi.HasField("type")
                else getattr(vi, "data_type", "")
            ).lower()
            if "10" in t_str or "float16" in t_str:
                return True
    except Exception:
        pass
    return False


def _build_ort_session_options(ort_module, model_path=None, providers=None):
    """Configure SessionOptions to silence FP16 constant-folding CPU kernel warnings
    and keep graph optimization compatible with GPU/FP16 ONNX models.
    """
    so = ort_module.SessionOptions()
    # 0=Verbose, 1=Info, 2=Warning, 3=Error, 4=Fatal
    so.log_severity_level = 3
    try:
        so.log_verbosity_level = 0
    except AttributeError:
        pass

    active_provs = providers or []
    is_gpu_target = any(
        p in ("CUDAExecutionProvider", "DmlExecutionProvider", "TensorrtExecutionProvider")
        for p in active_provs
    )
    is_fp16_model = _is_fp16_onnx_model(model_path)

    if is_gpu_target and is_fp16_model:
        # Disable extended constant folding on CPU for FP16 MatMul/ReduceL2 nodes
        so.graph_optimization_level = ort_module.GraphOptimizationLevel.ORT_ENABLE_BASIC
    else:
        so.graph_optimization_level = ort_module.GraphOptimizationLevel.ORT_ENABLE_ALL
    return so


def _create_onnx_session(model_path, providers=None):
    """Instantiate an ONNX Runtime session and fall back gracefully if cudnn64_9.dll is missing."""
    import onnxruntime as ort

    os.environ.setdefault("ORT_LOGGING_LEVEL", "3")
    try:
        ort.set_default_logger_severity(3)
    except AttributeError:
        pass

    available = ort.get_available_providers()
    if providers:
        candidates = [p for p in providers if p in available] or list(available)
    else:
        candidates = []
        if "CUDAExecutionProvider" in available and _can_load_cudnn9():
            candidates.append("CUDAExecutionProvider")
        if "DmlExecutionProvider" in available:
            candidates.append("DmlExecutionProvider")
        if "CPUExecutionProvider" in available:
            candidates.append("CPUExecutionProvider")
        if not candidates:
            candidates = list(available)

    pool = list(candidates)
    while pool:
        try:
            sess_opts = _build_ort_session_options(ort, model_path=model_path, providers=pool)
            sess = ort.InferenceSession(str(model_path), sess_options=sess_opts, providers=pool)
            if "CUDAExecutionProvider" in sess.get_providers() and os.name == "nt":
                inp = sess.get_inputs()[0]
                out = sess.get_outputs()[0]
                shape = [d if isinstance(d, int) and d > 0 else 64 for d in (inp.shape or [1, 3, 64, 64])]
                if len(shape) == 4:
                    dtype = np.float16 if "float16" in str(inp.type or "").lower() else np.float32
                    probe = np.zeros(shape, dtype=dtype)
                    sess.run([out.name], {inp.name: probe})
            return sess
        except Exception as exc:
            if _is_cudnn_error(exc) and "CUDAExecutionProvider" in pool:
                pool = [p for p in pool if p != "CUDAExecutionProvider"]
                if not pool:
                    pool = [p for p in available if p != "CUDAExecutionProvider"] or ["CPUExecutionProvider"]
                continue
            raise


class DeOldifyOnnxColorizer:
    """Video/image colorizer using ONNX Runtime with instant-high/deoldify-onnx models
    and realistic reference-picture color grading.
    """

    def __init__(self, model_path=None, preset="video_fp16", render_factor=21,
                 vibrancy=1.22, contrast=1.04, reference_paths=None, ref_strength=0.65,
                 temporal_smooth=0.25, providers=None):
        self.model_path = resolve_onnx_model_path(model_path=model_path, preset=preset)
        self.render_factor = max(8, int(render_factor))
        self.vibrancy = float(vibrancy)
        self.contrast = float(contrast)
        self.ref_strength = float(ref_strength)
        self.temporal_smooth = float(temporal_smooth)
        self.ref_profile = compute_reference_palette_profile(reference_paths)
        self._ema_state = None

        self.session = _create_onnx_session(self.model_path, providers=providers)
        self.active_providers = self.session.get_providers()
        input_meta = self.session.get_inputs()[0]
        output_meta = self.session.get_outputs()[0]
        self.input_name = input_meta.name
        self.output_name = output_meta.name

        input_type = str(input_meta.type or "").lower()
        self.input_dtype = np.float16 if "float16" in input_type else np.float32

    def reset_temporal_state(self):
        self._ema_state = None

    def _compute_resized_dims(self, orig_w, orig_h):
        """Compute resize dimensions using render_factor while keeping multiples of 32."""
        scale = (self.render_factor * 16.0) / float(max(orig_w, orig_h, 1))
        w = max(64, int(round(orig_w * scale / 32.0)) * 32)
        h = max(64, int(round(orig_h * scale / 32.0)) * 32)
        return w, h

    def colorize_frame(self, bgr_frame):
        """Colorize a single BGR frame using DeOldify ONNX + realistic reference-picture guidance."""
        orig_h, orig_w = bgr_frame.shape[:2]
        in_w, in_h = self._compute_resized_dims(orig_w, orig_h)

        gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
        gray_3ch = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        resized_gray = cv2.resize(gray_3ch, (in_w, in_h), interpolation=cv2.INTER_AREA)
        rgb_in = cv2.cvtColor(resized_gray, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        nchw = np.transpose(rgb_in, (2, 0, 1))[np.newaxis, ...].astype(self.input_dtype)

        try:
            pred = self.session.run([self.output_name], {self.input_name: nchw})[0]
        except Exception as exc:
            if _is_cudnn_error(exc):
                import onnxruntime as ort
                fallback_providers = [
                    p for p in ("DmlExecutionProvider", "CPUExecutionProvider")
                    if p in ort.get_available_providers()
                ] or ["CPUExecutionProvider"]
                fb_opts = _build_ort_session_options(ort, model_path=self.model_path, providers=fallback_providers)
                self.session = ort.InferenceSession(str(self.model_path), sess_options=fb_opts, providers=fallback_providers)
                self.active_providers = self.session.get_providers()
                pred = self.session.run([self.output_name], {self.input_name: nchw})[0]
            else:
                raise

        pred_rgb = np.squeeze(pred, axis=0).astype(np.float32)
        if pred_rgb.ndim == 3 and pred_rgb.shape[0] in (1, 3):
            pred_rgb = np.transpose(pred_rgb, (1, 2, 0))

        if pred_rgb.min() < -0.05:
            pred_rgb = (pred_rgb + 1.0) * 0.5
        pred_rgb = np.clip(pred_rgb, 0.0, 1.0)

        pred_bgr_small = cv2.cvtColor((pred_rgb * 255.0).round().astype(np.uint8), cv2.COLOR_RGB2BGR)
        pred_ab_small = cv2.cvtColor(pred_bgr_small, cv2.COLOR_BGR2LAB)[:, :, 1:3]
        orig_l = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2LAB)[:, :, 0:1]
        resized_ab = cv2.resize(pred_ab_small, (orig_w, orig_h), interpolation=cv2.INTER_CUBIC)
        if resized_ab.ndim == 2:
            resized_ab = resized_ab[:, :, np.newaxis]

        merged_lab = np.concatenate([orig_l, resized_ab], axis=-1).astype(np.uint8)
        out_bgr = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2BGR)
        graded, self._ema_state = apply_post_color_adjustments(
            out_bgr,
            vibrancy=self.vibrancy,
            contrast=self.contrast,
            ref_profile=self.ref_profile,
            ref_strength=self.ref_strength,
            prev_ema_state=self._ema_state,
            temporal_smooth=self.temporal_smooth,
        )
        return graded


def _ffmpeg_timeout(frames, fps, minimum=120.0, maximum=1800.0):
    try:
        duration = float(frames) / float(fps) if fps else 0.0
    except (TypeError, ValueError, ZeroDivisionError):
        duration = 0.0
    if not math.isfinite(duration) or duration <= 0:
        duration = 30.0
    return max(minimum, min(maximum, duration * 8.0 + 60.0))


def _has_audio_stream(ffmpeg, path):
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return True
    try:
        res = subprocess.run(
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
        return res.returncode != 0 or bool(res.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return True


def _restore_audio(ffmpeg, video_path, source, destination, frames=0, fps=25.0):
    timeout = _ffmpeg_timeout(frames, fps)
    attempts = (
        ["-c:v", "copy", "-c:a", "aac"],
        ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac"],
    )
    for codec_args in attempts:
        try:
            if os.path.exists(destination):
                os.remove(destination)
        except OSError:
            pass
        cmd = [
            ffmpeg, "-hide_banner", "-nostdin", "-y",
            "-i", video_path,
            "-i", source,
            "-map", "0:v:0",
            "-map", "1:a:0?",
            *codec_args,
            "-shortest",
            destination,
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
            )
            if proc.returncode == 0 and os.path.isfile(destination) and os.path.getsize(destination) > 0:
                return True, ""
        except (OSError, subprocess.SubprocessError):
            continue
    return False, "FFmpeg audio muxing failed; kept silent colorized video."


def colorize_image_file(source, destination, model_path=None, preset="video_fp16",
                        render_factor=21, vibrancy=None, contrast=1.04,
                        reference_paths=None, ref_strength=None, auto_params=True,
                        providers=None):
    """Colorize a single B&W image with DeOldify ONNX + realistic reference pictures."""
    resolved_refs = collect_reference_images(reference_paths)
    ref_profile = compute_reference_palette_profile(resolved_refs)
    if auto_params or vibrancy is None or ref_strength is None:
        eff_vib, eff_ref = estimate_auto_color_params(
            ref_profile,
            default_vibrancy=1.22 if vibrancy is None else float(vibrancy),
            default_ref_strength=0.65 if ref_strength is None else float(ref_strength),
        )
        if not auto_params and vibrancy is not None:
            eff_vib = float(vibrancy)
        if not auto_params and ref_strength is not None:
            eff_ref = float(ref_strength)
    else:
        eff_vib = float(vibrancy)
        eff_ref = float(ref_strength)

    img = cv2.imread(str(source), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Could not read image: {source}")

    colorizer = DeOldifyOnnxColorizer(
        model_path=model_path,
        preset=preset,
        render_factor=render_factor,
        vibrancy=eff_vib,
        contrast=contrast,
        reference_paths=resolved_refs,
        ref_strength=eff_ref,
        temporal_smooth=0.0,
        providers=providers,
    )
    out = colorizer.colorize_frame(img)
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(destination), out)
    return {
        "status": "done",
        "output_path": str(destination),
        "providers": colorizer.active_providers,
        "references_used": len(resolved_refs),
        "vibrancy": eff_vib,
        "ref_strength": eff_ref,
    }


def colorize_video_file(source, destination, model_path=None, preset="video_fp16",
                        render_factor=21, vibrancy=None, contrast=1.04,
                        reference_paths=None, ref_strength=None, auto_params=True,
                        include_audio=True, providers=None, on_status=None,
                        on_progress=None, cancel_event=None):
    """Colorize a B&W movie using DeOldify ONNX + realistic reference pictures, then mux audio via FFmpeg."""
    emit_status = on_status or (lambda _msg: None)
    emit_progress = on_progress or (lambda _pct: None)

    resolved_refs = collect_reference_images(reference_paths)
    ref_profile = compute_reference_palette_profile(resolved_refs)
    if auto_params or vibrancy is None or ref_strength is None:
        eff_vib, eff_ref = estimate_auto_color_params(
            ref_profile,
            default_vibrancy=1.22 if vibrancy is None else float(vibrancy),
            default_ref_strength=0.65 if ref_strength is None else float(ref_strength),
        )
        if not auto_params and vibrancy is not None:
            eff_vib = float(vibrancy)
        if not auto_params and ref_strength is not None:
            eff_ref = float(ref_strength)
    else:
        eff_vib = float(vibrancy)
        eff_ref = float(ref_strength)

    ref_msg = (
        f" with {len(resolved_refs)} realistic reference picture(s) (match={eff_ref:.2f}, vibrancy={eff_vib:.2f}x)"
        if resolved_refs
        else f" (vibrancy={eff_vib:.2f}x)"
    )
    emit_status(f"Loading DeOldify ONNX model (render_factor={render_factor}){ref_msg}...")

    colorizer = DeOldifyOnnxColorizer(
        model_path=model_path,
        preset=preset,
        render_factor=render_factor,
        vibrancy=eff_vib,
        contrast=contrast,
        reference_paths=resolved_refs,
        ref_strength=eff_ref,
        temporal_smooth=0.25 if resolved_refs else 0.0,
        providers=providers,
    )
    emit_status(f"Active ONNX Runtime providers: {', '.join(colorizer.active_providers)}")

    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {source}")

    temp_path = None
    writer = None
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or not math.isfinite(fps) or fps <= 0:
            fps = 25.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames < 0:
            total_frames = 0

        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        temp_path = str(destination) + ".noaudio.tmp.mp4"
        writer = cv2.VideoWriter(temp_path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
        if not writer.isOpened():
            raise RuntimeError("Could not initialize OpenCV VideoWriter.")

        processed = 0
        emit_status("Colorizing movie frames...")
        while True:
            if cancel_event is not None and cancel_event.is_set():
                return {"status": "cancelled", "output_path": str(destination)}
            ok, frame = cap.read()
            if not ok:
                break
            writer.write(colorizer.colorize_frame(frame))
            processed += 1
            if total_frames > 0:
                emit_progress(min(100.0, processed * 100.0 / total_frames))
            if processed % 25 == 0:
                emit_status(f"Colorized {processed} frame(s)...")

        if processed == 0:
            raise RuntimeError("Input video contained no readable frames.")

        writer.release()
        writer = None
        cap.release()
        cap = None

        audio_restored = False
        audio_note = ""
        ffmpeg = shutil.which("ffmpeg")
        if include_audio and ffmpeg and _has_audio_stream(ffmpeg, str(source)):
            emit_status("Muxing original audio with FFmpeg...")
            audio_restored, audio_note = _restore_audio(
                ffmpeg, temp_path, str(source), str(destination), frames=processed, fps=fps
            )
            if audio_restored and os.path.exists(temp_path):
                os.remove(temp_path)
                temp_path = None
        elif not ffmpeg and include_audio:
            audio_note = "FFmpeg not found on PATH; audio was not restored."

        if temp_path and os.path.exists(temp_path):
            shutil.move(temp_path, str(destination))
            temp_path = None

        emit_progress(100.0)
        return {
            "status": "done",
            "output_path": str(destination),
            "frames": processed,
            "fps": fps,
            "providers": colorizer.active_providers,
            "vibrancy": eff_vib,
            "ref_strength": eff_ref,
            "references_used": len(resolved_refs),
            "audio_restored": audio_restored,
            "audio_note": audio_note,
        }
    finally:
        if writer is not None:
            writer.release()
        if cap is not None:
            cap.release()
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def launch_gui():
    """Tkinter desktop GUI for DeOldify ONNX + Reference-Picture Movie Colorization."""
    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("760x500")
    root.minsize(680, 450)

    src_var = tk.StringVar()
    dst_var = tk.StringVar()
    model_var = tk.StringVar()
    preset_var = tk.StringVar(value="video_fp16")
    rf_var = tk.StringVar(value="21")
    auto_var = tk.BooleanVar(value=True)
    ref_strength_var = tk.DoubleVar(value=0.65)
    vibrancy_var = tk.DoubleVar(value=1.22)
    status_var = tk.StringVar(value="Ready. Select a B&W movie and realistic color reference pictures.")
    progress_var = tk.DoubleVar(value=0.0)
    cancel_evt = threading.Event()
    ref_files = []

    def refresh_ref_summary():
        count = len(ref_files)
        if count == 0:
            ref_summary_var.set("No reference pictures selected (DeOldify ONNX automatic palette)")
        else:
            names = ", ".join(Path(p).name for p in ref_files[:3])
            extra = f" (+{count - 3} more)" if count > 3 else ""
            ref_summary_var.set(f"{count} realistic reference picture(s): {names}{extra}")
            profile = compute_reference_palette_profile(ref_files)
            if profile is not None and auto_var.get():
                vib, rstr = estimate_auto_color_params(profile)
                vibrancy_var.set(vib)
                ref_strength_var.set(rstr)

    def browse_src():
        path = filedialog.askopenfilename(
            title="Select B&W Movie or Image",
            filetypes=[
                ("Media files", "*.mp4 *.avi *.mov *.mkv *.wmv *.png *.jpg *.jpeg *.webp"),
                ("All files", "*.*"),
            ],
        )
        if path:
            src_var.set(path)
            p = Path(path)
            out_ext = p.suffix if p.suffix.lower() in SUPPORTED_REF_EXTENSIONS else ".mp4"
            dst_var.set(str(p.with_name(f"{p.stem}_colorized{out_ext}")))

    def browse_dst():
        path = filedialog.asksaveasfilename(
            title="Save Colorized Output",
            defaultextension=".mp4",
            filetypes=[("MP4 Video", "*.mp4"), ("PNG Image", "*.png"), ("JPEG Image", "*.jpg")],
        )
        if path:
            dst_var.set(path)

    def browse_model():
        path = filedialog.askopenfilename(
            title="Select DeOldify ONNX Model",
            filetypes=[("ONNX Model", "*.onnx"), ("All files", "*.*")],
        )
        if path:
            model_var.set(path)

    def add_ref_pictures():
        paths = filedialog.askopenfilenames(
            title="Select Color Reference Pictures (PNG / JPG / WEBP)",
            filetypes=[
                ("Reference Pictures", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("All files", "*.*"),
            ],
        )
        if paths:
            for item in collect_reference_images(paths):
                if item not in ref_files:
                    ref_files.append(item)
                    ref_listbox.insert(tk.END, item)
            refresh_ref_summary()

    def add_ref_folder():
        folder = filedialog.askdirectory(title="Select Folder Containing Reference Pictures")
        if folder:
            for item in collect_reference_images(folder):
                if item not in ref_files:
                    ref_files.append(item)
                    ref_listbox.insert(tk.END, item)
            refresh_ref_summary()

    def clear_ref_pictures():
        ref_files.clear()
        ref_listbox.delete(0, tk.END)
        refresh_ref_summary()

    def start_job():
        if not src_var.get() or not dst_var.get():
            messagebox.showwarning(APP_NAME, "Please choose both input and output paths.")
            return
        cancel_evt.clear()
        progress_var.set(0.0)
        status_var.set("Starting colorization...")
        refs_snapshot = list(ref_files)

        def worker():
            try:
                rf = max(8, int(rf_var.get() or "21"))
                ext = Path(src_var.get()).suffix.lower()
                if ext in SUPPORTED_REF_EXTENSIONS:
                    res = colorize_image_file(
                        src_var.get(),
                        dst_var.get(),
                        model_path=model_var.get() or None,
                        preset=preset_var.get(),
                        render_factor=rf,
                        vibrancy=vibrancy_var.get(),
                        reference_paths=refs_snapshot,
                        ref_strength=ref_strength_var.get(),
                        auto_params=auto_var.get(),
                    )
                    root.after(0, progress_var.set, 100.0)
                else:
                    res = colorize_video_file(
                        src_var.get(),
                        dst_var.get(),
                        model_path=model_var.get() or None,
                        preset=preset_var.get(),
                        render_factor=rf,
                        vibrancy=vibrancy_var.get(),
                        reference_paths=refs_snapshot,
                        ref_strength=ref_strength_var.get(),
                        auto_params=auto_var.get(),
                        on_status=lambda m: root.after(0, status_var.set, m),
                        on_progress=lambda p: root.after(0, progress_var.set, p),
                        cancel_event=cancel_evt,
                    )
                if res.get("status") == "cancelled":
                    root.after(0, status_var.set, "Cancelled.")
                else:
                    ref_used = res.get("references_used", 0)
                    root.after(
                        0,
                        status_var.set,
                        f"Done: {dst_var.get()} (refs used: {ref_used})",
                    )
            except Exception as exc:
                root.after(0, status_var.set, f"Error: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    pad = {"padx": 10, "pady": 5}
    root.columnconfigure(1, weight=1)

    ttk.Label(root, text="Input B&W Movie / Image:").grid(row=0, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=src_var).grid(row=0, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Browse", command=browse_src).grid(row=0, column=2, **pad)

    ttk.Label(root, text="Output Path:").grid(row=1, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=dst_var).grid(row=1, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Save As", command=browse_dst).grid(row=1, column=2, **pad)

    ttk.Label(root, text="ONNX Model (.onnx):").grid(row=2, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=model_var).grid(row=2, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Select", command=browse_model).grid(row=2, column=2, **pad)

    opts_frame = ttk.Frame(root)
    opts_frame.grid(row=3, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Label(opts_frame, text="Preset:").pack(side="left")
    ttk.Combobox(
        opts_frame,
        textvariable=preset_var,
        values=tuple(MODEL_PRESETS.keys()),
        state="readonly",
        width=15,
    ).pack(side="left", padx=(4, 12))
    ttk.Label(opts_frame, text="Render Factor:").pack(side="left")
    ttk.Entry(opts_frame, textvariable=rf_var, width=6).pack(side="left", padx=(4, 12))
    ttk.Checkbutton(opts_frame, text="Auto Reference Calibration", variable=auto_var).pack(side="left")

    ref_frame = ttk.LabelFrame(root, text="Realistic Color Reference Pictures (PNG / JPG / WEBP)")
    ref_frame.grid(row=4, column=0, columnspan=3, sticky="nsew", padx=10, pady=6)
    ref_frame.columnconfigure(0, weight=1)
    ref_frame.rowconfigure(1, weight=1)
    root.rowconfigure(4, weight=1)

    ref_summary_var = tk.StringVar()
    ttk.Label(ref_frame, textvariable=ref_summary_var).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 2))
    ref_listbox = tk.Listbox(ref_frame, height=5)
    ref_listbox.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=4)

    ref_btns = ttk.Frame(ref_frame)
    ref_btns.grid(row=1, column=1, sticky="ns", padx=(4, 8), pady=4)
    ttk.Button(ref_btns, text="Add Pictures…", command=add_ref_pictures).pack(fill="x", pady=2)
    ttk.Button(ref_btns, text="Add Folder…", command=add_ref_folder).pack(fill="x", pady=2)
    ttk.Button(ref_btns, text="Clear All", command=clear_ref_pictures).pack(fill="x", pady=2)

    sliders = ttk.Frame(ref_frame)
    sliders.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(2, 6))
    ttk.Label(sliders, text="Reference Match:").pack(side="left")
    ttk.Scale(sliders, from_=0.0, to=1.0, variable=ref_strength_var, length=150).pack(side="left", padx=(4, 14))
    ttk.Label(sliders, text="Vibrancy:").pack(side="left")
    ttk.Scale(sliders, from_=0.8, to=1.7, variable=vibrancy_var, length=150).pack(side="left", padx=(4, 0))

    refresh_ref_summary()

    ctrl = ttk.Frame(root)
    ctrl.grid(row=5, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Button(ctrl, text="Colorize Movie / Image", command=start_job).pack(side="left")
    ttk.Button(ctrl, text="Cancel", command=cancel_evt.set).pack(side="left", padx=(8, 12))
    ttk.Progressbar(ctrl, variable=progress_var, maximum=100.0).pack(side="left", fill="x", expand=True)

    ttk.Label(root, textvariable=status_var, wraplength=730).grid(row=6, column=0, columnspan=3, sticky="w", **pad)

    root.mainloop()


def build_cli_parser():
    parser = argparse.ArgumentParser(
        prog="magic-video-colorizer-onnx",
        description=f"{APP_NAME} — {APP_CREDIT}",
    )
    sub = parser.add_subparsers(dest="command")

    p_gui = sub.add_parser("gui", help="Launch the desktop GUI.")
    p_gui.set_defaults(func=lambda _args: (launch_gui(), 0)[1])

    p_doc = sub.add_parser("doctor", help="Check ONNX Runtime, providers, model cache, and FFmpeg.")
    p_doc.set_defaults(func=cmd_doctor)

    p_img = sub.add_parser("image", help="Colorize a single B&W image from realistic reference pictures.")
    p_img.add_argument("input", help="Input B&W image path.")
    p_img.add_argument("-o", "--output", help="Output image path.")
    p_img.add_argument("--model", default="", help="Path to .onnx model.")
    p_img.add_argument("--preset", choices=tuple(MODEL_PRESETS.keys()), default="video_fp16")
    p_img.add_argument("--render-factor", type=int, default=21)
    p_img.add_argument("-r", "--ref", action="append", default=[], help="Reference picture path(s) or folder.")
    p_img.add_argument("--vibrancy", type=float, default=None)
    p_img.add_argument("--ref-strength", type=float, default=None)
    p_img.add_argument("--contrast", type=float, default=1.04)
    p_img.add_argument("--no-auto-params", action="store_true")
    p_img.set_defaults(func=cmd_image)

    p_vid = sub.add_parser("video", help="Colorize a B&W movie file from realistic reference pictures.")
    p_vid.add_argument("input", help="Input B&W movie path.")
    p_vid.add_argument("-o", "--output", help="Output MP4 path.")
    p_vid.add_argument("--model", default="", help="Path to .onnx model.")
    p_vid.add_argument("--preset", choices=tuple(MODEL_PRESETS.keys()), default="video_fp16")
    p_vid.add_argument("--render-factor", type=int, default=21)
    p_vid.add_argument("--no-audio", action="store_true", help="Do not mux audio track.")
    p_vid.add_argument("-r", "--ref", action="append", default=[], help="Reference picture path(s) or folder.")
    p_vid.add_argument("--vibrancy", type=float, default=None)
    p_vid.add_argument("--ref-strength", type=float, default=None)
    p_vid.add_argument("--contrast", type=float, default=1.04)
    p_vid.add_argument("--no-auto-params", action="store_true")
    p_vid.add_argument("--overwrite", action="store_true")
    p_vid.set_defaults(func=cmd_video)

    p_fp16 = sub.add_parser("to-fp16", help="Convert an ONNX model to FP16.")
    p_fp16.add_argument("input_onnx", help="Source FP32 .onnx model path.")
    p_fp16.add_argument("-o", "--output", help="Output FP16 .onnx path.")
    p_fp16.set_defaults(func=cmd_to_fp16)

    return parser


def cmd_doctor(_args):
    try:
        import onnxruntime as ort
        providers = ort.get_available_providers()
        ort_ver = ort.__version__
    except Exception as exc:
        providers = []
        ort_ver = f"unavailable ({exc})"

    repo = find_deoldify_onnx_repo()
    ffmpeg = shutil.which("ffmpeg")
    print(f"{APP_NAME} - Diagnostics")
    print("=" * 56)
    print(f"Python           : {sys.version.split()[0]}")
    print(f"ONNX Runtime     : {ort_ver}")
    print(f"ORT Providers    : {providers if providers else 'none'}")
    print(f"deoldify-onnx    : {repo if repo else DEOLDIFY_ONNX_REPO_URL}")
    print(f"Model Folder     : {MODEL_DIR}")
    print(f"Model Drive Link : {DEOLDIFY_DRIVE_FOLDER_URL}")
    print(f"Reference Formats: {', '.join(SUPPORTED_REF_EXTENSIONS)}")
    print(f"FFmpeg           : {ffmpeg if ffmpeg else 'not found (required for video audio mux)'}")
    return 0


def cmd_image(args):
    src = Path(args.input).expanduser().resolve()
    if not src.is_file():
        print(f"ERROR: Image not found: {src}", file=sys.stderr)
        return 2
    dst = Path(args.output).expanduser().resolve() if args.output else src.with_name(f"{src.stem}_colorized{src.suffix}")
    res = colorize_image_file(
        str(src),
        str(dst),
        model_path=args.model or None,
        preset=args.preset,
        render_factor=args.render_factor,
        vibrancy=args.vibrancy,
        contrast=args.contrast,
        reference_paths=args.ref,
        ref_strength=args.ref_strength,
        auto_params=not args.no_auto_params,
    )
    print(
        f"Saved: {res['output_path']} "
        f"(refs: {res['references_used']}, providers: {res['providers']})"
    )
    return 0


def cmd_video(args):
    src = Path(args.input).expanduser().resolve()
    if not src.is_file():
        print(f"ERROR: Video not found: {src}", file=sys.stderr)
        return 2
    dst = Path(args.output).expanduser().resolve() if args.output else src.with_name(f"{src.stem}_colorized.mp4")
    if dst.exists() and not args.overwrite:
        print(f"ERROR: Output already exists: {dst} (use --overwrite)", file=sys.stderr)
        return 2

    last_pct = [-1]

    def on_prog(pct):
        w = int(pct)
        if w != last_pct[0]:
            last_pct[0] = w
            print(f"\r[progress] {pct:5.1f}%", end="", flush=True)
            if w >= 100:
                print()

    res = colorize_video_file(
        str(src),
        str(dst),
        model_path=args.model or None,
        preset=args.preset,
        render_factor=args.render_factor,
        vibrancy=args.vibrancy,
        contrast=args.contrast,
        reference_paths=args.ref,
        ref_strength=args.ref_strength,
        auto_params=not args.no_auto_params,
        include_audio=not args.no_audio,
        on_status=lambda m: print(f"\n[status] {m}"),
        on_progress=on_prog,
    )
    if res.get("status") != "done":
        print(f"Ended with status: {res.get('status')}", file=sys.stderr)
        return 1
    print(
        f"\nSaved: {res['output_path']} "
        f"({res['frames']} frames @ {res['fps']:.2f} fps, refs used: {res['references_used']})"
    )
    return 0


def cmd_to_fp16(args):
    out = convert_onnx_to_fp16(args.input_onnx, args.output)
    print(f"Converted FP16 ONNX saved to: {out}")
    return 0


def main(argv=None):
    parser = build_cli_parser()
    if argv is None and len(sys.argv) == 1:
        launch_gui()
        return 0
    args = parser.parse_args(argv)
    if not args.command:
        launch_gui()
        return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
