import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# --- ORT_SESSION_CUDNN_GUARD ---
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

    providers: list[str] = []
    if has_cudnn9 and "CUDAExecutionProvider" in available:
        providers.append("CUDAExecutionProvider")
    providers.append("CPUExecutionProvider")

    return ort.InferenceSession(str(model_path), sess_options=sess_opts, providers=providers)

# --- PYINSTALLER_PATH_HELPER ---
def _get_app_roots() -> list[Path]:
    roots: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        meipass = Path(getattr(sys, "_MEIPASS", exe_dir / "_internal")).resolve()
        roots.extend([exe_dir, meipass, exe_dir / "_internal"])
    roots.append(Path(__file__).resolve().parent)
    unique: list[Path] = []
    seen = set()
    for r in roots:
        key = str(r).lower()
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


import cv2
import gradio as gr
import numpy as np
import onnxruntime as ort


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = get_base_dir()
APP_DIR = get_app_dir()

# Modelle zuerst neben der EXE/dem Skript suchen, sonst im gebündelten Verzeichnis
MODEL_DIR = (APP_DIR / "models") if (APP_DIR / "models").exists() else (BASE_DIR / "models")
DEFAULT_DEOLDIFY_ONNX = MODEL_DIR / "deoldify.onnx"
DEFAULT_DEOLDIFY_FP16_ONNX = MODEL_DIR / "deoldify_stable_fp16.onnx"


@dataclass
class KeyframeDiffusionConfig:
    enabled: bool = True
    model_id_or_path: str = ""
    device: str = "cuda"
    use_fp16: bool = True
    num_inference_steps: int = 12
    guidance_scale: float = 4.5
    keyframe_interval: int = 12
    scene_cut_threshold: float = 0.38
    interp_mode: str = "flow_lab"
    max_interp_span: int = 48


@dataclass
class PipelineConfig:
    deoldify_path: str
    deoldify_fp16_path: str
    use_deoldify_base: bool
    use_deoldify_fp16: bool
    use_colordiffuser: bool
    prompt: str
    negative_prompt: str
    colordiffuser_strength: float
    fp16_blend: float
    saturation_limit: float
    ref_strength: float
    deflicker_window: int
    deflicker_alpha: float
    export_preset: str
    crf_or_cq: int
    keep_audio: bool
    chunk_size: int = 120
    diff_cfg: Optional[KeyframeDiffusionConfig] = None


def check_ffmpeg() -> bool:
    candidates = [
        shutil.which("ffmpeg"),
        str(APP_DIR / "ffmpeg.exe"),
        str(APP_DIR / "bin" / "ffmpeg.exe"),
        str(BASE_DIR / "ffmpeg.exe"),
    ]
    return any(p and os.path.exists(p) for p in candidates)


def resolve_ffmpeg_bin() -> str:
    for p in (
        shutil.which("ffmpeg"),
        str(APP_DIR / "ffmpeg.exe"),
        str(APP_DIR / "bin" / "ffmpeg.exe"),
        str(BASE_DIR / "ffmpeg.exe")):
        if p and os.path.exists(p):
            return p
    return "ffmpeg"


def select_ort_providers() -> List[object]:
    available = ort.get_available_providers()
    providers: List[object] = []
    if "CUDAExecutionProvider" in available:
        providers.append(
            (
                "CUDAExecutionProvider",
                {
                    "cudnn_conv_algo_search": "EXHAUSTIVE",
                    "arena_extend_strategy": "kSameAsRequested",
                })
        )
    providers.append("CPUExecutionProvider")
    return providers


class OnnxColorModel:
    def __init__(self, onnx_path: Path, providers: List[object]):
        self.path = onnx_path
        self.session: Optional[ort.InferenceSession] = None
        self.input_name: Optional[str] = None
        self.input_shape: Optional[List[object]] = None
        self.providers = providers
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(self.path), sess_options=sess_opts, providers=self.providers
        )
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.input_shape = inp.shape

    @property
    def ready(self) -> bool:
        return self.session is not None

    def infer_bgr(self, frame_bgr: np.ndarray) -> Optional[np.ndarray]:
        if not self.ready or self.input_name is None:
            return None

        h, w = frame_bgr.shape[:2]
        target_h = (
            self.input_shape[2]
            if self.input_shape and isinstance(self.input_shape[2], int)
            else 512
        )
        target_w = (
            self.input_shape[3]
            if self.input_shape and isinstance(self.input_shape[3], int)
            else 512
        )

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (target_w, target_h), interpolation=cv2.INTER_AREA)

        inp_type = self.session.get_inputs()[0].type
        tensor = resized.astype(np.float32) / 255.0
        tensor = np.transpose(tensor, (2, 0, 1))[None, ...]
        if "float16" in inp_type:
            tensor = tensor.astype(np.float16)

        try:
            outputs = self.session.run(None, {self.input_name: tensor})
        except Exception as exc:
            # --- CUDNN_CPU_FALLBACK ---
            msg = str(exc).lower()
            is_cudnn_error = any(
                token in msg for token in ("cudnn", "requirecudnnhandle", "loadlibrary", "cudnn64_9.dll")
            )
            active_providers = getattr(self.session, "get_providers", lambda: [])()
            if not is_cudnn_error or active_providers == ["CPUExecutionProvider"]:
                raise
            sess_opts = ort.SessionOptions()
            sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self.session = _create_ort_session(Path(self.path))
            if hasattr(self, 'input_name') and self.session.get_inputs():
                self.input_name = self.session.get_inputs()[0].name
            outputs = self.session.run(None, {self.input_name: tensor})
        out = outputs[0]
        if out.ndim == 4:
            out = out[0]
        if out.shape[0] in (1, 3):
            out = np.transpose(out, (1, 2, 0))

        out_f32 = out.astype(np.float32)
        if out_f32.min() < 0.0:
            out_f32 = (out_f32 + 1.0) * 0.5
        out_u8 = np.clip(out_f32 * 255.0, 0, 255).astype(np.uint8)
        out_bgr = cv2.cvtColor(out_u8, cv2.COLOR_RGB2BGR)
        return cv2.resize(out_bgr, (w, h), interpolation=cv2.INTER_CUBIC)


class ColorDiffuserAdapter:
    """
    Keyframe-Diffusion-Adapter mit zeitlicher Interpolation für lange Videos.
    Nutzt optional diffusers (CUDA/FP16), sonst deterministische LAB-Prompt-Steuerung.
    """

    def __init__(
        self,
        prompt: str,
        negative_prompt: str,
        strength: float,
        diff_cfg: Optional[KeyframeDiffusionConfig] = None):
        self.prompt = prompt or ""
        self.prompt_lower = self.prompt.lower()
        self.negative_prompt = negative_prompt or ""
        self.negative_lower = self.negative_prompt.lower()
        self.strength = float(np.clip(strength, 0.0, 1.0))
        self.cfg = diff_cfg or KeyframeDiffusionConfig(enabled=strength > 0.0)

        self._pipe = None
        self._pipe_loaded = False
        self._keyframe_indices: List[int] = []
        self._prev_gray: Optional[np.ndarray] = None
        self._prev_hist: Optional[np.ndarray] = None

    def reset_video_state(self) -> None:
        self._keyframe_indices.clear()
        self._prev_gray = None
        self._prev_hist = None

    def _try_load_diffusers(self) -> None:
        if self._pipe_loaded or not self.cfg.model_id_or_path:
            return
        self._pipe_loaded = True
        try:
            import torch
            from diffusers import AutoPipelineForImage2Image

            dtype = (
                torch.float16
                if (self.cfg.use_fp16 and self.cfg.device.startswith("cuda"))
                else torch.float32
            )
            pipe = AutoPipelineForImage2Image.from_pretrained(
                self.cfg.model_id_or_path,
                torch_dtype=dtype,
                safety_checker=None)
            self._pipe = pipe.to(self.cfg.device)
            if hasattr(self._pipe, "set_progress_bar_config"):
                self._pipe.set_progress_bar_config(disable=True)
        except Exception:
            self._pipe = None

    def _prompt_lab_stylize(self, frame_bgr: np.ndarray) -> np.ndarray:
        lab = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        l_ch, a_ch, b_ch = cv2.split(lab)

        da, db = 0.0, 0.0
        if any(k in self.prompt_lower for k in ("warm", "sonne", "golden", "herbst", "sunset")):
            da += 3.0
            db += 6.0
        if any(k in self.prompt_lower for k in ("kühl", "nordisch", "winter", "blau", "regen")):
            da -= 2.0
            db -= 6.0
        if any(k in self.prompt_lower for k in ("film", "kodak", "analog", "kino", "realistisch")):
            a_ch = 128.0 + (a_ch - 128.0) * 0.92
            b_ch = 128.0 + (b_ch - 128.0) * 0.94
        if any(k in self.negative_lower for k in ("entsättigt", "neon", "übersättigt")):
            a_ch = 128.0 + (a_ch - 128.0) * 0.85
            b_ch = 128.0 + (b_ch - 128.0) * 0.85

        a_out = np.clip(a_ch + da * self.strength, 0, 255)
        b_out = np.clip(b_ch + db * self.strength, 0, 255)
        styled = cv2.cvtColor(cv2.merge([l_ch, a_out, b_out]).astype(np.uint8), cv2.COLOR_LAB2BGR)
        return cv2.addWeighted(frame_bgr, 1.0 - self.strength, styled, self.strength, 0)

    def _diffuse_keyframe(self, frame_bgr: np.ndarray) -> np.ndarray:
        self._try_load_diffusers()
        if self._pipe is None:
            return self._prompt_lab_stylize(frame_bgr)

        from PIL import Image

        h, w = frame_bgr.shape[:2]
        dw = max(64, (w // 8) * 8)
        dh = max(64, (h // 8) * 8)
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        init_img = Image.fromarray(cv2.resize(rgb, (dw, dh), interpolation=cv2.INTER_AREA))

        result = self._pipe(
            prompt=self.prompt,
            negative_prompt=self.negative_prompt or None,
            image=init_img,
            strength=float(np.clip(0.25 + 0.55 * self.strength, 0.15, 0.85)),
            num_inference_steps=self.cfg.num_inference_steps,
            guidance_scale=self.cfg.guidance_scale).images[0]

        out_bgr = cv2.cvtColor(np.array(result), cv2.COLOR_RGB2BGR)
        out_bgr = cv2.resize(out_bgr, (w, h), interpolation=cv2.INTER_CUBIC)

        orig_l = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2LAB)[:, :, 0]
        out_lab = cv2.cvtColor(out_bgr, cv2.COLOR_BGR2LAB)
        out_lab[:, :, 0] = orig_l
        return cv2.cvtColor(out_lab, cv2.COLOR_LAB2BGR)

    def _is_keyframe(self, frame_idx: int, frame_bgr: np.ndarray) -> bool:
        if frame_idx == 0 or not self._keyframe_indices:
            return True
        last_kf = self._keyframe_indices[-1]
        interval = max(1, self.cfg.keyframe_interval)
        if (frame_idx - last_kf) >= interval:
            return True

        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        hist = cv2.calcHist([gray], [0], None, [32], [0, 256])
        hist = cv2.normalize(hist, hist).flatten()
        if self._prev_hist is not None:
            dist = cv2.compareHist(self._prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)
            if dist >= self.cfg.scene_cut_threshold:
                return True
        return False

    @staticmethod
    def _warp_flow(src_bgr: np.ndarray, prev_gray: np.ndarray, curr_gray: np.ndarray) -> np.ndarray:
        flow = cv2.calcOpticalFlowFarneback(
            prev_gray, curr_gray, None, 0.5, 3, 15, 3, 5, 1.2, 0
        )
        h, w = curr_gray.shape[:2]
        grid_x, grid_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        map_x = grid_x + flow[:, :, 0]
        map_y = grid_y + flow[:, :, 1]
        return cv2.remap(
            src_bgr, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT
        )

    def apply_keyframe_pass(self, frames_bgr: List[np.ndarray]) -> List[np.ndarray]:
        if self.strength <= 0.0 or not self.cfg.enabled or not frames_bgr:
            return frames_bgr

        self.reset_video_state()
        n = len(frames_bgr)
        kf_map: Dict[int, np.ndarray] = {}

        for i, frame in enumerate(frames_bgr):
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            hist = cv2.calcHist([gray], [0], None, [32], [0, 256])
            hist = cv2.normalize(hist, hist).flatten()

            if self._is_keyframe(i, frame):
                kf_map[i] = self._diffuse_keyframe(frame)
                self._keyframe_indices.append(i)

            self._prev_gray = gray
            self._prev_hist = hist

        out: List[np.ndarray] = [frames_bgr[i].copy() for i in range(n)]
        kf_indices = sorted(kf_map.keys())

        for k_pos, kf_idx in enumerate(kf_indices):
            out[kf_idx] = kf_map[kf_idx]
            if k_pos + 1 >= len(kf_indices):
                prev_colored = kf_map[kf_idx]
                prev_gray = cv2.cvtColor(frames_bgr[kf_idx], cv2.COLOR_BGR2GRAY)
                for j in range(kf_idx + 1, min(n, kf_idx + self.cfg.max_interp_span + 1)):
                    curr_gray = cv2.cvtColor(frames_bgr[j], cv2.COLOR_BGR2GRAY)
                    warped = self._warp_flow(prev_colored, prev_gray, curr_gray)
                    out[j] = self._blend_chrominance_onto_luma(frames_bgr[j], warped, weight=0.85)
                    prev_colored = out[j]
                    prev_gray = curr_gray
                continue

            next_kf_idx = kf_indices[k_pos + 1]
            span = next_kf_idx - kf_idx
            if span <= 1:
                continue

            start_col = kf_map[kf_idx]
            end_col = kf_map[next_kf_idx]
            start_gray = cv2.cvtColor(frames_bgr[kf_idx], cv2.COLOR_BGR2GRAY)

            for j in range(kf_idx + 1, next_kf_idx):
                t = (j - kf_idx) / float(span)
                curr_gray = cv2.cvtColor(frames_bgr[j], cv2.COLOR_BGR2GRAY)

                if self.cfg.interp_mode == "flow_lab":
                    fwd = self._warp_flow(start_col, start_gray, curr_gray)
                    interp_col = cv2.addWeighted(fwd, 1.0 - t, end_col, t, 0)
                else:
                    interp_col = cv2.addWeighted(start_col, 1.0 - t, end_col, t, 0)

                out[j] = self._blend_chrominance_onto_luma(frames_bgr[j], interp_col, weight=1.0)

        return out

    @staticmethod
    def _blend_chrominance_onto_luma(
        orig_bgr: np.ndarray, colored_bgr: np.ndarray, weight: float
    ) -> np.ndarray:
        orig_lab = cv2.cvtColor(orig_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        col_lab = cv2.cvtColor(colored_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)

        w = float(np.clip(weight, 0.0, 1.0))
        orig_lab[:, :, 1] = (1.0 - w) * orig_lab[:, :, 1] + w * col_lab[:, :, 1]
        orig_lab[:, :, 2] = (1.0 - w) * orig_lab[:, :, 2] + w * col_lab[:, :, 2]
        return cv2.cvtColor(np.clip(orig_lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def compute_lab_reference_stats(
    ref_image_path: Optional[str], ref_video_path: Optional[str]
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    samples: List[np.ndarray] = []

    if ref_image_path and os.path.exists(ref_image_path):
        img = cv2.imread(ref_image_path)
        if img is not None:
            samples.append(cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32))

    if ref_video_path and os.path.exists(ref_video_path):
        cap = cv2.VideoCapture(ref_video_path)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        indices = np.linspace(0, max(total - 1, 0), num=min(8, max(total, 1)), dtype=int)
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ok, frame = cap.read()
            if ok and frame is not None:
                samples.append(cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32))
        cap.release()

    if not samples:
        return None

    stacked = np.concatenate([s.reshape(-1, 3) for s in samples], axis=0)
    mean = stacked.mean(axis=0)
    std = np.maximum(stacked.std(axis=0), 1e-5)
    return mean, std


def apply_reference_transfer(
    frame_bgr: np.ndarray,
    ref_stats: Optional[Tuple[np.ndarray, np.ndarray]],
    strength: float) -> np.ndarray:
    if ref_stats is None or strength <= 0.0:
        return frame_bgr

    ref_mean, ref_std = ref_stats
    lab = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    src_mean = lab.reshape(-1, 3).mean(axis=0)
    src_std = np.maximum(lab.reshape(-1, 3).std(axis=0), 1e-5)

    transferred = lab.copy()
    for c, weight in ((0, 0.25 * strength), (1, strength), (2, strength)):
        norm = (lab[:, :, c] - src_mean[c]) / src_std[c]
        target = norm * ref_std[c] + ref_mean[c]
        transferred[:, :, c] = (1.0 - weight) * lab[:, :, c] + weight * target

    transferred = np.clip(transferred, 0, 255).astype(np.uint8)
    return cv2.cvtColor(transferred, cv2.COLOR_LAB2BGR)


def limit_saturation_realistic(frame_bgr: np.ndarray, sat_limit: float) -> np.ndarray:
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * sat_limit, 0, 255)
    return cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)


class TemporalDeflicker:
    def __init__(self, window_size: int = 5, alpha: float = 0.65):
        self.window_size = max(1, int(window_size))
        self.alpha = float(np.clip(alpha, 0.0, 1.0))
        self.history_ab: List[Tuple[np.ndarray, np.ndarray]] = []

    def process(self, frame_bgr: np.ndarray) -> np.ndarray:
        if self.window_size <= 1 or self.alpha <= 0.0:
            return frame_bgr

        lab = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        l_ch, a_ch, b_ch = cv2.split(lab)

        self.history_ab.append((a_ch, b_ch))
        if len(self.history_ab) > self.window_size:
            self.history_ab.pop(0)

        avg_a = np.mean([h[0] for h in self.history_ab], axis=0)
        avg_b = np.mean([h[1] for h in self.history_ab], axis=0)

        smooth_a = (1.0 - self.alpha) * a_ch + self.alpha * avg_a
        smooth_b = (1.0 - self.alpha) * b_ch + self.alpha * avg_b

        out_lab = cv2.merge([l_ch, smooth_a, smooth_b]).astype(np.uint8)
        return cv2.cvtColor(out_lab, cv2.COLOR_LAB2BGR)


def build_ffmpeg_command(
    raw_video_path: str,
    audio_source_path: str,
    output_path: str,
    fps: float,
    preset_label: str,
    quality: int,
    keep_audio: bool) -> List[str]:
    ffmpeg_bin = resolve_ffmpeg_bin()
    cmd = [ffmpeg_bin, "-y", "-framerate", f"{fps:.6f}", "-i", raw_video_path]

    if keep_audio:
        cmd.extend(["-i", audio_source_path, "-map", "0:v:0", "-map", "1:a:0?"])
    else:
        cmd.extend(["-map", "0:v:0"])

    if preset_label == "libx264 (MP4 / avc1)":
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-crf",
                str(quality),
                "-preset",
                "slow",
                "-pix_fmt",
                "yuv420p",
                "-tag:v",
                "avc1",
            ]
        )
    elif preset_label == "libx265 (MP4 / hvc1)":
        cmd.extend(
            [
                "-c:v",
                "libx265",
                "-crf",
                str(quality),
                "-preset",
                "slow",
                "-pix_fmt",
                "yuv420p",
                "-tag:v",
                "hvc1",
            ]
        )
    elif preset_label == "h264_nvenc (MP4 / CUDA)":
        cmd.extend(
            [
                "-c:v",
                "h264_nvenc",
                "-rc",
                "vbr",
                "-cq",
                str(quality),
                "-preset",
                "p6",
                "-pix_fmt",
                "yuv420p",
                "-tag:v",
                "avc1",
            ]
        )
    elif preset_label == "h265_nvenc (MP4 / CUDA)":
        cmd.extend(
            [
                "-c:v",
                "hevc_nvenc",
                "-rc",
                "vbr",
                "-cq",
                str(quality),
                "-preset",
                "p6",
                "-pix_fmt",
                "yuv420p",
                "-tag:v",
                "hvc1",
            ]
        )
    else:
        raise ValueError(f"Unbekanntes Export-Preset: {preset_label}")

    if keep_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])

    cmd.extend(["-movflags", "+faststart", output_path])
    return cmd


def process_video(
    input_video: Optional[str],
    ref_image: Optional[str],
    ref_video: Optional[str],
    deoldify_path: str,
    deoldify_fp16_path: str,
    use_deoldify_base: bool,
    use_deoldify_fp16: bool,
    use_colordiffuser: bool,
    prompt: str,
    negative_prompt: str,
    colordiffuser_strength: float,
    fp16_blend: float,
    saturation_limit: float,
    ref_strength: float,
    deflicker_window: int,
    deflicker_alpha: float,
    export_preset: str,
    crf_or_cq: int,
    keep_audio: bool,
    chunk_size: int = 120,
    keyframe_interval: int = 12,
    scene_cut_threshold: float = 0.38,
    diffuser_model_id: str = "",
    interp_mode: str = "flow_lab",
    progress: gr.Progress = gr.Progress()) -> Tuple[Optional[str], str]:
    if not input_video or not os.path.exists(input_video):
        return None, "Bitte zuerst ein Eingabevideo auswählen."

    if not check_ffmpeg():
        return None, "FFmpeg wurde nicht gefunden (PATH oder Ordner neben der EXE prüfen)."

    diff_cfg = KeyframeDiffusionConfig(
        enabled=use_colordiffuser and colordiffuser_strength > 0.0,
        model_id_or_path=(diffuser_model_id or "").strip(),
        keyframe_interval=max(1, int(keyframe_interval)),
        scene_cut_threshold=float(scene_cut_threshold),
        interp_mode=interp_mode)

    cfg = PipelineConfig(
        deoldify_path=deoldify_path,
        deoldify_fp16_path=deoldify_fp16_path,
        use_deoldify_base=use_deoldify_base,
        use_deoldify_fp16=use_deoldify_fp16,
        use_colordiffuser=use_colordiffuser,
        prompt=prompt,
        negative_prompt=negative_prompt,
        colordiffuser_strength=colordiffuser_strength,
        fp16_blend=fp16_blend,
        saturation_limit=saturation_limit,
        ref_strength=ref_strength,
        deflicker_window=int(deflicker_window),
        deflicker_alpha=deflicker_alpha,
        export_preset=export_preset,
        crf_or_cq=int(crf_or_cq),
        keep_audio=keep_audio,
        chunk_size=max(16, int(chunk_size)),
        diff_cfg=diff_cfg)

    providers = select_ort_providers()
    base_model = OnnxColorModel(Path(cfg.deoldify_path), providers)
    fp16_model = OnnxColorModel(Path(cfg.deoldify_fp16_path), providers)
    diffuser = ColorDiffuserAdapter(
        cfg.prompt, cfg.negative_prompt, cfg.colordiffuser_strength, diff_cfg=diff_cfg
    )
    ref_stats = compute_lab_reference_stats(ref_image, ref_video)
    deflicker = TemporalDeflicker(cfg.deflicker_window, cfg.deflicker_alpha)

    cap = cv2.VideoCapture(input_video)
    if not cap.isOpened():
        return None, "Eingabevideo konnte nicht geöffnet werden."

    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

    work_dir = Path(tempfile.mkdtemp(prefix="smvc_"))
    raw_mp4 = work_dir / "raw_frames.mp4"
    out_mp4 = work_dir / f"colorized_{uuid.uuid4().hex[:8]}.mp4"

    writer = cv2.VideoWriter(
        str(raw_mp4),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (width, height))

    overlap_target = max(1, min(diff_cfg.keyframe_interval, cfg.chunk_size // 2))
    buffer: List[np.ndarray] = []
    read_frames = 0
    written_frames = 0
    chunk_index = 0
    total_keyframes = 0

    def update_chunk_progress(phase_label: str) -> None:
        if total_frames > 0:
            ratio = min(written_frames / total_frames, 1.0) * 0.92
        else:
            ratio = min(0.05 + chunk_index * 0.08, 0.90)
        progress(ratio, desc=phase_label)

    def flush_buffer(is_final: bool) -> None:
        nonlocal buffer, written_frames, chunk_index, total_keyframes
        if not buffer:
            return

        chunk_index += 1
        drop_tail = 0
        if not is_final and len(buffer) > overlap_target:
            drop_tail = overlap_target

        update_chunk_progress(
            f"Chunk {chunk_index}: Keyframe-Diffusion & Flow ({written_frames}/{total_frames or '?'} Frames)"
        )

        base_frames: List[np.ndarray] = []
        for frame in buffer:
            candidates: List[Tuple[np.ndarray, float]] = []
            if cfg.use_deoldify_base and base_model.ready:
                out_base = base_model.infer_bgr(frame)
                if out_base is not None:
                    candidates.append((out_base.astype(np.float32), 1.0 - cfg.fp16_blend))
            if cfg.use_deoldify_fp16 and fp16_model.ready:
                out_fp16 = fp16_model.infer_bgr(frame)
                if out_fp16 is not None:
                    candidates.append((out_fp16.astype(np.float32), cfg.fp16_blend))

            if candidates:
                total_w = sum(w for _, w in candidates) or 1.0
                blended = sum(img * (w / total_w) for img, w in candidates).astype(np.uint8)
            else:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                blended = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

            orig_l = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)[:, :, 0].astype(np.float32)
            blend_lab = cv2.cvtColor(blended, cv2.COLOR_BGR2LAB).astype(np.float32)
            blend_lab[:, :, 0] = 0.75 * orig_l + 0.25 * blend_lab[:, :, 0]
            base_frames.append(
                cv2.cvtColor(np.clip(blend_lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)
            )

        if cfg.use_colordiffuser and diff_cfg.enabled:
            diff_frames = diffuser.apply_keyframe_pass(base_frames)
            total_keyframes += len(diffuser._keyframe_indices)
        else:
            diff_frames = base_frames

        keep_frames = diff_frames if drop_tail == 0 else diff_frames[:-drop_tail]
        next_buffer = [] if drop_tail == 0 else [f.copy() for f in buffer[-drop_tail:]]

        for out_f in keep_frames:
            out_f = apply_reference_transfer(out_f, ref_stats, cfg.ref_strength)
            out_f = limit_saturation_realistic(out_f, cfg.saturation_limit)
            out_f = deflicker.process(out_f)
            writer.write(out_f)
            written_frames += 1

        buffer = next_buffer
        update_chunk_progress(
            f"Chunk {chunk_index} fertig ({written_frames}/{total_frames or '?'} Frames)"
        )

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            buffer.append(frame)
            read_frames += 1

            if len(buffer) >= cfg.chunk_size:
                flush_buffer(is_final=False)

        if buffer:
            flush_buffer(is_final=True)
    finally:
        cap.release()
        writer.release()

    if written_frames == 0:
        return None, "Es konnten keine Frames aus dem Eingabevideo verarbeitet werden."

    progress(0.95, desc="FFmpeg-Export läuft...")
    cmd = build_ffmpeg_command(
        str(raw_mp4),
        input_video,
        str(out_mp4),
        fps,
        cfg.export_preset,
        cfg.crf_or_cq,
        cfg.keep_audio)

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return None, f"FFmpeg-Fehler:\n{proc.stderr[-1500:]}"

    progress(1.0, desc="Fertig")
    status_lines = [
        f"Fertig: {written_frames} Frames geschrieben (gelesen: {read_frames}, {width}x{height} @ {fps:.2f} FPS).",
        f"Chunks: {chunk_index} (chunk_size={cfg.chunk_size}, overlap={overlap_target})",
        f"Erkannte Keyframes (Summe über Chunks): {total_keyframes}",
        f"ONNX Runtime Provider: {[p[0] if isinstance(p, tuple) else p for p in providers]}",
        f"deoldify.onnx geladen: {'Ja' if base_model.ready else 'Nein (Fallback aktiv)'}",
        f"deoldify_stable_fp16.onnx geladen: {'Ja' if fp16_model.ready else 'Nein (Fallback aktiv)'}",
        f"Export: {cfg.export_preset} (Qualität: {cfg.crf_or_cq})",
    ]
    return str(out_mp4), "\n".join(status_lines)


def create_ui() -> gr.Blocks:
    with gr.Blocks(title="Super Magic Video Colorizer DE") as demo:
        gr.Markdown(
            "# Super Magic Video Colorizer (DE)\n"
            "Hybrid-Pipeline mit **ONNX Runtime + CUDA**, `deoldify.onnx`, "
            "`deoldify_stable_fp16.onnx`, **Keyframe-ColorDiffuser + Flow-Interpolation**, "
            "Referenz-Farbtransfer, **Deflicker** und **FFmpeg-Export** (`avc1` / `hvc1` / NVENC)."
        )

        with gr.Row():
            with gr.Column():
                input_video = gr.Video(label="Eingabevideo (S/W oder Archiv)")
                ref_image = gr.Image(label="Referenzbild (optional)", type="filepath")
                ref_video = gr.Video(label="Referenzvideo (optional)")
            with gr.Column():
                output_video = gr.Video(label="Ausgabevideo")
                status_box = gr.Textbox(label="Status & Telemetrie", lines=8, interactive=False)

        with gr.Accordion("ONNX-Modelle & CUDA-Pipeline", open=True):
            with gr.Row():
                deoldify_path = gr.Textbox(
                    label="Pfad zu deoldify.onnx", value=str(DEFAULT_DEOLDIFY_ONNX)
                )
                deoldify_fp16_path = gr.Textbox(
                    label="Pfad zu deoldify_stable_fp16.onnx",
                    value=str(DEFAULT_DEOLDIFY_FP16_ONNX))
            with gr.Row():
                use_deoldify_base = gr.Checkbox(label="deoldify.onnx aktiv", value=True)
                use_deoldify_fp16 = gr.Checkbox(label="deoldify_stable_fp16.onnx aktiv", value=True)
                use_colordiffuser = gr.Checkbox(label="ColorDiffuser aktiv", value=True)
            fp16_blend = gr.Slider(
                0.0, 1.0, value=0.6, step=0.05, label="Gewichtung FP16 vs. Basis-ONNX"
            )

        with gr.Accordion("Prompt, Keyframe-Diffusion, Referenz & Deflicker", open=True):
            prompt = gr.Textbox(
                label="Prompt (Farbstil / Szene)",
                value="natürliche realistische Farben, analoges Kino, klare Hauttöne")
            negative_prompt = gr.Textbox(
                label="Negative Prompt",
                value="übersättigt, neon, unnatürlich, fleckig")
            with gr.Row():
                diffuser_model_id = gr.Textbox(
                    label="Diffusers Modell-Pfad / Repo (optional)",
                    value="")
                interp_mode = gr.Dropdown(
                    choices=["flow_lab", "linear_lab"],
                    value="flow_lab",
                    label="Interpolationsmodus")
            with gr.Row():
                chunk_size = gr.Slider(
                    32, 300, value=120, step=4, label="Chunk-Größe (Frames)"
                )
                keyframe_interval = gr.Slider(
                    1, 30, value=12, step=1, label="Keyframe-Intervall"
                )
                scene_cut_threshold = gr.Slider(
                    0.15, 0.80, value=0.38, step=0.02, label="Szenenwechsel-Schwelle"
                )
            with gr.Row():
                colordiffuser_strength = gr.Slider(
                    0.0, 1.0, value=0.35, step=0.05, label="ColorDiffuser-Stärke"
                )
                saturation_limit = gr.Slider(
                    0.5, 1.3, value=0.92, step=0.02, label="Sättigungsbegrenzung"
                )
                ref_strength = gr.Slider(
                    0.0, 1.0, value=0.45, step=0.05, label="Referenz-Farbtransfer"
                )
            with gr.Row():
                deflicker_window = gr.Slider(
                    1, 15, value=5, step=1, label="Deflicker-Fenster (Frames)"
                )
                deflicker_alpha = gr.Slider(
                    0.0, 1.0, value=0.65, step=0.05, label="Deflicker-Glättung"
                )

        with gr.Accordion("FFmpeg-Export", open=True):
            with gr.Row():
                export_preset = gr.Dropdown(
                    choices=[
                        "libx264 (MP4 / avc1)",
                        "libx265 (MP4 / hvc1)",
                        "h264_nvenc (MP4 / CUDA)",
                        "h265_nvenc (MP4 / CUDA)",
                    ],
                    value="libx264 (MP4 / avc1)",
                    label="Encoder / Tag")
                crf_or_cq = gr.Slider(14, 32, value=20, step=1, label="CRF / CQ (kleiner = schärfer)")
                keep_audio = gr.Checkbox(label="Originalton übernehmen", value=True)

        run_btn = gr.Button("Video einfärben & exportieren", variant="primary")

        run_btn.click(
            fn=process_video,
            inputs=[
                input_video,
                ref_image,
                ref_video,
                deoldify_path,
                deoldify_fp16_path,
                use_deoldify_base,
                use_deoldify_fp16,
                use_colordiffuser,
                prompt,
                negative_prompt,
                colordiffuser_strength,
                fp16_blend,
                saturation_limit,
                ref_strength,
                deflicker_window,
                deflicker_alpha,
                export_preset,
                crf_or_cq,
                keep_audio,
                chunk_size,
                keyframe_interval,
                scene_cut_threshold,
                diffuser_model_id,
                interp_mode,
            ],
            outputs=[output_video, status_box])

    return demo


if __name__ == "__main__":
    app = create_ui()
    app.launch(server_name="127.0.0.1", server_port=7860, inbrowser=True)