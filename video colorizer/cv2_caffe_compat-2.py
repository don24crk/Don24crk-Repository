#!/usr/bin/env python3
"""
cv2_caffe_compat.py — fixes

    AttributeError: module 'cv2.dnn' has no attribute 'readNetFromCaffe'

WHY the error happens (three distinct causes, all handled here):

  1. OpenCV 5.x removed the legacy Caffe importer.
     cv2 4.x   -> cv2.dnn.readNetFromCaffe exists
     cv2 5.0/5.1 -> attribute is GONE; cv2.dnn.readNet() raises
                    "Caffe importer has been removed. Please use
                     ONNX-converted models or use an older OpenCV version."
     Fix: run on OpenCV 4.x, or supply an ONNX model.

  2. The installed "cv2" is a stub / wrong package.
     `pip install cv2` installs a bogus placeholder, and
     opencv-python / opencv-python-headless / opencv-contrib-python
     installed side-by-side can leave a broken mix.
     Fix: uninstall the extras, install exactly one real wheel.

  3. "cv2" is shadowed by a local file/folder called cv2.py or cv2/ that
     happens to sit next to your script.  You then imported your own file.
     Fix: rename it, or run from another directory.

USAGE (drop-in replacement for cv2.dnn.readNetFromCaffe):

    from cv2_caffe_compat import caffe_read_net, CaffeUnavailableError

    try:
        net = caffe_read_net("deploy.prototxt", "model.caffemodel")
    except CaffeUnavailableError as err:
        print(err)          # human readable, tells you exactly what to do

Command line:

    python cv2_caffe_compat.py            # diagnose the current environment
    python cv2_caffe_compat.py --fix      # install a Caffe-capable OpenCV 4.x
"""

from __future__ import annotations

import importlib
import importlib.metadata as metadata
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

__all__ = [
    "CaffeUnavailableError",
    "PINNED_OPENCV",
    "caffe_read_net",
    "diagnose",
    "has_caffe_support",
    "install_compatible_opencv",
    "report",
]

# Newest OpenCV release line that still ships the Caffe importer.
PINNED_OPENCV = "4.10.0.84"
NEWEST_OPENCV_4 = "4.12.0.88"

OPENCV_DISTS = (
    "opencv-python",
    "opencv-python-headless",
    "opencv-contrib-python",
    "opencv-contrib-python-headless",
)

_CAFFE_REMOVED_MARKERS = (
    "caffe importer has been removed",
    "caffe importer",
    "no attribute 'readnetfromcaffe'",
    "has no attribute 'readnetfromcaffe'",
)

_ONNX_ENV_VAR = "MAGIC_COLORIZER_ONNX_MODEL"


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #
class CaffeUnavailableError(RuntimeError):
    """No Caffe-capable OpenCV DNN importer is available in this interpreter."""

    def __init__(self, message: str, report: Optional[dict] = None) -> None:
        super().__init__(message)
        self.report: dict = report or {}


# --------------------------------------------------------------------------- #
# Environment inspection
# --------------------------------------------------------------------------- #
def _installed_opencv_distributions() -> dict[str, str]:
    found: dict[str, str] = {}
    try:
        for dist in metadata.distributions():
            name = (dist.metadata["Name"] or "").lower()
            if name in OPENCV_DISTS:
                found[name] = dist.version
    except Exception:  # pragma: no cover - metadata is best effort
        pass
    return found


def _shadow_candidates() -> list[str]:
    """Local cv2.py / cv2 folder / cv2.so files that could hijack the import."""
    hits: list[str] = []
    for entry in sys.path:
        try:
            root = Path(entry or os.getcwd())
        except Exception:
            continue
        for name in ("cv2.py", "cv2.pyc", "cv2"):
            candidate = root / name
            try:
                if candidate.exists():
                    text = str(candidate.resolve())
                    if ("site-packages" not in text and "dist-packages" not in text
                            and text not in hits):
                        hits.append(text)
            except OSError:
                continue
    return hits


def _is_shadowed(cv2_module: Any) -> bool:
    """True if `cv2` resolved to a local file instead of the real package."""
    filename = getattr(cv2_module, "__file__", None)
    if not filename:
        return False
    path = Path(filename).resolve()
    if path.suffix in {".py", ".pyc"} and path.stem == "cv2":
        # A real OpenCV install exposes cv2/__init__.py inside site-packages.
        return "site-packages" not in str(path) and "dist-packages" not in str(path)
    return False


def diagnose(module: Any = None) -> dict:
    """Collect everything needed to explain (and fix) the missing attribute."""
    info: dict = {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "platform": sys.platform,
        "opencv_dists": _installed_opencv_distributions(),
        "imported": False,
        "cv2_version": None,
        "cv2_file": None,
        "has_dnn": False,
        "has_readNetFromCaffe": False,
        "has_readNet": False,
        "has_readNetFromONNX": False,
        "shadowed": False,
        "shadow_candidates": [],
        "import_error": None,
        "error": None,
    }

    if module is None:
        try:
            module = importlib.import_module("cv2")
        except Exception as exc:
            info["import_error"] = f"{type(exc).__name__}: {exc}"
            info["shadow_candidates"] = _shadow_candidates()
            info["shadowed"] = bool(info["shadow_candidates"])
            info["error"] = "cv2 is not installed or cannot be imported."
            return info

    info["shadow_candidates"] = _shadow_candidates()

    info["imported"] = True
    info["cv2_version"] = getattr(module, "__version__", None)
    info["cv2_file"] = getattr(module, "__file__", None)
    info["shadowed"] = _is_shadowed(module)
    info["has_dnn"] = hasattr(module, "dnn")
    dnn = getattr(module, "dnn", None)
    info["has_readNetFromCaffe"] = callable(getattr(dnn, "readNetFromCaffe", None))
    info["has_readNet"] = callable(getattr(dnn, "readNet", None))
    info["has_readNetFromONNX"] = callable(getattr(dnn, "readNetFromONNX", None))
    return info


def has_caffe_support(module: Any = None) -> bool:
    """True when this OpenCV build can import Caffe models."""
    return diagnose(module)["has_readNetFromCaffe"]


# --------------------------------------------------------------------------- #
# The actual fix
# --------------------------------------------------------------------------- #
def _validate_model_files(prototxt: str, caffemodel: str) -> None:
    problems = []
    for label, path in (("prototxt", prototxt), ("caffemodel", caffemodel)):
        if not os.path.isfile(path):
            problems.append(f"{label} not found: {path}")
        elif os.path.getsize(path) == 0:
            problems.append(f"{label} is empty (0 bytes): {path}")
    if problems:
        raise CaffeUnavailableError(
            "Model files are missing or incomplete:\n  "
            + "\n  ".join(problems)
            + "\n\nDownload the colorization model files again "
            "(colorization_deploy_v2.prototxt, "
            "colorization_release_v2.caffemodel, pts_in_hull.npy)."
        )


def _find_onnx_model(caffemodel: str) -> Optional[str]:
    """Look for a converted ONNX twin of the .caffemodel, if one exists."""
    explicit = os.environ.get(_ONNX_ENV_VAR, "").strip()
    if explicit and os.path.isfile(explicit):
        return explicit
    base = Path(caffemodel)
    for candidate in (
        base.with_suffix(".onnx"),
        base.with_name(base.stem + ".onnx"),
    ):
        if candidate.is_file() and candidate.stat().st_size > 0:
            return str(candidate)
    return None


def _removal_message(info: dict) -> str:
    version = info.get("cv2_version") or "unknown"
    file = info.get("cv2_file") or "unknown"
    lines = [
        "cv2.dnn.readNetFromCaffe is not available in this OpenCV build.",
        "",
        f"  OpenCV version : {version}",
        f"  Loaded from    : {file}",
    ]
    dists = info.get("opencv_dists") or {}
    if dists:
        lines.append(
            "  pip packages   : " + ", ".join(f"{k}=={v}" for k, v in sorted(dists.items()))
        )

    if info.get("shadowed"):
        names = "\n".join(f"  - {p}" for p in (info.get("shadow_candidates") or [])[:5])
        lines += [
            "",
            "CAUSE: a local file/folder named 'cv2' is shadowing the real package,",
            f"       so Python imported {file} instead of OpenCV.",
        ]
        if names:
            lines += ["       Suspicious paths on sys.path:", names]
        lines += [
            "FIX: rename or delete that cv2.py / cv2 folder / cv2.pyc (and the",
            "     __pycache__ next to your script), then run again.",
        ]
        return "\n".join(lines)

    if info.get("import_error"):
        lines += ["", f"cv2 could not even be imported: {info['import_error']}"]
        lines += ["", "Fix: " + f'"{sys.executable}" -m pip install "opencv-python=={PINNED_OPENCV}"']
        return "\n".join(lines)

    if not info.get("has_dnn"):
        lines += [
            "",
            "CAUSE: this 'cv2' module has no dnn submodule. It is a stub or a",
            "       broken install (e.g. the placeholder 'cv2' PyPI package, or",
            "       several opencv-* wheels installed on top of each other).",
            "FIX:",
            f'  "{sys.executable}" -m pip uninstall -y cv2 opencv-python '
            "opencv-python-headless opencv-contrib-python opencv-contrib-python-headless",
            f'  "{sys.executable}" -m pip install --no-cache-dir "opencv-python=={PINNED_OPENCV}"',
        ]
        return "\n".join(lines)

    if not info.get("has_readNetFromCaffe"):
        lines += [
            "",
            "CAUSE: OpenCV 5.x dropped the legacy Caffe importer, so",
            "       readNetFromCaffe no longer exists (cv2.dnn.readNet() reports",
            "       'Caffe importer has been removed').",
            "",
            "FIX A (recommended): use an OpenCV 4.x wheel, which still has it:",
            f'  "{sys.executable}" -m pip install --force-reinstall "opencv-python=={PINNED_OPENCV}"',
            f"  (any 4.x works; 4.12.0.88 = {NEWEST_OPENCV_4} is the newest 4.x)",
            "",
            "FIX B: keep OpenCV 5 and supply an ONNX model instead:",
            "  convert once with  pip install onnx2caffe / caffe2onnx tooling, then",
            f"  set {_ONNX_ENV_VAR}=/path/to/colorization.onnx",
            "  (OpenCV 5 still ships cv2.dnn.readNetFromONNX).",
            "",
            "FIX C: pin it in your requirements to avoid the regression:",
            f"  echo \"opencv-python<5\" >> requirements.txt",
        ]
        return "\n".join(lines)

    return "\n".join(lines + ["", "Caffe importer appears to be available."])


def caffe_read_net(
    prototxt: str,
    caffemodel: str,
    *,
    module: Any = None,
) -> Any:
    """Return a cv2.dnn Net loaded from a Caffe prototxt + caffemodel.

    Works on OpenCV 4.x (uses readNetFromCaffe), degrades to the generic
    readNet importer, then to an ONNX twin of the model, and finally raises
    CaffeUnavailableError with an exact, copy-pasteable fix.
    """
    prototxt = str(prototxt)
    caffemodel = str(caffemodel)

    if module is None:
        try:
            module = importlib.import_module("cv2")
        except Exception as exc:
            info = diagnose(None)
            info["import_error"] = f"{type(exc).__name__}: {exc}"
            raise CaffeUnavailableError(_removal_message(info), info) from exc

    info = diagnose(module)
    _validate_model_files(prototxt, caffemodel)

    dnn = getattr(module, "dnn", None)
    if dnn is None:
        raise CaffeUnavailableError(_removal_message(info), info)

    last_error: Optional[BaseException] = None

    # --- attempt 1: the API the code originally called --------------------- #
    reader = getattr(dnn, "readNetFromCaffe", None)
    if callable(reader):
        try:
            return reader(prototxt, caffemodel)
        except Exception as exc:  # bad prototxt/caffemodel pair -> keep trying
            last_error = exc
            if any(marker in str(exc).lower() for marker in _CAFFE_REMOVED_MARKERS):
                raise CaffeUnavailableError(_removal_message(info), info) from exc

    # --- attempt 2: the generic importer (infers Caffe from the files) ----- #
    read_net = getattr(dnn, "readNet", None)
    if callable(read_net):
        for args in (
            (prototxt, caffemodel),
            (caffemodel, "", "Caffe"),
            (prototxt, caffemodel, "Caffe"),
        ):
            try:
                return read_net(*args)
            except Exception as exc:
                last_error = exc
                text = str(exc).lower()
                if any(marker in text for marker in _CAFFE_REMOVED_MARKERS):
                    break  # importer is gone; no point retrying other spellings

    # --- attempt 3: an ONNX conversion of the same model ------------------- #
    onnx_model = _find_onnx_model(caffemodel)
    if onnx_model:
        onnx_reader = getattr(dnn, "readNetFromONNX", None)
        if callable(onnx_reader):
            try:
                return onnx_reader(onnx_model)
            except Exception as exc:
                last_error = exc

    message = _removal_message(info)
    if last_error is not None:
        message += f"\n\nLast OpenCV error:\n  {type(last_error).__name__}: {last_error}"
    raise CaffeUnavailableError(message, info) from last_error


# --------------------------------------------------------------------------- #
# Optional: repair the environment from Python
# --------------------------------------------------------------------------- #
def _preferred_distribution() -> str:
    """Keep whatever OpenCV flavour is already installed (headless stays headless)."""
    installed = _installed_opencv_distributions()
    for name in (
        "opencv-contrib-python",
        "opencv-python",
        "opencv-contrib-python-headless",
        "opencv-python-headless",
    ):
        if name in installed:
            return name
    return "opencv-python"


def install_compatible_opencv(
    python: str = sys.executable,
    version: str = PINNED_OPENCV,
    distribution: Optional[str] = None,
) -> str:
    """pip-install a Caffe-capable OpenCV 4.x into the current interpreter."""
    distribution = distribution or _preferred_distribution()
    uninstall = [
        python, "-m", "pip", "uninstall", "-y", "cv2", "opencv-python",
        "opencv-python-headless", "opencv-contrib-python",
        "opencv-contrib-python-headless",
    ]
    install = [
        python, "-m", "pip", "install", "--no-cache-dir",
        "--force-reinstall", f"{distribution}=={version}",
    ]
    output = []
    for command in (uninstall, install):
        result = subprocess.run(command, capture_output=True, text=True)
        output.append("$ " + " ".join(command) + "\n" + (result.stdout + result.stderr).strip())
        if result.returncode != 0 and "uninstall" in command:
            continue  # "nothing to uninstall" is fine
        if result.returncode != 0:
            raise CaffeUnavailableError("pip could not install OpenCV.\n\n" + "\n\n".join(output))

    # Verify in a fresh interpreter: this process still holds the old module.
    check = (
        "import cv2, sys;"
        "print('cv2', cv2.__version__);"
        "sys.exit(0 if hasattr(cv2.dnn, 'readNetFromCaffe') else 3)"
    )
    verify = subprocess.run([python, "-c", check], capture_output=True, text=True)
    output.append("$ verify\n" + (verify.stdout + verify.stderr).strip())
    if verify.returncode != 0:
        hint = (
            "Installed, but verification failed. If the error above mentions "
            "libGL.so.1 / libgl1, this machine is headless: use the headless "
            "wheel instead:\n"
            f'  "{python}" -m pip install --force-reinstall '
            f'"opencv-python-headless=={version}"'
        )
        raise CaffeUnavailableError("\n\n".join(output) + "\n\n" + hint)
    return "\n\n".join(output) + "\n\nRestart your program - Caffe models can now be loaded."


def report(module: Any = None) -> str:
    """Human readable one-shot diagnosis."""
    info = diagnose(module)
    header = [
        "OpenCV / cv2.dnn Caffe support check",
        "-" * 40,
        f"python        : {info['python']}  ({info['executable']})",
        f"platform      : {info['platform']}",
        f"cv2 version   : {info['cv2_version']}",
        f"cv2 file      : {info['cv2_file']}",
        f"pip packages  : {info['opencv_dists'] or 'none found'}",
        f"cv2.dnn       : {'yes' if info['has_dnn'] else 'NO'}",
        f"readNetFromCaffe : {'yes' if info['has_readNetFromCaffe'] else 'NO'}",
        f"readNet          : {'yes' if info['has_readNet'] else 'NO'}",
        f"readNetFromONNX  : {'yes' if info['has_readNetFromONNX'] else 'NO'}",
        f"shadowed by local file : {'YES' if info['shadowed'] else 'no'}",
    ]
    if info["has_readNetFromCaffe"]:
        return "\n".join(header + ["", "OK - Caffe models can be loaded here."])
    return "\n".join(header + ["", _removal_message(info)])


def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--fix" in argv:
        print(install_compatible_opencv())
        return 0
    print(report())
    if not has_caffe_support():
        print("\nRun 'python cv2_caffe_compat.py --fix' to install a compatible OpenCV.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
