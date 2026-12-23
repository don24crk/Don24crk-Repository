"""
don24crks 2D Jump n Run Maker
Coded by don24crk in Python 3.12
Integrierte Engines: don24crks_engine.py & don24crks_giana.py (coded by don24crk)
"""

from collections import deque, Counter
import argparse
import os
import re
import queue
import sys
import json
import copy
import math
import struct
import shutil
import subprocess
import tempfile
import threading
import importlib.util
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, simpledialog
import pygame

try:
    from PIL import Image as _PILImage
except Exception:
    _PILImage = None

from pathlib import Path as _Path
Path = _Path   # Alias: der Maker-Teil nutzt an einigen Stellen Path(...) statt _Path(...)
import traceback as _traceback


def init_pygame_first(with_mixer: bool = True) -> None:
    """Initialisiert pygame grundsätzlich zuerst (vor Mixer, Joystick, Font und Display)."""
    if not pygame.get_init():
        pygame.init()
    if with_mixer:
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(22050, -16, 1, 512)
        except pygame.error:
            pass


init_pygame_first(with_mixer=True)


def _is_protected_system_dir(path: _Path) -> bool:
    """Prüft, ob ein Pfad in geschützten Systemverzeichnissen (z. B. Windows/System32) liegt."""
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    low = str(resolved).replace("/", "\\").lower()
    windir = os.environ.get("WINDIR", r"C:\Windows").replace("/", "\\").lower().rstrip("\\")
    protected_prefixes = (
        f"{windir}\\system32",
        f"{windir}\\syswow64",
        f"{windir}\\winsxs",
        "/usr",
        "/bin",
        "/sbin",
        "/etc",
        "/var",
    )
    return low == windir or any(
        low == p or low.startswith(p + "\\") or low.startswith(p + "/") for p in protected_prefixes
    )


def _is_writable_dir(path: _Path) -> bool:
    """Prüft fehlertolerant per Schreibprobe, ob ein Ordner beschreibbar ist."""
    if _is_protected_system_dir(path):
        return False
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".don24crk_write_probe_{os.getpid()}"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def get_writable_app_dir() -> _Path:
    """Liefert ein beschreibbares Basisverzeichnis (Env -> Skript/EXE -> AppData/Home -> TEMP)."""
    candidates: list[_Path] = []

    env_dir = os.environ.get("DON24CRK_APP_DIR")
    if env_dir:
        candidates.append(_Path(env_dir).expanduser())

    if getattr(sys, "frozen", False):
        candidates.append(_Path(sys.executable).resolve().parent)
    else:
        try:
            candidates.append(_Path(__file__).resolve().parent)
        except NameError:
            pass

    if os.name == "nt":
        local_appdata = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if local_appdata:
            candidates.append(_Path(local_appdata) / "don24crk_maker")
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME")
        if xdg_data:
            candidates.append(_Path(xdg_data) / "don24crk_maker")
        candidates.append(_Path.home() / ".local" / "share" / "don24crk_maker")

    candidates.append(_Path(tempfile.gettempdir()) / "don24crk_maker")

    seen: set[str] = set()
    for cand in candidates:
        key = str(cand).lower()
        if key in seen:
            continue
        seen.add(key)
        if _is_writable_dir(cand):
            return cand

    fallback = _Path(tempfile.gettempdir())
    try:
        fallback.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return fallback


def safe_mkdir(target: _Path, fallback_root: _Path | None = None) -> _Path:
    """Erstellt ein Verzeichnis fehlertolerant und weicht bei OSError auf einen beschreibbaren Ort aus."""
    if not _is_protected_system_dir(target):
        try:
            target.mkdir(parents=True, exist_ok=True)
            if _is_writable_dir(target):
                return target
        except OSError:
            pass

    root = fallback_root if (fallback_root is not None and _is_writable_dir(fallback_root)) else get_writable_app_dir()
    alt = root / (target.name or "dir")
    try:
        alt.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return alt


def _deep_merge_dict(base: dict, override: dict) -> dict:
    """Führt verschachtelte Projekt-Dictionaries zusammen, ohne Standard-Strukturen zu verlieren."""
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge_dict(base[k], v)
        else:
            base[k] = copy.deepcopy(v)
    return base


def candidate_roots() -> list[_Path]:
    roots: list[_Path] = []
    writable = get_writable_app_dir()
    roots.append(writable)

    if getattr(sys, "frozen", False):
        exe_dir = _Path(sys.executable).resolve().parent
        if not _is_protected_system_dir(exe_dir):
            roots.append(exe_dir)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(_Path(meipass).resolve())
    else:
        try:
            roots.append(_Path(__file__).resolve().parent)
        except NameError:
            pass

    cwd = _Path.cwd().resolve()
    if not _is_protected_system_dir(cwd):
        roots.append(cwd)

    unique: list[_Path] = []
    for r in roots:
        if r not in unique:
            unique.append(r)
    return unique


def resolve_game_file(
    rel_or_abs: str | os.PathLike,
    subdirs=(
        "",
        "levels",
        "giana_assets",
        "giana_assets/sprites",
        "giana_assets/tiles",
        "giana_assets/sounds",
    ),
) -> _Path | None:
    raw = _Path(rel_or_abs)
    if raw.is_absolute():
        return raw if raw.is_file() else None

    for root in candidate_roots():
        direct = root / raw
        if direct.is_file():
            return direct
        for sub in subdirs:
            cand = (root / sub / raw) if sub else (root / raw)
            if cand.is_file():
                return cand
            by_name = (root / sub / raw.name) if sub else (root / raw.name)
            if by_name.is_file():
                return by_name
    return None


def install_crash_hook(log_name: str = "crash.log") -> None:
    log_dir = safe_mkdir(get_writable_app_dir() / "logs", get_writable_app_dir())
    log_path = log_dir / log_name

    def _excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, (SystemExit, KeyboardInterrupt)):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        text = "".join(_traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            log_path.write_text(text, encoding="utf-8")
        except OSError:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook


def set_display_mode_safe(size: tuple[int, int], flags: int) -> pygame.Surface:
    """Erstellt das pygame-Display mit Fallbacks, falls SDL keinen Renderer anlegen kann."""
    init_pygame_first(with_mixer=False)
    if not pygame.display.get_init():
        pygame.display.init()

    candidates: list[tuple[int, str | None]] = [
        (flags, None),
        (flags & ~getattr(pygame, "SCALED", 0), None),
        (flags & ~getattr(pygame, "SCALED", 0) & ~getattr(pygame, "FULLSCREEN", 0), None),
    ]

    for candidate_flags, _ in candidates:
        try:
            surf = pygame.display.set_mode(size, candidate_flags)
            if not pygame.font.get_init():
                pygame.font.init()
            return surf
        except pygame.error:
            continue

    base_windowed = flags & ~getattr(pygame, "SCALED", 0) & ~getattr(pygame, "FULLSCREEN", 0)
    prev_driver = os.environ.get("SDL_RENDER_DRIVER")
    try:
        for driver in ("software", "opengl", "opengles2", "direct3d11", "direct3d"):
            os.environ["SDL_RENDER_DRIVER"] = driver
            try:
                pygame.display.quit()
                pygame.display.init()
                surf = pygame.display.set_mode(size, base_windowed)
                if not pygame.font.get_init():
                    pygame.font.init()
                return surf
            except pygame.error:
                continue
    finally:
        if prev_driver is None:
            os.environ.pop("SDL_RENDER_DRIVER", None)
        else:
            os.environ["SDL_RENDER_DRIVER"] = prev_driver

    surf = pygame.display.set_mode(size, base_windowed)
    if not pygame.font.get_init():
        pygame.font.init()
    return surf


APP_TITLE = "Giana Sisters - don24crks jump n run engine - Edition (Maker)"
ICON_FILENAME = "don24crk_maker.ico"
FALLBACK_WEBP_FILENAME = "ico.webp"
ENGINE_CORE_FILENAME = "don24crks_engine.py"
GIANA_ENGINE_FILENAME = "don24crks_giana.py"
GIANA_ASSETS_DIRNAME = "giana_assets"
LEVELS_DIRNAME = "levels"

COLORKEY_007F7F: tuple[int, int, int] = (0, 127, 127)
COLORKEY_40BFBF: tuple[int, int, int] = (64, 191, 191)
TRANSPARENT_KEY_COLORS: tuple[tuple[int, int, int], ...] = (
    COLORKEY_007F7F,
    COLORKEY_40BFBF,
    (255, 0, 255),
    (0, 255, 0),
    (0, 255, 255),
)

GIANA_SHEETS_MAP: dict[str, dict[str, str]] = {
    "player.png": {"role": "player", "label": "Player (Player Sheet)"},
    "giana_sisters.png": {"role": "player", "label": "Giana Sisters (Player Sheet)"},
    "enemies.png": {"role": "enemy", "label": "Enemies (Gegner Sheet)"},
    "stage_01.png": {"role": "tilesheet", "label": "Stage 01 (Tilesheet)"},
    "stage_02.png": {"role": "tilesheet", "label": "Stage 02 (Tilesheet)"},
}

STAGE_SHEET_SPECS: dict[str, dict] = {
    "stage_01.png": {
        "label": "Stage 01",
        "ground": (40, 136, 24, 24),
        "brick": (344, 24, 24, 16),
        "star": (368, 24, 24, 16),
        "stair": (1640, 120, 24, 16),
        "pipe_box": (560, 60, 60, 76),
        "cave_box": (1984, 88, 64, 48),
        "bushes": [(54, 100, 46, 36), (158, 100, 36, 36)],
        "water": None,
    },
    "stage_02.png": {
        "label": "Stage 02",
        "ground": (24, 128, 24, 24),
        "brick": (168, 80, 24, 16),
        "star": (120, 80, 24, 16),
        "stair": (1136, 0, 24, 16),
        "pipe_box": (310, 70, 70, 58),
        "cave_box": (1976, 72, 72, 56),
        "bushes": [],
        "water": (1800, 146, 32, 14),
    },
}

LEVEL_THEME_LABELS = ["Stage 1 (braun)", "Stage 2 (rot, Wasser)"]

PLAYER_SHEET_COORDS: dict[str, list[tuple[int, int, int, int]]] = {
    "normal_right": [(1 + 25 * i, 1 + 22 * 0, 24, 21) for i in range(7)],
    "normal_left": [(1 + 25 * i, 1 + 22 * 1, 24, 21) for i in range(7)],
    "punk_right": [(1 + 25 * i, 1 + 22 * 3, 24, 21) for i in range(7)],
    "punk_left": [(1 + 25 * i, 1 + 22 * 4, 24, 21) for i in range(7)],
    "skull": [(1 + 25 * i, 45, 24, 21) for i in range(3)],
    "cheer": [(176, 1, 24, 21)],
}

ENEMY_SHEET_COORDS: dict[str, dict] = {
    "E": {"left": 34, "right": 49, "w": 24, "h": 14, "xs": [1, 26, 51], "dead": 76},
    "e": {"left": 108, "right": 128, "w": 24, "h": 19, "xs": [1, 26, 51], "dead": 76},
    "c": {"left": 148, "right": 159, "w": 20, "h": 10, "xs": [1, 22, 43, 64], "dead": 85},
    "m": {"left": 1, "right": 1, "w": 24, "h": 17, "xs": [1, 26], "dead": 51},
    "F": {"left": 64, "right": 86, "w": 24, "h": 21, "xs": [1, 26, 51, 76], "dead": None},
}

MAX_SPRITE_W = 24
MAX_SPRITE_H = 21
TILE_SIZE = 24
GRID_W = 80
GRID_H = 14

PLAYER_SPRITE_SIZE = (24, 21)
ENEMY_SPRITE_SIZE = (24, 21)
COIN_SPRITE_SIZE = (16, 16)
DIRT_TILE_SIZE = (24, 21)
GRASS_TILE_SIZE = (24, 10)
PLANK_TILE_SIZE = (24, 10)
SEMI_TRANSPARENT_ALPHA = 220
ASSETS_KEYS_FOR_STD = ("player", "enemy", "coin", "dirt", "grass", "plank")

IMAGE_FILETYPES = [
    ("Unterstützte Grafiken (PNG, JPG, JPEG, WEBP, BMP, GIF)", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"),
    ("JPEG Grafiken", "*.jpg *.jpeg"),
    ("WebP Grafiken", "*.webp"),
    ("PNG Grafiken", "*.png"),
    ("Alle Dateien", "*.*"),
]


def find_python_command() -> list[str] | None:
    """Liefert einen echten Python-Interpreter. In der gefrorenen Maker-EXE ist sys.executable die EXE selbst."""
    if not getattr(sys, "frozen", False):
        return [sys.executable]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    candidates: list[list[str]] = []
    if os.name == "nt":
        candidates += [["py", "-3.12"], ["py", "-3"]]
    candidates += [["python"], ["python3"]]
    for cmd in candidates:
        if shutil.which(cmd[0]) is None:
            continue
        try:
            r = subprocess.run(
                [*cmd, "-c", "import sys; print(sys.version_info[0])"],
                capture_output=True, text=True, timeout=20, creationflags=creationflags,
            )
            if r.returncode == 0 and r.stdout.strip() == "3":
                return cmd
        except Exception:
            continue
    return None


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """Beendet einen Prozess samt Kindprozessen (cmd.exe -> python -> Spielfenster)."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return
        except Exception:
            pass
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


class BuildCanvasRunner:
    """Führt build.bat --test asynchron aus und streamt Status/Log in ein tk.Canvas."""

    def __init__(self, parent: tk.Misc, on_finished=None, on_line=None):
        self.parent = parent
        self.on_finished = on_finished
        self.on_line = on_line
        self._proc_lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.queue: queue.Queue = queue.Queue()
        self._poll_job: str | None = None
        self._lines: list[str] = []
        self._tail_path: str | None = None
        self._tail_pos = 0

        self.canvas = tk.Canvas(parent, bg="#141820", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.status_id = self.canvas.create_text(
            16, 16, anchor="nw", fill="#7dd3fc",
            font=("Consolas", 11, "bold"), text="Bereit für Testlauf (build.bat --test)",
        )
        self.log_id = self.canvas.create_text(
            16, 44, anchor="nw", fill="#e5e7eb",
            font=("Consolas", 10), text="", width=900,
        )
        self.canvas.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        self.canvas.itemconfigure(self.log_id, width=max(240, event.width - 32))

    def is_running(self) -> bool:
        with self._proc_lock:
            return self.proc is not None and self.proc.poll() is None

    def start(
        self,
        bat_path: str,
        work_dir: str,
        log_path: str,
        extra_args: list[str] | None = None,
        tail_path: str | None = None,
    ):
        self.stop()
        self._tail_path = tail_path
        self._tail_pos = 0
        if tail_path:
            try:
                os.remove(tail_path)
            except OSError:
                pass
        args = extra_args if extra_args is not None else ["--test"]
        self._lines.clear()
        self.canvas.itemconfigure(
            self.status_id, fill="#fbbf24",
            text=f"Testlauf aktiv: {os.path.basename(bat_path)} {' '.join(args)}",
        )
        self.canvas.itemconfigure(self.log_id, text="")

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        cmd = ["cmd.exe", "/d", "/c", bat_path, *args] if os.name == "nt" else [bat_path, *args]

        def worker():
            rc = 1
            try:
                safe_mkdir(_Path(log_path).parent, _Path(work_dir))
                with open(log_path, "w", encoding="utf-8", errors="replace") as log_f:
                    proc = subprocess.Popen(
                        cmd, cwd=work_dir, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace",
                        creationflags=creationflags,
                    )
                    with self._proc_lock:
                        self.proc = proc
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        clean = line.rstrip("\r\n")
                        try:
                            log_f.write(clean + "\n")
                            log_f.flush()
                        except OSError:
                            pass
                        self.queue.put(("line", clean))
                    rc = proc.wait()
                with self._proc_lock:
                    if self.proc is proc:
                        self.proc = None
                self.queue.put(("done", rc))
            except Exception as exc:
                with self._proc_lock:
                    self.proc = None
                self.queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self._schedule_poll()

    def stop(self):
        if self._poll_job is not None:
            try:
                self.parent.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        with self._proc_lock:
            proc = self.proc
            self.proc = None
        if proc is not None:
            _kill_process_tree(proc)

    def _read_tail(self):
        if not self._tail_path or not os.path.isfile(self._tail_path):
            return
        try:
            with open(self._tail_path, "rb") as f:
                f.seek(self._tail_pos)
                chunk = f.read()
                self._tail_pos = f.tell()
        except OSError:
            return
        if chunk:
            for ln in chunk.decode("utf-8", errors="replace").splitlines():
                self.queue.put(("line", ln))

    def _schedule_poll(self):
        try:
            if self.parent.winfo_exists():
                self._poll_job = self.parent.after(60, self._poll_queue)
        except tk.TclError:
            self._poll_job = None

    def _poll_queue(self):
        self._poll_job = None
        finished = False
        self._read_tail()
        while True:
            try:
                kind, payload = self.queue.get_nowait()
            except queue.Empty:
                break

            if kind == "line":
                self._lines.append(payload)
                self._lines = self._lines[-32:]
                self.canvas.itemconfigure(self.log_id, text="\n".join(self._lines))
                if self.on_line:
                    self.on_line(payload)
            elif kind == "done":
                self._read_tail()
                while True:
                    try:
                        k2, p2 = self.queue.get_nowait()
                    except queue.Empty:
                        break
                    if k2 == "line":
                        self._lines.append(p2)
                self._lines = self._lines[-32:]
                self.canvas.itemconfigure(self.log_id, text="\n".join(self._lines))
                ok = payload == 0
                self.canvas.itemconfigure(
                    self.status_id, fill="#4ade80" if ok else "#f87171",
                    text=f"Testlauf beendet (Exit-Code {payload})",
                )
                finished = True
                if self.on_finished:
                    self.on_finished(payload)
            elif kind == "error":
                self.canvas.itemconfigure(self.status_id, fill="#f87171", text=f"Fehler: {payload}")
                finished = True
                if self.on_finished:
                    self.on_finished(1)

        if not finished:
            self._schedule_poll()


def clamp_max_24x21(w: int, h: int) -> tuple[int, int]:
    return (max(1, min(MAX_SPRITE_W, int(w))), max(1, min(MAX_SPRITE_H, int(h))))


def resource_path(relative_path: str) -> str:
    resolved = resolve_game_file(relative_path)
    if resolved is not None:
        return str(resolved)
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(script_dir, relative_path)


def ensure_giana_assets_dirs(base_dir: str | os.PathLike | None = None) -> str:
    """Legt ausschließlich giana_assets/ (inkl. Unterordnern) fehlertolerant an."""
    app_root = get_writable_app_dir()
    root_path = _Path(base_dir) if base_dir else app_root
    if not _is_writable_dir(root_path):
        root_path = app_root

    giana_root = safe_mkdir(root_path / GIANA_ASSETS_DIRNAME, app_root)
    for sub in ("sprites", "tiles", "sounds"):
        safe_mkdir(giana_root / sub, giana_root)
    return str(giana_root)


def ensure_standard_assets_dirs(base_dir: str | os.PathLike | None = None) -> str:
    """Alias auf ensure_giana_assets_dirs (kein separater assets/-Ordner)."""
    return ensure_giana_assets_dirs(base_dir)


def ensure_levels_dir(base_dir: str | os.PathLike | None = None) -> str:
    """Legt nur den Ordner levels/ an (ohne Beispiel-/Platzhalter-Level)."""
    app_root = get_writable_app_dir()
    root_path = _Path(base_dir) if base_dir else app_root
    if not _is_writable_dir(root_path):
        root_path = app_root
    return str(safe_mkdir(root_path / LEVELS_DIRNAME, app_root))


def load_pygame_image_alpha(path: str) -> pygame.Surface:
    init_pygame_first(with_mixer=False)
    if not pygame.display.get_init():
        pygame.display.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((1, 1), pygame.NOFRAME)
    surf = pygame.image.load(path)
    surf.set_colorkey(None)
    return surf.convert_alpha()


def _flood_clear_key_edges(surf: pygame.Surface, tolerance: float = 16.0) -> None:
    w, h = surf.get_size()
    if w <= 0 or h <= 0:
        return
    edge_coords = (
        [(x, 0) for x in range(w)]
        + [(x, h - 1) for x in range(w)]
        + [(0, y) for y in range(1, h - 1)]
        + [(w - 1, y) for y in range(1, h - 1)]
    )
    visited: set[tuple[int, int]] = set()
    q: deque[tuple[int, int]] = deque()
    tol_sq = tolerance * tolerance

    surf.lock()
    try:
        def is_key_pixel(px: pygame.Color) -> bool:
            if px.a <= 8:
                return True
            r, g, b = px.r, px.g, px.b
            for kr, kg, kb in TRANSPARENT_KEY_COLORS:
                if (r - kr) ** 2 + (g - kg) ** 2 + (b - kb) ** 2 <= tol_sq:
                    return True
            return False

        for x, y in edge_coords:
            if (x, y) not in visited and is_key_pixel(surf.get_at((x, y))):
                visited.add((x, y))
                q.append((x, y))

        while q:
            cx, cy = q.popleft()
            surf.set_at((cx, cy), (0, 0, 0, 0))
            for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                    if is_key_pixel(surf.get_at((nx, ny))):
                        visited.add((nx, ny))
                        q.append((nx, ny))
    finally:
        surf.unlock()


def _defringe_key_halo(surf: pygame.Surface, keys, tol: float = 40.0) -> None:
    """Entfernt Farbsäume (z. B. Magenta/Cyan-Reste) an Pixeln, die direkt an Transparenz grenzen."""
    if not keys:
        return
    w, h = surf.get_size()
    tol_sq = tol * tol
    kl = list(keys)
    clear: list[tuple[int, int]] = []
    for y in range(h):
        for x in range(w):
            c = surf.get_at((x, y))
            if c.a == 0:
                continue
            near_clear = (
                (x > 0 and surf.get_at((x - 1, y)).a == 0)
                or (x < w - 1 and surf.get_at((x + 1, y)).a == 0)
                or (y > 0 and surf.get_at((x, y - 1)).a == 0)
                or (y < h - 1 and surf.get_at((x, y + 1)).a == 0)
            )
            if not near_clear:
                continue
            if any((c.r - kr) ** 2 + (c.g - kg) ** 2 + (c.b - kb) ** 2 <= tol_sq for kr, kg, kb in kl):
                clear.append((x, y))
    for pos in clear:
        surf.set_at(pos, (0, 0, 0, 0))


def fix_sprite_transparency(
    surf: pygame.Surface,
    kind: str = "generic",
    tolerance: float = 24.0,
) -> pygame.Surface:
    """Behebt Transparenz- und Halo-Fehler automatisch für Player-, Gegner- und Tile-Sprites."""
    out = surf.copy().convert_alpha()
    ck = out.get_colorkey()
    out.set_colorkey(None)
    w, h = out.get_size()
    if w <= 0 or h <= 0:
        return out

    key_tol_sq = 144.0
    removed_keys: set[tuple[int, int, int]] = set()
    out.lock()
    try:
        for y in range(h):
            for x in range(w):
                px = out.get_at((x, y))
                r, g, b, a = px.r, px.g, px.b, px.a
                if a <= 8:
                    out.set_at((x, y), (0, 0, 0, 0))
                    continue
                if ck is not None and (r - ck[0]) ** 2 + (g - ck[1]) ** 2 + (b - ck[2]) ** 2 <= key_tol_sq:
                    removed_keys.add((ck[0], ck[1], ck[2]))
                    out.set_at((x, y), (0, 0, 0, 0))
                    continue
                hit = None
                for kr, kg, kb in TRANSPARENT_KEY_COLORS:
                    if (r - kr) ** 2 + (g - kg) ** 2 + (b - kb) ** 2 <= key_tol_sq:
                        hit = (kr, kg, kb)
                        break
                if hit is not None:
                    removed_keys.add(hit)
                    out.set_at((x, y), (0, 0, 0, 0))
                    continue
                if kind in ("player", "enemy") and a < 48:
                    out.set_at((x, y), (0, 0, 0, 0))
    finally:
        out.unlock()

    _flood_clear_key_edges(out, tolerance=max(16.0, tolerance * 0.7))

    total = w * h
    opaque_count = pygame.mask.from_surface(out, 250).count()
    transparent_frac = 1.0 - (opaque_count / float(total))
    allow_bg_guess = kind != "tile" and transparent_frac < 0.02 and w > 1 and h > 1

    if allow_bg_guess:
        edge_coords = (
            [(x, 0) for x in range(w)]
            + [(x, h - 1) for x in range(w)]
            + [(0, y) for y in range(1, h - 1)]
            + [(w - 1, y) for y in range(1, h - 1)]
        )
        opaque_edges = [(c.r, c.g, c.b) for x, y in edge_coords for c in (out.get_at((x, y)),) if c.a > 128]
        if opaque_edges:
            bg_rgb = max(set(opaque_edges), key=opaque_edges.count)
            min_hits = max(2, len(edge_coords) // 4)
            if opaque_edges.count(bg_rgb) >= min_hits:
                tol_sq = tolerance * tolerance
                bgr, bgg, bgb = bg_rgb
                visited: set[tuple[int, int]] = set()
                q: deque[tuple[int, int]] = deque()
                for x, y in edge_coords:
                    if (x, y) not in visited:
                        px = out.get_at((x, y))
                        if px.a == 0 or (px.r - bgr) ** 2 + (px.g - bgg) ** 2 + (px.b - bgb) ** 2 <= tol_sq:
                            visited.add((x, y))
                            q.append((x, y))
                while q:
                    cx, cy = q.popleft()
                    for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                        if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                            npx = out.get_at((nx, ny))
                            if npx.a == 0 or (npx.r - bgr) ** 2 + (npx.g - bgg) ** 2 + (npx.b - bgb) ** 2 <= tol_sq:
                                visited.add((nx, ny))
                                q.append((nx, ny))
                if len(visited) <= int(total * 0.85):
                    for pos in visited:
                        out.set_at(pos, (0, 0, 0, 0))
                    removed_keys.add((bgr, bgg, bgb))

    if removed_keys:
        _defringe_key_halo(out, removed_keys)

    return out.convert_alpha()


def _pil_detect_bg_color(rgba):
    extrema = rgba.getextrema()
    if extrema[3][0] < 250:
        return None
    w, h = rgba.size
    corners = [
        rgba.getpixel((0, 0)),
        rgba.getpixel((w - 1, 0)),
        rgba.getpixel((0, h - 1)),
        rgba.getpixel((w - 1, h - 1)),
    ]
    most_common, count = Counter(corners).most_common(1)[0]
    return most_common if count >= 2 else None


def _pil_find_islands(rgba, bg_color, tolerance: int = 16, min_size: int = 4) -> list[tuple[int, int, int, int]]:
    width, height = rgba.size
    pixels = rgba.load()

    def is_fg(x: int, y: int) -> bool:
        r, g, b, a = pixels[x, y]
        if a <= 12:
            return False
        if any((r - kr) ** 2 + (g - kg) ** 2 + (b - kb) ** 2 <= 144 for kr, kg, kb in TRANSPARENT_KEY_COLORS):
            return False
        if bg_color is not None:
            if (
                abs(r - bg_color[0]) <= tolerance
                and abs(g - bg_color[1]) <= tolerance
                and abs(b - bg_color[2]) <= tolerance
            ):
                return False
        return True

    visited = set()
    boxes = []
    for y in range(height):
        for x in range(width):
            if (x, y) not in visited and is_fg(x, y):
                min_x = max_x = x
                min_y = max_y = y
                stack = [(x, y)]
                visited.add((x, y))
                while stack:
                    cx, cy = stack.pop()
                    if cx < min_x:
                        min_x = cx
                    if cx > max_x:
                        max_x = cx
                    if cy < min_y:
                        min_y = cy
                    if cy > max_y:
                        max_y = cy
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            nx, ny = cx + dx, cy + dy
                            if (
                                0 <= nx < width
                                and 0 <= ny < height
                                and (nx, ny) not in visited
                                and is_fg(nx, ny)
                            ):
                                visited.add((nx, ny))
                                stack.append((nx, ny))
                if (max_x - min_x + 1) >= min_size and (max_y - min_y + 1) >= min_size:
                    boxes.append((min_x, min_y, max_x + 1, max_y + 1))

    if boxes:
        avg_h = sum(b[3] - b[1] for b in boxes) / len(boxes)
        row_snap = max(1, int(avg_h * 0.5))
        boxes.sort(key=lambda b: (b[1] // row_snap, b[0]))
    return boxes


def _pil_guess_tile_size(width: int, height: int) -> tuple[int, int]:
    gcd = math.gcd(width, height)
    for size in (32, 16, 64, 48, 24, 128, 8):
        if width % size == 0 and height % size == 0 and ((width // size) >= 2 or (height // size) >= 2):
            return size, size
    if 8 <= gcd <= 256 and ((width // gcd) >= 2 or (height // gcd) >= 2):
        return gcd, gcd
    return max(8, width // 8), max(8, height // 8)


def recut_sheet_auto(
    path: str,
    fallback_fw: int = MAX_SPRITE_W,
    fallback_fh: int = MAX_SPRITE_H,
    mode_hint: str = "sprite",
) -> tuple[str, list[pygame.Surface], tuple[int, int]]:
    """Recuttet ein Sprite- oder Tilesheet automatisch mit sprite_cutter-Logik (PIL + Pygame-Fallback)."""
    base_surf = fix_sprite_transparency(
        load_pygame_image_alpha(path), kind="tile" if mode_hint == "tile" else "generic"
    )
    sw, sh = base_surf.get_size()
    if sw <= 0 or sh <= 0:
        return "EMPTY", [], (fallback_fw, fallback_fh)

    if _PILImage is not None:
        try:
            with _PILImage.open(path) as pil_img:
                rgba = pil_img.convert("RGBA")
                pw, ph = rgba.size
                bg = _pil_detect_bg_color(rgba)
                boxes = _pil_find_islands(rgba, bg)
                is_single_block = (
                    len(boxes) == 1
                    and (boxes[0][2] - boxes[0][0]) >= pw * 0.9
                    and (boxes[0][3] - boxes[0][1]) >= ph * 0.9
                )

                if mode_hint == "sprite" and len(boxes) > 1 and not is_single_block:
                    surfs: list[pygame.Surface] = []
                    for x0, y0, x1, y1 in boxes:
                        crop_pil = rgba.crop((x0, y0, x1, y1))
                        raw = pygame.image.frombuffer(crop_pil.tobytes(), crop_pil.size, "RGBA").copy()
                        surfs.append(fix_sprite_transparency(raw, kind="enemy"))
                    return "SPRITE-AUTO", surfs, (MAX_SPRITE_W, MAX_SPRITE_H)

                if mode_hint == "tile":
                    tw, th = _pil_guess_tile_size(pw, ph)
                else:
                    tw, th = clamp_max_24x21(fallback_fw, fallback_fh)

                surfs = []
                for y in range(0, ph - th + 1, th):
                    for x in range(0, pw - tw + 1, tw):
                        crop_pil = rgba.crop((x, y, x + tw, y + th))
                        ext = crop_pil.getextrema()
                        if ext[3][1] == 0:
                            continue
                        raw = pygame.image.frombuffer(crop_pil.tobytes(), crop_pil.size, "RGBA").copy()
                        fixed = fix_sprite_transparency(raw, kind="tile")
                        if fixed.get_bounding_rect(min_alpha=12).width > 0:
                            surfs.append(fixed)
                if surfs:
                    return f"GRID-AUTO ({tw}x{th})", surfs, (tw, th)
        except Exception:
            pass

    fw, fh = clamp_max_24x21(fallback_fw, fallback_fh)
    surfs = []
    for y in range(0, max(1, sh - fh + 1), fh):
        for x in range(0, max(1, sw - fw + 1), fw):
            rect = pygame.Rect(x, y, min(fw, sw - x), min(fh, sh - y))
            cell = fix_sprite_transparency(base_surf.subsurface(rect).copy(), kind="tile")
            if cell.get_bounding_rect(min_alpha=12).width > 0:
                surfs.append(cell)
    return "PYGAME-GRID", surfs, (fw, fh)


def _prepare_surface_for_tk_canvas(surf: pygame.Surface, strict_key_only: bool = False) -> pygame.Surface:
    """Bereitet eine Surface für tk.PhotoImage auf (echte Alpha-Kanten bleiben erhalten)."""
    work = fix_sprite_transparency(surf, kind="tile" if strict_key_only else "player")
    w, h = work.get_size()
    work.lock()
    try:
        for y in range(h):
            for x in range(w):
                r, g, b, a = work.get_at((x, y))
                if a == 0:
                    continue
                if a < 24 or (not strict_key_only and max(r, g, b) < 18 and a < 128):
                    work.set_at((x, y), (0, 0, 0, 0))
    finally:
        work.unlock()
    return work


def _pygame_surf_to_photoimage(work: pygame.Surface, out_png: str) -> tk.PhotoImage:
    rgba = work.copy().convert_alpha()
    rgba.set_colorkey(None)
    pygame.image.save(rgba, out_png)
    return tk.PhotoImage(file=out_png)


def trim_transparent_bounds(surf: pygame.Surface) -> pygame.Surface:
    if surf.get_width() <= 1 or surf.get_height() <= 1:
        return surf.copy()
    bbox = surf.get_bounding_rect(min_alpha=10)
    if bbox.width > 0 and bbox.height > 0:
        return surf.subsurface(bbox).copy()
    return surf.copy()


def fit_sprite_to_box(
    surf: pygame.Surface, box_w: int, box_h: int, anchor_bottom: bool = True, kind: str = "player"
) -> pygame.Surface:
    box_w, box_h = clamp_max_24x21(box_w, box_h)
    src = fix_sprite_transparency(surf.convert_alpha(), kind=kind, tolerance=24.0)
    sw, sh = src.get_size()
    if sw <= 0 or sh <= 0:
        return pygame.Surface((box_w, box_h), pygame.SRCALPHA)
    if sw <= box_w and sh <= box_h:
        work = src
    else:
        scale = min(box_w / sw, box_h / sh)
        nw = max(1, int(round(sw * scale)))
        nh = max(1, int(round(sh * scale)))
        work = pygame.transform.scale(src, (nw, nh)).convert_alpha()
    ww, wh = work.get_size()
    out = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
    dx = (box_w - ww) // 2
    dy = (box_h - wh) if anchor_bottom else (box_h - wh) // 2
    out.blit(work, (dx, dy))
    return out


def apply_semi_transparency(surf: pygame.Surface, alpha_value: int = SEMI_TRANSPARENT_ALPHA) -> pygame.Surface:
    if alpha_value >= 255:
        return surf.copy().convert_alpha()
    out = surf.copy().convert_alpha()
    factor = max(0.05, min(1.0, alpha_value / 255.0))
    w, h = out.get_size()
    out.lock()
    try:
        for y in range(h):
            for x in range(w):
                r, g, b, a = out.get_at((x, y))
                if a > 0:
                    out.set_at((x, y), (r, g, b, max(1, min(255, int(round(a * factor))))))
    finally:
        out.unlock()
    return out


def process_sprite_or_tile_surface(
    raw_surf: pygame.Surface,
    target_size: tuple[int, int],
    trim: bool = True,
    semi_transparent: bool = False,
    alpha_value: int = SEMI_TRANSPARENT_ALPHA,
    keep_aspect: bool = True,
    kind: str = "player",
) -> pygame.Surface:
    clamped_size = clamp_max_24x21(target_size[0], target_size[1])
    cleaned = fix_sprite_transparency(raw_surf, kind=kind)
    work = trim_transparent_bounds(cleaned) if trim else cleaned
    if work.get_size() != clamped_size:
        if keep_aspect:
            work = fit_sprite_to_box(work, clamped_size[0], clamped_size[1], anchor_bottom=trim, kind=kind)
        else:
            work = pygame.transform.scale(work, clamped_size).convert_alpha()
    if semi_transparent:
        work = apply_semi_transparency(work, alpha_value)
    return fix_sprite_transparency(work, kind=kind)


def cut_exact_sheet_rect(
    sheet_surf: pygame.Surface,
    x: int,
    y: int,
    w: int,
    h: int,
    target_size: tuple[int, int] = (MAX_SPRITE_W, MAX_SPRITE_H),
    anchor_bottom: bool = True,
    trim: bool = False,
    kind: str = "player",
) -> pygame.Surface:
    tw, th = clamp_max_24x21(target_size[0], target_size[1])
    sw, sh = sheet_surf.get_size()
    if w <= 0 or h <= 0 or x >= sw or y >= sh:
        return pygame.Surface((tw, th), pygame.SRCALPHA)
    cx = max(0, int(x))
    cy = max(0, int(y))
    cw = min(int(w), sw - cx)
    ch = min(int(h), sh - cy)
    if cw <= 0 or ch <= 0:
        return pygame.Surface((tw, th), pygame.SRCALPHA)
    sub = sheet_surf.subsurface(pygame.Rect(cx, cy, cw, ch)).copy().convert_alpha()
    sub = fix_sprite_transparency(sub, kind=kind, tolerance=24.0)
    if trim:
        sub = trim_transparent_bounds(sub)
    return fit_sprite_to_box(sub, tw, th, anchor_bottom=anchor_bottom, kind=kind)


def prepare_tk_compatible_image(src_path, assets_dir, prefix="preview"):
    ext = os.path.splitext(src_path)[1].lower()
    if ext in (".png", ".gif", ".pgm", ".ppm"):
        return src_path
    app_root = get_writable_app_dir()
    base = _Path(assets_dir).parent if assets_dir else app_root
    cache_dir = safe_mkdir(base / "_maker_cache", app_root)
    safe_base = os.path.splitext(os.path.basename(src_path))[0]
    out_png = str(cache_dir / f"{prefix}_{safe_base}_tk.png")
    surf = load_pygame_image_alpha(src_path)
    pygame.image.save(surf, out_png)
    return out_png


def write_ico_from_image(src_path: str, out_ico_path: str, sizes=(256, 64, 48, 32, 16)) -> str | None:
    if not src_path or not os.path.isfile(src_path):
        return None
    try:
        out_p = _Path(out_ico_path)
        safe_mkdir(out_p.parent, get_writable_app_dir())
        base = load_pygame_image_alpha(src_path)
        png_entries: list[tuple[int, bytes]] = []
        for s in sizes:
            scaled = pygame.transform.smoothscale(base, (s, s))
            tmp_png = f"{out_ico_path}.tmp_{s}.png"
            try:
                pygame.image.save(scaled, tmp_png)
                with open(tmp_png, "rb") as pf:
                    png_entries.append((s, pf.read()))
            finally:
                if os.path.exists(tmp_png):
                    try:
                        os.remove(tmp_png)
                    except OSError:
                        pass

        if not png_entries:
            return None

        header = struct.pack("<HHH", 0, 1, len(png_entries))
        offset = 6 + 16 * len(png_entries)
        directory = bytearray()
        image_blobs = bytearray()

        for s, blob in png_entries:
            w_byte = 0 if s >= 256 else s
            h_byte = 0 if s >= 256 else s
            directory.extend(struct.pack("<BBBBHHII", w_byte, h_byte, 0, 0, 1, 32, len(blob), offset))
            image_blobs.extend(blob)
            offset += len(blob)

        with open(out_ico_path, "wb") as f:
            f.write(header)
            f.write(directory)
            f.write(image_blobs)
        return out_ico_path
    except Exception:
        return None


def _decode_ico_surface(path: str, prefer_max: int = 64) -> "pygame.Surface | None":
    """Liest eine .ico robust (PNG- und BMP-Einträge) und liefert eine pygame-Surface."""
    import io
    try:
        data = _Path(path).read_bytes()
    except OSError:
        return None
    try:
        _reserved, kind, count = struct.unpack_from("<HHH", data, 0)
        if kind != 1 or count < 1:
            raise ValueError("keine ICO-Datei")
        entries = []
        for i in range(count):
            w, _h, _cc, _rs, _pl, bpp, size, off = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
            entries.append((w or 256, bpp, size, off))
        small = [e for e in entries if e[0] <= prefer_max]
        _w, bpp, size, off = max(small or entries, key=lambda e: (e[0], e[1]))
        blob = data[off:off + size]
        if blob[:8] == b"\x89PNG\r\n\x1a\n":
            return pygame.image.load(io.BytesIO(blob), "icon.png").convert_alpha()
        hdr_size, bw, bh2, _planes, bbp, comp = struct.unpack_from("<IiiHHI", blob, 0)
        bh = abs(bh2) // 2
        if comp not in (0, 3) or bbp not in (4, 8, 24, 32):
            raise ValueError("nicht unterstütztes BMP-Icon")
        ncol = struct.unpack_from("<I", blob, 32)[0] or (1 << bbp if bbp <= 8 else 0)
        pal_off = hdr_size
        palette = []
        if bbp <= 8:
            for i in range(ncol):
                b, g, r, _a = struct.unpack_from("<BBBB", blob, pal_off + 4 * i)
                palette.append((r, g, b))
        pix_off = pal_off + (4 * ncol if bbp <= 8 else 0)
        stride = ((bw * bbp + 31) // 32) * 4
        mask_off = pix_off + stride * bh
        mask_stride = ((bw + 31) // 32) * 4
        surf = pygame.Surface((bw, bh), pygame.SRCALPHA)
        has_alpha = False
        for y in range(bh):
            row = blob[pix_off + (bh - 1 - y) * stride: pix_off + (bh - y) * stride]
            for x in range(bw):
                if bbp == 32:
                    b, g, r, a = row[4 * x:4 * x + 4]
                    has_alpha = has_alpha or a != 0
                elif bbp == 24:
                    b, g, r = row[3 * x:3 * x + 3]
                    a = 255
                elif bbp == 8:
                    r, g, b = palette[row[x]]
                    a = 255
                else:
                    idx = (row[x // 2] >> 4) if x % 2 == 0 else (row[x // 2] & 15)
                    r, g, b = palette[idx]
                    a = 255
                surf.set_at((x, y), (r, g, b, a))
        if bbp != 32 or not has_alpha:
            for y in range(bh):
                mrow = blob[mask_off + (bh - 1 - y) * mask_stride: mask_off + (bh - y) * mask_stride]
                for x in range(bw):
                    if mrow and (mrow[x // 8] >> (7 - x % 8)) & 1:
                        c = surf.get_at((x, y))
                        surf.set_at((x, y), (c.r, c.g, c.b, 0))
                    elif bbp == 32:
                        c = surf.get_at((x, y))
                        surf.set_at((x, y), (c.r, c.g, c.b, 255))
        return surf.convert_alpha()
    except Exception:
        try:
            return pygame.image.load(path).convert_alpha()
        except Exception:
            return None


def _load_icon_surface(path: str) -> "pygame.Surface | None":
    if path.lower().endswith(".ico"):
        return _decode_ico_surface(path)
    try:
        return load_pygame_image_alpha(path)
    except Exception:
        return None


def _make_tk_icon_photos(icon_src: str, cache_dir: str) -> list:
    """Erzeugt tk.PhotoImages (48/32/16 px) aus der Icon-Datei für window.iconphoto."""
    surf = _load_icon_surface(icon_src)
    if surf is None:
        return []
    photos = []
    try:
        safe_mkdir(_Path(cache_dir), get_writable_app_dir())
        for size in (48, 32, 16):
            scaled = pygame.transform.smoothscale(surf, (size, size))
            png = os.path.join(cache_dir, f"maker_icon_{size}.png")
            pygame.image.save(scaled, png)
            photos.append(tk.PhotoImage(file=png))
    except Exception:
        return photos
    return photos


def find_maker_icon_path(assets_dir: str | None = None) -> str | None:
    app_root = str(get_writable_app_dir())
    script_dir = os.path.dirname(os.path.abspath(__file__))
    ico_candidates = [
        os.path.join(app_root, ICON_FILENAME),
        os.path.join(script_dir, ICON_FILENAME),
        os.path.join(app_root, "build_assets", ICON_FILENAME),
        os.path.join(script_dir, "build_assets", ICON_FILENAME),
        resource_path(ICON_FILENAME),
    ]
    if assets_dir:
        ico_candidates.append(os.path.join(assets_dir, ICON_FILENAME))

    for path in ico_candidates:
        if path and os.path.isfile(path):
            return path

    webp_candidates = [
        os.path.join(app_root, FALLBACK_WEBP_FILENAME),
        os.path.join(script_dir, FALLBACK_WEBP_FILENAME),
        resource_path(FALLBACK_WEBP_FILENAME),
    ]
    if assets_dir:
        webp_candidates.append(os.path.join(assets_dir, FALLBACK_WEBP_FILENAME))

    for wpath in webp_candidates:
        if wpath and os.path.isfile(wpath):
            target_dir = os.path.join(app_root, "build_assets")
            created = write_ico_from_image(wpath, os.path.join(target_dir, ICON_FILENAME))
            if created and os.path.isfile(created):
                return created

    return None


def _ensure_fallback_maker_ico(out_ico_path: str) -> str | None:
    try:
        out_p = _Path(out_ico_path)
        safe_mkdir(out_p.parent, get_writable_app_dir())
        surf = pygame.Surface((32, 32), pygame.SRCALPHA)
        pygame.draw.rect(surf, (24, 32, 56, 255), (0, 0, 32, 32), border_radius=6)
        pygame.draw.rect(surf, (255, 215, 0, 255), (2, 2, 28, 28), width=2, border_radius=5)
        pygame.draw.polygon(surf, (255, 215, 0, 255), [(16, 6), (25, 16), (16, 26), (7, 16)])
        tmp_png = str(out_p) + ".fallback.png"
        pygame.image.save(surf, tmp_png)
        try:
            return write_ico_from_image(tmp_png, str(out_p), sizes=(32, 16))
        finally:
            if os.path.exists(tmp_png):
                try:
                    os.remove(tmp_png)
                except OSError:
                    pass
    except Exception:
        return None


def apply_maker_icon(window: tk.Misc, assets_dir: str | None = None) -> tk.PhotoImage | None:
    """Setzt don24crk_maker.ico als Fenster-Icon (ersetzt die Tk-Standardfeder)."""
    app_root = str(get_writable_app_dir())
    target_dir = assets_dir or os.path.join(app_root, GIANA_ASSETS_DIRNAME)
    icon_src = find_maker_icon_path(assets_dir)
    if not icon_src:
        icon_src = _ensure_fallback_maker_ico(os.path.join(app_root, ICON_FILENAME))
    if not icon_src:
        return None

    try:
        dest_ico = os.path.join(target_dir, ICON_FILENAME)
        if os.path.abspath(icon_src) != os.path.abspath(dest_ico) and os.path.isfile(icon_src):
            safe_mkdir(_Path(dest_ico).parent, get_writable_app_dir())
            shutil.copy2(icon_src, dest_ico)
    except Exception:
        pass

    if os.name == "nt" and icon_src.lower().endswith(".ico"):
        try:
            if isinstance(window, tk.Tk):
                window.iconbitmap(default=icon_src)
            window.iconbitmap(icon_src)
        except Exception:
            pass

    photos = _make_tk_icon_photos(icon_src, os.path.join(app_root, "_maker_cache"))
    if photos:
        try:
            window.iconphoto(isinstance(window, tk.Tk), *photos)
        except Exception:
            pass
        setattr(window, "_maker_icon_photo", photos)
        return photos[0]
    return None


# =====================================================================
# VOLLSTÄNDIGE ENGINE-QUELLEN (don24crks_engine.py & don24crks_giana.py)
# =====================================================================
ENGINE_CORE_SOURCE = r'''#!/usr/bin/env python3
# SOURCE_REV: 17
from __future__ import annotations

import array
import math
import random
import sys
from pathlib import Path

import pygame

pygame.init()

TITLE = "Giana Sisters - don24crks jump n run engine - Edition"
AUTHOR = "coded by don24crk"

if getattr(sys, "frozen", False):
    EXE_DIR = Path(sys.executable).resolve().parent
    BASE_DIR = Path(getattr(sys, "_MEIPASS", EXE_DIR))
else:
    EXE_DIR = BASE_DIR = Path(__file__).resolve().parent

ASSET_DIR = EXE_DIR / "giana_assets" if (EXE_DIR / "giana_assets").is_dir() else BASE_DIR / "giana_assets"
LEVEL_DIR = EXE_DIR / "levels" if (EXE_DIR / "levels").is_dir() else BASE_DIR / "levels"

W, H = 960, 540
TILE = 24
MAX_SPRITE_W = 24
MAX_SPRITE_H = 21
FPS = 60
DT = 1.0 / 60.0

GRAVITY = 2200.0
MAX_FALL = 1000.0
RUN_SPEED = 300.0
GROUND_ACC = 2600.0
AIR_ACC = 1700.0
JUMP_SPEED = 820.0
COYOTE_TIME = 0.10
JUMP_BUFFER = 0.12
CUT_GRAVITY = 2.4
START_LIVES = 3
SOLID_CHARS = "#"


def clamp_sprite_size(w: int, h: int) -> tuple[int, int]:
    return (max(1, min(MAX_SPRITE_W, int(w))), max(1, min(MAX_SPRITE_H, int(h))))


def approach(v: float, target: float, delta: float) -> float:
    if v < target:
        return min(v + delta, target)
    return max(v - delta, target)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


SAMPLE_RATE = 22050


def midi_hz(n: int) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def render_notes(notes: list[tuple[float, float, float]], wave: str = "square",
                 vol: float = 0.3, decay: bool = True) -> list[float]:
    out: list[float] = []
    for f0, f1, dur in notes:
        n = int(SAMPLE_RATE * dur)
        phase = 0.0
        for i in range(n):
            k = i / max(1, n)
            f = lerp(f0, f1, k)
            phase = (phase + f / SAMPLE_RATE) % 1.0
            if f0 == 0:
                s = 0.0
            elif wave == "square":
                s = 1.0 if phase < 0.5 else -1.0
            elif wave == "tri":
                s = 4 * abs(phase - 0.5) - 1
            elif wave == "noise":
                s = random.uniform(-1, 1)
            else:
                s = math.sin(math.tau * phase)
            env = (1 - k) if decay else min(1.0, (1 - k) * 8)
            out.append(s * env * vol)
    return out


def to_sound(samples: list[float]) -> pygame.mixer.Sound:
    buf = array.array("h", (int(max(-1.0, min(1.0, s)) * 32767) for s in samples))
    return pygame.mixer.Sound(buffer=buf.tobytes())


class Sfx:
    def __init__(self, custom_bgm_path: Path | None = None, custom_jump_path: Path | None = None,
                 volume: float = 0.8, muted: bool = False,
                 music_files: list | None = None, sound_files: dict | None = None) -> None:
        self.ok = False
        self.music_files = [Path(x) for x in (music_files or [])]
        self.sound_files = {str(k): Path(v) for k, v in (sound_files or {}).items()}
        self.tracks: list[str] = []
        self.track_idx = 0
        self._music_running = False
        self.muted = bool(muted)
        self.volume = max(0.0, min(1.0, float(volume)))
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.music_channel: pygame.mixer.Channel | None = None
        self.music: pygame.mixer.Sound | None = None
        self.use_mixer_music = False
        try:
            if not pygame.get_init():
                pygame.init()
            if not pygame.mixer.get_init():
                pygame.mixer.init(SAMPLE_RATE, -16, 1, 512)
            self._build(custom_bgm_path, custom_jump_path)
            self.ok = True
        except pygame.error:
            self.ok = False

    def _build(self, custom_bgm_path: Path | None = None, custom_jump_path: Path | None = None) -> None:
        S = self.sounds
        S["jump"] = to_sound(render_notes([(260, 640, 0.17)], "square", 0.22))
        if custom_jump_path and custom_jump_path.is_file():
            try:
                S["jump"] = pygame.mixer.Sound(str(custom_jump_path))
            except pygame.error:
                pass
        S["coin"] = to_sound(render_notes([(988, 988, 0.06), (1319, 1319, 0.16)], "square", 0.2))
        S["stomp"] = to_sound(render_notes([(340, 90, 0.13)], "square", 0.3))
        S["hurt"] = to_sound(render_notes([(0.1, 0.1, 0.35)], "noise", 0.35))
        S["win"] = to_sound(render_notes(
            [(midi_hz(n), midi_hz(n), 0.11) for n in (72, 76, 79, 84)] + [(midi_hz(88), midi_hz(88), 0.4)],
            "square", 0.22))
        S["gameover"] = to_sound(render_notes(
            [(midi_hz(n), midi_hz(n), 0.2) for n in (67, 64, 60)] + [(midi_hz(55), midi_hz(53), 0.5)],
            "tri", 0.4))
        S["land"] = to_sound(render_notes([(0.1, 0.1, 0.05)], "noise", 0.12))

        # importierte Sounds (wav / mp3 / ogg) ersetzen die Standard-Töne je Ereignis
        for ev_name, ev_path in self.sound_files.items():
            if ev_path.is_file():
                try:
                    S[ev_name] = pygame.mixer.Sound(str(ev_path))
                except pygame.error:
                    pass

        # importierte Musik: Playlist (ein Titel pro Level), sonst einzelne bgm-Datei
        playlist = [str(x) for x in self.music_files if x.is_file()]
        if not playlist and custom_bgm_path and custom_bgm_path.is_file():
            playlist = [str(custom_bgm_path)]
        for first, track in enumerate(playlist):
            try:
                pygame.mixer.music.load(track)
                pygame.mixer.music.set_volume(0.5 * self.volume)
                self.tracks = playlist
                self.track_idx = first
                self.use_mixer_music = True
                return
            except pygame.error:
                continue
        self.use_mixer_music = False

        step = 0.22
        mel = [72, -1, 76, 79, 77, -1, 76, 74, 72, -1, 69, 72, 71, -1, 67, -1,
               72, -1, 76, 79, 81, -1, 79, 77, 76, 74, 72, 71, 72, -1, -1, -1]
        bass = [48, 53, 45, 43, 48, 53, 43, 48]
        m = render_notes([(midi_hz(n) if n > 0 else 0, midi_hz(n) if n > 0 else 0, step) for n in mel],
                         "square", 0.10)
        b = render_notes([(midi_hz(n), midi_hz(n), step * 4) for n in bass], "tri", 0.22, decay=False)
        n = min(len(m), len(b))
        self.music = to_sound([m[i] + b[i] for i in range(n)])

    def play(self, name: str) -> None:
        if self.ok and not self.muted and name in self.sounds:
            snd = self.sounds[name]
            snd.set_volume(self.volume)
            snd.play()

    def select_track(self, i: int) -> None:
        """Wechselt zum Musiktitel i (Level n spielt Titel n, bei weniger Titeln von vorn)."""
        if not (self.ok and self.use_mixer_music and len(self.tracks) > 1):
            return
        i %= len(self.tracks)
        if i == self.track_idx:
            return
        try:
            pygame.mixer.music.load(self.tracks[i])
            pygame.mixer.music.set_volume(0.5 * self.volume)
            self.track_idx = i
            if self._music_running and not self.muted:
                pygame.mixer.music.play(loops=-1)
        except pygame.error:
            pass

    def music_state(self, running: bool) -> None:
        self._music_running = bool(running)
        if not self.ok:
            return
        if self.use_mixer_music:
            try:
                if running and not self.muted:
                    if not pygame.mixer.music.get_busy():
                        pygame.mixer.music.play(loops=-1)
                    else:
                        pygame.mixer.music.unpause()
                else:
                    pygame.mixer.music.pause()
            except pygame.error:
                pass
            return
        if self.music is None:
            return
        if running and not self.muted:
            if self.music_channel is None or not self.music_channel.get_busy():
                self.music_channel = self.music.play(loops=-1)
                if self.music_channel:
                    self.music_channel.set_volume(0.5 * self.volume)
            else:
                self.music_channel.unpause()
        elif self.music_channel is not None:
            self.music_channel.pause()

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        if self.muted:
            if self.use_mixer_music:
                try:
                    pygame.mixer.music.pause()
                except pygame.error:
                    pass
            elif self.music_channel is not None:
                self.music_channel.pause()


class GamepadInput:
    """Unterstützt USB-Gamepads / Controller über pygame.joystick inklusive Hot-Plug."""

    def __init__(self, deadzone: float = 0.35) -> None:
        self.deadzone = max(0.05, min(0.9, float(deadzone)))
        self.joysticks: list[pygame.joystick.Joystick] = []
        self.jump_pressed_latch = False
        self.refresh_devices()

    def refresh_devices(self) -> None:
        try:
            if not pygame.get_init():
                pygame.init()
            if not pygame.joystick.get_init():
                pygame.joystick.init()
            found: list[pygame.joystick.Joystick] = []
            for idx in range(pygame.joystick.get_count()):
                js = pygame.joystick.Joystick(idx)
                if not js.get_init():
                    js.init()
                found.append(js)
            self.joysticks = found
        except pygame.error:
            self.joysticks = []

    def device_names(self) -> list[str]:
        names: list[str] = []
        for js in list(self.joysticks):
            try:
                names.append(js.get_name() or "USB Gamepad")
            except pygame.error:
                continue
        return names

    def handle_event(self, ev: pygame.event.Event) -> tuple[str | None, bool]:
        if ev.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
            self.refresh_devices()
            return (None, False)
        if ev.type == pygame.JOYBUTTONDOWN:
            btn = getattr(ev, "button", -1)
            if btn in (0, 2):
                self.jump_pressed_latch = True
                return ("confirm", True)
            if btn in (7, 9, 6):
                return ("pause", False)
            if btn in (8, 4):
                return ("fullscreen", False)
            if btn in (10,):
                return ("mute", False)
        elif ev.type == pygame.JOYHATMOTION:
            val = getattr(ev, "value", (0, 0))
            if isinstance(val, (list, tuple)) and len(val) >= 2 and val[1] > 0:
                self.jump_pressed_latch = True
                return (None, True)
        return (None, False)

    def consume_jump_latch(self) -> bool:
        triggered = self.jump_pressed_latch
        self.jump_pressed_latch = False
        return triggered

    def read_state(self) -> tuple[int, bool]:
        direction = 0
        jump_held = False
        for js in list(self.joysticks):
            try:
                num_axes = js.get_numaxes()
                if num_axes >= 1:
                    ax_x = js.get_axis(0)
                    if ax_x < -self.deadzone:
                        direction = -1
                    elif ax_x > self.deadzone:
                        direction = 1
                num_hats = js.get_numhats()
                for h_idx in range(num_hats):
                    hx, hy = js.get_hat(h_idx)
                    if hx < 0:
                        direction = -1
                    elif hx > 0:
                        direction = 1
                    if hy > 0:
                        jump_held = True
                num_btns = js.get_numbuttons()
                for b_idx in (0, 2, 1):
                    if b_idx < num_btns and js.get_button(b_idx):
                        jump_held = True
                        break
            except pygame.error:
                continue
        return (direction, jump_held)


class Assets:
    SIZES = {"player": (24, 21), "enemy": (24, 21), "coin": (16, 16),
             "dirt": (24, 21), "grass": (24, 10), "plank": (24, 10)}

    def __init__(self) -> None:
        ASSET_DIR.mkdir(parents=True, exist_ok=True)
        for sub in ("sprites", "tiles", "sounds"):
            (ASSET_DIR / sub).mkdir(parents=True, exist_ok=True)
        self.img: dict[str, pygame.Surface] = {}
        for name, size in self.SIZES.items():
            candidates = [
                ASSET_DIR / f"{name}.png",
                ASSET_DIR / "sprites" / f"{name}.png",
                ASSET_DIR / "tiles" / f"{name}.png",
            ]
            f = next((p for p in candidates if p.exists()), None)
            if f is None:
                continue
            try:
                im = pygame.image.load(str(f))
                im.set_colorkey(None)
                im = im.convert_alpha()
                sz = clamp_sprite_size(size[0], size[1])
                if im.get_size() != sz:
                    im = pygame.transform.scale(im, sz).convert_alpha()
                self.img[name] = im
            except pygame.error:
                pass

    def get(self, name: str) -> pygame.Surface | None:
        return self.img.get(name)


def _grid(w: int, h: int = 14):
    g = [[" "] * w for _ in range(h)]

    def put(c: int, r: int, ch: str, n: int = 1) -> None:
        for i in range(n):
            if 0 <= r < h and 0 <= c + i < w:
                g[r][c + i] = ch

    def ground(pits: list[tuple[int, int]]) -> None:
        for c in range(w):
            if not any(a <= c < a + n for a, n in pits):
                g[12][c] = g[13][c] = "#"

    return g, put, ground


class MovingPlatform:
    H = 10

    def __init__(self, tx: int, ty: int, kind: str):
        self.horizontal = kind == "M"
        self.w = TILE * 3
        self.h = self.H
        self.x0, self.y0 = tx * TILE, ty * TILE
        self.span = (8 if self.horizontal else 4) * TILE
        self.speed = 90.0
        self.pos = 0.0
        self.dir = 1
        self.x, self.y = float(self.x0), float(self.y0)
        self.dx = self.dy = 0.0

    def update(self, dt: float) -> None:
        ox, oy = self.x, self.y
        self.pos += self.dir * self.speed * dt
        if self.pos > self.span:
            self.pos, self.dir = self.span, -1
        elif self.pos < 0:
            self.pos, self.dir = 0.0, 1
        if self.horizontal:
            self.x = self.x0 + self.pos
        else:
            self.y = self.y0 - self.pos
        self.dx, self.dy = self.x - ox, self.y - oy

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(round(self.x), round(self.y), self.w, self.h)


class Tilemap:
    def __init__(self, rows: list[str]):
        width = max(len(r) for r in rows) if rows else 1
        self.rows = [list(r.ljust(width)) for r in rows] if rows else [list(" ")]
        self.w = width
        self.h = len(self.rows)
        self.spawn = (1, 1)
        self.enemies: list[tuple[int, int]] = []
        self.coins: list[tuple[int, int]] = []
        self.platforms: list[tuple[int, int, str]] = []
        self.goal: tuple[int, int] | None = None
        self._parse()

    def _parse(self) -> None:
        for ty, row in enumerate(self.rows):
            for tx, ch in enumerate(row):
                if ch == "P":
                    self.spawn = (tx, ty)
                elif ch == "E":
                    self.enemies.append((tx, ty))
                elif ch == "o":
                    self.coins.append((tx, ty))
                elif ch == "G":
                    self.goal = (tx, ty)
                elif ch in "MV":
                    self.platforms.append((tx, ty, ch))
                else:
                    continue
                row[tx] = " "

    @property
    def pixel_w(self) -> int:
        return self.w * TILE

    @property
    def pixel_h(self) -> int:
        return self.h * TILE

    def at(self, tx: int, ty: int) -> str:
        if tx < 0 or tx >= self.w:
            return "#"
        if ty < 0 or ty >= self.h:
            return " "
        return self.rows[ty][tx]


class Body:
    def __init__(self, x: float, y: float, w: int, h: int):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.vx = 0.0
        self.vy = 0.0
        self.on_ground = False
        self.hit_wall = 0
        self.ride: MovingPlatform | None = None

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(round(self.x), round(self.y), self.w, self.h)

    def move_x(self, tm: Tilemap, dt: float) -> None:
        self.x += self.vx * dt
        self.hit_wall = 0
        y0 = int(self.y // TILE)
        y1 = int((self.y + self.h - 0.01) // TILE)
        if self.vx > 0:
            tx = int((self.x + self.w - 0.01) // TILE)
            for ty in range(y0, y1 + 1):
                if tm.at(tx, ty) in SOLID_CHARS:
                    self.x = tx * TILE - self.w
                    self.vx = 0.0
                    self.hit_wall = 1
                    break
        elif self.vx < 0:
            tx = int(self.x // TILE)
            for ty in range(y0, y1 + 1):
                if tm.at(tx, ty) in SOLID_CHARS:
                    self.x = (tx + 1) * TILE
                    self.vx = 0.0
                    self.hit_wall = -1
                    break

    def move_y(self, tm: Tilemap, dt: float, platforms: list[MovingPlatform] | tuple = ()) -> None:
        prev_bottom = self.y + self.h
        self.y += self.vy * dt
        self.on_ground = False
        self.ride = None
        x0 = int(self.x // TILE)
        x1 = int((self.x + self.w - 0.01) // TILE)
        if self.vy >= 0:
            ty = int((self.y + self.h) // TILE)
            for tx in range(x0, x1 + 1):
                t = tm.at(tx, ty)
                if t in SOLID_CHARS or (t == "=" and prev_bottom <= ty * TILE + 0.5):
                    self.y = ty * TILE - self.h
                    self.vy = 0.0
                    self.on_ground = True
                    break
            if not self.on_ground:
                bottom = self.y + self.h
                for pl in platforms:
                    if (self.x + self.w > pl.x + 2 and self.x < pl.x + pl.w - 2
                            and prev_bottom <= pl.y + 6 and bottom >= pl.y):
                        self.y = pl.y - self.h
                        self.vy = 0.0
                        self.on_ground = True
                        self.ride = pl
                        break
        else:
            ty = int(self.y // TILE)
            for tx in range(x0, x1 + 1):
                if tm.at(tx, ty) in SOLID_CHARS:
                    self.y = (ty + 1) * TILE
                    self.vy = 0.0
                    break


class Player(Body):
    def __init__(self, tx: int, ty: int):
        super().__init__(tx * TILE, (ty + 1) * TILE - 21, 24, 21)
        self.coyote = 0.0
        self.buffer = 0.0
        self.facing = 1
        self.invuln = 0.0
        self.jumped = False
        self.landed = False

    def respawn(self, tx: int, ty: int) -> None:
        self.x, self.y = tx * TILE, (ty + 1) * TILE - 21
        self.vx = self.vy = 0.0
        self.invuln = 1.6
        self.ride = None

    def update(self, tm: Tilemap, dt: float, direction: int, jump_pressed: bool,
               jump_held: bool, platforms: list[MovingPlatform]) -> None:
        self.jumped = self.landed = False
        was_ground = self.on_ground
        fall_speed = self.vy

        if self.ride is not None:
            self.x += self.ride.dx
            self.y += self.ride.dy

        acc = GROUND_ACC if self.on_ground else AIR_ACC
        self.vx = approach(self.vx, direction * RUN_SPEED, acc * dt)
        if direction:
            self.facing = direction

        self.coyote = COYOTE_TIME if self.on_ground else self.coyote - dt
        self.buffer = JUMP_BUFFER if jump_pressed else self.buffer - dt

        if self.buffer > 0 and self.coyote > 0:
            self.vy = -JUMP_SPEED
            self.buffer = self.coyote = 0.0
            self.jumped = True

        g = GRAVITY
        if self.vy < 0 and not jump_held:
            g *= CUT_GRAVITY
        self.vy = min(self.vy + g * dt, MAX_FALL)

        self.move_x(tm, dt)
        self.move_y(tm, dt, platforms)

        if self.on_ground and not was_ground and fall_speed > 300:
            self.landed = True
        self.invuln = max(0.0, self.invuln - dt)


class Enemy(Body):
    SPEED = 70.0

    def __init__(self, tx: int, ty: int):
        super().__init__(tx * TILE, (ty + 1) * TILE - 21, 24, 21)
        self.dir = -1
        self.alive = True

    def update(self, tm: Tilemap, dt: float) -> None:
        self.vx = self.dir * self.SPEED
        self.vy = min(self.vy + GRAVITY * dt, MAX_FALL)
        self.move_x(tm, dt)
        self.move_y(tm, dt)
        if self.hit_wall:
            self.dir = -self.dir
            return
        if self.on_ground:
            ahead_x = self.x + self.w + 2 if self.dir > 0 else self.x - 2
            tx = int(ahead_x // TILE)
            foot = tm.at(tx, int((self.y + self.h + 2) // TILE))
            mid = tm.at(tx, int((self.y + self.h / 2) // TILE))
            if foot not in SOLID_CHARS + "=" or mid in SOLID_CHARS:
                self.dir = -self.dir


def load_level_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    # Zeilen nur aus Leerzeichen gehören zum Level (leerer Himmel), nur wirklich leere Zeilen entfallen
    return [line.rstrip("\r\n") for line in text.splitlines() if line != ""]
'''

GIANA_EDITION_SOURCE = r'''#!/usr/bin/env python3
# SOURCE_REV: 17
from __future__ import annotations

import argparse
from collections import deque
import colorsys
import json
import math
import os
import random
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pygame

pygame.init()

import don24crks_engine as eng


def _install_game_crash_log() -> None:
    """Write uncaught game errors to a user-writable log, including --windowed EXEs."""
    try:
        if os.name == "nt":
            root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "don24crk_maker" / "logs"
        else:
            root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "don24crk_maker" / "logs"
        root.mkdir(parents=True, exist_ok=True)
        log_path = root / "game_crash.log"
    except OSError:
        log_path = Path.cwd() / "game_crash.log"

    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, (SystemExit, KeyboardInterrupt)):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        import traceback
        try:
            with log_path.open("a", encoding="utf-8") as stream:
                stream.write("\n--- Game crash ---\n")
                traceback.print_exception(exc_type, exc_value, exc_tb, file=stream)
        except OSError:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


_install_game_crash_log()


def _load_ico_surface(path: Path) -> "pygame.Surface | None":
    import io
    import struct
    try:
        data = path.read_bytes()
        _r, kind, count = struct.unpack_from("<HHH", data, 0)
        if kind != 1 or count < 1:
            raise ValueError("keine ICO")
        entries = []
        for i in range(count):
            w, _h, _cc, _rs, _pl, bpp, size, off = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
            entries.append((w or 256, bpp, size, off))
        small = [e for e in entries if e[0] <= 64]
        _w, bpp, size, off = max(small or entries, key=lambda e: (e[0], e[1]))
        blob = data[off:off + size]
        if blob[:8] == b"\x89PNG\r\n\x1a\n":
            return pygame.image.load(io.BytesIO(blob), "icon.png")
        hdr, bw, bh2, _pl, bbp, comp = struct.unpack_from("<IiiHHI", blob, 0)
        bh = abs(bh2) // 2
        if comp not in (0, 3) or bbp not in (4, 8, 24, 32):
            raise ValueError("BMP-Icon nicht unterstuetzt")
        ncol = struct.unpack_from("<I", blob, 32)[0] or (1 << bbp if bbp <= 8 else 0)
        palette = [struct.unpack_from("<BBBB", blob, hdr + 4 * i)[2::-1] for i in range(ncol)] if bbp <= 8 else []
        pix = hdr + (4 * ncol if bbp <= 8 else 0)
        stride = ((bw * bbp + 31) // 32) * 4
        mask_off = pix + stride * bh
        mask_stride = ((bw + 31) // 32) * 4
        surf = pygame.Surface((bw, bh), pygame.SRCALPHA)
        alpha_seen = False
        for y in range(bh):
            row = blob[pix + (bh - 1 - y) * stride: pix + (bh - y) * stride]
            for x in range(bw):
                if bbp == 32:
                    b, g, r, a = row[4 * x:4 * x + 4]
                    alpha_seen = alpha_seen or a != 0
                elif bbp == 24:
                    b, g, r = row[3 * x:3 * x + 3]
                    a = 255
                elif bbp == 8:
                    r, g, b = palette[row[x]]
                    a = 255
                else:
                    idx = (row[x // 2] >> 4) if x % 2 == 0 else (row[x // 2] & 15)
                    r, g, b = palette[idx]
                    a = 255
                surf.set_at((x, y), (r, g, b, a))
        if bbp != 32 or not alpha_seen:
            for y in range(bh):
                mrow = blob[mask_off + (bh - 1 - y) * mask_stride: mask_off + (bh - y) * mask_stride]
                for x in range(bw):
                    c = surf.get_at((x, y))
                    transparent = bool(mrow) and (mrow[x // 8] >> (7 - x % 8)) & 1
                    surf.set_at((x, y), (c.r, c.g, c.b, 0 if transparent else 255))
        return surf
    except Exception:
        try:
            return pygame.image.load(str(path))
        except Exception:
            return None


def _apply_giana_icon() -> None:
    """Setzt don24crk_maker.ico als Fenster-Icon (statt des pygame-Standard-Icons)."""
    search_roots = [eng.EXE_DIR, eng.BASE_DIR, Path.cwd()]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        search_roots.append(Path(meipass))
    icon_path = None
    for root in search_roots:
        for sub in ("", "giana_assets", "build_assets"):
            cand = (root / sub / "don24crk_maker.ico") if sub else (root / "don24crk_maker.ico")
            if cand.is_file():
                icon_path = cand
                break
        if icon_path is not None:
            break
    surf = _load_ico_surface(icon_path) if icon_path is not None else None
    if surf is None:
        surf = pygame.Surface((32, 32), pygame.SRCALPHA)
        pygame.draw.rect(surf, (24, 32, 56, 255), (0, 0, 32, 32), border_radius=6)
        pygame.draw.polygon(surf, (255, 215, 0, 255), [(16, 5), (26, 16), (16, 27), (6, 16)])
    try:
        surf = pygame.transform.smoothscale(surf, (32, 32))
        pygame.display.set_icon(surf)
    except Exception:
        pass


def _set_display_safe(size: tuple[int, int], flags: int) -> pygame.Surface:
    if not pygame.get_init():
        pygame.init()
    for cand in (
        flags,
        flags & ~getattr(pygame, "SCALED", 0),
        flags & ~getattr(pygame, "SCALED", 0) & ~getattr(pygame, "FULLSCREEN", 0),
    ):
        try:
            surf = pygame.display.set_mode(size, cand)
            if not pygame.font.get_init():
                pygame.font.init()
            return surf
        except pygame.error:
            continue
    base = flags & ~getattr(pygame, "SCALED", 0) & ~getattr(pygame, "FULLSCREEN", 0)
    prev_driver = os.environ.get("SDL_RENDER_DRIVER")
    try:
        for drv in ("software", "opengl", "direct3d11", "direct3d"):
            os.environ["SDL_RENDER_DRIVER"] = drv
            try:
                pygame.display.quit()
                pygame.display.init()
                surf = pygame.display.set_mode(size, base)
                if not pygame.font.get_init():
                    pygame.font.init()
                return surf
            except pygame.error:
                continue
    finally:
        if prev_driver is None:
            os.environ.pop("SDL_RENDER_DRIVER", None)
        else:
            os.environ["SDL_RENDER_DRIVER"] = prev_driver
    surf = pygame.display.set_mode(size, base)
    if not pygame.font.get_init():
        pygame.font.init()
    return surf


PROJECT_PATH: Path | None = None   # geladene project_data.json (für Live-Reload)
_CLI_LEVEL_USED = False


def _load_maker_project(cli_level_path: str | None = None) -> dict:
    global PROJECT_PATH, _CLI_LEVEL_USED
    search_roots = [eng.EXE_DIR, eng.BASE_DIR, Path.cwd()]
    proj: dict = {}
    for root in search_roots:
        p = root / "project_data.json"
        if p.is_file():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    proj = json.load(f)
                PROJECT_PATH = p
                break
            except Exception:
                pass
    if cli_level_path:
        lp = Path(cli_level_path)
        if not lp.is_absolute():
            for base in (Path.cwd(), eng.EXE_DIR, eng.BASE_DIR):
                cand = base / cli_level_path
                if cand.is_file():
                    lp = cand
                    break
        if lp.is_file():
            try:
                rows = [line.rstrip("\r\n") for line in lp.read_text(encoding="utf-8").splitlines() if line != ""]
                if rows:
                    proj["level_rows"] = rows
                    proj["level_name"] = lp.stem
                    proj["levels"] = [{"name": lp.stem, "rows": rows, "theme": int(proj.get("level_theme") or 0)}]
                    _CLI_LEVEL_USED = True
            except Exception:
                pass
    return proj


MAKER_PROJECT = _load_maker_project()
TITLE = MAKER_PROJECT.get("title") or "Giana Sisters - don24crks jump n run engine - Edition"
_CUSTOM_AUTHOR = str(MAKER_PROJECT.get("author") or "").strip()
AUTHOR = (
    f"coded by don24crk  |  Spiel von {_CUSTOM_AUTHOR}"
    if _CUSTOM_AUTHOR and _CUSTOM_AUTHOR.lower() != "don24crk"
    else "coded by don24crk"
)
eng.SOLID_CHARS = "#BSTU?!$"

MAX_W = 24
MAX_H = 21
TILE = 24
eng.TILE = TILE
W, H = 960, 540
VIEW_W, VIEW_H = 480, 270
COLORKEY_007F7F = (0, 127, 127)
COLORKEY_40BFBF = (64, 191, 191)
CHROMA_KEYS = (COLORKEY_007F7F, COLORKEY_40BFBF, (255, 0, 255), (0, 255, 0), (0, 255, 255))
START_TIME = 300
GOLD = (255, 238, 0)
RED = (204, 34, 68)
BROWN = (136, 34, 34)


PLAYER_NAMES = ("GIANA", "MARIA")
TITLE_MENU = ("1 SPIELER", "2 SPIELER", "OPTIONEN", "BEENDEN")
PAUSE_MENU = ("WEITER", "OPTIONEN", "TITELMENUE", "BEENDEN")

ANIM_DEFAULTS = {
    "player": {"idle": 0, "jump": 5, "run_right": [1, 2, 3, 4], "run_left": [1, 2, 3, 4], "fps": 10.0},
    "enemy_fps": 7.0,
    "tiles": {
        "star": {"on": True, "fps": 6.0},
        "gem": {"on": True, "fps": 8.0},
        "water": {"on": True, "fps": 6.0},
    },
}


def _int_list(v, fallback: list[int]) -> list[int]:
    try:
        if isinstance(v, str):
            v = [x for x in v.replace(";", ",").split(",") if x.strip() != ""]
        out = [int(x) for x in v]
        return out or list(fallback)
    except Exception:
        return list(fallback)


def anim_conf() -> dict:
    """Animations-Einstellungen aus dem Maker (project['animations']) mit Standardwerten; live nachladbar."""
    cfg = MAKER_PROJECT.get("animations") or {}
    d_pl = ANIM_DEFAULTS["player"]
    pl_in = cfg.get("player") or {}
    pl = {
        "idle": int(pl_in.get("idle", d_pl["idle"])),
        "jump": int(pl_in.get("jump", d_pl["jump"])),
        "run_right": _int_list(pl_in.get("run_right"), d_pl["run_right"]),
        "run_left": _int_list(pl_in.get("run_left"), d_pl["run_left"]),
        "fps": max(1.0, float(pl_in.get("fps", d_pl["fps"]))),
    }
    tiles = {}
    for k, dv in ANIM_DEFAULTS["tiles"].items():
        tin = (cfg.get("tiles") or {}).get(k) or {}
        tiles[k] = {"on": bool(tin.get("on", dv["on"])), "fps": max(1.0, float(tin.get("fps", dv["fps"])))}
    return {"player": pl, "enemy_fps": max(1.0, float(cfg.get("enemy_fps", ANIM_DEFAULTS["enemy_fps"]))), "tiles": tiles}


def _align_sets(sets: list[list[pygame.Surface]], bw: int = 24, bh: int = 21) -> list[list[pygame.Surface]]:
    """Richtet alle Frames mit EINEM gemeinsamen Versatz aus (Boden-bündig, mittig).

    Vorher wurde jedes Frame einzeln auf seine Pixel zugeschnitten und neu zentriert; dadurch
    wackelte die Figur in der Lauf-Animation und sprang beim Richtungswechsel nach links/rechts.
    """
    union = None
    for fs in sets:
        for f in fs:
            r = f.get_bounding_rect(min_alpha=12)
            if r.width > 0 and r.height > 0:
                union = r.copy() if union is None else union.union(r)
    if union is None:
        return sets
    dx = (bw - union.width) // 2 - union.x
    dy = bh - union.bottom
    out = []
    for fs in sets:
        lst = []
        for f in fs:
            o = pygame.Surface((bw, bh), pygame.SRCALPHA)
            o.blit(f, (dx, dy))
            lst.append(o.convert_alpha())
        out.append(lst)
    return out


def _recolor_hue(surf: pygame.Surface, shift: float = 0.36) -> pygame.Surface:
    """Maria: Farbton verschieben, Hautfarbe (Orange), Outline (dunkel) und Weiß bleiben erhalten."""
    out = surf.copy()
    w, h = out.get_size()
    for y in range(h):
        for x in range(w):
            r, g, b, a = out.get_at((x, y))
            if a == 0:
                continue
            hh, ss, vv = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            if ss < 0.25 or vv < 0.22 or 0.04 <= hh <= 0.125:
                continue
            nr, ng, nb = colorsys.hsv_to_rgb((hh + shift) % 1.0, ss, vv)
            out.set_at((x, y), (int(nr * 255), int(ng * 255), int(nb * 255), a))
    return out.convert_alpha()


def _make_star_frames(tex: pygame.Surface) -> list[pygame.Surface]:
    """Sternblock glitzert: helle gelbe Pixel pulsieren (4 Frames)."""
    frames = []
    w, h = tex.get_size()
    for k in (0, 40, 80, 40):
        f = tex.copy()
        if k:
            for y in range(h):
                for x in range(w):
                    r, g, b, a = f.get_at((x, y))
                    if a > 0 and r > 200 and g > 170 and b < 150:
                        f.set_at((x, y), (min(255, r + k // 2), min(255, g + k // 2), min(255, b + k * 2), a))
        frames.append(f.convert_alpha())
    return frames


def _make_gem_frames(gem: pygame.Surface) -> list[pygame.Surface]:
    """Diamant dreht sich: Breite schrumpft/wächst (6 Frames)."""
    gw, gh = gem.get_size()
    frames = []
    for wf in (1.0, 0.8, 0.5, 0.22, 0.5, 0.8):
        nw = max(2, int(round(gw * wf)))
        sc = pygame.transform.scale(gem, (nw, gh)).convert_alpha()
        o = pygame.Surface((gw, gh), pygame.SRCALPHA)
        o.blit(sc, ((gw - nw) // 2, 0))
        frames.append(o.convert_alpha())
    return frames


def _water_body_tile(tile: pygame.Surface) -> pygame.Surface:
    """Flache Variante ohne Wellenkamm (für Wasser, über dem schon Wasser liegt): füllt die Zelle komplett."""
    w, h = tile.get_size()
    first_full = 0
    for y in range(h):
        row = [tile.get_at((x, y)) for x in range(w)]
        if all(c.a > 200 for c in row) and all(tuple(c) == tuple(row[0]) for c in row):   # einfarbige Zeile = Wasserkörper
            first_full = y
            break
    body = tile.subsurface((0, first_full, w, h - first_full)).copy()
    return pygame.transform.scale(body, (w, h)).convert_alpha()


def _make_water_full_frames(tile: pygame.Surface) -> list[pygame.Surface]:
    """Wasserkachel (volle Zelle) wellt: Spalten werden oben versetzt, unten wird aufgefüllt (8 Frames)."""
    w, h = tile.get_size()
    frames = []
    for i in range(8):
        o = pygame.Surface((w, h), pygame.SRCALPHA)
        for x in range(w):
            dy = int(round(math.sin(i / 8.0 * 2 * math.pi + x / w * 2 * math.pi * 1.5) * 1.2))
            o.blit(tile, (x, dy), pygame.Rect(x, 0, 1, h))
            if dy < 0:
                o.fill(tile.get_at((x, h - 1)), (x, h + dy, 1, -dy))
        frames.append(o.convert_alpha())
    return frames


def _make_water_frames(water: pygame.Surface) -> list[pygame.Surface]:
    """Wasser wellt: Spalten werden pro Frame sinusförmig versetzt (8 Frames)."""
    ww, wh = water.get_size()
    frames = []
    for i in range(8):
        o = pygame.Surface((ww, wh + 3), pygame.SRCALPHA)
        for x in range(ww):
            dy = 1 + int(round(math.sin(i / 8.0 * 2 * math.pi + x / ww * 2 * math.pi * 1.5) * 1.4))
            o.blit(water, (x, dy), pygame.Rect(x, 0, 1, wh))
        frames.append(o.convert_alpha())
    return frames


def clamp24x21(w: int, h: int) -> tuple[int, int]:
    return (max(1, min(MAX_W, int(w))), max(1, min(MAX_H, int(h))))


def _asset_search_dirs() -> list[Path]:
    dirs: list[Path] = []
    for base in (eng.EXE_DIR, eng.BASE_DIR, eng.ASSET_DIR, Path.cwd()):
        for cand in (base / "giana_assets", base / "giana_assets" / "tiles", base / "giana_assets" / "sprites", base):
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def find_sheet(suffix: str):
    target = suffix.lower()
    for d in _asset_search_dirs():
        for f in sorted(d.glob("*.png")):
            if target in f.name.lower():
                return f
    return None


def find_player_sheet():
    for name in ("Player.png", "Giana_Sisters.png"):
        f = find_sheet(name)
        if f is not None:
            return f
    return None


def find_enemies_sheet():
    return find_sheet("Enemies.png")


def _resolve_maker_path(rel_or_abs: str | None) -> Path | None:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    if p.is_file():
        return p
    for root in (eng.EXE_DIR, eng.BASE_DIR, eng.ASSET_DIR, Path.cwd()):
        for cand in (
            root / rel_or_abs,
            root / "giana_assets" / p.name,
            root / "giana_assets" / "sprites" / p.name,
            root / "giana_assets" / "tiles" / p.name,
            root / "giana_assets" / "sounds" / p.name,
        ):
            if cand.is_file():
                return cand
    return None


def _color_dist_sq(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _clear_matching_edge_bg(surf: pygame.Surface, tol: float = 24.0, kind: str = "generic") -> set:
    w, h = surf.get_size()
    if w < 2 or h < 2 or kind == "tile":
        return set()
    total = w * h
    if 1.0 - (pygame.mask.from_surface(surf, 250).count() / float(total)) >= 0.02:
        return set()
    edge_pts = (
        [(x, 0) for x in range(w)]
        + [(x, h - 1) for x in range(w)]
        + [(0, y) for y in range(1, h - 1)]
        + [(w - 1, y) for y in range(1, h - 1)]
    )
    opaque = [(c.r, c.g, c.b) for x, y in edge_pts for c in (surf.get_at((x, y)),) if c.a > 64]
    if not opaque:
        return set()
    bg_rgb = max(set(opaque), key=opaque.count)
    if opaque.count(bg_rgb) < max(2, len(edge_pts) // 4):
        return set()
    tol_sq = tol * tol
    seen: set[tuple[int, int]] = set()
    q: deque[tuple[int, int]] = deque()
    for x, y in edge_pts:
        if (x, y) not in seen:
            px = surf.get_at((x, y))
            if px.a == 0 or _color_dist_sq((px.r, px.g, px.b), bg_rgb) <= tol_sq:
                seen.add((x, y))
                q.append((x, y))
    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen:
                npx = surf.get_at((nx, ny))
                if npx.a == 0 or _color_dist_sq((npx.r, npx.g, npx.b), bg_rgb) <= tol_sq:
                    seen.add((nx, ny))
                    q.append((nx, ny))
    if len(seen) > int(total * 0.85):
        return set()
    for pos in seen:
        surf.set_at(pos, (0, 0, 0, 0))
    return {bg_rgb}


def _defringe_key_halo(surf: pygame.Surface, keys, tol: float = 40.0) -> None:
    if not keys:
        return
    w, h = surf.get_size()
    tol_sq = tol * tol
    clear = []
    for y in range(h):
        for x in range(w):
            c = surf.get_at((x, y))
            if c.a == 0:
                continue
            near_clear = (
                (x > 0 and surf.get_at((x - 1, y)).a == 0)
                or (x < w - 1 and surf.get_at((x + 1, y)).a == 0)
                or (y > 0 and surf.get_at((x, y - 1)).a == 0)
                or (y < h - 1 and surf.get_at((x, y + 1)).a == 0)
            )
            if near_clear and any(_color_dist_sq((c.r, c.g, c.b), k) <= tol_sq for k in keys):
                clear.append((x, y))
    for pos in clear:
        surf.set_at(pos, (0, 0, 0, 0))


def make_transparent_sprite(surf: pygame.Surface, tol: float = 24.0, flood_edges: bool = True, kind: str = "generic") -> pygame.Surface:
    w, h = surf.get_size()
    out = pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
    src = surf.copy()
    key = src.get_colorkey()
    src.set_colorkey(None)
    if key is not None:
        keyed = pygame.Surface(src.get_size(), pygame.SRCALPHA, 32)
        keyed.blit(src, (0, 0))
        src = keyed
    out.blit(src.convert_alpha(), (0, 0))
    removed_keys: set = set()
    out.lock()
    try:
        for yy in range(out.get_height()):
            for xx in range(out.get_width()):
                c = out.get_at((xx, yy))
                rgb = (c.r, c.g, c.b)
                if c.a <= 8 or (kind in ("player", "enemy") and c.a < 48):
                    out.set_at((xx, yy), (0, 0, 0, 0))
                    continue
                hit = None
                if key is not None and _color_dist_sq(rgb, (key.r, key.g, key.b)) <= 144.0:
                    hit = (key.r, key.g, key.b)
                else:
                    for kc in CHROMA_KEYS:
                        if _color_dist_sq(rgb, kc) <= 144.0:
                            hit = kc
                            break
                if hit is not None:
                    removed_keys.add(hit)
                    out.set_at((xx, yy), (0, 0, 0, 0))
    finally:
        out.unlock()
    if flood_edges:
        removed_keys |= _clear_matching_edge_bg(out, tol=tol, kind=kind)
    if removed_keys:
        _defringe_key_halo(out, removed_keys)
    return out.convert_alpha()


def cut(sheet: pygame.Surface, x: int, y: int, w: int, h: int, trim: bool = False, kind: str = "generic") -> pygame.Surface:
    if w <= 0 or h <= 0 or x >= sheet.get_width() or y >= sheet.get_height():
        tw, th = clamp24x21(w, h)
        return pygame.Surface((tw, th), pygame.SRCALPHA)
    cw = min(w, sheet.get_width() - x)
    ch = min(h, sheet.get_height() - y)
    s = pygame.Surface((cw, ch), pygame.SRCALPHA)
    s.blit(sheet, (0, 0), pygame.Rect(x, y, cw, ch))
    s = make_transparent_sprite(s, tol=24.0, flood_edges=True, kind=kind)
    if trim:
        bbox = s.get_bounding_rect(min_alpha=10)
        if bbox.width > 0 and bbox.height > 0:
            s = s.subsurface(bbox).copy().convert_alpha()
    tw, th = clamp24x21(s.get_width(), s.get_height())
    if s.get_size() != (tw, th):
        s = pygame.transform.scale(s, (tw, th)).convert_alpha()
    return s


def crop_content(sf: pygame.Surface) -> pygame.Surface:
    """Schneidet transparente Ränder ab (Bodenkacheln müssen ihre Zelle lückenlos füllen)."""
    try:
        bb = sf.get_bounding_rect(min_alpha=10)
        if bb.width > 0 and bb.height > 0 and (bb.width, bb.height) != sf.get_size():
            return sf.subsurface(bb).copy().convert_alpha()
    except Exception:
        pass
    return sf


FILL_TILE_KEYS = ("dirt", "plank")   # werden auf die ganze Kachel gestreckt -> keine Lücken


def cut_free(sheet: pygame.Surface, x: int, y: int, w: int, h: int, trim: bool = False, kind: str = "generic") -> pygame.Surface:
    """Wie cut(), aber ohne die 24x21-Begrenzung (Höhlenausgang, Kacheln: kein Quetschen/Verzerren)."""
    if w <= 0 or h <= 0 or x >= sheet.get_width() or y >= sheet.get_height():
        return pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
    cw = min(w, sheet.get_width() - x)
    ch = min(h, sheet.get_height() - y)
    sf = pygame.Surface((cw, ch), pygame.SRCALPHA)
    sf.blit(sheet, (0, 0), pygame.Rect(x, y, cw, ch))
    sf = make_transparent_sprite(sf, tol=24.0, flood_edges=True, kind=kind)
    if trim:
        bbox = sf.get_bounding_rect(min_alpha=10)
        if bbox.width > 0 and bbox.height > 0:
            sf = sf.subsurface(bbox).copy().convert_alpha()
    return sf


def fit_box(s: pygame.Surface, bw: int = 24, bh: int = 21, anchor_bottom: bool = True, kind: str = "generic") -> pygame.Surface:
    bw, bh = clamp24x21(bw, bh)
    src = make_transparent_sprite(s, tol=24.0, flood_edges=True, kind=kind)
    bbox = src.get_bounding_rect(min_alpha=12)
    if bbox.width > 0 and bbox.height > 0:
        src = src.subsurface(bbox).copy().convert_alpha()
    sw, sh = src.get_size()
    if sw <= 0 or sh <= 0:
        return pygame.Surface((bw, bh), pygame.SRCALPHA)
    if sw <= bw and sh <= bh:
        work = src
    else:
        scale = min(bw / sw, bh / sh)
        nw = max(1, int(round(sw * scale)))
        nh = max(1, int(round(sh * scale)))
        work = pygame.transform.scale(src, (nw, nh)).convert_alpha()
    ww, wh = work.get_size()
    out = pygame.Surface((bw, bh), pygame.SRCALPHA)
    dx = (bw - ww) // 2
    dy = (bh - wh) if anchor_bottom else (bh - wh) // 2
    out.blit(work, (dx, dy))
    return out.convert_alpha()


def _get_player_coords() -> dict[str, list[tuple[int, int, int, int]]]:
    base = {
        "normal_right": [(1 + 25 * i, 1 + 22 * 0, 24, 21) for i in range(7)],
        "normal_left": [(1 + 25 * i, 1 + 22 * 1, 24, 21) for i in range(7)],
        "punk_right": [(1 + 25 * i, 1 + 22 * 3, 24, 21) for i in range(7)],
        "punk_left": [(1 + 25 * i, 1 + 22 * 4, 24, 21) for i in range(7)],
        "skull": [(1 + 25 * i, 45, 24, 21) for i in range(3)],
        "cheer": [(176, 1, 24, 21)],
    }
    custom = MAKER_PROJECT.get("player_sheet_coords")
    if isinstance(custom, dict):
        for k, v in custom.items():
            if isinstance(v, list) and v:
                parsed = [
                    (int(item[0]), int(item[1]), int(item[2]), int(item[3]))
                    for item in v
                    if isinstance(item, (list, tuple)) and len(item) >= 4
                ]
                if parsed:
                    base[k] = parsed
    return base


def _get_enemy_coords() -> dict[str, dict]:
    base = {
        "E": dict(left=34, right=49, w=24, h=14, xs=[1, 26, 51], dead=76, hb=(24, 21), speed=60),
        "e": dict(left=108, right=128, w=24, h=19, xs=[1, 26, 51], dead=76, hb=(24, 21), speed=50),
        "c": dict(left=148, right=159, w=20, h=10, xs=[1, 22, 43, 64], dead=85, hb=(24, 21), speed=90),
        "m": dict(left=1, right=1, w=24, h=17, xs=[1, 26], dead=51, hb=(24, 21), speed=75),
    }
    custom = MAKER_PROJECT.get("enemy_sheet_coords")
    if isinstance(custom, dict):
        for kind, cfg in custom.items():
            if isinstance(cfg, dict):
                merged = dict(base.get(kind, dict(left=1, right=1, w=24, h=21, xs=[1], dead=None, hb=(24, 21), speed=65)))
                merged.update(cfg)
                base[kind] = merged
    return base


PLAYER_COORDS = _get_player_coords()
ENEMY = _get_enemy_coords()
BEE = dict(left=64, right=86, w=24, h=21, xs=[1, 26, 51, 76], hb=(24, 21))


class Art:
    def __init__(self):
        self.ok = False
        self.missing: list[str] = []
        self.sheet_tiles: list[pygame.Surface] = []
        self.placed_sheet_tiles: dict[tuple[int, int], pygame.Surface] = {}
        self.custom_sprites: dict[str, pygame.Surface] = {}
        self.custom_player_frames: list[pygame.Surface] = []
        self.custom_enemy_frames: list[pygame.Surface] = []
        self.custom_tile_variants: dict[str, list[pygame.Surface]] = {}
        self.title_bg: pygame.Surface | None = None
        self.gameover_bg: pygame.Surface | None = None

        p_sheet_file = find_player_sheet()
        e_sheet_file = find_enemies_sheet()
        files = {
            "player": p_sheet_file,
            "enemy": e_sheet_file,
            "stage": find_sheet("Stage_01.png"),
        }
        file2 = find_sheet("Stage_02.png")

        self.missing = [
            label
            for key, label in (("player", "Player.png"), ("enemy", "Enemies.png"), ("stage", "Stage_01.png"))
            if files[key] is None
        ]
        if self.missing:
            return

        def load_raw(p):
            im = pygame.image.load(str(p))
            im.set_colorkey(None)
            return im.convert_alpha()

        load_spr = lambda p, kind="generic": make_transparent_sprite(load_raw(p), tol=24.0, flood_edges=True, kind=kind)
        ps, es = load_raw(files["player"]), load_raw(files["enemy"])

        def cut_cells(sheet, coords_list, kind="player"):
            return [cut(sheet, x, y, w, h, kind=kind) for x, y, w, h in coords_list]

        def build_player_set(sheet):
            raw = [
                cut_cells(sheet, PLAYER_COORDS["normal_right"]),
                cut_cells(sheet, PLAYER_COORDS["normal_left"]),
                cut_cells(sheet, PLAYER_COORDS["punk_right"]),
                cut_cells(sheet, PLAYER_COORDS["punk_left"]),
                cut_cells(sheet, PLAYER_COORDS["skull"]),
                cut_cells(sheet, PLAYER_COORDS["cheer"]) or [pygame.Surface((24, 21), pygame.SRCALPHA)],
            ]
            nr, nl, pr_, pl_, sk, ch = _align_sets(raw)
            return {("n", 1): nr, ("n", -1): nl, ("p", 1): pr_, ("p", -1): pl_}, sk, ch[0]

        self.pl, self.skull, self.cheer = build_player_set(ps)

        # Spielerin 2 (2-Spieler-Modus): eigene Maria.png, sonst Farbton-Variante von Giana
        self.pl_maria, self.skull_maria = None, None
        try:
            maria_file = find_sheet("Maria.png")
            if maria_file is not None:
                self.pl_maria, self.skull_maria, _ = build_player_set(load_raw(maria_file))
            else:
                self.pl_maria = {k: [_recolor_hue(f) for f in v] for k, v in self.pl.items()}
                self.skull_maria = [_recolor_hue(f) for f in self.skull]
        except Exception:
            self.pl_maria, self.skull_maria = None, None

        self.items = {
            "punk": [fit_box(cut(ps, 1 + 19 * i, 200, 18, 15, kind="generic"), 24, 21, kind="generic") for i in range(4)],
            "bolt": [fit_box(cut(ps, 87, 200, 21, 15, kind="generic"), 24, 21, kind="generic")],
            "berry": [fit_box(cut(ps, 109, 199, 22, 16, kind="generic"), 24, 21, kind="generic")],
            "clock": [fit_box(cut(ps, 132, 199, 19, 16, kind="generic"), 24, 21, kind="generic")],
            "bomb": [fit_box(cut(ps, 152, 199, 16, 16, kind="generic"), 24, 21, kind="generic")],
            "life": [fit_box(cut(ps, 182, 199, 15, 16, kind="generic"), 24, 21, kind="generic")],
        }
        self.boom = [fit_box(cut(ps, 1 + 17 * i, 225, 16, 13, kind="generic"), 24, 21, kind="generic") for i in range(4)]

        self.en: dict[str, dict] = {}
        for kind, sp in list(ENEMY.items()) + [("F", BEE)]:
            d = {"L": [], "R": [], "dL": None, "dR": None}
            raw_l = [cut(es, x, sp["left"], sp["w"], sp["h"], kind="enemy") for x in sp["xs"]]
            raw_r = [cut(es, x, sp["right"], sp["w"], sp["h"], kind="enemy") for x in sp["xs"]]
            sets = [raw_l, raw_r]
            if sp.get("dead") is not None:
                sets.append([cut(es, sp["dead"], sp["left"], sp["w"], sp["h"], kind="enemy")])
                sets.append([cut(es, sp["dead"], sp["right"], sp["w"], sp["h"], kind="enemy")])
            al = _align_sets(sets)
            d["L"], d["R"] = al[0], al[1]
            if sp.get("dead") is not None:
                d["dL"], d["dR"] = al[2][0], al[3][0]
            self.en[kind] = d

        st = load_raw(files["stage"])
        self.sheets = {"stage_01.png": st}

        def theme(sheet, ground, brick, star, stair, pipe_box, cave_box, cave_dx, bushes, water=None):
            def tex(r, trim_x=False):
                # Volle Sheet-Fläche -> exakt eine Kachel. Nur der Boden wird seitlich beschnitten
                # (transparente Ränder erzeugten Lücken); Blöcke (Ziegel/Stern/Stufe) behalten ihre
                # gesamte Höhe, damit Sternblock und Ziegel exakt gleich hoch sind.
                sf = cut_free(sheet, *r, trim=False, kind="tile")
                if trim_x:
                    bb = sf.get_bounding_rect(min_alpha=10)
                    if bb.width > 0:
                        sf = sf.subsurface((bb.x, 0, bb.width, sf.get_height())).copy()
                return pygame.transform.scale(sf, (TILE, TILE)).convert_alpha()

            pipe = cut(sheet, *pipe_box, trim=True, kind="tile")
            pw, ph = pipe.get_size()
            cave_img = cut_free(sheet, *cave_box, trim=True, kind="tile")
            cw0, ch0 = cave_img.get_size()
            if cw0 > 0 and ch0 > 0:
                # Höhlenausgang: 2 Kacheln hoch, Seitenverhältnis bleibt erhalten
                cave_img = pygame.transform.scale(
                    cave_img, (max(1, int(round(cw0 * (TILE * 2) / ch0))), TILE * 2)
                ).convert_alpha()
            star_tex = tex(star)
            return NS(
                star_frames=_make_star_frames(star_tex),
                water_frames=_make_water_frames(water) if isinstance(water, pygame.Surface) else [],
                ground=tex(ground, True),
                brick=tex(brick),
                star=star_tex,
                stair=tex(stair),
                pipe_top=pygame.transform.scale(pipe.subsurface((0, 0, pw, max(1, ph // 2))).copy(), (TILE, TILE)).convert_alpha(),
                pipe_bot=pygame.transform.scale(
                    pipe.subsurface((0, ph // 2, pw, max(1, ph - ph // 2))).copy(), (TILE, TILE)
                ).convert_alpha(),
                cave=cave_img,
                cave_dx=cave_dx,
                bushes=bushes,
                water=water,
                sheet_tiles=[],
            )

        bushes = [
            fit_box(cut(st, 54, 100, 46, 36, trim=True, kind="tile"), 24, 21, kind="tile"),
            fit_box(cut(st, 158, 100, 36, 36, trim=True, kind="tile"), 24, 21, kind="tile"),
        ]
        t1 = theme(st, (40, 136, 24, 24), (344, 24, 24, 16), (368, 24, 24, 16), (1640, 120, 24, 16),
                   (560, 60, 60, 76), (1984, 88, 64, 48), 0, bushes)
        self.themes = [t1]
        if file2:
            st2 = load_raw(file2)
            self.sheets["stage_02.png"] = st2
            water = pygame.transform.scale(cut(st2, 1800, 146, 32, 14, kind="tile"), (TILE, 14)).convert_alpha()
            self.themes.append(theme(st2, (24, 128, 24, 24), (168, 80, 24, 16), (120, 80, 24, 16),
                                     (1136, 0, 24, 16), (310, 70, 70, 58), (1976, 72, 72, 56), 0, [], water))
        # Wasser-Sprite (wasser.png bzw. Maker-Dialog "Wasser-Sprite laden"): füllt die ganze Kachel, auch in Level 1
        water_src = None
        explicit_water = False
        try:
            sp_w = (MAKER_PROJECT.get("sprites") or {}).get("water")
            res_w = _resolve_maker_path(sp_w) if sp_w else None
            if res_w:
                water_src = load_spr(res_w, "tile")
                explicit_water = True
            else:
                wf = find_sheet("wasser.png")
                if wf is not None:
                    water_src = load_raw(wf)
        except Exception:
            water_src = None
        if water_src is not None:
            wt = crop_content(water_src)
            self.water_tile = pygame.transform.scale(wt, (TILE, TILE)).convert_alpha()
            water14 = pygame.transform.scale(wt, (TILE, 14)).convert_alpha()
        else:
            self.water_tile = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
            self.water_tile.fill((0, 0, 238, 255))
            pygame.draw.rect(self.water_tile, (102, 102, 255, 255), (0, 0, TILE, 3))
            water14 = None
        self.water_body = _water_body_tile(self.water_tile)
        self.water_full_frames = _make_water_full_frames(self.water_tile)
        for ti, th_ in enumerate(self.themes):
            th_.water_full = []
            if water14 is not None and (ti == 0 or explicit_water or not isinstance(th_.water, pygame.Surface)):
                th_.water = water14
                th_.water_frames = []
                th_.water_full = self.water_full_frames
        self.gem = fit_box(cut(st, 1784, 80, 16, 16, kind="tile"), 16, 16, anchor_bottom=False, kind="tile")
        self.gem_frames: list[pygame.Surface] = _make_gem_frames(self.gem)
        self.custom_tile_anims: dict[str, tuple[list[pygame.Surface], float]] = {}
        self._build_custom_tile_anims(load_raw)

        for key, sp_path in (MAKER_PROJECT.get("sprites") or {}).items():
            resolved = _resolve_maker_path(sp_path)
            if resolved:
                try:
                    k_kind = "player" if key == "player" else ("enemy" if key == "enemy" else "tile")
                    if key in FILL_TILE_KEYS:
                        self.custom_sprites[key] = crop_content(load_spr(resolved, "tile"))
                    else:
                        self.custom_sprites[key] = fit_box(load_spr(resolved, k_kind), 24, 21, anchor_bottom=True, kind=k_kind)
                except Exception:
                    pass

        for fp in (MAKER_PROJECT.get("player_frames") or []):
            if "player_coord_" in str(fp) or "giana_player_" in str(fp):
                continue
            resolved = _resolve_maker_path(fp)
            if resolved:
                try:
                    self.custom_player_frames.append(fit_box(load_spr(resolved, "player"), 24, 21, anchor_bottom=True, kind="player"))
                except Exception:
                    pass

        for fp in (MAKER_PROJECT.get("enemy_frames") or []):
            if "enemy_coord_" in str(fp) or "giana_enemy_" in str(fp):
                continue
            resolved = _resolve_maker_path(fp)
            if resolved:
                try:
                    self.custom_enemy_frames.append(fit_box(load_spr(resolved, "enemy"), 24, 21, anchor_bottom=True, kind="enemy"))
                except Exception:
                    pass

        for tk_key, v_list in (MAKER_PROJECT.get("tile_variants") or {}).items():
            loaded_vars: list[pygame.Surface] = []
            for vp in (v_list or []):
                resolved = _resolve_maker_path(vp)
                if resolved:
                    try:
                        img_v = load_spr(resolved, "tile")
                        loaded_vars.append(crop_content(img_v) if tk_key in FILL_TILE_KEYS else img_v)
                    except Exception:
                        pass
            if loaded_vars:
                self.custom_tile_variants[tk_key] = loaded_vars

        if "coin" in self.custom_sprites:
            self.gem = fit_box(self.custom_sprites["coin"], 16, 16, anchor_bottom=False, kind="tile")
            self.gem_frames = _make_gem_frames(self.gem)

        if self.custom_player_frames:
            p_frames = [fit_box(f, 24, 21, anchor_bottom=True, kind="player") for f in self.custom_player_frames]
            p_flip = [pygame.transform.flip(f, True, False).convert_alpha() for f in p_frames]
            self.pl[("n", 1)] = p_frames
            self.pl[("n", -1)] = p_flip
            self.pl[("p", 1)] = p_frames
            self.pl[("p", -1)] = p_flip
            if self.pl_maria is not None and find_sheet("Maria.png") is None:
                self.pl_maria = {k: [_recolor_hue(f) for f in v] for k, v in self.pl.items()}

        if self.custom_enemy_frames:
            e_frames = [fit_box(f, 24, 21, anchor_bottom=True, kind="enemy") for f in self.custom_enemy_frames]
            e_flip = [pygame.transform.flip(f, True, False).convert_alpha() for f in e_frames]
            for kind in self.en:
                self.en[kind]["L"] = e_frames
                self.en[kind]["R"] = e_flip

        screens_cfg = MAKER_PROJECT.get("screens") or {}
        t_bg = _resolve_maker_path(screens_cfg.get("title_bg"))
        if t_bg:
            try:
                self.title_bg = pygame.transform.scale(load_raw(t_bg), (W, H)).convert_alpha()
            except Exception:
                pass
        g_bg = _resolve_maker_path(screens_cfg.get("gameover_bg"))
        if g_bg:
            try:
                self.gameover_bg = pygame.transform.scale(load_raw(g_bg), (W, H)).convert_alpha()
            except Exception:
                pass

        sheet_pool = [fit_box(t, 24, 21, anchor_bottom=False, kind="tile") for t in self.sheet_tiles]
        maker_ss = _resolve_maker_path(MAKER_PROJECT.get("spritesheet"))
        if maker_ss:
            try:
                ss_surf = load_raw(maker_ss)
                fw = min(24, int(MAKER_PROJECT.get("spritesheet_frame_w") or 24))
                fh = min(21, int(MAKER_PROJECT.get("spritesheet_frame_h") or 21))
                extracted = []
                for r in range(0, max(1, ss_surf.get_height() - fh + 1), max(1, fh)):
                    for c in range(0, max(1, ss_surf.get_width() - fw + 1), max(1, fw)):
                        extracted.append(fit_box(cut(ss_surf, c, r, fw, fh, trim=False, kind="tile"), 24, 21, anchor_bottom=True, kind="tile"))
                if extracted:
                    sheet_pool = extracted
            except Exception:
                pass

        for coord_str, f_idx in (MAKER_PROJECT.get("sheet_tiles") or {}).items():
            try:
                if isinstance(f_idx, str) and ":" in f_idx:
                    continue
                gx_s, gy_s = coord_str.split(",", 1)
                gx, gy = int(gx_s), int(gy_s)
                idx = int(f_idx)
                if 0 <= idx < len(sheet_pool):
                    self.placed_sheet_tiles[(gx, gy)] = sheet_pool[idx].convert_alpha()
            except Exception:
                pass

        self.ok = len(self.themes) > 0


def _build_custom_tile_anims_impl(art: "Art", load_raw) -> None:
    """Eigene Kachel-Animationen aus Tilesheets: project['animations']['custom_tiles'] = [{char, sheet, fps, frames}]."""
    for entry in (MAKER_PROJECT.get("animations") or {}).get("custom_tiles") or []:
        try:
            ch = str(entry.get("char") or "")[:1]
            frames_def = entry.get("frames") or []
            if not ch or not frames_def:
                continue
            sheet_name = str(entry.get("sheet") or "stage_01.png")
            sheet = art.sheets.get(sheet_name.lower())
            if sheet is None:
                path = find_sheet(sheet_name)
                sheet = load_raw(path) if path is not None else None
                if sheet is not None:
                    art.sheets[sheet_name.lower()] = sheet
            if sheet is None:
                continue
            frames = []
            for fx, fy, fw, fh in frames_def:
                sf = cut_free(sheet, int(fx), int(fy), int(fw), int(fh), trim=False, kind="tile")
                frames.append(pygame.transform.scale(sf, (TILE, TILE)).convert_alpha())
            if frames:
                art.custom_tile_anims[ch] = (frames, max(1.0, float(entry.get("fps") or 6)))
        except Exception:
            continue


Art._build_custom_tile_anims = lambda self, load_raw: _build_custom_tile_anims_impl(self, load_raw)


class GEnemy(eng.Enemy):
    def __init__(self, kind: str, tx: int, ty: int):
        super().__init__(tx, ty)
        sp = ENEMY[kind]
        self.kind = kind
        self.w, self.h = clamp24x21(*sp["hb"])
        self.x = float(tx * TILE + (TILE - self.w) // 2)
        self.y = float((ty + 1) * TILE - self.h)
        self.SPEED = sp["speed"]
        self.anim = random.random()


class Bee:
    kind = "F"

    def __init__(self, tx: int, ty: int):
        self.w, self.h = clamp24x21(*BEE["hb"])
        self.x0 = float(tx * TILE + (TILE - self.w) // 2)
        self.start = self.x0
        self.y0 = float(ty * TILE)
        self.x, self.y = self.x0, self.y0
        self.dir = -1
        self.alive = True
        self.t = random.random() * 6
        self.anim = random.random()

    def update(self, tm: eng.Tilemap, dt: float) -> None:
        self.t += dt
        self.anim += dt
        nx = self.x0 + self.dir * 70 * dt
        ahead = int((nx + (self.w if self.dir > 0 else 0)) // TILE)
        if abs(nx - self.start) > 4 * TILE or tm.at(ahead, int((self.y + self.h / 2) // TILE)) in eng.SOLID_CHARS:
            self.dir = -self.dir
        else:
            self.x0 = nx
        self.x = self.x0
        self.y = self.y0 + math.sin(self.t * 3) * 26

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(round(self.x), round(self.y), self.w, self.h)


SHOT_REQUIRES_PUNK = True   # True: Schuss nur mit Punk-Power-Up ("!"-Block), False: immer
SHOT_KEYS = (pygame.K_x, pygame.K_LCTRL, pygame.K_RCTRL, pygame.K_f)
FIRE_SPEED = 330.0       # waagerecht, px/s (Super-Mario-Bros.-1-Feuerball)
FIRE_GRAVITY = 1500.0
FIRE_BOUNCE = -300.0     # Absprung vom Boden (ca. 1 Kachel hoch)
FIRE_MAX = 2             # wie in SMB1: höchstens 2 Feuerbälle gleichzeitig
SHOT_MAX = FIRE_MAX


class Shot:
    """Feuerball: wird leicht nach unten geworfen, hüpft über den Boden, explodiert an Wänden."""
    R = 4

    def __init__(self, x: float, y: float, d: int):
        self.x, self.y = x, y
        self.vx = FIRE_SPEED * d
        self.vy = 140.0
        self.d = d
        self.life = 3.2
        self.t = 0.0
        self.alive = True

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(int(self.x) - self.R - 1, int(self.y) - self.R - 1, 2 * self.R + 2, 2 * self.R + 2)


class Pickup:
    def __init__(self, kind: str, tx: int, ty: int):
        self.kind = kind
        self.x, self.y = tx * TILE, ty * TILE
        self.t = random.random() * 6

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(self.x + 2, self.y + 2, TILE - 4, TILE - 4)


def _txt(g, c: int, r: int, s: str) -> None:
    for i, ch in enumerate(s):
        if ch != " " and 0 <= r < len(g) and 0 <= c + i < len(g[r]):
            g[r][c + i] = ch


def level_1() -> list[str]:
    g, put, ground = eng._grid(130)
    ground([(24, 3), (52, 4), (70, 3), (100, 5)])
    put(2, 11, "P")
    for x in (6, 19, 34, 58, 78, 92, 113):
        put(x, 11, "b")
    _txt(g, 12, 8, "B?B!B")
    put(12, 6, "o", 5)
    put(21, 11, "E")
    put(23, 9, "o", 5)
    _txt(g, 30, 8, "B$B?B")
    put(38, 10, "T"); put(38, 11, "T")
    put(44, 6, "F")
    put(46, 11, "e")
    put(48, 11, "o"); put(49, 11, "o")
    put(66, 11, "m")
    for i, hgt in enumerate((1, 2, 3, 4)):
        for k in range(hgt):
            put(60 + i, 11 - k, "S")
    put(58, 7, "o", 3)
    put(76, 11, "c")
    put(80, 9, "T"); put(80, 10, "T"); put(80, 11, "T")
    _txt(g, 84, 8, "B?B?B")
    put(90, 7, "F")
    put(91, 11, "E")
    put(95, 11, "o", 3)
    _txt(g, 106, 8, "BB$BB")
    put(108, 11, "e")
    put(112, 11, "c"); put(116, 11, "m")
    put(120, 11, "o", 3)
    put(126, 11, "G")
    return ["".join(r) for r in g]


def level_2() -> list[str]:
    g, put, ground = eng._grid(120)
    ground([(18, 3), (34, 12), (70, 4), (96, 4)])
    for x in range(120):
        g[0][x] = "S"
    put(2, 11, "P")
    _txt(g, 10, 8, "B$B?B")
    put(13, 11, "E")
    put(18, 9, "o", 3)
    put(24, 11, "e"); put(30, 11, "c")
    put(34, 12, "M")
    put(36, 8, "o", 5)
    put(40, 5, "o", 5)
    for k in range(4):
        put(46, 8 + k, "T")
    put(46, 7, "o")
    _txt(g, 50, 8, "B!B")
    put(51, 7, "o")
    put(52, 11, "m")
    for i, hgt in enumerate((1, 2, 3, 4, 5, 6)):
        for k in range(hgt):
            put(56 + i, 11 - k, "S")
    put(57, 4, "o", 5)
    put(64, 5, "F")
    put(66, 11, "E")
    put(72, 9, "o", 3)
    _txt(g, 76, 8, "B?B?B$B")
    put(77, 7, "o", 5)
    put(84, 11, "e"); put(88, 11, "c")
    put(98, 10, "o", 3)
    put(97, 12, "V")
    put(103, 6, "F")
    put(106, 11, "E")
    put(110, 11, "o", 3)
    put(116, 11, "G")
    return ["".join(r) for r in g]


def _maker_level_rows() -> list[str] | None:
    rows = MAKER_PROJECT.get("level_rows")
    if isinstance(rows, list) and rows:
        return [str(r) for r in rows]
    return None


def _build_levels() -> list[tuple]:
    """Level-Reihenfolge: alle Maker-Level (project['levels']), sonst Einzel-Level bzw. eingebaute Level."""
    out: list[tuple] = []
    lv = MAKER_PROJECT.get("levels")
    if isinstance(lv, list):
        for i, entry in enumerate(lv):
            if not isinstance(entry, dict):
                continue
            rows = entry.get("rows")
            if not (isinstance(rows, list) and rows):
                continue
            theme = max(0, min(1, int(entry.get("theme") or 0)))   # 0 = Stage-01-Optik, 1 = Stage-02-Optik (Wasser)
            out.append((str(entry.get("name") or f"LEVEL {i + 1}"), lambda r=[str(x) for x in rows]: r, theme, 1.0))
    if out:
        return out
    custom_rows = _maker_level_rows()
    if custom_rows:
        return [
            (
                MAKER_PROJECT.get("level_name") or "MAKER LEVEL",
                lambda r=custom_rows: r,
                max(0, min(1, int(MAKER_PROJECT.get("level_theme") or 0))),
                1.0,
            ),
            ("STAGE 2", level_2, 1, 1.25),
        ]
    return [("STAGE 1", level_1, 0, 1.0), ("STAGE 2", level_2, 1, 1.25)]


JUMP_BASE = eng.JUMP_SPEED
LEVELS = _build_levels()


def normalize_level_rows(rows: list[str]) -> list[str]:
    """Bringt jedes Level in eine passende Größe.

    - alle Zeilen gleich breit
    - leere Zeilen unter dem Boden entfallen (sonst steht der Boden mitten im Bild)
    - zu niedrige Level werden oben aufgefüllt, damit der Boden am unteren Bildrand sitzt
    """
    rows = [str(r).rstrip("\r\n") for r in rows]
    if not rows:
        rows = [" "]
    width = max(len(r) for r in rows)
    rows = [r.ljust(width) for r in rows]
    while len(rows) > 1 and not rows[-1].strip():
        rows.pop()
    min_rows = -(-VIEW_H // TILE)
    if len(rows) < min_rows:
        rows = [" " * width for _ in range(min_rows - len(rows))] + rows
    return rows


def preprocess(rows: list[str]):
    out, enemies, decor = [], [], []
    for y, r in enumerate(rows):
        s = list(r)
        for x, ch in enumerate(s):
            if ch in ENEMY or ch == "F":
                enemies.append((ch, x, y))
                s[x] = " "
            elif ch == "b":
                decor.append((x, y))
                s[x] = " "
        out.append("".join(s))
    return out, enemies, decor


_FONTS: dict[int, pygame.font.Font] = {}


def font(size: int) -> pygame.font.Font:
    if not pygame.get_init():
        pygame.init()
    if not pygame.font.get_init():
        pygame.font.init()
    sz = max(10, int(size))
    if sz not in _FONTS:
        try:
            _FONTS[sz] = pygame.font.Font(None, sz)
        except Exception:
            _FONTS[sz] = pygame.font.SysFont("arial", sz)
    return _FONTS[sz]


def fit_font_size(s: str, max_width: int, start_size: int = 36, min_size: int = 18) -> int:
    sz = start_size
    while sz > min_size:
        if font(sz).size(str(s))[0] <= max_width:
            return sz
        sz -= 2
    return min_size


def text(surf, s, pos, size=24, color=(255, 255, 255), center=False, shadow=BROWN, off=2):
    if not s:
        return
    f = font(size)
    img = f.render(str(s), True, color).convert_alpha()
    r = img.get_rect(center=pos) if center else img.get_rect(topleft=pos)
    if shadow:
        sh_img = f.render(str(s), True, shadow).convert_alpha()
        surf.blit(sh_img, r.move(off, off))
    surf.blit(img, r)


class Giana:
    def __init__(self, art: Art, start_in_play: bool = False):
        self.art = art
        self.screen = pygame.display.get_surface()
        self.view = pygame.Surface((VIEW_W, VIEW_H)).convert()
        self.scene_buf = pygame.Surface((W, H), pygame.SRCALPHA).convert_alpha()
        self.view_scaled = pygame.Surface((W, H)).convert()
        self.clock = pygame.time.Clock()

        opts = (MAKER_PROJECT.get("screens") or {}).get("options") or {}
        audio_cfg = MAKER_PROJECT.get("audio") or {}
        bgm_path = _resolve_maker_path(audio_cfg.get("bgm"))
        jump_path = _resolve_maker_path(audio_cfg.get("jump_sfx"))
        music_list = [pth for pth in (_resolve_maker_path(x) for x in (audio_cfg.get("music") or [])) if pth]
        sound_map = {}
        for ev_name, ev_rel in (audio_cfg.get("sounds") or {}).items():
            ev_path = _resolve_maker_path(ev_rel)
            if ev_path:
                sound_map[str(ev_name)] = ev_path
        self.sfx = eng.Sfx(
            custom_bgm_path=bgm_path,
            custom_jump_path=jump_path,
            volume=float(opts.get("volume", 0.8)),
            muted=bool(opts.get("muted", False)),
            music_files=music_list,
            sound_files=sound_map,
        )
        pad_cfg = MAKER_PROJECT.get("gamepad") or {}
        self.gamepad = eng.GamepadInput(deadzone=float(pad_cfg.get("deadzone", 0.35)))
        # Reihenfolge: TITELSCREEN -> Level 1 -> Level 2 -> ... -> Ende -> Titelscreen
        self.state = "play" if start_in_play else "title"
        self.intro = 0.0
        self.live_msg = 0.0
        self._reload_t = 0.0
        self._project_mtime = None
        try:
            if PROJECT_PATH is not None:
                self._project_mtime = PROJECT_PATH.stat().st_mtime_ns
        except OSError:
            pass
        self.show_options_overlay = False
        self.menu_idx = 0
        self.confirm_exit = False
        self.num_players = 1
        self.cur = 0
        self.card_t = 0.0
        self.pdata = [self._new_pdata(nm) for nm in PLAYER_NAMES]
        self.t = 0.0
        self.jump = False
        self.stars = [(random.random() * 3000, random.random() * 240, random.choice((0.1, 0.2, 0.35))) for _ in range(140)]
        self.load(0, full=True)
        self.sfx.music_state(self.state == "play")

    def load(self, idx: int, full: bool = False) -> None:
        if full:
            self.lives, self.score, self.gems, self.punk = 3, 0, 0, False
        self.idx = idx % len(LEVELS)
        self.level_name, builder, th, self.jump_mult = LEVELS[self.idx]
        self.theme = self.art.themes[th if th < len(self.art.themes) else 0]
        eng.JUMP_SPEED = JUMP_BASE * self.jump_mult
        self.banner = 2.5 if self.jump_mult > 1 else 0.0
        self.intro = 2.6
        self.sfx.select_track(self.idx)
        rows, enemies, decor = preprocess(normalize_level_rows(builder()))
        self.tm = eng.Tilemap(rows)
        sx, sy = self.tm.spawn
        self.player = eng.Player(sx, sy)
        self.enemies: list = [Bee(x, y) if k == "F" else GEnemy(k, x, y) for k, x, y in enemies]
        self.platforms = [eng.MovingPlatform(x, y, k) for x, y, k in self.tm.platforms]
        self.coins = [pygame.Rect(x * TILE + 4, y * TILE + 2, 16, 16) for x, y in self.tm.coins]
        self.decor = [(x, y, random.randrange(len(self.theme.bushes))) for x, y in decor] if self.theme.bushes else []
        self.pickups: list[Pickup] = []
        self.corpses: list[list] = []
        self.effects: list[list] = []
        self.particles: list[list] = []
        self.bumps: dict[tuple[int, int], float] = {}
        self.time_left = float(START_TIME)
        self.shots: list[Shot] = []
        self.puffs: list[list] = []
        self.shot_cd = 0.0
        self.shoot_req = False
        self.boost = 0.0
        self.shake = 0.0
        self.anim = 0.0
        self.die_t = 0.0
        self.collected = 0
        gx, gy = self.tm.goal if self.tm.goal else (-10, -10)
        self.goal_rect = pygame.Rect(gx * TILE - TILE // 2, gy * TILE - TILE, TILE * 2, TILE * 2)
        self.cam_x, self.cam_y = self.cam_target()
        eng.RUN_SPEED = 300.0

    def _poll_hot_reload(self, dt: float) -> None:
        """Übernimmt Änderungen aus dem Maker in Echtzeit (project_data.json wird neu eingelesen)."""
        global LEVELS
        if PROJECT_PATH is None or _CLI_LEVEL_USED:
            return
        self._reload_t += dt
        if self._reload_t < 0.5:
            return
        self._reload_t = 0.0
        try:
            m = PROJECT_PATH.stat().st_mtime_ns
        except OSError:
            return
        if self._project_mtime is None:
            self._project_mtime = m
            return
        if m == self._project_mtime:
            return
        try:
            with open(PROJECT_PATH, "r", encoding="utf-8") as f:
                new_proj = json.load(f)
        except Exception:
            return   # Datei wird gerade geschrieben -> nächster Versuch
        self._project_mtime = m
        MAKER_PROJECT.clear()
        MAKER_PROJECT.update(new_proj)
        LEVELS = _build_levels()
        if self.state != "title":
            self._hot_reload_level()
        self.live_msg = 1.6

    def _touching_water_tile(self) -> bool:
        """Berührt Giana eine Wasser-Kachel (W)? Wasser ist tödlich."""
        p = self.player
        for fx in (p.x + 4, p.x + p.w - 4):
            for fy in (p.y + p.h * 0.5, p.y + p.h - 3):
                if self.tm.at(int(fx // TILE), int(fy // TILE)) == "W":
                    return True
        return False

    def _player_blocked(self) -> bool:
        p = self.player
        for fx in (p.x + 1, p.x + p.w - 1):
            for fy in (p.y + 1, p.y + p.h - 1):
                if self.tm.at(int(fx // TILE), int(fy // TILE)) in eng.SOLID_CHARS:
                    return True
        return False

    def _hot_reload_level(self) -> None:
        old = self.player
        keep = (old.x, old.y, old.vx, old.vy)
        lives, score, gems, punk, tl = self.lives, self.score, self.gems, self.punk, self.time_left
        self.load(min(self.idx, len(LEVELS) - 1))
        self.lives, self.score, self.gems, self.punk, self.time_left = lives, score, gems, punk, tl
        self.intro = 0.0
        px, py = self.player.x, self.player.y
        self.player.x, self.player.y, self.player.vx, self.player.vy = keep
        if self._player_blocked() or self.player.x > self.tm.pixel_w or self.player.y > self.tm.pixel_h:
            self.player.x, self.player.y, self.player.vx, self.player.vy = px, py, 0.0, 0.0
        self.cam_x, self.cam_y = self.cam_target()

    def _fire_solid(self, px: float, py: float) -> bool:
        return self.tm.at(int(px // TILE), int(py // TILE)) in eng.SOLID_CHARS

    def _explode_fire(self, sh: "Shot") -> None:
        sh.alive = False
        self.puffs.append([sh.x, sh.y, 0.0])
        self.sfx.play("land")

    def _update_fireball(self, sh: "Shot", dt: float) -> None:
        sh.t += dt
        sh.life -= dt
        R = Shot.R
        sh.vy = min(sh.vy + FIRE_GRAVITY * dt, 560.0)
        nx = sh.x + sh.vx * dt
        if self._fire_solid(nx + sh.d * R, sh.y):
            self._explode_fire(sh)          # Wand: Feuerball explodiert
            return
        sh.x = nx
        ny = sh.y + sh.vy * dt
        if sh.vy > 0:
            foot = ny + R
            ty = int(foot // TILE)
            ch = self.tm.at(int(sh.x // TILE), ty)
            top = ty * TILE
            if ch in eng.SOLID_CHARS or (ch == "=" and sh.y + R <= top + 2):
                sh.y = top - R
                sh.vy = FIRE_BOUNCE         # Boden: abprallen wie in SMB1
            else:
                sh.y = ny
        else:
            if self._fire_solid(sh.x, ny - R):
                self._explode_fire(sh)      # Decke: explodiert
                return
            sh.y = ny
        if sh.life <= 0 or sh.x < self.cam_x - 60 or sh.x > self.cam_x + VIEW_W + 60 or sh.y > self.tm.pixel_h + 60:
            sh.alive = False
            return
        for e in self.enemies:
            if e.alive and sh.rect.colliderect(e.rect):
                e.alive = False
                sh.alive = False
                self.score += 200
                self.sfx.play("stomp")
                self.puffs.append([sh.x, sh.y, 0.0])
                self.burst(e.x + e.w / 2, e.y + e.h / 2, (255, 140, 40), 14, 280)
                d_img = self.art.en.get(e.kind)
                c_img = d_img["dL" if e.dir < 0 else "dR"] if (d_img and e.kind != "F") else None
                if c_img:
                    self.corpses.append([e.x + e.w / 2, e.y + e.h, 0.5, c_img])
                return

    def cam_target(self):
        p = self.player
        tx = p.x + p.w / 2 - VIEW_W / 2
        ty = p.y + p.h / 2 - VIEW_H / 2
        max_x = max(0, self.tm.pixel_w - VIEW_W)
        max_y = max(0, self.tm.pixel_h - VIEW_H)
        return (max(0, min(tx, max_x)), max(0, min(ty, max_y)))

    def burst(self, x, y, color, n=10, speed=220.0):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            sp = random.uniform(0.3, 1.0) * speed
            self.particles.append([x, y, math.cos(a) * sp, math.sin(a) * sp - 80, random.uniform(0.3, 0.7), color])

    def kill(self, force: bool = False) -> None:
        p = self.player
        if self.punk and not force:
            self.punk = False
            p.invuln = 1.6
            self.sfx.play("hurt")
            self.burst(p.x + p.w / 2, p.y + p.h / 2, (255, 120, 200), 18, 300)
            return
        self.lives -= 1
        self.punk = False
        self.boost = 0.0
        eng.RUN_SPEED = 300.0
        self.sfx.play("hurt")
        self.shake = 0.3
        self.state = "dying"
        self.die_t = 1.3
        p.vx = p.vy = 0.0
        self.sfx.music_state(False)

    def after_death(self) -> None:
        if self.num_players == 2:
            self._save_cur()
            cur = self.pdata[self.cur]
            if cur["lives"] <= 0:
                cur["out"] = True
            other_i = 1 - self.cur
            other = self.pdata[other_i]
            if not other["out"] and not other["done"]:
                self._begin_turn(other_i)          # SMB1: nach einem Verlust ist der andere Spieler dran
                return
            if cur["out"]:
                self.sfx.play("gameover")
                self.state = "gameover"
                self.sfx.music_state(False)
                return
        elif self.lives <= 0:
            self.sfx.play("gameover")
            self.state = "gameover"
            self.sfx.music_state(False)
            return
        sx, sy = self.tm.spawn
        self.player.respawn(sx, sy)
        self.shots = []
        self.time_left = max(self.time_left, 120.0)
        self.state = "play"
        self.sfx.music_state(True)

    # ------------------------------------------------------------------ Spielerverwaltung (1 / 2 Spieler)
    def _new_pdata(self, name: str) -> dict:
        return {"name": name, "lives": 3, "score": 0, "gems": 0, "idx": 0, "punk": False, "out": False, "done": False}

    def _save_cur(self) -> None:
        self.pdata[self.cur].update(lives=self.lives, score=self.score, gems=self.gems, idx=self.idx, punk=self.punk)

    def _begin_turn(self, i: int) -> None:
        """Spieler i ist dran: eigenes Level/Leben/Punkte laden und die Kartenanzeige zeigen."""
        self.cur = i
        d = self.pdata[i]
        self.load(d["idx"])
        self.lives, self.score, self.gems, self.punk = d["lives"], d["score"], d["gems"], d["punk"]
        self.intro = 0.0
        self.card_t = 2.4
        self.state = "turncard"
        self.sfx.music_state(False)

    def start_game(self, n: int) -> None:
        self.num_players = n
        self.pdata = [self._new_pdata(nm) for nm in PLAYER_NAMES]
        self.cur = 0
        self.show_options_overlay = False
        self.confirm_exit = False
        self.load(0, full=True)
        if n == 2:
            self.intro = 0.0
            self.card_t = 2.4
            self.state = "turncard"
            self.sfx.music_state(False)
        else:
            self.state = "play"
            self.sfx.music_state(True)

    def _score_lines(self) -> list[str]:
        if self.num_players == 2:
            self._save_cur()
            return [f"{d['name']} {d['score']:06d}" for d in self.pdata]
        return [f"Score {self.score}"]

    def exit_game(self) -> None:
        try:
            pygame.quit()
        finally:
            sys.exit(0)

    def menu_move(self, delta: int) -> None:
        if self.state == "title":
            self.menu_idx = (self.menu_idx + delta) % len(TITLE_MENU)
        elif self.state == "paused":
            self.menu_idx = (self.menu_idx + delta) % len(PAUSE_MENU)

    def _title_activate(self, i: int) -> None:
        if i == 0:
            self.start_game(1)
        elif i == 1:
            self.start_game(2)
        elif i == 2:
            self.show_options_overlay = not self.show_options_overlay
        else:
            self.exit_game()

    def _resume(self) -> None:
        self.state = "play"
        self.sfx.music_state(True)

    def _pause_activate(self, i: int) -> None:
        if i == 0:
            self._resume()
        elif i == 1:
            self.show_options_overlay = not self.show_options_overlay
        elif i == 2:
            self.state = "title"
            self.menu_idx = 0
            self.sfx.music_state(False)
        else:
            self.confirm_exit = True

    def _after_win(self) -> None:
        if self.idx + 1 < len(LEVELS):
            self.load(self.idx + 1)
            if self.num_players == 2:
                self._save_cur()
                self.intro = 0.0
                self.card_t = 2.4
                self.state = "turncard"
                self.sfx.music_state(False)
            else:
                self.state = "play"
                self.sfx.music_state(True)
            return
        if self.num_players == 2:
            self.pdata[self.cur]["done"] = True
            self._save_cur()
            other_i = 1 - self.cur
            if not self.pdata[other_i]["out"] and not self.pdata[other_i]["done"]:
                self._begin_turn(other_i)
                return
        self.state = "end"

    def hit_block(self, tx: int, ty: int) -> None:
        ch = self.tm.rows[ty][tx]
        if ch == "B":
            if self.punk:
                self.tm.rows[ty][tx] = " "
                self.score += 50
                self.sfx.play("stomp")
                for _ in range(3):
                    self.burst(tx * TILE + 12, ty * TILE + 10, (136, 80, 30), 4, 260)
            else:
                self.bumps[(tx, ty)] = 0.15
        elif ch in "?!$":
            self.tm.rows[ty][tx] = "U"
            self.bumps[(tx, ty)] = 0.15
            if ch == "?":
                self.gems += 1
                self.score += 100
                self.sfx.play("coin")
                self.effects.append([tx * TILE + 4, ty * TILE - 18, 0.5, self.art.gem])
            else:
                kind = "punk" if ch == "!" else random.choice(["bolt", "berry", "clock", "bomb", "life"])
                self.pickups.append(Pickup(kind, tx, ty - 1))
                self.sfx.play("land")

    def collect(self, pk: Pickup) -> None:
        k = pk.kind
        self.sfx.play("coin")
        if k == "punk":
            self.punk = True
            self.score += 500
        elif k == "bolt":
            self.boost = 8.0
            eng.RUN_SPEED = 300.0 * 1.35
            self.score += 300
        elif k == "berry":
            self.score += 1000
        elif k == "clock":
            self.time_left += 60
            self.score += 200
        elif k == "life":
            self.lives += 1
            self.score += 500
        elif k == "bomb":
            for e in self.enemies:
                if e.alive:
                    e.alive = False
                    self.score += 200
                    self.burst(e.x + e.w / 2, e.y + e.h / 2, (255, 160, 40), 16, 320)
            self.shake = 0.4
        self.burst(pk.x + 12, pk.y + 10, (255, 238, 0), 12, 240)

    def update(self, dt: float, keys) -> None:
        self.t += dt
        for pt in self.particles:
            pt[3] += 900 * dt
            pt[0] += pt[2] * dt
            pt[1] += pt[3] * dt
            pt[4] -= dt
        self.particles = [q for q in self.particles if q[4] > 0]
        for ef in self.effects:
            ef[1] -= 60 * dt
            ef[2] -= dt
        self.effects = [e for e in self.effects if e[2] > 0]
        for c in self.corpses:
            c[2] -= dt
        self.corpses = [c for c in self.corpses if c[2] > 0]
        for pf in self.puffs:
            pf[2] += dt
        self.puffs = [pf for pf in self.puffs if pf[2] < 0.24]
        self.bumps = {k: v - dt for k, v in self.bumps.items() if v - dt > 0}
        self.shake = max(0.0, self.shake - dt)
        self.banner = max(0.0, self.banner - dt)
        self.live_msg = max(0.0, self.live_msg - dt)
        self._poll_hot_reload(dt)
        if self.state == "turncard":
            self.card_t -= dt
            if self.card_t <= 0:
                self.state = "play"
                self.intro = 0.0
                self.sfx.music_state(True)
            return
        if self.state == "dying":
            self.die_t -= dt
            if self.die_t <= 0:
                self.after_death()
            return
        if self.state != "play":
            return
        self.intro = max(0.0, self.intro - dt)

        p = self.player
        self.time_left -= dt
        if self.time_left <= 0:
            self.time_left = 0
            self.kill(force=True)
            return
        if self.boost > 0:
            self.boost -= dt
            if self.boost <= 0:
                eng.RUN_SPEED = 300.0
        for pl in self.platforms:
            pl.update(dt)

        pad_dir, pad_held = self.gamepad.read_state()
        if self.gamepad.consume_jump_latch():
            self.jump = True

        left = keys[pygame.K_LEFT] or keys[pygame.K_a]
        right = keys[pygame.K_RIGHT] or keys[pygame.K_d]
        kb_dir = int(right) - int(left)
        direction = kb_dir if kb_dir != 0 else pad_dir
        held = pad_held or any(keys[k] for k in (pygame.K_SPACE, pygame.K_UP, pygame.K_w, pygame.K_z))

        vy0 = p.vy
        p.update(self.tm, dt, direction, self.jump, held, self.platforms)
        self.jump = False
        if abs(p.vx) > 20 and p.on_ground:
            self.anim += dt * max(0.6, min(1.4, abs(p.vx) / max(1.0, eng.RUN_SPEED)))
        elif p.on_ground:
            self.anim = 0.0
        pc = (p.x + p.w / 2, p.y + p.h)
        if p.jumped:
            self.sfx.play("jump")
        if p.landed:
            self.burst(*pc, (200, 180, 120), 6, 120)

        if vy0 < 0 and p.vy == 0.0 and not p.on_ground:
            ty = int(p.y // TILE) - 1
            cx = int((p.x + p.w / 2) // TILE)
            cols = [cx] + [c for c in range(int(p.x // TILE), int((p.x + p.w - 0.01) // TILE) + 1) if c != cx]
            for tx in cols:
                if 0 <= ty < self.tm.h and self.tm.rows[ty][tx] in "B?!$":
                    self.hit_block(tx, ty)
                    break

        pr = p.rect
        for e in self.enemies:
            if not e.alive:
                continue
            e.update(self.tm, dt)
            if isinstance(e, GEnemy):
                e.anim += dt
            if pr.colliderect(e.rect):
                if p.vy > 0 and (p.y + p.h) - e.y < 16:
                    e.alive = False
                    p.vy = -eng.JUMP_SPEED * 0.7
                    self.score += 200
                    self.sfx.play("stomp")
                    self.burst(e.x + e.w / 2, e.y + e.h / 2, (255, 200, 80), 12, 260)
                    d = self.art.en.get(e.kind)
                    img = d["dL" if e.dir < 0 else "dR"] if (d and e.kind != "F") else None
                    if img:
                        self.corpses.append([e.x + e.w / 2, e.y + e.h, 0.5, img])
                elif p.invuln <= 0:
                    self.kill()
                    if self.state == "dying":
                        return
        self.enemies = [e for e in self.enemies if e.alive]

        # --- Giana-Feuerball (SMB1-Stil) ---
        self.shot_cd = max(0.0, self.shot_cd - dt)
        if self.shoot_req:
            self.shoot_req = False
            if (self.punk or not SHOT_REQUIRES_PUNK) and self.shot_cd <= 0 and len(self.shots) < FIRE_MAX:
                d = 1 if p.facing >= 0 else -1
                self.shots.append(Shot(p.x + p.w / 2 + d * (p.w / 2 + 3), p.y + p.h * 0.5, d))
                self.shot_cd = 0.05
                self.sfx.play("land")
        for sh in self.shots:
            self._update_fireball(sh, dt)
        self.shots = [sh for sh in self.shots if sh.alive]
        self.enemies = [e for e in self.enemies if e.alive]

        for pk in self.pickups[:]:
            pk.t += dt
            if pr.colliderect(pk.rect):
                self.pickups.remove(pk)
                self.collect(pk)
        for c in self.coins[:]:
            if pr.colliderect(c):
                self.coins.remove(c)
                self.gems += 1
                self.collected += 1
                self.score += 100
                self.sfx.play("coin")
                self.burst(c.centerx, c.centery, (255, 80, 110), 8, 200)
        if self._touching_water_tile():
            self.burst(p.x + p.w / 2, p.y + p.h, (80, 120, 255), 24, 320)
            self.kill(force=True)
            return
        if isinstance(self.theme.water, pygame.Surface) and p.y + p.h > (self.tm.h - 1) * TILE + 10:
            self.burst(p.x + p.w / 2, (self.tm.h - 1) * TILE + 6, (80, 120, 255), 24, 320)
            self.kill(force=True)
            return
        if p.y > self.tm.pixel_h + 100:
            self.kill(force=True)
            return
        if self.tm.goal and pr.colliderect(self.goal_rect):
            self.score += int(self.time_left) * 10
            self.sfx.play("win")
            self.state = "win"
            self.sfx.music_state(False)
            return
        tx, ty = self.cam_target()
        k = min(1.0, 8.0 * dt)
        self.cam_x += (tx - self.cam_x) * k
        self.cam_y += (ty - self.cam_y) * k

    def toggle_fullscreen(self) -> None:
        try:
            pygame.display.toggle_fullscreen()
        except pygame.error:
            surf = pygame.display.get_surface()
            size = surf.get_size() if surf is not None else (W, H)
            flags = pygame.SCALED | pygame.RESIZABLE
            if not (surf.get_flags() & pygame.FULLSCREEN if surf else False):
                flags |= pygame.FULLSCREEN
            _set_display_safe(size, flags)
        self.screen = pygame.display.get_surface()

    def on_key(self, key) -> None:
        go = key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
        up = key in (pygame.K_UP, pygame.K_w)
        down = key in (pygame.K_DOWN, pygame.K_s)
        if self.confirm_exit:
            if key in (pygame.K_j, pygame.K_y) or go:
                self.exit_game()
            elif key in (pygame.K_n, pygame.K_ESCAPE):
                self.confirm_exit = False
            return
        if key == pygame.K_F11:
            self.toggle_fullscreen()
            return
        if key == pygame.K_o:
            self.show_options_overlay = not self.show_options_overlay
            return
        if key == pygame.K_m:
            self.sfx.toggle_mute()
            self.sfx.music_state(self.state == "play")
            return
        if key == pygame.K_q and self.state != "title":
            self.confirm_exit = True       # Beenden (mit Rückfrage)
            return
        st = self.state
        if st == "title":
            if up:
                self.menu_move(-1)
            elif down:
                self.menu_move(1)
            elif key == pygame.K_1:
                self.start_game(1)
            elif key == pygame.K_2:
                self.start_game(2)
            elif go:
                self._title_activate(self.menu_idx)
            elif key in (pygame.K_ESCAPE, pygame.K_q):
                self.exit_game()
        elif st == "play":
            if key in SHOT_KEYS:
                self.shoot_req = True
            elif key in (pygame.K_SPACE, pygame.K_UP, pygame.K_w, pygame.K_z):
                self.jump = True
            elif key in (pygame.K_p, pygame.K_ESCAPE):
                self.state = "paused"
                self.menu_idx = 0
                self.sfx.music_state(False)
        elif st == "paused":
            if key in (pygame.K_p, pygame.K_ESCAPE):
                self._resume()
            elif up:
                self.menu_move(-1)
            elif down:
                self.menu_move(1)
            elif go:
                self._pause_activate(self.menu_idx)
        elif st == "win" and go:
            self._after_win()
        elif st in ("gameover", "end") and go:
            self.state = "title"
            self.menu_idx = 0
            self.sfx.music_state(False)
        elif st == "turncard" and go:
            self.card_t = 0.0

    def on_gamepad_action(self, action: str | None, jump_trigger: bool) -> None:
        if self.confirm_exit:
            if action == "confirm":
                self.exit_game()
            elif action == "pause":
                self.confirm_exit = False
            return
        if action == "fullscreen":
            self.toggle_fullscreen()
        elif action == "mute":
            self.sfx.toggle_mute()
            self.sfx.music_state(self.state == "play")
        elif action == "pause":
            if self.state == "play":
                self.state = "paused"
                self.menu_idx = 0
                self.sfx.music_state(False)
            elif self.state == "paused":
                self._resume()
        elif action == "confirm":
            if self.state == "title":
                self._title_activate(self.menu_idx)
            elif self.state == "paused":
                self._pause_activate(self.menu_idx)
            elif self.state == "win":
                self._after_win()
            elif self.state in ("gameover", "end"):
                self.state = "title"
                self.menu_idx = 0
                self.sfx.music_state(False)
            elif self.state == "turncard":
                self.card_t = 0.0
        if jump_trigger and self.state == "play":
            self.jump = True

    def _pick_variant(self, key: str, tx: int, ty: int, fallback: pygame.Surface) -> pygame.Surface:
        vars_list = self.art.custom_tile_variants.get(key)
        if vars_list:
            return vars_list[(tx + ty * 7) % len(vars_list)].convert_alpha()
        return (self.art.custom_sprites.get(key) or fallback).convert_alpha()

    def draw_tiles(self, s, ox, oy) -> None:
        a, tm = self.theme, self.tm
        vis_cols = max(28, (VIEW_W // TILE) + 4)
        vis_rows = max(18, (VIEW_H // TILE) + 4)
        for ty in range(max(0, oy // TILE), min(tm.h, oy // TILE + vis_rows)):
            row = tm.rows[ty]
            for tx in range(max(0, ox // TILE), min(tm.w, ox // TILE + vis_cols)):
                ch = row[tx]
                st_img = self.art.placed_sheet_tiles.get((tx, ty))
                if st_img is not None:
                    s.blit(pygame.transform.scale(st_img.convert_alpha(), (TILE, TILE)), (tx * TILE - ox, ty * TILE - oy))
                    continue

                img = None
                c_anim = self.art.custom_tile_anims.get(ch)
                if c_anim is not None:
                    img = c_anim[0][int(self.t * c_anim[1]) % len(c_anim[0])]
                elif ch == "W":
                    w_cfg = anim_conf()["tiles"]["water"]
                    wfr = self.art.water_full_frames
                    if tm.at(tx, ty - 1) == "W":
                        img = self.art.water_body
                    elif w_cfg["on"] and wfr:
                        img = wfr[int(self.t * w_cfg["fps"]) % len(wfr)]
                    else:
                        img = self.art.water_tile
                elif ch == "#":
                    if self.theme is not self.art.themes[0]:
                        img = pygame.transform.scale(a.ground.convert_alpha(), (TILE, TILE))
                    else:
                        img = pygame.transform.scale(self._pick_variant("dirt", tx, ty, a.ground), (TILE, TILE)).convert_alpha()
                elif ch == "=":
                    if self.theme is not self.art.themes[0]:
                        img = pygame.transform.scale(a.stair.convert_alpha(), (TILE, 10))
                    elif "plank" in self.art.custom_sprites or "plank" in self.art.custom_tile_variants:
                        img = pygame.transform.scale(self._pick_variant("plank", tx, ty, a.stair), (TILE, 10)).convert_alpha()
                    else:
                        img = pygame.transform.scale(a.stair.convert_alpha(), (TILE, 10))
                elif ch == "B":
                    img = pygame.transform.scale(a.brick.convert_alpha(), (TILE, TILE))
                elif ch in "?!$":
                    st_cfg = anim_conf()["tiles"]["star"]
                    sf_list = a.star_frames
                    img = sf_list[int(self.t * st_cfg["fps"]) % len(sf_list)] if (st_cfg["on"] and sf_list) else a.star
                elif ch in "SU":
                    img = pygame.transform.scale(a.stair.convert_alpha(), (TILE, TILE))
                elif ch == "T":
                    raw_pipe = a.pipe_bot if tx < tm.w and ty > 0 and tm.rows[ty - 1][tx] == "T" else a.pipe_top
                    img = pygame.transform.scale(raw_pipe.convert_alpha(), (TILE, TILE))
                if img:
                    off = 0
                    if (tx, ty) in self.bumps:
                        off = -int(6 * math.sin(self.bumps[(tx, ty)] / 0.15 * math.pi))
                    s.blit(img, (tx * TILE - ox, ty * TILE - oy + off))
                    if ch == "#" and self.theme is self.art.themes[0] and (ty == 0 or tm.rows[ty - 1][tx] != "#"):
                        if "grass" in self.art.custom_sprites or "grass" in self.art.custom_tile_variants:
                            g_src = self._pick_variant("grass", tx, ty, a.ground)
                            g_img = pygame.transform.scale(g_src, (TILE, 8)).convert_alpha()
                            s.blit(g_img, (tx * TILE - ox, ty * TILE - oy + off))

    def _pl_set(self) -> dict:
        if self.num_players == 2 and self.cur == 1 and self.art.pl_maria:
            return self.art.pl_maria
        return self.art.pl

    def _skull_frames(self) -> list:
        if self.num_players == 2 and self.cur == 1 and self.art.skull_maria:
            return self.art.skull_maria
        return self.art.skull

    def _pl_frames(self, key: tuple) -> list:
        src = self._pl_set()
        return src.get(key) or src.get(("n", 1)) or [pygame.Surface((24, 21), pygame.SRCALPHA)]

    def player_image(self):
        p = self.player
        cfg = anim_conf()["player"]
        side = 1 if p.facing > 0 else -1
        frames = self._pl_frames(("p" if self.punk else "n", side))
        n = len(frames)

        def fr(i: int):
            return frames[max(0, min(int(i), n - 1))]

        if not p.on_ground:
            return fr(cfg["jump"])
        if abs(p.vx) > 20 and n > 1:
            seq = cfg["run_right"] if side > 0 else cfg["run_left"]
            return fr(seq[int(self.anim * cfg["fps"]) % len(seq)])
        return fr(cfg["idle"])

    def _enemy_image(self, kind: str, direction: int, anim_t: float):
        entry = self.art.en.get(kind) or self.art.en.get("E")
        if not entry:
            return pygame.Surface((24, 21), pygame.SRCALPHA)
        frames = entry["L" if direction < 0 else "R"] or entry["R" if direction < 0 else "L"]
        if not frames:
            return pygame.Surface((24, 21), pygame.SRCALPHA)
        return frames[int(anim_t * anim_conf()["enemy_fps"]) % len(frames)]

    def _shot_image(self, sh: "Shot") -> pygame.Surface:
        custom = self.art.custom_sprites.get("shot")
        if custom is not None:
            img = pygame.transform.scale(custom, (12, 12)).convert_alpha()
            return pygame.transform.flip(img, sh.d < 0, False)
        cache = getattr(self, "_shot_cache", None)
        if cache is None:
            cache = []
            for i in range(4):
                sf = pygame.Surface((14, 14), pygame.SRCALPHA)
                pygame.draw.circle(sf, (150, 30, 0, 255), (7, 7), 6)
                pygame.draw.circle(sf, (255, 130, 0, 255), (7, 7), 5)
                pygame.draw.circle(sf, (255, 220, 60, 255), (7, 7), 3)
                ang = i * math.pi / 2
                hx, hy = 7 + int(round(math.cos(ang) * 3)), 7 + int(round(math.sin(ang) * 3))
                pygame.draw.circle(sf, (255, 255, 255, 255), (hx, hy), 1)
                pygame.draw.circle(sf, (255, 255, 255, 255), (14 - hx, 14 - hy), 1)
                cache.append(sf)
            self._shot_cache = cache
        return cache[int(sh.t * 16) % len(cache)]

    def draw_world(self, s) -> None:
        a = self.art
        s.fill((12, 16, 32))
        for sx, sy, f in self.stars:
            pygame.draw.rect(s, (90, 90, 130), (int((sx - self.cam_x * f) % VIEW_W), int(sy % VIEW_H), 2, 2))
        sh = (random.randint(-3, 3), random.randint(-3, 3)) if self.shake > 0 else (0, 0)
        ox, oy = round(self.cam_x) + sh[0], round(self.cam_y) + sh[1]
        for x, y, i in self.decor:
            img = fit_box(self.theme.bushes[i], 24, 21, anchor_bottom=True, kind="tile")
            s.blit(img, (x * TILE - ox + (TILE - img.get_width()) // 2, (y + 1) * TILE - oy - img.get_height()))
        if self.tm.goal:
            gx, gy = self.tm.goal
            cv = self.theme.cave
            s.blit(cv, (gx * TILE + TILE // 2 - cv.get_width() // 2 - self.theme.cave_dx - ox, (gy + 1) * TILE - oy - cv.get_height()))
        self.draw_tiles(s, ox, oy)
        if isinstance(self.theme.water, pygame.Surface):
            w_cfg = anim_conf()["tiles"]["water"]
            full = getattr(self.theme, "water_full", None)
            wf = self.theme.water_frames
            if full:
                w = full[int(self.t * w_cfg["fps"]) % len(full)] if w_cfg["on"] else self.art.water_tile
                w_y = (self.tm.h - 1) * TILE - oy
            else:
                w = wf[int(self.t * w_cfg["fps"]) % len(wf)] if (w_cfg["on"] and wf) else pygame.transform.scale(self.theme.water.convert_alpha(), (TILE, 14))
                w_y = (self.tm.h - 1) * TILE + 6 - oy
            for tx in range(max(0, ox // TILE), min(self.tm.w, ox // TILE + max(28, (VIEW_W // TILE) + 4))):
                if self.tm.rows[-1][tx] not in eng.SOLID_CHARS:
                    s.blit(w, (tx * TILE - ox, w_y))
        for pl in self.platforms:
            r = pl.rect.move(-ox, -oy)
            for i in range(3):
                s.blit(pygame.transform.scale(self.theme.brick.convert_alpha(), (TILE, r.h)), (r.x + i * TILE, r.y))
        acfg = anim_conf()
        gem_cfg = acfg["tiles"]["gem"]
        for c in self.coins:
            bob = int(round(math.sin(self.t * 4 + c.x * 0.1) * 2))
            if gem_cfg["on"] and a.gem_frames:
                gem_s = a.gem_frames[int(self.t * gem_cfg["fps"] + c.x * 0.05) % len(a.gem_frames)]
            else:
                gem_s = a.gem
            s.blit(gem_s, gem_s.get_rect(center=(c.centerx - ox, c.centery - oy + bob)))
        for pk in self.pickups:
            frames = a.items[pk.kind]
            img = fit_box(frames[int(pk.t * 8) % len(frames)], 24, 21, anchor_bottom=True, kind="generic")
            bob_y = int(round(math.sin(pk.t * 5) * 2))
            s.blit(img, img.get_rect(center=(pk.x + 12 - ox, pk.y + 10 - oy + bob_y)))
        for cx, by, _, img in self.corpses:
            c_img = fit_box(img, 24, 21, anchor_bottom=True, kind="enemy")
            s.blit(c_img, (int(round(cx - c_img.get_width() / 2 - ox)), int(round(by - c_img.get_height() - oy))))
        for e in self.enemies:
            img = self._enemy_image(e.kind, e.dir, e.anim)
            s.blit(img, (int(round(e.x + e.w / 2 - img.get_width() / 2 - ox)), int(round(e.y + e.h - img.get_height() - oy))))
        for sh in self.shots:
            img = self._shot_image(sh)
            s.blit(img, img.get_rect(center=(int(round(sh.x - ox)), int(round(sh.y - oy)))))
        for px_, py_, pt_ in self.puffs:
            rr = int(3 + pt_ / 0.24 * 9)
            cxy = (int(round(px_ - ox)), int(round(py_ - oy)))
            pygame.draw.circle(s, (255, 150, 30), cxy, rr, 2)
            pygame.draw.circle(s, (255, 255, 200), cxy, max(1, rr // 2), 1)
        p = self.player
        if self.state == "dying":
            sk = self._skull_frames()
            img = sk[int(self.t * 8) % len(sk)]
            rise = int(round((1.3 - self.die_t) * 50))
            s.blit(img, (int(round(p.x + p.w / 2 - img.get_width() / 2 - ox)), int(round(p.y + p.h - img.get_height() - oy - rise))))
        elif not (p.invuln > 0 and int(p.invuln * 14) % 2 == 0):
            img = self.player_image()
            s.blit(img, (int(round(p.x + p.w / 2 - img.get_width() / 2 - ox)), int(round(p.y + p.h - img.get_height() - oy))))
        for x, y, life, img in self.effects:
            s.blit(img.convert_alpha(), (int(round(x - ox)), int(round(y - oy))))
        for x, y, _, _, life, col in self.particles:
            z = max(2, int(life * 5))
            pygame.draw.rect(s, col, (int(round(x - ox - z // 2)), int(round(y - oy - z // 2)), z, z))

    def draw_hud(self, s) -> None:
        bar = pygame.Surface((W, 34), pygame.SRCALPHA)
        bar.fill((50, 10, 14, 215))
        s.blit(bar, (0, 0))
        pygame.draw.line(s, GOLD, (0, 34), (W, 34), 2)
        text(s, f"SCORE {self.score:06d}", (12, 8), 24, GOLD)
        img = fit_box(self.art.gem, 24, 21, anchor_bottom=False, kind="tile")
        s.blit(img, (235, 6))
        text(s, f"x{self.gems:03d}", (264, 8), 24, (255, 255, 255))
        text(s, f"TIME {int(self.time_left):03d}", (360, 8), 24, (255, 160, 160) if self.time_left < 30 else GOLD)
        if self.num_players == 2:
            nm = self.pdata[self.cur]["name"]
            text(s, f"{nm} x{self.lives}", (500, 8), 24, (255, 170, 230) if self.cur == 0 else (140, 240, 255))
            oth = self.pdata[1 - self.cur]
            text(s, f"{oth['name']} {oth['score']:06d} x{oth['lives']}", (640, 44), 16, (200, 220, 255))
        else:
            text(s, f"LIVES {self.lives}", (500, 8), 24, GOLD)
        text(s, self.level_name + ("   PUNK! (X)" if self.punk else ""), (640, 8), 24, (255, 140, 220) if self.punk else (200, 220, 255))
        if self.boost > 0:
            text(s, f"BLITZ {self.boost:3.1f}", (12, 44), 24, (160, 240, 255))
        if self.jump_mult > 1:
            text(s, "SUPER JUMP", (800, 8), 24, (160, 255, 160))
        if self.banner > 0 and self.state == "play":
            text(s, "SUPER JUMP!", (W // 2, 120), 42, (160, 255, 160), center=True, off=3)
        if self.intro > 0 and self.state == "play":
            text(s, f"LEVEL {self.idx + 1}", (W // 2, 170), 44, GOLD, center=True, shadow=RED, off=3)
            text(s, str(self.level_name), (W // 2, 214), 26, (255, 255, 255), center=True)
        if self.live_msg > 0:
            text(s, "LEVEL LIVE AKTUALISIERT", (W // 2, H - 36), 20, (160, 255, 160), center=True, off=2)

    def draw_menu(self, s, title, items, idx) -> None:
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 145))
        s.blit(dim, (0, 0))
        text(s, title, (W // 2, H // 2 - 110), 40, GOLD, center=True, off=2)
        for i, it in enumerate(items):
            sel = i == idx
            text(s, ("> " if sel else "  ") + it, (W // 2, H // 2 - 50 + i * 38), 26, GOLD if sel else (255, 255, 255), center=True)
        text(s, "PFEILE / ENTER   |   ESC weiter   |   Q beenden", (W // 2, H // 2 + 130), 16, (200, 210, 235), center=True, off=1)

    def overlay(self, s, title, lines) -> None:
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 145))
        s.blit(dim, (0, 0))
        t_size = fit_font_size(title, W - 120, start_size=36, min_size=18)
        text(s, title, (W // 2, H // 2 - 90), t_size, GOLD, center=True, off=2)
        for i, ln in enumerate(lines):
            text(s, ln, (W // 2, H // 2 - 15 + i * 32), 20, (255, 255, 255), center=True)

    def draw_title(self, s) -> None:
        if self.art.title_bg:
            s.blit(self.art.title_bg, (0, 0))
        else:
            s.fill((0, 0, 0))
        for sx, sy, f in self.stars:
            pygame.draw.rect(s, (90, 90, 130), (int((sx - self.t * 30 * f * 3) % W), int(sy), 2, 2))
        a = self.art
        ground_y = 420
        ground_tile = pygame.transform.scale(make_transparent_sprite(a.themes[0].ground, kind="tile"), (TILE * 2, TILE * 2)).convert_alpha()
        for x in range(0, W, TILE * 2):
            s.blit(ground_tile, (x, ground_y))
        for i, (kind, x) in enumerate((("E", 170), ("e", 270), ("m", 690), ("c", 790))):
            img = self._enemy_image(kind, -1, self.t + i * 0.2)
            scaled_e = pygame.transform.scale(img, (img.get_width() * 2, img.get_height() * 2)).convert_alpha()
            s.blit(scaled_e, (x, ground_y - scaled_e.get_height()))
        giana = a.pl.get(("n", 1)) or [pygame.Surface((24, 21), pygame.SRCALPHA)]
        run_seq = anim_conf()["player"]["run_right"]
        big = giana[min(len(giana) - 1, run_seq[int(self.t * 10) % len(run_seq)])] if len(giana) > 1 else giana[0]
        scaled_p = pygame.transform.scale(big, (big.get_width() * 2, big.get_height() * 2)).convert_alpha()
        s.blit(scaled_p, (W // 2 - scaled_p.get_width() // 2, ground_y - scaled_p.get_height()))
        title_heading = MAKER_PROJECT.get("screens", {}).get("title_text") or "GIANA SISTERS"
        heading_size = fit_font_size(title_heading, W - 140, start_size=36, min_size=18)
        text(s, title_heading, (W // 2, 112), heading_size, GOLD, center=True, shadow=RED, off=2)
        text(s, "coded by don24crk", (W // 2, 148), 15, (220, 225, 255), center=True, shadow=(20, 15, 35), off=1)
        pad_txt = "  |  PAD READY" if self.gamepad.joysticks else ""
        for i, it in enumerate(TITLE_MENU):
            sel = i == self.menu_idx
            mark = ">" if (sel and int(self.t * 3) % 2 == 0) else (" " if sel else " ")
            text(s, f"{mark} {it}", (W // 2, 205 + i * 38), 26, GOLD if sel else (255, 255, 255), center=True, off=2)
        text(s, "2 SPIELER: GIANA und MARIA wechseln sich nach jedem Verlust ab", (W // 2, 372), 15, (200, 220, 255), center=True, off=1)
        text(s, f"PFEILE + ENTER / PAD  |  1 / 2 DIREKT  |  ESC BEENDEN  |  F11 FULLSCREEN{pad_txt}", (W // 2, 488), 16, (255, 255, 255), center=True, off=2)
        auth_surf = font(14).render(AUTHOR, True, (200, 200, 230)).convert_alpha()
        s.blit(auth_surf, auth_surf.get_rect(bottomright=(W - 12, H - 8)))

    def _present_scene(self, scene_surf: pygame.Surface) -> None:
        self.screen = pygame.display.get_surface()
        if self.screen is None:
            return
        sw, sh = self.screen.get_size()
        if (sw, sh) == (W, H):
            self.screen.blit(scene_surf, (0, 0))
            return
        self.screen.fill((0, 0, 0))
        scale = min(sw / W, sh / H)
        tw = max(1, int(round(W * scale)))
        th = max(1, int(round(H * scale)))
        dx = (sw - tw) // 2
        dy = (sh - th) // 2
        scaled_scene = pygame.transform.smoothscale(scene_surf, (tw, th))
        self.screen.blit(scaled_scene, (dx, dy))

    def draw(self) -> None:
        s = self.scene_buf
        if self.state == "title":
            self.draw_title(s)
        else:
            self.draw_world(self.view)
            pygame.transform.scale(self.view, (W, H), self.view_scaled)
            s.blit(self.view_scaled, (0, 0))
            self.draw_hud(s)
            if self.state == "paused":
                self.draw_menu(s, "PAUSE", PAUSE_MENU, self.menu_idx)
            elif self.state == "turncard":
                d_ = self.pdata[self.cur]
                self.overlay(s, f"SPIELER {self.cur + 1}: {d_['name']}", [f"LEVEL {self.idx + 1}  -  {self.level_name}", f"{self.lives} LEBEN", "ENTER - weiter"])
            elif self.state == "win":
                self.overlay(s, "STAGE CLEAR!", [f"Score {self.score}   Diamanten {self.gems}", "ENTER / PAD A - weiter"])
            elif self.state == "gameover":
                if self.art.gameover_bg:
                    s.blit(self.art.gameover_bg, (0, 0))
                sk_f = self._skull_frames()
                skull = sk_f[int(self.t * 6) % len(sk_f)]
                scaled_sk = pygame.transform.scale(skull, (skull.get_width() * 2, skull.get_height() * 2)).convert_alpha()
                go_heading = MAKER_PROJECT.get("screens", {}).get("gameover_text") or "GAME OVER"
                self.overlay(s, go_heading, self._score_lines() + ["ENTER / PAD A - Titelbildschirm"])
                s.blit(scaled_sk, (W // 2 - scaled_sk.get_width() // 2, 70))
            elif self.state == "end":
                self.overlay(s, "GESCHAFFT!", ["Endstand:"] + self._score_lines() + ["ENTER / PAD A - Titelbildschirm"])
                cheer = self.art.cheer
                scaled_ch = pygame.transform.scale(cheer, (cheer.get_width() * 2, cheer.get_height() * 2)).convert_alpha()
                s.blit(scaled_ch, (W // 2 - scaled_ch.get_width() // 2, 70))

        if self.confirm_exit:
            self.overlay(s, "SPIEL BEENDEN?", ["J / ENTER / PAD A - Ja", "N / ESC - Nein"])
        if self.show_options_overlay:
            opts = (MAKER_PROJECT.get("screens") or {}).get("options") or {}
            ctrl = opts.get("controls") or {}
            lines = [
                f"Audio: {'MUTE' if self.sfx.muted else f'{int(self.sfx.volume * 100)}%'} (Taste M)",
                f"Links: {ctrl.get('left', 'A / Links')}",
                f"Rechts: {ctrl.get('right', 'D / Rechts')}",
                f"Sprung: {ctrl.get('jump', 'Space / W / Hoch')}",
                "O - Optionen schließen",
            ]
            self.overlay(s, opts.get("title") or "OPTIONEN", lines)

        self._present_scene(s)
        pygame.display.flip()

    def run(self) -> None:
        acc = 0.0
        while True:
            acc += min(self.clock.tick(60) / 1000.0, 0.25)
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    pygame.quit()
                    sys.exit(0)
                if ev.type == pygame.JOYBUTTONDOWN and ev.button in (2, 3) and self.state == "play":
                    self.shoot_req = True
                if ev.type == pygame.JOYHATMOTION and ev.value[1] != 0 and self.state in ("title", "paused"):
                    self.menu_move(-ev.value[1])
                if ev.type == pygame.KEYDOWN:
                    self.on_key(ev.key)
                elif ev.type in (
                    pygame.JOYDEVICEADDED,
                    pygame.JOYDEVICEREMOVED,
                    pygame.JOYBUTTONDOWN,
                    pygame.JOYHATMOTION,
                ):
                    act, j_trig = self.gamepad.handle_event(ev)
                    self.on_gamepad_action(act, j_trig)
            while acc >= eng.DT:
                self.update(eng.DT, pygame.key.get_pressed())
                acc -= eng.DT
            self.draw()


def show_missing(screen, missing: list[str]) -> None:
    if screen is None:
        screen = _set_display_safe((W, H), pygame.SCALED | pygame.RESIZABLE)
    clock = pygame.time.Clock()
    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE):
                pygame.quit()
                sys.exit(0)
        screen.fill((30, 8, 12))
        text(screen, "Sprite-Sheets fehlen", (W // 2, 68), 32, GOLD, center=True)
        text(screen, "coded by don24crk", (W // 2, 102), 16, (210, 215, 245), center=True, shadow=None)
        lines = ["Lege deine Giana-Sheets (PNG) in den Ordner  giana_assets/  neben das Programm.",
                 "Benötigt werden Dateien, die auf diese Namen enden:", ""]
        lines += [f"   *{m}" for m in missing]
        lines += ["", "Ordner: " + str(eng.EXE_DIR / "giana_assets"), "", "ESC = Beenden"]
        for i, ln in enumerate(lines):
            text(screen, ln, (60, 148 + i * 28), 18, (255, 255, 255), shadow=None)
        pygame.display.flip()
        clock.tick(30)


def _parse_giana_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--play", "--test", dest="play_mode", action="store_true")   # Testmodus (Titelscreen bleibt!)
    parser.add_argument("--skip-title", dest="skip_title", action="store_true")
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--level", type=str, default=None)
    args, _ = parser.parse_known_args(argv)
    return args


def main(argv: list[str] | None = None) -> None:
    global LEVELS
    args = _parse_giana_args(argv)
    if args.level:
        updated = _load_maker_project(args.level)
        if updated:
            MAKER_PROJECT.clear()
            MAKER_PROJECT.update(updated)
            LEVELS = _build_levels()

    pygame.init()
    try:
        pygame.mixer.pre_init(eng.SAMPLE_RATE, -16, 1, 512)
        pygame.mixer.init(eng.SAMPLE_RATE, -16, 1, 512)
    except pygame.error:
        pass
    try:
        pygame.joystick.init()
    except pygame.error:
        pass
    if not pygame.font.get_init():
        pygame.font.init()

    opts = (MAKER_PROJECT.get("screens") or {}).get("options") or {}
    res_str = str(opts.get("resolution") or "960x540")
    try:
        rw_s, rh_s = res_str.lower().split("x", 1)
        win_w, win_h = max(640, int(rw_s)), max(360, int(rh_s))
    except Exception:
        win_w, win_h = W, H

    want_fs = bool(args.fullscreen or opts.get("fullscreen", False))
    flags = pygame.SCALED | pygame.RESIZABLE | (pygame.FULLSCREEN if want_fs else 0)
    _apply_giana_icon()
    _set_display_safe((win_w, win_h), flags)
    _apply_giana_icon()
    pygame.display.set_caption(f"{TITLE} - coded by don24crk")
    art = Art()
    if not art.ok:
        show_missing(pygame.display.get_surface(), art.missing)
        return
    Giana(art, start_in_play=bool(args.skip_title)).run()


if __name__ == "__main__":
    main()
'''


class SheetCoordsDialog(tk.Toplevel):
    def __init__(self, parent, project_data: dict, on_save):
        super().__init__(parent)
        apply_maker_icon(self, getattr(parent, "assets_dir", None))
        self.title("Sprite-Sheet-Koordinaten (Player.png & Enemies.png)")
        self.geometry("620x480")
        self.grab_set()
        self.on_save = on_save

        p_coords = project_data.get("player_sheet_coords") or PLAYER_SHEET_COORDS
        e_coords = project_data.get("enemy_sheet_coords") or ENEMY_SHEET_COORDS

        tk.Label(
            self,
            text="Player.png / giana_sisters.png Koordinaten (JSON-Liste von [x, y, w, h]):",
            font=("Arial", 9, "bold"),
        ).pack(anchor="w", padx=10, pady=(8, 2))
        self.player_text = tk.Text(self, height=8, width=72, font=("Consolas", 9))
        self.player_text.pack(fill=tk.X, padx=10)
        self.player_text.insert("1.0", json.dumps(p_coords, indent=2))

        tk.Label(
            self,
            text="Enemies.png Koordinaten (JSON-Objekt pro Gegner-Typ E, e, c, m, F):",
            font=("Arial", 9, "bold"),
        ).pack(anchor="w", padx=10, pady=(8, 2))
        self.enemy_text = tk.Text(self, height=11, width=72, font=("Consolas", 9))
        self.enemy_text.pack(fill=tk.X, padx=10)
        self.enemy_text.insert("1.0", json.dumps(e_coords, indent=2))

        btn_row = tk.Frame(self)
        btn_row.pack(pady=10)
        tk.Button(btn_row, text="Standardwerte", command=self.reset_defaults).pack(side=tk.LEFT, padx=6)
        tk.Button(btn_row, text="Übernehmen", bg="#4CAF50", fg="white", command=self.apply_coords).pack(
            side=tk.LEFT, padx=6
        )
        tk.Button(btn_row, text="Abbrechen", command=self.destroy).pack(side=tk.LEFT, padx=6)

    def reset_defaults(self):
        self.player_text.delete("1.0", tk.END)
        self.player_text.insert("1.0", json.dumps(PLAYER_SHEET_COORDS, indent=2))
        self.enemy_text.delete("1.0", tk.END)
        self.enemy_text.insert("1.0", json.dumps(ENEMY_SHEET_COORDS, indent=2))

    def apply_coords(self):
        try:
            p_parsed = json.loads(self.player_text.get("1.0", tk.END))
            e_parsed = json.loads(self.enemy_text.get("1.0", tk.END))
            if not isinstance(p_parsed, dict) or not isinstance(e_parsed, dict):
                raise ValueError("Beide Bereiche müssen JSON-Objekte sein.")
            for k, rects in p_parsed.items():
                if not isinstance(rects, list):
                    raise ValueError(f"Player-Gruppe '{k}' muss eine Liste sein.")
                for r in rects:
                    if not isinstance(r, list) or len(r) < 4 or not all(isinstance(v, (int, float)) for v in r[:4]):
                        raise ValueError(f"Ungültiges Rechteck in Player-Gruppe '{k}'.")
            for kind, cfg in e_parsed.items():
                if not isinstance(cfg, dict):
                    raise ValueError(f"Enemy-Eintrag '{kind}' muss ein Objekt sein.")
        except Exception as exc:
            messagebox.showerror("Ungültiges JSON", f"Koordinaten konnten nicht gelesen werden:\n{exc}")
            return
        self.on_save(p_parsed, e_parsed)
        self.destroy()


class SpriteEditorWindow(tk.Toplevel):
    def __init__(self, parent, title, save_path, callback):
        super().__init__(parent)
        apply_maker_icon(self, getattr(parent, "assets_dir", None))
        self.title(title)
        self.save_path = save_path
        self.callback = callback
        self.grid_w = MAX_SPRITE_W
        self.grid_h = MAX_SPRITE_H
        self.pixel_scale = 20
        self.current_color = "#e84646"
        self.pixels = [[None for _ in range(self.grid_w)] for _ in range(self.grid_h)]

        self.canvas = tk.Canvas(
            self, width=self.grid_w * self.pixel_scale, height=self.grid_h * self.pixel_scale, bg="white",
        )
        self.canvas.pack(padx=10, pady=10)
        self.canvas.bind("<Button-1>", self.paint)
        self.canvas.bind("<B1-Motion>", self.paint)
        self.canvas.bind("<Button-3>", self.erase)
        self.canvas.bind("<B3-Motion>", self.erase)

        btn_frame = tk.Frame(self)
        btn_frame.pack(pady=5)

        tk.Button(btn_frame, text="Farbe wählen", command=self.choose_color).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Bild importieren", command=self.import_image).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Leeren", command=self.clear_grid).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Speichern & Übernehmen", bg="#4CAF50", fg="white", command=self.save_sprite).pack(
            side=tk.LEFT, padx=5
        )

        self._load_existing_if_present()
        self.draw_grid()

    def _load_existing_if_present(self):
        if not self.save_path or not os.path.isfile(self.save_path):
            return
        try:
            kind = "enemy" if "enemy" in os.path.basename(self.save_path).lower() else "player"
            surf = fit_sprite_to_box(
                load_pygame_image_alpha(self.save_path), self.grid_w, self.grid_h, anchor_bottom=True, kind=kind
            )
            surf.lock()
            try:
                for y in range(self.grid_h):
                    for x in range(self.grid_w):
                        px = surf.get_at((x, y))
                        if px.a >= 64:
                            self.pixels[y][x] = f"#{px.r:02x}{px.g:02x}{px.b:02x}"
            finally:
                surf.unlock()
        except Exception:
            pass

    def _draw_cell(self, x: int, y: int):
        tag = f"cell_{x}_{y}"
        self.canvas.delete(tag)
        x1, y1 = x * self.pixel_scale, y * self.pixel_scale
        x2, y2 = x1 + self.pixel_scale, y1 + self.pixel_scale
        color = self.pixels[y][x] if self.pixels[y][x] else "#f0f0f0"
        self.canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="#cccccc", tags=tag)

    def draw_grid(self):
        self.canvas.delete("all")
        for y in range(self.grid_h):
            for x in range(self.grid_w):
                self._draw_cell(x, y)

    def paint(self, event):
        x, y = event.x // self.pixel_scale, event.y // self.pixel_scale
        if 0 <= x < self.grid_w and 0 <= y < self.grid_h and self.pixels[y][x] != self.current_color:
            self.pixels[y][x] = self.current_color
            self._draw_cell(x, y)

    def erase(self, event):
        x, y = event.x // self.pixel_scale, event.y // self.pixel_scale
        if 0 <= x < self.grid_w and 0 <= y < self.grid_h and self.pixels[y][x] is not None:
            self.pixels[y][x] = None
            self._draw_cell(x, y)

    def choose_color(self):
        color = colorchooser.askcolor(color=self.current_color)[1]
        if color:
            self.current_color = color

    def clear_grid(self):
        self.pixels = [[None for _ in range(self.grid_w)] for _ in range(self.grid_h)]
        self.draw_grid()

    def import_image(self):
        if not self.save_path:
            return
        path = filedialog.askopenfilename(title="Sprite-Bild importieren", filetypes=IMAGE_FILETYPES)
        if path:
            try:
                kind = "enemy" if "enemy" in os.path.basename(self.save_path).lower() else "player"
                raw = fix_sprite_transparency(load_pygame_image_alpha(path), kind=kind)
                target_sz = ENEMY_SPRITE_SIZE if kind == "enemy" else PLAYER_SPRITE_SIZE
                processed = process_sprite_or_tile_surface(
                    raw, target_sz, trim=True, semi_transparent=False, keep_aspect=True, kind=kind
                )
                base = os.path.splitext(self.save_path)[0]
                target = base + ".png"
                safe_mkdir(_Path(target).parent, get_writable_app_dir())
                pygame.image.save(processed, target)
                self.callback(target)
                self.destroy()
            except Exception as exc:
                messagebox.showerror("Importfehler", f"Sprite konnte nicht importiert werden:\n{exc}")

    def save_sprite(self):
        if not self.save_path:
            return
        surf = pygame.Surface((self.grid_w, self.grid_h), pygame.SRCALPHA)
        surf.lock()
        try:
            for y in range(self.grid_h):
                for x in range(self.grid_w):
                    hex_col = self.pixels[y][x]
                    if hex_col:
                        r = int(hex_col[1:3], 16)
                        g = int(hex_col[3:5], 16)
                        b = int(hex_col[5:7], 16)
                        surf.set_at((x, y), (r, g, b, 255))
        finally:
            surf.unlock()
        try:
            kind = "enemy" if "enemy" in os.path.basename(self.save_path).lower() else "player"
            target_sz = ENEMY_SPRITE_SIZE if kind == "enemy" else PLAYER_SPRITE_SIZE
            processed = process_sprite_or_tile_surface(
                surf, target_sz, trim=True, semi_transparent=False, keep_aspect=True, kind=kind
            )
            safe_mkdir(_Path(self.save_path).parent, get_writable_app_dir())
            pygame.image.save(processed, self.save_path)
            self.callback(self.save_path)
            self.destroy()
        except Exception as exc:
            messagebox.showerror("Speicherfehler", f"Sprite konnte nicht gespeichert werden:\n{exc}")


class NewProjectDialog(tk.Toplevel):
    def __init__(self, parent, on_confirm):
        super().__init__(parent)
        apply_maker_icon(self, getattr(parent, "assets_dir", None))
        self.title("Neues Spiel erstellen")
        self.geometry("380x220")
        self.resizable(False, False)
        self.grab_set()
        self.on_confirm = on_confirm

        tk.Label(self, text="Spieltitel:", font=("Arial", 10, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
        self.title_var = tk.StringVar(value="Giana Sisters - don24crks jump n run engine - Edition")
        tk.Entry(self, textvariable=self.title_var, width=42).pack(padx=16)

        tk.Label(self, text="Spiel von (Author):", font=("Arial", 10, "bold")).pack(anchor="w", padx=16, pady=(10, 2))
        self.author_var = tk.StringVar(value="don24crk")
        tk.Entry(self, textvariable=self.author_var, width=42).pack(padx=16)

        btn_frame = tk.Frame(self)
        btn_frame.pack(pady=18)

        tk.Button(btn_frame, text="Erstellen", bg="#4CAF50", fg="white", width=12, command=self.confirm).pack(
            side=tk.LEFT, padx=8
        )
        tk.Button(btn_frame, text="Abbrechen", width=12, command=self.destroy).pack(side=tk.LEFT, padx=8)

    def confirm(self):
        title = self.title_var.get().strip() or "Giana Sisters - don24crks jump n run engine - Edition"
        author = self.author_var.get().strip() or "don24crk"
        self.on_confirm(title, author)
        self.destroy()


class JumpNRunMaker:
    SYMBOL_LABELS = [
        ("#", "Block (solide)"),
        ("=", "Plattform (durchspringbar)"),
        ("o", "Diamant / Münze"),
        ("P", "Spieler-Start"),
        ("E", "Gegner"),
        ("G", "Ziel-Flagge / Höhle"),
        ("M", "Horiz. Plattform"),
        ("V", "Vert. Plattform"),
        ("W", "Wasser (tödlich)"),
    ]

    TILE_SPRITE_SPECS = {
        "dirt": ("Dirt (#)", DIRT_TILE_SIZE, False),
        "grass": ("Grass (Oberkante #)", GRASS_TILE_SIZE, True),
        "plank": ("Plank (=)", PLANK_TILE_SIZE, True),
        "coin": ("Diamant / Münze (o)", COIN_SPRITE_SIZE, True),
    }

    STAGE_ELEMENT_KEYS = [
        ("ground", "Boden (#)"),
        ("brick", "Ziegel (B)"),
        ("star", "Frage/Stern (?/!/$)"),
        ("stair", "Stufe / Block (S/U)"),
        ("pipe_top", "Rohr oben (T)"),
        ("pipe_bot", "Rohr unten (T)"),
        ("cave", "Höhle / Ziel (G)"),
        ("bush_0", "Busch 1 (b)"),
        ("bush_1", "Busch 2 (b)"),
        ("water", "Wasser"),
    ]

    def __init__(self, root, start_fullscreen: bool = False):
        init_pygame_first(with_mixer=True)
        self.root = root
        self.project_file = None
        self.maker_fullscreen = bool(start_fullscreen)

        self.app_root = get_writable_app_dir()
        self.assets_dir = ensure_giana_assets_dirs(self.app_root)
        self.std_assets_dir = self.assets_dir
        self.levels_dir = ensure_levels_dir(self.app_root)
        self.cache_dir = str(safe_mkdir(_Path(self.app_root) / "_maker_cache", self.app_root))

        self.engine_core = None
        self.giana_engine = None
        self.core_engine_path, self.engine_path = self._bootstrap_giana_engine_on_startup()

        apply_maker_icon(self.root, self.assets_dir)
        self.root.title(APP_TITLE)
        self.root.geometry("1280x800")
        if self.maker_fullscreen:
            self.root.attributes("-fullscreen", True)

        self.test_process = None
        self._test_log_handle = None
        self.test_runner: BuildCanvasRunner | None = None
        self._test_active = False
        self.test_build_dir = str(safe_mkdir(_Path(self.app_root) / "_temp_giana_test_build", self.app_root))
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.undo_stack = []
        self.redo_stack = []
        self._last_drag_cell: tuple[int, int] | None = None
        self.connected_gamepads: list[str] = []

        self.current_tool = tk.StringVar(value="SYM_#")
        self.selected_symbol = "#"
        self.selected_tile_id = 0
        self.selected_stage_sheet = tk.StringVar(value="stage_01.png")
        self.selected_stage_element = "ground"
        self.selected_sheet_frame_id = 0
        self.sheet_fw_var = tk.StringVar(value=str(MAX_SPRITE_W))
        self.sheet_fh_var = tk.StringVar(value=str(MAX_SPRITE_H))
        self.stage_themes_photos: dict[str, dict[str, tk.PhotoImage]] = {}
        self.stage_sheet_tile_photos: dict[str, list[tk.PhotoImage]] = {}
        self.tilesheet_tk_images = []
        self.spritesheet_tk_images = []
        self.spritesheet_tile_tk_images = []
        self.spritesheet_preview_tk_images = []
        self.spritesheet_frame_paths: list[str] = []
        self.canvas_sprite_cache: dict[str, tk.PhotoImage] = {}

        self.init_new_project_data(
            title="Giana Sisters - don24crks jump n run engine - Edition",
            author="don24crk",
        )
        self.build_menu()
        self.build_ui()
        self.bind_shortcuts()
        self._auto_load_giana_assets_on_startup()
        self._build_all_stage_canvas_assets()
        self.refresh_stage_ui()
        self.refresh_available_spritesheets()
        self.refresh_usb_gamepads(show_dialog=False)
        self.update_status_label()
        self.redraw_level()
        self._poll_test_process()
        self._poll_gamepad_status()
        self.root.after(300, lambda: apply_maker_icon(self.root, self.assets_dir))

    def refresh_usb_gamepads(self, show_dialog: bool = False):
        names: list[str] = []
        try:
            init_pygame_first(with_mixer=False)
            if not pygame.joystick.get_init():
                pygame.joystick.init()
            count = pygame.joystick.get_count()
            for idx in range(count):
                js = pygame.joystick.Joystick(idx)
                if not js.get_init():
                    js.init()
                names.append(js.get_name() or f"USB Gamepad #{idx + 1}")
        except pygame.error:
            names = []
        changed = names != self.connected_gamepads
        self.connected_gamepads = names
        if changed and hasattr(self, "status_label"):
            self.update_status_label()
        if show_dialog:
            if names:
                messagebox.showinfo("USB Gamepad erkannt", "Verbunden:\n- " + "\n- ".join(names))
            else:
                messagebox.showinfo("USB Gamepad", "Kein USB-Gamepad erkannt.")

    def _poll_gamepad_status(self):
        self.refresh_usb_gamepads(show_dialog=False)
        if self.root.winfo_exists():
            self.root.after(2000, self._poll_gamepad_status)

    def _load_module_from_file(self, module_name: str, file_path: str):
        if not file_path or not os.path.isfile(file_path):
            return None
        spec = importlib.util.spec_from_file_location(module_name, file_path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = mod
        spec.loader.exec_module(mod)
        return mod

    def _bootstrap_giana_engine_on_startup(self) -> tuple[str, str]:
        app_root = str(self.app_root)
        script_dir = os.path.dirname(os.path.abspath(__file__))

        core_code = self._load_external_engine_source(ENGINE_CORE_FILENAME, ENGINE_CORE_SOURCE)
        giana_code = self._load_external_engine_source(
            GIANA_ENGINE_FILENAME,
            self._load_external_engine_source("don24crks_giana_2.py", GIANA_EDITION_SOURCE),
        )

        core_path = os.path.join(app_root, ENGINE_CORE_FILENAME)
        giana_path = os.path.join(app_root, GIANA_ENGINE_FILENAME)

        for target_dir in {app_root, script_dir}:
            if _is_protected_system_dir(_Path(target_dir)):
                continue
            try:
                safe_mkdir(_Path(target_dir), self.app_root)
                ensure_giana_assets_dirs(target_dir)
                with open(os.path.join(target_dir, ENGINE_CORE_FILENAME), "w", encoding="utf-8") as f:
                    f.write(core_code)
                with open(os.path.join(target_dir, GIANA_ENGINE_FILENAME), "w", encoding="utf-8") as f:
                    f.write(giana_code)
            except OSError:
                pass

        if app_root not in sys.path:
            sys.path.insert(0, app_root)

        self.engine_core = self._load_module_from_file("don24crks_engine", core_path)
        self.giana_engine = self._load_module_from_file("don24crks_giana", giana_path)
        return core_path, giana_path

    def _default_rows(self):
        rows = [[" " for _ in range(GRID_W)] for _ in range(GRID_H)]
        for x in range(GRID_W):
            rows[GRID_H - 2][x] = "#"
            rows[GRID_H - 1][x] = "#"
        rows[GRID_H - 3][2] = "P"
        rows[GRID_H - 3][12] = "o"
        rows[GRID_H - 3][14] = "o"
        rows[GRID_H - 3][22] = "E"
        rows[GRID_H - 5][16] = "="
        rows[GRID_H - 5][17] = "="
        rows[GRID_H - 5][18] = "="
        rows[GRID_H - 3][min(GRID_W - 3, 45)] = "G"
        return ["".join(r) for r in rows]

    def _collect_giana_asset_files(self) -> list[str]:
        found: list[str] = []
        app_root = str(self.app_root)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        search_dirs = [
            self.assets_dir,
            os.path.join(self.assets_dir, "sprites"),
            os.path.join(self.assets_dir, "tiles"),
            os.path.join(self.assets_dir, "sounds"),
            os.path.join(app_root, GIANA_ASSETS_DIRNAME),
            os.path.join(script_dir, GIANA_ASSETS_DIRNAME),
        ]
        if hasattr(sys, "_MEIPASS"):
            search_dirs.append(os.path.join(sys._MEIPASS, GIANA_ASSETS_DIRNAME))

        seen_dirs: set[str] = set()
        for d in search_dirs:
            norm_d = os.path.abspath(d)
            if norm_d in seen_dirs or not os.path.isdir(norm_d):
                continue
            seen_dirs.add(norm_d)
            for fname in sorted(os.listdir(norm_d)):
                full_p = os.path.join(norm_d, fname)
                if not os.path.isfile(full_p):
                    continue
                if full_p not in found:
                    found.append(full_p)
        return found

    def _resolve_named_giana_sheet(self, canonical_name: str) -> str | None:
        low_target = canonical_name.lower()
        for path in self._collect_giana_asset_files():
            if os.path.basename(path).lower() == low_target:
                return path
        return None

    def _has_visible_pixels(self, surf: pygame.Surface, min_alpha: int = 20, min_pixels: int = 12) -> bool:
        bbox = surf.get_bounding_rect(min_alpha=min_alpha)
        if bbox.width < 2 or bbox.height < 2:
            return False
        count = 0
        surf.lock()
        try:
            for y in range(bbox.top, bbox.bottom):
                for x in range(bbox.left, bbox.right):
                    if surf.get_at((x, y)).a >= min_alpha:
                        count += 1
                        if count >= min_pixels:
                            return True
        finally:
            surf.unlock()
        return False

    def _extract_player_sheet_coords(self, sheet_path: str) -> list[str]:
        out_paths: list[str] = []
        try:
            sheet_surf = fix_sprite_transparency(load_pygame_image_alpha(sheet_path), kind="player")
            coords_map = self.project.get("player_sheet_coords") or PLAYER_SHEET_COORDS
            idx = 0
            for group_name in ("normal_right", "normal_left", "punk_right", "punk_left", "skull", "cheer"):
                for rect_tuple in coords_map.get(group_name, []):
                    if not isinstance(rect_tuple, (list, tuple)) or len(rect_tuple) < 4:
                        continue
                    x, y, w, h = (int(rect_tuple[0]), int(rect_tuple[1]), int(rect_tuple[2]), int(rect_tuple[3]))
                    proc = cut_exact_sheet_rect(
                        sheet_surf, x, y, w, h, PLAYER_SPRITE_SIZE, anchor_bottom=True, kind="player"
                    )
                    dest = os.path.join(self.cache_dir, f"player_coord_{group_name}_{idx}.png")
                    pygame.image.save(proc, dest)
                    out_paths.append(dest)
                    idx += 1
        except Exception:
            pass
        return out_paths

    def _extract_enemies_sheet_coords(self, sheet_path: str) -> list[str]:
        out_paths: list[str] = []
        try:
            sheet_surf = fix_sprite_transparency(load_pygame_image_alpha(sheet_path), kind="enemy")
            coords_map = self.project.get("enemy_sheet_coords") or ENEMY_SHEET_COORDS
            idx = 0
            for kind, sp in coords_map.items():
                if not isinstance(sp, dict):
                    continue
                w = int(sp.get("w", MAX_SPRITE_W))
                h = int(sp.get("h", MAX_SPRITE_H))
                xs = sp.get("xs") or [1]
                for side_key in ("left", "right"):
                    if side_key not in sp:
                        continue
                    y = int(sp[side_key])
                    for x in xs:
                        proc = cut_exact_sheet_rect(
                            sheet_surf, int(x), y, w, h, ENEMY_SPRITE_SIZE, anchor_bottom=True, kind="enemy"
                        )
                        dest = os.path.join(self.cache_dir, f"enemy_coord_{kind}_{side_key}_{idx}.png")
                        pygame.image.save(proc, dest)
                        out_paths.append(dest)
                        idx += 1
        except Exception:
            pass
        return out_paths

    def _extract_sheet_frames(
        self,
        sheet_path: str,
        frame_w: int,
        frame_h: int,
        target_size: tuple[int, int],
        prefix: str,
        max_frames: int = 14,
        trim: bool = True,
    ) -> list[str]:
        low_name = os.path.basename(sheet_path).lower()
        if prefix == "player" or low_name in ("player.png", "giana_sisters.png"):
            coord_frames = self._extract_player_sheet_coords(sheet_path)
            if coord_frames:
                return coord_frames[:max_frames]
        if prefix == "enemy" or low_name == "enemies.png":
            coord_frames = self._extract_enemies_sheet_coords(sheet_path)
            if coord_frames:
                return coord_frames[:max_frames]

        out_paths: list[str] = []
        clamped_target = clamp_max_24x21(target_size[0], target_size[1])
        kind = "enemy" if prefix == "enemy" else ("player" if prefix == "player" else "tile")
        try:
            _, recut_surfs, _ = recut_sheet_auto(
                sheet_path, frame_w, frame_h, mode_hint="tile" if kind == "tile" else "sprite"
            )
            for idx, cell in enumerate(recut_surfs[:max_frames]):
                if not self._has_visible_pixels(cell):
                    continue
                proc = process_sprite_or_tile_surface(
                    cell, clamped_target, trim=trim, semi_transparent=False, keep_aspect=True, kind=kind
                )
                dest = os.path.join(self.cache_dir, f"giana_{prefix}_{idx}.png")
                pygame.image.save(proc, dest)
                out_paths.append(dest)
        except Exception:
            pass
        return out_paths

    def _surf_to_tk(
        self,
        surf: pygame.Surface,
        out_name: str,
        scale_to: tuple[int, int] | None = None,
        strict_key_only: bool = False,
    ) -> tk.PhotoImage | None:
        try:
            work = surf.convert_alpha()
            if scale_to is not None:
                work = pygame.transform.scale(work, (max(1, scale_to[0]), max(1, scale_to[1]))).convert_alpha()
            work = _prepare_surface_for_tk_canvas(work, strict_key_only=strict_key_only)
            safe_name = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in out_name)
            out_png = os.path.join(self.cache_dir, f"{safe_name}.png")
            return _pygame_surf_to_photoimage(work, out_png)
        except Exception:
            return None

    def _build_stage_theme_surfaces(self, sheet_name: str, sheet_path: str) -> dict[str, pygame.Surface]:
        spec = STAGE_SHEET_SPECS.get(sheet_name) or STAGE_SHEET_SPECS["stage_01.png"]
        sheet = fix_sprite_transparency(load_pygame_image_alpha(sheet_path), kind="tile")
        def tex(r, trim_x=False):
            """Wie in der Engine: volle Sheet-Fläche exakt auf eine Kachel (keine 24x21-Box, keine Lücken)."""
            x, y, w, h = r
            x, y = max(0, x), max(0, y)
            w, h = min(w, sheet.get_width() - x), min(h, sheet.get_height() - y)
            if w <= 0 or h <= 0:
                return pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            sub = pygame.Surface((w, h), pygame.SRCALPHA)
            sub.blit(sheet, (0, 0), pygame.Rect(x, y, w, h))
            if trim_x:
                bb = sub.get_bounding_rect(min_alpha=10)
                if bb.width > 0:
                    sub = sub.subsurface((bb.x, 0, bb.width, h)).copy()
            return pygame.transform.scale(sub, (TILE_SIZE, TILE_SIZE)).convert_alpha()

        pipe_raw = cut_exact_sheet_rect(
            sheet, *spec["pipe_box"], target_size=(MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=True, trim=True, kind="tile"
        )
        pw, ph = pipe_raw.get_size()
        pipe_top = pygame.transform.scale(
            pipe_raw.subsurface((0, 0, max(1, pw), max(1, ph // 2))).copy(), (TILE_SIZE, TILE_SIZE)
        ).convert_alpha()
        pipe_bot = pygame.transform.scale(
            pipe_raw.subsurface((0, max(0, ph // 2), max(1, pw), max(1, ph - ph // 2))).copy(),
            (TILE_SIZE, TILE_SIZE),
        ).convert_alpha()

        cave = pygame.transform.scale(
            cut_exact_sheet_rect(
                sheet, *spec["cave_box"], target_size=(MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=True, kind="tile"
            ),
            (TILE_SIZE, TILE_SIZE),
        ).convert_alpha()

        out: dict[str, pygame.Surface] = {
            "ground": tex(spec["ground"], True),
            "brick": tex(spec["brick"]),
            "star": tex(spec["star"]),
            "stair": tex(spec["stair"]),
            "pipe_top": pipe_top,
            "pipe_bot": pipe_bot,
            "cave": cave,
        }

        bushes = spec.get("bushes") or []
        if bushes:
            for idx, b_rect in enumerate(bushes):
                b_surf = cut_exact_sheet_rect(
                    sheet, *b_rect, target_size=(MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=True, trim=True, kind="tile"
                )
                out[f"bush_{idx}"] = b_surf
        else:
            out["bush_0"] = out["stair"].copy()

        if spec.get("water"):
            w_surf = cut_exact_sheet_rect(
                sheet, *spec["water"], target_size=(MAX_SPRITE_W, 14), anchor_bottom=False, kind="tile"
            )
            out["water"] = pygame.transform.scale(w_surf, (TILE_SIZE, TILE_SIZE)).convert_alpha()
        else:
            out["water"] = pygame.transform.scale(out["stair"], (TILE_SIZE, TILE_SIZE)).convert_alpha()

        return out

    def _build_all_stage_canvas_assets(self) -> None:
        self.stage_themes_photos.clear()
        self.stage_sheet_tile_photos.clear()
        self._stage_theme_surfaces: dict[str, dict[str, pygame.Surface]] = {}

        g_sheets = self.project.get("giana_sheets") or {}
        for sheet_name in ("stage_01.png", "stage_02.png"):
            spath = g_sheets.get(sheet_name) or self._resolve_named_giana_sheet(sheet_name)
            if not spath or not os.path.isfile(spath):
                continue
            surfs = self._build_stage_theme_surfaces(sheet_name, spath)
            w_pair = self._maker_water_surfaces()
            if w_pair is not None:
                surfs["water"], surfs["water_body"] = w_pair
            else:
                surfs["water_body"] = surfs["water"]
            self._stage_theme_surfaces[sheet_name] = surfs
            photo_map: dict[str, tk.PhotoImage] = {}
            for k, psurf in surfs.items():
                tk_p = self._surf_to_tk(psurf, f"stage_{sheet_name}_{k}", strict_key_only=True)
                if tk_p is not None:
                    photo_map[k] = tk_p
            self.stage_themes_photos[sheet_name] = photo_map

            _, recut_tiles, _ = recut_sheet_auto(spath, TILE_SIZE, TILE_SIZE, mode_hint="tile")
            tile_list: list[tk.PhotoImage] = []
            for idx, cell in enumerate(recut_tiles):
                scaled_cell = pygame.transform.scale(cell, (TILE_SIZE, TILE_SIZE)).convert_alpha()
                tk_t = self._surf_to_tk(scaled_cell, f"stage_{sheet_name}_grid_{idx}", strict_key_only=True)
                if tk_t is not None:
                    tile_list.append(tk_t)
            self.stage_sheet_tile_photos[sheet_name] = tile_list

        s1_surfs = self._stage_theme_surfaces.get("stage_01.png")
        if s1_surfs:
            s1_dir = str(safe_mkdir(_Path(self.cache_dir) / "stage_01_defaults", self.app_root))
            for map_key, surf_key in (("dirt", "ground"), ("grass", "ground"), ("plank", "stair")):
                cur_p = self.project["sprites"].get(map_key)
                is_default = (not cur_p) or os.path.normcase(os.path.dirname(os.path.abspath(str(cur_p)))) == os.path.normcase(os.path.abspath(s1_dir))
                if is_default and surf_key in s1_surfs:
                    out_p = os.path.join(s1_dir, f"{map_key}.png")
                    pygame.image.save(s1_surfs[surf_key], out_p)
                    self.project["sprites"][map_key] = out_p

    def _find_water_png(self) -> str | None:
        """Sucht den Wasser-Sprite: Projekt-Sprite 'water', sonst wasser.png in den Maker-Ordnern."""
        cur = (self.project.get("sprites") or {}).get("water")
        if cur and os.path.isfile(str(cur)):
            return str(cur)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        for d in (self.assets_dir, os.path.join(self.assets_dir, "tiles"), str(self.app_root), script_dir, os.getcwd()):
            for name in ("wasser.png", "water.png"):
                cand = os.path.join(d, name)
                if os.path.isfile(cand):
                    # ins Assets-Verzeichnis kopieren, damit Testlauf und Spiel den Sprite finden
                    try:
                        dest = os.path.join(self.assets_dir, "wasser.png")
                        if os.path.normcase(os.path.abspath(cand)) != os.path.normcase(os.path.abspath(dest)) and not os.path.isfile(dest):
                            shutil.copy2(cand, dest)
                    except OSError:
                        pass
                    return cand
        return None

    def _maker_water_surfaces(self):
        """(Wellenkamm-Kachel, flache Kachel) in voller Zellengröße oder None."""
        path = self._find_water_png()
        if not path:
            return None
        try:
            surf = load_pygame_image_alpha(path)
            bb = surf.get_bounding_rect(min_alpha=10)
            if bb.width > 0 and bb.height > 0:
                surf = surf.subsurface(bb).copy()
            crest = pygame.transform.scale(surf, (TILE_SIZE, TILE_SIZE)).convert_alpha()
            w_, h_ = crest.get_size()
            def _flat_row(y: int) -> bool:
                row_ = [crest.get_at((x, y)) for x in range(w_)]
                return all(c.a > 200 for c in row_) and all(tuple(c) == tuple(row_[0]) for c in row_)

            first_full = next((y for y in range(h_) if _flat_row(y)), 0)
            body = pygame.transform.scale(crest.subsurface((0, first_full, w_, h_ - first_full)).copy(), (w_, h_)).convert_alpha()
            return crest, body
        except Exception:
            return None

    def load_water_sprite(self) -> None:
        """Dialog: Wasser-Sprite (z. B. wasser.png) laden; er füllt die ganze Kachel und gilt in allen Levels."""
        path = filedialog.askopenfilename(title="Wasser-Sprite laden (z. B. wasser.png)", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        try:
            surf = load_pygame_image_alpha(path)
            bb = surf.get_bounding_rect(min_alpha=10)
            if bb.width > 0 and bb.height > 0:
                surf = surf.subsurface(bb).copy()
            dest = os.path.join(self.assets_dir, "tiles", "water.png")
            safe_mkdir(_Path(dest).parent, self.app_root)
            pygame.image.save(pygame.transform.scale(surf, (TILE_SIZE, TILE_SIZE)).convert_alpha(), dest)
            self.project["sprites"]["water"] = dest
            self.canvas_sprite_cache.clear()
            self._build_all_stage_canvas_assets()
            self.refresh_stage_ui()
            self.redraw_level()
        except Exception as exc:
            messagebox.showerror("Wasser-Sprite", f"Sprite konnte nicht geladen werden:\n{exc}")

    def _integrate_named_giana_sheets(self) -> dict[str, str]:
        resolved_sheets: dict[str, str] = {}
        tilesheet_paths: list[str] = list(self.project.get("tilesheets") or [])
        spritesheet_paths: list[str] = list(self.project.get("spritesheets") or [])

        for canonical_name, meta in GIANA_SHEETS_MAP.items():
            found_p = self._resolve_named_giana_sheet(canonical_name)
            if not found_p:
                continue
            resolved_sheets[canonical_name] = found_p
            role = meta["role"]

            if role == "player":
                if found_p not in spritesheet_paths:
                    spritesheet_paths.append(found_p)
                p_frames = self._extract_sheet_frames(
                    found_p, 24, 21, PLAYER_SPRITE_SIZE, "player", max_frames=28, trim=False
                )
                if p_frames and not self.project["sprites"].get("player"):
                    self.project["sprites"]["player"] = p_frames[0]

            elif role == "enemy":
                if found_p not in spritesheet_paths:
                    spritesheet_paths.append(found_p)
                e_frames = self._extract_sheet_frames(
                    found_p, 24, 21, ENEMY_SPRITE_SIZE, "enemy", max_frames=36, trim=False
                )
                if e_frames and not self.project["sprites"].get("enemy"):
                    self.project["sprites"]["enemy"] = e_frames[0]

            elif role == "tilesheet":
                if found_p not in tilesheet_paths:
                    tilesheet_paths.append(found_p)
                if found_p not in spritesheet_paths:
                    spritesheet_paths.append(found_p)

        self.project["giana_sheets"] = resolved_sheets
        if tilesheet_paths:
            self.project["tilesheets"] = tilesheet_paths
            if not self.project.get("tilesheet"):
                self.project["tilesheet"] = tilesheet_paths[0]
        if spritesheet_paths:
            self.project["spritesheets"] = spritesheet_paths
            if not self.project.get("spritesheet"):
                self.project["spritesheet"] = spritesheet_paths[0]
        return resolved_sheets

    def _auto_load_giana_assets_on_startup(self) -> None:
        asset_files = self._collect_giana_asset_files()
        if not asset_files:
            return

        spritesheets: list[str] = []
        tilesheets: list[str] = []
        player_frames: list[str] = []
        enemy_frames: list[str] = []
        tile_variants: dict[str, list[str]] = {k: [] for k in self.TILE_SPRITE_SPECS}

        for path in asset_files:
            fname = os.path.basename(path)
            low = fname.lower()
            ext = os.path.splitext(low)[1]

            if ext in (".mp3", ".wav", ".ogg"):
                if ("bgm" in low or "music" in low) and not self.project["audio"].get("bgm"):
                    self.project["audio"]["bgm"] = path
                elif ("jump" in low or "sfx" in low or "sound" in low) and not self.project["audio"].get("jump_sfx"):
                    self.project["audio"]["jump_sfx"] = path
                continue

            if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
                continue

            if "title" in low and ("bg" in low or "screen" in low) and not self.project["screens"].get("title_bg"):
                self.project["screens"]["title_bg"] = path
                continue
            if ("gameover" in low or "game_over" in low) and ("bg" in low or "screen" in low) and not self.project[
                "screens"
            ].get("gameover_bg"):
                self.project["screens"]["gameover_bg"] = path
                continue

            if "spritesheet" in low:
                spritesheets.append(path)
                continue

            if "tilesheet" in low or "stage_01" in low or "stage_02" in low:
                tilesheets.append(path)
                continue

            if low.startswith("player_frame_") or low.startswith("player_sprite_"):
                cleaned_p = os.path.join(self.cache_dir, f"clean_{fname}")
                pygame.image.save(fix_sprite_transparency(load_pygame_image_alpha(path), kind="player"), cleaned_p)
                player_frames.append(cleaned_p)
                if not self.project["sprites"].get("player"):
                    self.project["sprites"]["player"] = cleaned_p
                continue

            if low.startswith("enemy_frame_") or low.startswith("enemy_sprite_"):
                cleaned_e = os.path.join(self.cache_dir, f"clean_{fname}")
                pygame.image.save(fix_sprite_transparency(load_pygame_image_alpha(path), kind="enemy"), cleaned_e)
                enemy_frames.append(cleaned_e)
                if not self.project["sprites"].get("enemy"):
                    self.project["sprites"]["enemy"] = cleaned_e
                continue

            for t_key in self.TILE_SPRITE_SPECS:
                if t_key in low or (t_key == "dirt" and "ground" in low) or (t_key == "plank" and "platform" in low):
                    cleaned_t = os.path.join(self.cache_dir, f"clean_{fname}")
                    pygame.image.save(fix_sprite_transparency(load_pygame_image_alpha(path), kind="tile"), cleaned_t)
                    tile_variants[t_key].append(cleaned_t)
                    if not self.project["sprites"].get(t_key):
                        self.project["sprites"][t_key] = cleaned_t

        if player_frames and not self.project.get("player_frames"):
            self.project["player_frames"] = player_frames
        if enemy_frames and not self.project.get("enemy_frames"):
            self.project["enemy_frames"] = enemy_frames

        for t_key, v_list in tile_variants.items():
            if v_list and not (self.project.get("tile_variants") or {}).get(t_key):
                self.project.setdefault("tile_variants", {})[t_key] = v_list

        if spritesheets:
            self.project["spritesheets"] = spritesheets
            if not self.project.get("spritesheet"):
                self.project["spritesheet"] = spritesheets[0]

        if tilesheets:
            self.project["tilesheets"] = tilesheets
            if not self.project.get("tilesheet"):
                self.project["tilesheet"] = tilesheets[0]

        self._integrate_named_giana_sheets()

        ss_path = self.project.get("spritesheet")
        if ss_path and os.path.isfile(ss_path):
            try:
                raw_ss = fix_sprite_transparency(load_pygame_image_alpha(ss_path), kind="enemy")
                fw, fh = self._infer_grid_cell_size(raw_ss.get_width(), raw_ss.get_height())
                self.project["spritesheet_frame_w"] = fw
                self.project["spritesheet_frame_h"] = fh
                self.sheet_fw_var.set(str(fw))
                self.sheet_fh_var.set(str(fh))
                self.slice_spritesheet(ss_path, fw, fh)
            except Exception:
                pass

        ts_path = self.project.get("tilesheet")
        if ts_path and os.path.isfile(ts_path):
            try:
                self.slice_tilesheet(ts_path)
            except Exception:
                pass

    def _init_new_project_data_base(
        self, title="Giana Sisters - don24crks jump n run engine - Edition", author="don24crk"
    ):
        rows = self._default_rows()
        self.project = {
            "title": title,
            "author": author,
            "engine": GIANA_ENGINE_FILENAME,
            "core_engine": ENGINE_CORE_FILENAME,
            "std_assets_dir": GIANA_ASSETS_DIRNAME,
            "assets_dir": GIANA_ASSETS_DIRNAME,
            "tile_size": TILE_SIZE,
            "max_sprite_size": [MAX_SPRITE_W, MAX_SPRITE_H],
            "level_name": "Level 1",
            "level_rows": rows,
            "sheet_tiles": {},
            "giana_sheets": {},
            "active_stage_sheet": "stage_01.png",
            "player_sheet_coords": copy.deepcopy(PLAYER_SHEET_COORDS),
            "enemy_sheet_coords": copy.deepcopy(ENEMY_SHEET_COORDS),
            "gamepad": {"enabled": True, "deadzone": 0.35},
            "tilesheet": None,
            "tilesheets": [],
            "spritesheet": None,
            "spritesheets": [],
            "spritesheet_frame_w": MAX_SPRITE_W,
            "spritesheet_frame_h": MAX_SPRITE_H,
            "player_frames": [],
            "enemy_frames": [],
            "tile_variants": {},
            "sprites": {
                "player": None,
                "enemy": None,
                "coin": None,
                "dirt": None,
                "grass": None,
                "plank": None,
            },
            "screens": {
                "title_text": title.upper(),
                "title_bg": None,
                "gameover_text": "GAME OVER",
                "gameover_bg": None,
                "options": {
                    "title": "OPTIONEN",
                    "bg": "",
                    "volume": 0.8,
                    "muted": False,
                    "resolution": "960x540",
                    "fullscreen": False,
                    "controls": {
                        "left": "A / Pfeil links / Pad Stick-X",
                        "right": "D / Pfeil rechts / Pad Stick-X",
                        "jump": "Space / W / Pfeil hoch / Z / Pad A",
                        "pause": "P / ESC / Pad Start",
                        "mute": "M",
                    },
                },
            },
            "audio": {
                "bgm": None,
                "jump_sfx": None,
                "music": [],
                "sounds": {},
            },
        }
        self.undo_stack.clear()
        self.redo_stack.clear()

    def _get_canvas_photo(
        self, key: str, img_path: str | None, size: tuple[int, int], anchor_bottom: bool = True
    ) -> tk.PhotoImage | None:
        if not img_path or not os.path.isfile(img_path):
            return None
        w, h = clamp_max_24x21(size[0], size[1])
        try:
            st = os.stat(img_path)
        except OSError:
            return None
        cache_key = f"{key}:{img_path}:{w}x{h}:{anchor_bottom}:{st.st_mtime_ns}:{st.st_size}"
        if cache_key in self.canvas_sprite_cache:
            return self.canvas_sprite_cache[cache_key]
        try:
            if len(self.canvas_sprite_cache) > 512:
                self.canvas_sprite_cache.clear()
            kind = "player" if key == "player" else ("enemy" if key == "enemy" else "tile")
            raw = fix_sprite_transparency(load_pygame_image_alpha(img_path), kind=kind)
            scaled = fit_sprite_to_box(raw, w, h, anchor_bottom=anchor_bottom, kind=kind)
            cleaned = _prepare_surface_for_tk_canvas(scaled, strict_key_only=(kind == "tile"))
            tmp_png = os.path.join(self.cache_dir, f"canvas_{key}_{w}x{h}_{st.st_mtime_ns}.png")
            photo = _pygame_surf_to_photoimage(cleaned, tmp_png)
            self.canvas_sprite_cache[cache_key] = photo
            return photo
        except Exception:
            return None

    def toggle_maker_fullscreen(self):
        self.maker_fullscreen = not self.maker_fullscreen
        try:
            self.root.attributes("-fullscreen", self.maker_fullscreen)
        except tk.TclError:
            pass

    def _is_test_running(self) -> bool:
        if self.test_runner is not None and self.test_runner.is_running():
            return True
        return self.test_process is not None and self.test_process.poll() is None

    def _show_editor_canvas(self):
        if hasattr(self, "test_view"):
            self.test_view.pack_forget()
        if hasattr(self, "editor_view") and not self.editor_view.winfo_manager():
            self.editor_view.pack(fill=tk.BOTH, expand=True)

    def _show_test_canvas(self):
        # Editor bleibt sichtbar: Änderungen werden live ins laufende Spiel übernommen.
        if hasattr(self, "test_view") and not self.test_view.winfo_manager():
            self.test_view.configure(height=130)
            self.test_view.pack_propagate(False)
            self.test_view.pack(side=tk.BOTTOM, fill=tk.X, before=self.editor_view)

    def toggle_editor_test_mode(self):
        if self._is_test_running():
            self._stop_test_run()
            self._test_active = False
            self._show_editor_canvas()
            self.update_status_label()
            self.redraw_level()
        else:
            self.test_play()

    def _on_canvas_test_finished(self, rc: int):
        self._test_active = False
        self._close_test_log_handle()
        self._show_editor_canvas()
        self.update_status_label()
        self.redraw_level()
        if rc not in (0, None):
            log_txt = self._read_test_log()
            tail = "\n".join(log_txt.splitlines()[-20:]) if log_txt else f"Exit-Code: {rc}"
            messagebox.showerror("Testlauf fehlgeschlagen", tail)

    def build_menu(self):
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Neues Spiel erstellen", command=self.new_project, accelerator="Ctrl+N")
        file_menu.add_command(label="Spiel laden...", command=self.load_project, accelerator="Ctrl+O")
        file_menu.add_command(label="ASCII-Level (.txt) importieren...", command=self.import_ascii_level)
        file_menu.add_command(label="ASCII-Level (.txt) exportieren...", command=self.export_ascii_level)
        file_menu.add_separator()
        file_menu.add_command(label="Spiel speichern", command=self.save_project, accelerator="Ctrl+S")
        file_menu.add_command(label="Spiel speichern unter...", command=self.save_project_as)
        file_menu.add_separator()
        file_menu.add_command(label="Editor <-> Testlauf umschalten", command=self.toggle_editor_test_mode, accelerator="F5")
        file_menu.add_command(label="Fullscreen umschalten", command=self.toggle_maker_fullscreen, accelerator="F11")
        file_menu.add_command(label="KOMPILIEREN (EXE)", command=self.compile_game)
        file_menu.add_separator()
        file_menu.add_command(label="Beenden", command=self.on_close)
        menubar.add_cascade(label="Datei", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Undo (Rückgängig)", command=self.undo, accelerator="Ctrl+Z")
        edit_menu.add_command(label="Redo (Wiederholen)", command=self.redo, accelerator="Ctrl+Y")
        edit_menu.add_separator()
        edit_menu.add_command(label="Player/Enemies Sheet-Koordinaten...", command=self.open_sheet_coords_dialog)
        edit_menu.add_command(label="USB-Gamepad erkennen", command=lambda: self.refresh_usb_gamepads(show_dialog=True))
        menubar.add_cascade(label="Bearbeiten", menu=edit_menu)

        level_menu = tk.Menu(menubar, tearoff=0)
        level_menu.add_command(label="Neues Level", command=self.level_add)
        level_menu.add_command(label="Level duplizieren", command=lambda: self.level_add(duplicate=True))
        level_menu.add_command(label="Level umbenennen...", command=self.level_rename)
        level_menu.add_command(label="Level löschen", command=self.level_delete)
        level_menu.add_separator()
        level_menu.add_command(label="Level nach oben", command=lambda: self.level_move(-1))
        level_menu.add_command(label="Level nach unten", command=lambda: self.level_move(1))
        menubar.add_cascade(label="Level", menu=level_menu)

        asset_menu = tk.Menu(menubar, tearoff=0)
        asset_menu.add_command(label="Player Sprite erstellen", command=self.open_player_editor)
        asset_menu.add_command(label="Player Sprite / Player.png laden...", command=self.load_player_sprite)
        asset_menu.add_separator()
        asset_menu.add_command(label="Gegner Sprite erstellen", command=self.open_enemy_editor)
        asset_menu.add_command(label="Gegner Sprite / Enemies.png laden...", command=self.load_enemy_sprite)
        asset_menu.add_separator()
        asset_menu.add_command(label="Sheet-Koordinaten (Player/Enemies)...", command=self.open_sheet_coords_dialog)
        asset_menu.add_command(label="Tile Sprite laden...", command=self.load_tile_sprite)
        asset_menu.add_command(label="Spritesheet laden (Auto-Cut)...", command=self.load_spritesheet)
        asset_menu.add_command(label="Tilesheet / Stage_01 / Stage_02 laden (Auto-Cut)...", command=self.load_tilesheet)
        asset_menu.add_command(label="Wasser-Sprite laden (wasser.png)...", command=self.load_water_sprite)
        asset_menu.add_command(label="Animationen (Sprites & Tiles)...", command=self.open_animation_editor)
        asset_menu.add_separator()
        asset_menu.add_command(label="Title Screen erstellen", command=self.edit_title_screen)
        asset_menu.add_command(label="Gameover Screen erstellen", command=self.edit_gameover_screen)
        asset_menu.add_command(label="Options Screen Erstellen", command=self.edit_options_screen)
        menubar.add_cascade(label="Sprites & Screens", menu=asset_menu)

        audio_menu = tk.Menu(menubar, tearoff=0)
        audio_menu.add_command(label="Musik importieren (wav, mp3, ogg - mehrere Dateien)...", command=self.import_music)
        audio_menu.add_command(label="Musikliste verwalten...", command=self.manage_music)
        audio_menu.add_separator()
        audio_menu.add_command(label="Sound importieren (wav, mp3, ogg - mehrere Dateien)...", command=self.import_sound)
        audio_menu.add_command(label="Sounds zuordnen...", command=lambda: self.assign_sounds())
        menubar.add_cascade(label="Audio", menu=audio_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Über don24crks 2D Jump n Run Maker...", command=self.show_about)
        menubar.add_cascade(label="Hilfe", menu=help_menu)

        self.root.config(menu=menubar)

    def bind_shortcuts(self):
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Control-y>", lambda e: self.redo())
        self.root.bind("<Control-s>", lambda e: self.save_project())
        self.root.bind("<Control-n>", lambda e: self.new_project())
        self.root.bind("<Control-o>", lambda e: self.load_project())
        self.root.bind("<F5>", lambda e: self.toggle_editor_test_mode())
        self.root.bind("<F11>", lambda e: self.toggle_maker_fullscreen())

    def build_ui(self):
        toolbar = tk.Frame(self.root, bd=1, relief=tk.RAISED, bg="#e0e0e0")
        toolbar.pack(side=tk.TOP, fill=tk.X)

        tk.Button(toolbar, text="Neu", command=self.new_project).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Laden", command=self.load_project).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Speichern", command=self.save_project).pack(side=tk.LEFT, padx=2, pady=2)
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4)
        tk.Button(toolbar, text="Undo", command=self.undo).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Redo", command=self.redo).pack(side=tk.LEFT, padx=2, pady=2)
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4)
        tk.Button(toolbar, text="Player Sprite laden", command=self.load_player_sprite).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Gegner Sprite laden", command=self.load_enemy_sprite).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Sheet-Koord.", command=self.open_sheet_coords_dialog).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Tile Sprite laden", command=self.load_tile_sprite).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Spritesheet laden", command=self.load_spritesheet).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Tilesheet laden", command=self.load_tilesheet).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Gamepad", command=lambda: self.refresh_usb_gamepads(show_dialog=True)).pack(
            side=tk.LEFT, padx=2, pady=2
        )
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4)
        self.mode_toggle_btn = tk.Button(
            toolbar,
            text="▶ TESTLAUF STARTEN",
            bg="#2196F3",
            fg="white",
            command=self.toggle_editor_test_mode,
        )
        self.mode_toggle_btn.pack(side=tk.LEFT, padx=4, pady=2)
        tk.Button(toolbar, text="⛶ FULLSCREEN", bg="#455A64", fg="white", command=self.toggle_maker_fullscreen).pack(
            side=tk.LEFT, padx=2, pady=2
        )
        tk.Button(toolbar, text="⚙ KOMPILIEREN (EXE)", bg="#FF9800", fg="white", command=self.compile_game).pack(
            side=tk.LEFT, padx=4, pady=2
        )

        level_bar = tk.Frame(self.root, bd=1, relief=tk.GROOVE, bg="#eceff1")
        level_bar.pack(side=tk.TOP, fill=tk.X)
        tk.Label(level_bar, text="Level:", bg="#eceff1", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=(6, 2))
        self.level_combo = ttk.Combobox(level_bar, state="readonly", width=26)
        self.level_combo.pack(side=tk.LEFT, padx=2, pady=2)
        self.level_combo.bind("<<ComboboxSelected>>", self.on_level_selected)
        tk.Button(level_bar, text="+ Neu", command=self.level_add).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(level_bar, text="Duplizieren", command=lambda: self.level_add(duplicate=True)).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(level_bar, text="Umbenennen", command=self.level_rename).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(level_bar, text="Löschen", command=self.level_delete).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(level_bar, text="▲", width=2, command=lambda: self.level_move(-1)).pack(side=tk.LEFT, padx=(8, 1), pady=2)
        tk.Button(level_bar, text="▼", width=2, command=lambda: self.level_move(1)).pack(side=tk.LEFT, padx=1, pady=2)
        tk.Label(level_bar, text="Optik:", bg="#eceff1").pack(side=tk.LEFT, padx=(10, 2))
        self.level_theme_var = tk.StringVar(value=LEVEL_THEME_LABELS[0])
        theme_combo = ttk.Combobox(level_bar, state="readonly", width=22, textvariable=self.level_theme_var, values=LEVEL_THEME_LABELS)
        theme_combo.pack(side=tk.LEFT, padx=2)
        theme_combo.bind("<<ComboboxSelected>>", self.on_level_theme_selected)
        self.level_info_label = tk.Label(level_bar, text="", bg="#eceff1", fg="#455a64")
        self.level_info_label.pack(side=tk.LEFT, padx=10)
        tk.Label(level_bar, text="Änderungen werden live ins laufende Spiel übernommen", bg="#eceff1", fg="#2e7d32").pack(side=tk.RIGHT, padx=8)
        self._refresh_level_ui()

        main_pane = tk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True)

        left_container = tk.Frame(main_pane, width=310, bg="#f4f4f4")
        main_pane.add(left_container)

        left_canvas = tk.Canvas(left_container, bg="#f4f4f4", highlightthickness=0, width=305)
        left_scroll = tk.Scrollbar(left_container, orient=tk.VERTICAL, command=left_canvas.yview)
        left_canvas.configure(yscrollcommand=left_scroll.set)

        left_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        left_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        left_panel = tk.Frame(left_canvas, bg="#f4f4f4", padx=8, pady=8)
        left_win = left_canvas.create_window((0, 0), window=left_panel, anchor="nw")

        def _sync_left_scroll(event=None):
            left_canvas.configure(scrollregion=left_canvas.bbox("all"))
            left_canvas.itemconfig(left_win, width=max(260, left_canvas.winfo_width() - 4))

        def _on_left_wheel(event):
            if getattr(event, "num", None) == 4:
                left_canvas.yview_scroll(-3, "units")
            elif getattr(event, "num", None) == 5:
                left_canvas.yview_scroll(3, "units")
            else:
                left_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        left_panel.bind("<Configure>", _sync_left_scroll)
        left_canvas.bind("<Configure>", _sync_left_scroll)
        left_canvas.bind("<MouseWheel>", _on_left_wheel)
        left_panel.bind("<MouseWheel>", _on_left_wheel)
        left_canvas.bind("<Button-4>", _on_left_wheel)
        left_canvas.bind("<Button-5>", _on_left_wheel)

        tk.Label(left_panel, text="Engine ASCII-Elemente", font=("Arial", 11, "bold"), bg="#f4f4f4").pack(anchor="w")

        for sym, desc in self.SYMBOL_LABELS:
            tk.Radiobutton(
                left_panel,
                text=f"{sym}  -  {desc}",
                variable=self.current_tool,
                value=f"SYM_{sym}",
                bg="#f4f4f4",
                command=lambda s=sym: self._select_symbol(s),
            ).pack(anchor="w", pady=1)

        tk.Radiobutton(
            left_panel,
            text="Stage-Element setzen (Stage 01/02)",
            variable=self.current_tool,
            value="STAGE_ELEM",
            bg="#f4f4f4",
        ).pack(anchor="w", pady=1)

        tk.Radiobutton(
            left_panel,
            text="Tilesheet-Kachel setzen",
            variable=self.current_tool,
            value="TILE",
            bg="#f4f4f4",
        ).pack(anchor="w", pady=1)

        tk.Radiobutton(
            left_panel,
            text="Spritesheet-Frame setzen",
            variable=self.current_tool,
            value="SS_TILE",
            bg="#f4f4f4",
        ).pack(anchor="w", pady=1)

        tk.Radiobutton(
            left_panel,
            text="Radiergummi (Leer)",
            variable=self.current_tool,
            value="ERASE",
            bg="#f4f4f4",
        ).pack(anchor="w", pady=1)

        self.current_tool.set("SYM_#")

        ttk.Separator(left_panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=6)
        tk.Label(left_panel, text="Stage 01 & Stage 02 Kacheln", font=("Arial", 10, "bold"), bg="#f4f4f4").pack(
            anchor="w"
        )

        stage_radio_row = tk.Frame(left_panel, bg="#f4f4f4")
        stage_radio_row.pack(fill=tk.X, pady=2)
        tk.Radiobutton(
            stage_radio_row,
            text="stage_01.png",
            variable=self.selected_stage_sheet,
            value="stage_01.png",
            bg="#f4f4f4",
            command=self.on_stage_sheet_changed,
        ).pack(side=tk.LEFT)
        tk.Radiobutton(
            stage_radio_row,
            text="stage_02.png",
            variable=self.selected_stage_sheet,
            value="stage_02.png",
            bg="#f4f4f4",
            command=self.on_stage_sheet_changed,
        ).pack(side=tk.LEFT, padx=8)

        self.stage_elem_listbox = tk.Listbox(left_panel, height=5)
        self.stage_elem_listbox.pack(fill=tk.X, pady=2)
        for _, desc in self.STAGE_ELEMENT_KEYS:
            self.stage_elem_listbox.insert(tk.END, desc)
        self.stage_elem_listbox.select_set(0)
        self.stage_elem_listbox.bind("<<ListboxSelect>>", self.on_stage_elem_select)

        stage_prev_row = tk.Frame(left_panel, bg="#f4f4f4")
        stage_prev_row.pack(fill=tk.X, pady=2)
        self.stage_preview_canvas = tk.Canvas(
            stage_prev_row, width=48, height=48, bg="#222838", highlightthickness=1, highlightbackground="#888888"
        )
        self.stage_preview_canvas.pack(side=tk.LEFT)
        self.stage_info_label = tk.Label(
            stage_prev_row, text="stage_01.png -> Boden (#)", justify=tk.LEFT, bg="#f4f4f4", wraplength=200
        )
        self.stage_info_label.pack(side=tk.LEFT, padx=6)

        ttk.Separator(left_panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=6)
        tk.Label(left_panel, text="Tilesheet Auswahl", font=("Arial", 10, "bold"), bg="#f4f4f4").pack(anchor="w")
        self.tile_listbox = tk.Listbox(left_panel, height=4)
        self.tile_listbox.pack(fill=tk.X, pady=2)
        self.tile_listbox.bind("<<ListboxSelect>>", self.on_tile_select)
        self.populate_default_tiles()

        ttk.Separator(left_panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=6)
        tk.Label(left_panel, text="Spritesheet Auswahl", font=("Arial", 10, "bold"), bg="#f4f4f4").pack(anchor="w")

        sheet_sel_row = tk.Frame(left_panel, bg="#f4f4f4")
        sheet_sel_row.pack(fill=tk.X, pady=2)
        self.sheet_combo = ttk.Combobox(sheet_sel_row, state="readonly")
        self.sheet_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.sheet_combo.bind("<<ComboboxSelected>>", self.on_sheet_combo_selected)
        tk.Button(sheet_sel_row, text="Laden...", command=self.load_spritesheet).pack(side=tk.LEFT, padx=(4, 0))

        frame_size_row = tk.Frame(left_panel, bg="#f4f4f4")
        frame_size_row.pack(fill=tk.X, pady=2)
        tk.Label(frame_size_row, text="Frame W/H (max 24x21):", bg="#f4f4f4").pack(side=tk.LEFT)
        tk.Entry(frame_size_row, textvariable=self.sheet_fw_var, width=4).pack(side=tk.LEFT, padx=2)
        tk.Entry(frame_size_row, textvariable=self.sheet_fh_var, width=4).pack(side=tk.LEFT, padx=2)
        tk.Button(frame_size_row, text="Auto-Recut", command=self.reslice_current_spritesheet).pack(
            side=tk.LEFT, padx=(4, 0)
        )

        self.spritesheet_listbox = tk.Listbox(left_panel, height=4)
        self.spritesheet_listbox.pack(fill=tk.X, pady=2)
        self.spritesheet_listbox.insert(tk.END, "Kein Spritesheet geladen")
        self.spritesheet_listbox.bind("<<ListboxSelect>>", self.on_spritesheet_frame_select)

        preview_row = tk.Frame(left_panel, bg="#f4f4f4")
        preview_row.pack(fill=tk.X, pady=2)
        self.sheet_preview_canvas = tk.Canvas(
            preview_row, width=48, height=48, bg="#ffffff", highlightthickness=1, highlightbackground="#bbbbbb"
        )
        self.sheet_preview_canvas.pack(side=tk.LEFT)
        self.sheet_frame_info_label = tk.Label(
            preview_row, text="Kein Frame gewählt", justify=tk.LEFT, bg="#f4f4f4", wraplength=200
        )
        self.sheet_frame_info_label.pack(side=tk.LEFT, padx=6)

        tk.Button(
            left_panel,
            text="Spritesheet-Frame setzen",
            bg="#4CAF50",
            fg="white",
            command=self.activate_spritesheet_frame_tool,
        ).pack(fill=tk.X, pady=1)
        tk.Button(left_panel, text="Frame als Player Sprite", command=self.assign_frame_to_player).pack(fill=tk.X, pady=1)
        tk.Button(left_panel, text="Frame als Gegner Sprite", command=self.assign_frame_to_enemy).pack(fill=tk.X, pady=1)

        ttk.Separator(left_panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=6)
        tk.Label(left_panel, text="Projekt Status", font=("Arial", 10, "bold"), bg="#f4f4f4").pack(anchor="w")
        self.status_label = tk.Label(left_panel, text="", justify=tk.LEFT, bg="#f4f4f4", wraplength=280)
        self.status_label.pack(anchor="w", pady=4)

        right_panel = tk.Frame(main_pane, bg="#1e1e1e")
        main_pane.add(right_panel)

        self.editor_view = tk.Frame(right_panel, bg="#1e1e1e")
        self.editor_view.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(self.editor_view, bg="#2b2b2b", highlightthickness=0)
        hbar = tk.Scrollbar(self.editor_view, orient=tk.HORIZONTAL, command=self.canvas.xview)
        vbar = tk.Scrollbar(self.editor_view, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)

        hbar.pack(side=tk.BOTTOM, fill=tk.X)
        vbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas.bind("<Button-1>", self.on_canvas_click)
        self.canvas.bind("<B1-Motion>", self.on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_canvas_release)
        self.canvas.bind("<Button-3>", self.on_canvas_right_click)
        self.canvas.bind("<B3-Motion>", self.on_canvas_right_drag)

        self.test_view = tk.Frame(right_panel, bg="#141820")
        self.test_runner = BuildCanvasRunner(self.test_view, on_finished=self._on_canvas_test_finished)

    def _select_symbol(self, sym: str):
        self.selected_symbol = sym
        self.current_tool.set(f"SYM_{sym}")

    def populate_default_tiles(self):
        self.tile_listbox.delete(0, tk.END)
        for idx, (_, desc) in enumerate(self.STAGE_ELEMENT_KEYS):
            self.tile_listbox.insert(tk.END, f"Stage-Kachel {idx}: {desc}")
        self.tile_listbox.select_set(0)

    def on_stage_sheet_changed(self):
        self.project["active_stage_sheet"] = self.selected_stage_sheet.get()
        self.refresh_stage_ui()

    def on_stage_elem_select(self, event=None):
        sel = self.stage_elem_listbox.curselection()
        if sel:
            idx = sel[0]
            if 0 <= idx < len(self.STAGE_ELEMENT_KEYS):
                self.selected_stage_element = self.STAGE_ELEMENT_KEYS[idx][0]
                self.current_tool.set("STAGE_ELEM")
                self.refresh_stage_ui()

    def refresh_stage_ui(self):
        sheet_name = self.selected_stage_sheet.get()
        elem_key = self.selected_stage_element
        elem_desc = next((d for k, d in self.STAGE_ELEMENT_KEYS if k == elem_key), elem_key)
        self.stage_info_label.config(text=f"{sheet_name}\n-> {elem_desc}")

        self.stage_preview_canvas.delete("all")
        photo = (self.stage_themes_photos.get(sheet_name) or {}).get(elem_key)
        if photo is not None:
            self.stage_preview_canvas.create_image(24, 24, image=photo)
        else:
            self.stage_preview_canvas.create_text(24, 24, text="?", fill="#ffffff")

        self.tile_listbox.delete(0, tk.END)
        tile_list = self.stage_sheet_tile_photos.get(sheet_name) or []
        if tile_list:
            for idx in range(len(tile_list)):
                self.tile_listbox.insert(tk.END, f"{sheet_name} Kachel #{idx}")
        else:
            self.populate_default_tiles()

    def on_tile_select(self, event=None):
        sel = self.tile_listbox.curselection()
        if sel:
            self.selected_tile_id = sel[0]
            self.current_tool.set("TILE")

    def _infer_grid_cell_size(self, width: int, height: int) -> tuple[int, int]:
        if width <= 0 or height <= 0:
            return (MAX_SPRITE_W, MAX_SPRITE_H)
        if _PILImage is not None:
            try:
                gw, gh = _pil_guess_tile_size(width, height)
                return clamp_max_24x21(gw, gh)
            except Exception:
                pass
        return (MAX_SPRITE_W, MAX_SPRITE_H)

    def refresh_available_spritesheets(self):
        candidates: list[str] = []
        for p in list(self.project.get("spritesheets") or []) + list(self.project.get("tilesheets") or []):
            if p and os.path.isfile(p) and p not in candidates:
                candidates.append(p)
        for p in self._collect_giana_asset_files():
            low = os.path.basename(p).lower()
            if os.path.splitext(low)[1] in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
                if ("sheet" in low or low in GIANA_SHEETS_MAP) and p not in candidates:
                    candidates.append(p)

        self.sheet_combo["values"] = [os.path.basename(p) for p in candidates]
        self._sheet_path_by_label = {os.path.basename(p): p for p in candidates}

        current = self.project.get("spritesheet")
        if current and os.path.isfile(current):
            label = os.path.basename(current)
            if label in self._sheet_path_by_label:
                self.sheet_combo.set(label)
        elif candidates:
            self.project["spritesheet"] = candidates[0]
            self.sheet_combo.set(os.path.basename(candidates[0]))

    def on_sheet_combo_selected(self, event=None):
        label = self.sheet_combo.get()
        path = self._sheet_path_by_label.get(label)
        if path and os.path.isfile(path):
            self.project["spritesheet"] = path
            try:
                surf = fix_sprite_transparency(load_pygame_image_alpha(path), kind="enemy")
                fw, fh = self._infer_grid_cell_size(surf.get_width(), surf.get_height())
                self.sheet_fw_var.set(str(fw))
                self.sheet_fh_var.set(str(fh))
                self.slice_spritesheet(path, fw, fh)
            except Exception:
                pass

    def reslice_current_spritesheet(self):
        path = self.project.get("spritesheet")
        if not path or not os.path.isfile(path):
            messagebox.showwarning("Kein Spritesheet", "Bitte zuerst ein Spritesheet laden oder auswählen.")
            return
        try:
            fw = max(1, int(self.sheet_fw_var.get()))
            fh = max(1, int(self.sheet_fh_var.get()))
        except ValueError:
            fw, fh = MAX_SPRITE_W, MAX_SPRITE_H
        fw, fh = clamp_max_24x21(fw, fh)
        self.sheet_fw_var.set(str(fw))
        self.sheet_fh_var.set(str(fh))
        self.slice_spritesheet(path, fw, fh)

    def slice_spritesheet(self, path: str, frame_w: int = MAX_SPRITE_W, frame_h: int = MAX_SPRITE_H):
        frame_w, frame_h = clamp_max_24x21(frame_w, frame_h)
        sheet_out_dir = str(safe_mkdir(_Path(self.cache_dir) / "spritesheet_frames", self.app_root))
        self.spritesheet_frame_paths.clear()
        self.spritesheet_preview_tk_images.clear()
        self.spritesheet_listbox.delete(0, tk.END)

        mode_label, recut_surfs, (eff_w, eff_h) = recut_sheet_auto(path, frame_w, frame_h, mode_hint="sprite")
        self.project["spritesheet_frame_w"] = eff_w
        self.project["spritesheet_frame_h"] = eff_h
        self.sheet_fw_var.set(str(eff_w))
        self.sheet_fh_var.set(str(eff_h))

        base_name = os.path.splitext(os.path.basename(path))[0]
        for idx, cell in enumerate(recut_surfs):
            if not self._has_visible_pixels(cell):
                continue
            proc = process_sprite_or_tile_surface(
                cell, (MAX_SPRITE_W, MAX_SPRITE_H), trim=True, semi_transparent=False, keep_aspect=True, kind="enemy"
            )
            out_file = os.path.join(sheet_out_dir, f"{base_name}_frame_{idx:03d}.png")
            pygame.image.save(proc, out_file)
            frame_idx = len(self.spritesheet_frame_paths)
            self.spritesheet_frame_paths.append(out_file)
            self.spritesheet_listbox.insert(tk.END, f"Frame {frame_idx} [{mode_label}]")

        if self.spritesheet_frame_paths:
            self.selected_sheet_frame_id = 0
            self.spritesheet_listbox.select_set(0)
            self.update_spritesheet_frame_preview(0)
        else:
            self.spritesheet_listbox.insert(tk.END, "Keine sichtbaren Frames erkannt")
            self.sheet_frame_info_label.config(text="Keine Frames")

    def on_spritesheet_frame_select(self, event=None):
        sel = self.spritesheet_listbox.curselection()
        if sel:
            idx = sel[0]
            if 0 <= idx < len(self.spritesheet_frame_paths):
                self.selected_sheet_frame_id = idx
                self.update_spritesheet_frame_preview(idx)

    def update_spritesheet_frame_preview(self, idx: int):
        if not (0 <= idx < len(self.spritesheet_frame_paths)):
            return
        frame_path = self.spritesheet_frame_paths[idx]
        self.sheet_preview_canvas.delete("all")
        photo = self._get_canvas_photo("sheet_frame", frame_path, (MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=True)
        if photo is not None:
            self.spritesheet_preview_tk_images.append(photo)
            self.sheet_preview_canvas.create_image(24, 24, image=photo)
        self.sheet_frame_info_label.config(text=f"Frame {idx}\n{os.path.basename(frame_path)}")

    def activate_spritesheet_frame_tool(self):
        if not self.spritesheet_frame_paths:
            messagebox.showwarning("Kein Frame", "Bitte zuerst ein Spritesheet laden.")
            return
        self.current_tool.set("SS_TILE")
        self.update_status_label()

    def assign_frame_to_player(self):
        if not (0 <= self.selected_sheet_frame_id < len(self.spritesheet_frame_paths)):
            return
        frame_path = self.spritesheet_frame_paths[self.selected_sheet_frame_id]
        dest = os.path.join(self.assets_dir, "sprites", "player.png")
        safe_mkdir(_Path(dest).parent, self.app_root)
        shutil.copy2(frame_path, dest)
        self.project["sprites"]["player"] = dest
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()

    def assign_frame_to_enemy(self):
        if not (0 <= self.selected_sheet_frame_id < len(self.spritesheet_frame_paths)):
            return
        frame_path = self.spritesheet_frame_paths[self.selected_sheet_frame_id]
        dest = os.path.join(self.assets_dir, "sprites", "enemy.png")
        safe_mkdir(_Path(dest).parent, self.app_root)
        shutil.copy2(frame_path, dest)
        self.project["sprites"]["enemy"] = dest
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()

    def open_sheet_coords_dialog(self):
        def _on_save(p_coords, e_coords):
            self.project["player_sheet_coords"] = p_coords
            self.project["enemy_sheet_coords"] = e_coords
            self.canvas_sprite_cache.clear()
            self._integrate_named_giana_sheets()
            self.update_status_label()
            self.redraw_level()

        SheetCoordsDialog(self.root, self.project, _on_save)

    # ------------------------------------------------------------------ Animationen
    def open_animation_editor(self) -> None:
        """Einstellungen für Sprite- und Tile-Animationen (werden live ins laufende Spiel übernommen)."""
        anim = self.project.get("animations") or {}
        pl = anim.get("player") or {}
        tiles_cfg = anim.get("tiles") or {}
        win = tk.Toplevel(self.root)
        apply_maker_icon(win, self.assets_dir)
        win.title("Animationen (Sprites & Tiles)")
        win.geometry("720x640")
        win.transient(self.root)

        def lst(v, dflt):
            v = v if v else dflt
            return ",".join(str(x) for x in v)

        box = tk.LabelFrame(win, text="Spieler-Animation (Frame-Nummern aus Player.png, 0 = erstes Frame)")
        box.pack(fill=tk.X, padx=10, pady=8)
        v_run_r = tk.StringVar(value=lst(pl.get("run_right"), [1, 2, 3, 4]))
        v_run_l = tk.StringVar(value=lst(pl.get("run_left"), [1, 2, 3, 4]))
        v_idle = tk.StringVar(value=str(pl.get("idle", 0)))
        v_jump = tk.StringVar(value=str(pl.get("jump", 5)))
        v_fps = tk.StringVar(value=str(pl.get("fps", 10)))
        v_efps = tk.StringVar(value=str(anim.get("enemy_fps", 7)))
        rows = (
            ("Lauf-Frames rechts:", v_run_r), ("Lauf-Frames links:", v_run_l),
            ("Stand-Frame:", v_idle), ("Sprung-Frame:", v_jump),
            ("Lauf-Tempo (Bilder/s):", v_fps), ("Gegner-Tempo (Bilder/s):", v_efps),
        )
        for i, (lab, var) in enumerate(rows):
            tk.Label(box, text=lab, anchor="w").grid(row=i, column=0, sticky="w", padx=8, pady=2)
            tk.Entry(box, textvariable=var, width=22).grid(row=i, column=1, sticky="w", padx=8, pady=2)
        tk.Label(box, text="z. B. 1,2,3,4  (Sprung-/Stand-Frame bleiben beim Laufen unberührt)", fg="#455a64").grid(
            row=len(rows), column=0, columnspan=2, sticky="w", padx=8, pady=(0, 4)
        )

        tbox = tk.LabelFrame(win, text="Kachel-Animationen (aus den Tilesheets abgeleitet)")
        tbox.pack(fill=tk.X, padx=10, pady=4)
        tile_vars = {}
        for i, (key, label) in enumerate((("star", "Frage-/Sternblock glitzert"), ("gem", "Diamanten drehen sich"), ("water", "Wasser wellt (Stage 2)"))):
            cfgk = tiles_cfg.get(key) or {}
            on = tk.BooleanVar(value=bool(cfgk.get("on", True)))
            fps = tk.StringVar(value=str(cfgk.get("fps", {"star": 6, "gem": 8, "water": 6}[key])))
            tile_vars[key] = (on, fps)
            tk.Checkbutton(tbox, text=label, variable=on).grid(row=i, column=0, sticky="w", padx=8, pady=2)
            tk.Label(tbox, text="Bilder/s:").grid(row=i, column=1, padx=4)
            tk.Entry(tbox, textvariable=fps, width=6).grid(row=i, column=2, padx=4)

        cbox = tk.LabelFrame(win, text="Eigene Kachel-Animation (eine Zeile pro Kachel)")
        cbox.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
        tk.Label(
            cbox, justify="left", anchor="w", fg="#455a64",
            text="Format:  Zeichen ; Tilesheet ; Bilder/s ; x,y,w,h | x,y,w,h | ...\nBeispiel:  B ; stage_01.png ; 4 ; 344,24,24,16 | 368,24,24,16",
        ).pack(fill=tk.X, padx=8, pady=4)
        txt = tk.Text(cbox, height=6, font=("Consolas", 10))
        txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        for e in anim.get("custom_tiles") or []:
            try:
                fr = " | ".join(",".join(str(int(v)) for v in f) for f in e.get("frames") or [])
                txt.insert(tk.END, f"{e.get('char', '')} ; {e.get('sheet', 'stage_01.png')} ; {e.get('fps', 6)} ; {fr}\n")
            except Exception:
                pass

        def parse_ints(text_in: str, fallback):
            try:
                vals = [int(x) for x in text_in.replace(";", ",").split(",") if x.strip() != ""]
                return vals or list(fallback)
            except ValueError:
                raise ValueError(f"Ungültige Frame-Liste: '{text_in}'")

        def save():
            try:
                custom = []
                for ln_no, ln in enumerate(txt.get("1.0", tk.END).splitlines(), 1):
                    if not ln.strip():
                        continue
                    parts = [x.strip() for x in ln.split(";")]
                    if len(parts) < 4 or not parts[0]:
                        raise ValueError(f"Zeile {ln_no}: Format 'Zeichen ; Sheet ; fps ; x,y,w,h | ...'")
                    frames = []
                    for fr in parts[3].split("|"):
                        nums = [int(x) for x in fr.replace(" ", "").split(",") if x != ""]
                        if len(nums) != 4:
                            raise ValueError(f"Zeile {ln_no}: Frame '{fr.strip()}' braucht x,y,w,h")
                        frames.append(nums)
                    custom.append({"char": parts[0][0], "sheet": parts[1], "fps": float(parts[2]), "frames": frames})
                new_cfg = {
                    "player": {
                        "run_right": parse_ints(v_run_r.get(), [1, 2, 3, 4]),
                        "run_left": parse_ints(v_run_l.get(), [1, 2, 3, 4]),
                        "idle": int(v_idle.get()),
                        "jump": int(v_jump.get()),
                        "fps": max(1.0, float(v_fps.get())),
                    },
                    "enemy_fps": max(1.0, float(v_efps.get())),
                    "tiles": {k: {"on": bool(on.get()), "fps": max(1.0, float(f.get()))} for k, (on, f) in tile_vars.items()},
                    "custom_tiles": custom,
                }
            except ValueError as exc:
                messagebox.showerror("Animationen", str(exc), parent=win)
                return
            self.project["animations"] = new_cfg
            self.redraw_level()          # löst den Live-Sync zum laufenden Spiel aus
            win.destroy()

        def reset():
            self.project.pop("animations", None)
            self.redraw_level()
            win.destroy()

        btns = tk.Frame(win)
        btns.pack(fill=tk.X, padx=10, pady=8)
        tk.Button(btns, text="Speichern", width=14, command=save).pack(side=tk.RIGHT, padx=4)
        tk.Button(btns, text="Abbrechen", width=12, command=win.destroy).pack(side=tk.RIGHT, padx=4)
        tk.Button(btns, text="Standardwerte", width=14, command=reset).pack(side=tk.LEFT, padx=4)

    # ------------------------------------------------------------------ Mehrere Level
    def _levels_init(self, from_list: bool = False) -> None:
        """Stellt project['levels'] sicher. level_rows/level_name/level_theme spiegeln das aktive Level."""
        lv = self.project.get("levels")
        valid = isinstance(lv, list) and lv and all(isinstance(e, dict) and isinstance(e.get("rows"), list) for e in lv)
        if not valid:
            self.project["levels"] = [
                {
                    "name": str(self.project.get("level_name") or "Level 1"),
                    "rows": [str(r) for r in (self.project.get("level_rows") or self._default_rows())],
                    "theme": int(self.project.get("level_theme") or 0),
                }
            ]
            self.project["current_level"] = 0
            from_list = False
        try:
            cur = int(self.project.get("current_level") or 0)
        except (TypeError, ValueError):
            cur = 0
        cur = max(0, min(cur, len(self.project["levels"]) - 1))
        self.project["current_level"] = cur
        if from_list or valid:
            entry = self.project["levels"][cur]
            self.project["level_rows"] = [str(r) for r in entry["rows"]]
            self.project["level_name"] = str(entry.get("name") or f"Level {cur + 1}")
            self.project["level_theme"] = int(entry.get("theme") or 0)
        self._refresh_level_ui()

    def _commit_active_level(self) -> None:
        """Schreibt das aktuell bearbeitete Level zurück in project['levels']."""
        lv = self.project.get("levels")
        if not isinstance(lv, list) or not lv:
            self._levels_init()
            lv = self.project["levels"]
        cur = max(0, min(int(self.project.get("current_level") or 0), len(lv) - 1))
        lv[cur] = {
            "name": str(self.project.get("level_name") or f"Level {cur + 1}"),
            "rows": [str(r) for r in (self.project.get("level_rows") or [])],
            "theme": int(self.project.get("level_theme") or 0),
        }

    def _activate_level(self, idx: int) -> None:
        self._commit_active_level()
        lv = self.project["levels"]
        idx = max(0, min(idx, len(lv) - 1))
        self.project["current_level"] = idx
        entry = lv[idx]
        self.project["level_rows"] = [str(r) for r in entry["rows"]]
        self.project["level_name"] = str(entry.get("name") or f"Level {idx + 1}")
        self.project["level_theme"] = int(entry.get("theme") or 0)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._refresh_level_ui()
        self.redraw_level()

    def _refresh_level_ui(self) -> None:
        combo = getattr(self, "level_combo", None)
        if combo is None:
            return
        lv = self.project.get("levels") or []
        cur = int(self.project.get("current_level") or 0)
        names = [f"{i + 1}: {e.get('name') or 'Level'}" for i, e in enumerate(lv)]
        # aktives Level: Anzeigename aus dem Spiegel
        if 0 <= cur < len(names):
            names[cur] = f"{cur + 1}: {self.project.get('level_name') or 'Level'}"
        combo["values"] = names
        if names:
            combo.current(max(0, min(cur, len(names) - 1)))
        theme_var = getattr(self, "level_theme_var", None)
        if theme_var is not None:
            theme_var.set(LEVEL_THEME_LABELS[1 if int(self.project.get("level_theme") or 0) else 0])
        info = getattr(self, "level_info_label", None)
        if info is not None:
            info.config(text=f"{len(lv)} Level")

    def on_level_selected(self, event=None) -> None:
        combo = getattr(self, "level_combo", None)
        if combo is None:
            return
        idx = combo.current()
        if idx >= 0 and idx != int(self.project.get("current_level") or 0):
            self._activate_level(idx)

    def on_level_theme_selected(self, event=None) -> None:
        self.project["level_theme"] = 1 if self.level_theme_var.get() == LEVEL_THEME_LABELS[1] else 0
        self._commit_active_level()
        self.redraw_level()

    def level_add(self, duplicate: bool = False) -> None:
        self._commit_active_level()
        lv = self.project["levels"]
        cur = int(self.project.get("current_level") or 0)
        if duplicate:
            src = copy.deepcopy(lv[cur])
            src["name"] = f"{src.get('name') or 'Level'} Kopie"
            new_entry = src
        else:
            rows = self._default_rows()
            new_entry = {"name": f"Level {len(lv) + 1}", "rows": [str(r) for r in rows], "theme": int(self.project.get("level_theme") or 0)}
        lv.insert(cur + 1, new_entry)
        self._activate_level(cur + 1)

    def level_rename(self) -> None:
        name = simpledialog.askstring("Level umbenennen", "Name des Levels:", initialvalue=str(self.project.get("level_name") or ""), parent=self.root)
        if name and name.strip():
            self.project["level_name"] = name.strip()
            self._commit_active_level()
            self._refresh_level_ui()
            self.redraw_level()

    def level_delete(self) -> None:
        lv = self.project["levels"]
        if len(lv) <= 1:
            messagebox.showinfo("Level löschen", "Das letzte Level kann nicht gelöscht werden.")
            return
        cur = int(self.project.get("current_level") or 0)
        if not messagebox.askyesno("Level löschen", f"Level '{self.project.get('level_name')}' wirklich löschen?"):
            return
        del lv[cur]
        self.project["current_level"] = max(0, min(cur, len(lv) - 1))
        self._activate_level_without_commit(self.project["current_level"])

    def _activate_level_without_commit(self, idx: int) -> None:
        lv = self.project["levels"]
        idx = max(0, min(idx, len(lv) - 1))
        self.project["current_level"] = idx
        entry = lv[idx]
        self.project["level_rows"] = [str(r) for r in entry["rows"]]
        self.project["level_name"] = str(entry.get("name") or f"Level {idx + 1}")
        self.project["level_theme"] = int(entry.get("theme") or 0)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._refresh_level_ui()
        self.redraw_level()

    def level_move(self, delta: int) -> None:
        self._commit_active_level()
        lv = self.project["levels"]
        cur = int(self.project.get("current_level") or 0)
        new = cur + delta
        if not (0 <= new < len(lv)):
            return
        lv[cur], lv[new] = lv[new], lv[cur]
        self.project["current_level"] = new
        self._refresh_level_ui()
        self.redraw_level()

    # ------------------------------------------------------------------ Live-Sync zum laufenden Spiel
    def _schedule_live_sync(self) -> None:
        if not self._is_test_running():
            return
        job = getattr(self, "_live_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        self._live_job = self.root.after(350, self._live_sync)

    def _live_sync(self) -> None:
        """Schreibt Level-Änderungen sofort in den Testordner; das laufende Spiel lädt sie automatisch nach."""
        self._live_job = None
        if not self._is_test_running():
            return
        try:
            self._commit_active_level()
            target = self.test_build_dir
            tmp_path = os.path.join(target, "project_data.json.tmp")
            final_path = os.path.join(target, "project_data.json")
            payload = self._project_payload()
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, final_path)
            self._write_level_txt(target)
        except Exception:
            pass

    def init_new_project_data(self, *args, **kwargs):
        self._init_new_project_data_base(*args, **kwargs)
        self._levels_init()

    def push_undo(self):
        snap = {
            "rows": [row[:] for row in self.project["level_rows"]],
            "sheet_tiles": copy.deepcopy(self.project.get("sheet_tiles") or {}),
        }
        self.undo_stack.append(snap)
        if len(self.undo_stack) > 50:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return
        cur = {
            "rows": [row[:] for row in self.project["level_rows"]],
            "sheet_tiles": copy.deepcopy(self.project.get("sheet_tiles") or {}),
        }
        self.redo_stack.append(cur)
        snap = self.undo_stack.pop()
        self.project["level_rows"] = snap["rows"]
        self.project["sheet_tiles"] = snap["sheet_tiles"]
        self.redraw_level()

    def redo(self):
        if not self.redo_stack:
            return
        cur = {
            "rows": [row[:] for row in self.project["level_rows"]],
            "sheet_tiles": copy.deepcopy(self.project.get("sheet_tiles") or {}),
        }
        self.undo_stack.append(cur)
        snap = self.redo_stack.pop()
        self.project["level_rows"] = snap["rows"]
        self.project["sheet_tiles"] = snap["sheet_tiles"]
        self.redraw_level()

    def _canvas_to_cell(self, event) -> tuple[int, int] | None:
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        gx = int(cx // TILE_SIZE)
        gy = int(cy // TILE_SIZE)
        rows = self.project["level_rows"]
        if 0 <= gy < len(rows) and 0 <= gx < len(rows[gy]):
            return (gx, gy)
        return None

    def _apply_tool_at(self, gx: int, gy: int):
        rows = [list(r) for r in self.project["level_rows"]]
        sheet_tiles = self.project.setdefault("sheet_tiles", {})
        coord_key = f"{gx},{gy}"
        tool = self.current_tool.get()

        if tool == "ERASE":
            rows[gy][gx] = " "
            sheet_tiles.pop(coord_key, None)
        elif tool.startswith("SYM_"):
            sym = tool[4:]
            if sym == "P":
                for r_i in range(len(rows)):
                    for c_i in range(len(rows[r_i])):
                        if rows[r_i][c_i] == "P":
                            rows[r_i][c_i] = " "
            rows[gy][gx] = sym
            sheet_tiles.pop(coord_key, None)
        elif tool == "STAGE_ELEM":
            sheet_name = self.selected_stage_sheet.get()
            elem = self.selected_stage_element
            sym_map = {
                "ground": "#",
                "brick": "B",
                "star": "?",
                "stair": "S",
                "pipe_top": "T",
                "pipe_bot": "T",
                "cave": "G",
                "bush_0": "b",
                "bush_1": "b",
                "water": "W",
            }
            rows[gy][gx] = sym_map.get(elem, "#")
            if elem == "water":
                sheet_tiles.pop(coord_key, None)
            else:
                sheet_tiles[coord_key] = f"{sheet_name}:{elem}"
        elif tool == "TILE":
            sheet_name = self.selected_stage_sheet.get()
            tile_list = self.stage_sheet_tile_photos.get(sheet_name) or []
            if tile_list:
                idx = self.selected_tile_id % len(tile_list)
                sheet_tiles[coord_key] = f"{sheet_name}:grid:{idx}"
                if rows[gy][gx] == " ":
                    rows[gy][gx] = "#"
            else:
                elem = self.STAGE_ELEMENT_KEYS[self.selected_tile_id % len(self.STAGE_ELEMENT_KEYS)][0]
                sheet_tiles[coord_key] = f"{sheet_name}:{elem}"
        elif tool == "SS_TILE":
            if 0 <= self.selected_sheet_frame_id < len(self.spritesheet_frame_paths):
                sheet_tiles[coord_key] = self.spritesheet_frame_paths[self.selected_sheet_frame_id]
                if rows[gy][gx] == " ":
                    rows[gy][gx] = "E"

        self.project["level_rows"] = ["".join(r) for r in rows]

    def on_canvas_click(self, event):
        cell = self._canvas_to_cell(event)
        if not cell:
            return
        self.push_undo()
        self._last_drag_cell = cell
        self._apply_tool_at(*cell)
        self.redraw_level()

    def on_canvas_drag(self, event):
        cell = self._canvas_to_cell(event)
        if not cell or cell == self._last_drag_cell:
            return
        self._last_drag_cell = cell
        self._apply_tool_at(*cell)
        self.redraw_level()

    def on_canvas_release(self, event):
        self._last_drag_cell = None

    def on_canvas_right_click(self, event):
        cell = self._canvas_to_cell(event)
        if not cell:
            return
        self.push_undo()
        gx, gy = cell
        rows = [list(r) for r in self.project["level_rows"]]
        rows[gy][gx] = " "
        self.project["level_rows"] = ["".join(r) for r in rows]
        (self.project.get("sheet_tiles") or {}).pop(f"{gx},{gy}", None)
        self.redraw_level()

    def on_canvas_right_drag(self, event):
        self.on_canvas_right_click(event)

    def redraw_level(self):
        self._redraw_level_impl()
        try:
            self._schedule_live_sync()
        except Exception:
            pass

    def _redraw_level_impl(self):
        rows = self.project["level_rows"]
        h = len(rows)
        w = max((len(r) for r in rows), default=GRID_W)
        total_w = w * TILE_SIZE
        total_h = h * TILE_SIZE
        self.canvas.configure(scrollregion=(0, 0, total_w, total_h))
        self.canvas.delete("all")

        sheet_tiles = self.project.get("sheet_tiles") or {}
        sprites = self.project.get("sprites") or {}

        for gy in range(h):
            row = rows[gy]
            for gx in range(w):
                ch = row[gx] if gx < len(row) else " "
                x0, y0 = gx * TILE_SIZE, gy * TILE_SIZE
                x1, y1 = x0 + TILE_SIZE, y0 + TILE_SIZE

                self.canvas.create_rectangle(x0, y0, x1, y1, fill="#242936", outline="#32394a")

                st_val = sheet_tiles.get(f"{gx},{gy}")
                drawn_photo = False
                if isinstance(st_val, str):
                    if ":" in st_val and not os.path.isfile(st_val):
                        parts = st_val.split(":")
                        s_name = parts[0]
                        if len(parts) >= 3 and parts[1] == "grid":
                            try:
                                g_idx = int(parts[2])
                                g_list = self.stage_sheet_tile_photos.get(s_name) or []
                                if 0 <= g_idx < len(g_list):
                                    self.canvas.create_image(x0 + TILE_SIZE // 2, y0 + TILE_SIZE // 2, image=g_list[g_idx])
                                    drawn_photo = True
                            except ValueError:
                                pass
                        else:
                            e_key = parts[1]
                            photo = (self.stage_themes_photos.get(s_name) or {}).get(e_key)
                            if photo is not None:
                                self.canvas.create_image(x0 + TILE_SIZE // 2, y0 + TILE_SIZE // 2, image=photo)
                                drawn_photo = True
                    elif os.path.isfile(st_val):
                        photo = self._get_canvas_photo("ss_tile", st_val, (MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=True)
                        if photo is not None:
                            self.canvas.create_image(x0 + TILE_SIZE // 2, y1, image=photo, anchor="s")
                            drawn_photo = True

                if drawn_photo:
                    continue

                if ch == " ":
                    continue

                if ch == "W":
                    w_phs = (self.stage_themes_photos.get(self.selected_stage_sheet.get()) or self.stage_themes_photos.get("stage_01.png") or {})
                    above_w = gy > 0 and str(rows[gy - 1][gx]) == "W"
                    w_photo = w_phs.get("water_body" if above_w else "water")
                    if w_photo is not None:
                        self.canvas.create_image(x0, y0, image=w_photo, anchor="nw")
                    else:
                        self.canvas.create_rectangle(x0, y0, x1, y1, fill="#0000ee", outline="")
                    continue

                sprite_key = None
                if ch == "#":
                    sprite_key = "dirt"
                elif ch == "=":
                    sprite_key = "plank"
                elif ch == "o":
                    sprite_key = "coin"
                elif ch == "P":
                    sprite_key = "player"
                elif ch == "E":
                    sprite_key = "enemy"

                photo = None
                if sprite_key and sprites.get(sprite_key):
                    photo = self._get_canvas_photo(sprite_key, sprites[sprite_key], (MAX_SPRITE_W, MAX_SPRITE_H))
                elif ch in ("#", "B", "?", "!", "$", "S", "U", "T", "G", "b"):
                    e_map = {
                        "#": "ground",
                        "B": "brick",
                        "?": "star",
                        "!": "star",
                        "$": "star",
                        "S": "stair",
                        "U": "stair",
                        "T": "pipe_top",
                        "G": "cave",
                        "b": "bush_0",
                    }
                    photo = (self.stage_themes_photos.get("stage_01.png") or {}).get(e_map.get(ch, "ground"))

                if photo is not None:
                    # unten bündig: 24x21-Sprites (Spieler, Gegner, Büsche ...) stehen ohne Lücke auf dem Boden
                    self.canvas.create_image(x0 + TILE_SIZE // 2, y1, image=photo, anchor="s")
                else:
                    color_map = {
                        "#": "#8d6e63",
                        "=": "#a1887f",
                        "o": "#ffd54f",
                        "P": "#4fc3f7",
                        "E": "#ef5350",
                        "G": "#66bb6a",
                        "M": "#ffb74d",
                        "V": "#ba68c8",
                    }
                    self.canvas.create_rectangle(x0 + 2, y0 + 2, x1 - 2, y1, fill=color_map.get(ch, "#90a4ae"))
                    self.canvas.create_text(x0 + TILE_SIZE // 2, y0 + TILE_SIZE // 2, text=ch, fill="#111111", font=("Consolas", 10, "bold"))

    def update_status_label(self):
        pad_txt = ", ".join(self.connected_gamepads) if self.connected_gamepads else "Keines"
        mode_txt = "TESTLAUF" if self._is_test_running() else "EDITOR"
        proj_name = os.path.basename(self.project_file) if self.project_file else "Ungespeichert"
        info = (
            f"Modus: {mode_txt}\n"
            f"Projekt: {proj_name}\n"
            f"Titel: {self.project.get('title')}\n"
            f"Autor: {self.project.get('author')}\n"
            f"Gamepad: {pad_txt}\n"
            f"Assets: {self.assets_dir}"
        )
        self.status_label.config(text=info)
        if hasattr(self, "mode_toggle_btn"):
            if self._is_test_running():
                self.mode_toggle_btn.config(text="■ TESTLAUF STOPPEN", bg="#d32f2f")
            else:
                self.mode_toggle_btn.config(text="▶ TESTLAUF STARTEN", bg="#2196F3")

    def new_project(self):
        def _confirm(title, author):
            self.project_file = None
            self.init_new_project_data(title=title, author=author)
            self.canvas_sprite_cache.clear()
            self._auto_load_giana_assets_on_startup()
            self._build_all_stage_canvas_assets()
            self.refresh_stage_ui()
            self.refresh_available_spritesheets()
            self.update_status_label()
            self.redraw_level()

        NewProjectDialog(self.root, _confirm)

    def load_project(self):
        path = filedialog.askopenfilename(
            title="Projekt laden",
            initialdir=str(self.app_root),
            filetypes=[("JSON Projekt", "*.json"), ("Alle Dateien", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            base = copy.deepcopy(self.project)
            _deep_merge_dict(base, loaded if isinstance(loaded, dict) else {})
            self.project = base
            self.project_file = path
            self._levels_init(from_list=True)
            self.canvas_sprite_cache.clear()
            self._build_all_stage_canvas_assets()
            self.refresh_stage_ui()
            self.refresh_available_spritesheets()
            self.update_status_label()
            self.redraw_level()
        except Exception as exc:
            messagebox.showerror("Ladefehler", f"Projekt konnte nicht geladen werden:\n{exc}")

    def save_project(self):
        if not self.project_file:
            return self.save_project_as()
        try:
            self._commit_active_level()
            safe_mkdir(_Path(self.project_file).parent, self.app_root)
            with open(self.project_file, "w", encoding="utf-8") as f:
                json.dump(self.project, f, indent=2, ensure_ascii=False)
            self.update_status_label()
        except Exception as exc:
            messagebox.showerror("Speicherfehler", f"Projekt konnte nicht gespeichert werden:\n{exc}")

    def save_project_as(self):
        path = filedialog.asksaveasfilename(
            title="Projekt speichern unter",
            initialdir=str(self.app_root),
            defaultextension=".json",
            filetypes=[("JSON Projekt", "*.json"), ("Alle Dateien", "*.*")],
        )
        if not path:
            return
        self.project_file = path
        self.save_project()

    def import_ascii_level(self):
        path = filedialog.askopenfilename(
            title="ASCII-Level importieren",
            initialdir=self.levels_dir,
            filetypes=[("Text-Level", "*.txt"), ("Alle Dateien", "*.*")],
        )
        if not path:
            return
        try:
            lines = [ln.rstrip("\r\n") for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln != ""]
            if not lines:
                raise ValueError("Leere Level-Datei.")
            self.push_undo()
            self.project["level_rows"] = lines
            self.project["level_name"] = Path(path).stem
            stem_l = Path(path).stem.lower().replace("-", "_")
            # Stage-02-Level erhalten automatisch die Stage-02-Optik (rote Ziegel, Wasser)
            self.project["level_theme"] = 1 if ("stage_02" in stem_l or "stage02" in stem_l) else 0
            self._commit_active_level()
            self._refresh_level_ui()
            self.redraw_level()
        except Exception as exc:
            messagebox.showerror("Importfehler", f"Level konnte nicht importiert werden:\n{exc}")

    def export_ascii_level(self):
        path = filedialog.asksaveasfilename(
            title="ASCII-Level exportieren",
            initialdir=self.levels_dir,
            defaultextension=".txt",
            filetypes=[("Text-Level", "*.txt"), ("Alle Dateien", "*.*")],
        )
        if not path:
            return
        try:
            safe_mkdir(_Path(path).parent, self.app_root)
            Path(path).write_text("\n".join(self.project["level_rows"]) + "\n", encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("Exportfehler", f"Level konnte nicht exportiert werden:\n{exc}")

    def open_player_editor(self):
        dest = os.path.join(self.assets_dir, "sprites", "player.png")

        def _cb(saved_path):
            self.project["sprites"]["player"] = saved_path
            self.canvas_sprite_cache.clear()
            self.redraw_level()

        SpriteEditorWindow(self.root, "Player Sprite Editor (max 24x21)", dest, _cb)

    def open_enemy_editor(self):
        dest = os.path.join(self.assets_dir, "sprites", "enemy.png")

        def _cb(saved_path):
            self.project["sprites"]["enemy"] = saved_path
            self.canvas_sprite_cache.clear()
            self.redraw_level()

        SpriteEditorWindow(self.root, "Gegner Sprite Editor (max 24x21)", dest, _cb)

    def load_player_sprite(self):
        path = filedialog.askopenfilename(title="Player Sprite / Player.png laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        low = os.path.basename(path).lower()
        if "player" in low or "giana_sisters" in low:
            dest = os.path.join(self.assets_dir, os.path.basename(path))
            safe_mkdir(_Path(dest).parent, self.app_root)
            shutil.copy2(path, dest)
            self.project["giana_sheets"][os.path.basename(path)] = dest
            frames = self._extract_player_sheet_coords(dest)
            if frames:
                self.project["sprites"]["player"] = frames[0]
        else:
            dest = os.path.join(self.assets_dir, "sprites", "player.png")
            surf = process_sprite_or_tile_surface(
                load_pygame_image_alpha(path), PLAYER_SPRITE_SIZE, trim=True, kind="player"
            )
            safe_mkdir(_Path(dest).parent, self.app_root)
            pygame.image.save(surf, dest)
            self.project["sprites"]["player"] = dest
        self.canvas_sprite_cache.clear()
        self.redraw_level()

    def load_enemy_sprite(self):
        path = filedialog.askopenfilename(title="Gegner Sprite / Enemies.png laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        low = os.path.basename(path).lower()
        if "enemies" in low:
            dest = os.path.join(self.assets_dir, os.path.basename(path))
            safe_mkdir(_Path(dest).parent, self.app_root)
            shutil.copy2(path, dest)
            self.project["giana_sheets"]["enemies.png"] = dest
            frames = self._extract_enemies_sheet_coords(dest)
            if frames:
                self.project["sprites"]["enemy"] = frames[0]
        else:
            dest = os.path.join(self.assets_dir, "sprites", "enemy.png")
            surf = process_sprite_or_tile_surface(
                load_pygame_image_alpha(path), ENEMY_SPRITE_SIZE, trim=True, kind="enemy"
            )
            safe_mkdir(_Path(dest).parent, self.app_root)
            pygame.image.save(surf, dest)
            self.project["sprites"]["enemy"] = dest
        self.canvas_sprite_cache.clear()
        self.redraw_level()

    def load_tile_sprite(self):
        path = filedialog.askopenfilename(title="Tile Sprite laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        dest = os.path.join(self.assets_dir, "tiles", "dirt.png")
        surf = process_sprite_or_tile_surface(
            load_pygame_image_alpha(path), DIRT_TILE_SIZE, trim=False, keep_aspect=False, kind="tile"
        )
        safe_mkdir(_Path(dest).parent, self.app_root)
        pygame.image.save(surf, dest)
        self.project["sprites"]["dirt"] = dest
        self.canvas_sprite_cache.clear()
        self.redraw_level()

    def slice_tilesheet(self, path: str):
        base_name = os.path.basename(path).lower()
        if base_name in STAGE_SHEET_SPECS:
            self.project["giana_sheets"][base_name] = path
            self.selected_stage_sheet.set(base_name)
            self.project["active_stage_sheet"] = base_name
            self._build_all_stage_canvas_assets()
            self.refresh_stage_ui()
            self.redraw_level()

    def load_spritesheet(self):
        path = filedialog.askopenfilename(title="Spritesheet laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        dest = os.path.join(self.assets_dir, os.path.basename(path))
        safe_mkdir(_Path(dest).parent, self.app_root)
        shutil.copy2(path, dest)
        sheets = list(self.project.get("spritesheets") or [])
        if dest not in sheets:
            sheets.append(dest)
        self.project["spritesheets"] = sheets
        self.project["spritesheet"] = dest
        self.refresh_available_spritesheets()
        surf = fix_sprite_transparency(load_pygame_image_alpha(dest), kind="enemy")
        fw, fh = self._infer_grid_cell_size(surf.get_width(), surf.get_height())
        self.sheet_fw_var.set(str(fw))
        self.sheet_fh_var.set(str(fh))
        self.slice_spritesheet(dest, fw, fh)

    def load_tilesheet(self):
        path = filedialog.askopenfilename(title="Tilesheet / Stage_01 / Stage_02 laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        dest = os.path.join(self.assets_dir, os.path.basename(path))
        safe_mkdir(_Path(dest).parent, self.app_root)
        shutil.copy2(path, dest)
        sheets = list(self.project.get("tilesheets") or [])
        if dest not in sheets:
            sheets.append(dest)
        self.project["tilesheets"] = sheets
        self.project["tilesheet"] = dest
        self.slice_tilesheet(dest)

    def edit_title_screen(self):
        path = filedialog.askopenfilename(title="Title Screen Hintergrundbild wählen", filetypes=IMAGE_FILETYPES)
        if path:
            self.project["screens"]["title_bg"] = path
            self.update_status_label()

    def edit_gameover_screen(self):
        path = filedialog.askopenfilename(title="Gameover Screen Hintergrundbild wählen", filetypes=IMAGE_FILETYPES)
        if path:
            self.project["screens"]["gameover_bg"] = path
            self.update_status_label()

    def edit_options_screen(self):
        opts = self.project["screens"]["options"]
        opts["muted"] = not bool(opts.get("muted", False))
        messagebox.showinfo("Optionen", f"Audio Mute ist jetzt: {'AN' if opts['muted'] else 'AUS'}")

    # ------------------------------------------------------------------ Audio (Musik & Sounds importieren)
    AUDIO_EXTS = (".wav", ".mp3", ".ogg")
    SOUND_EVENTS = (
        ("jump", "Sprung"),
        ("coin", "Diamant / Münze"),
        ("stomp", "Gegner besiegt"),
        ("hurt", "Treffer / Tod"),
        ("win", "Level geschafft"),
        ("gameover", "Game Over"),
        ("land", "Landung / Feuerball"),
    )
    SOUND_GUESS = {
        "jump": ("jump", "sprung", "hop"),
        "coin": ("coin", "gem", "diamond", "muenze", "münze", "pickup", "collect"),
        "stomp": ("stomp", "kill", "squash", "enemy", "gegner"),
        "hurt": ("hurt", "damage", "die", "death", "dead", "ouch", "tod"),
        "win": ("win", "clear", "victory", "fanfare", "complete", "geschafft"),
        "gameover": ("gameover", "game_over", "lose", "lost"),
        "land": ("land", "fire", "shot", "shoot", "bump", "thud", "schuss"),
    }

    def _audio_cfg(self) -> dict:
        cfg = self.project.setdefault("audio", {})
        cfg.setdefault("bgm", None)
        cfg.setdefault("jump_sfx", None)
        if not isinstance(cfg.get("music"), list):
            cfg["music"] = []
        if not isinstance(cfg.get("sounds"), dict):
            cfg["sounds"] = {}
        return cfg

    def _copy_audio(self, src: str, prefix: str) -> str | None:
        """Kopiert eine wav/mp3/ogg-Datei nach giana_assets/sounds und liefert den relativen Pfad."""
        ext = os.path.splitext(src)[1].lower()
        if ext not in self.AUDIO_EXTS or not os.path.isfile(src):
            return None
        sounds_dir = os.path.join(self.assets_dir, "sounds")
        safe_mkdir(_Path(sounds_dir), self.app_root)
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(src))
        name = f"{prefix}_{base}"
        dest = os.path.join(sounds_dir, name)
        n = 1
        while os.path.exists(dest) and os.path.getsize(dest) != os.path.getsize(src):
            stem, e2 = os.path.splitext(f"{prefix}_{base}")
            dest = os.path.join(sounds_dir, f"{stem}_{n}{e2}")
            n += 1
        if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(dest)):
            shutil.copy2(src, dest)
        return f"{GIANA_ASSETS_DIRNAME}/sounds/{os.path.basename(dest)}"

    def _abs_audio(self, rel: str) -> str:
        if os.path.isfile(rel):
            return rel
        return os.path.join(str(self.app_root), rel.replace("/", os.sep))

    def _preview_audio(self, rel: str) -> None:
        path = self._abs_audio(rel)
        try:
            pygame.mixer.stop()
            pygame.mixer.music.stop()
        except pygame.error:
            pass
        try:
            pygame.mixer.Sound(path).play()
            return
        except pygame.error:
            pass
        try:
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
        except pygame.error as exc:
            messagebox.showerror("Vorhören", f"Datei konnte nicht abgespielt werden:\n{exc}")

    def import_music(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Musik importieren (mehrere Dateien möglich)",
            filetypes=[("Audio (wav, mp3, ogg)", "*.wav *.mp3 *.ogg"), ("Alle Dateien", "*.*")],
        )
        if not paths:
            return
        cfg = self._audio_cfg()
        added, skipped = 0, []
        for src in paths:
            rel = self._copy_audio(src, "music")
            if rel is None:
                skipped.append(os.path.basename(src))
                continue
            if rel not in cfg["music"]:
                cfg["music"].append(rel)
                added += 1
        if cfg["music"]:
            cfg["bgm"] = cfg["music"][0]
        self.update_status_label()
        if skipped:
            messagebox.showwarning("Musik importieren", "Nicht unterstützt (nur wav, mp3, ogg):\n" + "\n".join(skipped))
        if added:
            self.manage_music()

    def manage_music(self) -> None:
        """Musikliste: Level 1 spielt Titel 1, Level 2 Titel 2 usw. (bei weniger Titeln von vorn)."""
        cfg = self._audio_cfg()
        win = tk.Toplevel(self.root)
        apply_maker_icon(win, self.assets_dir)
        win.title("Musikliste (ein Titel pro Level)")
        win.geometry("560x420")
        win.transient(self.root)
        tk.Label(win, text="Reihenfolge = Level 1, Level 2, ... (danach wieder von vorn)", anchor="w").pack(fill=tk.X, padx=10, pady=(10, 4))
        lb = tk.Listbox(win, selectmode=tk.SINGLE, font=("Consolas", 10), activestyle="dotbox")
        lb.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)

        def refill(sel: int | None = None) -> None:
            lb.delete(0, tk.END)
            for i, rel in enumerate(cfg["music"], 1):
                lb.insert(tk.END, f"{i}.  {os.path.basename(rel)}")
            if sel is not None and cfg["music"]:
                sel = max(0, min(sel, len(cfg["music"]) - 1))
                lb.selection_set(sel)
                lb.see(sel)
            cfg["bgm"] = cfg["music"][0] if cfg["music"] else None
            self.update_status_label()

        def cur() -> int | None:
            sel = lb.curselection()
            return sel[0] if sel else None

        def move(d: int) -> None:
            i = cur()
            if i is None or not (0 <= i + d < len(cfg["music"])):
                return
            cfg["music"][i], cfg["music"][i + d] = cfg["music"][i + d], cfg["music"][i]
            refill(i + d)

        def remove() -> None:
            i = cur()
            if i is None:
                return
            del cfg["music"][i]
            refill(i)

        def add_more() -> None:
            paths = filedialog.askopenfilenames(
                title="Weitere Musik hinzufügen", parent=win,
                filetypes=[("Audio (wav, mp3, ogg)", "*.wav *.mp3 *.ogg"), ("Alle Dateien", "*.*")],
            )
            for src in paths:
                rel = self._copy_audio(src, "music")
                if rel and rel not in cfg["music"]:
                    cfg["music"].append(rel)
            refill(len(cfg["music"]) - 1)

        def preview() -> None:
            i = cur()
            if i is not None:
                self._preview_audio(cfg["music"][i])

        btns = tk.Frame(win)
        btns.pack(fill=tk.X, padx=10, pady=8)
        for txt, cmd in (("▲", lambda: move(-1)), ("▼", lambda: move(1)), ("Vorhören", preview), ("Hinzufügen...", add_more), ("Entfernen", remove)):
            tk.Button(btns, text=txt, command=cmd, width=12 if len(txt) > 2 else 4).pack(side=tk.LEFT, padx=3)
        tk.Button(btns, text="Fertig", width=10, command=win.destroy).pack(side=tk.RIGHT, padx=3)
        refill(0)

    def import_sound(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Sounds importieren (mehrere Dateien möglich)",
            filetypes=[("Audio (wav, mp3, ogg)", "*.wav *.mp3 *.ogg"), ("Alle Dateien", "*.*")],
        )
        if not paths:
            return
        rels, skipped = [], []
        for src in paths:
            rel = self._copy_audio(src, "sfx")
            (rels if rel else skipped).append(rel or os.path.basename(src))
        if skipped:
            messagebox.showwarning("Sound importieren", "Nicht unterstützt (nur wav, mp3, ogg):\n" + "\n".join(skipped))
        if rels:
            self.assign_sounds(rels)

    def assign_sounds(self, files: list[str] | None = None) -> None:
        """Ordnet importierten Sounds Spiel-Ereignissen zu (Sprung, Münze, Treffer ...)."""
        cfg = self._audio_cfg()
        if files is None:
            sdir = os.path.join(self.assets_dir, "sounds")
            files = [f"{GIANA_ASSETS_DIRNAME}/sounds/{f}" for f in sorted(os.listdir(sdir)) if f.startswith("sfx_")] if os.path.isdir(sdir) else []
        if not files:
            messagebox.showinfo("Sounds zuordnen", "Es sind noch keine Sounds importiert (Audio → Sound importieren).")
            return
        none_label = "(nicht zuordnen)"
        labels = [none_label] + [f"{key} - {lab}" for key, lab in self.SOUND_EVENTS]
        key_by_label = {f"{key} - {lab}": key for key, lab in self.SOUND_EVENTS}
        current = {v: k for k, v in (cfg.get("sounds") or {}).items()}

        win = tk.Toplevel(self.root)
        apply_maker_icon(win, self.assets_dir)
        win.title("Sounds zuordnen")
        win.geometry("640x%d" % min(620, 130 + 36 * len(files)))
        win.transient(self.root)
        tk.Label(win, text="Welcher Sound gehört zu welchem Ereignis?", anchor="w").pack(fill=tk.X, padx=10, pady=(10, 4))
        body = tk.Frame(win)
        body.pack(fill=tk.BOTH, expand=True, padx=10)
        combos: list[tuple[str, ttk.Combobox]] = []
        for i, rel in enumerate(files):
            tk.Label(body, text=os.path.basename(rel), anchor="w", width=34).grid(row=i, column=0, sticky="w", pady=2)
            cb = ttk.Combobox(body, state="readonly", values=labels, width=26)
            pre = current.get(rel)
            if not pre:
                low = os.path.basename(rel).lower()
                pre = next((ev for ev, kws in self.SOUND_GUESS.items() if any(k in low for k in kws)), None)
            cb.set(next((l for l, k in key_by_label.items() if k == pre), none_label))
            cb.grid(row=i, column=1, padx=6, pady=2)
            tk.Button(body, text="▶", width=3, command=lambda r=rel: self._preview_audio(r)).grid(row=i, column=2, pady=2)
            combos.append((rel, cb))

        def save() -> None:
            sounds = {k: v for k, v in (cfg.get("sounds") or {}).items() if v not in files}
            for rel, cb in combos:
                ev = key_by_label.get(cb.get())
                if ev:
                    sounds[ev] = rel
            cfg["sounds"] = sounds
            cfg["jump_sfx"] = sounds.get("jump") or cfg.get("jump_sfx")
            self.update_status_label()
            win.destroy()

        btns = tk.Frame(win)
        btns.pack(fill=tk.X, padx=10, pady=10)
        tk.Button(btns, text="Speichern", width=12, command=save).pack(side=tk.RIGHT, padx=4)
        tk.Button(btns, text="Abbrechen", width=12, command=win.destroy).pack(side=tk.RIGHT, padx=4)

    def show_about(self) -> None:
        """Über-Dialog: Autor und verwendete Bibliotheken."""
        win = tk.Toplevel(self.root)
        apply_maker_icon(win, self.assets_dir)
        win.title("Über don24crks 2D Jump n Run Maker")
        win.resizable(False, False)
        win.transient(self.root)
        try:
            pg_ver = str(pygame.version.ver)
            sdl_ver = ".".join(str(x) for x in pygame.get_sdl_version())
        except Exception:
            pg_ver, sdl_ver = "?", "?"
        ok = pg_ver == "2.6.1" and sdl_ver == "2.28.4"
        frame = tk.Frame(win, padx=28, pady=18)
        frame.pack()
        tk.Label(frame, text="don24crks 2D Jump n Run Maker", font=("Arial", 16, "bold")).pack(pady=(0, 4))
        tk.Label(frame, text="coded by don24crk", font=("Arial", 12)).pack(pady=2)
        tk.Label(frame, text="Giana Sisters - don24crks jump n run engine - Edition", fg="#455a64").pack(pady=(2, 10))
        tk.Label(frame, text="Basierend auf pygame 2.6.1 und SDL 2.28.4", font=("Arial", 11, "bold")).pack(pady=2)
        tk.Label(
            frame,
            text=f"Installiert: pygame {pg_ver} (SDL {sdl_ver}) - Python {sys.version.split()[0]}",
            fg="#2e7d32" if ok else "#b26a00",
        ).pack(pady=2)
        if not ok:
            tk.Label(frame, text="Hinweis: empfohlen sind pygame 2.6.1 / SDL 2.28.4", fg="#b26a00").pack()
        tk.Label(frame, text=f"Engine-Revision {self._source_rev(ENGINE_CORE_SOURCE)}", fg="#455a64").pack(pady=(8, 10))
        tk.Button(frame, text="OK", width=10, command=win.destroy).pack()

    @staticmethod
    def _source_rev(src: str) -> int:
        """Liest den Stempel '# SOURCE_REV: N' aus dem Kopf einer Engine-Quelle (0 = kein Stempel / veraltet)."""
        m = re.search(r"^#\s*SOURCE_REV:\s*(\d+)", src[:600], re.M)
        return int(m.group(1)) if m else 0

    def _load_external_engine_source(self, filename: str, fallback_source: str) -> str:
        """Nimmt eine externe Engine-Datei nur, wenn sie nicht älter ist als die eingebettete Version.

        Veraltete Kopien (z. B. alte don24crks_giana.py mit Blackscreen-Fehler) würden sonst die
        reparierte eingebettete Engine überschreiben. Sie werden als *.bak gesichert und ignoriert.
        """
        app_root = str(self.app_root)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.join(app_root, filename),
            os.path.join(script_dir, filename),
        ]
        if hasattr(sys, "_MEIPASS"):
            candidates.append(os.path.join(sys._MEIPASS, filename))
        embedded_rev = self._source_rev(fallback_source)
        for cand in candidates:
            if cand and os.path.isfile(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as f:
                        src = f.read()
                except Exception:
                    continue
                if not src.strip():
                    continue
                if self._source_rev(src) < embedded_rev:
                    try:
                        bak = cand + ".bak"
                        if not os.path.exists(bak):
                            shutil.copy2(cand, bak)
                    except OSError:
                        pass
                    continue
                return src
        return fallback_source

    def _write_engine_files(self, target_dir: str) -> tuple[str, str]:
        safe_mkdir(_Path(target_dir), self.app_root)
        core_path = os.path.join(target_dir, ENGINE_CORE_FILENAME)
        giana_path = os.path.join(target_dir, GIANA_ENGINE_FILENAME)
        core_source = self._load_external_engine_source(ENGINE_CORE_FILENAME, ENGINE_CORE_SOURCE)
        giana_source = self._load_external_engine_source(
            GIANA_ENGINE_FILENAME,
            self._load_external_engine_source("don24crks_giana_2.py", GIANA_EDITION_SOURCE),
        )
        with open(core_path, "w", encoding="utf-8") as f:
            f.write(core_source)
        with open(giana_path, "w", encoding="utf-8") as f:
            f.write(giana_source)
        return core_path, giana_path

    def _project_payload(self) -> dict:
        self._commit_active_level()
        payload = copy.deepcopy(self.project)
        payload["engine"] = GIANA_ENGINE_FILENAME
        payload["core_engine"] = ENGINE_CORE_FILENAME
        payload["std_assets_dir"] = GIANA_ASSETS_DIRNAME
        payload["assets_dir"] = GIANA_ASSETS_DIRNAME
        payload["max_sprite_size"] = [MAX_SPRITE_W, MAX_SPRITE_H]
        return payload

    def _write_project_data_json(self, target_dir: str) -> str:
        safe_mkdir(_Path(target_dir), self.app_root)
        proj_path = os.path.join(target_dir, "project_data.json")
        payload = self._project_payload()
        with open(proj_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return proj_path

    def _write_level_txt(self, target_dir: str) -> str:
        """Schreibt alle Level als levels/level_1.txt, level_2.txt, ... (Rückgabe: erstes Level)."""
        self._commit_active_level()
        levels_dir = ensure_levels_dir(target_dir)
        first = os.path.join(levels_dir, "level_1.txt")
        for i, entry in enumerate(self.project.get("levels") or []):
            path_i = os.path.join(levels_dir, f"level_{i + 1}.txt")
            with open(path_i, "w", encoding="utf-8") as f:
                f.write("\n".join(str(r) for r in entry.get("rows") or []) + "\n")
        return first

    def _copy_assets_for_build(self, target_dir: str):
        giana_out_dir = ensure_giana_assets_dirs(target_dir)
        copied = 0
        source_dirs = [self.assets_dir]
        if os.path.isdir(self.std_assets_dir) and self.std_assets_dir not in source_dirs:
            source_dirs.append(self.std_assets_dir)

        for src_root in source_dirs:
            if not os.path.isdir(src_root):
                continue
            for root_dir, _, files in os.walk(src_root):
                rel = os.path.relpath(root_dir, src_root)
                dst_dir = giana_out_dir if rel == "." else os.path.join(giana_out_dir, rel)
                safe_mkdir(_Path(dst_dir), _Path(giana_out_dir))
                for fname in files:
                    src_f = os.path.join(root_dir, fname)
                    dst_f = os.path.join(dst_dir, fname)
                    try:
                        if os.path.abspath(src_f) != os.path.abspath(dst_f):
                            shutil.copy2(src_f, dst_f)
                            copied += 1
                    except Exception:
                        pass

        icon_path = find_maker_icon_path(self.assets_dir)
        if icon_path and os.path.isfile(icon_path):
            for dst_ico in (
                os.path.join(target_dir, ICON_FILENAME),
                os.path.join(giana_out_dir, ICON_FILENAME),
            ):
                try:
                    if os.path.abspath(icon_path) != os.path.abspath(dst_ico):
                        shutil.copy2(icon_path, dst_ico)
                except Exception:
                    pass

        for key in ("bgm", "jump_sfx"):
            audio_p = (self.project.get("audio") or {}).get(key)
            if audio_p and os.path.isfile(audio_p):
                dst_a = os.path.join(giana_out_dir, "sounds", os.path.basename(audio_p))
                try:
                    if os.path.abspath(audio_p) != os.path.abspath(dst_a):
                        shutil.copy2(audio_p, dst_a)
                except Exception:
                    pass

        return copied

    def _write_build_bat(self, build_dir: str, exe_name: str, icon_path: str | None) -> str:
        bat_path = os.path.join(build_dir, "build.bat")
        icon_arg = f'--icon "{icon_path}" ' if icon_path and os.path.isfile(icon_path) else ""
        lines = [
            "@echo off",
            "setlocal EnableDelayedExpansion",
            'cd /d "%~dp0"',
            'set "LOG_FILE=%~dp0build_test.log"',
            'set "TEST_LOG=%~dp0test_run.log"',
            'echo [BUILD] Starte Build in %CD% > "%LOG_FILE%"',
            "set PY_CMD=",
            "where py >nul 2>nul && py -3.12 -c \"import sys\" >nul 2>nul && set PY_CMD=py -3.12",
            "if not defined PY_CMD where py >nul 2>nul && py -3 -c \"import sys\" >nul 2>nul && set PY_CMD=py -3",
            "if not defined PY_CMD where python >nul 2>nul && set PY_CMD=python",
            "if not defined PY_CMD (",
            "    echo FEHLER: Kein Python 3 im PATH gefunden.>> \"%LOG_FILE%\"",
            "    echo FEHLER: Kein Python 3 im PATH gefunden.",
            "    exit /b 1",
            ")",
            "echo [BUILD] Nutze %PY_CMD%>> \"%LOG_FILE%\"",
            "if \"%~1\"==\"--test\" (",
            "    echo [TEST] Starte don24crks_giana.py --play>> \"%TEST_LOG%\"",
            "    %PY_CMD% -B don24crks_giana.py --play >> \"%TEST_LOG%\" 2>&1",
            "    set RC=!ERRORLEVEL!",
            "    echo [TEST] Beendet mit Exit-Code !RC!>> \"%TEST_LOG%\"",
            "    exit /b !RC!",
            ")",
            f'%PY_CMD% -m PyInstaller --noconfirm --onedir --windowed --name "{exe_name}" {icon_arg}--add-data "giana_assets;giana_assets" --add-data "levels;levels" --add-data "project_data.json;." don24crks_giana.py >> "%LOG_FILE%" 2>&1',
            "set RC=!ERRORLEVEL!",
            "if not exist \"dist\\%s\\giana_assets\" mkdir \"dist\\%s\\giana_assets\" >nul 2>nul" % (exe_name, exe_name),
            "if not exist \"dist\\%s\\levels\" mkdir \"dist\\%s\\levels\" >nul 2>nul" % (exe_name, exe_name),
            "xcopy /E /I /Y \"giana_assets\" \"dist\\%s\\giana_assets\" >nul 2>nul" % exe_name,
            "xcopy /E /I /Y \"levels\" \"dist\\%s\\levels\" >nul 2>nul" % exe_name,
            "copy /Y \"project_data.json\" \"dist\\%s\\project_data.json\" >nul 2>nul" % exe_name,
            "exit /b !RC!",
        ]
        with open(bat_path, "w", encoding="utf-8", newline="\r\n") as f:
            f.write("\n".join(lines) + "\n")
        return bat_path

    def _prepare_build_workspace(self, build_dir: str) -> tuple[str, str]:
        safe_mkdir(_Path(build_dir), self.app_root)
        self._write_engine_files(build_dir)
        self._write_project_data_json(build_dir)
        level_path = self._write_level_txt(build_dir)
        self._copy_assets_for_build(build_dir)
        icon_path = find_maker_icon_path(self.assets_dir)
        if not icon_path:
            icon_path = _ensure_fallback_maker_ico(os.path.join(build_dir, ICON_FILENAME))
        exe_name = "GianaSisters_don24crk_Edition"
        bat_path = self._write_build_bat(build_dir, exe_name, icon_path)
        return bat_path, level_path

    def _close_test_log_handle(self):
        if self._test_log_handle is not None:
            try:
                self._test_log_handle.close()
            except Exception:
                pass
            self._test_log_handle = None

    def _read_test_log(self) -> str:
        log_path = os.path.join(self.test_build_dir, "test_run.log")
        if os.path.isfile(log_path):
            try:
                return Path(log_path).read_text(encoding="utf-8", errors="replace")
            except Exception:
                return ""
        return ""

    def _stop_test_run(self):
        if self.test_runner is not None:
            self.test_runner.stop()
        if self.test_process is not None:
            _kill_process_tree(self.test_process)
            self.test_process = None
        self._close_test_log_handle()

    def _poll_test_process(self):
        if self.test_process is not None and self.test_process.poll() is not None:
            rc = self.test_process.returncode
            self.test_process = None
            self._close_test_log_handle()
            self._test_active = False
            self._show_editor_canvas()
            self.update_status_label()
            self.redraw_level()
            if rc not in (0, None):
                log_txt = self._read_test_log()
                tail = "\n".join(log_txt.splitlines()[-20:]) if log_txt else f"Exit-Code: {rc}"
                messagebox.showerror("Testlauf fehlgeschlagen", tail)
        if self.root.winfo_exists():
            self.root.after(250, self._poll_test_process)

    def test_play(self):
        self._stop_test_run()
        try:
            bat_path, _ = self._prepare_build_workspace(self.test_build_dir)
        except Exception as exc:
            messagebox.showerror("Testlauf-Fehler", f"Workspace konnte nicht vorbereitet werden:\n{exc}")
            return

        log_path = os.path.join(self.test_build_dir, "build_test.log")
        tail_path = os.path.join(self.test_build_dir, "test_run.log")
        self._test_active = True
        self._show_test_canvas()
        self.update_status_label()
        if self.test_runner is not None:
            self.test_runner.start(
                bat_path=bat_path,
                work_dir=self.test_build_dir,
                log_path=log_path,
                extra_args=["--test"],
                tail_path=tail_path,
            )

    def compile_game(self):
        out_dir = filedialog.askdirectory(title="Zielordner für EXE-Kompilierung wählen", initialdir=str(self.app_root))
        if not out_dir:
            return
        build_dir = os.path.join(out_dir, "giana_build_workspace")
        try:
            bat_path, _ = self._prepare_build_workspace(build_dir)
        except Exception as exc:
            messagebox.showerror("Build-Fehler", f"Workspace konnte nicht erstellt werden:\n{exc}")
            return

        py_cmd = find_python_command()
        if not py_cmd:
            messagebox.showinfo(
                "build.bat erstellt",
                f"Kein Python 3 im PATH gefunden.\nBuild-Skript wurde erstellt:\n{bat_path}",
            )
            return

        log_path = os.path.join(build_dir, "build_test.log")
        self._test_active = True
        self._show_test_canvas()
        self.update_status_label()
        if self.test_runner is not None:
            self.test_runner.start(
                bat_path=bat_path,
                work_dir=build_dir,
                log_path=log_path,
                extra_args=[],
            )

    def on_close(self):
        self._stop_test_run()
        self.root.destroy()


def _parse_maker_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--fullscreen", action="store_true")
    args, _ = parser.parse_known_args(argv)
    return args


def main():
    install_crash_hook("maker_crash.log")
    args = _parse_maker_args()
    root = tk.Tk()
    JumpNRunMaker(root, start_fullscreen=bool(args.fullscreen))
    root.mainloop()


if __name__ == "__main__":
    main()