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
APP_CREDIT = "Basierend auf instant-high/deoldify-onnx & ONNX Runtime"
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
        description="FP16-ONNX-Modell von instant-high/deoldify-onnx für schnelle GPU/CPU-Berechnung",
    ),
    "video_fp32": OnnxModelPreset(
        key="video_fp32",
        label="DeOldify Video ONNX (FP32)",
        default_filename="deoldify_video.onnx",
        render_factor=21,
        fp16_default=False,
        description="FP32-ONNX-Modell mit voller Genauigkeit von instant-high/deoldify-onnx",
    ),
    "artistic_fp16": OnnxModelPreset(
        key="artistic_fp16",
        label="DeOldify Artistic ONNX (FP16)",
        default_filename="deoldify_artistic_fp16.onnx",
        render_factor=24,
        fp16_default=True,
        description="ONNX-Variante mit reicher Farbpalette (FP16)",
    ),
    "artistic_fp32": OnnxModelPreset(
        key="artistic_fp32",
        label="DeOldify Artistic ONNX (FP32)",
        default_filename="deoldify_artistic.onnx",
        render_factor=24,
        fp16_default=False,
        description="ONNX-Variante mit reicher Farbpalette (FP32)",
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
        raise FileNotFoundError(f"ONNX-Modelldatei nicht gefunden: {p}")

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
        f"Kein .onnx-Modell für Voreinstellung '{preset}' ({spec.default_filename}) gefunden.\n"
        f"Lade die Modelle von instant-high/deoldify-onnx ({DEOLDIFY_DRIVE_FOLDER_URL}) herunter "
        f"und lege die .onnx-Datei ab in:\n  {MODEL_DIR}\noder übergib --model /pfad/zum/modell.onnx."
    )


def convert_onnx_to_fp16(source_onnx, output_onnx=None):
    """Convert an FP32 ONNX model to FP16 using onnx + onnxconverter_common."""
    src = Path(source_onnx).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Quell-ONNX-Modell nicht gefunden: {src}")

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



EXPLICIT_24BIT_ANCHOR_COLORS_BGR = {
    "navy_222F40": (64, 47, 34),      # #222F40 (RGB 34, 47, 64 -> BGR 64, 47, 34)
    "amber_D97A07": (7, 122, 217),    # #D97A07 (RGB 217, 122, 7 -> BGR 7, 122, 217)
    "ochre_A65B1B": (27, 91, 166),    # #A65B1B (RGB 166, 91, 27 -> BGR 27, 91, 166)
    "taupe_A68C76": (118, 140, 166),  # #A68C76 (RGB 166, 140, 118 -> BGR 118, 140, 166)
    "umber_732C03": (3, 44, 115),     # #732C03 (RGB 115, 44, 3 -> BGR 3, 44, 115)
    "blau": (220, 90, 20),
    "dunkelblau": (110, 28, 12),
    "gelb": (25, 225, 245),
    "schwarz": (12, 12, 14),
    "rot": (35, 32, 225),
    "gruen": (45, 195, 40),
    "hellgruen": (125, 235, 120),
    "lila": (205, 45, 155),
    "cyan": (235, 215, 20),
    "hellbraun": (110, 165, 205),
    "dunkelbraun": (25, 52, 85),
    "orange": (22, 130, 245),
}


def build_explicit_five_color_lab_bank(anchor_weight=0.22):
    """Build CIELAB samples & luminance-conditioned LUT entries for Blau, Dunkelblau,
    Gelb, Schwarz, Rot, Grün, Hellgrün, Lila, Cyan, Hellbraun, Dunkelbraun, and Orange in full 24-bit color space.
    """
    bgr_arr = np.array(
        list(EXPLICIT_24BIT_ANCHOR_COLORS_BGR.values()),
        dtype=np.uint8,
    ).reshape(-1, 1, 3)
    lab_arr = cv2.cvtColor(bgr_arr, cv2.COLOR_BGR2LAB).astype(np.float32).reshape(-1, 3)
    l_vals = lab_arr[:, 0]
    ab_vals = lab_arr[:, 1:3]

    # Expand across L=0..255 with soft Gaussian proximity around each anchor's L value
    levels = np.arange(256, dtype=np.float32)[:, np.newaxis]
    diffs_l = (levels - l_vals[np.newaxis, :]) / 48.0
    weights = np.exp(-0.5 * (diffs_l ** 2))
    weights = np.maximum(weights, 0.05)
    weights /= np.sum(weights, axis=1, keepdims=True)
    bank_ab = np.tensordot(weights, ab_vals, axes=([1], [0])).astype(np.float32)
    return l_vals, ab_vals, bank_ab, float(np.clip(anchor_weight, 0.0, 1.0))


def _extract_dominant_lab_clusters(ab_samples, k=8):
    """Extract dominant realistic CIELAB chroma centers sorted by frequency."""
    if ab_samples is None or len(ab_samples) == 0:
        return np.array([[128.0, 128.0]], dtype=np.float32)
    samples = np.asarray(ab_samples, dtype=np.float32)
    if len(samples) > 65536:
        step = max(1, len(samples) // 65536)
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


def compute_reference_palette_profile(reference_paths, bank_size=256):
    """Build a full-featured CIELAB color profile, luminance-conditioned LUT,
    5-band luminance statistics, dominant reference palette, and small guide images
    directly from the reference picture(s) so reference pictures guide colorization
    both globally (tone/palette) and locally (luminance/region matching).
    """
    valid_paths = collect_reference_images(reference_paths)
    if not valid_paths:
        return None

    all_l = []
    all_ab = []
    all_chroma = []
    per_image_profiles = []
    patch_entries = []
    guide_frames_lab = []

    for p in valid_paths:
        img = cv2.imread(p, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            continue
        img_24bit = np.ascontiguousarray(img, dtype=np.uint8)
        lab = cv2.cvtColor(img_24bit, cv2.COLOR_BGR2LAB).astype(np.float32)
        l_all = lab[:, :, 0].reshape(-1)
        ab_all = lab[:, :, 1:3].reshape(-1, 2)
        a_c_all = ab_all[:, 0] - 128.0
        b_c_all = ab_all[:, 1] - 128.0
        ch_all = np.sqrt(a_c_all ** 2 + b_c_all ** 2)

        white_bg_mask = (l_all > 244.0) & (ch_all < 5.0)
        white_ratio = float(np.mean(white_bg_mask))
        if white_ratio > 0.28:
            valid_mask = (~white_bg_mask) & (l_all > 12.0) & ((ch_all > 4.0) | (l_all < 220.0))
            if np.count_nonzero(valid_mask) >= 64:
                l_flat = l_all[valid_mask]
                ab_flat = ab_all[valid_mask]
                chroma_flat = ch_all[valid_mask]
            else:
                l_flat = l_all
                ab_flat = ab_all
                chroma_flat = ch_all
        else:
            l_flat = l_all
            ab_flat = ab_all
            chroma_flat = ch_all

        all_l.append(l_flat)
        all_ab.append(ab_flat)
        all_chroma.append(chroma_flat)

        max_lut_samples = 65536
        if len(l_flat) > max_lut_samples:
            step_24 = max(1, len(l_flat) // max_lut_samples)
            full_l = l_flat[::step_24]
            full_ab = ab_flat[::step_24]
        else:
            full_l = l_flat
            full_ab = ab_flat

        img_clusters = _extract_dominant_lab_clusters(ab_flat, k=12)
        img_mean_ab = np.mean(ab_flat, axis=0).astype(np.float32)
        img_std_ab = np.maximum(np.std(ab_flat, axis=0).astype(np.float32), 1.0)

        # Compact LAB guide thumbnail for luminance-aware spatial color matching
        small_lab = cv2.resize(lab, (96, 96), interpolation=cv2.INTER_AREA)
        guide_frames_lab.append(small_lab)

        per_image_profiles.append({
            "path": p,
            "mean_l": float(np.mean(l_flat)),
            "std_l": float(max(np.std(l_flat), 1.0)),
            "mean_chroma": float(np.mean(chroma_flat)),
            "mean_ab": img_mean_ab,
            "std_ab": img_std_ab,
            "clusters": img_clusters,
        })
        for idx in range(len(full_l)):
            patch_entries.append((float(full_l[idx]), full_ab[idx]))

    if not all_ab:
        return None

    pooled_l = np.concatenate(all_l, axis=0)
    pooled_ab = np.vstack(all_ab)
    pooled_chroma = np.concatenate(all_chroma, axis=0)

    global_mean = np.mean(pooled_ab, axis=0).astype(np.float32)
    global_std = np.maximum(np.std(pooled_ab, axis=0).astype(np.float32), 1.0)
    dominant_palette = _extract_dominant_lab_clusters(pooled_ab, k=20)

    # 5 luminance bands (deep shadow, low-mid, midtone, high-mid, highlight)
    bands = []
    for low, high in ((0.0, 56.0), (56.0, 108.0), (108.0, 160.0), (160.0, 210.0), (210.0, 256.0)):
        band_mask = (pooled_l >= low) & (pooled_l < high)
        if np.count_nonzero(band_mask) >= 16:
            band_ab = pooled_ab[band_mask]
            b_mean = np.mean(band_ab, axis=0).astype(np.float32)
            b_std = np.maximum(np.std(band_ab, axis=0).astype(np.float32), 1.0)
        else:
            b_mean, b_std = global_mean, global_std
        bands.append((b_mean, b_std))

    # Build luminance-conditioned AB lookup table (L=0..255) with Gaussian smoothing across bins
    lut_ab = np.repeat(global_mean.reshape(1, 2), 256, axis=0).astype(np.float32)
    if patch_entries:
        patch_l = np.array([item[0] for item in patch_entries], dtype=np.float32)
        patch_ab = np.array([item[1] for item in patch_entries], dtype=np.float32)
        bins = np.linspace(0.0, 255.0, 257)
        bin_centers = []
        bin_ab = []
        for idx in range(len(bins) - 1):
            mask = (patch_l >= bins[idx]) & (patch_l < bins[idx + 1] + (1.0 if idx == len(bins) - 2 else 0.0))
            if np.any(mask):
                bin_centers.append(0.5 * (bins[idx] + bins[idx + 1]))
                bin_ab.append(np.mean(patch_ab[mask], axis=0))
        if len(bin_centers) >= 2:
            centers_arr = np.array(bin_centers, dtype=np.float32)
            ab_arr = np.array(bin_ab, dtype=np.float32)
            levels = np.arange(256, dtype=np.float32)
            raw_a = np.interp(levels, centers_arr, ab_arr[:, 0])
            raw_b = np.interp(levels, centers_arr, ab_arr[:, 1])
            kernel = cv2.getGaussianKernel(9, 2.0).reshape(-1)
            kernel /= np.sum(kernel)
            lut_ab[:, 0] = np.convolve(np.pad(raw_a, 4, mode="edge"), kernel, mode="valid")
            lut_ab[:, 1] = np.convolve(np.pad(raw_b, 4, mode="edge"), kernel, mode="valid")

    ref_max_chroma = float(np.clip(np.percentile(pooled_chroma, 96), 32.0, 66.0))
    pal_a = dominant_palette[:, 0] - 128.0
    pal_b = dominant_palette[:, 1] - 128.0
    pal_ch = np.sqrt(pal_a ** 2 + pal_b ** 2)
    pal_scale = np.minimum(1.0, ref_max_chroma / np.maximum(pal_ch, 1e-5))
    dominant_palette = np.stack(
        [pal_a * pal_scale + 128.0, pal_b * pal_scale + 128.0],
        axis=-1,
    ).astype(np.float32)

    return {
        "count": len(per_image_profiles),
        "paths": [item["path"] for item in per_image_profiles],
        "global_mean": global_mean,
        "global_std": global_std,
        "dominant_palette": dominant_palette,
        "mean_chroma": float(np.mean(pooled_chroma)),
        "p80_chroma": float(np.percentile(pooled_chroma, 80)),
        "realistic_max_chroma": ref_max_chroma,
        "bands": bands,
        "lut_ab": lut_ab,
        "guide_frames_lab": guide_frames_lab,
        "anchor_colors_bgr": dict(EXPLICIT_24BIT_ANCHOR_COLORS_BGR),
        "images": per_image_profiles,
    }


def estimate_auto_color_params(ref_profile, default_vibrancy=1.35, default_ref_strength=1.0):
    """Estimate strong, vibrant `(vibrancy, ref_strength)` using reference pictures at full weight."""
    if ref_profile is None:
        return round(float(np.clip(max(default_vibrancy, 1.35), 1.20, 1.85)), 3), 0.0
    mean_chroma = float(ref_profile.get("mean_chroma", 24.0))
    p80_chroma = float(ref_profile.get("p80_chroma", 40.0))
    richness = float(np.clip((0.55 * mean_chroma + 0.45 * p80_chroma - 10.0) / 26.0, 0.0, 1.0))
    auto_vib = 1.28 + 0.24 * richness
    auto_ref = float(np.clip(default_ref_strength if default_ref_strength > 0 else 1.0, 0.85, 1.0))
    return round(float(np.clip(auto_vib, 1.25, 1.65)), 3), round(auto_ref, 3)


def _luminance_guided_ref_ab(l_chan, ref_profile):
    """Sample reference CIELAB chroma guided by frame luminance and reference guide images."""
    guide_list = ref_profile.get("guide_frames_lab") or []
    if not guide_list:
        return None
    frame_mean_l = float(np.mean(l_chan))
    best_guide = min(guide_list, key=lambda g: abs(float(np.mean(g[:, :, 0])) - frame_mean_l))
    g_l = best_guide[:, :, 0].reshape(-1)
    g_ab = best_guide[:, :, 1:3].reshape(-1, 2)

    # Sort reference guide pixels by luminance and map frame pixels by luminance rank
    order = np.argsort(g_l)
    sorted_ab = g_ab[order]
    h_f, w_f = l_chan.shape[:2]
    small_l = cv2.resize(l_chan, (max(1, w_f // 4), max(1, h_f // 4)), interpolation=cv2.INTER_AREA)
    ranks = np.clip(small_l / 255.0, 0.0, 1.0) * max(0, len(sorted_ab) - 1)
    idx_f = np.rint(ranks).astype(np.int32)
    mapped_small = sorted_ab[idx_f]
    return cv2.resize(mapped_small, (w_f, h_f), interpolation=cv2.INTER_LINEAR)


def apply_reference_guided_color(bgr_frame, ref_profile, strength=0.94,
                                 prev_ema_state=None, temporal_smooth=0.22):
    """Full reference-picture colorization guidance combining 5-band luminance transfer,
    luminance-conditioned LUT, luminance-matched reference pixels, and dominant reference palette.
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
            dist = abs(item["mean_l"] - frame_mean_l) / 56.0 + abs(item["std_l"] - frame_std_l) / 42.0
            weights.append(1.0 / (0.12 + dist))
        w_arr = np.array(weights, dtype=np.float32)
        w_arr /= np.sum(w_arr)
        blended_mean = np.zeros((2,), dtype=np.float32)
        blended_std = np.zeros((2,), dtype=np.float32)
        for w_val, item in zip(w_arr, images):
            blended_mean += w_val * item["mean_ab"]
            blended_std += w_val * item["std_ab"]
        target_bands = [
            (0.45 * b_mean + 0.55 * blended_mean, 0.45 * b_std + 0.55 * blended_std)
            for b_mean, b_std in target_bands
        ]

    src_mean = np.mean(ab, axis=(0, 1), keepdims=True)
    src_std = np.clip(np.std(ab, axis=(0, 1), keepdims=True), 5.0, 42.0)
    norm_ab = (ab - src_mean) / src_std

    # 5-band smooth luminance weights
    centers = (32.0, 82.0, 134.0, 185.0, 232.0)
    raw_w = [np.exp(-0.5 * ((l_chan - c) / 36.0) ** 2) for c in centers]
    w_tot = np.maximum(np.sum(raw_w, axis=0), 1e-5)
    norm_w = [(w / w_tot)[:, :, np.newaxis] for w in raw_w]

    target_mean = np.zeros_like(ab)
    target_std = np.zeros_like(ab)
    for idx in range(min(5, len(target_bands))):
        b_m, b_s = target_bands[idx]
        target_mean += norm_w[idx] * b_m.reshape(1, 1, 2)
        target_std += norm_w[idx] * b_s.reshape(1, 1, 2)

    current_state = np.concatenate([target_mean.reshape(-1), target_std.reshape(-1)])
    if prev_ema_state is not None and prev_ema_state.shape == current_state.shape and temporal_smooth > 0:
        alpha_t = float(np.clip(temporal_smooth, 0.0, 0.80))
        smoothed_state = alpha_t * prev_ema_state + (1.0 - alpha_t) * current_state
        half = smoothed_state.size // 2
        target_mean = smoothed_state[:half].reshape(target_mean.shape)
        target_std = smoothed_state[half:].reshape(target_std.shape)
        next_ema_state = smoothed_state
    else:
        next_ema_state = current_state

    stat_matched_ab = norm_ab * target_std + target_mean

    lut_ab = ref_profile.get("lut_ab")
    if lut_ab is not None:
        l_idx = np.clip(np.rint(l_chan).astype(np.int32), 0, 255)
        lut_guided_ab = lut_ab[l_idx]
        matched_ab = 0.40 * stat_matched_ab + 0.60 * lut_guided_ab
    else:
        matched_ab = stat_matched_ab

    lum_ref_ab = _luminance_guided_ref_ab(l_chan, ref_profile)
    if lum_ref_ab is not None:
        matched_ab = 0.72 * matched_ab + 0.28 * lum_ref_ab

    dominant_palette = ref_profile.get("dominant_palette")
    if dominant_palette is not None and len(dominant_palette) > 0:
        h_s, w_s = matched_ab.shape[:2]
        small_ab = cv2.resize(matched_ab, (max(1, w_s // 2), max(1, h_s // 2)), interpolation=cv2.INTER_AREA)
        flat_s = small_ab.reshape(-1, 2)
        dists = np.linalg.norm(flat_s[:, np.newaxis, :] - dominant_palette[np.newaxis, :, :], axis=2)
        nearest_idx = np.argmin(dists, axis=1)
        snapped_small = dominant_palette[nearest_idx].reshape(small_ab.shape)
        snapped_ab = cv2.resize(snapped_small, (w_s, h_s), interpolation=cv2.INTER_LINEAR)
        matched_ab = 0.58 * matched_ab + 0.42 * snapped_ab

    # Respect reference picture chroma range while keeping full strength
    a_rel = matched_ab[:, :, 0] - 128.0
    b_rel = matched_ab[:, :, 1] - 128.0
    chroma_val = np.sqrt(a_rel ** 2 + b_rel ** 2)
    max_realistic_chroma = float(ref_profile.get("realistic_max_chroma", 58.0))
    chroma_scale = np.minimum(1.0, max_realistic_chroma / np.maximum(chroma_val, 1e-5))
    matched_ab = np.stack([a_rel * chroma_scale + 128.0, b_rel * chroma_scale + 128.0], axis=-1)

    # Full reference strength scaling (0.0 -> 0.0, 1.0 -> 1.0)
    blend_alpha = np.clip(strength, 0.0, 1.0)
    out_ab = np.clip((1.0 - blend_alpha) * ab + blend_alpha * matched_ab, 0.0, 255.0)
    merged = np.concatenate([l_chan[:, :, np.newaxis], out_ab], axis=-1).astype(np.uint8)
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR), next_ema_state


DEFAULT_TARGET_COLOR_GAINS = {
    "rot": 1.85,
    "blau": 1.80,
    "gelb": 1.72,
    "gruen": 1.78,
}


def _selective_color_boost_ab(a_clean, b_clean, color_gains=None):
    """Boost Farbkraft strongly and selectively for specific hue families (Rot, Blau, Gelb, Grün)
    using CIELAB hue angles while keeping neutral/other tones restrained.
    """
    gains = dict(DEFAULT_TARGET_COLOR_GAINS)
    if isinstance(color_gains, dict):
        for k, v in color_gains.items():
            gains[str(k).lower()] = float(v)

    chroma = np.sqrt(a_clean ** 2 + b_clean ** 2)
    hue_deg = np.degrees(np.arctan2(b_clean, a_clean))

    def _angular_diff_deg(h1, h2):
        diff = (h1 - h2 + 180.0) % 360.0 - 180.0
        return np.abs(diff)

    w_rot = np.exp(-0.5 * (_angular_diff_deg(hue_deg, 25.0) / 40.0) ** 2)
    w_gelb = np.exp(-0.5 * (_angular_diff_deg(hue_deg, 85.0) / 34.0) ** 2)
    w_gruen = np.exp(-0.5 * (_angular_diff_deg(hue_deg, 135.0) / 38.0) ** 2)
    w_blau = np.exp(-0.5 * (_angular_diff_deg(hue_deg, -45.0) / 42.0) ** 2)

    chroma_gate = np.clip((chroma - 3.5) / 11.0, 0.0, 1.0)

    selective_mult = (
        1.0
        + chroma_gate * (
            w_rot * (gains.get("rot", 1.85) - 1.0)
            + w_blau * (gains.get("blau", 1.80) - 1.0)
            + w_gelb * (gains.get("gelb", 1.72) - 1.0)
            + w_gruen * (gains.get("gruen", 1.78) - 1.0)
        )
    )
    return a_clean * selective_mult, b_clean * selective_mult


def _enhance_chroma_and_clarity(bgr_frame, vibrancy=1.40, contrast=1.16, chroma_boost=1.38,
                                color_gains=None):
    """Deliver high vibrant 24-bit Farbkraft targeted at selected hue families (Rot, Blau, Gelb, Grün)
    with crisp local micro-contrast and edge-aligned chroma.
    """
    bgr_24 = np.ascontiguousarray(bgr_frame, dtype=np.uint8)
    lab = cv2.cvtColor(bgr_24, cv2.COLOR_BGR2LAB).astype(np.float32)
    l_chan = lab[:, :, 0]
    a_chan = lab[:, :, 1] - 128.0
    b_chan = lab[:, :, 2] - 128.0

    # Contrast adjustment around midtones for crisp 24-bit tonal separation
    if abs(contrast - 1.0) >= 1e-3:
        l_chan = np.clip((l_chan - 128.0) * contrast + 128.0, 1.0, 254.0)

    # Subtle local clarity on L channel
    l_u8 = np.ascontiguousarray(np.clip(l_chan, 0, 255).astype(np.uint8))
    l_blur = cv2.GaussianBlur(l_u8, (0, 0), sigmaX=1.0).astype(np.float32)
    l_chan = np.clip(l_chan + 0.16 * (l_chan - l_blur), 0.0, 255.0)

    # Edge-aware chroma alignment
    a_u8 = np.ascontiguousarray(np.clip(a_chan + 128.0, 0, 255).astype(np.uint8))
    b_u8 = np.ascontiguousarray(np.clip(b_chan + 128.0, 0, 255).astype(np.uint8))
    a_smooth = cv2.bilateralFilter(a_u8, d=5, sigmaColor=28.0, sigmaSpace=5.0).astype(np.float32) - 128.0
    b_smooth = cv2.bilateralFilter(b_u8, d=5, sigmaColor=28.0, sigmaSpace=5.0).astype(np.float32) - 128.0
    a_clean = 0.56 * a_chan + 0.44 * a_smooth
    b_clean = 0.56 * b_chan + 0.44 * b_smooth

    # Apply fine-tuned targeted color boost for Rot, Blau, Gelb, Grün first
    a_sel, b_sel = _selective_color_boost_ab(a_clean, b_clean, color_gains=color_gains)

    l_norm = l_chan / 255.0
    midtone_weight = np.clip(1.0 - ((l_norm - 0.50) / 0.54) ** 4, 0.45, 1.0)
    chroma = np.sqrt(a_sel ** 2 + b_sel ** 2)
    sat_attenuation = 1.0 - 0.06 * np.clip((chroma - 74.0) / 52.0, 0.0, 1.0)

    base_gain = (
        1.0
        + (vibrancy - 1.0) * midtone_weight * sat_attenuation
        + (chroma_boost - 1.0) * midtone_weight * 0.65
    )
    a_out = np.clip(a_sel * base_gain + 128.0, 1.0, 254.0)
    b_out = np.clip(b_sel * base_gain + 128.0, 1.0, 254.0)
    out_bgr = cv2.cvtColor(np.stack([l_chan, a_out, b_out], axis=-1).astype(np.uint8), cv2.COLOR_LAB2BGR)
    return np.ascontiguousarray(out_bgr, dtype=np.uint8)


def apply_post_color_adjustments(bgr_frame, vibrancy=1.42, contrast=1.15,
                                   ref_profile=None, ref_strength=1.0,
                                   prev_ema_state=None, temporal_smooth=0.22):
    """Apply reference-picture color grading plus high-Farbkraft 24-bit chroma & contrast enhancement."""
    out, next_ema = apply_reference_guided_color(
        bgr_frame,
        ref_profile=ref_profile,
        strength=ref_strength,
        prev_ema_state=prev_ema_state,
        temporal_smooth=temporal_smooth,
    )
    return _enhance_chroma_and_clarity(
        out,
        vibrancy=vibrancy,
        contrast=contrast,
        chroma_boost=1.45,
    ), next_ema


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


_ORT_SESSION_CACHE = {}
_ORT_CACHE_LOCK = threading.Lock()


def _optimal_ort_threads():
    cpu_cnt = os.cpu_count() or 4
    intra = max(1, min(16, cpu_cnt))
    inter = max(1, min(4, cpu_cnt // 4))
    return intra, inter


def _build_ort_session_options(ort_module, model_path=None, providers=None):
    """Configure SessionOptions with thread tuning, memory arena optimization,
    and FP16-safe graph optimization across CUDA, DirectML, and CPU providers.
    """
    so = ort_module.SessionOptions()
    so.log_severity_level = 3
    try:
        so.log_verbosity_level = 0
    except AttributeError:
        pass

    intra_threads, inter_threads = _optimal_ort_threads()
    try:
        so.intra_op_num_threads = intra_threads
        so.inter_op_num_threads = inter_threads
    except AttributeError:
        pass

    try:
        so.execution_mode = ort_module.ExecutionMode.ORT_SEQUENTIAL
    except AttributeError:
        pass

    try:
        so.enable_mem_pattern = True
        so.enable_cpu_mem_arena = True
    except AttributeError:
        pass

    active_provs = providers or []
    is_gpu_target = any(
        p in ("CUDAExecutionProvider", "DmlExecutionProvider", "TensorrtExecutionProvider")
        for p in active_provs
    )
    is_fp16_model = _is_fp16_onnx_model(model_path)

    if is_gpu_target and is_fp16_model:
        so.graph_optimization_level = ort_module.GraphOptimizationLevel.ORT_ENABLE_BASIC
    else:
        so.graph_optimization_level = ort_module.GraphOptimizationLevel.ORT_ENABLE_ALL
    return so


def _build_provider_options(ort_module, providers):
    """Build provider-specific options for CUDA / DirectML / CPU execution providers."""
    prov_opts = []
    for prov in providers:
        if prov == "CUDAExecutionProvider":
            prov_opts.append({
                "cudnn_conv_algo_search": "EXHAUSTIVE",
                "do_copy_in_default_stream": "1",
            })
        elif prov == "DmlExecutionProvider":
            prov_opts.append({})
        elif prov == "CPUExecutionProvider":
            prov_opts.append({})
        else:
            prov_opts.append({})
    return prov_opts


def _warmup_ort_session(sess, inp_meta, out_meta):
    """Run a quick warmup pass so kernels and memory arenas are pre-initialized."""
    raw_shape = inp_meta.shape or [1, 3, 256, 256]
    shape = []
    for idx, dim in enumerate(raw_shape):
        if isinstance(dim, int) and dim > 0:
            shape.append(dim)
        elif idx == 0:
            shape.append(1)
        elif idx == 1:
            shape.append(3)
        else:
            shape.append(256)
    if len(shape) == 4:
        dtype = np.float16 if "float16" in str(inp_meta.type or "").lower() else np.float32
        probe = np.full(shape, 0.5, dtype=dtype)
        sess.run([out_meta.name], {inp_meta.name: probe})


def _create_onnx_session(model_path, providers=None, use_cache=True):
    """Instantiate an ONNX Runtime session with provider tuning, warmup, caching,
    and automatic fallback if cudnn64_9.dll or a GPU provider is unavailable.
    """
    import onnxruntime as ort

    os.environ.setdefault("ORT_LOGGING_LEVEL", "3")
    try:
        ort.set_default_logger_severity(3)
    except AttributeError:
        pass

    resolved_model = str(Path(model_path).expanduser().resolve())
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

    cache_key = (resolved_model, tuple(candidates))
    if use_cache:
        with _ORT_CACHE_LOCK:
            cached = _ORT_SESSION_CACHE.get(cache_key)
            if cached is not None:
                return cached

    pool = list(candidates)
    while pool:
        try:
            sess_opts = _build_ort_session_options(ort, model_path=resolved_model, providers=pool)
            prov_opts = _build_provider_options(ort, pool)
            try:
                sess = ort.InferenceSession(
                    resolved_model,
                    sess_options=sess_opts,
                    providers=pool,
                    provider_options=prov_opts,
                )
            except TypeError:
                sess = ort.InferenceSession(
                    resolved_model,
                    sess_options=sess_opts,
                    providers=pool,
                )

            if sess.get_inputs() and sess.get_outputs():
                _warmup_ort_session(sess, sess.get_inputs()[0], sess.get_outputs()[0])

            if use_cache:
                with _ORT_CACHE_LOCK:
                    _ORT_SESSION_CACHE[cache_key] = sess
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
                 vibrancy=1.0, contrast=1.0, reference_paths=None, ref_strength=1.0,
                 temporal_smooth=0.22, providers=None):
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

    def _run_onnx_inference(self, nchw):
        """Execute ONNX Runtime inference with cuDNN/GPU fallback support."""
        try:
            return self.session.run([self.output_name], {self.input_name: nchw})[0]
        except Exception as exc:
            if _is_cudnn_error(exc):
                import onnxruntime as ort
                fallback_providers = [
                    p for p in ("DmlExecutionProvider", "CPUExecutionProvider")
                    if p in ort.get_available_providers()
                ] or ["CPUExecutionProvider"]
                self.session = _create_onnx_session(
                    self.model_path,
                    providers=fallback_providers,
                    use_cache=False,
                )
                self.active_providers = self.session.get_providers()
                inp_meta = self.session.get_inputs()[0]
                self.input_name = inp_meta.name
                self.output_name = self.session.get_outputs()[0].name
                self.input_dtype = np.float16 if "float16" in str(inp_meta.type or "").lower() else np.float32
                return self.session.run([self.output_name], {self.input_name: nchw.astype(self.input_dtype)})[0]
            raise

    def _boost_onnx_natural_chroma(self, ab_2d, orig_l_2d):
        """Enrich ONNX-predicted CIELAB a/b chroma channels naturally while preserving
        realistic skin, sky, foliage, and shadow neutrality without neon clipping.
        """
        ab_f = ab_2d.astype(np.float32)
        a_rel = ab_f[:, :, 0] - 128.0
        b_rel = ab_f[:, :, 1] - 128.0

        # Slightly expand subtle ONNX chroma predictions so colors look richer and less pastel
        chroma = np.sqrt(a_rel ** 2 + b_rel ** 2)
        l_norm = np.clip(orig_l_2d.astype(np.float32) / 255.0, 0.0, 1.0)

        # Protect deep blacks and clipped whites from muddy/chalky color casts
        tone_mask = np.clip(1.0 - ((l_norm - 0.50) / 0.48) ** 4, 0.25, 1.0)
        # Boost muted/realistic chromas more strongly, gently taper extreme values
        natural_lift = 1.16 + 0.14 * np.exp(-((chroma / 28.0) ** 2))
        high_chroma_damp = 1.0 - 0.22 * np.clip((chroma - 52.0) / 40.0, 0.0, 1.0)
        gain = 1.0 + (natural_lift * high_chroma_damp - 1.0) * tone_mask

        a_out = np.clip(a_rel * gain + 128.0, 1.0, 254.0)
        b_out = np.clip(b_rel * gain + 128.0, 1.0, 254.0)
        return np.stack([a_out, b_out], axis=-1).astype(np.uint8)

    def colorize_frame(self, bgr_frame):
        """Colorize a single BGR frame using DeOldify ONNX + realistic reference-picture guidance."""
        orig_h, orig_w = bgr_frame.shape[:2]
        in_w, in_h = self._compute_resized_dims(orig_w, orig_h)

        # Preserve luminance structure cleanly while feeding DeOldify ONNX a balanced grayscale RGB input
        orig_lab = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2LAB)
        orig_l = orig_lab[:, :, 0:1]
        clahe = cv2.createCLAHE(clipLimit=1.35, tileGridSize=(8, 8))
        l_balanced = clahe.apply(orig_l[:, :, 0])
        gray_3ch = cv2.cvtColor(l_balanced, cv2.COLOR_GRAY2BGR)
        resized_gray = cv2.resize(gray_3ch, (in_w, in_h), interpolation=cv2.INTER_AREA)

        rgb_in = cv2.cvtColor(resized_gray, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        nchw = np.transpose(rgb_in, (2, 0, 1))[np.newaxis, ...].astype(self.input_dtype)

        pred = self._run_onnx_inference(nchw)

        pred_rgb = np.squeeze(pred, axis=0).astype(np.float32)
        if pred_rgb.ndim == 3 and pred_rgb.shape[0] in (1, 3):
            pred_rgb = np.transpose(pred_rgb, (1, 2, 0))

        if pred_rgb.min() < -0.05:
            pred_rgb = (pred_rgb + 1.0) * 0.5
        pred_rgb = np.clip(pred_rgb, 0.0, 1.0)

        pred_bgr_small = cv2.cvtColor((pred_rgb * 255.0).round().astype(np.uint8), cv2.COLOR_RGB2BGR)
        pred_ab_small = cv2.cvtColor(pred_bgr_small, cv2.COLOR_BGR2LAB)[:, :, 1:3]
        resized_ab = cv2.resize(pred_ab_small, (orig_w, orig_h), interpolation=cv2.INTER_CUBIC)
        if resized_ab.ndim == 2:
            resized_ab = resized_ab[:, :, np.newaxis]

        rich_ab = self._boost_onnx_natural_chroma(resized_ab, orig_l[:, :, 0])
        merged_lab = np.concatenate([orig_l, rich_ab], axis=-1).astype(np.uint8)
        out_bgr = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2BGR)

        graded, self._ema_state = apply_post_color_adjustments(
            out_bgr,
            vibrancy=max(1.08, self.vibrancy) if self.ref_profile is None else self.vibrancy,
            contrast=self.contrast,
            ref_profile=self.ref_profile,
            ref_strength=self.ref_strength,
            prev_ema_state=self._ema_state,
            temporal_smooth=self.temporal_smooth,
        )
        return graded



def _embed_96_dpi_image_metadata(image_path, dpi=96):
    """Stamp 96 DPI resolution metadata into saved PNG/JPEG/WEBP images while keeping 24-bit RGB/BGR data."""
    p = Path(image_path)
    if not p.is_file():
        return
    try:
        from PIL import Image
        with Image.open(p) as im:
            rgb_im = im.convert("RGB")
            save_kwargs = {"dpi": (int(dpi), int(dpi))}
            ext = p.suffix.lower()
            if ext in (".jpg", ".jpeg"):
                save_kwargs["quality"] = 96
                save_kwargs["subsampling"] = 0
            elif ext == ".png":
                save_kwargs["compress_level"] = 3
            rgb_im.save(p, **save_kwargs)
    except Exception:
        pass


def _write_24mbps_96dpi_video(ffmpeg, raw_video_path, source_path, destination,
                                include_audio=True, frames=0, fps=25.0, bitrate_mbps=24, dpi=96):
    """Encode/mux output video at 24 Mbps target bitrate with 96 DPI metadata and audio stream."""
    timeout = _ffmpeg_timeout(frames, fps)
    br_str = f"{int(bitrate_mbps)}M"
    maxrate_str = f"{int(bitrate_mbps)}M"
    bufsize_str = f"{int(bitrate_mbps) * 2}M"
    has_audio = bool(include_audio and _has_audio_stream(ffmpeg, source_path))

    cmd = [
        ffmpeg, "-hide_banner", "-nostdin", "-y",
        "-i", raw_video_path,
    ]
    if has_audio:
        cmd.extend(["-i", source_path])

    cmd.extend(["-map", "0:v:0"])
    if has_audio:
        cmd.extend(["-map", "1:a:0?"])

    cmd.extend([
        "-c:v", "libx264",
        "-preset", "slow",
        "-b:v", br_str,
        "-maxrate", maxrate_str,
        "-bufsize", bufsize_str,
        "-pix_fmt", "yuv420p",
        "-metadata", f"dpi={int(dpi)}",
        "-metadata:s:v:0", f"dpi={int(dpi)}",
    ])
    if has_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "320k", "-shortest"])
    else:
        cmd.append("-an")
    cmd.extend(["-movflags", "+faststart", destination])

    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
        return proc.returncode == 0 and os.path.isfile(destination) and os.path.getsize(destination) > 0
    except (OSError, subprocess.SubprocessError):
        return False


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
    return False, "FFmpeg-Audio-Zusammenführung fehlgeschlagen; stummes koloriertes Video wurde behalten."


def colorize_image_file(source, destination, model_path=None, preset="video_fp16",
                        render_factor=21, vibrancy=None, contrast=1.0,
                        reference_paths=None, ref_strength=None, auto_params=True,
                        providers=None):
    """Colorize a single B&W image with DeOldify ONNX + realistic reference pictures."""
    resolved_refs = collect_reference_images(reference_paths)
    ref_profile = compute_reference_palette_profile(resolved_refs)
    if auto_params or vibrancy is None or ref_strength is None:
        eff_vib, eff_ref = estimate_auto_color_params(
            ref_profile,
            default_vibrancy=1.0 if vibrancy is None else float(vibrancy),
            default_ref_strength=1.0 if ref_strength is None else float(ref_strength),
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
        raise RuntimeError(f"Bild konnte nicht gelesen werden: {source}")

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
    _embed_96_dpi_image_metadata(str(destination), dpi=96)
    return {
        "status": "done",
        "output_path": str(destination),
        "providers": colorizer.active_providers,
        "references_used": len(resolved_refs),
        "vibrancy": eff_vib,
        "ref_strength": eff_ref,
    }


def colorize_image_batch(image_sources, output_dir=None, suffix="_colorized",
                         overwrite=False, model_path=None, preset="video_fp16",
                         render_factor=21, vibrancy=None, contrast=1.0,
                         reference_paths=None, ref_strength=None, auto_params=True,
                         providers=None, on_status=None, on_progress=None,
                         cancel_event=None):
    """Koloriert mehrere Bilder (Batch-Verarbeitung) mit einmal geladener ONNX-Session."""
    emit_status = on_status or (lambda _msg: None)
    emit_progress = on_progress or (lambda _pct: None)

    images = collect_reference_images(image_sources)
    if not images:
        raise FileNotFoundError("Keine gültigen Eingabebilder für die Batch-Verarbeitung gefunden.")

    resolved_refs = collect_reference_images(reference_paths)
    ref_profile = compute_reference_palette_profile(resolved_refs)
    if auto_params or vibrancy is None or ref_strength is None:
        eff_vib, eff_ref = estimate_auto_color_params(
            ref_profile,
            default_vibrancy=1.0 if vibrancy is None else float(vibrancy),
            default_ref_strength=1.0 if ref_strength is None else float(ref_strength),
        )
        if not auto_params and vibrancy is not None:
            eff_vib = float(vibrancy)
        if not auto_params and ref_strength is not None:
            eff_ref = float(ref_strength)
    else:
        eff_vib = float(vibrancy)
        eff_ref = float(ref_strength)

    emit_status(
        f"Starte Batch-Kolorierung für {len(images)} Bild(er) "
        f"(Render-Faktor={render_factor}, Referenzen={len(resolved_refs)})..."
    )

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
    emit_status(f"Aktive ONNX-Runtime-Provider: {', '.join(colorizer.active_providers)}")

    out_dir_path = Path(output_dir).expanduser().resolve() if output_dir else None
    if out_dir_path is not None:
        out_dir_path.mkdir(parents=True, exist_ok=True)

    clean_suffix = suffix if suffix else "_colorized"
    completed = []
    skipped = []
    total = len(images)

    for idx, src_str in enumerate(images, start=1):
        if cancel_event is not None and cancel_event.is_set():
            return {
                "status": "cancelled",
                "processed": len(completed),
                "skipped": len(skipped),
                "total": total,
                "outputs": completed,
            }

        src_p = Path(src_str)
        if out_dir_path is not None:
            dst_p = out_dir_path / f"{src_p.stem}{clean_suffix}{src_p.suffix}"
        else:
            dst_p = src_p.with_name(f"{src_p.stem}{clean_suffix}{src_p.suffix}")

        if dst_p.exists() and not overwrite:
            skipped.append(str(dst_p))
            emit_progress(min(100.0, idx * 100.0 / max(1, total)))
            continue

        img = cv2.imread(str(src_p), cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"Bild konnte nicht gelesen werden: {src_p}")

        colorizer.reset_temporal_state()
        out_img = colorizer.colorize_frame(img)
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(dst_p), out_img)
        _embed_96_dpi_image_metadata(str(dst_p), dpi=96)
        completed.append(str(dst_p))

        emit_progress(min(100.0, idx * 100.0 / max(1, total)))
        emit_status(f"Batch-Fortschritt: {idx}/{total} Bild(er) koloriert ({src_p.name})")

    return {
        "status": "done",
        "processed": len(completed),
        "skipped": len(skipped),
        "total": total,
        "outputs": completed,
        "output_dir": str(out_dir_path) if out_dir_path else (str(Path(completed[0]).parent) if completed else ""),
        "providers": colorizer.active_providers,
        "references_used": len(resolved_refs),
    }


def colorize_video_file(source, destination, model_path=None, preset="video_fp16",
                        render_factor=21, vibrancy=None, contrast=1.0,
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
            default_vibrancy=1.0 if vibrancy is None else float(vibrancy),
            default_ref_strength=1.0 if ref_strength is None else float(ref_strength),
        )
        if not auto_params and vibrancy is not None:
            eff_vib = float(vibrancy)
        if not auto_params and ref_strength is not None:
            eff_ref = float(ref_strength)
    else:
        eff_vib = float(vibrancy)
        eff_ref = float(ref_strength)

    ref_msg = (
        f" mit {len(resolved_refs)} realistischen Referenzbild(ern) (Abgleich={eff_ref:.2f}, Farbkraft={eff_vib:.2f}x)"
        if resolved_refs
        else f" (Farbkraft={eff_vib:.2f}x)"
    )
    emit_status(f"Lade DeOldify-ONNX-Modell (Render-Faktor={render_factor}){ref_msg}...")

    colorizer = DeOldifyOnnxColorizer(
        model_path=model_path,
        preset=preset,
        render_factor=render_factor,
        vibrancy=eff_vib,
        contrast=contrast,
        reference_paths=resolved_refs,
        ref_strength=eff_ref,
        temporal_smooth=0.22 if resolved_refs else 0.0,
        providers=providers,
    )
    emit_status(f"Aktive ONNX-Runtime-Provider: {', '.join(colorizer.active_providers)}")

    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        raise RuntimeError(f"Video konnte nicht geöffnet werden: {source}")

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
            raise RuntimeError("OpenCV-VideoWriter konnte nicht initialisiert werden.")

        processed = 0
        emit_status("Koloriere Einzelbilder des Films...")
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
                emit_status(f"{processed} Einzelbild(er) koloriert...")

        if processed == 0:
            raise RuntimeError("Das Eingabevideo enthält keine lesbaren Einzelbilder.")

        writer.release()
        writer = None
        cap.release()
        cap = None

        audio_restored = False
        audio_note = ""
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            emit_status("Kodiert Video mit 24 Mbit/s, 96 DPI und Originalton...")
            encoded_24m = _write_24mbps_96dpi_video(
                ffmpeg,
                temp_path,
                str(source),
                str(destination),
                include_audio=include_audio,
                frames=processed,
                fps=fps,
                bitrate_mbps=24,
                dpi=96,
            )
            if encoded_24m:
                audio_restored = bool(include_audio and _has_audio_stream(ffmpeg, str(source)))
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                    temp_path = None
            elif include_audio and _has_audio_stream(ffmpeg, str(source)):
                audio_restored, audio_note = _restore_audio(
                    ffmpeg, temp_path, str(source), str(destination), frames=processed, fps=fps
                )
                if audio_restored and os.path.exists(temp_path):
                    os.remove(temp_path)
                    temp_path = None
        elif include_audio:
            audio_note = "FFmpeg nicht im PATH gefunden; 24-Mbit/s-Kodierung und Tonspur übersprungen."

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
    ref_strength_var = tk.DoubleVar(value=1.0)
    vibrancy_var = tk.DoubleVar(value=1.42)
    status_var = tk.StringVar(
        value="Bereit. Wähle einen Film, ein Bild oder einen Batch aus mehreren Bildern/Ordnern aus."
    )
    progress_var = tk.DoubleVar(value=0.0)
    cancel_evt = threading.Event()
    ref_files = []
    batch_img_files = []

    def refresh_batch_summary():
        cnt = len(batch_img_files)
        if cnt == 0:
            batch_summary_var.set("Batch-Bilderliste: leer (einzelnes Bild/Video über Eingabe oben wählbar)")
        else:
            names = ", ".join(Path(p).name for p in batch_img_files[:3])
            extra = f" (+{cnt - 3} weitere)" if cnt > 3 else ""
            batch_summary_var.set(f"Batch-Bilder ({cnt}): {names}{extra}")

    def refresh_ref_summary():
        count = len(ref_files)
        if count == 0:
            ref_summary_var.set("Keine Referenzbilder ausgewählt (automatische DeOldify-ONNX-Farbpalette)")
        else:
            names = ", ".join(Path(p).name for p in ref_files[:3])
            extra = f" (+{count - 3} weitere)" if count > 3 else ""
            ref_summary_var.set(f"{count} realistische(s) Referenzbild(er): {names}{extra}")
            profile = compute_reference_palette_profile(ref_files)
            if profile is not None and auto_var.get():
                vib, rstr = estimate_auto_color_params(profile)
                vibrancy_var.set(vib)
                ref_strength_var.set(rstr)

    def browse_src():
        path = filedialog.askopenfilename(
            title="Schwarz-Weiß-Film oder Bild auswählen",
            filetypes=[
                ("Mediendateien", "*.mp4 *.avi *.mov *.mkv *.wmv *.png *.jpg *.jpeg *.webp"),
                ("Alle Dateien", "*.*"),
            ],
        )
        if path:
            src_var.set(path)
            p = Path(path)
            out_ext = p.suffix if p.suffix.lower() in SUPPORTED_REF_EXTENSIONS else ".mp4"
            dst_var.set(str(p.with_name(f"{p.stem}_colorized{out_ext}")))

    def browse_dst():
        if batch_img_files:
            folder = filedialog.askdirectory(title="Zielordner für Batch-Bilder auswählen")
            if folder:
                dst_var.set(folder)
            return
        path = filedialog.asksaveasfilename(
            title="Kolorierte Ausgabe speichern",
            defaultextension=".mp4",
            filetypes=[("MP4-Video", "*.mp4"), ("PNG-Bild", "*.png"), ("JPEG-Bild", "*.jpg")],
        )
        if path:
            dst_var.set(path)

    def browse_model():
        path = filedialog.askopenfilename(
            title="DeOldify-ONNX-Modell auswählen",
            filetypes=[("ONNX-Modell", "*.onnx"), ("Alle Dateien", "*.*")],
        )
        if path:
            model_var.set(path)

    def add_batch_images():
        paths = filedialog.askopenfilenames(
            title="Mehrere Bilder für Batch-Verarbeitung auswählen",
            filetypes=[
                ("Bilder", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("Alle Dateien", "*.*"),
            ],
        )
        if paths:
            for item in collect_reference_images(paths):
                if item not in batch_img_files:
                    batch_img_files.append(item)
                    batch_listbox.insert(tk.END, item)
            if not dst_var.get() and batch_img_files:
                first_p = Path(batch_img_files[0])
                dst_var.set(str(first_p.parent / f"{first_p.parent.name}_colorized_batch"))
            refresh_batch_summary()

    def add_batch_folder():
        folder = filedialog.askdirectory(title="Ordner mit Bildern für Batch-Verarbeitung auswählen")
        if folder:
            for item in collect_reference_images(folder):
                if item not in batch_img_files:
                    batch_img_files.append(item)
                    batch_listbox.insert(tk.END, item)
            if not dst_var.get():
                f_p = Path(folder)
                dst_var.set(str(f_p.parent / f"{f_p.name}_colorized_batch"))
            refresh_batch_summary()

    def clear_batch_images():
        batch_img_files.clear()
        batch_listbox.delete(0, tk.END)
        refresh_batch_summary()

    def add_ref_pictures():
        paths = filedialog.askopenfilenames(
            title="Farbreferenzbilder auswählen (PNG / JPG / WEBP)",
            filetypes=[
                ("Referenzbilder", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("Alle Dateien", "*.*"),
            ],
        )
        if paths:
            for item in collect_reference_images(paths):
                if item not in ref_files:
                    ref_files.append(item)
                    ref_listbox.insert(tk.END, item)
            refresh_ref_summary()

    def add_ref_folder():
        folder = filedialog.askdirectory(title="Ordner mit Referenzbildern auswählen")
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
        refs_snapshot = list(ref_files)
        batch_snapshot = list(batch_img_files)

        if batch_snapshot:
            if not dst_var.get():
                first_p = Path(batch_snapshot[0])
                dst_var.set(str(first_p.parent / f"{first_p.parent.name}_colorized_batch"))
        else:
            if not src_var.get() or not dst_var.get():
                messagebox.showwarning(
                    APP_NAME,
                    "Bitte wähle sowohl den Eingabe- als auch den Ausgabepfad aus (oder füge Batch-Bilder hinzu).",
                )
                return

        cancel_evt.clear()
        progress_var.set(0.0)
        status_var.set("Starte Kolorierung...")

        def worker():
            try:
                rf = max(8, int(rf_var.get() or "21"))
                if batch_snapshot:
                    out_dir_val = dst_var.get().strip()
                    out_dir_arg = None
                    if out_dir_val:
                        out_p = Path(out_dir_val)
                        if out_p.suffix.lower() in SUPPORTED_REF_EXTENSIONS:
                            out_dir_arg = str(out_p.parent)
                        else:
                            out_dir_arg = str(out_p)
                    res = colorize_image_batch(
                        batch_snapshot,
                        output_dir=out_dir_arg,
                        model_path=model_var.get() or None,
                        preset=preset_var.get(),
                        render_factor=rf,
                        vibrancy=vibrancy_var.get(),
                        contrast=1.0,
                        reference_paths=refs_snapshot,
                        ref_strength=ref_strength_var.get(),
                        auto_params=auto_var.get(),
                        on_status=lambda m: root.after(0, status_var.set, m),
                        on_progress=lambda p: root.after(0, progress_var.set, p),
                        cancel_event=cancel_evt,
                    )
                    if res.get("status") == "cancelled":
                        root.after(0, status_var.set, "Abgebrochen.")
                    else:
                        root.after(
                            0,
                            status_var.set,
                            f"Batch fertig: {res.get('processed', 0)}/{res.get('total', 0)} Bild(er) "
                            f"in {res.get('output_dir', dst_var.get())} gespeichert "
                            f"(Referenzen: {res.get('references_used', 0)})",
                        )
                    return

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
                    root.after(0, status_var.set, "Abgebrochen.")
                else:
                    ref_used = res.get("references_used", 0)
                    root.after(
                        0,
                        status_var.set,
                        f"Fertig: {dst_var.get()} (verwendete Referenzen: {ref_used})",
                    )
            except Exception as exc:
                root.after(0, status_var.set, f"Fehler: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    pad = {"padx": 10, "pady": 4}
    root.columnconfigure(1, weight=1)

    ttk.Label(root, text="Eingabe (S/W-Film / Bild):").grid(row=0, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=src_var).grid(row=0, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Durchsuchen", command=browse_src).grid(row=0, column=2, **pad)

    ttk.Label(root, text="Ausgabepfad / Batch-Ordner:").grid(row=1, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=dst_var).grid(row=1, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Speichern / Ordner", command=browse_dst).grid(row=1, column=2, **pad)

    ttk.Label(root, text="ONNX-Modell (.onnx):").grid(row=2, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=model_var).grid(row=2, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Auswählen", command=browse_model).grid(row=2, column=2, **pad)

    opts_frame = ttk.Frame(root)
    opts_frame.grid(row=3, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Label(opts_frame, text="Voreinstellung:").pack(side="left")
    ttk.Combobox(
        opts_frame,
        textvariable=preset_var,
        values=tuple(MODEL_PRESETS.keys()),
        state="readonly",
        width=15,
    ).pack(side="left", padx=(4, 12))
    ttk.Label(opts_frame, text="Render-Faktor:").pack(side="left")
    ttk.Entry(opts_frame, textvariable=rf_var, width=6).pack(side="left", padx=(4, 12))
    ttk.Checkbutton(opts_frame, text="Automatische Referenz-Kalibrierung", variable=auto_var).pack(side="left")

    batch_frame = ttk.LabelFrame(root, text="Batch-Bilder-Verarbeitung (mehrere S/W-Bilder oder Ordner)")
    batch_frame.grid(row=4, column=0, columnspan=3, sticky="nsew", padx=10, pady=4)
    batch_frame.columnconfigure(0, weight=1)
    batch_frame.rowconfigure(1, weight=1)
    root.rowconfigure(4, weight=1)

    batch_summary_var = tk.StringVar()
    ttk.Label(batch_frame, textvariable=batch_summary_var).grid(
        row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(3, 1)
    )
    batch_listbox = tk.Listbox(batch_frame, height=4)
    batch_listbox.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=3)

    batch_btns = ttk.Frame(batch_frame)
    batch_btns.grid(row=1, column=1, sticky="ns", padx=(4, 8), pady=3)
    ttk.Button(batch_btns, text="Bilder hinzufügen…", command=add_batch_images).pack(fill="x", pady=1)
    ttk.Button(batch_btns, text="Ordner hinzufügen…", command=add_batch_folder).pack(fill="x", pady=1)
    ttk.Button(batch_btns, text="Batch leeren", command=clear_batch_images).pack(fill="x", pady=1)
    refresh_batch_summary()

    ref_frame = ttk.LabelFrame(root, text="Realistische Farbreferenzbilder (PNG / JPG / WEBP)")
    ref_frame.grid(row=5, column=0, columnspan=3, sticky="nsew", padx=10, pady=4)
    ref_frame.columnconfigure(0, weight=1)
    ref_frame.rowconfigure(1, weight=1)
    root.rowconfigure(5, weight=1)

    ref_summary_var = tk.StringVar()
    ttk.Label(ref_frame, textvariable=ref_summary_var).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(3, 1))
    ref_listbox = tk.Listbox(ref_frame, height=4)
    ref_listbox.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=3)

    ref_btns = ttk.Frame(ref_frame)
    ref_btns.grid(row=1, column=1, sticky="ns", padx=(4, 8), pady=3)
    ttk.Button(ref_btns, text="Bilder hinzufügen…", command=add_ref_pictures).pack(fill="x", pady=1)
    ttk.Button(ref_btns, text="Ordner hinzufügen…", command=add_ref_folder).pack(fill="x", pady=1)
    ttk.Button(ref_btns, text="Alle entfernen", command=clear_ref_pictures).pack(fill="x", pady=1)

    sliders = ttk.Frame(ref_frame)
    sliders.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(2, 4))
    ttk.Label(sliders, text="Referenz-Abgleich:").pack(side="left")
    ttk.Scale(sliders, from_=0.0, to=1.0, variable=ref_strength_var, length=150).pack(side="left", padx=(4, 14))
    ttk.Label(sliders, text="Farbkraft:").pack(side="left")
    ttk.Scale(sliders, from_=0.8, to=2.5, variable=vibrancy_var, length=150).pack(side="left", padx=(4, 0))

    refresh_ref_summary()

    ctrl = ttk.Frame(root)
    ctrl.grid(row=6, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Button(ctrl, text="Film / Bild / Batch kolorieren", command=start_job).pack(side="left")
    ttk.Button(ctrl, text="Abbrechen", command=cancel_evt.set).pack(side="left", padx=(8, 12))
    ttk.Progressbar(ctrl, variable=progress_var, maximum=100.0).pack(side="left", fill="x", expand=True)

    ttk.Label(root, textvariable=status_var, wraplength=730).grid(row=7, column=0, columnspan=3, sticky="w", **pad)

    root.mainloop()


def build_cli_parser():
    parser = argparse.ArgumentParser(
        prog="magic-video-colorizer-onnx",
        description=f"{APP_NAME} — {APP_CREDIT}",
    )
    sub = parser.add_subparsers(dest="command")

    p_gui = sub.add_parser("gui", help="Startet die grafische Benutzeroberfläche.")
    p_gui.set_defaults(func=lambda _args: (launch_gui(), 0)[1])

    p_doc = sub.add_parser("doctor", help="Prüft ONNX Runtime, Provider, Modell-Cache und FFmpeg.")
    p_doc.set_defaults(func=cmd_doctor)

    p_img = sub.add_parser("image", help="Koloriert ein einzelnes S/W-Bild anhand realistischer Referenzbilder.")
    p_img.add_argument("input", help="Pfad zum S/W-Eingabebild.")
    p_img.add_argument("-o", "--output", help="Pfad für das Ausgabebild.")
    p_img.add_argument("--model", default="", help="Pfad zum .onnx-Modell.")
    p_img.add_argument("--preset", choices=tuple(MODEL_PRESETS.keys()), default="video_fp16")
    p_img.add_argument("--render-factor", type=int, default=21)
    p_img.add_argument("-r", "--ref", action="append", default=[], help="Pfad(e) oder Ordner mit Referenzbildern.")
    p_img.add_argument("--vibrancy", type=float, default=None)
    p_img.add_argument("--ref-strength", type=float, default=None)
    p_img.add_argument("--contrast", type=float, default=1.12)
    p_img.add_argument("--no-auto-params", action="store_true")
    p_img.set_defaults(func=cmd_image)

    p_batch = sub.add_parser(
        "batch-images",
        help="Koloriert mehrere S/W-Bilder oder ganze Bildordner im Batch-Modus.",
    )
    p_batch.add_argument("inputs", nargs="+", help="Bilddateien oder Ordner mit S/W-Bildern.")
    p_batch.add_argument("-o", "--output-dir", default="", help="Zielordner für kolorierte Batch-Bilder.")
    p_batch.add_argument("--suffix", default="_colorized", help="Dateinamen-Suffix (Standard: _colorized).")
    p_batch.add_argument("--model", default="", help="Pfad zum .onnx-Modell.")
    p_batch.add_argument("--preset", choices=tuple(MODEL_PRESETS.keys()), default="video_fp16")
    p_batch.add_argument("--render-factor", type=int, default=21)
    p_batch.add_argument("-r", "--ref", action="append", default=[], help="Pfad(e) oder Ordner mit Referenzbildern.")
    p_batch.add_argument("--vibrancy", type=float, default=None)
    p_batch.add_argument("--ref-strength", type=float, default=None)
    p_batch.add_argument("--contrast", type=float, default=1.12)
    p_batch.add_argument("--no-auto-params", action="store_true")
    p_batch.add_argument("--overwrite", action="store_true", help="Vorhandene Ausgabebilder überschreiben.")
    p_batch.set_defaults(func=cmd_batch_images)

    p_vid = sub.add_parser("video", help="Koloriert eine S/W-Videodatei anhand realistischer Referenzbilder.")
    p_vid.add_argument("input", help="Pfad zum S/W-Eingabevideo.")
    p_vid.add_argument("-o", "--output", help="Pfad für das MP4-Ausgabevideo.")
    p_vid.add_argument("--model", default="", help="Pfad zum .onnx-Modell.")
    p_vid.add_argument("--preset", choices=tuple(MODEL_PRESETS.keys()), default="video_fp16")
    p_vid.add_argument("--render-factor", type=int, default=21)
    p_vid.add_argument("--no-audio", action="store_true", help="Tonspur nicht übernehmen.")
    p_vid.add_argument("-r", "--ref", action="append", default=[], help="Pfad(e) oder Ordner mit Referenzbildern.")
    p_vid.add_argument("--vibrancy", type=float, default=None)
    p_vid.add_argument("--ref-strength", type=float, default=None)
    p_vid.add_argument("--contrast", type=float, default=1.12)
    p_vid.add_argument("--no-auto-params", action="store_true")
    p_vid.add_argument("--overwrite", action="store_true")
    p_vid.set_defaults(func=cmd_video)

    p_fp16 = sub.add_parser("to-fp16", help="Konvertiert ein ONNX-Modell nach FP16.")
    p_fp16.add_argument("input_onnx", help="Pfad zum FP32-.onnx-Quellmodell.")
    p_fp16.add_argument("-o", "--output", help="Pfad für das FP16-.onnx-Ausgabemodell.")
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
    print(f"{APP_NAME} - Systemdiagnose")
    print("=" * 56)
    print(f"Python           : {sys.version.split()[0]}")
    print(f"ONNX Runtime     : {ort_ver}")
    print(f"ORT-Provider     : {providers if providers else 'keine'}")
    print(f"deoldify-onnx    : {repo if repo else DEOLDIFY_ONNX_REPO_URL}")
    print(f"Modell-Ordner    : {MODEL_DIR}")
    print(f"Modell-Download  : {DEOLDIFY_DRIVE_FOLDER_URL}")
    print(f"Referenzformate  : {', '.join(SUPPORTED_REF_EXTENSIONS)}")
    print(f"FFmpeg           : {ffmpeg if ffmpeg else 'nicht gefunden (für Video-Tonspur erforderlich)'}")
    return 0


def cmd_image(args):
    src = Path(args.input).expanduser().resolve()
    if not src.is_file():
        print(f"FEHLER: Bild nicht gefunden: {src}", file=sys.stderr)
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
        f"Gespeichert: {res['output_path']} "
        f"(Referenzen: {res['references_used']}, Provider: {res['providers']})"
    )
    return 0


def cmd_batch_images(args):
    last_pct = [-1]

    def on_prog(pct):
        w = int(pct)
        if w != last_pct[0]:
            last_pct[0] = w
            print(f"\r[Fortschritt] {pct:5.1f}%", end="", flush=True)
            if w >= 100:
                print()

    res = colorize_image_batch(
        args.inputs,
        output_dir=args.output_dir or None,
        suffix=args.suffix,
        overwrite=args.overwrite,
        model_path=args.model or None,
        preset=args.preset,
        render_factor=args.render_factor,
        vibrancy=args.vibrancy,
        contrast=args.contrast,
        reference_paths=args.ref,
        ref_strength=args.ref_strength,
        auto_params=not args.no_auto_params,
        on_status=lambda m: print(f"\n[Status] {m}"),
        on_progress=on_prog,
    )
    if res.get("status") != "done":
        print(f"Beendet mit Status: {res.get('status')}", file=sys.stderr)
        return 1
    print(
        f"\nBatch abgeschlossen: {res['processed']}/{res['total']} Bild(er) gespeichert "
        f"(übersprungen: {res['skipped']}, Ordner: {res['output_dir']}, Referenzen: {res['references_used']})"
    )
    return 0


def cmd_video(args):
    src = Path(args.input).expanduser().resolve()
    if not src.is_file():
        print(f"FEHLER: Video nicht gefunden: {src}", file=sys.stderr)
        return 2
    dst = Path(args.output).expanduser().resolve() if args.output else src.with_name(f"{src.stem}_colorized.mp4")
    if dst.exists() and not args.overwrite:
        print(f"FEHLER: Ausgabedatei existiert bereits: {dst} (nutze --overwrite)", file=sys.stderr)
        return 2

    last_pct = [-1]

    def on_prog(pct):
        w = int(pct)
        if w != last_pct[0]:
            last_pct[0] = w
            print(f"\r[Fortschritt] {pct:5.1f}%", end="", flush=True)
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
        on_status=lambda m: print(f"\n[Status] {m}"),
        on_progress=on_prog,
    )
    if res.get("status") != "done":
        print(f"Beendet mit Status: {res.get('status')}", file=sys.stderr)
        return 1
    print(
        f"\nSaved: {res['output_path']} "
        f"({res['frames']} Bilder @ {res['fps']:.2f} fps, verwendete Referenzen: {res['references_used']})"
    )
    return 0


def cmd_to_fp16(args):
    out = convert_onnx_to_fp16(args.input_onnx, args.output)
    print(f"Konvertiertes FP16-ONNX gespeichert unter: {out}")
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
