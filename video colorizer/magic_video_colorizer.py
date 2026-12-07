#!/usr/bin/env python3
"""Magic Video Colorizer remade around instant-high/deoldify-onnx (ONNX Runtime)."""

import argparse
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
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

SUPPORTED_REF_EXTENSIONS = (".png", ".jpg", ".jpeg")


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
    """Find an `.onnx` checkpoint on disk or return the expected cache path."""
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
    """Compute CIELAB chroma statistics from PNG/JPG reference images."""
    valid_paths = collect_reference_images(reference_paths)
    if not valid_paths:
        return None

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
        ab = lab[:, :, 1:3].reshape(-1, 2)
        chroma = np.sqrt((ab[:, 0] - 128.0) ** 2 + (ab[:, 1] - 128.0) ** 2)
        all_ab.append(ab)
        all_chroma.append(chroma)

    if not all_ab:
        return None

    pooled_ab = np.vstack(all_ab)
    pooled_chroma = np.concatenate(all_chroma, axis=0)
    return {
        "count": len(valid_paths),
        "mean_ab": np.mean(pooled_ab, axis=0).astype(np.float32),
        "std_ab": np.clip(np.std(pooled_ab, axis=0).astype(np.float32), 6.0, 56.0),
        "mean_chroma": float(np.mean(pooled_chroma)),
        "p80_chroma": float(np.percentile(pooled_chroma, 80)),
    }


def estimate_auto_color_params(ref_profile, default_vibrancy=1.28, default_ref_strength=0.55):
    """Estimate `(vibrancy, ref_strength)` from reference images or defaults."""
    if ref_profile is None:
        return round(float(default_vibrancy), 3), 0.0
    mean_chroma = float(ref_profile.get("mean_chroma", 20.0))
    p80_chroma = float(ref_profile.get("p80_chroma", 32.0))
    ref_count = max(1, int(ref_profile.get("count", 1)))
    richness = float(np.clip((0.55 * mean_chroma + 0.45 * p80_chroma - 9.0) / 24.0, 0.0, 1.35))
    auto_vib = float(np.clip(1.18 + 0.18 * richness, 1.18, 1.44))
    count_factor = float(np.clip(0.82 + 0.12 * math.log2(ref_count + 1), 0.82, 1.0))
    auto_ref = float(np.clip(0.72 * count_factor * (0.68 + 0.32 * min(richness, 1.0)), 0.35, 0.72))
    return round(auto_vib, 3), round(auto_ref, 3)


def apply_post_color_adjustments(bgr_frame, vibrancy=1.28, contrast=1.05,
                                   ref_profile=None, ref_strength=0.55):
    """Apply optional reference CIELAB alignment, vibrancy, and contrast."""
    out = bgr_frame
    if ref_profile is not None and ref_strength > 1e-4:
        strength = float(np.clip(ref_strength, 0.0, 1.0))
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB).astype(np.float32)
        l_chan = lab[:, :, 0]
        ab = lab[:, :, 1:3]
        src_mean = np.mean(ab, axis=(0, 1), keepdims=True)
        src_std = np.clip(np.std(ab, axis=(0, 1), keepdims=True), 6.0, 56.0)
        matched_ab = ((ab - src_mean) / src_std) * ref_profile["std_ab"].reshape(1, 1, 2) + ref_profile["mean_ab"].reshape(1, 1, 2)
        out_ab = np.clip((1.0 - strength) * ab + strength * matched_ab, 0.0, 255.0)
        merged = np.concatenate([l_chan[:, :, np.newaxis], out_ab], axis=-1).astype(np.uint8)
        out = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)

    if abs(vibrancy - 1.0) >= 1e-3 or abs(contrast - 1.0) >= 1e-3:
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB).astype(np.float32)
        l_chan = lab[:, :, 0]
        a_chan = lab[:, :, 1] - 128.0
        b_chan = lab[:, :, 2] - 128.0
        if abs(contrast - 1.0) >= 1e-3:
            l_chan = np.clip((l_chan - 128.0) * contrast + 128.0, 1.0, 254.0)
        chroma = np.sqrt(a_chan ** 2 + b_chan ** 2)
        gain = 1.0 + (vibrancy - 1.0) * (1.0 - 0.45 * np.clip(chroma / 86.0, 0.0, 1.0))
        a_out = np.clip(a_chan * gain + 128.0, 0.0, 255.0)
        b_out = np.clip(b_chan * gain + 128.0, 0.0, 255.0)
        out = cv2.cvtColor(np.stack([l_chan, a_out, b_out], axis=-1).astype(np.uint8), cv2.COLOR_LAB2BGR)

    return out


class DeOldifyOnnxColorizer:
    """Video/image colorizer using ONNX Runtime with instant-high/deoldify-onnx models."""

    def __init__(self, model_path=None, preset="video_fp16", render_factor=21,
                 vibrancy=1.28, contrast=1.05, reference_paths=None, ref_strength=0.55,
                 providers=None):
        import onnxruntime as ort

        self.model_path = resolve_onnx_model_path(model_path=model_path, preset=preset)
        self.render_factor = max(8, int(render_factor))
        self.vibrancy = float(vibrancy)
        self.contrast = float(contrast)
        self.ref_strength = float(ref_strength)
        self.ref_profile = compute_reference_palette_profile(reference_paths)

        available_providers = ort.get_available_providers()
        if providers:
            requested = [p for p in providers if p in available_providers] or available_providers
        else:
            requested = []
            for p in ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider"):
                if p in available_providers:
                    requested.append(p)
            if not requested:
                requested = available_providers

        self.session = ort.InferenceSession(str(self.model_path), providers=requested)
        self.active_providers = self.session.get_providers()
        input_meta = self.session.get_inputs()[0]
        output_meta = self.session.get_outputs()[0]
        self.input_name = input_meta.name
        self.output_name = output_meta.name

        input_type = str(input_meta.type or "").lower()
        self.input_dtype = np.float16 if "float16" in input_type else np.float32

        # Infer target spatial size from render_factor (multiples of 32 work cleanly with UNet/DeOldify)
        dims = input_meta.shape or []
        h_dim = dims[2] if len(dims) >= 4 and isinstance(dims[2], int) and dims[2] > 0 else None
        w_dim = dims[3] if len(dims) >= 4 and isinstance(dims[3], int) and dims[3] > 0 else None
        if h_dim and w_dim:
            self.target_size = (w_dim, h_dim)
        else:
            side = max(128, int(round(self.render_factor * 16 / 32.0)) * 32)
            self.target_size = (side, side)

    def _compute_resized_dims(self, orig_w, orig_h):
        """Compute resize dimensions using render_factor while keeping multiples of 32."""
        scale = (self.render_factor * 16.0) / float(max(orig_w, orig_h, 1))
        w = max(64, int(round(orig_w * scale / 32.0)) * 32)
        h = max(64, int(round(orig_h * scale / 32.0)) * 32)
        return w, h

    def colorize_frame(self, bgr_frame):
        """Colorize a single BGR frame using the loaded DeOldify ONNX session."""
        orig_h, orig_w = bgr_frame.shape[:2]
        in_w, in_h = self._compute_resized_dims(orig_w, orig_h)

        # Prepare grayscale 3-channel input normalized to [0, 1]
        gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
        gray_3ch = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        resized_gray = cv2.resize(gray_3ch, (in_w, in_h), interpolation=cv2.INTER_AREA)
        rgb_in = cv2.cvtColor(resized_gray, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        nchw = np.transpose(rgb_in, (2, 0, 1))[np.newaxis, ...].astype(self.input_dtype)

        pred = self.session.run([self.output_name], {self.input_name: nchw})[0]
        pred_rgb = np.squeeze(pred, axis=0).astype(np.float32)
        if pred_rgb.ndim == 3 and pred_rgb.shape[0] in (1, 3):
            pred_rgb = np.transpose(pred_rgb, (1, 2, 0))

        # Support either [0, 1] or [-1, 1] ONNX output ranges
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
        return apply_post_color_adjustments(
            out_bgr,
            vibrancy=self.vibrancy,
            contrast=self.contrast,
            ref_profile=self.ref_profile,
            ref_strength=self.ref_strength,
        )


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
                        render_factor=21, vibrancy=None, contrast=1.05,
                        reference_paths=None, ref_strength=None, auto_params=True,
                        providers=None):
    """Colorize a single B&W image with DeOldify ONNX."""
    resolved_refs = collect_reference_images(reference_paths)
    ref_profile = compute_reference_palette_profile(resolved_refs)
    if auto_params or vibrancy is None or ref_strength is None:
        eff_vib, eff_ref = estimate_auto_color_params(
            ref_profile,
            default_vibrancy=1.28 if vibrancy is None else float(vibrancy),
            default_ref_strength=0.55 if ref_strength is None else float(ref_strength),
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
        providers=providers,
    )
    out = colorizer.colorize_frame(img)
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(destination), out)
    return {
        "status": "done",
        "output_path": str(destination),
        "providers": colorizer.active_providers,
        "vibrancy": eff_vib,
        "ref_strength": eff_ref,
    }


def colorize_video_file(source, destination, model_path=None, preset="video_fp16",
                        render_factor=21, vibrancy=None, contrast=1.05,
                        reference_paths=None, ref_strength=None, auto_params=True,
                        include_audio=True, providers=None, on_status=None,
                        on_progress=None, cancel_event=None):
    """Colorize a B&W video using DeOldify ONNX and optionally mux audio via FFmpeg."""
    emit_status = on_status or (lambda _msg: None)
    emit_progress = on_progress or (lambda _pct: None)

    resolved_refs = collect_reference_images(reference_paths)
    ref_profile = compute_reference_palette_profile(resolved_refs)
    if auto_params or vibrancy is None or ref_strength is None:
        eff_vib, eff_ref = estimate_auto_color_params(
            ref_profile,
            default_vibrancy=1.28 if vibrancy is None else float(vibrancy),
            default_ref_strength=0.55 if ref_strength is None else float(ref_strength),
        )
        if not auto_params and vibrancy is not None:
            eff_vib = float(vibrancy)
        if not auto_params and ref_strength is not None:
            eff_ref = float(ref_strength)
    else:
        eff_vib = float(vibrancy)
        eff_ref = float(ref_strength)

    emit_status(f"Loading DeOldify ONNX model (render_factor={render_factor})...")
    colorizer = DeOldifyOnnxColorizer(
        model_path=model_path,
        preset=preset,
        render_factor=render_factor,
        vibrancy=eff_vib,
        contrast=contrast,
        reference_paths=resolved_refs,
        ref_strength=eff_ref,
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
        emit_status("Colorizing video frames...")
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
    """Simple Tkinter desktop GUI for DeOldify ONNX image/video colorization."""
    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("640x360")

    src_var = tk.StringVar()
    dst_var = tk.StringVar()
    model_var = tk.StringVar()
    rf_var = tk.StringVar(value="21")
    status_var = tk.StringVar(value="Ready.")
    cancel_evt = threading.Event()

    def browse_src():
        path = filedialog.askopenfilename(
            title="Select B&W Video or Image",
            filetypes=[
                ("Media files", "*.mp4 *.avi *.mov *.mkv *.png *.jpg *.jpeg"),
                ("All files", "*.*"),
            ],
        )
        if path:
            src_var.set(path)
            p = Path(path)
            dst_var.set(str(p.with_name(f"{p.stem}_colorized{p.suffix if p.suffix.lower() in ('.png','.jpg','.jpeg') else '.mp4'}")))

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

    def start_job():
        if not src_var.get() or not dst_var.get():
            messagebox.showwarning(APP_NAME, "Please choose both input and output paths.")
            return
        cancel_evt.clear()
        status_var.set("Starting colorization...")

        def worker():
            try:
                rf = max(8, int(rf_var.get() or "21"))
                ext = Path(src_var.get()).suffix.lower()
                if ext in SUPPORTED_REF_EXTENSIONS:
                    colorize_image_file(
                        src_var.get(),
                        dst_var.get(),
                        model_path=model_var.get() or None,
                        render_factor=rf,
                    )
                else:
                    colorize_video_file(
                        src_var.get(),
                        dst_var.get(),
                        model_path=model_var.get() or None,
                        render_factor=rf,
                        on_status=lambda m: root.after(0, status_var.set, m),
                        cancel_event=cancel_evt,
                    )
                root.after(0, status_var.set, f"Done: {dst_var.get()}")
            except Exception as exc:
                root.after(0, status_var.set, f"Error: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    pad = {"padx": 10, "pady": 6}
    ttk.Label(root, text="Input Video / Image:").grid(row=0, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=src_var, width=52).grid(row=0, column=1, **pad)
    ttk.Button(root, text="Browse", command=browse_src).grid(row=0, column=2, **pad)

    ttk.Label(root, text="Output Path:").grid(row=1, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=dst_var, width=52).grid(row=1, column=1, **pad)
    ttk.Button(root, text="Save As", command=browse_dst).grid(row=1, column=2, **pad)

    ttk.Label(root, text="ONNX Model (.onnx):").grid(row=2, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=model_var, width=52).grid(row=2, column=1, **pad)
    ttk.Button(root, text="Select", command=browse_model).grid(row=2, column=2, **pad)

    ttk.Label(root, text="Render Factor:").grid(row=3, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=rf_var, width=12).grid(row=3, column=1, sticky="w", **pad)

    ttk.Button(root, text="Colorize", command=start_job).grid(row=4, column=1, sticky="w", **pad)
    ttk.Button(root, text="Cancel", command=cancel_evt.set).grid(row=4, column=1, sticky="e", **pad)
    ttk.Label(root, textvariable=status_var, wraplength=600).grid(row=5, column=0, columnspan=3, sticky="w", **pad)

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

    p_img = sub.add_parser("image", help="Colorize a single B&W image.")
    p_img.add_argument("input", help="Input B&W image path.")
    p_img.add_argument("-o", "--output", help="Output image path.")
    p_img.add_argument("--model", default="", help="Path to .onnx model.")
    p_img.add_argument("--preset", choices=tuple(MODEL_PRESETS.keys()), default="video_fp16")
    p_img.add_argument("--render-factor", type=int, default=21)
    p_img.add_argument("-r", "--ref", action="append", default=[], help="PNG/JPG reference path or folder.")
    p_img.add_argument("--vibrancy", type=float, default=None)
    p_img.add_argument("--ref-strength", type=float, default=None)
    p_img.add_argument("--contrast", type=float, default=1.05)
    p_img.add_argument("--no-auto-params", action="store_true")
    p_img.set_defaults(func=cmd_image)

    p_vid = sub.add_parser("video", help="Colorize a B&W video file.")
    p_vid.add_argument("input", help="Input B&W video path.")
    p_vid.add_argument("-o", "--output", help="Output MP4 path.")
    p_vid.add_argument("--model", default="", help="Path to .onnx model.")
    p_vid.add_argument("--preset", choices=tuple(MODEL_PRESETS.keys()), default="video_fp16")
    p_vid.add_argument("--render-factor", type=int, default=21)
    p_vid.add_argument("--no-audio", action="store_true", help="Do not mux audio track.")
    p_vid.add_argument("-r", "--ref", action="append", default=[], help="PNG/JPG reference path or folder.")
    p_vid.add_argument("--vibrancy", type=float, default=None)
    p_vid.add_argument("--ref-strength", type=float, default=None)
    p_vid.add_argument("--contrast", type=float, default=1.05)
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
    print("=" * 52)
    print(f"Python           : {sys.version.split()[0]}")
    print(f"ONNX Runtime     : {ort_ver}")
    print(f"ORT Providers    : {providers if providers else 'none'}")
    print(f"deoldify-onnx    : {repo if repo else DEOLDIFY_ONNX_REPO_URL}")
    print(f"Model Folder     : {MODEL_DIR}")
    print(f"Model Drive Link : {DEOLDIFY_DRIVE_FOLDER_URL}")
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
    print(f"Saved: {res['output_path']} (providers: {res['providers']})")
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
    print(f"\nSaved: {res['output_path']} ({res['frames']} frames @ {res['fps']:.2f} fps)")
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
