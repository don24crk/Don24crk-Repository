import os
import sys
from pathlib import Path

if sys.platform.startswith("win"):
    roots = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        internal_dir = Path(getattr(sys, "_MEIPASS", exe_dir / "_internal")).resolve()
        roots.extend([exe_dir, internal_dir, exe_dir / "_internal"])
    else:
        roots.append(Path(__file__).resolve().parent)

    candidate_dirs = []
    for root in roots:
        if not root.exists():
            continue
        candidate_dirs.append(root)
        for rel in (
            Path("onnxruntime") / "capi",
            Path("nvidia") / "cudnn" / "bin",
            Path("nvidia") / "cublas" / "bin",
            Path("nvidia") / "cuda_runtime" / "bin",
        ):
            p = root / rel
            if p.is_dir():
                candidate_dirs.append(p)
        nvidia_dir = root / "nvidia"
        if nvidia_dir.is_dir():
            for bin_dir in nvidia_dir.rglob("bin"):
                if bin_dir.is_dir():
                    candidate_dirs.append(bin_dir)

    seen = set()
    path_prefix = []
    for d in candidate_dirs:
        key = str(d).lower()
        if key in seen:
            continue
        seen.add(key)
        path_prefix.append(str(d))
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(str(d))
            except OSError:
                pass

    if path_prefix:
        os.environ["PATH"] = (
            os.pathsep.join(path_prefix) + os.pathsep + os.environ.get("PATH", "")
        )