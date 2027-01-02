import os
import sys
from pathlib import Path


def _log_cudnn_dlls(roots: list[Path]) -> None:
    """Protokolliert gefundene cudnn*9*.dll-Dateien im _internal- bzw. MEIPASS-Verzeichnis."""
    found: list[Path] = []
    seen: set[str] = set()

    for root in roots:
        if not root.exists():
            continue
        for dll in root.rglob("cudnn*9*.dll"):
            if not dll.is_file():
                continue
            key = str(dll.resolve()).lower()
            if key not in seen:
                seen.add(key)
                found.append(dll)

    found.sort(key=lambda p: p.name.lower())

    if found:
        names = ", ".join(p.name for p in found)
        print(f"[pyi_rth_cuda_ort] cuDNN-9 DLLs gefunden ({len(found)}): {names}", flush=True)
        for dll in found:
            print(f"[pyi_rth_cuda_ort]   - {dll}", flush=True)
    else:
        checked = ", ".join(str(r) for r in roots if r.exists())
        print(
            f"[pyi_rth_cuda_ort] WARNUNG: Keine cudnn*9*.dll gefunden (geprüft: {checked or 'keine'}).",
            flush=True,
        )


if sys.platform.startswith("win"):
    roots: list[Path] = []
    internal_dir: Path | None = None

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        internal_dir = Path(getattr(sys, "_MEIPASS", exe_dir / "_internal")).resolve()
        roots.extend([exe_dir, internal_dir, exe_dir / "_internal"])
    else:
        roots.append(Path(__file__).resolve().parent)

    candidate_dirs: list[Path] = []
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

    seen_dirs: set[str] = set()
    path_prefix: list[str] = []
    for d in candidate_dirs:
        key = str(d).lower()
        if key in seen_dirs:
            continue
        seen_dirs.add(key)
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

    log_roots = [internal_dir] if internal_dir is not None else roots
    _log_cudnn_dlls([r for r in log_roots if r is not None])