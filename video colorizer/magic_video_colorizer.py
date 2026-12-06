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
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np


APP_NAME = "don24crk's Magic Video Colorizer"
APP_CREDIT = "Coded by don24crk"

MODEL_DIR = Path(
    os.environ.get("MAGIC_COLORIZER_MODEL_DIR", "").strip()
    or (Path.home() / ".cache" / "don24crk_magic_video_colorizer")
)

DDColor_HF_BASE = "https://huggingface.co/piddnad/DDColor-models/resolve/main"
_USER_AGENT = "magic-video-colorizer/2.0 (+https://github.com/piddnad/DDColor)"


@dataclass(frozen=True)
class ModelSpec:
    """One DDColor checkpoint from piddnad/DDColor-models."""

    key: str
    label: str
    filename: str
    encoder_name: str
    expected_size: int
    sha256: str = ""
    hint: str = ""

    @property
    def path(self):
        return MODEL_DIR / self.filename

    @property
    def pretty_size(self):
        return _human(self.expected_size)


DDColor_MODELS = {
    "ddcolor_paper_tiny.pth": ModelSpec(
        key="ddcolor_paper_tiny",
        label="DDColor Tiny (ConvNeXt-Tiny)",
        filename="ddcolor_paper_tiny.pth",
        encoder_name="convnext-t",
        expected_size=230_500_000,
        hint="Lightweight checkpoint (~220 MB) for fast CPU/low-VRAM runs",
    ),
    "ddcolor_modelscope.pth": ModelSpec(
        key="ddcolor_modelscope",
        label="DDColor ModelScope (ConvNeXt-Large)",
        filename="ddcolor_modelscope.pth",
        encoder_name="convnext-l",
        expected_size=956_000_000,
        hint="Default photo-realistic checkpoint (~912 MB) from ModelScope/ImageNet",
    ),
    "ddcolor_paper.pth": ModelSpec(
        key="ddcolor_paper",
        label="DDColor Paper (ConvNeXt-Large)",
        filename="ddcolor_paper.pth",
        encoder_name="convnext-l",
        expected_size=956_000_000,
        hint="Paper checkpoint (~912 MB) trained on ImageNet",
    ),
    "ddcolor_artistic.pth": ModelSpec(
        key="ddcolor_artistic",
        label="DDColor Artistic (ConvNeXt-Large)",
        filename="ddcolor_artistic.pth",
        encoder_name="convnext-l",
        expected_size=956_000_000,
        hint="Artistic checkpoint (~912 MB) tuned for stylized/artistic scenes",
    ),
}


def _env_url(name):
    return os.environ.get(name, "").strip()


def get_model_spec(checkpoint_name=None):
    name = (
        checkpoint_name
        or os.environ.get("MAGIC_COLORIZER_DDCOLOR_MODEL", "").strip()
        or "ddcolor_paper_tiny.pth"
    )
    if not name.endswith(".pth"):
        name = f"{name}.pth"
    if name in DDColor_MODELS:
        spec = DDColor_MODELS[name]
    else:
        encoder = "convnext-t" if "tiny" in name.lower() else "convnext-l"
        spec = ModelSpec(
            key=Path(name).stem,
            label=f"DDColor ({name})",
            filename=name,
            encoder_name=encoder,
            expected_size=0,
            hint="Custom checkpoint from piddnad/DDColor-models",
        )
    override_url = _env_url("MAGIC_COLORIZER_DDCOLOR_URL")
    urls = tuple(
        dict.fromkeys(
            u for u in (override_url, f"{DDColor_HF_BASE}/{spec.filename}") if u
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


class ModelDownloadError(RuntimeError):
    """A DDColor model file is missing and could not be downloaded or verified."""


class _Cancelled(ModelDownloadError):
    pass


class _Restart(Exception):
    pass


class _SkipURL(Exception):
    pass


class ModelDownloader:
    """Fetch, verify, and cache DDColor weights from piddnad/DDColor-models."""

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

    def ensure(self, checkpoint_name=None):
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        spec, urls = get_model_spec(checkpoint_name)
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
        if not self.allow_download:
            raise ModelDownloadError(self._manual_help(spec, urls, ["downloads disabled"]))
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
        return MODEL_DIR / ".verified-ddcolor.json"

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
        folders.extend([
            home / "Downloads",
            home / "Desktop",
            home / "Documents",
            home / ".cache",
            home / "DDColor" / "checkpoints",
            home / "DDColor" / "modelscope",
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
            ok, _ = self.verify(replace(spec, filename=candidate.name))
            temp_spec = ModelSpec(
                key=spec.key,
                label=spec.label,
                filename=spec.filename,
                encoder_name=spec.encoder_name,
                expected_size=spec.expected_size,
                sha256=spec.sha256,
            )
            _ = ok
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
            f"Could not download or verify {spec.filename} from piddnad/DDColor-models.",
            f"  Save to : {spec.path}",
        ]
        for url in urls:
            lines.append(f"  URL     : {url}")
        for err in errors:
            lines.append(f"  Problem : {err}")
        lines.append(
            "You can also place the .pth file in ~/Downloads or set "
            "MAGIC_COLORIZER_DDCOLOR_MODEL to e.g. ddcolor_paper_tiny.pth."
        )
        return "\n".join(lines)


def fetch_ddcolor_model(checkpoint_name=None, progress=None,
                         cancel_event=None, allow_download=True):
    return ModelDownloader(
        progress=progress,
        cancel_event=cancel_event,
        allow_download=allow_download,
    ).ensure(checkpoint_name=checkpoint_name)


# ---------------------------------------------------------------------------
# piddnad/DDColor integration
# ---------------------------------------------------------------------------
def _ensure_ddcolor_on_path():
    """Add a local piddnad/DDColor checkout to sys.path if not already importable."""
    env_dir = os.environ.get("DDCOLOR_REPO_DIR", "").strip()
    search_roots = []
    if env_dir:
        search_roots.append(Path(env_dir))
    home = Path.home()
    search_roots.extend([
        Path.cwd() / "DDColor",
        Path.cwd().parent / "DDColor",
        home / "DDColor",
        home / "projects" / "DDColor",
        home / "git" / "DDColor",
    ])
    for root in search_roots:
        if (root / "basicsr" / "archs" / "ddcolor_arch.py").is_file():
            root_str = str(root.resolve())
            if root_str not in sys.path:
                sys.path.insert(0, root_str)
            return root


def _import_ddcolor_class():
    """Import DDColor from installed piddnad/DDColor (basicsr.archs.ddcolor_arch)."""
    _ensure_ddcolor_on_path()
    try:
        from basicsr.archs.ddcolor_arch import DDColor  # type: ignore
        return DDColor
    except ImportError:
        return None


def ddcolor_is_available():
    """Return (available: bool, reason: str)."""
    try:
        import torch  # noqa: F401
    except ImportError:
        return False, "PyTorch (torch) is not installed."

    if _import_ddcolor_class() is None:
        return (
            False,
            "piddnad/DDColor (basicsr.archs.ddcolor_arch.DDColor) is not installed.",
        )
    return True, "ok"


class DDColorizer:
    """Video colorizer backed by piddnad/DDColor and Hugging Face weights."""

    def __init__(self, checkpoint_name=None, input_size=512,
                 progress=None, cancel_event=None, allow_download=True):
        ok, reason = ddcolor_is_available()
        if not ok:
            raise RuntimeError(reason)

        import torch
        import torch.nn.functional as F

        self._torch = torch
        self._F = F

        spec, _ = get_model_spec(checkpoint_name)
        weights_path = fetch_ddcolor_model(
            checkpoint_name=spec.filename,
            progress=progress,
            cancel_event=cancel_event,
            allow_download=allow_download,
        )

        DDColor = _import_ddcolor_class()
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.input_size = int(input_size)

        self.model = DDColor(
            encoder_name=spec.encoder_name,
            decoder_name="MultiScaleColorDecoder",
            num_output_channels=2,
            last_norm="Spectral",
            num_queries=100,
            num_scales=3,
            dec_layers=9,
        ).to(self.device)

        state = torch.load(str(weights_path), map_location=self.device)
        if isinstance(state, dict):
            for key in ("params_ema", "params", "state_dict", "model"):
                if key in state and isinstance(state[key], dict):
                    state = state[key]
                    break
        self.model.load_state_dict(state, strict=False)
        self.model.eval()

    def colorize_frame(self, frame):
        """Colorize a BGR frame while preserving original luminance."""
        torch = self._torch
        F = self._F

        orig_h, orig_w = frame.shape[:2]
        orig_lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32)
        orig_l = orig_lab[:, :, 0:1]

        resized = cv2.resize(frame, (self.input_size, self.input_size), interpolation=cv2.INTER_AREA)
        resized_lab = cv2.cvtColor(resized, cv2.COLOR_BGR2LAB).astype(np.float32)
        gray_lab = np.concatenate(
            [resized_lab[:, :, 0:1], np.zeros_like(resized_lab[:, :, 0:1]), np.zeros_like(resized_lab[:, :, 0:1])],
            axis=2,
        )
        gray_rgb = cv2.cvtColor(gray_lab.astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32) / 255.0
        tensor = torch.from_numpy(gray_rgb.transpose(2, 0, 1)).unsqueeze(0).to(self.device)

        with torch.no_grad():
            pred_ab = self.model(tensor)
            if isinstance(pred_ab, (list, tuple)):
                pred_ab = pred_ab[-1]
            pred_ab = F.interpolate(
                pred_ab.float(),
                size=(orig_h, orig_w),
                mode="bilinear",
                align_corners=False,
            )

        ab_np = pred_ab[0].cpu().numpy().transpose(1, 2, 0) * 128.0
        merged_lab = np.concatenate([orig_l, ab_np], axis=2)
        merged_lab[:, :, 0] = np.clip(merged_lab[:, :, 0], 0.0, 255.0)
        merged_lab[:, :, 1:] = np.clip(merged_lab[:, :, 1:], 0.0, 255.0)
        return cv2.cvtColor(merged_lab.astype(np.uint8), cv2.COLOR_LAB2BGR)


class ToneColorizer:
    """Fallback colorizer when DDColor / PyTorch / weights are unavailable."""

    note = (
        "DDColor or its weights are unavailable here; using fallback tone "
        "colorization. Install torch + piddnad/DDColor for full DDColor output."
    )

    _STOPS = (
        (0.00, (22, 14, 10)),
        (0.20, (54, 46, 48)),
        (0.40, (92, 96, 108)),
        (0.60, (140, 150, 168)),
        (0.80, (196, 204, 218)),
        (1.00, (246, 249, 252)),
    )

    def __init__(self):
        positions = np.array([stop[0] for stop in self._STOPS], dtype=np.float32)
        colours = np.array([stop[1] for stop in self._STOPS], dtype=np.float32)
        levels = np.linspace(0.0, 1.0, 256, dtype=np.float32)
        self._lut = np.stack(
            [np.interp(levels, positions, colours[:, channel]) for channel in range(3)],
            axis=1,
        ).astype(np.float32)
        self._clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

    def colorize_frame(self, frame):
        grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        grey = self._clahe.apply(grey)
        toned = self._lut[grey]
        luminance = grey.astype(np.float32)[:, :, np.newaxis]
        result = 0.72 * toned + 0.28 * luminance
        return np.clip(result, 0, 255).astype(np.uint8)


def create_colorizer(checkpoint_name=None, input_size=512,
                     progress=None, cancel_event=None):
    """Return (colorizer, status_note), using DDColor when available."""
    available, reason = ddcolor_is_available()
    if not available:
        print(f"DDColor unavailable: {reason}", file=sys.stderr)
        return ToneColorizer(), ToneColorizer.note

    try:
        return (
            DDColorizer(
                checkpoint_name=checkpoint_name,
                input_size=input_size,
                progress=progress,
                cancel_event=cancel_event,
            ),
            "",
        )
    except ModelDownloadError as error:
        if cancel_event is not None and cancel_event.is_set():
            raise
        print(str(error), file=sys.stderr)
        return ToneColorizer(), ToneColorizer.note
    except Exception as error:
        print(f"Failed to initialize DDColor: {error}", file=sys.stderr)
        return ToneColorizer(), ToneColorizer.note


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


class MagicVideoColorizerApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("640x365")
        self.root.minsize(560, 330)

        self.input_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.model_choice = tk.StringVar(value="ddcolor_paper_tiny.pth")
        self.status_text = tk.StringVar(value="Choose a black-and-white video to begin.")
        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker = None

        self._build_interface()
        self.root.after(100, self._process_events)

    def _build_interface(self):
        container = ttk.Frame(self.root, padding=20)
        container.pack(fill="both", expand=True)

        title = ttk.Label(container, text=APP_NAME, font=("TkDefaultFont", 17, "bold"))
        title.pack(anchor="w")

        credit = ttk.Label(container, text=f"{APP_CREDIT} • DDColor (piddnad/DDColor-models)")
        credit.pack(anchor="w", pady=(2, 14))

        input_row = ttk.Frame(container)
        input_row.pack(fill="x", pady=4)
        ttk.Label(input_row, text="Input video:").pack(anchor="w")
        input_controls = ttk.Frame(input_row)
        input_controls.pack(fill="x", pady=(3, 0))
        self.input_entry = ttk.Entry(input_controls, textvariable=self.input_path)
        self.input_entry.pack(side="left", fill="x", expand=True)
        self.browse_input_button = ttk.Button(input_controls, text="Browse…", command=self._choose_input)
        self.browse_input_button.pack(side="left", padx=(8, 0))

        output_row = ttk.Frame(container)
        output_row.pack(fill="x", pady=6)
        ttk.Label(output_row, text="Save colorized video as:").pack(anchor="w")
        output_controls = ttk.Frame(output_row)
        output_controls.pack(fill="x", pady=(3, 0))
        self.output_entry = ttk.Entry(output_controls, textvariable=self.output_path)
        self.output_entry.pack(side="left", fill="x", expand=True)
        self.browse_output_button = ttk.Button(output_controls, text="Browse…", command=self._choose_output)
        self.browse_output_button.pack(side="left", padx=(8, 0))

        model_row = ttk.Frame(container)
        model_row.pack(fill="x", pady=(6, 2))
        ttk.Label(model_row, text="DDColor model:").pack(side="left")
        self.model_combo = ttk.Combobox(
            model_row,
            textvariable=self.model_choice,
            values=list(DDColor_MODELS.keys()),
            state="readonly",
            width=28,
        )
        self.model_combo.pack(side="left", padx=(8, 0))

        self.progress = ttk.Progressbar(container, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(14, 6))

        self.status_label = ttk.Label(container, textvariable=self.status_text, wraplength=590)
        self.status_label.pack(anchor="w", pady=(0, 10))

        button_row = ttk.Frame(container)
        button_row.pack(fill="x")
        self.start_button = ttk.Button(button_row, text="Colorize Video", command=self._start_colorization)
        self.start_button.pack(side="left")
        self.cancel_button = ttk.Button(button_row, text="Cancel", command=self._cancel_colorization, state="disabled")
        self.cancel_button.pack(side="left", padx=(8, 0))

        note = ttk.Label(
            container,
            text="Uses piddnad/DDColor when installed and downloads checkpoints from piddnad/DDColor-models. FFmpeg preserves audio.",
            wraplength=590,
        )
        note.pack(anchor="w", pady=(14, 0))

    def _choose_input(self):
        path = filedialog.askopenfilename(
            title="Choose a video",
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
            title="Save colorized video",
            defaultextension=".mp4",
            filetypes=[("MP4 video", "*.mp4"), ("All files", "*.*")],
        )
        if path:
            self.output_path.set(path)

    def _start_colorization(self):
        source = self.input_path.get().strip()
        destination = self.output_path.get().strip()

        if not source or not Path(source).is_file():
            messagebox.showerror("Missing input", "Choose a valid input video.")
            return
        if not destination:
            messagebox.showerror("Missing output", "Choose where to save the video.")
            return
        if os.path.abspath(source) == os.path.abspath(destination):
            messagebox.showerror("Invalid output", "The output path must be different from the input video.")
            return

        self.cancel_event.clear()
        self.progress["value"] = 0
        self.status_text.set("Starting colorization…")
        self._set_running(True)

        self.worker = threading.Thread(
            target=self._colorize_video,
            args=(source, destination, self.model_choice.get().strip()),
            daemon=True,
        )
        self.worker.start()

    def _cancel_colorization(self):
        self.cancel_event.set()
        self.status_text.set("Cancellation requested…")

    def _set_running(self, running):
        normal_or_disabled = "disabled" if running else "normal"
        self.input_entry.configure(state=normal_or_disabled)
        self.output_entry.configure(state=normal_or_disabled)
        self.browse_input_button.configure(state=normal_or_disabled)
        self.browse_output_button.configure(state=normal_or_disabled)
        self.model_combo.configure(state="disabled" if running else "readonly")
        self.start_button.configure(state="disabled" if running else "normal")
        self.cancel_button.configure(state="normal" if running else "disabled")

    def _colorize_video(self, source, destination, checkpoint_name):
        temp_path = None
        capture = None
        writer = None

        try:
            self.events.put(("status", "Loading DDColor model…"))

            def report(stage, info):
                self.events.put(("download", (stage, info)))

            colorizer, note = create_colorizer(
                checkpoint_name=checkpoint_name,
                input_size=512,
                progress=report,
                cancel_event=self.cancel_event,
            )
            if note:
                self.events.put(("status", note))

            if self.cancel_event.is_set():
                self.events.put(("cancelled", None))
                return

            capture = cv2.VideoCapture(source)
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

            temp_path = destination + ".noaudio.tmp.mp4"
            writer = cv2.VideoWriter(
                temp_path,
                cv2.VideoWriter_fourcc(*"mp4v"),
                fps,
                (width, height),
            )
            if not writer.isOpened():
                raise RuntimeError("OpenCV could not create the output video file.")

            processed = 0
            self.events.put(("status", "Colorizing frames…"))

            while True:
                if self.cancel_event.is_set():
                    self.events.put(("cancelled", None))
                    return

                ok, frame = capture.read()
                if not ok:
                    break

                writer.write(colorizer.colorize_frame(frame))
                processed += 1

                if total_frames:
                    percent = min(100.0, processed * 100.0 / total_frames)
                    self.events.put(("progress", percent))
                if processed % 25 == 0:
                    self.events.put(("status", f"Colorized {processed} frame(s)…"))

            if processed == 0:
                raise RuntimeError("The selected video contains no readable frames.")

            writer.release()
            writer = None
            capture.release()
            capture = None

            if self.cancel_event.is_set():
                self.events.put(("cancelled", None))
                return

            ffmpeg = shutil.which("ffmpeg")
            has_audio = bool(ffmpeg) and _has_audio_stream(ffmpeg, source)
            if has_audio:
                self.events.put(("status", "Restoring the original audio…"))
                audio_ok, audio_note = _restore_audio(
                    ffmpeg, temp_path, source, destination, frames=processed, fps=fps
                )
            elif ffmpeg:
                self.events.put(("status", "Finishing the video (source has no audio track)…"))
                audio_ok, audio_note = True, ""
            else:
                audio_ok = False
                audio_note = "FFmpeg was not found on this computer."

            if audio_ok:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                temp_path = None
                self.events.put(("done", destination))
            else:
                try:
                    shutil.move(temp_path, destination)
                    temp_path = None
                except OSError:
                    shutil.copyfile(temp_path, destination)
                first_line = (audio_note.strip().splitlines() or ["unknown problem"])[0]
                self.events.put(
                    ("done", f"{destination}  (saved WITHOUT audio: {first_line})")
                )

        except Exception as error:
            self.events.put(("error", str(error)))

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

    def _show_download(self, stage, info):
        if stage == "info":
            msg = info.get("message", "")
            if msg:
                self.status_text.set(msg)
        elif stage == "file":
            self.status_text.set(f"Downloading DDColor checkpoint: {info.get('label', 'model')}")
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


if __name__ == "__main__":
    if any(flag in {"--check", "--diagnose"} for flag in sys.argv[1:]):
        ok, reason = ddcolor_is_available()
        if ok:
            print("OK: PyTorch and piddnad/DDColor are available.")
            raise SystemExit(0)
        print(f"DDColor check failed: {reason}")
        raise SystemExit(1)

    root = tk.Tk()
    app = MagicVideoColorizerApp(root)
    root.mainloop()