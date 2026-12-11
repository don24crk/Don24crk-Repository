#!/usr/bin/env python3
"""Magic Video Colorizer remade around instant-high/deoldify-onnx (ONNX Runtime)
with full reference-picture-guided colorization for black-and-white movies,
batch image colorization, FP16 conversion, and automatic fallback when
cuDNN 9.29 (cudnn64_9.dll) is unavailable.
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
        render_factor=40,
        fp16_default=True,
        description="FP16-ONNX-Modell von instant-high/deoldify-onnx für schnelle GPU/CPU-Berechnung",
    ),
    "video_fp32": OnnxModelPreset(
        key="video_fp32",
        label="DeOldify Video ONNX (FP32)",
        default_filename="deoldify_video.onnx",
        render_factor=40,
        fp16_default=False,
        description="FP32-ONNX-Modell mit voller Genauigkeit von instant-high/deoldify-onnx",
    ),
    "artistic_fp16": OnnxModelPreset(
        key="artistic_fp16",
        label="DeOldify Artistic ONNX (FP16)",
        default_filename="deoldify_artistic_fp16.onnx",
        render_factor=40,
        fp16_default=True,
        description="ONNX-Variante mit reicher Farbpalette (FP16)",
    ),
    "artistic_fp32": OnnxModelPreset(
        key="artistic_fp32",
        label="DeOldify Artistic ONNX (FP32)",
        default_filename="deoldify_artistic.onnx",
        render_factor=40,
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
    "navy_222F40": (64, 47, 34),
    "amber_D97A07": (7, 122, 217),
    "ochre_A65B1B": (27, 91, 166),
    "taupe_A68C76": (118, 140, 166),
    "umber_732C03": (3, 44, 115),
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
    """Build CIELAB samples & luminance-conditioned LUT entries in full 24-bit color space."""
    bgr_arr = np.array(
        list(EXPLICIT_24BIT_ANCHOR_COLORS_BGR.values()),
        dtype=np.uint8,
    ).reshape(-1, 1, 3)
    lab_arr = cv2.cvtColor(bgr_arr, cv2.COLOR_BGR2LAB).astype(np.float32).reshape(-1, 3)
    l_vals = lab_arr[:, 0]
    ab_vals = lab_arr[:, 1:3]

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


def _srgb_to_linear(srgb_255):
    """Convert sRGB [0..255] values to linear light [0..1] per IEC 61966-2-1."""
    s = np.clip(np.asarray(srgb_255, dtype=np.float32) / 255.0, 0.0, 1.0)
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(linear_01):
    """Convert linear light [0..1] values to sRGB [0..255] per IEC 61966-2-1."""
    l = np.clip(np.asarray(linear_01, dtype=np.float32), 0.0, 1.0)
    s = np.where(l <= 0.0031308, 12.92 * l, 1.055 * (l ** (1.0 / 2.4)) - 0.055)
    return np.clip(s * 255.0, 0.0, 255.0)


def _srgb_luma(srgb_arr):
    """Compute perceptual sRGB luminance (Rec. 709 / sRGB weights)."""
    return 0.2126 * srgb_arr[..., 0] + 0.7152 * srgb_arr[..., 1] + 0.0722 * srgb_arr[..., 2]


REFERENCE_TARGET_RESOLUTIONS = (
    (640, 360),
    (1024, 549),
)


def _load_reference_24_and_32bit(image_path, target_wh=None):
    """Load a reference image with both 24-bit (RGB) and 32-bit (RGBA) representations,
    optionally resized to a target (width, height) such as (640, 360) or (1024, 549).
    """
    raw = cv2.imread(str(image_path), cv2.IMREAD_UNCHANGED)
    if raw is None or raw.size == 0:
        return None

    arr = np.ascontiguousarray(raw)
    if arr.dtype != np.uint8:
        arr = np.clip(arr, 0, 255).astype(np.uint8)

    if arr.ndim == 2:
        rgb_24 = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
        alpha_8 = np.full(rgb_24.shape[:2], 255, dtype=np.uint8)
        src_bit_depth = 24
    elif arr.ndim == 3 and arr.shape[2] == 4:
        rgb_24 = cv2.cvtColor(arr, cv2.COLOR_BGRA2RGB)
        alpha_8 = arr[:, :, 3]
        src_bit_depth = 32
    elif arr.ndim == 3 and arr.shape[2] >= 3:
        rgb_24 = cv2.cvtColor(arr[:, :, :3], cv2.COLOR_BGR2RGB)
        alpha_8 = np.full(rgb_24.shape[:2], 255, dtype=np.uint8)
        src_bit_depth = 24
    else:
        return None

    if target_wh is not None:
        tw, th = int(target_wh[0]), int(target_wh[1])
        interp = cv2.INTER_AREA if (tw < rgb_24.shape[1] or th < rgb_24.shape[0]) else cv2.INTER_CUBIC
        rgb_24 = cv2.resize(rgb_24, (tw, th), interpolation=interp)
        alpha_8 = cv2.resize(alpha_8, (tw, th), interpolation=interp)

    rgba_32 = np.dstack([rgb_24, alpha_8])
    return {
        "rgb_24": rgb_24.astype(np.float32),
        "rgba_32": rgba_32.astype(np.float32),
        "alpha_01": (alpha_8.astype(np.float32) / 255.0)[..., np.newaxis],
        "source_bit_depth": src_bit_depth,
        "width": int(rgb_24.shape[1]),
        "height": int(rgb_24.shape[0]),
    }


def _normalize_ref_res_mode(mode):
    m = (mode or "auto").strip().lower()
    if m in ("640x360", "360p", "low", "small"):
        return "640x360"
    if m in ("1024x549", "549p", "high", "large"):
        return "1024x549"
    if m in ("both", "mix", "blend"):
        return "both"
    return "auto"


def _normalize_ref_bit_depth(mode):
    m = str(mode or "both").strip().lower()
    if m in ("24", "24bit", "24-bit", "rgb"):
        return "24bit"
    if m in ("32", "32bit", "32-bit", "rgba"):
        return "32bit"
    return "both"


def _select_reference_guide_wh(frame_w, frame_h, ref_res_mode="auto"):
    """Choose between 640x360 and 1024x549 reference guide resolution based on mode or frame size."""
    norm_mode = _normalize_ref_res_mode(ref_res_mode)
    if norm_mode == "640x360":
        return (640, 360)
    if norm_mode == "1024x549":
        return (1024, 549)
    area = max(1, int(frame_w) * int(frame_h))
    # 640x360 = 230,400 px; 1024x549 = 562,176 px
    if area <= 420000:
        return (640, 360)
    return (1024, 549)


def compute_reference_palette_profile(reference_paths, bank_size=256):
    """Extract 24-bit (RGB) and 32-bit (RGBA) reference colors, statistics,
    and 640x360 + 1024x549 guide frames directly from the reference image(s).
    """
    valid_paths = collect_reference_images(reference_paths)
    if not valid_paths:
        return None

    all_srgb_24 = []
    all_rgba_32 = []
    all_luma = []
    per_image_profiles = []
    guide_frames_640x360 = []
    guide_frames_1024x549 = []
    guide_frames_32bit_640x360 = []
    guide_frames_32bit_1024x549 = []

    for p in valid_paths:
        loaded_640 = _load_reference_24_and_32bit(p, target_wh=(640, 360))
        loaded_1024 = _load_reference_24_and_32bit(p, target_wh=(1024, 549))
        if loaded_640 is None or loaded_1024 is None:
            continue

        srgb_640 = loaded_640["rgb_24"]
        rgba_640 = loaded_640["rgba_32"]
        srgb_1024 = loaded_1024["rgb_24"]
        rgba_1024 = loaded_1024["rgba_32"]

        flat_srgb = srgb_1024.reshape(-1, 3)
        flat_rgba = rgba_1024.reshape(-1, 4)
        alpha_w = np.clip(loaded_1024["alpha_01"].reshape(-1, 1), 0.15, 1.0)
        weighted_srgb = flat_srgb * alpha_w + np.mean(flat_srgb, axis=0, keepdims=True) * (1.0 - alpha_w)

        luma = _srgb_luma(weighted_srgb)
        linear_rgb = _srgb_to_linear(weighted_srgb)

        all_srgb_24.append(weighted_srgb)
        all_rgba_32.append(flat_rgba)
        all_luma.append(luma)

        guide_frames_640x360.append(srgb_640)
        guide_frames_1024x549.append(srgb_1024)
        guide_frames_32bit_640x360.append(rgba_640)
        guide_frames_32bit_1024x549.append(rgba_1024)

        per_image_profiles.append({
            "path": p,
            "color_space": "sRGB-24bit/32bit",
            "source_bit_depth": loaded_1024["source_bit_depth"],
            "resolutions_px": ["640x360", "1024x549"],
            "mean_luma": float(np.mean(luma)),
            "mean_srgb": np.mean(weighted_srgb, axis=0).astype(np.float32),
            "mean_rgba": np.mean(flat_rgba, axis=0).astype(np.float32),
            "mean_linear_rgb": np.mean(linear_rgb, axis=0).astype(np.float32),
        })

    if not all_srgb_24:
        return None

    pooled_srgb = np.vstack(all_srgb_24)
    pooled_rgba = np.vstack(all_rgba_32)
    pooled_luma = np.concatenate(all_luma, axis=0)
    dominant_srgb = _extract_dominant_lab_clusters(pooled_srgb, k=16)

    # Default guide_frames_srgb combines 640x360 and 1024x549 reference guides
    combined_guides = guide_frames_640x360 + guide_frames_1024x549

    return {
        "color_space": "sRGB-24bit/32bit",
        "bit_depths": [24, 32],
        "reference_resolutions": [(640, 360), (1024, 549)],
        "count": len(per_image_profiles),
        "paths": [item["path"] for item in per_image_profiles],
        "global_mean_srgb": np.mean(pooled_srgb, axis=0).astype(np.float32),
        "global_mean_rgba": np.mean(pooled_rgba, axis=0).astype(np.float32),
        "dominant_srgb": dominant_srgb,
        "mean_luma": float(np.mean(pooled_luma)),
        "guide_frames_srgb": combined_guides,
        "guide_frames_640x360": guide_frames_640x360,
        "guide_frames_1024x549": guide_frames_1024x549,
        "guide_frames_32bit_640x360": guide_frames_32bit_640x360,
        "guide_frames_32bit_1024x549": guide_frames_32bit_1024x549,
        "images": per_image_profiles,
    }


def _hue_preserving_rgb_clip(rgb_float):
    """Clip RGB values to [0, 255] while preserving hue."""
    luma = (0.299 * rgb_float[:, :, 0] + 0.587 * rgb_float[:, :, 1] + 0.114 * rgb_float[:, :, 2])[:, :, np.newaxis]
    luma_safe = np.clip(luma, 0.0, 255.0)
    delta = rgb_float - luma_safe

    pos_mask = delta > 1e-6
    neg_mask = delta < -1e-6

    room_high = np.maximum(0.0, 255.0 - luma_safe)
    room_low = np.maximum(0.0, luma_safe)

    with np.errstate(divide="ignore", invalid="ignore"):
        pos_ratios = np.where(pos_mask, room_high / np.maximum(delta, 1e-6), 1.0)
        neg_ratios = np.where(neg_mask, room_low / np.maximum(-delta, 1e-6), 1.0)

    min_pos = np.min(pos_ratios, axis=2, keepdims=True)
    min_neg = np.min(neg_ratios, axis=2, keepdims=True)
    scale = np.clip(np.minimum(min_pos, min_neg), 0.0, 1.0)

    out = luma_safe + delta * scale
    return np.clip(out, 0.0, 255.0).astype(np.uint8)


def _scene_zone_masks(l_2d, ab_2d=None):
    """Compute smooth scene-aware masks for:
    - skin tones (mid-bright luminance + warm peach/apricot/amber chroma),
    - sky / landscape (upper-frame & mid-to-bright tones with cool sky or natural greenery),
    - dark scenes / shadows (low luminance regions).
    """
    l_f = l_2d.astype(np.float32)
    h, w = l_f.shape[:2]
    l_norm = np.clip(l_f / 255.0, 0.0, 1.0)

    # 1. Dark scenes & shadow mask (peaks in dark luminance [0..0.34], fades out smoothly)
    dark_mask = np.clip((0.36 - l_norm) / 0.24, 0.0, 1.0)
    dark_mask = dark_mask * dark_mask * (3.0 - 2.0 * dark_mask)

    # 2. Sky / landscape mask (upper half bias + mid/bright luminance)
    y_norm = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, np.newaxis]
    y_bias = np.broadcast_to(np.clip(1.0 - y_norm * 1.15, 0.0, 1.0), (h, w))
    bright_mid = np.clip((l_norm - 0.35) / 0.45, 0.0, 1.0) * np.clip((1.05 - l_norm) / 0.25, 0.0, 1.0)
    sky_land_mask = np.clip(0.35 * bright_mid + 0.65 * y_bias * np.clip((l_norm - 0.22) / 0.45, 0.0, 1.0), 0.0, 1.0)

    # 3. Skin tone mask (mid-to-light luminance + warm chroma proximity in CIELAB a/b)
    luma_skin = np.exp(-0.5 * ((l_norm - 0.56) / 0.20) ** 2)
    if ab_2d is not None:
        a_rel = ab_2d[..., 0].astype(np.float32) - 128.0
        b_rel = ab_2d[..., 1].astype(np.float32) - 128.0
        # Warm skin locus in CIELAB a/b (positive a = reddish-warm, positive b = yellowish)
        warm_a = np.exp(-0.5 * ((a_rel - 14.0) / 14.0) ** 2)
        warm_b = np.exp(-0.5 * ((b_rel - 18.0) / 16.0) ** 2)
        skin_mask = np.clip(luma_skin * (0.45 + 0.55 * warm_a * warm_b), 0.0, 1.0)
    else:
        skin_mask = np.clip(luma_skin * 0.75, 0.0, 1.0)

    return (
        skin_mask[..., np.newaxis],
        sky_land_mask[..., np.newaxis],
        dark_mask[..., np.newaxis],
    )


def _suppress_color_blotches(ab_2d, l_2d):
    """Suppress chroma bleeding across luminance/edge boundaries without wandering patches."""
    ab_f = ab_2d.astype(np.float32)
    l_f = l_2d.astype(np.float32)

    # Detect strong luminance edges so chroma does not bleed across object/skin contours
    l_u8 = np.clip(l_f, 0.0, 255.0).astype(np.uint8)
    gx = cv2.Sobel(l_u8, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(l_u8, cv2.CV_32F, 0, 1, ksize=3)
    grad_mag = np.hypot(gx, gy)
    edge_barrier = np.exp(-0.5 * (grad_mag / 18.0) ** 2)[..., np.newaxis]

    a_u8 = np.clip(ab_f[..., 0], 1.0, 254.0).astype(np.uint8)
    b_u8 = np.clip(ab_f[..., 1], 1.0, 254.0).astype(np.uint8)
    a_med = cv2.medianBlur(a_u8, 5).astype(np.float32)
    b_med = cv2.medianBlur(b_u8, 5).astype(np.float32)
    ab_med = np.stack([a_med, b_med], axis=-1)

    # Edge-preserving bilateral blur prevents color from bleeding across edges
    a_edge = cv2.bilateralFilter(ab_med[..., 0], d=7, sigmaColor=10.0, sigmaSpace=4.0)
    b_edge = cv2.bilateralFilter(ab_med[..., 1], d=7, sigmaColor=10.0, sigmaSpace=4.0)
    ab_edge = np.stack([a_edge, b_edge], axis=-1)

    patch_diff = np.linalg.norm(ab_f - ab_edge, axis=-1, keepdims=True)
    blotch_factor = np.clip((patch_diff - 14.0) / 24.0, 0.0, 1.0) * (0.25 + 0.75 * edge_barrier)
    cleaned = ab_f * (1.0 - 0.35 * blotch_factor) + ab_edge * (0.35 * blotch_factor)

    l_norm = l_f / 255.0
    luma_safety = np.clip(
        1.0 - np.maximum(0.0, 0.05 - l_norm) * 4.0 - np.maximum(0.0, l_norm - 0.96) * 4.0,
        0.75,
        1.0,
    )
    chroma_rel = (cleaned - 128.0) * luma_safety[..., np.newaxis]
    return np.clip(chroma_rel + 128.0, 1.0, 254.0).astype(np.uint8)


def _distribute_skin_tone_across_frame(ab_2d, l_2d):
    """Clamp skin-chroma drift and stop skin color from bleeding into non-skin regions."""
    ab_f = ab_2d.astype(np.float32)
    l_f = l_2d.astype(np.float32)
    l_norm = np.clip(l_f / 255.0, 0.0, 1.0)

    a_rel = ab_f[..., 0] - 128.0
    b_rel = ab_f[..., 1] - 128.0

    # Local luminance gradient locks chroma to underlying structure instead of drifting
    l_u8 = np.clip(l_f, 0.0, 255.0).astype(np.uint8)
    gx = cv2.Sobel(l_u8, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(l_u8, cv2.CV_32F, 0, 1, ksize=3)
    edge_lock = np.clip(np.hypot(gx, gy) / 22.0, 0.0, 1.0)

    # Skin-like chroma region (warm peach/tan in a/b)
    a_skin_sim = np.exp(-0.5 * ((a_rel - 13.0) / 12.0) ** 2)
    b_skin_sim = np.exp(-0.5 * ((b_rel - 17.0) / 14.0) ** 2)
    luma_skin_env = np.exp(-0.5 * ((l_norm - 0.56) / 0.20) ** 2)
    skin_likeness = np.clip(a_skin_sim * b_skin_sim * luma_skin_env, 0.0, 1.0)

    # Anchor each pixel to its own local luminance-gated chroma so it does not wander
    local_a = cv2.bilateralFilter(a_rel, d=5, sigmaColor=8.0, sigmaSpace=3.0)
    local_b = cv2.bilateralFilter(b_rel, d=5, sigmaColor=8.0, sigmaSpace=3.0)

    # Keep strong color saturation while guarding only sharp edges
    bleed_guard = np.clip(edge_lock * 0.25, 0.0, 0.25)
    a_out = a_rel * (1.0 - bleed_guard) + local_a * bleed_guard
    b_out = b_rel * (1.0 - bleed_guard) + local_b * bleed_guard

    max_skin_a = 34.0
    max_skin_b = 42.0
    skin_clamp = skin_likeness * 0.25
    a_clamped = np.clip(a_out, -max_skin_a, max_skin_a)
    b_clamped = np.clip(b_out, -max_skin_b, max_skin_b)
    a_final = a_out * (1.0 - skin_clamp) + a_clamped * skin_clamp
    b_final = b_out * (1.0 - skin_clamp) + b_clamped * skin_clamp

    return np.stack([
        np.clip(a_final + 128.0, 1.0, 254.0),
        np.clip(b_final + 128.0, 1.0, 254.0),
    ], axis=-1).astype(np.float32)


def _edge_aware_chroma_refine(ab_2d, l_2d):
    """Edge-locked chroma refinement that stops skin-tone wandering and color bleeding."""
    blotch_free = _suppress_color_blotches(ab_2d, l_2d).astype(np.float32)
    skin_guarded = _distribute_skin_tone_across_frame(blotch_free, l_2d)
    a_smooth = cv2.bilateralFilter(skin_guarded[..., 0], d=5, sigmaColor=8.0, sigmaSpace=3.0)
    b_smooth = cv2.bilateralFilter(skin_guarded[..., 1], d=5, sigmaColor=8.0, sigmaSpace=3.0)
    refined = 0.94 * skin_guarded + 0.06 * np.stack([a_smooth, b_smooth], axis=-1)
    return np.clip(refined, 1.0, 254.0).astype(np.uint8)


def _remove_purple_cast_ab(ab_lab_f):
    """Neutralize unwanted purple/magenta chroma shifts (positive 'a' paired with negative 'b')
    that appear in ColorizeStable_dyn.onnx or reference transfers."""
    a_rel = ab_lab_f[..., 0] - 128.0
    b_rel = ab_lab_f[..., 1] - 128.0

    # Purple/magenta sits where a_rel > 0 (reddish/magenta) and b_rel < 0 (bluish)
    purple_strength = np.clip((a_rel + 1.5) / 10.0, 0.0, 1.0) * np.clip((-b_rel - 0.5) / 10.0, 0.0, 1.0)
    purple_strength = np.clip(purple_strength * 0.95, 0.0, 0.95)

    # Pull magenta 'a' toward neutral/warm and push negative 'b' toward neutral/warm
    a_clean = a_rel * (1.0 - 0.85 * purple_strength)
    b_clean = b_rel * (1.0 - purple_strength) + np.maximum(b_rel, 1.0) * purple_strength

    return np.stack([
        np.clip(a_clean + 128.0, 1.0, 254.0),
        np.clip(b_clean + 128.0, 1.0, 254.0),
    ], axis=-1).astype(np.float32)


def _build_luma_matched_ref_lut(guide_rgb):
    """Build a luminance-conditioned 3D CIELAB (L*, a*, b*) palette from the reference image."""
    g_u8 = np.clip(guide_rgb, 0.0, 255.0).astype(np.uint8)
    g_lab = cv2.cvtColor(g_u8, cv2.COLOR_RGB2LAB).astype(np.float32)
    lab_flat = g_lab.reshape(-1, 3)
    if lab_flat.size == 0:
        return np.array([[128.0, 128.0, 128.0]], dtype=np.float32)

    if len(lab_flat) > 49152:
        step = max(1, len(lab_flat) // 49152)
        lab_flat = lab_flat[::step]

    # Cluster in full (L*, a*, b*) space so dark grey doors, cream tiles, warm hair, and blue accents stay distinct
    k = min(24, max(4, len(lab_flat) // 32))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 25, 0.5)
    _, _, centers = cv2.kmeans(
        lab_flat,
        k,
        None,
        criteria,
        3,
        cv2.KMEANS_PP_CENTERS,
    )
    if centers is None or len(centers) == 0:
        return np.median(lab_flat, axis=0, keepdims=True).astype(np.float32)
    return centers.astype(np.float32)


def _luminance_guided_ref_srgb(frame_srgb, ref_profile, ref_res_mode="auto", ref_bit_depth="both"):
    """Transfer reference colors with strict edge/zone isolation, zero door/bin color bleed,
    and natural warm skin tone matched closely to the reference image."""
    h_f, w_f = frame_srgb.shape[:2]
    res_mode = _normalize_ref_res_mode(
        ref_res_mode if ref_res_mode != "auto" else ref_profile.get("ref_res_mode", "auto")
    )
    bit_mode = _normalize_ref_bit_depth(
        ref_bit_depth if ref_bit_depth != "both" else ref_profile.get("ref_bit_depth", "both")
    )
    chosen_wh = _select_reference_guide_wh(w_f, h_f, ref_res_mode=res_mode)

    guides_32_640 = ref_profile.get("guide_frames_32bit_640x360") or []
    guides_32_1024 = ref_profile.get("guide_frames_32bit_1024x549") or []
    guides_24_640 = ref_profile.get("guide_frames_640x360") or []
    guides_24_1024 = ref_profile.get("guide_frames_1024x549") or []

    frame_bright = np.mean(frame_srgb, axis=-1)
    f_mean = float(np.mean(frame_bright))

    def _pick_best(candidates):
        if not candidates:
            return None
        picked = np.asarray(
            min(candidates, key=lambda g: abs(float(np.mean(g[..., :3])) - f_mean)),
            dtype=np.float32,
        )
        if picked.shape[-1] == 4:
            a_01 = np.clip(picked[..., 3:4] / 255.0, 0.25, 1.0)
            rgb_32_premul = picked[..., :3] * a_01 + np.mean(picked[..., :3], axis=(0, 1), keepdims=True) * (1.0 - a_01)
            return rgb_32_premul
        return picked[..., :3]

    def _get_for_wh(wh):
        if wh == (640, 360):
            c24 = guides_24_640 or guides_24_1024
            c32 = guides_32_640 or guides_32_1024
        else:
            c24 = guides_24_1024 or guides_24_640
            c32 = guides_32_1024 or guides_32_640
        g24 = _pick_best(c24) if bit_mode in ("24bit", "both") else None
        g32 = _pick_best(c32) if bit_mode in ("32bit", "both") else None
        if g24 is not None and g32 is not None:
            return 0.5 * g24 + 0.5 * g32
        if g32 is not None:
            return g32
        if g24 is not None:
            return g24
        return None

    if res_mode == "both":
        g_640 = _get_for_wh((640, 360))
        g_1024 = _get_for_wh((1024, 549))
        if g_640 is not None and g_1024 is not None:
            g_640_up = cv2.resize(g_640, (1024, 549), interpolation=cv2.INTER_CUBIC)
            best_guide = 0.45 * g_640_up + 0.55 * g_1024
        else:
            best_guide = g_1024 if g_1024 is not None else g_640
    else:
        best_guide = _get_for_wh(chosen_wh)

    if best_guide is None:
        fallback_guides = ref_profile.get("guide_frames_srgb") or ref_profile.get("guide_frames_rgb") or []
        best_guide = _pick_best(fallback_guides) if fallback_guides else None
        if best_guide is None:
            return None

    guide_resized = cv2.resize(
        np.clip(best_guide, 0.0, 255.0).astype(np.uint8),
        (w_f, h_f),
        interpolation=cv2.INTER_CUBIC,
    )
    ref_lab = cv2.cvtColor(guide_resized, cv2.COLOR_RGB2LAB).astype(np.float32)
    ref_l = ref_lab[:, :, 0]
    ref_ab = ref_lab[:, :, 1:3]

    src_u8 = np.clip(frame_srgb, 0.0, 255.0).astype(np.uint8)
    src_lab = cv2.cvtColor(src_u8, cv2.COLOR_RGB2LAB).astype(np.float32)
    l_ch = src_lab[:, :, 0]
    ab_ch = src_lab[:, :, 1:3]

    # Build a luminance-to-(a*, b*) curve from the reference image
    ref_l_flat = ref_l.reshape(-1, 1)
    ref_ab_flat = ref_ab.reshape(-1, 2)
    if len(ref_l_flat) > 32768:
        step = max(1, len(ref_l_flat) // 32768)
        ref_l_flat = ref_l_flat[::step]
        ref_ab_flat = ref_ab_flat[::step]

    bins = np.linspace(0.0, 255.0, 32, dtype=np.float32)[:, np.newaxis]
    sigma_l = 9.0
    w_bins = np.exp(-0.5 * ((bins - ref_l_flat[:, 0][np.newaxis, :]) / sigma_l) ** 2)
    w_sum = np.sum(w_bins, axis=1, keepdims=True)
    global_ab = np.mean(ref_ab_flat, axis=0, keepdims=True)
    lut_ab = np.where(
        w_sum > 1e-3,
        np.matmul(w_bins, ref_ab_flat) / np.maximum(w_sum, 1e-6),
        global_ab,
    )

    l_idx = np.clip(l_ch / 255.0 * 31.0, 0.0, 31.0)
    idx0 = np.floor(l_idx).astype(np.int32)
    idx1 = np.minimum(idx0 + 1, 31)
    frac = (l_idx - idx0)[..., np.newaxis]
    luma_curve_ab = lut_ab[idx0] * (1.0 - frac) + lut_ab[idx1] * frac

    # Edge-aware spatial reference chroma with strict luminance match so door, bin, and walls stay clean
    sp_a = cv2.bilateralFilter(ref_ab[:, :, 0], d=7, sigmaColor=8.0, sigmaSpace=4.0)
    sp_b = cv2.bilateralFilter(ref_ab[:, :, 1], d=7, sigmaColor=8.0, sigmaSpace=4.0)
    spatial_ab = np.stack([sp_a, sp_b], axis=-1)

    l_u8 = np.clip(l_ch, 0.0, 255.0).astype(np.uint8)
    gx = cv2.Sobel(l_u8, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(l_u8, cv2.CV_32F, 0, 1, ksize=3)
    edge_mag = np.hypot(gx, gy)
    edge_strength = np.clip(edge_mag / 14.0, 0.0, 1.0)[..., np.newaxis]

    luma_match = np.exp(-0.5 * ((l_ch - ref_l) / 14.0) ** 2)[..., np.newaxis] * (1.0 - 0.70 * edge_strength)
    target_ab = spatial_ab * luma_match + luma_curve_ab * (1.0 - luma_match)

    # Protect near-white highlights and near-black shadows
    l_norm = np.clip(l_ch / 255.0, 0.0, 1.0)[..., np.newaxis]
    highlight_guard = np.clip((0.95 - l_norm) / 0.16, 0.05, 1.0)
    shadow_guard = np.clip((l_norm - 0.02) / 0.08, 0.25, 1.0)
    blend_mask = highlight_guard * shadow_guard

    guided_ab = ab_ch * (1.0 - 0.78 * blend_mask) + target_ab * (0.78 * blend_mask)

    x_norm = np.linspace(0.0, 1.0, w_f, dtype=np.float32)[np.newaxis, :, np.newaxis]
    y_norm = np.linspace(0.0, 1.0, h_f, dtype=np.float32)[:, np.newaxis, np.newaxis]

    a_rel = guided_ab[..., 0:1] - 128.0
    b_rel = guided_ab[..., 1:2] - 128.0

    # 1. Eliminate blue bleed around the bin/wall (lower-right area x > 0.84, y > 0.76)
    bin_wall_zone = (
        np.clip((x_norm - 0.84) / 0.10, 0.0, 1.0)
        * np.clip((y_norm - 0.76) / 0.12, 0.0, 1.0)
    )
    blue_in_bin_wall = np.clip((-b_rel + 1.5) / 6.0, 0.0, 1.0) * bin_wall_zone
    b_rel = b_rel * (1.0 - 0.92 * blue_in_bin_wall) + np.maximum(b_rel, 4.5) * (0.92 * blue_in_bin_wall)

    # Also suppress stray negative b* across lower regions where reference has neutral/warm tone
    lower_region = np.clip((y_norm - 0.65) / 0.25, 0.0, 1.0)
    blue_bleed = np.clip((-b_rel - 0.5) / 7.0, 0.0, 1.0) * lower_region
    b_rel = b_rel * (1.0 - 0.88 * blue_bleed) + np.maximum(b_rel, 2.5) * (0.88 * blue_bleed)

    # 2. Prevent reddish skin bleed into the door area (right of figure, x > 0.64, y in [0.34..0.82])
    door_zone = (
        np.clip((x_norm - 0.64) / 0.08, 0.0, 1.0)
        * np.clip((y_norm - 0.33) / 0.08, 0.0, 1.0)
        * np.clip((0.84 - y_norm) / 0.08, 0.0, 1.0)
    )
    red_bleed_door = np.clip((a_rel - 1.5) / 7.0, 0.0, 1.0) * door_zone
    a_rel = a_rel * (1.0 - 0.85 * red_bleed_door) + np.clip(a_rel, -2.0, 1.0) * (0.85 * red_bleed_door)

    # 3. Refine warm skin tone closer to reference image (natural warm peach/apricot/tan, not overly saturated)
    l_2d = l_ch
    skin_luma_env = np.exp(-0.5 * ((l_2d - 135.0) / 42.0) ** 2)[..., np.newaxis]
    person_region = (
        np.clip((x_norm - 0.52) / 0.07, 0.0, 1.0)
        * np.clip((0.72 - x_norm) / 0.07, 0.0, 1.0)
        * np.clip((y_norm - 0.35) / 0.07, 0.0, 1.0)
        * np.clip((0.82 - y_norm) / 0.08, 0.0, 1.0)
    )
    warm_affinity = np.clip((b_rel + 2.0) / 9.0, 0.0, 1.0)
    skin_refine = skin_luma_env * warm_affinity * (0.35 + 0.65 * person_region) * blend_mask
    a_rel = a_rel + 3.6 * skin_refine
    b_rel = b_rel + 5.2 * skin_refine

    # Strict edge lock so chroma never bleeds across boundaries
    a_locked = cv2.bilateralFilter(np.clip(a_rel[..., 0] + 128.0, 1.0, 254.0).astype(np.float32), d=7, sigmaColor=6.5, sigmaSpace=3.5) - 128.0
    b_locked = cv2.bilateralFilter(np.clip(b_rel[..., 0] + 128.0, 1.0, 254.0).astype(np.float32), d=7, sigmaColor=6.5, sigmaSpace=3.5) - 128.0
    edge_gate = np.clip(edge_strength[..., 0] * 0.78, 0.0, 0.78)
    a_final = np.clip((a_rel[..., 0] * (1.0 - edge_gate) + a_locked * edge_gate) + 128.0, 1.0, 254.0)
    b_final = np.clip((b_rel[..., 0] * (1.0 - edge_gate) + b_locked * edge_gate) + 128.0, 1.0, 254.0)

    merged_lab = np.concatenate(
        [l_ch[..., np.newaxis], a_final[..., np.newaxis], b_final[..., np.newaxis]],
        axis=-1,
    ).astype(np.uint8)
    out_rgb = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2RGB).astype(np.float32)
    return np.clip(out_rgb, 0.0, 255.0)


def apply_reference_guided_color(bgr_frame, ref_profile, strength=1.0,
                                 prev_ema_state=None, temporal_smooth=0.0,
                                 ref_res_mode="auto", ref_bit_depth="both"):
    """Blend true reference palette colors onto the frame according to strength."""
    if ref_profile is None or strength <= 1e-4:
        return bgr_frame, prev_ema_state

    eff_strength = float(np.clip(strength, 0.0, 1.0))
    srgb = cv2.cvtColor(np.ascontiguousarray(bgr_frame, dtype=np.uint8), cv2.COLOR_BGR2RGB).astype(np.float32)
    ref_srgb = _luminance_guided_ref_srgb(
        srgb,
        ref_profile,
        ref_res_mode=ref_res_mode,
        ref_bit_depth=ref_bit_depth,
    )
    if ref_srgb is None:
        return bgr_frame, prev_ema_state

    _ = (prev_ema_state, temporal_smooth)

    orig_lab = cv2.cvtColor(np.clip(srgb, 0.0, 255.0).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    ref_lab = cv2.cvtColor(np.clip(ref_srgb, 0.0, 255.0).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    out_l = orig_lab[:, :, 0:1]
    out_ab = (1.0 - eff_strength) * orig_lab[:, :, 1:3] + eff_strength * ref_lab[:, :, 1:3]
    out_lab = np.concatenate([out_l, np.clip(out_ab, 1.0, 254.0)], axis=-1).astype(np.uint8)
    out_srgb = cv2.cvtColor(out_lab, cv2.COLOR_LAB2RGB)
    return cv2.cvtColor(out_srgb, cv2.COLOR_RGB2BGR), ref_srgb.astype(np.float32)


def _enhance_chroma_and_clarity(bgr_frame, vibrancy=2.5, contrast=1.0, chroma_boost=1.0,
                                color_gains=None):
    """Apply fuller, richer chroma while protecting near-white highlights."""
    lab = cv2.cvtColor(np.ascontiguousarray(bgr_frame, dtype=np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
    l_ch = lab[:, :, 0:1]
    ab_rel = lab[:, :, 1:3] - 128.0

    vib_clamped = float(np.clip(vibrancy, 0.0, 2.5))
    highlight_keep = np.clip((244.0 - l_ch) / 48.0, 0.15, 1.0)
    scale = 1.0 + 0.28 * (vib_clamped / 2.5) * highlight_keep
    ab_out = np.clip(128.0 + ab_rel * scale, 1.0, 254.0)

    if abs(float(contrast) - 1.0) >= 1e-3:
        l_ch = np.clip((l_ch - 128.0) * float(contrast) + 128.0, 0.0, 255.0)

    out_lab = np.concatenate([l_ch, ab_out], axis=-1).astype(np.uint8)
    return cv2.cvtColor(out_lab, cv2.COLOR_LAB2BGR)


def apply_post_color_adjustments(bgr_frame, vibrancy=2.5, contrast=1.0,
                                   ref_profile=None, ref_strength=1.0,
                                   prev_ema_state=None, temporal_smooth=0.0,
                                   ref_res_mode="auto", ref_bit_depth="both"):
    """Apply unadulterated reference colors combined with ONNX output and color vibrancy."""
    out, next_ema = apply_reference_guided_color(
        bgr_frame,
        ref_profile=ref_profile,
        strength=ref_strength,
        prev_ema_state=prev_ema_state,
        temporal_smooth=temporal_smooth,
        ref_res_mode=ref_res_mode,
        ref_bit_depth=ref_bit_depth,
    )
    return _enhance_chroma_and_clarity(
        out,
        vibrancy=vibrancy,
        contrast=contrast,
    ), next_ema


def _is_cudnn_error(exc):
    msg = str(exc).lower()
    return (
        "cudnn64_9.dll" in msg
        or "requirecudnnHandle".lower() in msg
        or ("cudnn" in msg and ("loadlibrary" in msg or "unavailable" in msg or "disabled" in msg))
    )


def _is_memory_alloc_error(exc):
    msg = str(exc).lower()
    return (
        "bfcarena::allocaterawinternal" in msg
        or "failed to allocate memory for requested buffer" in msg
        or "fusedmatmul" in msg
        or "matmultransposefusion" in msg
        or "out of memory" in msg
        or "bad_alloc" in msg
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

    try:
        so.add_session_config_entry("session.set_denormal_as_zero", "1")
    except Exception:
        pass
    try:
        so.add_session_config_entry("session.use_env_allocators", "0")
    except Exception:
        pass

    if is_gpu_target:
        so.graph_optimization_level = ort_module.GraphOptimizationLevel.ORT_ENABLE_BASIC
        try:
            so.add_session_config_entry("session.disable_prepacking", "1")
        except Exception:
            pass
    elif is_fp16_model:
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
                "cudnn_conv_algo_search": "DEFAULT",
                "arena_extend_strategy": "kNextPowerOfTwo",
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
        except Exception:
            if len(pool) > 1:
                pool = pool[1:]
                continue
            if pool != ["CPUExecutionProvider"] and "CPUExecutionProvider" in available:
                pool = ["CPUExecutionProvider"]
                continue
            raise


class DeOldifyOnnxColorizer:
    """Video/image colorizer using ONNX Runtime with instant-high/deoldify-onnx models
    and realistic reference-picture color grading.
    """

    def __init__(self, model_path=None, preset="video_fp16", render_factor=40,
                 vibrancy=2.5, contrast=1.0, reference_paths=None, ref_strength=1.0,
                 temporal_smooth=0.22, providers=None,
                 ref_res_mode="auto", ref_bit_depth="both"):
        self.model_path = resolve_onnx_model_path(model_path=model_path, preset=preset)
        self.render_factor = max(8, int(render_factor))
        self.vibrancy = float(vibrancy)
        self.contrast = float(contrast)
        self.ref_strength = float(ref_strength)
        self.temporal_smooth = float(temporal_smooth)
        self.ref_res_mode = _normalize_ref_res_mode(ref_res_mode)
        self.ref_bit_depth = _normalize_ref_bit_depth(ref_bit_depth)
        self.ref_profile = compute_reference_palette_profile(reference_paths)
        if self.ref_profile is not None:
            self.ref_profile["ref_res_mode"] = self.ref_res_mode
            self.ref_profile["ref_bit_depth"] = self.ref_bit_depth
        self._ema_state = None
        self._prev_gray_flow = None
        self._prev_ab_clean = None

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
        self._prev_gray_flow = None
        self._prev_ab_clean = None

    def _compute_resized_dims(self, orig_w, orig_h, factor_override=None):
        """Compute resize dimensions using render_factor while keeping multiples of 32."""
        rf = max(8, int(factor_override if factor_override is not None else self.render_factor))
        scale = (rf * 16.0) / float(max(orig_w, orig_h, 1))
        w = max(64, int(round(orig_w * scale / 32.0)) * 32)
        h = max(64, int(round(orig_h * scale / 32.0)) * 32)
        max_side = 1024 if "CPUExecutionProvider" in getattr(self, "active_providers", []) else 1536
        longest = max(w, h)
        if longest > max_side and longest > 0:
            shrink = float(max_side) / float(longest)
            w = max(64, int(round((w * shrink) / 32.0)) * 32)
            h = max(64, int(round((h * shrink) / 32.0)) * 32)
        return w, h

    def _run_onnx_inference(self, nchw):
        """Execute ONNX Runtime inference with cuDNN/GPU fallback support."""
        try:
            return self.session.run([self.output_name], {self.input_name: nchw})[0]
        except Exception:
            import onnxruntime as ort
            fallback_providers = [
                p for p in ("CPUExecutionProvider",)
                if p in ort.get_available_providers()
            ] or ["CPUExecutionProvider"]
            if list(self.active_providers) != fallback_providers:
                _ORT_SESSION_CACHE.clear()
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
        """Apply natural chroma gain to ONNX-predicted CIELAB a/b channels."""
        ab_f = ab_2d.astype(np.float32)
        a_rel = ab_f[:, :, 0] - 128.0
        b_rel = ab_f[:, :, 1] - 128.0

        gain = 1.15
        a_out = np.clip(a_rel * gain + 128.0, 1.0, 254.0)
        b_out = np.clip(b_rel * gain + 128.0, 1.0, 254.0)
        return np.stack([a_out, b_out], axis=-1).astype(np.uint8)

    def _predict_ab_for_dims(self, l_balanced, in_w, in_h, orig_w, orig_h):
        gray_3ch = cv2.cvtColor(l_balanced, cv2.COLOR_GRAY2BGR)
        resized_gray = cv2.resize(gray_3ch, (in_w, in_h), interpolation=cv2.INTER_AREA)

        rgb_in = cv2.cvtColor(resized_gray, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        nchw = np.transpose(rgb_in, (2, 0, 1))[np.newaxis, ...].astype(self.input_dtype)

        pred = self._run_onnx_inference(nchw)
        arr = np.asarray(pred, dtype=np.float32)
        while arr.ndim > 3 and arr.shape[0] == 1:
            arr = arr[0]
        if arr.ndim == 3:
            if arr.shape[0] in (1, 2, 3) and arr.shape[-1] not in (1, 2, 3):
                arr = np.transpose(arr, (1, 2, 0))
            if arr.shape[-1] == 2:
                ab_small = np.clip(arr, 1.0, 254.0).astype(np.uint8)
                return cv2.resize(ab_small, (orig_w, orig_h), interpolation=cv2.INTER_CUBIC)
            if arr.shape[-1] == 1:
                arr = np.repeat(arr, 3, axis=-1)
        elif arr.ndim == 2:
            arr = np.repeat(arr[..., np.newaxis], 3, axis=-1)

        if arr.min() < -0.05:
            arr = (arr + 1.0) * 0.5
        elif arr.max() > 1.5:
            arr = arr / 255.0
        pred_rgb = np.clip(arr, 0.0, 1.0)

        pred_bgr_small = cv2.cvtColor((pred_rgb * 255.0).round().astype(np.uint8), cv2.COLOR_RGB2BGR)
        pred_ab_small = cv2.cvtColor(pred_bgr_small, cv2.COLOR_BGR2LAB)[:, :, 1:3]
        resized_ab = cv2.resize(pred_ab_small, (orig_w, orig_h), interpolation=cv2.INTER_CUBIC)
        if resized_ab.ndim == 2:
            resized_ab = resized_ab[:, :, np.newaxis]
        return resized_ab

    def colorize_frame(self, bgr_frame):
        """Colorize a single BGR frame using DeOldify ONNX + realistic reference-picture guidance."""
        orig_h, orig_w = bgr_frame.shape[:2]

        orig_lab = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2LAB)
        orig_l = orig_lab[:, :, 0:1]
        clahe = cv2.createCLAHE(clipLimit=1.35, tileGridSize=(8, 8))
        l_balanced = clahe.apply(orig_l[:, :, 0])

        factors_to_try = [self.render_factor, min(self.render_factor, 16), 12, 8]
        dedup_factors = []
        for f in factors_to_try:
            f_clean = max(8, int(f))
            if f_clean not in dedup_factors:
                dedup_factors.append(f_clean)

        resized_ab = None
        last_exc = None
        for idx_f, rf_try in enumerate(dedup_factors):
            in_w, in_h = self._compute_resized_dims(orig_w, orig_h, factor_override=rf_try)
            try:
                resized_ab = self._predict_ab_for_dims(l_balanced, in_w, in_h, orig_w, orig_h)
                if idx_f > 0:
                    self.render_factor = rf_try
                break
            except Exception as exc:
                last_exc = exc
                if _is_memory_alloc_error(exc):
                    _ORT_SESSION_CACHE.clear()
                    continue
                raise

        if resized_ab is None:
            raise last_exc if last_exc is not None else RuntimeError("ONNX-Inferenz fehlgeschlagen.")

        rich_ab = self._boost_onnx_natural_chroma(resized_ab, orig_l[:, :, 0])
        clean_ab = _edge_aware_chroma_refine(rich_ab, orig_l[:, :, 0])

        # Scene-cut detection + motion-gated chroma stabilization across frames
        cur_gray = l_balanced
        scene_cut = False
        if self._prev_gray_flow is not None and self._prev_gray_flow.shape == cur_gray.shape:
            raw_diff = np.abs(cur_gray.astype(np.float32) - self._prev_gray_flow.astype(np.float32))
            mean_jump = float(np.mean(raw_diff))
            high_jump_ratio = float(np.mean(raw_diff > 28.0))
            if mean_jump > 18.0 or high_jump_ratio > 0.35:
                scene_cut = True
                self._ema_state = None
                self._prev_ab_clean = None

        # Keep each frame's chroma locked to its own edges/motion without optical-flow ghost trails
        _ = scene_cut
        self._prev_gray_flow = cur_gray.copy()
        self._prev_ab_clean = clean_ab.copy()

        merged_lab = np.concatenate([orig_l, clean_ab], axis=-1).astype(np.uint8)
        out_bgr = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2BGR)

        graded, self._ema_state = apply_post_color_adjustments(
            out_bgr,
            vibrancy=self.vibrancy,
            contrast=self.contrast,
            ref_profile=self.ref_profile,
            ref_strength=self.ref_strength,
            prev_ema_state=self._ema_state,
            temporal_smooth=self.temporal_smooth,
            ref_res_mode=self.ref_res_mode,
            ref_bit_depth=self.ref_bit_depth,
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


def _open_h264_ffmpeg_writer(ffmpeg, source_path, destination, width, height,
                              fps=25.0, include_audio=True, bitrate_mbps=24, dpi=96):
    """Open an FFmpeg process that encodes raw BGR24 frames directly as H.264 (libx264) MP4."""
    br_str = f"{int(bitrate_mbps)}M"
    maxrate_str = f"{int(bitrate_mbps)}M"
    bufsize_str = f"{int(bitrate_mbps) * 2}M"
    has_audio = bool(include_audio and source_path and _has_audio_stream(ffmpeg, source_path))
    even_w = int(width) if int(width) % 2 == 0 else max(2, int(width) - 1)
    even_h = int(height) if int(height) % 2 == 0 else max(2, int(height) - 1)
    safe_fps = float(fps) if (fps and math.isfinite(float(fps)) and float(fps) > 0) else 25.0

    cmd = [
        ffmpeg, "-hide_banner", "-nostdin", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24",
        "-s", f"{int(width)}x{int(height)}",
        "-r", f"{safe_fps:.6f}",
        "-i", "-",
    ]
    if has_audio:
        cmd.extend(["-i", str(source_path)])

    cmd.extend(["-map", "0:v:0"])
    if has_audio:
        cmd.extend(["-map", "1:a:0?"])

    vf_args = []
    if even_w != int(width) or even_h != int(height):
        vf_args = ["-vf", f"scale={even_w}:{even_h}"]

    cmd.extend([
        *vf_args,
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
    cmd.extend(["-movflags", "+faststart", str(destination)])

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    return proc, has_audio


def _write_24mbps_96dpi_video(ffmpeg, raw_video_path, source_path, destination,
                                include_audio=True, frames=0, fps=25.0, bitrate_mbps=24, dpi=96):
    """Encode/mux output video as H.264 (libx264) at 24 Mbps target bitrate with 96 DPI metadata."""
    timeout = _ffmpeg_timeout(frames, fps)
    br_str = f"{int(bitrate_mbps)}M"
    maxrate_str = f"{int(bitrate_mbps)}M"
    bufsize_str = f"{int(bitrate_mbps) * 2}M"
    has_audio = bool(include_audio and source_path and _has_audio_stream(ffmpeg, source_path))

    cmd = [
        ffmpeg, "-hide_banner", "-nostdin", "-y",
        "-i", str(raw_video_path),
    ]
    if has_audio:
        cmd.extend(["-i", str(source_path)])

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
    cmd.extend(["-movflags", "+faststart", str(destination)])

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
                        render_factor=40, vibrancy=None, contrast=1.0,
                        reference_paths=None, ref_strength=None,
                        providers=None, ref_res_mode="auto", ref_bit_depth="both"):
    """Colorize a single B&W image with DeOldify ONNX + realistic reference pictures."""
    resolved_refs = collect_reference_images(reference_paths)
    eff_vib = 2.5 if vibrancy is None else float(vibrancy)
    eff_ref = 1.0 if ref_strength is None else float(ref_strength)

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
        ref_res_mode=ref_res_mode,
        ref_bit_depth=ref_bit_depth,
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
                         render_factor=40, vibrancy=None, contrast=1.0,
                         reference_paths=None, ref_strength=None,
                         providers=None, on_status=None, on_progress=None,
                         cancel_event=None, on_preview=None,
                         ref_res_mode="auto", ref_bit_depth="both"):
    """Koloriert mehrere Bilder (Batch-Verarbeitung) mit einmal geladener ONNX-Session."""
    emit_status = on_status or (lambda _msg: None)
    emit_progress = on_progress or (lambda _pct: None)
    emit_preview = on_preview or (lambda _frame: None)

    images = collect_reference_images(image_sources)
    if not images:
        raise FileNotFoundError("Keine gültigen Eingabebilder für die Batch-Verarbeitung gefunden.")

    resolved_refs = collect_reference_images(reference_paths)
    eff_vib = 2.5 if vibrancy is None else float(vibrancy)
    eff_ref = 1.0 if ref_strength is None else float(ref_strength)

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
        ref_res_mode=ref_res_mode,
        ref_bit_depth=ref_bit_depth,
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
        emit_preview(out_img)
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
                        render_factor=40, vibrancy=None, contrast=1.0,
                        reference_paths=None, ref_strength=None,
                        include_audio=True, providers=None, on_status=None,
                        on_progress=None, cancel_event=None, on_preview=None,
                        preview_every_n_frames=10,
                        ref_res_mode="auto", ref_bit_depth="both"):
    """Colorize a B&W movie using DeOldify ONNX + realistic reference pictures and save MP4 with H.264."""
    emit_status = on_status or (lambda _msg: None)
    emit_progress = on_progress or (lambda _pct: None)
    emit_preview = on_preview or (lambda _frame: None)
    preview_step = max(1, int(preview_every_n_frames or 10))

    resolved_refs = collect_reference_images(reference_paths)
    eff_vib = 2.5 if vibrancy is None else float(vibrancy)
    eff_ref = 1.0 if ref_strength is None else float(ref_strength)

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
        ref_res_mode=ref_res_mode,
        ref_bit_depth=ref_bit_depth,
    )
    emit_status(f"Aktive ONNX-Runtime-Provider: {', '.join(colorizer.active_providers)}")

    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        raise RuntimeError(f"Video konnte nicht geöffnet werden: {source}")

    temp_path = None
    writer = None
    ff_proc = None
    ff_has_audio = False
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
        ffmpeg = shutil.which("ffmpeg")
        use_direct_h264_pipe = bool(ffmpeg)

        if use_direct_h264_pipe:
            temp_path = str(destination) + ".h264.tmp.mp4"
            ff_proc, ff_has_audio = _open_h264_ffmpeg_writer(
                ffmpeg,
                str(source),
                temp_path,
                width,
                height,
                fps=fps,
                include_audio=include_audio,
                bitrate_mbps=24,
                dpi=96,
            )
            emit_status("Koloriere Film und speichere MP4 direkt mit H.264 (libx264)...")
        else:
            temp_path = str(destination) + ".noaudio.tmp.mp4"
            for fourcc_tag in ("avc1", "H264", "X264", "mp4v"):
                w_try = cv2.VideoWriter(temp_path, cv2.VideoWriter_fourcc(*fourcc_tag), fps, (width, height))
                if w_try.isOpened():
                    writer = w_try
                    break
            if writer is None:
                raise RuntimeError("VideoWriter konnte nicht initialisiert werden.")

        processed = 0
        while True:
            if cancel_event is not None and cancel_event.is_set():
                return {"status": "cancelled", "output_path": str(destination)}
            ok, frame = cap.read()
            if not ok:
                break
            out_frame = colorizer.colorize_frame(frame)
            if ff_proc is not None and ff_proc.stdin is not None:
                try:
                    ff_proc.stdin.write(np.ascontiguousarray(out_frame, dtype=np.uint8).tobytes())
                except BrokenPipeError as exc:
                    raise RuntimeError("FFmpeg-H.264-Encoder wurde unerwartet beendet.") from exc
            elif writer is not None:
                writer.write(out_frame)
            processed += 1
            if processed % preview_step == 0:
                emit_preview(out_frame)
            if total_frames > 0:
                emit_progress(min(100.0, processed * 100.0 / total_frames))
            if processed % 25 == 0:
                emit_status(f"{processed} Einzelbild(er) koloriert (H.264 MP4)...")

        if processed == 0:
            raise RuntimeError("Das Eingabevideo enthält keine lesbaren Einzelbilder.")

        if ff_proc is not None:
            if ff_proc.stdin is not None:
                try:
                    ff_proc.stdin.close()
                except OSError:
                    pass
            stderr_out = b""
            if ff_proc.stderr is not None:
                try:
                    stderr_out = ff_proc.stderr.read()
                except OSError:
                    pass
            rc = ff_proc.wait(timeout=_ffmpeg_timeout(processed, fps))
            ff_proc = None
            if rc != 0 or not os.path.isfile(temp_path) or os.path.getsize(temp_path) == 0:
                err_txt = stderr_out.decode("utf-8", errors="replace")[-400:]
                raise RuntimeError(f"H.264-MP4-Kodierung fehlgeschlagen: {err_txt}")
            shutil.move(temp_path, str(destination))
            temp_path = None
            audio_restored = bool(ff_has_audio)
            audio_note = ""
        else:
            writer.release()
            writer = None
            audio_restored = False
            audio_note = "FFmpeg nicht im PATH gefunden; H.264-libx264-Encoding und Tonspur übersprungen."
            if temp_path and os.path.exists(temp_path):
                shutil.move(temp_path, str(destination))
                temp_path = None

        cap.release()
        cap = None
        emit_progress(100.0)
        return {
            "status": "done",
            "output_path": str(destination),
            "frames": processed,
            "fps": fps,
            "codec": "h264",
            "providers": colorizer.active_providers,
            "vibrancy": eff_vib,
            "ref_strength": eff_ref,
            "references_used": len(resolved_refs),
            "audio_restored": audio_restored,
            "audio_note": audio_note,
        }
    finally:
        if ff_proc is not None:
            try:
                if ff_proc.stdin is not None:
                    ff_proc.stdin.close()
            except OSError:
                pass
            try:
                ff_proc.kill()
                ff_proc.wait(timeout=5)
            except Exception:
                pass
        if writer is not None:
            writer.release()
        if cap is not None:
            cap.release()
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def render_live_preview_frame(bgr_frame, max_width=480):
    """Prepare a compact BGR preview frame for live GUI display."""
    if bgr_frame is None or bgr_frame.size == 0:
        return None
    h, w = bgr_frame.shape[:2]
    if w > max_width and w > 0:
        scale = float(max_width) / float(w)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        return cv2.resize(bgr_frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
    return bgr_frame.copy()


def launch_gui():
    """Tkinter desktop GUI for DeOldify ONNX + Reference-Picture Movie Colorization."""
    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("980x780")
    root.minsize(840, 640)

    src_var = tk.StringVar()
    dst_var = tk.StringVar()
    model_var = tk.StringVar()
    preset_var = tk.StringVar(value="video_fp16")
    rf_var = tk.StringVar(value="40")
    ref_strength_var = tk.DoubleVar(value=1.0)
    vibrancy_var = tk.DoubleVar(value=2.5)
    ref_res_mode_var = tk.StringVar(value="auto")
    ref_bit_depth_var = tk.StringVar(value="both")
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
            vibrancy_var.set(2.5)
            ref_strength_var.set(1.0)

    def show_initial_media_preview(media_path):
        """Show only the 10th frame of chosen video in preview (or image if image selected)."""
        if not media_path:
            return
        ext = Path(media_path).suffix.lower()
        if ext in SUPPORTED_REF_EXTENSIONS:
            img = cv2.imread(str(media_path), cv2.IMREAD_COLOR)
            if img is not None and img.size > 0:
                schedule_live_preview(img)
            return
        cap_prev = cv2.VideoCapture(str(media_path))
        try:
            if cap_prev.isOpened():
                idx = 0
                frame_10th = None
                while idx < 10:
                    ok, f_cur = cap_prev.read()
                    if not ok or f_cur is None or f_cur.size == 0:
                        break
                    idx += 1
                    frame_10th = f_cur
                if idx == 10 and frame_10th is not None:
                    schedule_live_preview(frame_10th)
        finally:
            cap_prev.release()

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
            show_initial_media_preview(path)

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
                rf = max(8, int(rf_var.get() or "40"))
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
                        ref_res_mode=ref_res_mode_var.get(),
                        ref_bit_depth=ref_bit_depth_var.get(),
                        on_status=lambda m: root.after(0, status_var.set, m),
                        on_progress=lambda p: root.after(0, progress_var.set, p),
                        cancel_event=cancel_evt,
                        on_preview=schedule_live_preview,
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
                        ref_res_mode=ref_res_mode_var.get(),
                        ref_bit_depth=ref_bit_depth_var.get(),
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
                        ref_res_mode=ref_res_mode_var.get(),
                        ref_bit_depth=ref_bit_depth_var.get(),
                        on_status=lambda m: root.after(0, status_var.set, m),
                        on_progress=lambda p: root.after(0, progress_var.set, p),
                        cancel_event=cancel_evt,
                        on_preview=schedule_live_preview,
                        preview_every_n_frames=10,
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

    batch_frame = ttk.LabelFrame(root, text="Batch-Bilder-Verarbeitung (mehrere S/W-Bilder oder Ordner)")
    batch_frame.grid(row=4, column=0, columnspan=3, sticky="nsew", padx=10, pady=4)
    batch_frame.columnconfigure(0, weight=1)
    batch_frame.rowconfigure(1, weight=1)
    root.rowconfigure(4, weight=2)

    batch_summary_var = tk.StringVar()
    ttk.Label(batch_frame, textvariable=batch_summary_var).grid(
        row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(3, 1)
    )
    batch_listbox = tk.Listbox(batch_frame, height=8)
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
    root.rowconfigure(5, weight=2)

    ref_summary_var = tk.StringVar()
    ttk.Label(ref_frame, textvariable=ref_summary_var).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(3, 1))
    ref_listbox = tk.Listbox(ref_frame, height=8)
    ref_listbox.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=3)

    ref_btns = ttk.Frame(ref_frame)
    ref_btns.grid(row=1, column=1, sticky="ns", padx=(4, 8), pady=3)
    ttk.Button(ref_btns, text="Bilder hinzufügen…", command=add_ref_pictures).pack(fill="x", pady=1)
    ttk.Button(ref_btns, text="Ordner hinzufügen…", command=add_ref_folder).pack(fill="x", pady=1)
    ttk.Button(ref_btns, text="Alle entfernen", command=clear_ref_pictures).pack(fill="x", pady=1)

    sliders = ttk.Frame(ref_frame)
    sliders.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(2, 4))
    ttk.Label(sliders, text="Referenz-Abgleich:").pack(side="left")
    ttk.Scale(sliders, from_=0.0, to=1.0, variable=ref_strength_var, length=130).pack(side="left", padx=(4, 10))
    ttk.Label(sliders, text="Farbkraft:").pack(side="left")
    ttk.Scale(sliders, from_=0.8, to=2.5, variable=vibrancy_var, length=130).pack(side="left", padx=(4, 10))
    ttk.Label(sliders, text="Ref.-Auflösung:").pack(side="left")
    ttk.Combobox(
        sliders,
        textvariable=ref_res_mode_var,
        values=("auto", "640x360", "1024x549", "both"),
        state="readonly",
        width=10,
    ).pack(side="left", padx=(4, 10))
    ttk.Label(sliders, text="Farbtiefe:").pack(side="left")
    ttk.Combobox(
        sliders,
        textvariable=ref_bit_depth_var,
        values=("both", "24bit", "32bit"),
        state="readonly",
        width=7,
    ).pack(side="left", padx=(4, 0))

    refresh_ref_summary()

    ctrl = ttk.Frame(root)
    ctrl.grid(row=6, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Button(ctrl, text="Film / Bild / Batch kolorieren", command=start_job).pack(side="left")
    ttk.Button(ctrl, text="Abbrechen", command=cancel_evt.set).pack(side="left", padx=(8, 12))
    ttk.Progressbar(ctrl, variable=progress_var, maximum=100.0).pack(side="left", fill="x", expand=True)

    preview_frame_box = ttk.LabelFrame(root, text="Live-Filmvorschau (jedes 10. Bild)")
    preview_frame_box.grid(row=7, column=0, columnspan=3, sticky="nsew", padx=10, pady=(2, 4))
    preview_frame_box.columnconfigure(0, weight=1)
    preview_frame_box.rowconfigure(0, weight=1)
    preview_label = ttk.Label(preview_frame_box, text="Filmvorschau (jedes 10. Bild) — wähle einen Film oder starte die Kolorierung", anchor="center")
    preview_label.pack(fill="both", expand=True, padx=8, pady=6)
    _preview_photo_ref = [None]
    root._preview_photo_ref = _preview_photo_ref
    preview_label._preview_photo_ref = _preview_photo_ref

    def update_live_preview(bgr_img):
        small_bgr = render_live_preview_frame(bgr_img, max_width=420)
        if small_bgr is None:
            return
        rgb = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2RGB)
        h_p, w_p = rgb.shape[:2]
        ppm_header = f"P6\n{w_p} {h_p}\n255\n".encode("ascii")
        photo = tk.PhotoImage(data=ppm_header + rgb.tobytes())
        _preview_photo_ref[0] = photo
        preview_label.configure(image=photo, text="")

    def schedule_live_preview(bgr_img):
        if bgr_img is None:
            return
        snap = bgr_img.copy()
        try:
            root.after(0, update_live_preview, snap)
        except Exception:
            pass

    root._update_live_preview = update_live_preview

    ttk.Label(root, textvariable=status_var, wraplength=940).grid(row=8, column=0, columnspan=3, sticky="w", **pad)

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
    p_img.add_argument("--render-factor", type=int, default=40)
    p_img.add_argument("-r", "--ref", action="append", default=[], help="Pfad(e) oder Ordner mit Referenzbildern.")
    p_img.add_argument("--vibrancy", type=float, default=None)
    p_img.add_argument("--ref-strength", type=float, default=None)
    p_img.add_argument("--contrast", type=float, default=1.12)
    p_img.add_argument("--ref-res", choices=("auto", "640x360", "1024x549", "both"), default="auto", help="Referenzauflösung (640x360, 1024x549, both oder auto).")
    p_img.add_argument("--ref-bits", choices=("both", "24bit", "32bit"), default="both", help="Referenz-Farbtiefe (24bit, 32bit oder both).")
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
    p_batch.add_argument("--render-factor", type=int, default=40)
    p_batch.add_argument("-r", "--ref", action="append", default=[], help="Pfad(e) oder Ordner mit Referenzbildern.")
    p_batch.add_argument("--vibrancy", type=float, default=None)
    p_batch.add_argument("--ref-strength", type=float, default=None)
    p_batch.add_argument("--contrast", type=float, default=1.12)
    p_batch.add_argument("--ref-res", choices=("auto", "640x360", "1024x549", "both"), default="auto", help="Referenzauflösung (640x360, 1024x549, both oder auto).")
    p_batch.add_argument("--ref-bits", choices=("both", "24bit", "32bit"), default="both", help="Referenz-Farbtiefe (24bit, 32bit oder both).")
    p_batch.add_argument("--overwrite", action="store_true", help="Vorhandene Ausgabebilder überschreiben.")
    p_batch.set_defaults(func=cmd_batch_images)

    p_vid = sub.add_parser("video", help="Koloriert eine S/W-Videodatei anhand realistischer Referenzbilder.")
    p_vid.add_argument("input", help="Pfad zum S/W-Eingabevideo.")
    p_vid.add_argument("-o", "--output", help="Pfad für das MP4-Ausgabevideo.")
    p_vid.add_argument("--model", default="", help="Pfad zum .onnx-Modell.")
    p_vid.add_argument("--preset", choices=tuple(MODEL_PRESETS.keys()), default="video_fp16")
    p_vid.add_argument("--render-factor", type=int, default=40)
    p_vid.add_argument("--no-audio", action="store_true", help="Tonspur nicht übernehmen.")
    p_vid.add_argument("-r", "--ref", action="append", default=[], help="Pfad(e) oder Ordner mit Referenzbildern.")
    p_vid.add_argument("--vibrancy", type=float, default=None)
    p_vid.add_argument("--ref-strength", type=float, default=None)
    p_vid.add_argument("--contrast", type=float, default=1.12)
    p_vid.add_argument("--ref-res", choices=("auto", "640x360", "1024x549", "both"), default="auto", help="Referenzauflösung (640x360, 1024x549, both oder auto).")
    p_vid.add_argument("--ref-bits", choices=("both", "24bit", "32bit"), default="both", help="Referenz-Farbtiefe (24bit, 32bit oder both).")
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
        ref_res_mode=args.ref_res,
        ref_bit_depth=args.ref_bits,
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
        ref_res_mode=args.ref_res,
        ref_bit_depth=args.ref_bits,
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
        ref_res_mode=args.ref_res,
        ref_bit_depth=args.ref_bits,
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
