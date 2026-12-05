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
PROTOTXT_PATH = MODEL_DIR / "colorization_deploy_v2.prototxt"
CAFFEMODEL_PATH = MODEL_DIR / "colorization_release_v2.caffemodel"
POINTS_PATH = MODEL_DIR / "pts_in_hull.npy"

# ---------------------------------------------------------------------------
# Model download / verification layer
#
# The original download table pointed at three URLs that cannot work:
#   * PROTOTXT   .../caffe/models/alexnet_deploy.prototxt
#                -> a plain AlexNet deploy file: it downloads fine, but it has
#                   none of the colourisation layers, so loading "succeeds" and
#                   then cv2.dnn fails with "Unknown layer type" / "class8_ab".
#   * CAFFEMODEL https://github.com/richzhang/colorization/tree/master/colorizers
#                -> an HTML directory listing saved as a 25 KB "model".
#   * POINTS     .../colorizers/base_color.py
#                -> Python source, so np.load() raised
#                   "Failed to interpret file ... as a pickle".
# Every URL below was fetched and byte-verified (exact size + SHA-256), so a
# download can be checked instead of hoped for.
# ---------------------------------------------------------------------------

_GH_RAW = "https://raw.githubusercontent.com/richzhang/colorization/caffe"
_HF_RESOLVE = "https://huggingface.co/chen0414/colorization_release_v2/resolve/main"
_USER_AGENT = "magic-video-colorizer/1.1 (+https://github.com/richzhang/colorization)"


@dataclass(frozen=True)
class ModelFile:
    """One model file: where it lives, how big it must be, and its checksum."""

    key: str
    label: str
    path: Path
    expected_size: int
    sha256: str
    urls: tuple
    hint: str = ""

    @property
    def pretty_size(self):
        return _human(self.expected_size)


def _env_url(name):
    return os.environ.get(name, "").strip()


def model_files():
    """Return the model table. Rebuilt per call so env overrides take effect."""
    specs = (
        ModelFile(
            key="points",
            label="colour cluster centres",
            path=POINTS_PATH,
            expected_size=5088,
            sha256="b5dec01315c34f43f1c8c089e84c45ae35d1838d8e77ed0e7ca930f79ffa450e",
            urls=(
                _env_url("MAGIC_COLORIZER_POINTS_URL"),
                f"{_GH_RAW}/resources/pts_in_hull.npy",
                f"{_HF_RESOLVE}/pts_in_hull.npy",
            ),
            hint="313 AB cluster centres loaded into layer class8_ab",
        ),
        ModelFile(
            key="prototxt",
            label="network definition",
            path=PROTOTXT_PATH,
            expected_size=9945,
            sha256="d16418cef8df4ccd703a55ae0ef3960861d5010418f77c90d0a47689998a7169",
            urls=(
                _env_url("MAGIC_COLORIZER_PROTOTXT_URL"),
                f"{_GH_RAW}/models/colorization_deploy_v2.prototxt",
                f"{_HF_RESOLVE}/colorization_deploy_v2.prototxt",
            ),
            hint="Caffe deploy graph; must contain the layer class8_ab",
        ),
        ModelFile(
            key="caffemodel",
            label="trained weights",
            path=CAFFEMODEL_PATH,
            expected_size=128946764,
            sha256="f5af1e602646328c792e1094f9876fe9cd4c09ac46fa886e5708a1abc89137b1",
            urls=(
                _env_url("MAGIC_COLORIZER_CAFFEMODEL_URL"),
                f"{_HF_RESOLVE}/colorization_release_v2.caffemodel",
            ),
            hint="123 MB; not stored in the GitHub repo, only on Hugging Face",
        ),
    )
    cleaned = []
    for spec in specs:
        urls = tuple(dict.fromkeys(url for url in spec.urls if url))
        cleaned.append(replace(spec, urls=urls))
    return tuple(cleaned)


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
    """A model file is missing and could not be downloaded or verified."""


class _Cancelled(ModelDownloadError):
    pass


class _Restart(Exception):
    """The transfer stopped early; retry (resuming from the .part file)."""


class _SkipURL(Exception):
    """This URL cannot work; move on to the next mirror."""


class ModelDownloader:
    """Fetch, verify and cache the three colourisation model files.

    Behaviour:
      1. Files already in MODEL_DIR are verified (size + SHA-256, cached by
         mtime so repeat launches cost nothing).
      2. A wrong/corrupt file is deleted instead of being reused -- this is
         what fixes the "Failed to interpret file as a pickle" error.
      3. If the file is lying around in the script folder, cwd, ~/Downloads,
         ~/Desktop, ~/Documents or ~/.cache, it is adopted and verified.
      4. Otherwise every mirror URL is tried, with progress reporting,
         HTTP-range resume via a ``.part`` file, and a checksum check before
         the download is promoted to the real filename.
    """

    CHUNK = 1 << 18          # 256 KB per read
    REPORT_INTERVAL = 0.2    # seconds between progress callbacks

    def __init__(self, progress=None, cancel_event=None, timeout=60,
                 attempts=2, allow_download=True):
        self.progress = progress or (lambda kind, info: None)
        self.cancel_event = cancel_event
        self.timeout = timeout
        self.attempts = max(1, int(attempts))
        self.allow_download = allow_download
        self._last_report = 0.0

    # -- public API ---------------------------------------------------------
    def ensure(self, specs=None):
        """Make sure every model file exists and is byte-correct."""
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        specs = tuple(specs or model_files())
        for index, spec in enumerate(specs, start=1):
            self._check_cancel()
            ok, reason = self.verify(spec)
            if ok:
                continue
            if spec.path.exists():
                self.progress("info", {"message":
                    f"Discarding {spec.path.name}: {reason}. Re-downloading."})
                self._discard(spec.path)
            if self._adopt_local_copy(spec):
                continue
            if not self.allow_download:
                raise ModelDownloadError(self._manual_help([(spec, ["downloads disabled"])]))
            self._fetch(spec, index, len(specs))
        return [spec.path for spec in specs]

    def verify(self, spec):
        """Return (ok, reason) for one model file."""
        path = spec.path
        if not path.is_file():
            return False, "file is missing"
        try:
            stat = path.stat()
        except OSError as error:
            return False, f"cannot stat file ({error})"
        if stat.st_size == 0:
            return False, "file is empty"
        if stat.st_size != spec.expected_size:
            return False, (f"file is {_human(stat.st_size)} but should be "
                           f"{spec.pretty_size}")
        if _starts_like_text(path):
            return False, "file contains text/HTML instead of model data"
        stamps = self._load_stamps()
        stamp = stamps.get(spec.key) or {}
        if (stamp.get("sha256") == spec.sha256
                and stamp.get("size") == stat.st_size
                and stamp.get("mtime") == int(stat.st_mtime)):
            return True, "ok (cached checksum)"
        digest = _sha256_of(path)
        if digest != spec.sha256:
            return False, (f"checksum {digest[:16]}... does not match "
                           f"expected {spec.sha256[:16]}...")
        self._write_stamp(spec, stat, digest)
        return True, "ok"

    # -- internals ----------------------------------------------------------
    def _check_cancel(self):
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise _Cancelled("Download cancelled.")

    def _report(self, spec, done, total, force=False):
        now = time.monotonic()
        if force or done >= total or now - self._last_report >= self.REPORT_INTERVAL:
            self._last_report = now
            self.progress("bytes", {"label": spec.label, "done": done,
                                    "total": max(total, spec.expected_size)})

    @staticmethod
    def _discard(path):
        try:
            path.unlink()
        except OSError:
            pass

    def _stamp_path(self):
        return MODEL_DIR / ".verified-models.json"

    def _load_stamps(self):
        try:
            with open(self._stamp_path(), encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_stamp(self, spec, stat, digest):
        stamps = self._load_stamps()
        stamps[spec.key] = {"sha256": digest, "size": stat.st_size,
                            "mtime": int(stat.st_mtime)}
        try:
            tmp = self._stamp_path().with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(stamps, handle, indent=1, sort_keys=True)
            os.replace(tmp, self._stamp_path())
        except OSError:
            pass

    def _search_dirs(self):
        folders = [MODEL_DIR]
        try:
            folders.append(Path(__file__).resolve().parent)
        except (NameError, OSError):
            pass
        try:
            folders.append(Path.cwd())
        except OSError:
            pass
        home = Path.home()
        folders.extend([home / "Downloads", home / "Desktop",
                        home / "Documents", home / ".cache"])
        unique = []
        for folder in folders:
            if folder not in unique:
                unique.append(folder)
        return unique

    def _adopt_local_copy(self, spec):
        for folder in self._search_dirs():
            candidate = folder / spec.path.name
            try:
                if candidate.resolve() == spec.path.resolve() or not candidate.is_file():
                    continue
            except OSError:
                continue
            ok, _ = self.verify(replace(spec, path=candidate))
            if not ok:
                continue
            self.progress("info", {"message":
                f"Found a verified {spec.path.name} in {folder}; copying it in."})
            try:
                shutil.copyfile(candidate, spec.path)
            except OSError:
                try:
                    os.link(candidate, spec.path)
                except OSError:
                    continue
            if self.verify(spec)[0]:
                return True
        return False

    def _fetch(self, spec, index, total_files):
        part = spec.path.with_name(spec.path.name + ".part")
        try:
            free = shutil.disk_usage(MODEL_DIR).free
        except OSError:
            free = None
        if free is not None and free < spec.expected_size + (16 << 20):
            raise ModelDownloadError(
                f"Not enough free disk space in {MODEL_DIR}: "
                f"{_human(free)} available, about {spec.pretty_size} needed.")
        if not spec.urls:
            raise ModelDownloadError(self._manual_help([(spec, ["no download URL configured"])]))

        errors = []
        for url in spec.urls:
            for attempt in range(1, self.attempts + 1):
                self._check_cancel()
                if attempt == 1:
                    self.progress("file", {"label": spec.label, "index": index,
                                           "total": total_files,
                                           "size": spec.expected_size})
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
                    self.progress("verified", {"label": spec.label,
                                               "path": str(spec.path)})
                    return
                errors.append(f"{url}\n      downloaded but failed verification: {reason}")
                self._discard(spec.path)
                self._discard(part)
                break
        raise ModelDownloadError(self._manual_help([(spec, errors)]))

    def _download_once(self, spec, url, part):
        offset = part.stat().st_size if part.is_file() else 0
        if offset > spec.expected_size:
            self._discard(part)
            offset = 0
        headers = {"User-Agent": _USER_AGENT, "Accept": "*/*"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        request = urllib.request.Request(url, headers=headers)
        try:
            response = urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403, 404, 410):
                raise _SkipURL(f"HTTP {error.code} {error.reason}") from None
            if error.code == 416:      # stale .part file: start over
                self._discard(part)
                raise _Restart("server rejected the resume range") from None
            raise RuntimeError(f"HTTP {error.code} {error.reason}") from None

        with response:
            status = getattr(response, "status", None) or 200
            if offset and status != 206:
                offset = 0              # range ignored, rewrite from scratch
            total = self._total_bytes(response, offset, spec.expected_size)
            self._report(spec, offset, total, force=True)
            written = offset
            with open(part, "ab" if offset else "wb") as handle:
                while True:
                    self._check_cancel()
                    try:
                        block = response.read(self.CHUNK)
                    except (socket.timeout, OSError) as error:
                        raise _Restart(f"connection dropped at "
                                       f"{_human(written)} ({error})") from None
                    if not block:
                        break
                    handle.write(block)
                    written += len(block)
                    if written > spec.expected_size:
                        handle.close()
                        self._discard(part)
                        raise _SkipURL("server returned more data than the file should hold")
                    self._report(spec, written, total)
                handle.flush()
                os.fsync(handle.fileno())
        if written != spec.expected_size:
            raise _Restart(f"transfer stopped at {_human(written)} of {spec.pretty_size}")
        digest = _sha256_of(part)
        if digest != spec.sha256:
            self._discard(part)
            raise _SkipURL(f"downloaded file is not the expected model "
                           f"(SHA-256 {digest[:16]}...)")
        os.replace(part, spec.path)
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

    def _manual_help(self, failures):
        lines = ["The colourisation model files could not be downloaded and verified.", ""]
        for spec, errors in failures:
            lines.append(f"* {spec.path.name}  ({spec.pretty_size}) - {spec.hint}")
            lines.append(f"    save as : {spec.path}")
            lines.append(f"    SHA-256 : {spec.sha256}")
            for name, url in zip(("MAGIC_COLORIZER_%s_URL" % spec.key.upper(),), spec.urls[:1]):
                lines.append(f"    URL     : {url}")
            for url in spec.urls[1:]:
                lines.append(f"    mirror  : {url}")
            for error in errors:
                lines.append(f"    problem : {error}")
            lines.append("")
        lines.extend([
            "Manual fix: open any URL above in a browser, then put the file in",
            f"  {MODEL_DIR}",
            "keeping the same filename. The app also picks files up from this",
            "script's folder, the current folder, ~/Downloads, ~/Desktop,",
            "~/Documents and ~/.cache, and re-verifies them by checksum.",
            "A different mirror can be forced with MAGIC_COLORIZER_PROTOTXT_URL,",
            "MAGIC_COLORIZER_CAFFEMODEL_URL or MAGIC_COLORIZER_POINTS_URL.",
        ])
        return "\n".join(lines)


def fetch_models(progress=None, cancel_event=None, allow_download=True):
    """Download/verify the model files; returns the list of verified paths."""
    return ModelDownloader(progress=progress, cancel_event=cancel_event,
                           allow_download=allow_download).ensure()



# ---------------------------------------------------------------------------
# cv2.dnn.readNetFromCaffe compatibility shim
#
# AttributeError: module 'cv2.dnn' has no attribute 'readNetFromCaffe'
# happens when the installed OpenCV has no legacy Caffe importer:
#   * OpenCV 5.x removed it (cv2.dnn.readNet() says
#     "Caffe importer has been removed"), or
#   * the installed "cv2" is a stub/wrong package
#     (`pip install cv2`, or several opencv-* wheels stacked), or
#   * a local file named cv2.py / folder cv2/ shadows the real package.
# load_caffe_model() below hides all three cases behind one call and raises a
# readable, copy-pasteable error instead of an AttributeError.
# ---------------------------------------------------------------------------
CAFFE_CAPABLE_OPENCV = "4.10.0.84"      # newest 4.x verified to have the importer


class CaffeUnavailableError(RuntimeError):
    """OpenCV in this interpreter cannot read Caffe models."""


def _cv2_diagnostics():
    """Return a dict describing the cv2 that Python actually imported."""
    version = getattr(cv2, "__version__", None)
    location = getattr(cv2, "__file__", None)
    has_dnn = hasattr(cv2, "dnn")
    has_caffe = callable(getattr(getattr(cv2, "dnn", None), "readNetFromCaffe", None))
    has_onnx = callable(getattr(getattr(cv2, "dnn", None), "readNetFromONNX", None))
    try:
        major = int(str(version or "0").split(".")[0])
    except ValueError:
        major = 0
    return {
        "version": version,
        "location": location,
        "has_dnn": has_dnn,
        "has_caffe": has_caffe,
        "has_onnx": has_onnx,
        "major": major,
        "python": sys.executable,
    }


def caffe_is_supported():
    """True when cv2.dnn.readNetFromCaffe exists in this interpreter."""
    return _cv2_diagnostics()["has_caffe"]


def _caffe_help_text(diag):
    python = diag["python"]
    fix_install = (
        f'  "{python}" -m pip uninstall -y cv2 opencv-python '
        "opencv-python-headless opencv-contrib-python opencv-contrib-python-headless\n"
        f'  "{python}" -m pip install --no-cache-dir "opencv-python=={CAFFE_CAPABLE_OPENCV}"'
    )
    if not diag["has_dnn"]:
        cause = (
            "The imported 'cv2' module has no .dnn submodule, so it is a stub or a\n"
            "broken install (placeholder 'cv2' PyPI package, or several\n"
            "opencv-* wheels installed on top of each other)."
        )
    elif diag["major"] >= 5:
        cause = (
            "OpenCV 5.x dropped the legacy Caffe importer. readNetFromCaffe no\n"
            "longer exists and cv2.dnn.readNet() reports\n"
            "\"Caffe importer has been removed\"."
        )
    else:
        cause = (
            "This OpenCV build was compiled without the Caffe importer, or 'cv2' is\n"
            "shadowed by a local cv2.py / cv2/ folder next to this script."
        )
    return (
        "cv2.dnn.readNetFromCaffe is not available in this OpenCV.\n\n"
        f"  OpenCV version : {diag['version']}\n"
        f"  Loaded from    : {diag['location']}\n"
        f"  Python         : {diag['python']}\n\n"
        f"CAUSE: {cause}\n\n"
        "FIX (recommended) - install an OpenCV 4.x wheel, then restart the app:\n"
        f"{fix_install}\n\n"
        "FIX (alternative) - stay on OpenCV 5 and use an ONNX model:\n"
        "  convert the .caffemodel once, save it next to the .caffemodel as\n"
        "  colorization_release_v2.onnx, or point MAGIC_COLORIZER_ONNX_MODEL at it.\n\n"
        "Also delete any cv2.py / cv2 folder / __pycache__ sitting beside this script."
    )


def load_caffe_model(prototxt_path, caffemodel_path):
    """Drop-in replacement for cv2.dnn.readNetFromCaffe that never AttributeErrors."""
    diag = _cv2_diagnostics()
    prototxt_path = str(prototxt_path)
    caffemodel_path = str(caffemodel_path)

    for label, path in (("prototxt", prototxt_path), ("caffemodel", caffemodel_path)):
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            raise CaffeUnavailableError(
                f"The {label} file is missing or empty:\n  {path}\n"
                "Delete the model cache folder and run again so it re-downloads:\n"
                f"  {MODEL_DIR}"
            )

    if diag["has_caffe"]:
        return cv2.dnn.readNetFromCaffe(prototxt_path, caffemodel_path)

    if not diag["has_dnn"]:
        raise CaffeUnavailableError(_caffe_help_text(diag))

    # The generic importer sometimes still dispatches to Caffe on 4.x builds.
    try:
        return cv2.dnn.readNet(prototxt_path, caffemodel_path)
    except cv2.error:
        pass

    # OpenCV 5 path: an ONNX conversion of the same network.
    onnx_path = os.environ.get("MAGIC_COLORIZER_ONNX_MODEL", "").strip()
    if not onnx_path:
        twin = os.path.splitext(caffemodel_path)[0] + ".onnx"
        onnx_path = twin if os.path.isfile(twin) else ""
    if onnx_path and diag["has_onnx"] and os.path.isfile(onnx_path):
        try:
            return cv2.dnn.readNetFromONNX(onnx_path)
        except cv2.error:
            pass

    raise CaffeUnavailableError(_caffe_help_text(diag))


# ---------------------------------------------------------------------------
# Audio restore (FFmpeg mux)
#
# This step used to be a bare subprocess.run(..., stderr=subprocess.PIPE) call
# in the worker thread.  On a slow or single-core machine that call could sit
# there forever, FFmpeg spinning with its error pipe open, while the window
# stayed on "Restoring the original audio…" and the finished video never
# reached its destination.  The helpers below make the step boring:
#
#   * FFmpeg's log goes to a *file*, never a pipe, so there is nothing to
#     deadlock on and a wedged encoder can always be inspected afterwards.
#   * The call is bounded: a stall watchdog kills the whole process group when
#     FFmpeg stops producing output, so no orphan process keeps spinning.
#   * The video stream is copied first (fast, no quality loss) and only
#     re-encoded to H.264 when that container layout is refused.
#   * If the audio cannot be restored the caller still keeps the colourised
#     video.  Throwing away a finished colourisation because of an audio
#     problem is never the right answer.
# ---------------------------------------------------------------------------


def _ffmpeg_timeout(frames, fps, minimum=150.0, maximum=1800.0):
    """Seconds to allow FFmpeg to finish muxing this video."""
    try:
        duration = float(frames) / float(fps) if fps else 0.0
    except (TypeError, ValueError, ZeroDivisionError):
        duration = 0.0
    if not math.isfinite(duration) or duration <= 0:
        duration = 30.0
    return max(minimum, min(maximum, duration * 8.0 + 60.0))


def _terminate_process_group(process):
    """Terminate *process* and its children without ever blocking forever."""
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
    """Run an FFmpeg command, logging to a file and watching for progress.

    Returns ``(returncode, kill_reason)``.  ``returncode`` is 0 only when
    FFmpeg exited successfully; ``-9`` marks a watchdog kill and ``-1`` means
    the process could not even be started.
    """
    try:
        log = open(log_path, "w", encoding="utf-8", errors="replace")
    except OSError as error:
        return -1, f"could not open the FFmpeg log: {error}"

    # Record the exact invocation first: if FFmpeg ever stalls, the log still
    # shows what was run, so the same command can be replayed by hand.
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
                kill_reason = (
                    "FFmpeg stopped producing output after "
                    f"{stall_timeout:.0f} s"
                )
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
    """True when *path* carries an audio track, or cannot be inspected.

    Falling back to True keeps the old behaviour (let FFmpeg try) whenever
    ffprobe is missing or confused, but skips the mux entirely for silent
    sources instead of writing the video twice.
    """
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
    """Mux *video_path* with the audio of *source* into *destination*.

    Returns ``(ok, note)``.  ``ok`` is False when the audio track could not be
    restored; the caller then keeps the silent colourised video instead.
    """
    log_path = destination + ".ffmpeg.log"
    timeout = _ffmpeg_timeout(frames, fps)
    attempts = (
        # Fast path: the colourised file is already an MP4, so its video
        # stream can be copied and only the audio needs encoding.
        ("copying the video stream", ["-c:v", "copy", "-c:a", "aac"]),
        # Compatibility path: H.264 4:2:0, which every player and browser
        # accepts, in case the copy above is refused.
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
        # Keep the log after a failure: it is the only record of why FFmpeg
        # refused the file, and a user reporting a problem can send it on.
        note += "\nFFmpeg's full log was kept at:\n" + log_path
    return False, note


class VideoColorizer:
    """Load the pretrained OpenCV DNN colorization model and colorize frames."""

    def __init__(self, progress=None, cancel_event=None, allow_download=True):
        MODEL_DIR.mkdir(parents=True, exist_ok=True)

        # Was: "if not path.exists(): download" against three broken URLs, which
        # is how an HTML page ended up cached as pts_in_hull.npy. Now every file
        # is checksum-verified before use and re-fetched when it is wrong.
        fetch_models(progress=progress, cancel_event=cancel_event,
                     allow_download=allow_download)

        # Was: cv2.dnn.readNetFromCaffe(...) - raised AttributeError on OpenCV 5.
        self.net = load_caffe_model(PROTOTXT_PATH, CAFFEMODEL_PATH)
        self._warned_nan = False

        # pts_in_hull.npy is stored as float64, but Caffe blobs are float32.
        # Feeding float64 straight in (as the original did) makes OpenCV 4.x
        # return all-NaN from forward(), so every frame came out blank white.
        points = np.load(str(POINTS_PATH))
        points = points.transpose().reshape(2, 313, 1, 1).astype(np.float32)

        # An ONNX conversion may already bake these weights in, so patch only
        # the layers that are actually present (getLayerId -> -1 when absent).
        for layer_name, blob in (
            ("class8_ab", points),
            ("conv8_313_rh", np.full((1, 313), 2.606, dtype=np.float32)),
        ):
            try:
                layer_id = self.net.getLayerId(layer_name)
            except cv2.error:
                layer_id = -1
            if layer_id >= 0:
                self.net.getLayer(layer_id).blobs = [blob]

    def colorize_frame(self, frame):
        """Return a colorized BGR frame from an OpenCV BGR input frame."""
        normalized = frame.astype(np.float32) / 255.0
        lab = cv2.cvtColor(normalized, cv2.COLOR_BGR2LAB)
        original_l = lab[:, :, 0]

        resized = cv2.resize(normalized, (224, 224))
        resized_lab = cv2.cvtColor(resized, cv2.COLOR_BGR2LAB)
        input_l = resized_lab[:, :, 0] - 50.0

        self.net.setInput(cv2.dnn.blobFromImage(input_l))
        predicted_ab = self.net.forward("class8_ab")[0].transpose((1, 2, 0))

        # Guard against a broken blob/network: NaN would clamp to pure white.
        if not np.isfinite(predicted_ab).all():
            if not self._warned_nan:
                self._warned_nan = True
                print(
                    "Warning: the colorization network returned invalid values; "
                    "frames are kept in greyscale. Re-run with --check.",
                    file=sys.stderr,
                )
            predicted_ab = np.zeros(
                (predicted_ab.shape[0], predicted_ab.shape[1], 2), dtype=np.float32
            )

        predicted_ab = cv2.resize(
            predicted_ab,
            (frame.shape[1], frame.shape[0]),
        )

        colorized_lab = np.concatenate(
            (original_l[:, :, np.newaxis], predicted_ab),
            axis=2,
        )
        colorized = cv2.cvtColor(colorized_lab, cv2.COLOR_LAB2BGR)
        colorized = np.clip(colorized, 0.0, 1.0)
        return (colorized * 255).astype(np.uint8)


class ToneColorizer:
    """Model-free fallback used when OpenCV cannot read Caffe models.

    It cannot invent real colours (that needs the trained network), but it is
    still a usable result: local contrast is stretched with CLAHE and the grey
    levels are mapped through a hand-tuned warm/teal gradient, so black-and-white
    footage comes back with a pleasant archival tint instead of a hard crash.

    Install OpenCV 4.x (or supply an ONNX model) to get true colorization.
    """

    note = (
        "OpenCV here cannot load Caffe models, so a model-free warm-tone "
        "colorization is used. Install \"opencv-python<5\" for true colorization."
    )

    # (grey level 0..1, BGR colour) - dark teal shadows -> warm highlights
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
        ).astype(np.float32)  # (256, 3) in BGR order
        self._clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

    def colorize_frame(self, frame):
        grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        grey = self._clahe.apply(grey)
        toned = self._lut[grey]
        # keep some of the crisp original luminance so detail is not washed out
        luminance = grey.astype(np.float32)[:, :, np.newaxis]
        result = 0.72 * toned + 0.28 * luminance
        return np.clip(result, 0, 255).astype(np.uint8)


def _model_backend_possible():
    """True when there is any chance of loading the real Caffe/ONNX network."""
    if caffe_is_supported():
        return True
    if os.environ.get("MAGIC_COLORIZER_ONNX_MODEL", "").strip():
        return True
    return os.path.isfile(os.path.splitext(str(CAFFEMODEL_PATH))[0] + ".onnx")


def create_colorizer(progress=None, cancel_event=None):
    """Return (colorizer, status_note).

    Prefers the trained Caffe model; falls back to ToneColorizer instead of
    killing the run when OpenCV has no Caffe importer or the download fails.
    ``progress(kind, info)`` is called while model files are fetched.
    """
    if not _model_backend_possible():
        details = _caffe_help_text(_cv2_diagnostics())
        print(details, file=sys.stderr)
        return ToneColorizer(), ToneColorizer.note

    try:
        return VideoColorizer(progress=progress, cancel_event=cancel_event), ""
    except (CaffeUnavailableError, ModelDownloadError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return ToneColorizer(), ToneColorizer.note + " Press Cancel to stop."


class MagicVideoColorizerApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("620x330")
        self.root.minsize(540, 300)

        self.input_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.status_text = tk.StringVar(value="Choose a black-and-white video to begin.")
        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker = None

        self._build_interface()
        self.root.after(100, self._process_events)

    def _build_interface(self):
        container = ttk.Frame(self.root, padding=22)
        container.pack(fill="both", expand=True)

        title = ttk.Label(
            container,
            text=APP_NAME,
            font=("TkDefaultFont", 17, "bold"),
        )
        title.pack(anchor="w")

        credit = ttk.Label(container, text=APP_CREDIT)
        credit.pack(anchor="w", pady=(2, 18))

        input_row = ttk.Frame(container)
        input_row.pack(fill="x", pady=5)

        ttk.Label(input_row, text="Input video:").pack(anchor="w")
        input_controls = ttk.Frame(input_row)
        input_controls.pack(fill="x", pady=(4, 0))

        self.input_entry = ttk.Entry(
            input_controls,
            textvariable=self.input_path,
        )
        self.input_entry.pack(side="left", fill="x", expand=True)

        self.browse_input_button = ttk.Button(
            input_controls,
            text="Browse…",
            command=self._choose_input,
        )
        self.browse_input_button.pack(side="left", padx=(8, 0))

        output_row = ttk.Frame(container)
        output_row.pack(fill="x", pady=9)

        ttk.Label(output_row, text="Save colorized video as:").pack(anchor="w")
        output_controls = ttk.Frame(output_row)
        output_controls.pack(fill="x", pady=(4, 0))

        self.output_entry = ttk.Entry(
            output_controls,
            textvariable=self.output_path,
        )
        self.output_entry.pack(side="left", fill="x", expand=True)

        self.browse_output_button = ttk.Button(
            output_controls,
            text="Browse…",
            command=self._choose_output,
        )
        self.browse_output_button.pack(side="left", padx=(8, 0))

        self.progress = ttk.Progressbar(
            container,
            mode="determinate",
            maximum=100,
        )
        self.progress.pack(fill="x", pady=(18, 6))

        self.status_label = ttk.Label(
            container,
            textvariable=self.status_text,
            wraplength=570,
        )
        self.status_label.pack(anchor="w", pady=(0, 12))

        button_row = ttk.Frame(container)
        button_row.pack(fill="x")

        self.start_button = ttk.Button(
            button_row,
            text="Colorize Video",
            command=self._start_colorization,
        )
        self.start_button.pack(side="left")

        self.cancel_button = ttk.Button(
            button_row,
            text="Cancel",
            command=self._cancel_colorization,
            state="disabled",
        )
        self.cancel_button.pack(side="left", padx=(8, 0))

        note = ttk.Label(
            container,
            text=(
                "Colorization is an AI-generated estimate. "
                "FFmpeg is needed to keep the source audio."
            ),
            wraplength=570,
        )
        note.pack(anchor="w", pady=(17, 0))

    def _choose_input(self):
        path = filedialog.askopenfilename(
            title="Choose a video",
            filetypes=[
                (
                    "Video files",
                    "*.mp4 *.avi *.mov *.mkv *.m4v *.mpeg *.mpg *.wmv",
                ),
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
            messagebox.showerror(
                "Invalid output",
                "The output path must be different from the input video.",
            )
            return

        self.cancel_event.clear()
        self.progress["value"] = 0
        self.status_text.set("Starting colorization…")
        self._set_running(True)

        self.worker = threading.Thread(
            target=self._colorize_video,
            args=(source, destination),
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
        self.start_button.configure(state="disabled" if running else "normal")
        self.cancel_button.configure(state="normal" if running else "disabled")

    def _colorize_video(self, source, destination):
        temp_path = None
        capture = None
        writer = None

        try:
            self.events.put(("status", "Loading the colorization model…"))
            def report(stage, info):
                """Forward model-download progress to the GUI thread."""
                self.events.put(("download", (stage, info)))

            colorizer, note = create_colorizer(
                progress=report, cancel_event=self.cancel_event
            )
            if note:
                self.events.put(("status", note))

            if self.cancel_event.is_set():
                self.events.put(("cancelled", None))
                return

            capture = cv2.VideoCapture(source)
            if not capture.isOpened():
                raise RuntimeError(
                    "OpenCV could not open the selected video. "
                    "Check the file and its codec."
                )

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
                    self.events.put(
                        ("status", f"Colorized {processed} frame(s)…")
                    )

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
                    ffmpeg,
                    temp_path,
                    source,
                    destination,
                    frames=processed,
                    fps=fps,
                )
            elif ffmpeg:
                # Nothing to restore: the source is a silent film. Skipping the
                # mux means one less FFmpeg run that could ever wedge.
                self.events.put(
                    ("status", "Finishing the video (the source has no audio track)…")
                )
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
                # Keep the colourised video even when the audio cannot be
                # restored, and tell the user exactly what happened.
                try:
                    shutil.move(temp_path, destination)
                    temp_path = None
                except OSError:
                    shutil.copyfile(temp_path, destination)
                first_line = (audio_note.strip().splitlines() or ["unknown problem"])[0]
                self.events.put(
                    ("done", destination + "  (saved WITHOUT audio: " + first_line + ")")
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
        """Render model-download progress in the status bar / progress bar."""
        if stage == "info":
            message = info.get("message", "")
            if message:
                self.status_text.set(message)
        elif stage == "file":
            self.status_text.set(
                "Downloading the colorization model "
                f"({info.get('index', '?')}/{info.get('total', '?')}): "
                f"{info.get('label', 'file')}"
            )
            self.progress["value"] = 0
        elif stage == "bytes":
            done = info.get("done") or 0
            total = info.get("total") or 0
            if total:
                self.status_text.set(
                    f"Downloading {info.get('label', 'model file')}: "
                    f"{done / 1048576:.1f} / {total / 1048576:.1f} MB "
                    f"({done * 100 // total}%)"
                )
            else:
                self.status_text.set(
                    f"Downloading {info.get('label', 'model file')}: "
                    f"{done / 1048576:.1f} MB"
                )
        elif stage == "verified":
            self.status_text.set(
                f"Verified {info.get('label', 'model file')}."
            )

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
    # `python magic_video_colorizer_cv2fix.py --check` explains any cv2.dnn problem
    # without opening the window (handy when the app is frozen to an .exe).
    if any(flag in {"--check", "--diagnose"} for flag in sys.argv[1:]):
        if caffe_is_supported():
            print("OK: cv2.dnn.readNetFromCaffe is available "
                  f"(OpenCV {getattr(cv2, '__version__', '?')}).")
            raise SystemExit(0)
        print("Caffe colorization model cannot be loaded here, the app would "
              "fall back to tone colorization.\n")
        print(_caffe_help_text(_cv2_diagnostics()))
        raise SystemExit(1)

    root = tk.Tk()
    app = MagicVideoColorizerApp(root)
    root.mainloop()
