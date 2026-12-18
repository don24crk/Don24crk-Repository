"""
don24crks 2D Jump n Run Maker
Coded by don24crk in Python 3.12
Integrierte Engines: don24crks_engine.py & don24crks_giana.py (coded by don24crk)
"""

from collections import deque
import argparse
import os
import sys
import json
import copy
import struct
import shutil
import subprocess
import tempfile
import importlib.util
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
import pygame

from pathlib import Path as _Path
import traceback as _traceback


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
    return low == windir or any(low == p or low.startswith(p + "\\") or low.startswith(p + "/") for p in protected_prefixes)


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
        "assets",
        "assets/sprites",
        "assets/tiles",
        "assets/sounds",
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
        text = "".join(_traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            log_path.write_text(text, encoding="utf-8")
        except OSError:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook


def set_display_mode_safe(size: tuple[int, int], flags: int) -> pygame.Surface:
    """Erstellt das pygame-Display mit Fallbacks, falls SDL keinen Renderer anlegen kann."""
    if not pygame.get_init():
        pygame.init()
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


try:
    if not pygame.mixer.get_init():
        pygame.mixer.init(22050, -16, 1, 512)
except pygame.error:
    pass

APP_TITLE = "Giana Sisters - don24crks jump n run engine - Edition (Maker)"
ICON_FILENAME = "don24crk_maker.ico"
FALLBACK_WEBP_FILENAME = "ico.webp"
ENGINE_CORE_FILENAME = "don24crks_engine.py"
GIANA_ENGINE_FILENAME = "don24crks_giana.py"
ASSETS_DIRNAME = "assets"
GIANA_ASSETS_DIRNAME = "giana_assets"
LEVELS_DIRNAME = "levels"
LEVEL_3_EXAMPLE_FILENAME = "level3_beispiel.txt"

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

LEVEL_3_EXAMPLE_ROWS = [
    "ooo                                                              ",
    "                                   F        ooo                    ooo          ",
    "              B?B!B                                                             ",
    "         oo                                ====     S             B$B?B         ",
    "        ===            oo                          SS                           ",
    "                                                  SSS T                         ",
    "  P  b         E      ^^ b e                m b  SScS T       V  b     E    G   ",
    "##################   #################M   ################   ###################",
    "##################   #################    ################   ###################",
]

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


def ensure_standard_assets_dirs(base_dir: str | os.PathLike | None = None) -> str:
    """Legt Standard-Asset-Ordner fehlertolerant an; weicht bei geschützten Pfaden aus."""
    app_root = get_writable_app_dir()
    root_path = _Path(base_dir) if base_dir else app_root
    if not _is_writable_dir(root_path):
        root_path = app_root

    assets_root = safe_mkdir(root_path / ASSETS_DIRNAME, app_root)
    for sub in ("sprites", "tiles", "sounds"):
        safe_mkdir(assets_root / sub, assets_root)
    return str(assets_root)


def ensure_level_3_example(base_dir: str | os.PathLike | None = None) -> str:
    """Legt levels/level3_beispiel.txt fehlertolerant an."""
    app_root = get_writable_app_dir()
    root_path = _Path(base_dir) if base_dir else app_root
    if not _is_writable_dir(root_path):
        root_path = app_root

    levels_dir = safe_mkdir(root_path / LEVELS_DIRNAME, app_root)
    level_path = levels_dir / LEVEL_3_EXAMPLE_FILENAME
    if not level_path.exists():
        try:
            level_path.write_text("\n".join(LEVEL_3_EXAMPLE_ROWS) + "\n", encoding="utf-8")
        except OSError:
            pass
    return str(level_path)


def load_pygame_image_alpha(path: str) -> pygame.Surface:
    if not pygame.get_init():
        pygame.init()
    if not pygame.display.get_init():
        pygame.display.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((1, 1), pygame.NOFRAME)
    surf = pygame.image.load(path)
    surf.set_colorkey(None)
    return surf.convert_alpha()


def _flood_clear_key_edges(surf: pygame.Surface, tolerance: float = 14.0) -> None:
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
    queue: deque[tuple[int, int]] = deque()
    tol_sq = tolerance * tolerance

    def is_key_pixel(px: pygame.Color) -> bool:
        if px.a == 0:
            return True
        r, g, b = px.r, px.g, px.b
        for kr, kg, kb in TRANSPARENT_KEY_COLORS:
            if (r - kr) ** 2 + (g - kg) ** 2 + (b - kb) ** 2 <= tol_sq:
                return True
        return False

    for x, y in edge_coords:
        if (x, y) not in visited and is_key_pixel(surf.get_at((x, y))):
            visited.add((x, y))
            queue.append((x, y))

    while queue:
        cx, cy = queue.popleft()
        surf.set_at((cx, cy), (0, 0, 0, 0))
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                if is_key_pixel(surf.get_at((nx, ny))):
                    visited.add((nx, ny))
                    queue.append((nx, ny))


def make_sheet_background_transparent(sheet_surf: pygame.Surface, tolerance: float = 24.0) -> pygame.Surface:
    out = sheet_surf.copy().convert_alpha()
    out.set_colorkey(None)
    w, h = out.get_size()
    if w <= 0 or h <= 0:
        return out

    _flood_clear_key_edges(out, tolerance=14.0)

    if w > 1 and h > 1:
        edge_coords = (
            [(x, 0) for x in range(w)]
            + [(x, h - 1) for x in range(w)]
            + [(0, y) for y in range(1, h - 1)]
            + [(w - 1, y) for y in range(1, h - 1)]
        )
        opaque_edges = [(c.r, c.g, c.b) for x, y in edge_coords for c in (out.get_at((x, y)),) if c.a > 128]
        if opaque_edges:
            bg_rgb = max(set(opaque_edges), key=opaque_edges.count)
            if opaque_edges.count(bg_rgb) >= max(2, len(edge_coords) // 4):
                tol_sq = tolerance * tolerance
                bgr, bgg, bgb = bg_rgb
                visited: set[tuple[int, int]] = set()
                queue: deque[tuple[int, int]] = deque()
                for x, y in edge_coords:
                    if (x, y) not in visited:
                        px = out.get_at((x, y))
                        if px.a > 0 and (px.r - bgr) ** 2 + (px.g - bgg) ** 2 + (px.b - bgb) ** 2 <= tol_sq:
                            visited.add((x, y))
                            queue.append((x, y))

                while queue:
                    cx, cy = queue.popleft()
                    out.set_at((cx, cy), (0, 0, 0, 0))
                    for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                        if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                            npx = out.get_at((nx, ny))
                            if npx.a > 0 and (npx.r - bgr) ** 2 + (npx.g - bgg) ** 2 + (npx.b - bgb) ** 2 <= tol_sq:
                                visited.add((nx, ny))
                                queue.append((nx, ny))

    return out


def _prepare_surface_for_tk_canvas(surf: pygame.Surface, strict_key_only: bool = False) -> pygame.Surface:
    work = surf.copy().convert_alpha()
    work.set_colorkey(None)
    w, h = work.get_size()
    for y in range(h):
        for x in range(w):
            r, g, b, a = work.get_at((x, y))
            if a < 96 or (not strict_key_only and max(r, g, b) < 18 and a < 220):
                work.set_at((x, y), (0, 0, 0, 0))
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


def fit_sprite_to_box(surf: pygame.Surface, box_w: int, box_h: int, anchor_bottom: bool = True) -> pygame.Surface:
    box_w, box_h = clamp_max_24x21(box_w, box_h)
    src = make_sheet_background_transparent(surf.convert_alpha(), tolerance=24.0)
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
    for y in range(h):
        for x in range(w):
            r, g, b, a = out.get_at((x, y))
            if a > 0:
                out.set_at((x, y), (r, g, b, max(1, min(255, int(round(a * factor))))))
    return out


def process_sprite_or_tile_surface(
    raw_surf: pygame.Surface,
    target_size: tuple[int, int],
    trim: bool = True,
    semi_transparent: bool = False,
    alpha_value: int = SEMI_TRANSPARENT_ALPHA,
    keep_aspect: bool = True,
) -> pygame.Surface:
    clamped_size = clamp_max_24x21(target_size[0], target_size[1])
    work = trim_transparent_bounds(raw_surf) if trim else raw_surf.copy().convert_alpha()
    if work.get_size() != clamped_size:
        if keep_aspect:
            work = fit_sprite_to_box(work, clamped_size[0], clamped_size[1], anchor_bottom=trim)
        else:
            work = pygame.transform.scale(work, clamped_size).convert_alpha()
    if semi_transparent:
        work = apply_semi_transparency(work, alpha_value)
    return work.convert_alpha()


def cut_exact_sheet_rect(
    sheet_surf: pygame.Surface,
    x: int,
    y: int,
    w: int,
    h: int,
    target_size: tuple[int, int] = (MAX_SPRITE_W, MAX_SPRITE_H),
    anchor_bottom: bool = True,
    trim: bool = False,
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
    sub = make_sheet_background_transparent(sub, tolerance=24.0)
    if trim:
        sub = trim_transparent_bounds(sub)
    return fit_sprite_to_box(sub, tw, th, anchor_bottom=anchor_bottom)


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


def apply_maker_icon(window: tk.Misc, assets_dir: str | None = None) -> tk.PhotoImage | None:
    icon_src = find_maker_icon_path(assets_dir)
    if not icon_src:
        return None
    target_dir = assets_dir or os.path.join(str(get_writable_app_dir()), GIANA_ASSETS_DIRNAME)
    photo = None

    if os.name == "nt":
        try:
            window.iconbitmap(default=icon_src)
            if isinstance(window, (tk.Tk, tk.Toplevel)):
                window.iconbitmap(icon_src)
        except Exception:
            pass

    try:
        tk_ready = prepare_tk_compatible_image(icon_src, target_dir, prefix="maker_icon")
        photo = tk.PhotoImage(file=tk_ready)
        window.iconphoto(True, photo)
        setattr(window, "_maker_icon_photo", photo)
    except Exception:
        photo = None

    return photo


# =====================================================================
# VOLLSTÄNDIGE ENGINE-QUELLEN (don24crks_engine.py & don24crks_giana.py)
# =====================================================================
ENGINE_CORE_SOURCE = r'''#!/usr/bin/env python3
from __future__ import annotations

import array
import math
import random
import sys
from pathlib import Path

import pygame

TITLE = "Giana Sisters - don24crks jump n run engine - Edition"
AUTHOR = "coded by don24crk"

if getattr(sys, "frozen", False):
    EXE_DIR = Path(sys.executable).resolve().parent
    BASE_DIR = Path(getattr(sys, "_MEIPASS", EXE_DIR))
else:
    EXE_DIR = BASE_DIR = Path(__file__).resolve().parent

ASSET_DIR = EXE_DIR / "assets" if (EXE_DIR / "assets").is_dir() else BASE_DIR / "assets"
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
                 volume: float = 0.8, muted: bool = False) -> None:
        self.ok = False
        self.muted = bool(muted)
        self.volume = max(0.0, min(1.0, float(volume)))
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.music_channel: pygame.mixer.Channel | None = None
        self.music: pygame.mixer.Sound | None = None
        self.use_mixer_music = False
        try:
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

        if custom_bgm_path and custom_bgm_path.is_file():
            try:
                pygame.mixer.music.load(str(custom_bgm_path))
                pygame.mixer.music.set_volume(0.5 * self.volume)
                self.use_mixer_music = True
                return
            except pygame.error:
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

    def music_state(self, running: bool) -> None:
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
            if foot not in SOLID_CHARS + "=" or mid in SOLID_CHARS + "^":
                self.dir = -self.dir


def load_level_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [line.rstrip("\n") for line in text.splitlines() if line.strip() != ""]
'''

GIANA_EDITION_SOURCE = r'''#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import deque
import json
import math
import os
import random
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pygame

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
        import traceback
        try:
            with log_path.open("a", encoding="utf-8") as stream:
                stream.write("\\n--- Game crash ---\\n")
                traceback.print_exception(exc_type, exc_value, exc_tb, file=stream)
        except OSError:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


_install_game_crash_log()


def _set_display_safe(size: tuple[int, int], flags: int) -> pygame.Surface:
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
    return pygame.display.set_mode(size, base)


def _load_maker_project(cli_level_path: str | None = None) -> dict:
    search_roots = [eng.EXE_DIR, eng.BASE_DIR, Path.cwd()]
    proj: dict = {}
    for root in search_roots:
        p = root / "project_data.json"
        if p.is_file():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    proj = json.load(f)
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
                rows = [line.rstrip("\n") for line in lp.read_text(encoding="utf-8").splitlines() if line.strip() != ""]
                if rows:
                    proj["level_rows"] = rows
                    proj["level_name"] = lp.stem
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


def clamp24x21(w: int, h: int) -> tuple[int, int]:
    return (max(1, min(MAX_W, int(w))), max(1, min(MAX_H, int(h))))


def _asset_search_dirs() -> list[Path]:
    dirs: list[Path] = []
    for base in (eng.EXE_DIR, eng.BASE_DIR, Path.cwd()):
        for cand in (base / "giana_assets", base / "assets", base / "assets" / "tiles", base / "assets" / "sprites", base):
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
    for root in (eng.EXE_DIR, eng.BASE_DIR, Path.cwd()):
        for cand in (
            root / rel_or_abs,
            root / "giana_assets" / p.name,
            root / "assets" / p.name,
            root / "assets" / "sprites" / p.name,
            root / "assets" / "tiles" / p.name,
            root / "assets" / "sounds" / p.name,
        ):
            if cand.is_file():
                return cand
    return None


def _color_dist_sq(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _clear_matching_edge_bg(surf: pygame.Surface, tol: float = 24.0) -> None:
    w, h = surf.get_size()
    if w < 1 or h < 1:
        return
    edge_pts = (
        [(x, 0) for x in range(w)]
        + [(x, h - 1) for x in range(w)]
        + [(0, y) for y in range(1, h - 1)]
        + [(w - 1, y) for y in range(1, h - 1)]
    )
    opaque = [(c.r, c.g, c.b) for x, y in edge_pts for c in (surf.get_at((x, y)),) if c.a > 64]
    if not opaque:
        return
    bg_rgb = max(set(opaque), key=opaque.count)
    if opaque.count(bg_rgb) < max(2, len(edge_pts) // 4):
        return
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
        surf.set_at((cx, cy), (0, 0, 0, 0))
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen:
                npx = surf.get_at((nx, ny))
                if npx.a == 0 or _color_dist_sq((npx.r, npx.g, npx.b), bg_rgb) <= tol_sq:
                    seen.add((nx, ny))
                    q.append((nx, ny))


def make_transparent_sprite(surf: pygame.Surface, tol: float = 24.0, flood_edges: bool = True) -> pygame.Surface:
    w, h = surf.get_size()
    out = pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
    src = surf.copy()
    key = src.get_colorkey()
    if key is not None:
        src.set_colorkey(None)
        keyed = pygame.Surface(src.get_size(), pygame.SRCALPHA, 32)
        keyed.blit(src, (0, 0))
        src = keyed
    else:
        src.set_colorkey(None)
    out.blit(src.convert_alpha(), (0, 0))
    for yy in range(out.get_height()):
        for xx in range(out.get_width()):
            c = out.get_at((xx, yy))
            rgb = (c.r, c.g, c.b)
            if c.a == 0 or rgb in CHROMA_KEYS or any(_color_dist_sq(rgb, kc) <= 100.0 for kc in CHROMA_KEYS):
                out.set_at((xx, yy), (0, 0, 0, 0))
    if flood_edges:
        _clear_matching_edge_bg(out, tol=tol)
    return out.convert_alpha()


def cut(sheet: pygame.Surface, x: int, y: int, w: int, h: int, trim: bool = False) -> pygame.Surface:
    if w <= 0 or h <= 0 or x >= sheet.get_width() or y >= sheet.get_height():
        tw, th = clamp24x21(w, h)
        return pygame.Surface((tw, th), pygame.SRCALPHA)
    cw = min(w, sheet.get_width() - x)
    ch = min(h, sheet.get_height() - y)
    s = pygame.Surface((cw, ch), pygame.SRCALPHA)
    s.blit(sheet, (0, 0), pygame.Rect(x, y, cw, ch))
    s = make_transparent_sprite(s, tol=24.0, flood_edges=True)
    if trim:
        bbox = s.get_bounding_rect(min_alpha=10)
        if bbox.width > 0 and bbox.height > 0:
            s = s.subsurface(bbox).copy().convert_alpha()
    tw, th = clamp24x21(s.get_width(), s.get_height())
    if s.get_size() != (tw, th):
        s = pygame.transform.scale(s, (tw, th)).convert_alpha()
    return s


def fit_box(s: pygame.Surface, bw: int = 24, bh: int = 21, anchor_bottom: bool = True) -> pygame.Surface:
    bw, bh = clamp24x21(bw, bh)
    src = make_transparent_sprite(s, tol=24.0, flood_edges=True)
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
                parsed = []
                for item in v:
                    if isinstance(item, (list, tuple)) and len(item) >= 4:
                        parsed.append((int(item[0]), int(item[1]), int(item[2]), int(item[3])))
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

        load_spr = lambda p: make_transparent_sprite(load_raw(p), tol=24.0, flood_edges=True)
        ps, es = load_raw(files["player"]), load_raw(files["enemy"])

        def cut_coords(sheet, coords_list):
            return [fit_box(cut(sheet, x, y, w, h), 24, 21) for x, y, w, h in coords_list]

        self.pl = {
            ("n", 1): cut_coords(ps, PLAYER_COORDS["normal_right"]),
            ("n", -1): cut_coords(ps, PLAYER_COORDS["normal_left"]),
            ("p", 1): cut_coords(ps, PLAYER_COORDS["punk_right"]),
            ("p", -1): cut_coords(ps, PLAYER_COORDS["punk_left"]),
        }
        self.skull = cut_coords(ps, PLAYER_COORDS["skull"])
        cheer_list = cut_coords(ps, PLAYER_COORDS["cheer"])
        self.cheer = cheer_list[0] if cheer_list else fit_box(cut(ps, 176, 1, 24, 21), 24, 21)

        self.items = {
            "punk": [fit_box(cut(ps, 1 + 19 * i, 200, 18, 15), 24, 21) for i in range(4)],
            "bolt": [fit_box(cut(ps, 87, 200, 21, 15), 24, 21)],
            "berry": [fit_box(cut(ps, 109, 199, 22, 16), 24, 21)],
            "clock": [fit_box(cut(ps, 132, 199, 19, 16), 24, 21)],
            "bomb": [fit_box(cut(ps, 152, 199, 16, 16), 24, 21)],
            "life": [fit_box(cut(ps, 182, 199, 15, 16), 24, 21)],
        }
        self.boom = [fit_box(cut(ps, 1 + 17 * i, 225, 16, 13), 24, 21) for i in range(4)]

        self.en: dict[str, dict] = {}
        for kind, sp in list(ENEMY.items()) + [("F", BEE)]:
            d = {"L": [], "R": [], "dL": None, "dR": None}
            for side, key in (("L", "left"), ("R", "right")):
                d[side] = [fit_box(cut(es, x, sp[key], sp["w"], sp["h"]), 24, 21) for x in sp["xs"]]
                if sp.get("dead") is not None:
                    d["d" + side] = fit_box(cut(es, sp["dead"], sp[key], sp["w"], sp["h"]), 24, 21)
            self.en[kind] = d

        st = load_raw(files["stage"])

        def theme(sheet, ground, brick, star, stair, pipe_box, cave_box, cave_dx, bushes, water=None):
            tex = lambda r: pygame.transform.scale(cut(sheet, *r), (TILE, TILE)).convert_alpha()
            pipe = cut(sheet, *pipe_box, trim=True)
            pw, ph = pipe.get_size()
            return NS(
                ground=tex(ground),
                brick=tex(brick),
                star=tex(star),
                stair=tex(stair),
                pipe_top=pygame.transform.scale(pipe.subsurface((0, 0, pw, max(1, ph // 2))).copy(), (TILE, TILE)).convert_alpha(),
                pipe_bot=pygame.transform.scale(
                    pipe.subsurface((0, ph // 2, pw, max(1, ph - ph // 2))).copy(), (TILE, TILE)
                ).convert_alpha(),
                cave=fit_box(cut(sheet, *cave_box), 24, 21),
                cave_dx=cave_dx,
                bushes=bushes,
                water=water,
                sheet_tiles=[],
            )

        bushes = [fit_box(cut(st, 54, 100, 46, 36, trim=True), 24, 21), fit_box(cut(st, 158, 100, 36, 36, trim=True), 24, 21)]
        t1 = theme(st, (40, 136, 24, 24), (344, 24, 24, 16), (368, 24, 24, 16), (1640, 120, 24, 16),
                   (560, 60, 60, 76), (1984, 88, 64, 48), 0, bushes)
        self.themes = [t1]
        if file2:
            st2 = load_raw(file2)
            water = pygame.transform.scale(cut(st2, 1800, 146, 32, 14), (TILE, 14)).convert_alpha()
            self.themes.append(theme(st2, (24, 128, 24, 24), (168, 80, 24, 16), (120, 80, 24, 16),
                                     (1136, 0, 24, 16), (310, 70, 70, 58), (1976, 72, 72, 56), 0, [], water))
        self.gem = fit_box(cut(st, 1784, 80, 16, 16), 16, 16, anchor_bottom=False)

        for key, sp_path in (MAKER_PROJECT.get("sprites") or {}).items():
            resolved = _resolve_maker_path(sp_path)
            if resolved:
                try:
                    self.custom_sprites[key] = fit_box(load_spr(resolved), 24, 21, anchor_bottom=True)
                except Exception:
                    pass

        for fp in (MAKER_PROJECT.get("player_frames") or []):
            if "player_coord_" in str(fp) or "giana_player_" in str(fp):
                continue
            resolved = _resolve_maker_path(fp)
            if resolved:
                try:
                    self.custom_player_frames.append(fit_box(load_spr(resolved), 24, 21, anchor_bottom=True))
                except Exception:
                    pass

        for fp in (MAKER_PROJECT.get("enemy_frames") or []):
            if "enemy_coord_" in str(fp) or "giana_enemy_" in str(fp):
                continue
            resolved = _resolve_maker_path(fp)
            if resolved:
                try:
                    self.custom_enemy_frames.append(fit_box(load_spr(resolved), 24, 21, anchor_bottom=True))
                except Exception:
                    pass

        for tk_key, v_list in (MAKER_PROJECT.get("tile_variants") or {}).items():
            loaded_vars: list[pygame.Surface] = []
            for vp in (v_list or []):
                resolved = _resolve_maker_path(vp)
                if resolved:
                    try:
                        loaded_vars.append(load_spr(resolved))
                    except Exception:
                        pass
            if loaded_vars:
                self.custom_tile_variants[tk_key] = loaded_vars

        if "coin" in self.custom_sprites:
            self.gem = fit_box(self.custom_sprites["coin"], 16, 16, anchor_bottom=False)

        if self.custom_player_frames:
            p_frames = [fit_box(f, 24, 21, anchor_bottom=True) for f in self.custom_player_frames]
            p_flip = [pygame.transform.flip(f, True, False).convert_alpha() for f in p_frames]
            self.pl[("n", 1)] = p_frames
            self.pl[("n", -1)] = p_flip
            self.pl[("p", 1)] = p_frames
            self.pl[("p", -1)] = p_flip

        if self.custom_enemy_frames:
            e_frames = [fit_box(f, 24, 21, anchor_bottom=True) for f in self.custom_enemy_frames]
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

        sheet_pool = [fit_box(t, 24, 21, anchor_bottom=False) for t in self.sheet_tiles]
        maker_ss = _resolve_maker_path(MAKER_PROJECT.get("spritesheet"))
        if maker_ss:
            try:
                ss_surf = load_raw(maker_ss)
                fw = min(24, int(MAKER_PROJECT.get("spritesheet_frame_w") or 24))
                fh = min(21, int(MAKER_PROJECT.get("spritesheet_frame_h") or 21))
                extracted = []
                for r in range(0, max(1, ss_surf.get_height() - fh + 1), max(1, fh)):
                    for c in range(0, max(1, ss_surf.get_width() - fw + 1), max(1, fw)):
                        extracted.append(fit_box(cut(ss_surf, c, r, fw, fh, trim=False), 24, 21, anchor_bottom=True))
                if extracted:
                    sheet_pool = extracted
            except Exception:
                pass

        for coord_str, f_idx in (MAKER_PROJECT.get("sheet_tiles") or {}).items():
            try:
                gx_s, gy_s = coord_str.split(",", 1)
                gx, gy = int(gx_s), int(gy_s)
                idx = int(f_idx)
                if 0 <= idx < len(sheet_pool):
                    self.placed_sheet_tiles[(gx, gy)] = sheet_pool[idx].convert_alpha()
            except Exception:
                pass

        self.ok = len(self.themes) > 0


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
    custom_rows = _maker_level_rows()
    if custom_rows:
        return [
            (MAKER_PROJECT.get("level_name") or "MAKER LEVEL", lambda r=custom_rows: r, 0, 1.0),
            ("STAGE 2", level_2, 1, 1.25),
        ]
    return [("STAGE 1", level_1, 0, 1.0), ("STAGE 2", level_2, 1, 1.25)]


JUMP_BASE = eng.JUMP_SPEED
LEVELS = _build_levels()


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
        self.scene_buf = pygame.Surface((W, H)).convert()
        self.clock = pygame.time.Clock()

        opts = (MAKER_PROJECT.get("screens") or {}).get("options") or {}
        audio_cfg = MAKER_PROJECT.get("audio") or {}
        bgm_path = _resolve_maker_path(audio_cfg.get("bgm"))
        jump_path = _resolve_maker_path(audio_cfg.get("jump_sfx"))
        self.sfx = eng.Sfx(
            custom_bgm_path=bgm_path,
            custom_jump_path=jump_path,
            volume=float(opts.get("volume", 0.8)),
            muted=bool(opts.get("muted", False)),
        )
        pad_cfg = MAKER_PROJECT.get("gamepad") or {}
        self.gamepad = eng.GamepadInput(deadzone=float(pad_cfg.get("deadzone", 0.35)))
        self.state = "play" if start_in_play else "title"
        self.show_options_overlay = False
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
        rows, enemies, decor = preprocess(builder())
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
        self.boost = 0.0
        self.shake = 0.0
        self.anim = 0.0
        self.die_t = 0.0
        self.collected = 0
        gx, gy = self.tm.goal if self.tm.goal else (-10, -10)
        self.goal_rect = pygame.Rect(gx * TILE, gy * TILE - TILE, TILE, TILE * 2)
        self.cam_x, self.cam_y = self.cam_target()
        eng.RUN_SPEED = 300.0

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
        if self.lives <= 0:
            self.sfx.play("gameover")
            self.state = "gameover"
            self.sfx.music_state(False)
            return
        sx, sy = self.tm.spawn
        self.player.respawn(sx, sy)
        self.time_left = max(self.time_left, 120.0)
        self.state = "play"
        self.sfx.music_state(True)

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
        self.bumps = {k: v - dt for k, v in self.bumps.items() if v - dt > 0}
        self.shake = max(0.0, self.shake - dt)
        self.banner = max(0.0, self.banner - dt)
        if self.state == "dying":
            self.die_t -= dt
            if self.die_t <= 0:
                self.after_death()
            return
        if self.state != "play":
            return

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
            self.anim += dt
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
        if self.theme.water and p.y + p.h > 13 * TILE + 10:
            self.burst(p.x + p.w / 2, 13 * TILE + 6, (80, 120, 255), 24, 320)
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
        pygame.display.toggle_fullscreen()
        self.screen = pygame.display.get_surface()

    def on_key(self, key) -> None:
        go = key in (pygame.K_RETURN, pygame.K_SPACE)
        if key == pygame.K_F11:
            self.toggle_fullscreen()
        elif key == pygame.K_o:
            self.show_options_overlay = not self.show_options_overlay
        elif key == pygame.K_m:
            self.sfx.toggle_mute()
            self.sfx.music_state(self.state == "play")
        elif self.state == "title" and go:
            self.show_options_overlay = False
            self.load(0, full=True)
            self.state = "play"
            self.sfx.music_state(True)
        elif self.state == "play" and key in (pygame.K_SPACE, pygame.K_UP, pygame.K_w, pygame.K_z):
            self.jump = True
        elif self.state in ("play", "paused") and key in (pygame.K_p, pygame.K_ESCAPE):
            self.state = "paused" if self.state == "play" else "play"
            self.sfx.music_state(self.state == "play")
        elif self.state == "win" and go:
            if self.idx + 1 < len(LEVELS):
                self.load(self.idx + 1)
                self.state = "play"
                self.sfx.music_state(True)
            else:
                self.state = "end"
        elif self.state in ("gameover", "end") and go:
            self.state = "title"
            self.sfx.music_state(False)
        elif key == pygame.K_ESCAPE and self.state == "title":
            pygame.quit()
            sys.exit(0)

    def on_gamepad_action(self, action: str | None, jump_trigger: bool) -> None:
        if action == "fullscreen":
            self.toggle_fullscreen()
        elif action == "mute":
            self.sfx.toggle_mute()
            self.sfx.music_state(self.state == "play")
        elif action == "pause" and self.state in ("play", "paused"):
            self.state = "paused" if self.state == "play" else "play"
            self.sfx.music_state(self.state == "play")
        elif action == "confirm":
            if self.state == "title":
                self.show_options_overlay = False
                self.load(0, full=True)
                self.state = "play"
                self.sfx.music_state(True)
            elif self.state == "win":
                if self.idx + 1 < len(LEVELS):
                    self.load(self.idx + 1)
                    self.state = "play"
                    self.sfx.music_state(True)
                else:
                    self.state = "end"
            elif self.state in ("gameover", "end"):
                self.state = "title"
                self.sfx.music_state(False)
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
                if ch == "#":
                    if getattr(self, "idx", 0) == 1 and self.theme is not self.art.themes[0]:
                        img = pygame.transform.scale(a.ground.convert_alpha(), (TILE, TILE))
                    else:
                        img = pygame.transform.scale(self._pick_variant("dirt", tx, ty, a.ground), (TILE, TILE)).convert_alpha()
                elif ch == "=":
                    if getattr(self, "idx", 0) == 1 and self.theme is not self.art.themes[0]:
                        img = pygame.transform.scale(a.stair.convert_alpha(), (TILE, 10))
                    elif "plank" in self.art.custom_sprites or "plank" in self.art.custom_tile_variants:
                        img = pygame.transform.scale(self._pick_variant("plank", tx, ty, a.stair), (TILE, 10)).convert_alpha()
                    else:
                        img = pygame.transform.scale(a.stair.convert_alpha(), (TILE, 10))
                elif ch == "B":
                    img = pygame.transform.scale(a.brick.convert_alpha(), (TILE, TILE))
                elif ch in "?!$":
                    img = pygame.transform.scale(a.star.convert_alpha(), (TILE, TILE))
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
                    if ch == "#" and (ty == 0 or tm.rows[ty - 1][tx] != "#"):
                        if "grass" in self.art.custom_sprites or "grass" in self.art.custom_tile_variants:
                            g_src = self._pick_variant("grass", tx, ty, a.ground)
                            g_img = pygame.transform.scale(g_src, (TILE, 8)).convert_alpha()
                            s.blit(g_img, (tx * TILE - ox, ty * TILE - oy + off))

    def player_image(self):
        p = self.player
        frames = self.art.pl.get(("p" if self.punk else "n", 1 if p.facing > 0 else -1)) or self.art.pl[("n", 1)]
        if not p.on_ground:
            return fit_box(frames[min(5, len(frames) - 1)], 24, 21, anchor_bottom=True)
        if abs(p.vx) > 20 and len(frames) > 1:
            return fit_box(frames[1 + int(self.anim * 10) % (len(frames) - 1)], 24, 21, anchor_bottom=True)
        return fit_box(frames[0], 24, 21, anchor_bottom=True)

    def _enemy_image(self, kind: str, direction: int, anim_t: float):
        entry = self.art.en.get(kind) or self.art.en.get("E")
        if not entry:
            return fit_box(pygame.Surface((24, 21), pygame.SRCALPHA), 24, 21, anchor_bottom=True)
        frames = entry["L" if direction < 0 else "R"] or entry["R" if direction < 0 else "L"]
        if not frames:
            return fit_box(pygame.Surface((24, 21), pygame.SRCALPHA), 24, 21, anchor_bottom=True)
        return fit_box(frames[int(anim_t * 7) % len(frames)], 24, 21, anchor_bottom=True)

    def draw_world(self, s) -> None:
        a = self.art
        s.fill((12, 16, 32))
        for sx, sy, f in self.stars:
            pygame.draw.rect(s, (90, 90, 130), (int((sx - self.cam_x * f) % VIEW_W), int(sy % VIEW_H), 2, 2))
        sh = (random.randint(-3, 3), random.randint(-3, 3)) if self.shake > 0 else (0, 0)
        ox, oy = round(self.cam_x) + sh[0], round(self.cam_y) + sh[1]
        for x, y, i in self.decor:
            img = fit_box(self.theme.bushes[i], 24, 21, anchor_bottom=True)
            s.blit(img, (x * TILE - ox + (TILE - img.get_width()) // 2, (y + 1) * TILE - oy - img.get_height()))
        if self.tm.goal:
            gx, gy = self.tm.goal
            cv = fit_box(self.theme.cave, 24, 21, anchor_bottom=True)
            s.blit(cv, (gx * TILE - self.theme.cave_dx - ox, (gy + 1) * TILE - oy - cv.get_height()))
        self.draw_tiles(s, ox, oy)
        if self.theme.water:
            w = pygame.transform.scale(self.theme.water.convert_alpha(), (TILE, 14))
            for tx in range(max(0, ox // TILE), min(self.tm.w, ox // TILE + max(28, (VIEW_W // TILE) + 4))):
                if self.tm.rows[-1][tx] not in eng.SOLID_CHARS:
                    s.blit(w, (tx * TILE - ox, (self.tm.h - 1) * TILE + 7 - oy))
        for pl in self.platforms:
            r = pl.rect.move(-ox, -oy)
            for i in range(3):
                s.blit(pygame.transform.scale(self.theme.brick.convert_alpha(), (TILE, r.h)), (r.x + i * TILE, r.y))
        for c in self.coins:
            bob = int(round(math.sin(self.t * 4 + c.x * 0.1) * 2))
            gem_s = fit_box(a.gem, 16, 16, anchor_bottom=False)
            s.blit(gem_s, gem_s.get_rect(center=(c.centerx - ox, c.centery - oy + bob)))
        for pk in self.pickups:
            frames = a.items[pk.kind]
            img = fit_box(frames[int(pk.t * 8) % len(frames)], 24, 21, anchor_bottom=True)
            bob_y = int(round(math.sin(pk.t * 5) * 2))
            s.blit(img, img.get_rect(center=(pk.x + 12 - ox, pk.y + 10 - oy + bob_y)))
        for cx, by, _, img in self.corpses:
            c_img = fit_box(img, 24, 21, anchor_bottom=True)
            s.blit(c_img, (int(round(cx - c_img.get_width() / 2 - ox)), int(round(by - c_img.get_height() - oy))))
        for e in self.enemies:
            img = self._enemy_image(e.kind, e.dir, e.anim)
            s.blit(img, (int(round(e.x + e.w / 2 - img.get_width() / 2 - ox)), int(round(e.y + e.h - img.get_height() - oy))))
        p = self.player
        if self.state == "dying":
            img = fit_box(a.skull[int(self.t * 8) % 3], 24, 21, anchor_bottom=True)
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
        img = fit_box(self.art.gem, 24, 21, anchor_bottom=False)
        s.blit(img, (235, 6))
        text(s, f"x{self.gems:03d}", (264, 8), 24, (255, 255, 255))
        text(s, f"TIME {int(self.time_left):03d}", (360, 8), 24, (255, 160, 160) if self.time_left < 30 else GOLD)
        text(s, f"LIVES {self.lives}", (500, 8), 24, GOLD)
        text(s, self.level_name + ("   PUNK!" if self.punk else ""), (640, 8), 24, (255, 140, 220) if self.punk else (200, 220, 255))
        if self.boost > 0:
            text(s, f"BLITZ {self.boost:3.1f}", (12, 44), 24, (160, 240, 255))
        if self.jump_mult > 1:
            text(s, "SUPER JUMP", (800, 8), 24, (160, 255, 160))
        if self.banner > 0 and self.state == "play":
            text(s, "SUPER JUMP!", (W // 2, 120), 42, (160, 255, 160), center=True, off=3)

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
        title_heading = MAKER_PROJECT.get("screens", {}).get("title_text") or "GIANA SISTERS"
        heading_size = fit_font_size(title_heading, W - 140, start_size=36, min_size=18)
        text(s, title_heading, (W // 2, 112), heading_size, GOLD, center=True, shadow=RED, off=2)
        text(s, "coded by don24crk", (W // 2, 148), 15, (220, 225, 255), center=True, shadow=(20, 15, 35), off=1)
        a = self.art
        for i, (kind, x) in enumerate((("E", 170), ("e", 270), ("m", 690), ("c", 790))):
            img = self._enemy_image(kind, -1, self.t + i * 0.2)
            scaled_e = pygame.transform.scale(img, (img.get_width() * 2, img.get_height() * 2)).convert_alpha()
            s.blit(scaled_e, (x, 420 - scaled_e.get_height()))
        giana = a.pl[("n", 1)]
        big = fit_box(giana[1 + int(self.t * 10) % 4] if len(giana) > 1 else giana[0], 24, 21, anchor_bottom=True)
        scaled_p = pygame.transform.scale(big, (big.get_width() * 2, big.get_height() * 2)).convert_alpha()
        s.blit(scaled_p, (W // 2 - scaled_p.get_width() // 2, 420 - scaled_p.get_height()))
        ground_tile = pygame.transform.scale(a.themes[0].ground.convert_alpha(), (TILE * 2, TILE * 2)).convert_alpha()
        for x in range(0, W, TILE * 2):
            s.blit(ground_tile, (x, 420))
        pad_txt = "  |  PAD READY" if self.gamepad.joysticks else ""
        if int(self.t * 2) % 2 == 0:
            text(s, f"PRESS ENTER / PAD A  |  O OPTIONEN  |  F11 FULLSCREEN{pad_txt}", (W // 2, 474), 18, (255, 255, 255), center=True, off=2)
        text(s, AUTHOR, (W - 230, H - 22), 14, (200, 200, 230), shadow=None)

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
            pygame.transform.scale(self.view, (W, H), s)
            self.draw_hud(s)
            if self.state == "paused":
                self.overlay(s, "PAUSE", ["P / ESC / START - weiter", "O - Optionen", "M - Mute", "F11 - Fullscreen"])
            elif self.state == "win":
                self.overlay(s, "STAGE CLEAR!", [f"Score {self.score}   Diamanten {self.gems}", "ENTER / PAD A - weiter"])
            elif self.state == "gameover":
                if self.art.gameover_bg:
                    s.blit(self.art.gameover_bg, (0, 0))
                skull = fit_box(self.art.skull[int(self.t * 6) % 3], 24, 21, anchor_bottom=True)
                scaled_sk = pygame.transform.scale(skull, (skull.get_width() * 2, skull.get_height() * 2)).convert_alpha()
                go_heading = MAKER_PROJECT.get("screens", {}).get("gameover_text") or "GAME OVER"
                self.overlay(s, go_heading, [f"Score {self.score}", "ENTER / PAD A - Titelbildschirm"])
                s.blit(scaled_sk, (W // 2 - scaled_sk.get_width() // 2, 70))
            elif self.state == "end":
                self.overlay(s, "GESCHAFFT!", [f"Endstand: {self.score} Punkte", "ENTER / PAD A - Titelbildschirm"])
                cheer = fit_box(self.art.cheer, 24, 21, anchor_bottom=True)
                scaled_ch = pygame.transform.scale(cheer, (cheer.get_width() * 2, cheer.get_height() * 2)).convert_alpha()
                s.blit(scaled_ch, (W // 2 - scaled_ch.get_width() // 2, 70))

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
    parser.add_argument("--play", "--test", dest="play_mode", action="store_true")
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

    pygame.mixer.pre_init(eng.SAMPLE_RATE, -16, 1, 512)
    pygame.init()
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
    _set_display_safe((win_w, win_h), flags)
    pygame.display.set_caption(f"{TITLE} - coded by don24crk")
    art = Art()
    if not art.ok:
        show_missing(pygame.display.get_surface(), art.missing)
        return
    Giana(art, start_in_play=bool(args.play_mode)).run()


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
            self,
            width=self.grid_w * self.pixel_scale,
            height=self.grid_h * self.pixel_scale,
            bg="white",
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
        tk.Button(
            btn_frame,
            text="Speichern & Übernehmen",
            bg="#4CAF50",
            fg="white",
            command=self.save_sprite,
        ).pack(side=tk.LEFT, padx=5)

        self._load_existing_if_present()
        self.draw_grid()

    def _load_existing_if_present(self):
        if not self.save_path or not os.path.isfile(self.save_path):
            return
        try:
            surf = fit_sprite_to_box(load_pygame_image_alpha(self.save_path), self.grid_w, self.grid_h, anchor_bottom=True)
            for y in range(self.grid_h):
                for x in range(self.grid_w):
                    px = surf.get_at((x, y))
                    if px.a >= 64:
                        self.pixels[y][x] = f"#{px.r:02x}{px.g:02x}{px.b:02x}"
        except Exception:
            pass

    def draw_grid(self):
        self.canvas.delete("all")
        for y in range(self.grid_h):
            for x in range(self.grid_w):
                x1, y1 = x * self.pixel_scale, y * self.pixel_scale
                x2, y2 = x1 + self.pixel_scale, y1 + self.pixel_scale
                color = self.pixels[y][x] if self.pixels[y][x] else "#f0f0f0"
                self.canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="#cccccc")

    def paint(self, event):
        x, y = event.x // self.pixel_scale, event.y // self.pixel_scale
        if 0 <= x < self.grid_w and 0 <= y < self.grid_h:
            self.pixels[y][x] = self.current_color
            self.draw_grid()

    def erase(self, event):
        x, y = event.x // self.pixel_scale, event.y // self.pixel_scale
        if 0 <= x < self.grid_w and 0 <= y < self.grid_h:
            self.pixels[y][x] = None
            self.draw_grid()

    def choose_color(self):
        color = colorchooser.askcolor(color=self.current_color)[1]
        if color:
            self.current_color = color

    def clear_grid(self):
        self.pixels = [[None for _ in range(self.grid_w)] for _ in range(self.grid_h)]
        self.draw_grid()

    def import_image(self):
        path = filedialog.askopenfilename(title="Sprite-Bild importieren", filetypes=IMAGE_FILETYPES)
        if path:
            raw = make_sheet_background_transparent(load_pygame_image_alpha(path))
            target_sz = ENEMY_SPRITE_SIZE if "enemy" in os.path.basename(self.save_path).lower() else PLAYER_SPRITE_SIZE
            processed = process_sprite_or_tile_surface(raw, target_sz, trim=True, semi_transparent=False, keep_aspect=True)
            base = os.path.splitext(self.save_path)[0]
            target = base + ".png"
            safe_mkdir(_Path(target).parent, get_writable_app_dir())
            pygame.image.save(processed, target)
            self.callback(target)
            self.destroy()

    def save_sprite(self):
        surf = pygame.Surface((self.grid_w, self.grid_h), pygame.SRCALPHA)
        for y in range(self.grid_h):
            for x in range(self.grid_w):
                hex_col = self.pixels[y][x]
                if hex_col:
                    r = int(hex_col[1:3], 16)
                    g = int(hex_col[3:5], 16)
                    b = int(hex_col[5:7], 16)
                    surf.set_at((x, y), (r, g, b, 255))
        target_sz = ENEMY_SPRITE_SIZE if "enemy" in os.path.basename(self.save_path).lower() else PLAYER_SPRITE_SIZE
        processed = process_sprite_or_tile_surface(surf, target_sz, trim=True, semi_transparent=False, keep_aspect=True)
        safe_mkdir(_Path(self.save_path).parent, get_writable_app_dir())
        pygame.image.save(processed, self.save_path)
        self.callback(self.save_path)
        self.destroy()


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
        ("^", "Stacheln"),
        ("o", "Diamant / Münze"),
        ("P", "Spieler-Start"),
        ("E", "Gegner"),
        ("G", "Ziel-Flagge / Höhle"),
        ("M", "Horiz. Plattform"),
        ("V", "Vert. Plattform"),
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
        self.root = root
        self.project_file = None
        self.maker_fullscreen = bool(start_fullscreen)

        self.app_root = get_writable_app_dir()
        self.std_assets_dir = ensure_standard_assets_dirs(self.app_root)
        self.assets_dir = str(safe_mkdir(_Path(self.app_root) / GIANA_ASSETS_DIRNAME, self.app_root))
        self.levels_dir = ensure_level_3_example(self.app_root)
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
        self.canvas_sprite_cache: dict[str, tk.PhotoImage] = {}

        self.init_new_project_data(
            title="Giana Sisters - don24crks jump n run engine - Edition",
            author="don24crk",
        )
        self.build_menu()
        self.build_ui()
        self.bind_shortcuts()
        self._auto_load_level_3_example_on_startup()
        self._auto_load_giana_assets_on_startup()
        self._build_all_stage_canvas_assets()
        self.refresh_stage_ui()
        self.refresh_available_spritesheets()
        self.refresh_usb_gamepads(show_dialog=False)
        self.update_status_label()
        self.redraw_level()
        self._poll_test_process()
        self._poll_gamepad_status()

    def refresh_usb_gamepads(self, show_dialog: bool = False):
        names: list[str] = []
        try:
            if not pygame.joystick.get_init():
                pygame.joystick.init()
            pygame.joystick.quit()
            pygame.joystick.init()
            count = pygame.joystick.get_count()
            for idx in range(count):
                js = pygame.joystick.Joystick(idx)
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
                ensure_standard_assets_dirs(target_dir)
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
        rows[GRID_H - 3][30] = "^"
        rows[GRID_H - 5][16] = "="
        rows[GRID_H - 5][17] = "="
        rows[GRID_H - 5][18] = "="
        rows[GRID_H - 3][min(GRID_W - 3, 45)] = "G"
        return ["".join(r) for r in rows]

    def _auto_load_level_3_example_on_startup(self) -> None:
        app_root = str(self.app_root)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            ensure_level_3_example(app_root),
            os.path.join(app_root, LEVELS_DIRNAME, LEVEL_3_EXAMPLE_FILENAME),
            os.path.join(script_dir, LEVELS_DIRNAME, LEVEL_3_EXAMPLE_FILENAME),
            os.path.join(app_root, LEVEL_3_EXAMPLE_FILENAME),
            os.path.join(script_dir, LEVEL_3_EXAMPLE_FILENAME),
        ]
        for level_path in candidates:
            if level_path and os.path.isfile(level_path):
                try:
                    with open(level_path, "r", encoding="utf-8") as f:
                        rows = [line.rstrip("\n") for line in f.read().splitlines() if line.strip() != ""]
                    if rows:
                        self.project["level_rows"] = rows
                        self.project["level_name"] = os.path.splitext(LEVEL_3_EXAMPLE_FILENAME)[0]
                        return
                except OSError:
                    pass

    def _collect_giana_asset_files(self) -> list[str]:
        found: list[str] = []
        app_root = str(self.app_root)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        search_dirs = [
            self.assets_dir,
            self.std_assets_dir,
            os.path.join(self.std_assets_dir, "sprites"),
            os.path.join(self.std_assets_dir, "tiles"),
            os.path.join(self.std_assets_dir, "sounds"),
            os.path.join(app_root, GIANA_ASSETS_DIRNAME),
            os.path.join(app_root, ASSETS_DIRNAME),
            os.path.join(script_dir, GIANA_ASSETS_DIRNAME),
            os.path.join(script_dir, ASSETS_DIRNAME),
        ]
        if hasattr(sys, "_MEIPASS"):
            search_dirs.append(os.path.join(sys._MEIPASS, GIANA_ASSETS_DIRNAME))
            search_dirs.append(os.path.join(sys._MEIPASS, ASSETS_DIRNAME))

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
        for y in range(bbox.top, bbox.bottom):
            for x in range(bbox.left, bbox.right):
                if surf.get_at((x, y)).a >= min_alpha:
                    count += 1
                    if count >= min_pixels:
                        return True
        return False

    def _extract_player_sheet_coords(self, sheet_path: str) -> list[str]:
        out_paths: list[str] = []
        try:
            sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(sheet_path))
            coords_map = self.project.get("player_sheet_coords") or PLAYER_SHEET_COORDS
            idx = 0
            for group_name in ("normal_right", "normal_left", "punk_right", "punk_left", "skull", "cheer"):
                for rect_tuple in coords_map.get(group_name, []):
                    if not isinstance(rect_tuple, (list, tuple)) or len(rect_tuple) < 4:
                        continue
                    x, y, w, h = (int(rect_tuple[0]), int(rect_tuple[1]), int(rect_tuple[2]), int(rect_tuple[3]))
                    proc = cut_exact_sheet_rect(sheet_surf, x, y, w, h, PLAYER_SPRITE_SIZE, anchor_bottom=True)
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
            sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(sheet_path))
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
                        proc = cut_exact_sheet_rect(sheet_surf, int(x), y, w, h, ENEMY_SPRITE_SIZE, anchor_bottom=True)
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
        try:
            sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(sheet_path))
            cols = max(1, sheet_surf.get_width() // max(1, frame_w))
            rows = max(1, sheet_surf.get_height() // max(1, frame_h))
            idx = 0
            for r in range(rows):
                for c in range(cols):
                    if len(out_paths) >= max_frames:
                        return out_paths
                    rect = pygame.Rect(c * frame_w, r * frame_h, frame_w, frame_h)
                    if rect.right <= sheet_surf.get_width() and rect.bottom <= sheet_surf.get_height():
                        cell = sheet_surf.subsurface(rect).copy()
                        if not self._has_visible_pixels(cell):
                            continue
                        proc = process_sprite_or_tile_surface(
                            cell, clamped_target, trim=trim, semi_transparent=False, keep_aspect=True
                        )
                        dest = os.path.join(self.cache_dir, f"giana_{prefix}_{idx}.png")
                        pygame.image.save(proc, dest)
                        out_paths.append(dest)
                        idx += 1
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
        sheet = make_sheet_background_transparent(load_pygame_image_alpha(sheet_path))
        tex = lambda r: pygame.transform.scale(
            cut_exact_sheet_rect(sheet, *r, target_size=(MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=False),
            (TILE_SIZE, TILE_SIZE),
        ).convert_alpha()

        pipe_raw = cut_exact_sheet_rect(
            sheet, *spec["pipe_box"], target_size=(MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=True, trim=True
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
            cut_exact_sheet_rect(sheet, *spec["cave_box"], target_size=(MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=True),
            (TILE_SIZE, TILE_SIZE),
        ).convert_alpha()

        out: dict[str, pygame.Surface] = {
            "ground": tex(spec["ground"]),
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
                    sheet, *b_rect, target_size=(MAX_SPRITE_W, MAX_SPRITE_H), anchor_bottom=True, trim=True
                )
                out[f"bush_{idx}"] = b_surf
        else:
            out["bush_0"] = out["stair"].copy()

        if spec.get("water"):
            w_surf = cut_exact_sheet_rect(
                sheet, *spec["water"], target_size=(MAX_SPRITE_W, 14), anchor_bottom=False
            )
            out["water"] = pygame.transform.scale(w_surf, (TILE_SIZE, 14)).convert_alpha()
        else:
            out["water"] = pygame.transform.scale(out["stair"], (TILE_SIZE, 14)).convert_alpha()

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
            self._stage_theme_surfaces[sheet_name] = surfs
            photo_map: dict[str, tk.PhotoImage] = {}
            for k, psurf in surfs.items():
                tk_p = self._surf_to_tk(psurf, f"stage_{sheet_name}_{k}", strict_key_only=True)
                if tk_p is not None:
                    photo_map[k] = tk_p
            self.stage_themes_photos[sheet_name] = photo_map

            sheet_img = make_sheet_background_transparent(load_pygame_image_alpha(spath))
            fw, fh = self._infer_grid_cell_size(sheet_img.get_width(), sheet_img.get_height())
            cols = max(1, sheet_img.get_width() // max(1, fw))
            rows = max(1, sheet_img.get_height() // max(1, fh))
            tile_list: list[tk.PhotoImage] = []
            idx = 0
            for r in range(rows):
                for c in range(cols):
                    rect = pygame.Rect(c * fw, r * fh, fw, fh)
                    if rect.right <= sheet_img.get_width() and rect.bottom <= sheet_img.get_height():
                        cell = sheet_img.subsurface(rect).copy()
                        scaled_cell = pygame.transform.scale(cell, (TILE_SIZE, TILE_SIZE)).convert_alpha()
                        tk_t = self._surf_to_tk(scaled_cell, f"stage_{sheet_name}_grid_{idx}", strict_key_only=True)
                        if tk_t is not None:
                            tile_list.append(tk_t)
                        idx += 1
            self.stage_sheet_tile_photos[sheet_name] = tile_list

        s1_surfs = self._stage_theme_surfaces.get("stage_01.png")
        if s1_surfs:
            s1_dir = str(safe_mkdir(_Path(self.cache_dir) / "stage_01_defaults", self.app_root))
            for map_key, surf_key in (("dirt", "ground"), ("grass", "ground"), ("plank", "stair")):
                if not self.project["sprites"].get(map_key) and surf_key in s1_surfs:
                    out_p = os.path.join(s1_dir, f"{map_key}.png")
                    pygame.image.save(s1_surfs[surf_key], out_p)
                    self.project["sprites"][map_key] = out_p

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
            if ("gameover" in low or "game_over" in low) and ("bg" in low or "screen" in low) and not self.project["screens"].get("gameover_bg"):
                self.project["screens"]["gameover_bg"] = path
                continue

            if "spritesheet" in low:
                spritesheets.append(path)
                continue

            if "tilesheet" in low or "stage_01" in low or "stage_02" in low:
                tilesheets.append(path)
                continue

            if low.startswith("player_frame_") or low.startswith("player_sprite_"):
                player_frames.append(path)
                if not self.project["sprites"].get("player"):
                    self.project["sprites"]["player"] = path
                continue

            if low.startswith("enemy_frame_") or low.startswith("enemy_sprite_"):
                enemy_frames.append(path)
                if not self.project["sprites"].get("enemy"):
                    self.project["sprites"]["enemy"] = path
                continue

            for t_key in self.TILE_SPRITE_SPECS:
                if t_key in low or (t_key == "dirt" and "ground" in low) or (t_key == "plank" and "platform" in low):
                    tile_variants[t_key].append(path)
                    if not self.project["sprites"].get(t_key):
                        self.project["sprites"][t_key] = path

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
                raw_ss = make_sheet_background_transparent(load_pygame_image_alpha(ss_path))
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

    def init_new_project_data(self, title="Giana Sisters - don24crks jump n run engine - Edition", author="don24crk"):
        rows = self._default_rows()
        self.project = {
            "title": title,
            "author": author,
            "engine": GIANA_ENGINE_FILENAME,
            "core_engine": ENGINE_CORE_FILENAME,
            "std_assets_dir": ASSETS_DIRNAME,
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
        st = os.stat(img_path)
        mtime = st.st_mtime
        cache_key = f"{key}:{img_path}:{w}x{h}:{anchor_bottom}:{st.st_mtime_ns}:{st.st_size}"
        if cache_key in self.canvas_sprite_cache:
            return self.canvas_sprite_cache[cache_key]
        try:
            if len(self.canvas_sprite_cache) > 512:
                self.canvas_sprite_cache.clear()
            raw = load_pygame_image_alpha(img_path)
            scaled = fit_sprite_to_box(raw, w, h, anchor_bottom=anchor_bottom)
            cleaned = _prepare_surface_for_tk_canvas(scaled, strict_key_only=False)
            tmp_png = os.path.join(self.cache_dir, f"canvas_{key}_{w}x{h}_{int(mtime * 1000)}.png")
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

    def toggle_editor_test_mode(self):
        if self.test_process is not None and self.test_process.poll() is None:
            self._stop_test_run()
            self.update_status_label()
            self.redraw_level()
        else:
            self.test_play()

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

        asset_menu = tk.Menu(menubar, tearoff=0)
        asset_menu.add_command(label="Player Sprite erstellen", command=self.open_player_editor)
        asset_menu.add_command(label="Player Sprite / Player.png laden...", command=self.load_player_sprite)
        asset_menu.add_separator()
        asset_menu.add_command(label="Gegner Sprite erstellen", command=self.open_enemy_editor)
        asset_menu.add_command(label="Gegner Sprite / Enemies.png laden...", command=self.load_enemy_sprite)
        asset_menu.add_separator()
        asset_menu.add_command(label="Sheet-Koordinaten (Player/Enemies)...", command=self.open_sheet_coords_dialog)
        asset_menu.add_command(label="Tile Sprite laden...", command=self.load_tile_sprite)
        asset_menu.add_command(label="Spritesheet laden...", command=self.load_spritesheet)
        asset_menu.add_command(label="Tilesheet / Stage_01 / Stage_02 laden...", command=self.load_tilesheet)
        asset_menu.add_separator()
        asset_menu.add_command(label="Title Screen erstellen", command=self.edit_title_screen)
        asset_menu.add_command(label="Gameover Screen erstellen", command=self.edit_gameover_screen)
        asset_menu.add_command(label="Options Screen Erstellen", command=self.edit_options_screen)
        menubar.add_cascade(label="Sprites & Screens", menu=asset_menu)

        audio_menu = tk.Menu(menubar, tearoff=0)
        audio_menu.add_command(label="Musik importieren (mp3, wav, ogg)", command=self.import_music)
        audio_menu.add_command(label="Sound importieren (mp3, wav, ogg)", command=self.import_sound)
        menubar.add_cascade(label="Audio", menu=audio_menu)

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
        tk.Button(toolbar, text="Gamepad", command=lambda: self.refresh_usb_gamepads(show_dialog=True)).pack(side=tk.LEFT, padx=2, pady=2)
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
        tk.Label(left_panel, text="Stage 01 & Stage 02 Kacheln", font=("Arial", 10, "bold"), bg="#f4f4f4").pack(anchor="w")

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
        tk.Button(frame_size_row, text="Neu schneiden", command=self.reslice_current_spritesheet).pack(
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
        self.status_label = tk.Label(left_panel, text="", justify=tk.LEFT, bg="#f4f4f4", wraplength=270)
        self.status_label.pack(anchor="w", pady=2)
        self.update_status_label()

        canvas_frame = tk.Frame(main_pane)
        main_pane.add(canvas_frame)

        h_scroll = tk.Scrollbar(canvas_frame, orient=tk.HORIZONTAL)
        v_scroll = tk.Scrollbar(canvas_frame, orient=tk.VERTICAL)

        self.level_canvas = tk.Canvas(
            canvas_frame,
            bg="#6eb4ff",
            scrollregion=(0, 0, GRID_W * TILE_SIZE, GRID_H * TILE_SIZE),
            xscrollcommand=h_scroll.set,
            yscrollcommand=v_scroll.set,
        )
        h_scroll.config(command=self.level_canvas.xview)
        v_scroll.config(command=self.level_canvas.yview)

        h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.level_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.level_canvas.bind("<Button-1>", self.on_canvas_click)
        self.level_canvas.bind("<B1-Motion>", self.on_canvas_drag)
        self.level_canvas.bind("<Button-3>", self.on_canvas_right_click)

    def _active_stage_name(self) -> str:
        chosen = self.selected_stage_sheet.get() or self.project.get("active_stage_sheet") or "stage_01.png"
        if chosen not in self.stage_themes_photos:
            for fallback_name in ("stage_01.png", "stage_02.png"):
                if fallback_name in self.stage_themes_photos:
                    return fallback_name
        return chosen

    def on_stage_sheet_changed(self):
        sname = self.selected_stage_sheet.get()
        self.project["active_stage_sheet"] = sname
        self.current_tool.set("STAGE_ELEM")
        self.refresh_stage_ui()
        self.update_status_label()
        self.redraw_level()

    def on_stage_elem_select(self, event=None):
        sel = self.stage_elem_listbox.curselection()
        if sel and 0 <= sel[0] < len(self.STAGE_ELEMENT_KEYS):
            self.selected_stage_element = self.STAGE_ELEMENT_KEYS[sel[0]][0]
            self.current_tool.set("STAGE_ELEM")
            self.refresh_stage_ui()

    def refresh_stage_ui(self):
        sname = self._active_stage_name()
        self.stage_preview_canvas.delete("all")
        t_photos = self.stage_themes_photos.get(sname) or {}
        photo = t_photos.get(self.selected_stage_element) or t_photos.get("ground")
        if photo is not None:
            self.stage_preview_canvas.create_image(24, 24, anchor="center", image=photo)
        elem_label = dict(self.STAGE_ELEMENT_KEYS).get(self.selected_stage_element, self.selected_stage_element)
        loaded_flag = "geladen" if sname in self.stage_themes_photos else "fehlt"
        self.stage_info_label.config(text=f"{sname} ({loaded_flag})\nElement: {elem_label}")

    def open_sheet_coords_dialog(self):
        def _on_saved(p_coords, e_coords):
            self.project["player_sheet_coords"] = p_coords
            self.project["enemy_sheet_coords"] = e_coords
            self._integrate_named_giana_sheets()
            self._build_all_stage_canvas_assets()
            self.canvas_sprite_cache.clear()
            self.refresh_stage_ui()
            self.update_status_label()
            self.redraw_level()
            messagebox.showinfo("Koordinaten gespeichert", "Koordinaten für Player.png und Enemies.png wurden aktualisiert.")

        SheetCoordsDialog(self.root, self.project, _on_saved)

    def _select_symbol(self, sym):
        self.selected_symbol = sym
        self.current_tool.set(f"SYM_{sym}")

    def populate_default_tiles(self):
        self.tile_listbox.delete(0, tk.END)
        for i in range(5):
            self.tile_listbox.insert(tk.END, f"Tile ID {i}")
        self.tile_listbox.select_set(0)

    def refresh_available_spritesheets(self):
        found: list[str] = []
        current_ss = self.project.get("spritesheet")
        for p in self.project.get("spritesheets") or []:
            if p and os.path.isfile(p) and p not in found:
                found.append(p)
        if current_ss and os.path.isfile(current_ss) and current_ss not in found:
            found.append(current_ss)
        for d in (self.assets_dir, self.std_assets_dir, os.path.join(self.std_assets_dir, "sprites")):
            if os.path.isdir(d):
                for fname in sorted(os.listdir(d)):
                    low = fname.lower()
                    if ("spritesheet" in low or low in GIANA_SHEETS_MAP) and low.endswith(
                        (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
                    ):
                        full_p = os.path.join(d, fname)
                        if full_p not in found:
                            found.append(full_p)
        self._available_spritesheets = found
        labels = [os.path.basename(p) for p in found]
        self.sheet_combo["values"] = labels
        if current_ss in found:
            self.sheet_combo.current(found.index(current_ss))
        elif labels:
            self.sheet_combo.current(0)
        else:
            self.sheet_combo.set("")

    def update_sheet_preview(self, frame_idx: int):
        self.sheet_preview_canvas.delete("all")
        if not self.spritesheet_preview_tk_images or frame_idx < 0 or frame_idx >= len(self.spritesheet_preview_tk_images):
            self.sheet_frame_info_label.config(text="Kein Frame gewählt")
            return
        photo = self.spritesheet_preview_tk_images[frame_idx]
        self.sheet_preview_canvas.create_image(24, 24, anchor="center", image=photo)
        fw = self.project.get("spritesheet_frame_w", MAX_SPRITE_W)
        fh = self.project.get("spritesheet_frame_h", MAX_SPRITE_H)
        self.sheet_frame_info_label.config(
            text=f"Frame #{frame_idx}\n{fw}x{fh} px -> max {MAX_SPRITE_W}x{MAX_SPRITE_H}"
        )

    def on_sheet_combo_selected(self, event=None):
        idx = self.sheet_combo.current()
        if 0 <= idx < len(getattr(self, "_available_spritesheets", [])):
            chosen_path = self._available_spritesheets[idx]
            self.project["spritesheet"] = chosen_path
            raw_sheet = make_sheet_background_transparent(load_pygame_image_alpha(chosen_path))
            fw, fh = self._infer_grid_cell_size(raw_sheet.get_width(), raw_sheet.get_height())
            self.project["spritesheet_frame_w"] = fw
            self.project["spritesheet_frame_h"] = fh
            self.sheet_fw_var.set(str(fw))
            self.sheet_fh_var.set(str(fh))
            self.slice_spritesheet(chosen_path, fw, fh)
            self.current_tool.set("SS_TILE")
            self.update_status_label()
            self.redraw_level()

    def reslice_current_spritesheet(self):
        ss_path = self.project.get("spritesheet")
        if not ss_path or not os.path.isfile(ss_path):
            messagebox.showwarning("Kein Spritesheet", "Bitte zuerst ein Spritesheet laden oder auswählen.")
            return
        try:
            fw, fh = clamp_max_24x21(int(self.sheet_fw_var.get()), int(self.sheet_fh_var.get()))
        except ValueError:
            messagebox.showwarning("Ungültige Größe", "Bitte gültige Zahlen für Frame W und H eingeben.")
            return
        self.sheet_fw_var.set(str(fw))
        self.sheet_fh_var.set(str(fh))
        self.project["spritesheet_frame_w"] = fw
        self.project["spritesheet_frame_h"] = fh
        self.slice_spritesheet(ss_path, fw, fh)
        self.current_tool.set("SS_TILE")
        self.update_status_label()
        self.redraw_level()

    def on_tile_select(self, event):
        sel = self.tile_listbox.curselection()
        if sel:
            self.selected_tile_id = sel[0]
            self.current_tool.set("TILE")

    def on_spritesheet_frame_select(self, event):
        sel = self.spritesheet_listbox.curselection()
        if sel and self.spritesheet_tile_tk_images:
            self.selected_sheet_frame_id = sel[0]
            self.update_sheet_preview(self.selected_sheet_frame_id)
            self.current_tool.set("SS_TILE")

    def activate_spritesheet_frame_tool(self):
        sel = self.spritesheet_listbox.curselection()
        if sel and self.spritesheet_tile_tk_images:
            self.selected_sheet_frame_id = sel[0]
            self.update_sheet_preview(self.selected_sheet_frame_id)
        self.current_tool.set("SS_TILE")

    def _sync_mode_button_ui(self):
        running = self.test_process is not None and self.test_process.poll() is None
        if hasattr(self, "mode_toggle_btn"):
            if running:
                self.mode_toggle_btn.config(text="⏹ ZURÜCK ZUM EDITOR", bg="#E53935")
            else:
                self.mode_toggle_btn.config(text="▶ TESTLAUF STARTEN", bg="#2196F3")

    def _read_test_log(self) -> str:
        log_path = os.path.join(self.test_build_dir, "test_run.log")
        if os.path.isfile(log_path):
            try:
                with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                    return f.read().strip()
            except OSError:
                pass
        return ""

    def _poll_test_process(self):
        if self.test_process is not None and self.test_process.poll() is not None:
            rc = self.test_process.returncode
            self._close_test_log_handle()
            log_txt = self._read_test_log()
            self.test_process = None
            self.update_status_label()
            if rc not in (0, None):
                tail = "\n".join(log_txt.splitlines()[-20:]) if log_txt else f"Exit-Code: {rc}"
                messagebox.showerror("Testlauf fehlgeschlagen", tail)
        self._sync_mode_button_ui()
        if self.root.winfo_exists():
            self.root.after(250, self._poll_test_process)

    def update_status_label(self):
        self._sync_mode_button_ui()
        p_frames = self.project.get("player_frames") or []
        p_spr = (
            f"{len(p_frames)} Player-Frames"
            if p_frames
            else (os.path.basename(self.project["sprites"]["player"]) if self.project["sprites"].get("player") else "Player.png")
        )
        e_frames = self.project.get("enemy_frames") or []
        e_spr = (
            f"{len(e_frames)} Gegner-Sprites"
            if len(e_frames) > 1
            else (os.path.basename(self.project["sprites"]["enemy"]) if self.project["sprites"].get("enemy") else "Enemies.png")
        )
        d_spr = os.path.basename(self.project["sprites"]["dirt"]) if self.project["sprites"].get("dirt") else "Stage_01"
        g_spr = os.path.basename(self.project["sprites"]["grass"]) if self.project["sprites"].get("grass") else "Stage_01"
        pl_spr = os.path.basename(self.project["sprites"]["plank"]) if self.project["sprites"].get("plank") else "Stage_01"
        ss_list = self.project.get("spritesheets") or []
        ss = (
            f"{len(ss_list)} Sheets ({os.path.basename(self.project['spritesheet'])})"
            if len(ss_list) > 1 and self.project.get("spritesheet")
            else (os.path.basename(self.project["spritesheet"]) if self.project.get("spritesheet") else "Keines")
        )
        ts_list = self.project.get("tilesheets") or []
        ts = (
            f"{len(ts_list)} Sheets ({os.path.basename(self.project['tilesheet'])})"
            if len(ts_list) > 1 and self.project.get("tilesheet")
            else (os.path.basename(self.project["tilesheet"]) if self.project.get("tilesheet") else "Stage")
        )
        g_sheets = self.project.get("giana_sheets") or {}
        g_info = ", ".join(os.path.basename(p) for p in g_sheets.values()) if g_sheets else "keine"
        st_count = len(self.project.get("sheet_tiles") or {})
        bgm = os.path.basename(self.project["audio"]["bgm"]) if self.project["audio"].get("bgm") else "Engine-Chiptune"
        sfx = os.path.basename(self.project["audio"]["jump_sfx"]) if self.project["audio"].get("jump_sfx") else "Engine-SFX"
        eng_state = "geladen" if (self.engine_core and self.giana_engine) else "bereit"
        run_state = "TESTLAUF AKTIV" if (self.test_process is not None and self.test_process.poll() is None) else "EDITOR"
        pad_cfg = self.project.get("gamepad") or {}
        pad_dz = pad_cfg.get("deadzone", 0.35)
        pad_txt = ", ".join(self.connected_gamepads) if self.connected_gamepads else "keines"

        info = (
            f"Modus: {run_state} (F5 / Button)\n"
            f"App-Ordner: {self.app_root}\n"
            f"USB-Gamepad: {pad_txt} (DZ {pad_dz})\n"
            f"Engines: {ENGINE_CORE_FILENAME} + {GIANA_ENGINE_FILENAME} ({eng_state})\n"
            f"Max Größe: {MAX_SPRITE_W}x{MAX_SPRITE_H} px | Tile: {TILE_SIZE} px\n"
            f"Assets: {ASSETS_DIRNAME}/ & {GIANA_ASSETS_DIRNAME}/\n"
            f"Giana Sheets: {g_info}\n"
            f"Aktives Stage-Sheet: {self._active_stage_name()} ({self.selected_stage_element})\n"
            f"Level: {LEVELS_DIRNAME}/{LEVEL_3_EXAMPLE_FILENAME} ({self.project.get('level_name')}) + Level 2\n"
            f"Titel: {self.project['title']}\n"
            f"Spiel von: {self.project.get('author', 'don24crk')}\n"
            f"Player Sprite: {p_spr}\n"
            f"Gegner Sprite: {e_spr}\n"
            f"Tiles: {d_spr} / {g_spr} / {pl_spr}\n"
            f"Spritesheet: {ss} (Frame #{self.selected_sheet_frame_id}, {st_count} gesetzt)\n"
            f"Tilesheet: {ts}\n"
            f"Musik: {bgm}\n"
            f"Jump Sound: {sfx}"
        )
        self.status_label.config(text=info)

    def _snapshot_state(self):
        return {
            "level_rows": copy.deepcopy(self.project["level_rows"]),
            "sheet_tiles": copy.deepcopy(self.project.get("sheet_tiles") or {}),
        }

    def push_undo_state(self):
        self.undo_stack.append(self._snapshot_state())
        if len(self.undo_stack) > 50:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self._snapshot_state())
        snap = self.undo_stack.pop()
        self.project["level_rows"] = snap["level_rows"]
        self.project["sheet_tiles"] = snap["sheet_tiles"]
        self.update_status_label()
        self.redraw_level()

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self._snapshot_state())
        snap = self.redo_stack.pop()
        self.project["level_rows"] = snap["level_rows"]
        self.project["sheet_tiles"] = snap["sheet_tiles"]
        self.update_status_label()
        self.redraw_level()

    def _set_cell(self, gx, gy, ch):
        rows = self.project["level_rows"]
        while len(rows) <= gy:
            rows.append(" " * max(GRID_W, len(rows[0]) if rows else GRID_W))
        for r_idx in range(len(rows)):
            if len(rows[r_idx]) <= gx:
                rows[r_idx] = rows[r_idx].ljust(gx + 1)
        if ch == "P":
            for r_idx in range(len(rows)):
                rows[r_idx] = rows[r_idx].replace("P", " ")
        row_chars = list(rows[gy])
        row_chars[gx] = ch
        rows[gy] = "".join(row_chars)

    def _set_sheet_tile(self, gx, gy, frame_idx):
        self.project.setdefault("sheet_tiles", {})
        self.project["sheet_tiles"][f"{gx},{gy}"] = int(frame_idx)

    def _clear_sheet_tile(self, gx, gy):
        st = self.project.get("sheet_tiles")
        if st and f"{gx},{gy}" in st:
            del st[f"{gx},{gy}"]

    def on_canvas_click(self, event):
        self._last_drag_cell = None
        self.push_undo_state()
        gx = int(self.level_canvas.canvasx(event.x)) // TILE_SIZE
        gy = int(self.level_canvas.canvasy(event.y)) // TILE_SIZE
        if gx >= 0 and gy >= 0:
            self._last_drag_cell = (gx, gy)
        self.apply_tool_at(event.x, event.y)

    def on_canvas_drag(self, event):
        gx = int(self.level_canvas.canvasx(event.x)) // TILE_SIZE
        gy = int(self.level_canvas.canvasy(event.y)) // TILE_SIZE
        if gx < 0 or gy < 0:
            return
        if getattr(self, "_last_drag_cell", None) == (gx, gy):
            return
        self._last_drag_cell = (gx, gy)
        self.apply_tool_at(event.x, event.y)

    def on_canvas_right_click(self, event):
        self._last_drag_cell = None
        self.push_undo_state()
        gx = int(self.level_canvas.canvasx(event.x)) // TILE_SIZE
        gy = int(self.level_canvas.canvasy(event.y)) // TILE_SIZE
        if gx >= 0 and gy >= 0:
            self._clear_sheet_tile(gx, gy)
            self._set_cell(gx, gy, " ")
            self.update_status_label()
            self.redraw_level()

    def apply_tool_at(self, raw_x, raw_y):
        gx = int(self.level_canvas.canvasx(raw_x)) // TILE_SIZE
        gy = int(self.level_canvas.canvasy(raw_y)) // TILE_SIZE
        if gx < 0 or gy < 0:
            return
        tool = self.current_tool.get()
        if tool == "ERASE":
            self._clear_sheet_tile(gx, gy)
            self._set_cell(gx, gy, " ")
        elif tool == "STAGE_ELEM":
            elem_to_char = {
                "ground": "#",
                "brick": "B",
                "star": "?",
                "stair": "S",
                "pipe_top": "T",
                "pipe_bot": "T",
                "cave": "G",
                "bush_0": "b",
                "bush_1": "b",
                "water": " ",
            }
            sym = elem_to_char.get(self.selected_stage_element, "#")
            self._clear_sheet_tile(gx, gy)
            self._set_cell(gx, gy, sym)
        elif tool == "TILE":
            self._set_cell(gx, gy, "#")
        elif tool == "SS_TILE":
            if self.spritesheet_tile_tk_images:
                sel = self.spritesheet_listbox.curselection()
                idx = sel[0] if sel else self.selected_sheet_frame_id
                idx = max(0, min(idx, len(self.spritesheet_tile_tk_images) - 1))
                self.selected_sheet_frame_id = idx
                self._set_sheet_tile(gx, gy, idx)
            else:
                self._set_cell(gx, gy, "#")
        elif tool.startswith("SYM_"):
            sym = tool.split("_", 1)[1]
            if sym in (" ", "P", "E", "^", "="):
                self._clear_sheet_tile(gx, gy)
            self._set_cell(gx, gy, sym)
        self.update_status_label()
        self.redraw_level()

    def _draw_canvas_diamond(self, x1: int, y1: int, x2: int, y2: int) -> None:
        cx = (x1 + x2) // 2
        pad_x = 4
        top_y = y1 + 3
        mid_y = y1 + (TILE_SIZE // 2)
        bot_y = y2 - 3

        self.level_canvas.create_polygon(
            cx, top_y,
            x2 - pad_x, mid_y,
            cx, bot_y,
            x1 + pad_x, mid_y,
            fill="#38d9f5",
            outline="#0e5a7a",
            width=1,
        )
        crown_y = y1 + 7
        self.level_canvas.create_polygon(
            cx, top_y,
            x2 - pad_x - 2, crown_y,
            cx, crown_y + 2,
            x1 + pad_x + 2, crown_y,
            fill="#b8f5ff",
            outline="#1b82a8",
            width=1,
        )
        self.level_canvas.create_line(cx, crown_y + 2, cx, bot_y, fill="#1b82a8", width=1)

    def redraw_level(self):
        self.level_canvas.delete("all")
        rows = self.project["level_rows"]
        sheet_tiles = self.project.get("sheet_tiles") or {}
        h = len(rows) if rows else GRID_H
        w = max(GRID_W, max((len(r) for r in rows), default=GRID_W))
        self.level_canvas.config(scrollregion=(0, 0, w * TILE_SIZE, h * TILE_SIZE))

        active_stage = self._active_stage_name()
        st_photos = self.stage_themes_photos.get(active_stage) or {}
        st_grid_photos = self.stage_sheet_tile_photos.get(active_stage) or []

        sprites = self.project.get("sprites", {})
        dirt_photo = self._get_canvas_photo("dirt", sprites.get("dirt"), DIRT_TILE_SIZE, anchor_bottom=False)
        grass_photo = self._get_canvas_photo("grass", sprites.get("grass"), GRASS_TILE_SIZE, anchor_bottom=False)
        plank_photo = self._get_canvas_photo("plank", sprites.get("plank"), PLANK_TILE_SIZE, anchor_bottom=False)
        coin_photo = self._get_canvas_photo("coin", sprites.get("coin"), COIN_SPRITE_SIZE, anchor_bottom=False)
        player_photo = self._get_canvas_photo("player", sprites.get("player"), PLAYER_SPRITE_SIZE, anchor_bottom=True)
        enemy_photo = self._get_canvas_photo("enemy", sprites.get("enemy"), ENEMY_SPRITE_SIZE, anchor_bottom=True)

        def row_has_solid_above(tx, ty):
            if ty - 1 < 0 or ty - 1 >= len(rows):
                return False
            above_row = rows[ty - 1]
            return tx < len(above_row) and above_row[tx] in ("#", "B", "S", "U", "?", "!", "$")

        for y in range(h):
            row = rows[y] if y < len(rows) else ""
            for x in range(w):
                ch = row[x] if x < len(row) else " "
                x1, y1 = x * TILE_SIZE, y * TILE_SIZE
                x2, y2 = x1 + TILE_SIZE, y1 + TILE_SIZE

                st_idx = sheet_tiles.get(f"{x},{y}")
                has_st = st_idx is not None and 0 <= st_idx < len(self.spritesheet_tile_tk_images)

                if has_st:
                    self.level_canvas.create_image(x1, y1, anchor="nw", image=self.spritesheet_tile_tk_images[st_idx])
                elif ch == "#":
                    if "ground" in st_photos:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=st_photos["ground"])
                    elif dirt_photo:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=dirt_photo)
                    elif self.tilesheet_tk_images and self.selected_tile_id < len(self.tilesheet_tk_images):
                        self.level_canvas.create_image(
                            x1, y1, anchor="nw", image=self.tilesheet_tk_images[self.selected_tile_id]
                        )
                    elif st_grid_photos:
                        self.level_canvas.create_image(
                            x1, y1, anchor="nw", image=st_grid_photos[self.selected_tile_id % len(st_grid_photos)]
                        )
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y2, fill="#7a5234", outline="#4a321f")
                    if not row_has_solid_above(x, y) and grass_photo:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=grass_photo)
                elif ch == "=":
                    if plank_photo:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=plank_photo)
                    elif "stair" in st_photos:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=st_photos["stair"])
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y1 + 10, fill="#b08048", outline="#5c4224")
                elif ch == "B":
                    if "brick" in st_photos:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=st_photos["brick"])
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y2, fill="#c85a32", outline="#4a2210")
                elif ch in ("?", "!", "$"):
                    if "star" in st_photos:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=st_photos["star"])
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y2, fill="#e6b82e", outline="#5c4200")
                elif ch in ("S", "U"):
                    if "stair" in st_photos:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=st_photos["stair"])
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y2, fill="#9aa4b8", outline="#333")
                elif ch == "T":
                    has_pipe_above = y > 0 and len(rows[y - 1]) > x and rows[y - 1][x] == "T"
                    p_key = "pipe_bot" if has_pipe_above else "pipe_top"
                    if p_key in st_photos:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=st_photos[p_key])
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y2, fill="#38a858", outline="#184a28")
                elif ch == "b":
                    b_photo = st_photos.get("bush_0") or st_photos.get("bush_1")
                    if b_photo:
                        self.level_canvas.create_image(x1 + TILE_SIZE // 2, y2, anchor="s", image=b_photo)
                    else:
                        self.level_canvas.create_oval(x1 + 2, y1 + 8, x2 - 2, y2, fill="#3c9c44", outline="#1d5422")
                elif ch == "^":
                    self.level_canvas.create_polygon(
                        x1 + 3, y2, x1 + TILE_SIZE // 2, y1 + 8, x2 - 3, y2, fill="#d2d6e0", outline="#555"
                    )
                elif ch == "o":
                    if coin_photo:
                        self.level_canvas.create_image(
                            x1 + (TILE_SIZE - COIN_SPRITE_SIZE[0]) // 2,
                            y1 + (TILE_SIZE - COIN_SPRITE_SIZE[1]) // 2,
                            anchor="nw",
                            image=coin_photo,
                        )
                    else:
                        self._draw_canvas_diamond(x1, y1, x2, y2)
                elif ch == "P":
                    if player_photo:
                        self.level_canvas.create_image(x1 + TILE_SIZE // 2, y2, anchor="s", image=player_photo)
                    else:
                        self.level_canvas.create_rectangle(x1 + 3, y1 + 3, x2 - 3, y2 - 2, fill="#e84646", outline="#5c1414")
                elif ch == "E":
                    if enemy_photo:
                        self.level_canvas.create_image(x1 + TILE_SIZE // 2, y2, anchor="s", image=enemy_photo)
                    else:
                        self.level_canvas.create_rectangle(x1 + 3, y1 + 3, x2 - 3, y2 - 2, fill="#8c46be", outline="#381654")
                elif ch == "G":
                    if "cave" in st_photos:
                        self.level_canvas.create_image(x1 + TILE_SIZE // 2, y2, anchor="s", image=st_photos["cave"])
                    else:
                        self.level_canvas.create_rectangle(x1 + 3, y2 - MAX_SPRITE_H, x2 - 3, y2, fill="#f0c828", outline="#222")
                elif ch in ("M", "V"):
                    self.level_canvas.create_rectangle(x1, y1 + 6, x2, y2 - 6, fill="#969eb2", outline="#333")
                    self.level_canvas.create_text(
                        x1 + TILE_SIZE // 2, y1 + TILE_SIZE // 2, text=ch, fill="#111", font=("Arial", 9, "bold")
                    )
                else:
                    self.level_canvas.create_rectangle(x1, y1, x2, y2, outline="#9ecbff")

                if active_stage == "stage_02.png" and y == h - 1 and ch == " " and "water" in st_photos:
                    self.level_canvas.create_image(x1, y2 - 14, anchor="nw", image=st_photos["water"])

    def new_project(self):
        if messagebox.askyesno("Neues Spiel", "Ungespeicherte Änderungen gehen verloren. Fortfahren?"):
            NewProjectDialog(self.root, self._create_new_project_with_meta)

    def _create_new_project_with_meta(self, title, author):
        self.project_file = None
        self.init_new_project_data(title=title, author=author)
        self.tilesheet_tk_images.clear()
        self.spritesheet_tk_images.clear()
        self.spritesheet_tile_tk_images.clear()
        self.spritesheet_preview_tk_images.clear()
        self.canvas_sprite_cache.clear()
        self.populate_default_tiles()
        self.spritesheet_listbox.delete(0, tk.END)
        self.spritesheet_listbox.insert(tk.END, "Kein Spritesheet geladen")
        self.update_sheet_preview(-1)
        self._auto_load_giana_assets_on_startup()
        self._build_all_stage_canvas_assets()
        self.selected_stage_sheet.set(self.project.get("active_stage_sheet") or "stage_01.png")
        self.refresh_stage_ui()
        self.refresh_available_spritesheets()
        self.update_status_label()
        self.redraw_level()

    def import_ascii_level(self):
        initial_dir = os.path.join(str(self.app_root), LEVELS_DIRNAME)
        if not os.path.isdir(initial_dir):
            initial_dir = str(self.app_root)
        path = filedialog.askopenfilename(
            title="ASCII-Level (.txt) laden",
            initialdir=initial_dir,
            filetypes=[("Textdateien", "*.txt"), ("Alle Dateien", "*.*")],
        )
        if not path:
            return
        with open(path, "r", encoding="utf-8") as f:
            rows = [line.rstrip("\n") for line in f.read().splitlines() if line.strip() != ""]
        if rows:
            self.push_undo_state()
            self.project["level_rows"] = rows
            self.project["level_name"] = os.path.splitext(os.path.basename(path))[0]
            self.update_status_label()
            self.redraw_level()

    def export_ascii_level(self):
        initial_dir = os.path.join(str(self.app_root), LEVELS_DIRNAME)
        if not os.path.isdir(initial_dir):
            initial_dir = str(self.app_root)
        path = filedialog.asksaveasfilename(
            initialdir=initial_dir,
            defaultextension=".txt",
            filetypes=[("Textdateien", "*.txt")],
        )
        if path:
            safe_mkdir(_Path(path).parent, self.app_root)
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(self.project["level_rows"]) + "\n")
            messagebox.showinfo("Exportiert", f"ASCII-Level gespeichert unter:\n{path}")

    def load_project(self):
        path = filedialog.askopenfilename(
            initialdir=str(self.app_root),
            filetypes=[("don24crk Projekt", "*.d24 *.json")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if not isinstance(loaded, dict):
                raise ValueError("Projektdatei ist kein JSON-Objekt.")
            self.project = loaded
            self.project.setdefault("title", APP_TITLE)
            self.project.setdefault("author", "don24crk")
            self.project["engine"] = GIANA_ENGINE_FILENAME
            self.project["core_engine"] = ENGINE_CORE_FILENAME
            self.project.setdefault("assets_dir", GIANA_ASSETS_DIRNAME)
            self.project.setdefault("std_assets_dir", ASSETS_DIRNAME)
            if not self.project.get("level_rows"):
                self.project["level_rows"] = self._default_rows()
            self.project.setdefault("sheet_tiles", {})
            self.project.setdefault("giana_sheets", {})
            self.project.setdefault("active_stage_sheet", "stage_01.png")
            self.project.setdefault("player_sheet_coords", copy.deepcopy(PLAYER_SHEET_COORDS))
            self.project.setdefault("enemy_sheet_coords", copy.deepcopy(ENEMY_SHEET_COORDS))
            self.project.setdefault("gamepad", {"enabled": True, "deadzone": 0.35})
            self.project.setdefault("sprites", {})
            self.project.setdefault("screens", {"title_text": self.project["title"].upper(), "gameover_text": "GAME OVER"})
            self.project.setdefault("audio", {"bgm": None, "jump_sfx": None})
            self.project.setdefault("player_frames", [])
            self.project.setdefault("enemy_frames", [])
            self.project.setdefault("tile_variants", {})
            self.project.setdefault("spritesheets", [])
            self.project.setdefault("tilesheets", [])
            self._integrate_named_giana_sheets()
            self._build_all_stage_canvas_assets()
            self.selected_stage_sheet.set(self.project.get("active_stage_sheet") or "stage_01.png")
            self.refresh_stage_ui()
            self.project_file = path
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.canvas_sprite_cache.clear()
            self.refresh_available_spritesheets()
            if self.project.get("tilesheet") and os.path.exists(self.project["tilesheet"]):
                self.slice_tilesheet(self.project["tilesheet"])
            if self.project.get("spritesheet") and os.path.exists(self.project["spritesheet"]):
                fw, fh = clamp_max_24x21(
                    self.project.get("spritesheet_frame_w", MAX_SPRITE_W),
                    self.project.get("spritesheet_frame_h", MAX_SPRITE_H),
                )
                self.sheet_fw_var.set(str(fw))
                self.sheet_fh_var.set(str(fh))
                self.slice_spritesheet(self.project["spritesheet"], fw, fh)
            self.update_status_label()
            self.redraw_level()
            messagebox.showinfo("Geladen", "Spielprojekt erfolgreich geladen!")
        except Exception as e:
            messagebox.showerror("Fehler", f"Projekt konnte nicht geladen werden:\n{e}")

    def save_project(self):
        if not self.project_file:
            self.save_project_as()
        else:
            safe_mkdir(_Path(self.project_file).parent, self.app_root)
            with open(self.project_file, "w", encoding="utf-8") as f:
                json.dump(self.project, f, indent=4)
            messagebox.showinfo("Gespeichert", f"Gespeichert unter:\n{self.project_file}")

    def save_project_as(self):
        path = filedialog.asksaveasfilename(
            initialdir=str(self.app_root),
            defaultextension=".d24",
            filetypes=[("don24crk Projekt", "*.d24"), ("JSON", "*.json")],
        )
        if path:
            self.project_file = path
            self.save_project()

    def open_player_editor(self):
        save_path = self.project["sprites"].get("player") or os.path.join(self.assets_dir, "player_sprite.png")
        SpriteEditorWindow(self.root, "Player Sprite erstellen (max 24x21)", save_path, self.on_player_saved)

    def load_player_sprite(self):
        paths = filedialog.askopenfilenames(title="Player Sprite(s) / Player.png laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return
        saved_paths: list[str] = []
        for idx, path in enumerate(paths):
            low = os.path.basename(path).lower()
            raw_surf = make_sheet_background_transparent(load_pygame_image_alpha(path))
            if low in ("player.png", "giana_sisters.png") or (
                raw_surf.get_width() > MAX_SPRITE_W * 2 or raw_surf.get_height() > MAX_SPRITE_H * 2
            ):
                sheet_dest = os.path.join(self.assets_dir, "Player.png" if low == "player.png" else os.path.basename(path))
                pygame.image.save(raw_surf, sheet_dest)
                self.project.setdefault("giana_sheets", {})["player.png"] = sheet_dest
                coord_frames = self._extract_player_sheet_coords(sheet_dest)
                if coord_frames:
                    for c_idx, cf_path in enumerate(coord_frames):
                        c_surf = load_pygame_image_alpha(cf_path)
                        out_f = os.path.join(self.assets_dir, f"player_frame_{c_idx}.png")
                        pygame.image.save(c_surf, out_f)
                        saved_paths.append(out_f)
                    continue

            processed = process_sprite_or_tile_surface(
                raw_surf, PLAYER_SPRITE_SIZE, trim=True, semi_transparent=False, keep_aspect=True
            )
            base_name = os.path.splitext(os.path.basename(path))[0]
            fname = f"player_sprite_{base_name}.png" if len(paths) == 1 else f"player_sprite_{idx}_{base_name}.png"
            dest = os.path.join(self.assets_dir, fname)
            pygame.image.save(processed, dest)
            saved_paths.append(dest)

        if not saved_paths:
            return
        pygame.image.save(load_pygame_image_alpha(saved_paths[0]), os.path.join(self.std_assets_dir, "sprites", "player.png"))
        self.project["player_frames"] = saved_paths
        self.project["sprites"]["player"] = saved_paths[0]
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()
        if len(saved_paths) == 1:
            messagebox.showinfo("Player Sprite", "Player Sprite auf max. 24x21 px gesetzt!")
        else:
            messagebox.showinfo("Player Sprites", f"{len(saved_paths)} Player Sprites (max. 24x21 px) geladen!")

    def on_player_saved(self, path):
        self.project["sprites"]["player"] = path
        self.project["player_frames"] = [path]
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()

    def open_enemy_editor(self):
        save_path = self.project["sprites"].get("enemy") or os.path.join(self.assets_dir, "enemy_sprite.png")
        SpriteEditorWindow(self.root, "Gegner Sprite erstellen (max 24x21)", save_path, self.on_enemy_saved)

    def load_enemy_sprite(self):
        paths = filedialog.askopenfilenames(title="Gegner Sprite(s) / Enemies.png laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return
        saved_paths: list[str] = []
        for idx, path in enumerate(paths):
            low = os.path.basename(path).lower()
            raw_surf = make_sheet_background_transparent(load_pygame_image_alpha(path))
            if low == "enemies.png" or (
                raw_surf.get_width() > MAX_SPRITE_W * 2 or raw_surf.get_height() > MAX_SPRITE_H * 2
            ):
                sheet_dest = os.path.join(self.assets_dir, "Enemies.png")
                pygame.image.save(raw_surf, sheet_dest)
                self.project.setdefault("giana_sheets", {})["enemies.png"] = sheet_dest
                coord_frames = self._extract_enemies_sheet_coords(sheet_dest)
                if coord_frames:
                    for c_idx, cf_path in enumerate(coord_frames):
                        c_surf = load_pygame_image_alpha(cf_path)
                        out_f = os.path.join(self.assets_dir, f"enemy_frame_{c_idx}.png")
                        pygame.image.save(c_surf, out_f)
                        saved_paths.append(out_f)
                    continue

            processed = process_sprite_or_tile_surface(
                raw_surf, ENEMY_SPRITE_SIZE, trim=True, semi_transparent=False, keep_aspect=True
            )
            base_name = os.path.splitext(os.path.basename(path))[0]
            fname = f"enemy_sprite_{base_name}.png" if len(paths) == 1 else f"enemy_sprite_{idx}_{base_name}.png"
            dest = os.path.join(self.assets_dir, fname)
            pygame.image.save(processed, dest)
            saved_paths.append(dest)

        if not saved_paths:
            return
        pygame.image.save(load_pygame_image_alpha(saved_paths[0]), os.path.join(self.std_assets_dir, "sprites", "enemy.png"))
        self.project["enemy_frames"] = saved_paths
        self.project["sprites"]["enemy"] = saved_paths[0]
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()
        if len(saved_paths) == 1:
            messagebox.showinfo("Gegner Sprite", "Gegner Sprite auf max. 24x21 px gesetzt!")
        else:
            messagebox.showinfo("Gegner Sprites", f"{len(saved_paths)} Gegner Sprites (max. 24x21 px) geladen!")

    def on_enemy_saved(self, path):
        self.project["sprites"]["enemy"] = path
        self.project["enemy_frames"] = [path]
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()

    def load_tile_sprite(self):
        dlg = tk.Toplevel(self.root)
        apply_maker_icon(dlg, self.assets_dir)
        dlg.title("Tile Sprite laden (max 24x21)")
        dlg.geometry("330x230")
        dlg.grab_set()

        tk.Label(dlg, text="Für welches Tile soll das Bild verwendet werden?", font=("Arial", 10, "bold")).pack(pady=10)
        choice = tk.StringVar(value="dirt")
        for key, (label, _, _) in self.TILE_SPRITE_SPECS.items():
            tk.Radiobutton(dlg, text=label, variable=choice, value=key).pack(anchor="w", padx=30)

        semi_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            dlg,
            text=f"Halbtransparent ({SEMI_TRANSPARENT_ALPHA}/255)",
            variable=semi_var,
        ).pack(anchor="w", padx=30, pady=(6, 0))

        def pick_file():
            key = choice.get()
            paths = filedialog.askopenfilenames(title=f"Tile Sprite(s) für {key} laden", filetypes=IMAGE_FILETYPES)
            if not paths:
                return
            _, target_size, trim_flag = self.TILE_SPRITE_SPECS[key]
            saved_paths: list[str] = []
            for idx, path in enumerate(paths):
                raw = make_sheet_background_transparent(load_pygame_image_alpha(path))
                processed = process_sprite_or_tile_surface(
                    raw,
                    target_size,
                    trim=trim_flag,
                    semi_transparent=semi_var.get(),
                    alpha_value=SEMI_TRANSPARENT_ALPHA,
                    keep_aspect=False if key in ("dirt", "grass", "plank") else True,
                )
                base_name = os.path.splitext(os.path.basename(path))[0]
                fname = f"tile_{key}_{base_name}.png" if len(paths) == 1 else f"tile_{key}_{idx}_{base_name}.png"
                dest = os.path.join(self.assets_dir, fname)
                pygame.image.save(processed, dest)
                saved_paths.append(dest)
            self.project["sprites"][key] = saved_paths[0]
            self.project.setdefault("tile_variants", {})[key] = saved_paths
            if key in ("dirt", "grass", "plank", "coin"):
                std_sub = "sprites" if key == "coin" else "tiles"
                pygame.image.save(load_pygame_image_alpha(saved_paths[0]), os.path.join(self.std_assets_dir, std_sub, f"{key}.png"))
            self.canvas_sprite_cache.clear()
            dlg.destroy()
            self.update_status_label()
            self.redraw_level()
            messagebox.showinfo("Tile Sprite", f"{len(saved_paths)} Tile Sprite(s) für '{key}' gesetzt!")

        tk.Button(dlg, text="Datei(en) auswählen...", bg="#4CAF50", fg="white", command=pick_file).pack(pady=14)

    def _infer_grid_cell_size(self, width: int, height: int) -> tuple[int, int]:
        for fw, fh in (
            (MAX_SPRITE_W, MAX_SPRITE_H),
            (TILE_SIZE, TILE_SIZE),
            (16, 16),
            (32, 32),
            (48, 48),
            (64, 64),
        ):
            if width >= fw and height >= fh and (width % fw == 0 or height % fh == 0):
                return clamp_max_24x21(fw, fh)
        return clamp_max_24x21(min(MAX_SPRITE_W, width), min(MAX_SPRITE_H, height))

    def slice_spritesheet(self, path, frame_w, frame_h):
        frame_w, frame_h = clamp_max_24x21(frame_w, frame_h)
        sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(path))
        sw, sh = sheet_surf.get_size()
        cols = max(1, sw // frame_w)
        rows = max(1, sh // frame_h)

        self.spritesheet_tk_images.clear()
        self.spritesheet_tile_tk_images.clear()
        self.spritesheet_preview_tk_images.clear()
        self.spritesheet_listbox.delete(0, tk.END)

        frame_cache_dir = str(safe_mkdir(_Path(self.cache_dir) / "spritesheet_frames", self.app_root))
        base_tag = os.path.splitext(os.path.basename(path))[0]
        count = 0
        for r in range(rows):
            for c in range(cols):
                rect = pygame.Rect(c * frame_w, r * frame_h, frame_w, frame_h)
                if rect.right <= sw and rect.bottom <= sh:
                    cell = sheet_surf.subsurface(rect).copy()
                    tile_surf = process_sprite_or_tile_surface(
                        cell, (MAX_SPRITE_W, MAX_SPRITE_H), trim=False, semi_transparent=False, keep_aspect=True
                    )
                    tile_scaled = pygame.transform.scale(tile_surf, (TILE_SIZE, TILE_SIZE)).convert_alpha()
                    out_tile_png = os.path.join(frame_cache_dir, f"{base_tag}_tile_{count}.png")
                    pygame.image.save(tile_scaled, out_tile_png)
                    tk_tile = tk.PhotoImage(file=out_tile_png)

                    prev_surf = fit_sprite_to_box(cell, MAX_SPRITE_W, MAX_SPRITE_H, anchor_bottom=True)
                    prev_scaled = pygame.transform.scale(prev_surf, (42, 37)).convert_alpha()
                    out_prev_png = os.path.join(frame_cache_dir, f"{base_tag}_prev_{count}.png")
                    pygame.image.save(prev_scaled, out_prev_png)
                    tk_prev = tk.PhotoImage(file=out_prev_png)

                    self.spritesheet_tile_tk_images.append(tk_tile)
                    self.spritesheet_preview_tk_images.append(tk_prev)
                    self.spritesheet_listbox.insert(tk.END, f"Frame {count} ({c},{r}) -> {MAX_SPRITE_W}x{MAX_SPRITE_H}")
                    count += 1

        if count == 0:
            cell = sheet_surf.subsurface(pygame.Rect(0, 0, min(sw, frame_w), min(sh, frame_h))).copy()
            tile_surf = process_sprite_or_tile_surface(
                cell, (MAX_SPRITE_W, MAX_SPRITE_H), trim=False, semi_transparent=False, keep_aspect=True
            )
            tile_scaled = pygame.transform.scale(tile_surf, (TILE_SIZE, TILE_SIZE)).convert_alpha()
            out_tile_png = os.path.join(frame_cache_dir, f"{base_tag}_tile_0.png")
            pygame.image.save(tile_scaled, out_tile_png)
            tk_tile = tk.PhotoImage(file=out_tile_png)
            prev_scaled = pygame.transform.scale(tile_surf, (42, 37)).convert_alpha()
            out_prev_png = os.path.join(frame_cache_dir, f"{base_tag}_prev_0.png")
            pygame.image.save(prev_scaled, out_prev_png)
            tk_prev = tk.PhotoImage(file=out_prev_png)
            self.spritesheet_tile_tk_images.append(tk_tile)
            self.spritesheet_preview_tk_images.append(tk_prev)
            self.spritesheet_listbox.insert(tk.END, f"Frame 0 (0,0) -> {MAX_SPRITE_W}x{MAX_SPRITE_H}")
            count = 1

        self.spritesheet_tk_images.extend(self.spritesheet_tile_tk_images)
        self.spritesheet_tk_images.extend(self.spritesheet_preview_tk_images)
        self.selected_sheet_frame_id = 0
        self.spritesheet_listbox.select_set(0)
        self.update_sheet_preview(0)

    def load_spritesheet(self):
        paths = filedialog.askopenfilenames(title="Spritesheet(s) laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return
        existing = list(self.project.get("spritesheets") or [])
        for p in paths:
            if p not in existing:
                existing.append(p)
        self.project["spritesheets"] = existing
        chosen_path = paths[0]
        self.project["spritesheet"] = chosen_path

        raw_sheet = make_sheet_background_transparent(load_pygame_image_alpha(chosen_path))
        fw, fh = self._infer_grid_cell_size(raw_sheet.get_width(), raw_sheet.get_height())
        self.project["spritesheet_frame_w"] = fw
        self.project["spritesheet_frame_h"] = fh
        self.sheet_fw_var.set(str(fw))
        self.sheet_fh_var.set(str(fh))
        self.slice_spritesheet(chosen_path, fw, fh)
        self.refresh_available_spritesheets()
        self.current_tool.set("SS_TILE")
        self.update_status_label()
        self.redraw_level()
        messagebox.showinfo(
            "Spritesheet geladen",
            f"{len(paths)} Spritesheet(s) geladen. Aktives Sheet: {os.path.basename(chosen_path)} "
            f"({len(self.spritesheet_tile_tk_images)} Frames, max {MAX_SPRITE_W}x{MAX_SPRITE_H} px).",
        )

    def _assign_selected_frame_to_role(self, role: str):
        if not self.spritesheet_tile_tk_images:
            messagebox.showwarning("Kein Spritesheet", "Bitte zuerst ein Spritesheet laden.")
            return
        sel = self.spritesheet_listbox.curselection()
        idx = sel[0] if sel else self.selected_sheet_frame_id
        idx = max(0, min(idx, len(self.spritesheet_tile_tk_images) - 1))
        self.selected_sheet_frame_id = idx

        ss_path = self.project.get("spritesheet")
        if not ss_path or not os.path.isfile(ss_path):
            return
        fw, fh = clamp_max_24x21(
            self.project.get("spritesheet_frame_w", MAX_SPRITE_W),
            self.project.get("spritesheet_frame_h", MAX_SPRITE_H),
        )
        sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(ss_path))
        cols = max(1, sheet_surf.get_width() // fw)
        r, c = divmod(idx, cols)
        rect = pygame.Rect(c * fw, r * fh, fw, fh)
        if rect.right <= sheet_surf.get_width() and rect.bottom <= sheet_surf.get_height():
            cell = sheet_surf.subsurface(rect).copy()
        else:
            cell = sheet_surf.copy()

        target_size = PLAYER_SPRITE_SIZE if role == "player" else ENEMY_SPRITE_SIZE
        processed = process_sprite_or_tile_surface(cell, target_size, trim=True, semi_transparent=False, keep_aspect=True)
        dest = os.path.join(self.assets_dir, f"{role}_from_sheet_{idx}.png")
        pygame.image.save(processed, dest)
        pygame.image.save(processed, os.path.join(self.std_assets_dir, "sprites", f"{role}.png"))
        self.project["sprites"][role] = dest
        self.project[f"{role}_frames"] = [dest]
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()
        messagebox.showinfo("Sprite zugewiesen", f"Frame #{idx} wurde als {role.capitalize()} Sprite (max 24x21) gesetzt.")

    def assign_frame_to_player(self):
        self._assign_selected_frame_to_role("player")

    def assign_frame_to_enemy(self):
        self._assign_selected_frame_to_role("enemy")

    def slice_tilesheet(self, path):
        sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(path))
        sw, sh = sheet_surf.get_size()
        self.tilesheet_tk_images.clear()
        self.tile_listbox.delete(0, tk.END)
        tile_cache_dir = str(safe_mkdir(_Path(self.cache_dir) / "tilesheet_tiles", self.app_root))
        base_tag = os.path.splitext(os.path.basename(path))[0]
        idx = 0
        for y in range(0, sh, TILE_SIZE):
            for x in range(0, sw, TILE_SIZE):
                if x + TILE_SIZE <= sw and y + TILE_SIZE <= sh:
                    cell = sheet_surf.subsurface(pygame.Rect(x, y, TILE_SIZE, TILE_SIZE)).copy()
                    out_png = os.path.join(tile_cache_dir, f"{base_tag}_t_{idx}.png")
                    pygame.image.save(cell, out_png)
                    self.tilesheet_tk_images.append(tk.PhotoImage(file=out_png))
                    self.tile_listbox.insert(tk.END, f"Tile {idx} ({x},{y})")
                    idx += 1
        if idx > 0:
            self.selected_tile_id = 0
            self.tile_listbox.select_set(0)

    def load_tilesheet(self):
        paths = filedialog.askopenfilenames(title="Tilesheet(s) / Stage_01 / Stage_02 laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return
        existing = list(self.project.get("tilesheets") or [])
        g_sheets = self.project.setdefault("giana_sheets", {})
        for p in paths:
            if p not in existing:
                existing.append(p)
            low = os.path.basename(p).lower()
            if low in ("stage_01.png", "stage_02.png"):
                dest_g = os.path.join(self.assets_dir, os.path.basename(p))
                try:
                    shutil.copy2(p, dest_g)
                except OSError:
                    dest_g = p
                g_sheets[low] = dest_g
                self.selected_stage_sheet.set(low)
                self.project["active_stage_sheet"] = low
        self.project["tilesheets"] = existing
        path = paths[0]
        self.project["tilesheet"] = path
        self.slice_tilesheet(path)
        self._build_all_stage_canvas_assets()
        self.refresh_stage_ui()
        self.current_tool.set("STAGE_ELEM" if g_sheets else "TILE")
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()
        messagebox.showinfo("Tilesheet geladen", f"{len(paths)} Tilesheet(s) geladen!")

    def edit_title_screen(self):
        dlg = tk.Toplevel(self.root)
        apply_maker_icon(dlg, self.assets_dir)
        dlg.title("Title Screen erstellen")
        dlg.geometry("420x210")
        dlg.grab_set()

        tk.Label(dlg, text="Titeltext:").pack(anchor="w", padx=12, pady=(12, 2))
        txt_var = tk.StringVar(value=self.project["screens"].get("title_text", self.project["title"].upper()))
        tk.Entry(dlg, textvariable=txt_var, width=48).pack(padx=12)

        bg_var = tk.StringVar(value=self.project["screens"].get("title_bg") or "")
        tk.Label(dlg, text="Hintergrundbild (optional):").pack(anchor="w", padx=12, pady=(10, 2))
        row = tk.Frame(dlg)
        row.pack(fill=tk.X, padx=12)
        tk.Entry(row, textvariable=bg_var).pack(side=tk.LEFT, fill=tk.X, expand=True)

        def browse_bg():
            p = filedialog.askopenfilename(filetypes=IMAGE_FILETYPES)
            if p:
                bg_var.set(p)

        tk.Button(row, text="...", command=browse_bg).pack(side=tk.LEFT, padx=4)

        def save_title():
            self.project["screens"]["title_text"] = txt_var.get().strip() or self.project["title"].upper()
            self.project["screens"]["title_bg"] = bg_var.get().strip() or None
            dlg.destroy()
            self.update_status_label()

        tk.Button(dlg, text="Speichern", bg="#4CAF50", fg="white", command=save_title).pack(pady=16)

    def edit_gameover_screen(self):
        dlg = tk.Toplevel(self.root)
        apply_maker_icon(dlg, self.assets_dir)
        dlg.title("Gameover Screen erstellen")
        dlg.geometry("420x210")
        dlg.grab_set()

        tk.Label(dlg, text="Gameover Text:").pack(anchor="w", padx=12, pady=(12, 2))
        txt_var = tk.StringVar(value=self.project["screens"].get("gameover_text", "GAME OVER"))
        tk.Entry(dlg, textvariable=txt_var, width=48).pack(padx=12)

        bg_var = tk.StringVar(value=self.project["screens"].get("gameover_bg") or "")
        tk.Label(dlg, text="Hintergrundbild (optional):").pack(anchor="w", padx=12, pady=(10, 2))
        row = tk.Frame(dlg)
        row.pack(fill=tk.X, padx=12)
        tk.Entry(row, textvariable=bg_var).pack(side=tk.LEFT, fill=tk.X, expand=True)

        def browse_bg():
            p = filedialog.askopenfilename(filetypes=IMAGE_FILETYPES)
            if p:
                bg_var.set(p)

        tk.Button(row, text="...", command=browse_bg).pack(side=tk.LEFT, padx=4)

        def save_go():
            self.project["screens"]["gameover_text"] = txt_var.get().strip() or "GAME OVER"
            self.project["screens"]["gameover_bg"] = bg_var.get().strip() or None
            dlg.destroy()
            self.update_status_label()

        tk.Button(dlg, text="Speichern", bg="#4CAF50", fg="white", command=save_go).pack(pady=16)

    def edit_options_screen(self):
        opts = self.project["screens"].setdefault("options", {})
        ctrl = opts.setdefault(
            "controls",
            {
                "left": "A / Pfeil links / Pad Stick-X",
                "right": "D / Pfeil rechts / Pad Stick-X",
                "jump": "Space / W / Pfeil hoch / Z / Pad A",
                "pause": "P / ESC / Pad Start",
                "mute": "M",
            },
        )

        dlg = tk.Toplevel(self.root)
        apply_maker_icon(dlg, self.assets_dir)
        dlg.title("Options Screen Erstellen")
        dlg.geometry("460x430")
        dlg.grab_set()

        tk.Label(dlg, text="Options-Titel:").pack(anchor="w", padx=12, pady=(10, 2))
        title_var = tk.StringVar(value=opts.get("title", "OPTIONEN"))
        tk.Entry(dlg, textvariable=title_var, width=48).pack(padx=12)

        tk.Label(dlg, text="Hintergrundbild (optional):").pack(anchor="w", padx=12, pady=(8, 2))
        bg_row = tk.Frame(dlg)
        bg_row.pack(fill=tk.X, padx=12)
        bg_var = tk.StringVar(value=opts.get("bg", ""))
        tk.Entry(bg_row, textvariable=bg_var).pack(side=tk.LEFT, fill=tk.X, expand=True)

        def browse_bg():
            p = filedialog.askopenfilename(filetypes=IMAGE_FILETYPES)
            if p:
                bg_var.set(p)

        tk.Button(bg_row, text="...", command=browse_bg).pack(side=tk.LEFT, padx=4)

        tk.Label(dlg, text="Lautstärke (0.0 - 1.0):").pack(anchor="w", padx=12, pady=(8, 2))
        vol_var = tk.StringVar(value=str(opts.get("volume", 0.8)))
        tk.Entry(dlg, textvariable=vol_var, width=16).pack(anchor="w", padx=12)

        muted_var = tk.BooleanVar(value=bool(opts.get("muted", False)))
        tk.Checkbutton(dlg, text="Audio stummgeschaltet (Mute)", variable=muted_var).pack(anchor="w", padx=12, pady=4)

        fs_var = tk.BooleanVar(value=bool(opts.get("fullscreen", False)))
        tk.Checkbutton(dlg, text="Vollbildmodus (Fullscreen)", variable=fs_var).pack(anchor="w", padx=12, pady=2)

        tk.Label(dlg, text="Auflösung (z.B. 960x540):").pack(anchor="w", padx=12, pady=(6, 2))
        res_var = tk.StringVar(value=str(opts.get("resolution", "960x540")))
        tk.Entry(dlg, textvariable=res_var, width=20).pack(anchor="w", padx=12)

        tk.Label(dlg, text="Steuerung (Links / Rechts / Sprung):").pack(anchor="w", padx=12, pady=(8, 2))
        left_var = tk.StringVar(value=ctrl.get("left", "A / Pfeil links / Pad Stick-X"))
        right_var = tk.StringVar(value=ctrl.get("right", "D / Pfeil rechts / Pad Stick-X"))
        jump_var = tk.StringVar(value=ctrl.get("jump", "Space / W / Pfeil hoch / Z / Pad A"))
        tk.Entry(dlg, textvariable=left_var, width=48).pack(padx=12, pady=1)
        tk.Entry(dlg, textvariable=right_var, width=48).pack(padx=12, pady=1)
        tk.Entry(dlg, textvariable=jump_var, width=48).pack(padx=12, pady=1)

        def save_opts():
            try:
                vol = max(0.0, min(1.0, float(vol_var.get())))
            except ValueError:
                vol = 0.8
            opts["title"] = title_var.get().strip() or "OPTIONEN"
            opts["bg"] = bg_var.get().strip()
            opts["volume"] = vol
            opts["muted"] = bool(muted_var.get())
            opts["fullscreen"] = bool(fs_var.get())
            opts["resolution"] = res_var.get().strip() or "960x540"
            ctrl["left"] = left_var.get().strip() or "A / Pfeil links / Pad Stick-X"
            ctrl["right"] = right_var.get().strip() or "D / Pfeil rechts / Pad Stick-X"
            ctrl["jump"] = jump_var.get().strip() or "Space / W / Pfeil hoch / Z / Pad A"
            dlg.destroy()
            self.update_status_label()
            messagebox.showinfo("Options Screen", "Options Screen gespeichert!")

        tk.Button(dlg, text="Speichern", bg="#4CAF50", fg="white", command=save_opts).pack(pady=12)

    def import_music(self):
        path = filedialog.askopenfilename(
            title="Musik importieren",
            filetypes=[("Audio Dateien", "*.mp3 *.wav *.ogg"), ("Alle Dateien", "*.*")],
        )
        if path:
            dest = os.path.join(self.assets_dir, "bgm" + os.path.splitext(path)[1].lower())
            try:
                shutil.copy2(path, dest)
            except OSError:
                dest = path
            try:
                shutil.copy2(dest, os.path.join(self.std_assets_dir, "sounds", os.path.basename(dest)))
            except OSError:
                pass
            self.project["audio"]["bgm"] = dest
            self.update_status_label()
            messagebox.showinfo("Musik importiert", f"Hintergrundmusik gesetzt:\n{os.path.basename(dest)}")

    def import_sound(self):
        path = filedialog.askopenfilename(
            title="Sound importieren",
            filetypes=[("Audio Dateien", "*.mp3 *.wav *.ogg"), ("Alle Dateien", "*.*")],
        )
        if path:
            dest = os.path.join(self.assets_dir, "jump" + os.path.splitext(path)[1].lower())
            try:
                shutil.copy2(path, dest)
            except OSError:
                dest = path
            try:
                shutil.copy2(dest, os.path.join(self.std_assets_dir, "sounds", os.path.basename(dest)))
            except OSError:
                pass
            self.project["audio"]["jump_sfx"] = dest
            self.update_status_label()
            messagebox.showinfo("Sound importiert", f"Sprung-Sound gesetzt:\n{os.path.basename(dest)}")

    def _load_external_engine_source(self, filename: str, fallback_source: str) -> str:
        app_root = str(self.app_root)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.join(app_root, filename),
            os.path.join(script_dir, filename),
        ]
        for cand in candidates:
            if os.path.isfile(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as f:
                        content = f.read()
                    if content.strip():
                        return content
                except OSError:
                    pass
        return fallback_source

    def _copy_asset_if_exists(self, src_path, dst_path):
        if src_path and os.path.isfile(src_path):
            safe_mkdir(_Path(dst_path).parent, self.app_root)
            if os.path.abspath(src_path) != os.path.abspath(dst_path):
                try:
                    shutil.copy2(src_path, dst_path)
                except OSError:
                    pass
            return os.path.basename(dst_path)
        return None

    def prepare_build_directory(self, build_dir):
        build_path = safe_mkdir(_Path(build_dir), self.app_root)
        build_dir = str(build_path)

        assets_out = str(safe_mkdir(_Path(build_dir) / GIANA_ASSETS_DIRNAME, build_path))
        std_assets_out = str(safe_mkdir(_Path(build_dir) / ASSETS_DIRNAME, build_path))
        for sub in ("sprites", "tiles", "sounds"):
            safe_mkdir(_Path(std_assets_out) / sub, _Path(std_assets_out))
        levels_out = str(safe_mkdir(_Path(build_dir) / LEVELS_DIRNAME, build_path))

        core_code = self._load_external_engine_source(ENGINE_CORE_FILENAME, ENGINE_CORE_SOURCE)
        giana_code = self._load_external_engine_source(
            GIANA_ENGINE_FILENAME,
            self._load_external_engine_source("don24crks_giana_2.py", GIANA_EDITION_SOURCE),
        )
        with open(os.path.join(build_dir, ENGINE_CORE_FILENAME), "w", encoding="utf-8") as f:
            f.write(core_code)
        with open(os.path.join(build_dir, GIANA_ENGINE_FILENAME), "w", encoding="utf-8") as f:
            f.write(giana_code)

        level_rows = self.project.get("level_rows") or self._default_rows()
        level_3_path = os.path.join(levels_out, LEVEL_3_EXAMPLE_FILENAME)
        with open(level_3_path, "w", encoding="utf-8") as f:
            f.write("\n".join(level_rows) + "\n")

        proj_copy = copy.deepcopy(self.project)
        proj_copy["engine"] = GIANA_ENGINE_FILENAME
        proj_copy["core_engine"] = ENGINE_CORE_FILENAME
        proj_copy["assets_dir"] = GIANA_ASSETS_DIRNAME
        proj_copy["std_assets_dir"] = ASSETS_DIRNAME

        for g_name, g_path in (self.project.get("giana_sheets") or {}).items():
            copied = self._copy_asset_if_exists(g_path, os.path.join(assets_out, g_name))
            if copied:
                proj_copy["giana_sheets"][g_name] = f"{GIANA_ASSETS_DIRNAME}/{copied}"

        for canonical_name in GIANA_SHEETS_MAP:
            dst_g = os.path.join(assets_out, canonical_name)
            if not os.path.isfile(dst_g):
                found_src = self._resolve_named_giana_sheet(canonical_name)
                if found_src:
                    self._copy_asset_if_exists(found_src, dst_g)

        for key, val in list(proj_copy.get("sprites", {}).items()):
            copied = self._copy_asset_if_exists(val, os.path.join(assets_out, f"{key}_sprite.png"))
            proj_copy["sprites"][key] = f"{GIANA_ASSETS_DIRNAME}/{copied}" if copied else None
            if copied and key in ASSETS_KEYS_FOR_STD:
                sub = "sprites" if key in ("player", "enemy", "coin") else "tiles"
                self._copy_asset_if_exists(val, os.path.join(std_assets_out, sub, f"{key}.png"))

        for role in ("player_frames", "enemy_frames"):
            new_list = []
            for idx, fp in enumerate(proj_copy.get(role) or []):
                if "player_coord_" in str(fp) or "enemy_coord_" in str(fp) or "giana_player_" in str(fp) or "giana_enemy_" in str(fp):
                    continue
                copied = self._copy_asset_if_exists(fp, os.path.join(assets_out, f"{role}_{idx}.png"))
                if copied:
                    new_list.append(f"{GIANA_ASSETS_DIRNAME}/{copied}")
            proj_copy[role] = new_list

        new_variants = {}
        for tk_key, v_list in (proj_copy.get("tile_variants") or {}).items():
            copied_vars = []
            for idx, vp in enumerate(v_list or []):
                copied = self._copy_asset_if_exists(vp, os.path.join(assets_out, f"var_{tk_key}_{idx}.png"))
                if copied:
                    copied_vars.append(f"{GIANA_ASSETS_DIRNAME}/{copied}")
            if copied_vars:
                new_variants[tk_key] = copied_vars
        proj_copy["tile_variants"] = new_variants

        copied_sheets = []
        for idx, sp in enumerate(proj_copy.get("spritesheets") or []):
            copied = self._copy_asset_if_exists(sp, os.path.join(assets_out, f"spritesheet_{idx}.png"))
            if copied:
                copied_sheets.append(f"{GIANA_ASSETS_DIRNAME}/{copied}")
        proj_copy["spritesheets"] = copied_sheets
        if copied_sheets:
            proj_copy["spritesheet"] = copied_sheets[0]
        else:
            proj_copy["spritesheet"] = None

        copied_tsheets = []
        for idx, tp in enumerate(proj_copy.get("tilesheets") or []):
            copied = self._copy_asset_if_exists(tp, os.path.join(assets_out, f"tilesheet_{idx}.png"))
            if copied:
                copied_tsheets.append(f"{GIANA_ASSETS_DIRNAME}/{copied}")
        proj_copy["tilesheets"] = copied_tsheets
        if copied_tsheets:
            proj_copy["tilesheet"] = copied_tsheets[0]
        else:
            proj_copy["tilesheet"] = None

        screens = proj_copy.setdefault("screens", {})
        for sk in ("title_bg", "gameover_bg"):
            copied = self._copy_asset_if_exists(screens.get(sk), os.path.join(assets_out, f"{sk}.png"))
            screens[sk] = f"{GIANA_ASSETS_DIRNAME}/{copied}" if copied else None

        opts = screens.setdefault("options", {})
        copied_opt_bg = self._copy_asset_if_exists(opts.get("bg"), os.path.join(assets_out, "options_bg.png"))
        opts["bg"] = f"{GIANA_ASSETS_DIRNAME}/{copied_opt_bg}" if copied_opt_bg else ""

        audio = proj_copy.setdefault("audio", {})
        for ak in ("bgm", "jump_sfx"):
            src_a = audio.get(ak)
            if src_a and os.path.isfile(src_a):
                ext = os.path.splitext(src_a)[1].lower() or ".wav"
                copied = self._copy_asset_if_exists(src_a, os.path.join(assets_out, f"{ak}{ext}"))
                audio[ak] = f"{GIANA_ASSETS_DIRNAME}/{copied}" if copied else None
                if copied:
                    self._copy_asset_if_exists(src_a, os.path.join(std_assets_out, "sounds", copied))
            else:
                audio[ak] = None

        icon_src = find_maker_icon_path(self.assets_dir)
        if icon_src and os.path.isfile(icon_src):
            self._copy_asset_if_exists(icon_src, os.path.join(build_dir, ICON_FILENAME))

        with open(os.path.join(build_dir, "project_data.json"), "w", encoding="utf-8") as f:
            json.dump(proj_copy, f, indent=4)

        return build_dir

    def _close_test_log_handle(self):
        if self._test_log_handle is not None:
            try:
                self._test_log_handle.close()
            except OSError:
                pass
            self._test_log_handle = None

    def _stop_test_run(self):
        if self.test_process is not None and self.test_process.poll() is None:
            try:
                self.test_process.terminate()
                self.test_process.wait(timeout=2)
            except Exception:
                try:
                    self.test_process.kill()
                except Exception:
                    pass
        self.test_process = None
        self._close_test_log_handle()
        self._sync_mode_button_ui()

    def test_play(self):
        """Startet den eingebetteten Giana-Test in einem separaten Python-Prozess.

        In einer PyInstaller-EXE darf sys.executable nicht als Python-Interpreter
        für eine .py-Datei verwendet werden: Es würde sonst erneut den Maker starten.
        In diesem Fall wird ein extern installiertes Python gesucht.
        """
        self._stop_test_run()
        self._close_test_log_handle()

        try:
            build_dir = self.prepare_build_directory(self.test_build_dir)
            log_path = os.path.join(build_dir, "test_run.log")
            engine_path = os.path.join(build_dir, GIANA_ENGINE_FILENAME)
            if not os.path.isfile(engine_path):
                raise FileNotFoundError(f"Game-Engine wurde nicht erstellt: {engine_path}")

            if getattr(sys, "frozen", False):
                # Die Maker-EXE selbst ist kein Python-Interpreter für Engine-Skripte.
                py_launcher = shutil.which("py") if os.name == "nt" else None
                python_cmd = shutil.which("python") or shutil.which("python3")
                if py_launcher:
                    interpreter = [py_launcher, "-3"]
                elif python_cmd:
                    interpreter = [python_cmd]
                else:
                    messagebox.showerror(
                        "Python für Testlauf fehlt",
                        "Der Maker läuft als EXE. Für den separaten Testlauf wird zusätzlich "
                        "Python 3 benötigt. Installiere Python 3 oder starte den Maker als .py-Datei.",
                    )
                    return
            else:
                interpreter = [sys.executable]

            cmd = interpreter + [
                "-X", "faulthandler",
                engine_path,
                "--play",
                "--level",
                os.path.join(LEVELS_DIRNAME, LEVEL_3_EXAMPLE_FILENAME),
            ]
            opts = (self.project.get("screens") or {}).get("options") or {}
            if opts.get("fullscreen"):
                cmd.append("--fullscreen")

            env = os.environ.copy()
            env["DON24CRK_APP_DIR"] = str(self.app_root)
            env["SDL_VIDEO_WINDOW_POS"] = "centered"
            env["PYTHONFAULTHANDLER"] = "1"
            env["PYTHONUNBUFFERED"] = "1"
            env.pop("SDL_VIDEO_FULLSCREEN_HEAD", None)

            self._test_log_handle = open(log_path, "w", encoding="utf-8")
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            self.test_process = subprocess.Popen(
                cmd,
                cwd=build_dir,
                env=env,
                stdout=self._test_log_handle,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
            self.update_status_label()
            self.redraw_level()
        except Exception as exc:
            self._close_test_log_handle()
            detail = "".join(_traceback.format_exception(type(exc), exc, exc.__traceback__))
            try:
                log_path = os.path.join(getattr(self, "test_build_dir", os.getcwd()), "test_run.log")
                with open(log_path, "w", encoding="utf-8") as log_file:
                    log_file.write(detail)
            except OSError:
                pass
            messagebox.showerror("Testlauf konnte nicht gestartet werden", f"{exc}\n\nDetails stehen in test_run.log.")
            self.test_process = None
            self._sync_mode_button_ui()

    def compile_game(self):
        if not shutil.which("pyinstaller"):
            try:
                chk = subprocess.run(
                    [sys.executable, "-m", "PyInstaller", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                has_pyinstaller = chk.returncode == 0
            except Exception:
                has_pyinstaller = False
        else:
            has_pyinstaller = True

        if not has_pyinstaller:
            messagebox.showerror(
                "PyInstaller fehlt",
                "PyInstaller ist nicht installiert.\nInstalliere es mit: pip install pyinstaller",
            )
            return

        out_dir = filedialog.askdirectory(title="Zielordner für EXE wählen", initialdir=str(self.app_root))
        if not out_dir:
            return
        if _is_protected_system_dir(_Path(out_dir)):
            messagebox.showerror("Geschützter Ordner", "Bitte wähle einen beschreibbaren Zielordner (nicht System32/Windows).")
            return

        out_path = safe_mkdir(_Path(out_dir), self.app_root)
        build_stage = str(safe_mkdir(_Path(self.cache_dir) / "pyinstaller_stage", self.app_root))
        build_dir = self.prepare_build_directory(os.path.join(build_stage, "src"))

        safe_name = "".join(c if c.isalnum() or c in (" ", "-", "_") else "_" for c in self.project["title"]).strip()
        safe_name = safe_name or "GianaSisters_Edition"

        entry_script = os.path.join(build_dir, GIANA_ENGINE_FILENAME)
        cmd = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onefile",
            "--windowed",
            "--collect-all",
            "pygame",
            "--name",
            safe_name,
            "--paths",
            build_dir,
            "--distpath",
            str(out_path),
            "--workpath",
            os.path.join(build_stage, "build"),
            "--specpath",
            os.path.join(build_stage, "spec"),
            "--add-data",
            f"{os.path.join(build_dir, 'project_data.json')}{os.pathsep}.",
            "--add-data",
            f"{os.path.join(build_dir, ENGINE_CORE_FILENAME)}{os.pathsep}.",
        ]

        giana_assets_dir = os.path.join(build_dir, GIANA_ASSETS_DIRNAME)
        if os.path.isdir(giana_assets_dir) and os.listdir(giana_assets_dir):
            cmd.extend(["--add-data", f"{giana_assets_dir}{os.pathsep}{GIANA_ASSETS_DIRNAME}"])

        std_assets_dir = os.path.join(build_dir, ASSETS_DIRNAME)
        if os.path.isdir(std_assets_dir):
            cmd.extend(["--add-data", f"{std_assets_dir}{os.pathsep}{ASSETS_DIRNAME}"])

        levels_dir = os.path.join(build_dir, LEVELS_DIRNAME)
        if os.path.isdir(levels_dir):
            cmd.extend(["--add-data", f"{levels_dir}{os.pathsep}{LEVELS_DIRNAME}"])

        icon_src = find_maker_icon_path(self.assets_dir)
        if icon_src and os.path.isfile(icon_src):
            ico_for_build = os.path.join(build_stage, ICON_FILENAME)
            built_ico = write_ico_from_image(icon_src, ico_for_build) or icon_src
            if os.path.isfile(built_ico):
                cmd.extend(["--icon", built_ico])
                cmd.extend(["--add-data", f"{built_ico}{os.pathsep}."])

        cmd.append(entry_script)

        try:
            subprocess.run(cmd, cwd=build_dir, check=True)
            exe_name = safe_name + (".exe" if os.name == "nt" else "")
            exe_path = os.path.join(str(out_path), exe_name)
            for folder_name in (GIANA_ASSETS_DIRNAME, ASSETS_DIRNAME, LEVELS_DIRNAME):
                src_folder = os.path.join(build_dir, folder_name)
                dst_folder = os.path.join(str(out_path), folder_name)
                if os.path.isdir(src_folder):
                    shutil.copytree(src_folder, dst_folder, dirs_exist_ok=True)
            shutil.copy2(os.path.join(build_dir, "project_data.json"), os.path.join(str(out_path), "project_data.json"))
            messagebox.showinfo("Kompilierung erfolgreich", f"EXE erstellt:\n{exe_path}")
        except subprocess.CalledProcessError as e:
            messagebox.showerror("Kompilierungsfehler", f"PyInstaller fehlgeschlagen:\n{e}")

    def on_close(self):
        self._stop_test_run()
        if os.path.isdir(self.test_build_dir):
            try:
                shutil.rmtree(self.test_build_dir, ignore_errors=True)
            except Exception:
                pass
        self.root.destroy()


def _parse_maker_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--fullscreen", action="store_true")
    args, _ = parser.parse_known_args(argv)
    return args


def main(argv: list[str] | None = None):
    install_crash_hook()
    args = _parse_maker_args(argv)
    root = tk.Tk()
    JumpNRunMaker(root, start_fullscreen=bool(args.fullscreen))
    root.mainloop()


if __name__ == "__main__":
    main()