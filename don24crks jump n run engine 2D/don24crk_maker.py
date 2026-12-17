"""
don24crks 2D Jump n Run Maker
Coded by don24crk in Python 3.12
Standard-Engine: don24crks_giana.py (coded by don24crk)
"""

import os
import sys
import json
import copy
import struct
import shutil
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
import pygame

pygame.mixer.init()

APP_TITLE = "don24crks 2D Jump n Run Maker - coded by don24crk"
ICON_FILENAME = "don24crk_maker.ico"
FALLBACK_WEBP_FILENAME = "ico.webp"
GIANA_ENGINE_FILENAME = "don24crks_giana.py"
GIANA_ASSETS_DIRNAME = "giana_assets"
LEVELS_DIRNAME = "levels"
DEMO_LEVEL_3_FILENAME = "demo_level-3-beispiel.txt"

TILE_SIZE = 40
GRID_W = 80
GRID_H = 14

DEMO_LEVEL_3_ROWS = [
    " " * GRID_W,
    " " * GRID_W,
    " " * GRID_W,
    " " * GRID_W,
    " " * GRID_W,
    "               ooo                                                              ",
    "                                   F        ooo                    ooo          ",
    "              B?B!B                                                             ",
    "         oo                                ====     S             B$B?B         ",
    "        ===            oo                          SS                           ",
    "                                                  SSS T                         ",
    "  P  b         E      ^^ b e                m b  SScS T       V  b     E    G   ",
    "##################   #################M   ################   ###################",
    "##################   #################    ################   ###################",
]

PLAYER_SPRITE_SIZE = (28, 36)
ENEMY_SPRITE_SIZE = (32, 30)
COIN_SPRITE_SIZE = (18, 18)
DIRT_TILE_SIZE = (TILE_SIZE, TILE_SIZE)
GRASS_TILE_SIZE = (TILE_SIZE, 12)
PLANK_TILE_SIZE = (TILE_SIZE, 12)
SEMI_TRANSPARENT_ALPHA = 220

IMAGE_FILETYPES = [
    ("Unterstützte Grafiken (PNG, JPG, JPEG, WEBP, BMP, GIF)", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"),
    ("JPEG Grafiken", "*.jpg *.jpeg"),
    ("WebP Grafiken", "*.webp"),
    ("PNG Grafiken", "*.png"),
    ("Alle Dateien", "*.*"),
]


def resource_path(relative_path: str) -> str:
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(script_dir, relative_path)


def ensure_demo_level_3(base_dir: str | None = None) -> str:
    root = base_dir or os.getcwd()
    levels_dir = os.path.join(root, LEVELS_DIRNAME)
    os.makedirs(levels_dir, exist_ok=True)
    level_path = os.path.join(levels_dir, DEMO_LEVEL_3_FILENAME)
    if not os.path.exists(level_path):
        try:
            with open(level_path, "w", encoding="utf-8") as f:
                f.write("\n".join(DEMO_LEVEL_3_ROWS) + "\n")
        except OSError:
            pass
    return level_path


def load_pygame_image_alpha(path: str) -> pygame.Surface:
    """Lädt ein Bild mit Alpha-Kanal sicher, auch wenn pygame.display noch nicht initialisiert ist."""
    if not pygame.get_init():
        pygame.init()
    if not pygame.display.get_init():
        pygame.display.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((1, 1), pygame.NOFRAME)
    return pygame.image.load(path).convert_alpha()


def _color_distance(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    return ((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2) ** 0.5


def make_sheet_background_transparent(sheet_surf: pygame.Surface, tolerance: float = 24.0) -> pygame.Surface:
    """Macht nur eindeutige Ecken-Hintergrundfarben transparent, ohne bestehende Alphakanäle zu zerstören."""
    out = sheet_surf.copy().convert_alpha()
    w, h = out.get_size()
    if w <= 1 or h <= 1:
        return out

    corners = [
        out.get_at((0, 0)),
        out.get_at((w - 1, 0)),
        out.get_at((0, h - 1)),
        out.get_at((w - 1, h - 1)),
    ]
    opaque_corners = [(c.r, c.g, c.b) for c in corners if c.a > 240]
    if len(opaque_corners) < 3:
        return out

    bg_rgb = max(set(opaque_corners), key=opaque_corners.count)
    if opaque_corners.count(bg_rgb) < 2:
        return out

    for y in range(h):
        for x in range(w):
            px = out.get_at((x, y))
            if px.a == 0:
                continue
            if _color_distance((px.r, px.g, px.b), bg_rgb) <= tolerance:
                out.set_at((x, y), (px.r, px.g, px.b, 0))
    return out


def trim_transparent_bounds(surf: pygame.Surface) -> pygame.Surface:
    """Schneidet transparente Außenränder anhand des Bounding-Rects zu."""
    if surf.get_width() <= 1 or surf.get_height() <= 1:
        return surf.copy()
    bbox = surf.get_bounding_rect(min_alpha=10)
    if bbox.width > 0 and bbox.height > 0:
        return surf.subsurface(bbox).copy()
    return surf.copy()


def apply_semi_transparency(surf: pygame.Surface, alpha_value: int = SEMI_TRANSPARENT_ALPHA) -> pygame.Surface:
    """Wendet bei Bedarf einen gleichmäßigen Deckkraft-Faktor auf nicht-transparente Pixel an."""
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
) -> pygame.Surface:
    """Schneidet zu und skaliert auf Zielgröße."""
    work = trim_transparent_bounds(raw_surf) if trim else raw_surf.copy()
    if work.get_size() != target_size:
        work = pygame.transform.smoothscale(work, target_size)
    if semi_transparent:
        work = apply_semi_transparency(work, alpha_value)
    return work.convert_alpha()


def prepare_tk_compatible_image(src_path, assets_dir, prefix="preview"):
    """Wandelt Grafiken bei Bedarf in ein PNG für tkinter PhotoImage um."""
    ext = os.path.splitext(src_path)[1].lower()
    if ext in (".png", ".gif", ".pgm", ".ppm"):
        return src_path
    cache_dir = os.path.join(os.path.dirname(assets_dir), "_maker_cache")
    os.makedirs(cache_dir, exist_ok=True)
    safe_base = os.path.splitext(os.path.basename(src_path))[0]
    out_png = os.path.join(cache_dir, f"{prefix}_{safe_base}_tk.png")
    surf = load_pygame_image_alpha(src_path)
    pygame.image.save(surf, out_png)
    return out_png


def write_ico_from_image(src_path: str, out_ico_path: str, sizes=(256, 64, 48, 32, 16)) -> str | None:
    """Wandelt ein Bild in eine gültige Windows-.ico-Datei mit PNG-Einträgen um."""
    if not src_path or not os.path.isfile(src_path):
        return None
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_ico_path)), exist_ok=True)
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
    """Sucht zuerst nach don24crk_maker.ico und erzeugt sie bei Bedarf aus ico.webp."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    ico_candidates = [
        os.path.join(os.getcwd(), ICON_FILENAME),
        os.path.join(script_dir, ICON_FILENAME),
        os.path.join(os.getcwd(), "build_assets", ICON_FILENAME),
        os.path.join(script_dir, "build_assets", ICON_FILENAME),
        resource_path(ICON_FILENAME),
    ]
    if assets_dir:
        ico_candidates.append(os.path.join(assets_dir, ICON_FILENAME))

    for path in ico_candidates:
        if path and os.path.isfile(path):
            return path

    webp_candidates = [
        os.path.join(os.getcwd(), FALLBACK_WEBP_FILENAME),
        os.path.join(script_dir, FALLBACK_WEBP_FILENAME),
        resource_path(FALLBACK_WEBP_FILENAME),
    ]
    if assets_dir:
        webp_candidates.append(os.path.join(assets_dir, FALLBACK_WEBP_FILENAME))

    for wpath in webp_candidates:
        if wpath and os.path.isfile(wpath):
            target_dir = os.path.join(os.getcwd(), "build_assets")
            created = write_ico_from_image(wpath, os.path.join(target_dir, ICON_FILENAME))
            if created and os.path.isfile(created):
                return created

    return None


def apply_maker_icon(window: tk.Misc, assets_dir: str | None = None) -> tk.PhotoImage | None:
    """Setzt don24crk_maker.ico und ersetzt das Standard-Tk-/Feder-Icon."""
    icon_src = find_maker_icon_path(assets_dir)
    if not icon_src:
        return None
    target_dir = assets_dir or os.path.join(os.getcwd(), GIANA_ASSETS_DIRNAME)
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
# STANDARD-ENGINE: don24crks_giana.py (coded by don24crk)
# =====================================================================
GIANA_ENGINE_TEMPLATE = '''#!/usr/bin/env python3
"""
==========================================================
  don24crks jump n run engine  -  GIANA SISTERS Edition
  coded by don24crk
  Python 3.12  |  pygame 2.x   ->   pip install pygame
==========================================================
"""
from __future__ import annotations

import array
import json
import math
import random
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pygame

if getattr(sys, "frozen", False):
    EXE_DIR = Path(sys.executable).resolve().parent
    BASE_DIR = Path(getattr(sys, "_MEIPASS", EXE_DIR))
else:
    EXE_DIR = Path(__file__).resolve().parent
    BASE_DIR = EXE_DIR


def _load_maker_project() -> dict:
    for p in (EXE_DIR / "project_data.json", BASE_DIR / "project_data.json"):
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    return {}


MAKER_PROJECT = _load_maker_project()
TITLE = MAKER_PROJECT.get("title") or "don24crks jump n run engine - GIANA SISTERS Edition"
AUTHOR = f"Spiel von {MAKER_PROJECT.get('author')}" if MAKER_PROJECT.get("author") else "coded by don24crk"

TILE = 40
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
SOLID_CHARS = "#BSTU?!$"
SAMPLE_RATE = 22050

W, H = 960, 540
KEYS = ((64, 191, 191), (0, 127, 127), (0, 128, 128))
START_TIME = 300
GOLD = (255, 238, 0)
RED = (204, 34, 68)
BROWN = (136, 34, 34)


def _grid(cols: int, rows: int = 14):
    g = [[" " for _ in range(cols)] for _ in range(rows)]
    for x in range(cols):
        g[rows - 2][x] = "#"
        g[rows - 1][x] = "#"

    def put(c: int, r: int, ch: str, count: int = 1) -> None:
        for i in range(count):
            if 0 <= r < rows and 0 <= c + i < cols:
                g[r][c + i] = ch

    def ground(gaps: list[tuple[int, int]]) -> None:
        for start, width in gaps:
            for x in range(start, min(cols, start + width)):
                g[rows - 2][x] = " "
                g[rows - 1][x] = " "

    return g, put, ground


def approach(v: float, target: float, delta: float) -> float:
    if v < target:
        return min(v + delta, target)
    return max(v - delta, target)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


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
    def __init__(self) -> None:
        self.ok = False
        self.muted = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.music_channel: pygame.mixer.Channel | None = None
        self.music: pygame.mixer.Sound | None = None
        self.custom_music_active = False
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(SAMPLE_RATE, -16, 1, 512)
            self._build()
            self.ok = True
        except pygame.error:
            self.ok = False

    def _resolve_asset(self, rel: str | None) -> Path | None:
        if not rel:
            return None
        p = Path(rel)
        if p.is_file():
            return p
        for root in (EXE_DIR, BASE_DIR):
            for cand in (root / rel, root / "giana_assets" / p.name):
                if cand.is_file():
                    return cand
        return None

    def _build(self) -> None:
        S = self.sounds
        S["jump"] = to_sound(render_notes([(260, 640, 0.17)], "square", 0.22))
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

        sfx_p = self._resolve_asset(MAKER_PROJECT.get("audio", {}).get("jump_sfx"))
        if sfx_p:
            try:
                S["jump"] = pygame.mixer.Sound(str(sfx_p))
            except Exception:
                pass

        bgm_p = self._resolve_asset(MAKER_PROJECT.get("audio", {}).get("bgm"))
        if bgm_p:
            try:
                pygame.mixer.music.load(str(bgm_p))
                self.custom_music_active = True
                return
            except Exception:
                pass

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
            self.sounds[name].play()

    def music_state(self, running: bool) -> None:
        if not self.ok:
            return
        if self.custom_music_active:
            if running and not self.muted:
                if not pygame.mixer.music.get_busy():
                    try:
                        pygame.mixer.music.play(loops=-1)
                        pygame.mixer.music.set_volume(0.5)
                    except Exception:
                        pass
                else:
                    pygame.mixer.music.unpause()
            else:
                pygame.mixer.music.pause()
            return
        if self.music is None:
            return
        if running and not self.muted:
            if self.music_channel is None or not self.music_channel.get_busy():
                self.music_channel = self.music.play(loops=-1)
                if self.music_channel:
                    self.music_channel.set_volume(0.5)
            else:
                self.music_channel.unpause()
        elif self.music_channel is not None:
            self.music_channel.pause()

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        if self.muted:
            if self.custom_music_active:
                pygame.mixer.music.pause()
            elif self.music_channel is not None:
                self.music_channel.pause()


class MovingPlatform:
    H = 14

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
                    if (
                        self.x + self.w > pl.x + 2
                        and self.x < pl.x + pl.w - 2
                        and prev_bottom <= pl.y + 6
                        and bottom >= pl.y
                    ):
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
        super().__init__(tx * TILE + 6, (ty + 1) * TILE - 36, 28, 36)
        self.coyote = 0.0
        self.buffer = 0.0
        self.facing = 1
        self.invuln = 0.0
        self.jumped = False
        self.landed = False

    def respawn(self, tx: int, ty: int) -> None:
        self.x, self.y = tx * TILE + 6, (ty + 1) * TILE - 36
        self.vx = self.vy = 0.0
        self.invuln = 1.6
        self.ride = None

    def update(
        self,
        tm: Tilemap,
        dt: float,
        direction: int,
        jump_pressed: bool,
        jump_held: bool,
        platforms: list[MovingPlatform],
    ) -> None:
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
        super().__init__(tx * TILE + 4, (ty + 1) * TILE - 30, 32, 30)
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


def find_sheet(suffix: str):
    for d in (EXE_DIR / "giana_assets", BASE_DIR / "giana_assets"):
        if d.is_dir():
            for f in sorted(d.glob("*.png")):
                if suffix in f.name.lower():
                    return f
    return None


def find_environments_sheet():
    for d in (EXE_DIR / "giana_assets", BASE_DIR / "giana_assets"):
        if d.is_dir():
            for f in sorted(d.glob("*.png")):
                low = f.name.lower()
                if "environment" in low or "enviroment" in low:
                    return f
    return None


def _resolve_maker_path(rel_or_abs: str | None) -> Path | None:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    if p.is_file():
        return p
    for root in (EXE_DIR, BASE_DIR):
        for cand in (root / rel_or_abs, root / "giana_assets" / p.name):
            if cand.is_file():
                return cand
    return None


def cut(sheet: pygame.Surface, x: int, y: int, w: int, h: int, trim: bool = False) -> pygame.Surface:
    if w <= 0 or h <= 0 or x >= sheet.get_width() or y >= sheet.get_height():
        return pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
    cw = min(w, sheet.get_width() - x)
    ch = min(h, sheet.get_height() - y)
    s = pygame.Surface((cw, ch), pygame.SRCALPHA)
    s.blit(sheet, (0, 0), pygame.Rect(x, y, cw, ch))
    for krgb in KEYS:
        temp = s.copy()
        temp.set_colorkey(krgb)
        s = pygame.Surface((cw, ch), pygame.SRCALPHA)
        s.blit(temp, (0, 0))
    if trim:
        bbox = s.get_bounding_rect(min_alpha=10)
        if bbox.width > 0 and bbox.height > 0:
            s = s.subsurface(bbox).copy()
    return s


def scaled(s: pygame.Surface, k: float) -> pygame.Surface:
    return pygame.transform.scale(s, (max(1, int(s.get_width() * k)), max(1, int(s.get_height() * k))))


ENEMY = {
    "E": dict(left=34, right=49, w=24, h=14, xs=[1, 26, 51], dead=76, hb=(38, 26), speed=60),
    "e": dict(left=108, right=128, w=24, h=19, xs=[1, 26, 51], dead=76, hb=(38, 34), speed=50),
    "c": dict(left=148, right=159, w=20, h=10, xs=[1, 22, 43, 64], dead=85, hb=(32, 18), speed=90),
    "m": dict(left=1, right=1, w=24, h=17, xs=[1, 26], dead=51, hb=(38, 30), speed=75),
}
BEE = dict(left=64, right=86, w=24, h=21, xs=[1, 26, 51, 76], hb=(34, 28))


def _build_env_theme(env_sheet: pygame.Surface, bx: int, by: int, bw: int, bh: int):
    block = cut(env_sheet, bx, by, bw, bh, trim=False)
    cell = 16
    tex = lambda rx, ry, rw=cell, rh=cell: pygame.transform.scale(
        cut(block, rx, ry, rw, rh, trim=False), (TILE, TILE)
    )
    ground = tex(cell * 2, cell * 3) if bw >= cell * 3 and bh >= cell * 4 else tex(0, 0)
    brick = tex(cell * 1, cell * 2) if bw >= cell * 2 and bh >= cell * 3 else ground
    star = tex(cell * 0, cell * 2) if bw >= cell and bh >= cell * 3 else ground
    stair = tex(cell * 4, cell * 2) if bw >= cell * 5 and bh >= cell * 3 else ground
    pipe_top = tex(cell * 2, cell * 6) if bw >= cell * 3 and bh >= cell * 7 else ground
    pipe_bot = tex(cell * 2, cell * 7) if bw >= cell * 3 and bh >= cell * 8 else ground
    cave_w = min(bw - cell * 6, cell * 3) if bw > cell * 6 else cell * 2
    cave_h = min(bh, cell * 3)
    cave = scaled(cut(block, max(0, bw - cave_w), 0, max(16, cave_w), max(16, cave_h), trim=True), 2)
    bushes = []
    for cx, cy in ((cell * 1, cell * 6), (cell * 4, cell * 6), (cell * 5, cell * 6)):
        if cx + cell <= bw and cy + cell <= bh:
            b_img = cut(block, cx, cy, cell, cell, trim=True)
            if b_img.get_width() > 1 and b_img.get_height() > 1:
                bushes.append(scaled(b_img, 2))
    water = None
    if cell * 8 + cell <= bw and cell * 6 + cell <= bh:
        w_img = cut(block, cell * 8, cell * 6, cell, cell, trim=False)
        water = pygame.transform.scale(w_img, (TILE, 28))

    sheet_tiles: list[pygame.Surface] = []
    for r in range(0, max(1, bh - 36), cell):
        for c in range(0, bw, cell):
            sheet_tiles.append(pygame.transform.scale(cut(block, c, r, cell, cell, trim=False), (TILE, TILE)))

    return NS(
        ground=ground,
        brick=brick,
        star=star,
        stair=stair,
        pipe_top=pipe_top,
        pipe_bot=pipe_bot,
        cave=cave,
        cave_dx=24,
        bushes=bushes,
        water=water,
        sheet_tiles=sheet_tiles,
    )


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

        env_file = find_environments_sheet()
        files = {
            k: find_sheet(s)
            for k, s in (
                ("player", "giana_sisters.png"),
                ("enemy", "enemies.png"),
                ("stage", "stage_01.png"),
            )
        }
        file2 = find_sheet("stage_02.png")

        if env_file is not None:
            self.missing = [s for k, s in (("player", "giana_sisters.png"), ("enemy", "enemies.png")) if files[k] is None]
        else:
            self.missing = [
                s
                for k, s in (("player", "giana_sisters.png"), ("enemy", "enemies.png"), ("stage", "stage_01.png"))
                if files[k] is None
            ]
        if self.missing:
            return

        load = lambda p: pygame.image.load(str(p)).convert_alpha()
        ps, es = load(files["player"]), load(files["enemy"])

        def frames(row):
            return [scaled(cut(ps, 1 + 25 * i, 1 + 22 * row, 24, 21), 2) for i in range(7)]

        self.pl = {("n", 1): frames(0), ("n", -1): frames(1), ("p", 1): frames(3), ("p", -1): frames(4)}
        self.skull = [scaled(cut(ps, 1 + 25 * i, 45, 24, 21), 2) for i in range(3)]
        self.cheer = scaled(cut(ps, 176, 1, 24, 21), 2)

        self.items = {
            "punk": [scaled(cut(ps, 1 + 19 * i, 200, 18, 15), 2) for i in range(4)],
            "bolt": [scaled(cut(ps, 87, 200, 21, 15), 2)],
            "berry": [scaled(cut(ps, 109, 199, 22, 16), 2)],
            "clock": [scaled(cut(ps, 132, 199, 19, 16), 2)],
            "bomb": [scaled(cut(ps, 152, 199, 16, 16), 2)],
            "life": [scaled(cut(ps, 182, 199, 15, 16), 2)],
        }
        self.boom = [scaled(cut(ps, 1 + 17 * i, 225, 16, 13), 3) for i in range(4)]

        self.en: dict[str, dict] = {}
        for kind, sp in list(ENEMY.items()) + [("F", BEE)]:
            d = {"L": [], "R": [], "dL": None, "dR": None}
            for side, key in (("L", "left"), ("R", "right")):
                d[side] = [scaled(cut(es, x, sp[key], sp["w"], sp["h"]), 2) for x in sp["xs"]]
                if "dead" in sp:
                    d["d" + side] = scaled(cut(es, sp["dead"], sp[key], sp["w"], sp["h"]), 2)
            self.en[kind] = d

        self.themes = []
        self.gem = pygame.Surface((28, 28), pygame.SRCALPHA)
        pygame.draw.polygon(self.gem, (255, 60, 120), [(14, 0), (28, 14), (14, 28), (0, 14)])

        if env_file is not None:
            env_s = load(env_file)
            ew, eh = env_s.get_size()
            col_w = ew // 3
            row_h = eh // 2
            blocks = [
                (0, 0, col_w, row_h),
                (col_w, 0, col_w, row_h),
                (col_w * 2, 0, ew - col_w * 2, row_h),
                (0, row_h, col_w, eh - row_h),
                (col_w, row_h, col_w, eh - row_h),
            ]
            for bx, by, bw, bh in blocks:
                if bw > 32 and bh > 32:
                    self.themes.append(_build_env_theme(env_s, bx, by, bw, bh))
            if self.themes:
                self.sheet_tiles = list(self.themes[0].sheet_tiles)
                gem_box = cut(env_s, min(ew - 24, 112), min(eh - 24, 32), 16, 16, trim=True)
                if gem_box.get_width() > 2 and gem_box.get_height() > 2:
                    self.gem = scaled(gem_box, 2)

        if files["stage"] is not None:
            st = load(files["stage"])

            def theme(sheet, ground, brick, star, stair, pipe_box, cave_box, cave_dx, bushes, water=None):
                tex = lambda r: pygame.transform.scale(cut(sheet, *r), (TILE, TILE))
                pipe = cut(sheet, *pipe_box, trim=True)
                pw, ph = pipe.get_size()
                return NS(
                    ground=tex(ground),
                    brick=tex(brick),
                    star=tex(star),
                    stair=tex(stair),
                    pipe_top=pygame.transform.scale(pipe.subsurface((0, 0, pw, max(1, ph // 2))).copy(), (TILE, TILE)),
                    pipe_bot=pygame.transform.scale(
                        pipe.subsurface((0, ph // 2, pw, max(1, ph - ph // 2))).copy(), (TILE, TILE)
                    ),
                    cave=scaled(cut(sheet, *cave_box), 2),
                    cave_dx=cave_dx,
                    bushes=bushes,
                    water=water,
                    sheet_tiles=[],
                )

            bushes = [scaled(cut(st, 54, 100, 46, 36, trim=True), 2), scaled(cut(st, 158, 100, 36, 36, trim=True), 2)]
            t1 = theme(
                st,
                (40, 136, 24, 24),
                (344, 24, 24, 16),
                (368, 24, 24, 16),
                (1640, 120, 24, 16),
                (560, 60, 60, 76),
                (1984, 88, 64, 48),
                28,
                bushes,
            )
            self.themes = [t1] + self.themes
            if file2:
                st2 = load(file2)
                water = pygame.transform.scale(cut(st2, 1800, 146, 32, 14), (TILE, 30))
                self.themes.append(
                    theme(
                        st2,
                        (24, 128, 24, 24),
                        (168, 80, 24, 16),
                        (120, 80, 24, 16),
                        (1136, 0, 24, 16),
                        (310, 70, 70, 58),
                        (1976, 72, 72, 56),
                        64,
                        [],
                        water,
                    )
                )
            self.gem = scaled(cut(st, 1784, 80, 16, 16), 2)

        for key, sp_path in (MAKER_PROJECT.get("sprites") or {}).items():
            resolved = _resolve_maker_path(sp_path)
            if resolved:
                try:
                    self.custom_sprites[key] = load(resolved)
                except Exception:
                    pass

        for fp in (MAKER_PROJECT.get("player_frames") or []):
            resolved = _resolve_maker_path(fp)
            if resolved:
                try:
                    self.custom_player_frames.append(pygame.transform.smoothscale(load(resolved), (36, 44)))
                except Exception:
                    pass

        for fp in (MAKER_PROJECT.get("enemy_frames") or []):
            resolved = _resolve_maker_path(fp)
            if resolved:
                try:
                    self.custom_enemy_frames.append(pygame.transform.smoothscale(load(resolved), (38, 34)))
                except Exception:
                    pass

        for tk_key, v_list in (MAKER_PROJECT.get("tile_variants") or {}).items():
            loaded_vars: list[pygame.Surface] = []
            for vp in (v_list or []):
                resolved = _resolve_maker_path(vp)
                if resolved:
                    try:
                        loaded_vars.append(load(resolved))
                    except Exception:
                        pass
            if loaded_vars:
                self.custom_tile_variants[tk_key] = loaded_vars

        if "coin" in self.custom_sprites:
            self.gem = pygame.transform.smoothscale(self.custom_sprites["coin"], (28, 28))

        if self.custom_player_frames:
            self.pl[("n", 1)] = self.custom_player_frames
            self.pl[("n", -1)] = [pygame.transform.flip(f, True, False) for f in self.custom_player_frames]
            self.pl[("p", 1)] = self.custom_player_frames
            self.pl[("p", -1)] = [pygame.transform.flip(f, True, False) for f in self.custom_player_frames]
        elif "player" in self.custom_sprites:
            p_img = pygame.transform.smoothscale(self.custom_sprites["player"], (36, 44))
            p_flip = pygame.transform.flip(p_img, True, False)
            self.pl[("n", 1)] = [p_img] * 7
            self.pl[("n", -1)] = [p_flip] * 7
            self.pl[("p", 1)] = [p_img] * 7
            self.pl[("p", -1)] = [p_flip] * 7

        if self.custom_enemy_frames:
            for kind in self.en:
                self.en[kind]["L"] = self.custom_enemy_frames
                self.en[kind]["R"] = [pygame.transform.flip(f, True, False) for f in self.custom_enemy_frames]
        elif "enemy" in self.custom_sprites:
            e_img = pygame.transform.smoothscale(self.custom_sprites["enemy"], (38, 34))
            e_flip = pygame.transform.flip(e_img, True, False)
            for kind in self.en:
                self.en[kind]["L"] = [e_img]
                self.en[kind]["R"] = [e_flip]

        screens_cfg = MAKER_PROJECT.get("screens") or {}
        t_bg = _resolve_maker_path(screens_cfg.get("title_bg"))
        if t_bg:
            try:
                self.title_bg = pygame.transform.smoothscale(load(t_bg), (W, H))
            except Exception:
                pass
        g_bg = _resolve_maker_path(screens_cfg.get("gameover_bg"))
        if g_bg:
            try:
                self.gameover_bg = pygame.transform.smoothscale(load(g_bg), (W, H))
            except Exception:
                pass

        for coord_str, f_idx in (MAKER_PROJECT.get("sheet_tiles") or {}).items():
            try:
                gx_s, gy_s = coord_str.split(",", 1)
                gx, gy = int(gx_s), int(gy_s)
                idx = int(f_idx)
                if 0 <= idx < len(self.sheet_tiles):
                    self.placed_sheet_tiles[(gx, gy)] = self.sheet_tiles[idx]
            except Exception:
                pass

        self.ok = len(self.themes) > 0


class GEnemy(Enemy):
    def __init__(self, kind: str, tx: int, ty: int):
        super().__init__(tx, ty)
        sp = ENEMY[kind]
        self.kind = kind
        self.w, self.h = sp["hb"]
        self.x = tx * TILE + (TILE - self.w) / 2
        self.y = (ty + 1) * TILE - self.h
        self.SPEED = sp["speed"]
        self.anim = random.random()


class Bee:
    kind = "F"

    def __init__(self, tx: int, ty: int):
        self.w, self.h = BEE["hb"]
        self.x0 = tx * TILE + (TILE - self.w) / 2
        self.start = self.x0
        self.y0 = ty * TILE
        self.x, self.y = self.x0, self.y0
        self.dir = -1
        self.alive = True
        self.t = random.random() * 6
        self.anim = random.random()

    def update(self, tm: Tilemap, dt: float) -> None:
        self.t += dt
        self.anim += dt
        nx = self.x0 + self.dir * 70 * dt
        ahead = int((nx + (self.w if self.dir > 0 else 0)) // TILE)
        if abs(nx - self.start) > 4 * TILE or tm.at(ahead, int((self.y + self.h / 2) // TILE)) in SOLID_CHARS:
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
        if ch != " ":
            g[r][c + i] = ch


def level_1() -> list[str]:
    g, put, ground = _grid(130)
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
    g, put, ground = _grid(120)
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


JUMP_BASE = JUMP_SPEED
_custom_rows = _maker_level_rows()
if _custom_rows:
    LEVELS = [(MAKER_PROJECT.get("level_name") or "MAKER LEVEL", lambda r=_custom_rows: r, 0, 1.0)]
else:
    LEVELS = [("STAGE 1", level_1, 0, 1.0), ("STAGE 2", level_2, 1, 1.25)]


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
    if size not in _FONTS:
        _FONTS[size] = pygame.font.Font(None, size)
    return _FONTS[size]


def text(surf, s, pos, size=28, color=(255, 255, 255), center=False, shadow=BROWN, off=2):
    f = font(size)
    img = f.render(s, True, color)
    r = img.get_rect(center=pos) if center else img.get_rect(topleft=pos)
    if shadow:
        surf.blit(f.render(s, True, shadow), r.move(off, off))
    surf.blit(img, r)


class Giana:
    def __init__(self, art: Art):
        self.art = art
        self.screen = pygame.display.get_surface()
        self.clock = pygame.time.Clock()
        self.sfx = Sfx()
        self.state = "title"
        self.t = 0.0
        self.jump = False
        self.stars = [(random.random() * 3000, random.random() * 420, random.choice((0.1, 0.2, 0.35))) for _ in range(140)]
        self.load(0, full=True)

    def load(self, idx: int, full: bool = False) -> None:
        global JUMP_SPEED, RUN_SPEED
        if full:
            self.lives, self.score, self.gems, self.punk = 3, 0, 0, False
        self.idx = idx % len(LEVELS)
        self.level_name, builder, th, self.jump_mult = LEVELS[self.idx]
        self.theme = self.art.themes[th if th < len(self.art.themes) else 0]
        JUMP_SPEED = JUMP_BASE * self.jump_mult
        self.banner = 2.5 if self.jump_mult > 1 else 0.0
        rows, enemies, decor = preprocess(builder())
        self.tm = Tilemap(rows)
        sx, sy = self.tm.spawn
        self.player = Player(sx, sy)
        self.enemies: list = [Bee(x, y) if k == "F" else GEnemy(k, x, y) for k, x, y in enemies]
        self.platforms = [MovingPlatform(x, y, k) for x, y, k in self.tm.platforms]
        self.coins = [pygame.Rect(x * TILE + 10, y * TILE + 10, 20, 20) for x, y in self.tm.coins]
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
        RUN_SPEED = 300.0

    def cam_target(self):
        p = self.player
        tx = p.x + p.w / 2 - W / 2
        ty = p.y + p.h / 2 - H / 2
        return (max(0, min(tx, max(0, self.tm.pixel_w - W))), max(0, min(ty, max(0, self.tm.pixel_h - H))))

    def burst(self, x, y, color, n=10, speed=220.0):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            sp = random.uniform(0.3, 1.0) * speed
            self.particles.append([x, y, math.cos(a) * sp, math.sin(a) * sp - 80, random.uniform(0.3, 0.7), color])

    def kill(self, force: bool = False) -> None:
        global RUN_SPEED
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
        RUN_SPEED = 300.0
        self.sfx.play("hurt")
        self.shake = 0.3
        self.state = "dying"
        self.die_t = 1.3
        p.vx = p.vy = 0.0

    def after_death(self) -> None:
        if self.lives <= 0:
            self.sfx.play("gameover")
            self.state = "gameover"
            return
        sx, sy = self.tm.spawn
        self.player.respawn(sx, sy)
        self.time_left = max(self.time_left, 120.0)
        self.state = "play"

    def hit_block(self, tx: int, ty: int) -> None:
        ch = self.tm.rows[ty][tx]
        if ch == "B":
            if self.punk:
                self.tm.rows[ty][tx] = " "
                self.score += 50
                self.sfx.play("stomp")
                for _ in range(3):
                    self.burst(tx * TILE + 20, ty * TILE + 20, (136, 80, 30), 4, 260)
            else:
                self.bumps[(tx, ty)] = 0.15
        elif ch in "?!$":
            self.tm.rows[ty][tx] = "U"
            self.bumps[(tx, ty)] = 0.15
            if ch == "?":
                self.gems += 1
                self.score += 100
                self.sfx.play("coin")
                self.effects.append([tx * TILE + 4, ty * TILE - 30, 0.5, self.art.gem])
            else:
                kind = "punk" if ch == "!" else random.choice(["bolt", "berry", "clock", "bomb", "life"])
                self.pickups.append(Pickup(kind, tx, ty - 1))
                self.sfx.play("land")

    def collect(self, pk: Pickup) -> None:
        global RUN_SPEED
        k = pk.kind
        self.sfx.play("coin")
        if k == "punk":
            self.punk = True
            self.score += 500
        elif k == "bolt":
            self.boost = 8.0
            RUN_SPEED = 300.0 * 1.35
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
        self.burst(pk.x + 20, pk.y + 20, (255, 238, 0), 12, 240)

    def update(self, dt: float, keys) -> None:
        global RUN_SPEED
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
                RUN_SPEED = 300.0
        for pl in self.platforms:
            pl.update(dt)
        left = keys[pygame.K_LEFT] or keys[pygame.K_a]
        right = keys[pygame.K_RIGHT] or keys[pygame.K_d]
        held = any(keys[k] for k in (pygame.K_SPACE, pygame.K_UP, pygame.K_w, pygame.K_z))
        vy0 = p.vy
        p.update(self.tm, dt, int(right) - int(left), self.jump, held, self.platforms)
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
                if p.vy > 0 and (p.y + p.h) - e.y < 22:
                    e.alive = False
                    p.vy = -JUMP_SPEED * 0.7
                    self.score += 200
                    self.sfx.play("stomp")
                    self.burst(e.x + e.w / 2, e.y + e.h / 2, (255, 200, 80), 12, 260)
                    d = self.art.en[e.kind]
                    img = d["dL" if e.dir < 0 else "dR"] if e.kind != "F" else None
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
        if self.theme.water and p.y + p.h > 13 * TILE + 16:
            self.burst(p.x + p.w / 2, 13 * TILE + 10, (80, 120, 255), 24, 320)
            self.kill(force=True)
            return
        if p.y > self.tm.pixel_h + 100:
            self.kill(force=True)
            return
        if self.tm.goal and pr.colliderect(self.goal_rect):
            self.score += int(self.time_left) * 10
            self.sfx.play("win")
            self.state = "win"
            return
        tx, ty = self.cam_target()
        k = min(1.0, 8.0 * dt)
        self.cam_x += (tx - self.cam_x) * k
        self.cam_y += (ty - self.cam_y) * k

    def on_key(self, key) -> None:
        go = key in (pygame.K_RETURN, pygame.K_SPACE)
        if key == pygame.K_F11:
            pygame.display.toggle_fullscreen()
        elif key == pygame.K_m:
            self.sfx.toggle_mute()
            self.sfx.music_state(self.state == "play")
        elif self.state == "title" and go:
            self.load(0, full=True)
            self.state = "play"
        elif self.state == "play" and key in (pygame.K_SPACE, pygame.K_UP, pygame.K_w, pygame.K_z):
            self.jump = True
        elif self.state in ("play", "paused") and key in (pygame.K_p, pygame.K_ESCAPE):
            self.state = "paused" if self.state == "play" else "play"
        elif self.state == "win" and go:
            if self.idx + 1 < len(LEVELS):
                self.load(self.idx + 1)
                self.state = "play"
            else:
                self.state = "end"
        elif self.state in ("gameover", "end") and go:
            self.state = "title"
        elif key == pygame.K_ESCAPE and self.state == "title":
            pygame.quit()
            sys.exit(0)

    def _pick_variant(self, key: str, tx: int, ty: int, fallback: pygame.Surface) -> pygame.Surface:
        vars_list = self.art.custom_tile_variants.get(key)
        if vars_list:
            return vars_list[(tx + ty * 7) % len(vars_list)]
        return self.art.custom_sprites.get(key) or fallback

    def draw_tiles(self, s, ox, oy) -> None:
        a, tm = self.theme, self.tm
        vis_cols = max(26, (W // TILE) + 4)
        vis_rows = max(15, (H // TILE) + 4)
        for ty in range(max(0, oy // TILE), min(tm.h, oy // TILE + vis_rows)):
            row = tm.rows[ty]
            for tx in range(max(0, ox // TILE), min(tm.w, ox // TILE + vis_cols)):
                ch = row[tx]
                img = None
                if ch == "#":
                    img = pygame.transform.scale(self._pick_variant("dirt", tx, ty, a.ground), (TILE, TILE))
                elif ch == "=":
                    if "plank" in self.art.custom_sprites or "plank" in self.art.custom_tile_variants:
                        img = pygame.transform.scale(self._pick_variant("plank", tx, ty, a.stair), (TILE, 14))
                    else:
                        img = a.stair
                elif ch == "B":
                    img = a.brick
                elif ch in "?!$":
                    img = a.star
                elif ch in "SU":
                    img = a.stair
                elif ch == "T":
                    img = a.pipe_bot if tx < tm.w and ty > 0 and tm.rows[ty - 1][tx] == "T" else a.pipe_top
                if img:
                    off = 0
                    if (tx, ty) in self.bumps:
                        off = -int(10 * math.sin(self.bumps[(tx, ty)] / 0.15 * math.pi))
                    s.blit(img, (tx * TILE - ox, ty * TILE - oy + off))
                    if ch == "#" and (ty == 0 or tm.rows[ty - 1][tx] != "#"):
                        if "grass" in self.art.custom_sprites or "grass" in self.art.custom_tile_variants:
                            g_src = self._pick_variant("grass", tx, ty, a.ground)
                            g_img = pygame.transform.scale(g_src, (TILE, 12))
                            s.blit(g_img, (tx * TILE - ox, ty * TILE - oy + off))
                st_img = self.art.placed_sheet_tiles.get((tx, ty))
                if st_img:
                    s.blit(pygame.transform.scale(st_img, (TILE, TILE)), (tx * TILE - ox, ty * TILE - oy))

    def player_image(self):
        p = self.player
        frames = self.art.pl[("p" if self.punk else "n", 1 if p.facing > 0 else -1)]
        if not p.on_ground:
            return frames[min(5, len(frames) - 1)]
        if abs(p.vx) > 20 and len(frames) > 1:
            return frames[1 + int(self.anim * 10) % (len(frames) - 1)]
        return frames[0]

    def draw_world(self, s) -> None:
        a = self.art
        s.fill((0, 0, 0))
        for sx, sy, f in self.stars:
            pygame.draw.rect(s, (90, 90, 130), ((sx - self.cam_x * f) % W, sy, 2, 2))
        sh = (random.randint(-4, 4), random.randint(-4, 4)) if self.shake > 0 else (0, 0)
        ox, oy = round(self.cam_x) + sh[0], round(self.cam_y) + sh[1]
        for x, y, i in self.decor:
            img = self.theme.bushes[i]
            s.blit(img, (x * TILE - ox + (TILE - img.get_width()) // 2, (y + 1) * TILE - oy - img.get_height()))
        if self.tm.goal:
            gx, gy = self.tm.goal
            cv = self.theme.cave
            s.blit(cv, (gx * TILE + 20 - self.theme.cave_dx - ox, (gy + 1) * TILE - oy - cv.get_height()))
        self.draw_tiles(s, ox, oy)
        if self.theme.water:
            w = self.theme.water
            for tx in range(max(0, ox // TILE), min(self.tm.w, ox // TILE + max(26, (W // TILE) + 4))):
                if self.tm.rows[13][tx] not in SOLID_CHARS:
                    s.blit(w, (tx * TILE - ox, 13 * TILE + 10 - oy))
        for pl in self.platforms:
            r = pl.rect.move(-ox, -oy)
            for i in range(3):
                s.blit(pygame.transform.scale(self.theme.brick, (TILE, r.h)), (r.x + i * TILE, r.y))
        for c in self.coins:
            bob = math.sin(self.t * 4 + c.x * 0.1) * 3
            s.blit(a.gem, a.gem.get_rect(center=(c.centerx - ox, c.centery - oy + bob)))
        for pk in self.pickups:
            frames = a.items[pk.kind]
            img = frames[int(pk.t * 8) % len(frames)]
            s.blit(img, img.get_rect(center=(pk.x + 20 - ox, pk.y + 24 - oy + math.sin(pk.t * 5) * 3)))
        for cx, by, _, img in self.corpses:
            s.blit(img, (cx - img.get_width() / 2 - ox, by - img.get_height() - oy))
        for e in self.enemies:
            d = a.en[e.kind]["L" if e.dir < 0 else "R"]
            img = d[int(e.anim * 7) % len(d)]
            s.blit(img, (e.x + e.w / 2 - img.get_width() / 2 - ox, e.y + e.h - img.get_height() - oy))
        p = self.player
        if self.state == "dying":
            img = a.skull[int(self.t * 8) % 3]
            rise = (1.3 - self.die_t) * 80
            s.blit(img, (p.x + p.w / 2 - img.get_width() / 2 - ox, p.y + p.h - img.get_height() - oy - rise))
        elif not (p.invuln > 0 and int(p.invuln * 14) % 2 == 0):
            img = self.player_image()
            s.blit(img, (p.x + p.w / 2 - img.get_width() / 2 - ox, p.y + p.h - img.get_height() - oy))
        for x, y, life, img in self.effects:
            s.blit(img, (x - ox, y - oy))
        for x, y, _, _, life, col in self.particles:
            z = max(2, int(life * 8))
            pygame.draw.rect(s, col, (x - ox - z // 2, y - oy - z // 2, z, z))

    def draw_hud(self, s) -> None:
        bar = pygame.Surface((W, 34), pygame.SRCALPHA)
        bar.fill((50, 10, 14, 215))
        s.blit(bar, (0, 0))
        pygame.draw.line(s, GOLD, (0, 34), (W, 34), 2)
        text(s, f"SCORE {self.score:06d}", (12, 8), 28, GOLD)
        img = pygame.transform.scale(self.art.gem, (22, 22))
        s.blit(img, (235, 6))
        text(s, f"x{self.gems:03d}", (262, 8), 28, (255, 255, 255))
        text(s, f"TIME {int(self.time_left):03d}", (360, 8), 28, (255, 160, 160) if self.time_left < 30 else GOLD)
        text(s, f"LIVES {self.lives}", (500, 8), 28, GOLD)
        text(s, self.level_name + ("   PUNK!" if self.punk else ""), (640, 8), 28, (255, 140, 220) if self.punk else (200, 220, 255))
        if self.boost > 0:
            text(s, f"BLITZ {self.boost:3.1f}", (12, 44), 28, (160, 240, 255))
        if self.jump_mult > 1:
            text(s, "SUPER JUMP", (800, 8), 28, (160, 255, 160))
        if self.banner > 0 and self.state == "play":
            text(s, "SUPER JUMP!", (W // 2, 120), 84, (160, 255, 160), center=True, off=4)

    def overlay(self, s, title, lines) -> None:
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 175))
        s.blit(dim, (0, 0))
        text(s, title, (W // 2, H // 2 - 70), 84, GOLD, center=True, off=4)
        for i, ln in enumerate(lines):
            text(s, ln, (W // 2, H // 2 + 10 + i * 36), 32, (255, 255, 255), center=True)

    def draw_title(self, s) -> None:
        if self.art.title_bg:
            s.blit(self.art.title_bg, (0, 0))
        else:
            s.fill((0, 0, 0))
        for sx, sy, f in self.stars:
            pygame.draw.rect(s, (90, 90, 130), ((sx - self.t * 30 * f * 3) % W, sy, 2, 2))
        title_heading = MAKER_PROJECT.get("screens", {}).get("title_text") or "GIANA SISTERS"
        text(s, title_heading, (W // 2, 120), 130, GOLD, center=True, shadow=RED, off=6)
        text(s, AUTHOR, (W // 2, 200), 34, (255, 200, 200), center=True)
        a = self.art
        for i, (kind, x) in enumerate((("E", 170), ("e", 270), ("m", 690), ("c", 790))):
            d = a.en[kind]["L"]
            img = d[int(self.t * 7 + i) % len(d)]
            s.blit(img, (x, 420 - img.get_height()))
        giana = a.pl[("n", 1)]
        big = pygame.transform.scale(giana[1 + int(self.t * 10) % 4] if len(giana) > 1 else giana[0], (giana[0].get_width() * 3, giana[0].get_height() * 3))
        s.blit(big, (W // 2 - big.get_width() // 2, 420 - big.get_height()))
        for x in range(0, W, TILE):
            s.blit(a.themes[0].ground, (x, 420))
            s.blit(a.themes[0].ground, (x, 460))
        if int(self.t * 2) % 2 == 0:
            text(s, "PRESS ENTER", (W // 2, 500), 44, (255, 255, 255), center=True)
        text(s, AUTHOR, (W - 220, H - 26), 22, (200, 200, 230), shadow=None)

    def draw(self) -> None:
        s = self.screen
        if self.state == "title":
            self.draw_title(s)
        else:
            self.draw_world(s)
            self.draw_hud(s)
            if self.state == "paused":
                self.overlay(s, "PAUSE", ["P / ESC - weiter"])
            elif self.state == "win":
                self.overlay(s, "STAGE CLEAR!", [f"Score {self.score}   Diamanten {self.gems}", "ENTER - weiter"])
            elif self.state == "gameover":
                if self.art.gameover_bg:
                    s.blit(self.art.gameover_bg, (0, 0))
                skull = self.art.skull[int(self.t * 6) % 3]
                go_heading = MAKER_PROJECT.get("screens", {}).get("gameover_text") or "GAME OVER"
                self.overlay(s, go_heading, [f"Score {self.score}", "ENTER - Titelbildschirm"])
                s.blit(skull, (W // 2 - skull.get_width() // 2, 70))
            elif self.state == "end":
                self.overlay(s, "GESCHAFFT!", [f"Endstand: {self.score} Punkte", "ENTER - Titelbildschirm"])
                s.blit(self.art.cheer, (W // 2 - self.art.cheer.get_width() // 2, 70))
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
            self.sfx.music_state(self.state == "play")
            while acc >= DT:
                self.t += 0.0
                self.update(DT, pygame.key.get_pressed())
                acc -= DT
            self.draw()


def show_missing(screen, missing: list[str]) -> None:
    clock = pygame.time.Clock()
    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE):
                pygame.quit()
                sys.exit(0)
        screen.fill((30, 8, 12))
        text(screen, "Sprite-Sheets fehlen", (W // 2, 80), 64, GOLD, center=True)
        lines = ["Lege deine Giana-Sheets (PNG) in den Ordner  giana_assets/  neben das Programm.",
                 "Benötigt werden Dateien, die auf diese Namen enden:", ""]
        lines += [f"   *{m}" for m in missing]
        lines += ["", "Ordner: " + str(EXE_DIR / "giana_assets"), "", "ESC = Beenden"]
        for i, ln in enumerate(lines):
            text(screen, ln, (60, 150 + i * 32), 28, (255, 255, 255), shadow=None)
        pygame.display.flip()
        clock.tick(30)


def main() -> None:
    pygame.mixer.pre_init(SAMPLE_RATE, -16, 1, 512)
    pygame.init()
    pygame.display.set_mode((W, H), pygame.SCALED | pygame.RESIZABLE)
    pygame.display.set_caption(f"{TITLE} - {AUTHOR}")
    art = Art()
    if not art.ok:
        show_missing(pygame.display.get_surface(), art.missing)
        return
    Giana(art).run()


if __name__ == "__main__":
    main()
'''


# =====================================================================
# PIXEL-ART SPRITE EDITOR (Für Player & Gegner Sprites)
# =====================================================================
class SpriteEditorWindow(tk.Toplevel):
    def __init__(self, parent, title, save_path, callback):
        super().__init__(parent)
        apply_maker_icon(self, getattr(parent, "assets_dir", None))
        self.title(title)
        self.save_path = save_path
        self.callback = callback
        self.grid_size = 16
        self.pixel_scale = 20
        self.current_color = "#e84646"
        self.pixels = [[None for _ in range(self.grid_size)] for _ in range(self.grid_size)]

        self.canvas = tk.Canvas(
            self,
            width=self.grid_size * self.pixel_scale,
            height=self.grid_size * self.pixel_scale,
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

        self.draw_grid()

    def draw_grid(self):
        self.canvas.delete("all")
        for y in range(self.grid_size):
            for x in range(self.grid_size):
                x1, y1 = x * self.pixel_scale, y * self.pixel_scale
                x2, y2 = x1 + self.pixel_scale, y1 + self.pixel_scale
                color = self.pixels[y][x] if self.pixels[y][x] else "#f0f0f0"
                self.canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="#cccccc")

    def paint(self, event):
        x, y = event.x // self.pixel_scale, event.y // self.pixel_scale
        if 0 <= x < self.grid_size and 0 <= y < self.grid_size:
            self.pixels[y][x] = self.current_color
            self.draw_grid()

    def erase(self, event):
        x, y = event.x // self.pixel_scale, event.y // self.pixel_scale
        if 0 <= x < self.grid_size and 0 <= y < self.grid_size:
            self.pixels[y][x] = None
            self.draw_grid()

    def choose_color(self):
        color = colorchooser.askcolor(color=self.current_color)[1]
        if color:
            self.current_color = color

    def clear_grid(self):
        self.pixels = [[None for _ in range(self.grid_size)] for _ in range(self.grid_size)]
        self.draw_grid()

    def import_image(self):
        path = filedialog.askopenfilename(title="Sprite-Bild importieren", filetypes=IMAGE_FILETYPES)
        if path:
            raw = make_sheet_background_transparent(load_pygame_image_alpha(path))
            target_sz = ENEMY_SPRITE_SIZE if "enemy" in os.path.basename(self.save_path).lower() else PLAYER_SPRITE_SIZE
            processed = process_sprite_or_tile_surface(raw, target_sz, trim=True, semi_transparent=False)
            base = os.path.splitext(self.save_path)[0]
            target = base + ".png"
            pygame.image.save(processed, target)
            self.callback(target)
            self.destroy()

    def save_sprite(self):
        surf = pygame.Surface((self.grid_size, self.grid_size), pygame.SRCALPHA)
        for y in range(self.grid_size):
            for x in range(self.grid_size):
                hex_col = self.pixels[y][x]
                if hex_col:
                    r = int(hex_col[1:3], 16)
                    g = int(hex_col[3:5], 16)
                    b = int(hex_col[5:7], 16)
                    surf.set_at((x, y), (r, g, b, 255))
        target_sz = ENEMY_SPRITE_SIZE if "enemy" in os.path.basename(self.save_path).lower() else PLAYER_SPRITE_SIZE
        processed = process_sprite_or_tile_surface(surf, target_sz, trim=True, semi_transparent=False)
        pygame.image.save(processed, self.save_path)
        self.callback(self.save_path)
        self.destroy()


# =====================================================================
# DIALOG: NEUES SPIEL ERSTELLEN (MIT SPIEL VON / AUTHOR)
# =====================================================================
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
        self.title_var = tk.StringVar(value="don24crks jump n run engine - GIANA SISTERS Edition")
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
        title = self.title_var.get().strip() or "don24crks jump n run engine - GIANA SISTERS Edition"
        author = self.author_var.get().strip() or "don24crk"
        self.on_confirm(title, author)
        self.destroy()


# =====================================================================
# HAUPTANWENDUNG: don24crks 2D Jump n Run Maker
# =====================================================================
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

    def __init__(self, root):
        self.root = root
        self.project_file = None
        self.assets_dir = os.path.join(os.getcwd(), GIANA_ASSETS_DIRNAME)
        self.levels_dir = ensure_demo_level_3(os.getcwd())
        self.cache_dir = os.path.join(os.getcwd(), "_maker_cache")
        os.makedirs(self.assets_dir, exist_ok=True)
        os.makedirs(self.cache_dir, exist_ok=True)
        self.engine_path = self._ensure_standard_giana_engine()

        apply_maker_icon(self.root, self.assets_dir)
        self.root.title(APP_TITLE)
        self.root.geometry("1280x800")

        self.test_process = None
        self.test_build_dir = os.path.join(os.getcwd(), "_temp_giana_test_build")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.undo_stack = []
        self.redo_stack = []

        self.current_tool = tk.StringVar(value="SYM_#")
        self.selected_symbol = "#"
        self.selected_tile_id = 0
        self.selected_sheet_frame_id = 0
        self.sheet_fw_var = tk.StringVar(value=str(TILE_SIZE))
        self.sheet_fh_var = tk.StringVar(value=str(TILE_SIZE))
        self.tilesheet_tk_images = []
        self.spritesheet_tk_images = []
        self.spritesheet_tile_tk_images = []
        self.spritesheet_preview_tk_images = []
        self.canvas_sprite_cache: dict[str, tk.PhotoImage] = {}

        self.init_new_project_data(
            title="don24crks jump n run engine - GIANA SISTERS Edition",
            author="don24crk",
        )
        self.build_menu()
        self.build_ui()
        self.bind_shortcuts()
        self._auto_load_demo_level_3_on_startup()
        self._auto_load_giana_assets_on_startup()
        self.refresh_available_spritesheets()
        self.update_status_label()
        self.redraw_level()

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

    def _auto_load_demo_level_3_on_startup(self) -> None:
        level_path = ensure_demo_level_3(os.getcwd())
        if not os.path.isfile(level_path):
            return
        try:
            with open(level_path, "r", encoding="utf-8") as f:
                rows = [line.rstrip("\n") for line in f.read().splitlines() if line.strip() != ""]
            if rows:
                self.project["level_rows"] = rows
                self.project["level_name"] = os.path.splitext(DEMO_LEVEL_3_FILENAME)[0]
        except OSError:
            pass

    def _collect_giana_asset_files(self) -> list[str]:
        found: list[str] = []
        search_dirs = [
            self.assets_dir,
            os.path.join(os.getcwd(), GIANA_ASSETS_DIRNAME),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), GIANA_ASSETS_DIRNAME),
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

            if "tilesheet" in low or "stage_01" in low or "stage_02" in low or "environment" in low or "enviroment" in low:
                tilesheets.append(path)
                continue

            if "player" in low or "giana_sisters" in low:
                player_frames.append(path)
                if not self.project["sprites"].get("player"):
                    self.project["sprites"]["player"] = path
                continue

            if "enemy" in low or "enemies" in low:
                enemy_frames.append(path)
                if not self.project["sprites"].get("enemy"):
                    self.project["sprites"]["enemy"] = path
                continue

            for t_key in self.TILE_SPRITE_SPECS:
                if t_key in low:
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
            ss_path = self.project["spritesheet"]
            if os.path.isfile(ss_path):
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

        if tilesheets:
            self.project["tilesheets"] = tilesheets
            if not self.project.get("tilesheet"):
                self.project["tilesheet"] = tilesheets[0]
            ts_path = self.project["tilesheet"]
            if os.path.isfile(ts_path):
                try:
                    self.slice_tilesheet(ts_path)
                except Exception:
                    pass

    def init_new_project_data(self, title="don24crks jump n run engine - GIANA SISTERS Edition", author="don24crk"):
        rows = self._default_rows()
        self.project = {
            "title": title,
            "author": author,
            "engine": GIANA_ENGINE_FILENAME,
            "assets_dir": GIANA_ASSETS_DIRNAME,
            "tile_size": TILE_SIZE,
            "level_name": "Level 1",
            "level_rows": rows,
            "sheet_tiles": {},
            "tilesheet": None,
            "tilesheets": [],
            "spritesheet": None,
            "spritesheets": [],
            "spritesheet_frame_w": TILE_SIZE,
            "spritesheet_frame_h": TILE_SIZE,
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
            },
            "audio": {
                "bgm": None,
                "jump_sfx": None,
            },
        }
        self.undo_stack.clear()
        self.redo_stack.clear()

    def _get_canvas_photo(self, key: str, img_path: str | None, size: tuple[int, int]) -> tk.PhotoImage | None:
        if not img_path or not os.path.isfile(img_path):
            return None
        mtime = os.path.getmtime(img_path)
        cache_key = f"{key}:{img_path}:{size[0]}x{size[1]}:{mtime}"
        if cache_key in self.canvas_sprite_cache:
            return self.canvas_sprite_cache[cache_key]
        try:
            raw = load_pygame_image_alpha(img_path)
            scaled = pygame.transform.smoothscale(raw, size)
            tmp_png = os.path.join(self.cache_dir, f"canvas_{key}_{size[0]}x{size[1]}_{int(mtime * 1000)}.png")
            pygame.image.save(scaled, tmp_png)
            photo = tk.PhotoImage(file=tmp_png)
            self.canvas_sprite_cache[cache_key] = photo
            return photo
        except Exception:
            return None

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
        file_menu.add_command(label="SPIEL TESTEN", command=self.test_play, accelerator="F5")
        file_menu.add_command(label="KOMPILIEREN (EXE)", command=self.compile_game)
        file_menu.add_separator()
        file_menu.add_command(label="Beenden", command=self.on_close)
        menubar.add_cascade(label="Datei", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Undo (Rückgängig)", command=self.undo, accelerator="Ctrl+Z")
        edit_menu.add_command(label="Redo (Wiederholen)", command=self.redo, accelerator="Ctrl+Y")
        menubar.add_cascade(label="Bearbeiten", menu=edit_menu)

        asset_menu = tk.Menu(menubar, tearoff=0)
        asset_menu.add_command(label="Player Sprite erstellen", command=self.open_player_editor)
        asset_menu.add_command(label="Player Sprite laden...", command=self.load_player_sprite)
        asset_menu.add_separator()
        asset_menu.add_command(label="Gegner Sprite erstellen", command=self.open_enemy_editor)
        asset_menu.add_command(label="Gegner Sprite laden...", command=self.load_enemy_sprite)
        asset_menu.add_separator()
        asset_menu.add_command(label="Tile Sprite laden...", command=self.load_tile_sprite)
        asset_menu.add_command(label="Spritesheet laden...", command=self.load_spritesheet)
        asset_menu.add_command(label="Tilesheet laden...", command=self.load_tilesheet)
        asset_menu.add_separator()
        asset_menu.add_command(label="Title Screen erstellen", command=self.edit_title_screen)
        asset_menu.add_command(label="Gameover Screen erstellen", command=self.edit_gameover_screen)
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
        self.root.bind("<F5>", lambda e: self.test_play())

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
        tk.Button(toolbar, text="Tile Sprite laden", command=self.load_tile_sprite).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Spritesheet laden", command=self.load_spritesheet).pack(side=tk.LEFT, padx=2, pady=2)
        tk.Button(toolbar, text="Tilesheet laden", command=self.load_tilesheet).pack(side=tk.LEFT, padx=2, pady=2)
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4)
        tk.Button(toolbar, text="▶ SPIEL TESTEN", bg="#2196F3", fg="white", command=self.test_play).pack(
            side=tk.LEFT, padx=4, pady=2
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

        left_panel.bind("<Configure>", _sync_left_scroll)
        left_canvas.bind("<Configure>", _sync_left_scroll)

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
        tk.Label(frame_size_row, text="Frame W/H:", bg="#f4f4f4").pack(side=tk.LEFT)
        tk.Entry(frame_size_row, textvariable=self.sheet_fw_var, width=5).pack(side=tk.LEFT, padx=2)
        tk.Entry(frame_size_row, textvariable=self.sheet_fh_var, width=5).pack(side=tk.LEFT, padx=2)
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
        if os.path.isdir(self.assets_dir):
            for fname in sorted(os.listdir(self.assets_dir)):
                low = fname.lower()
                if "spritesheet" in low and low.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")):
                    full_p = os.path.join(self.assets_dir, fname)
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
        fw = self.project.get("spritesheet_frame_w", TILE_SIZE)
        fh = self.project.get("spritesheet_frame_h", TILE_SIZE)
        self.sheet_frame_info_label.config(
            text=f"Frame #{frame_idx}\n{fw}x{fh} px -> {TILE_SIZE}x{TILE_SIZE}"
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
            fw = max(4, int(self.sheet_fw_var.get()))
            fh = max(4, int(self.sheet_fh_var.get()))
        except ValueError:
            messagebox.showwarning("Ungültige Größe", "Bitte gültige Zahlen für Frame W und H eingeben.")
            return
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

    def update_status_label(self):
        p_frames = self.project.get("player_frames") or []
        p_spr = (
            f"{len(p_frames)} Player-Frames"
            if p_frames
            else (os.path.basename(self.project["sprites"]["player"]) if self.project["sprites"]["player"] else "Giana-Sheet")
        )
        e_frames = self.project.get("enemy_frames") or []
        e_spr = (
            f"{len(e_frames)} Gegner-Sprites"
            if len(e_frames) > 1
            else (os.path.basename(self.project["sprites"]["enemy"]) if self.project["sprites"]["enemy"] else "Giana-Sheet")
        )
        d_spr = os.path.basename(self.project["sprites"]["dirt"]) if self.project["sprites"].get("dirt") else "Giana-Stage"
        g_spr = os.path.basename(self.project["sprites"]["grass"]) if self.project["sprites"].get("grass") else "Giana-Stage"
        pl_spr = os.path.basename(self.project["sprites"]["plank"]) if self.project["sprites"].get("plank") else "Giana-Stage"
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
            else (os.path.basename(self.project["tilesheet"]) if self.project.get("tilesheet") else "Environments/Stage")
        )
        st_count = len(self.project.get("sheet_tiles") or {})
        bgm = os.path.basename(self.project["audio"]["bgm"]) if self.project["audio"]["bgm"] else "Engine-Chiptune"
        sfx = os.path.basename(self.project["audio"]["jump_sfx"]) if self.project["audio"]["jump_sfx"] else "Engine-SFX"

        info = (
            f"Standard-Engine: {GIANA_ENGINE_FILENAME}\n"
            f"Assets: {GIANA_ASSETS_DIRNAME}/\n"
            f"Level: {LEVELS_DIRNAME}/{DEMO_LEVEL_3_FILENAME} ({self.project.get('level_name')})\n"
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
        self.redo_stack.append(self._snapshot_state())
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

    def _get_cell(self, gx, gy):
        rows = self.project["level_rows"]
        if 0 <= gy < len(rows) and 0 <= gx < len(rows[gy]):
            return rows[gy][gx]
        return " "

    def _set_sheet_tile(self, gx, gy, frame_idx):
        self.project.setdefault("sheet_tiles", {})
        self.project["sheet_tiles"][f"{gx},{gy}"] = int(frame_idx)
        if self._get_cell(gx, gy) == " ":
            self._set_cell(gx, gy, "#")

    def _clear_sheet_tile(self, gx, gy):
        st = self.project.get("sheet_tiles")
        if st and f"{gx},{gy}" in st:
            del st[f"{gx},{gy}"]

    def on_canvas_click(self, event):
        self.push_undo_state()
        self.apply_tool_at(event.x, event.y)

    def on_canvas_drag(self, event):
        self.apply_tool_at(event.x, event.y)

    def on_canvas_right_click(self, event):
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
            if sym == " ":
                self._clear_sheet_tile(gx, gy)
            self._set_cell(gx, gy, sym)
        self.update_status_label()
        self.redraw_level()

    def redraw_level(self):
        self.level_canvas.delete("all")
        rows = self.project["level_rows"]
        sheet_tiles = self.project.get("sheet_tiles") or {}
        h = max(GRID_H, len(rows))
        w = max(GRID_W, max((len(r) for r in rows), default=GRID_W))
        self.level_canvas.config(scrollregion=(0, 0, w * TILE_SIZE, h * TILE_SIZE))

        sprites = self.project.get("sprites", {})
        dirt_photo = self._get_canvas_photo("dirt", sprites.get("dirt"), DIRT_TILE_SIZE)
        grass_photo = self._get_canvas_photo("grass", sprites.get("grass"), GRASS_TILE_SIZE)
        plank_photo = self._get_canvas_photo("plank", sprites.get("plank"), PLANK_TILE_SIZE)
        coin_photo = self._get_canvas_photo("coin", sprites.get("coin"), (TILE_SIZE - 16, TILE_SIZE - 16))
        player_photo = self._get_canvas_photo("player", sprites.get("player"), PLAYER_SPRITE_SIZE)
        enemy_photo = self._get_canvas_photo("enemy", sprites.get("enemy"), ENEMY_SPRITE_SIZE)

        def row_has_solid_above(tx, ty):
            if ty - 1 < 0 or ty - 1 >= len(rows):
                return False
            above_row = rows[ty - 1]
            return tx < len(above_row) and above_row[tx] == "#"

        for y in range(h):
            row = rows[y] if y < len(rows) else ""
            for x in range(w):
                ch = row[x] if x < len(row) else " "
                x1, y1 = x * TILE_SIZE, y * TILE_SIZE
                x2, y2 = x1 + TILE_SIZE, y1 + TILE_SIZE

                if ch == "#":
                    if dirt_photo:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=dirt_photo)
                    elif self.tilesheet_tk_images and self.selected_tile_id < len(self.tilesheet_tk_images):
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=self.tilesheet_tk_images[self.selected_tile_id])
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y2, fill="#7a5234", outline="#4a321f")
                    if not row_has_solid_above(x, y):
                        if grass_photo:
                            self.level_canvas.create_image(x1, y1, anchor="nw", image=grass_photo)
                elif ch == "=":
                    if plank_photo:
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=plank_photo)
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y1 + 14, fill="#b08048", outline="#5c4224")
                elif ch == "^":
                    self.level_canvas.create_polygon(x1 + 4, y2, x1 + TILE_SIZE // 2, y1 + 12, x2 - 4, y2, fill="#d2d6e0", outline="#555")
                elif ch == "o":
                    if coin_photo:
                        self.level_canvas.create_image(x1 + 8, y1 + 8, anchor="nw", image=coin_photo)
                    else:
                        self.level_canvas.create_oval(x1 + 10, y1 + 10, x2 - 10, y2 - 10, fill="#ffd640", outline="#b8860b")
                elif ch == "P":
                    if player_photo:
                        px = x1 + (TILE_SIZE - PLAYER_SPRITE_SIZE[0]) // 2
                        py = y2 - PLAYER_SPRITE_SIZE[1]
                        self.level_canvas.create_image(px, py, anchor="nw", image=player_photo)
                    else:
                        self.level_canvas.create_rectangle(x1 + 4, y1 + 2, x2 - 4, y2, fill="#e84646", outline="#222")
                        self.level_canvas.create_text(x1 + TILE_SIZE // 2, y1 + TILE_SIZE // 2, text="P", fill="white", font=("Arial", 11, "bold"))
                elif ch == "E":
                    if enemy_photo:
                        ex = x1 + (TILE_SIZE - ENEMY_SPRITE_SIZE[0]) // 2
                        ey = y2 - ENEMY_SPRITE_SIZE[1]
                        self.level_canvas.create_image(ex, ey, anchor="nw", image=enemy_photo)
                    else:
                        self.level_canvas.create_rectangle(x1 + 4, y1 + 6, x2 - 4, y2, fill="#8c46be", outline="#222")
                        self.level_canvas.create_text(x1 + TILE_SIZE // 2, y1 + TILE_SIZE // 2, text="E", fill="white", font=("Arial", 11, "bold"))
                elif ch == "G":
                    self.level_canvas.create_rectangle(x1 + 6, y1 + 4, x2 - 6, y2, fill="#f0c828", outline="#222")
                    self.level_canvas.create_text(x1 + TILE_SIZE // 2, y1 + TILE_SIZE // 2, text="G", fill="#111", font=("Arial", 11, "bold"))
                elif ch in ("M", "V"):
                    self.level_canvas.create_rectangle(x1, y1 + 10, x2, y2 - 10, fill="#969eb2", outline="#333")
                    self.level_canvas.create_text(x1 + TILE_SIZE // 2, y1 + TILE_SIZE // 2, text=ch, fill="#111", font=("Arial", 10, "bold"))
                else:
                    self.level_canvas.create_rectangle(x1, y1, x2, y2, outline="#9ecbff")

                st_idx = sheet_tiles.get(f"{x},{y}")
                if st_idx is not None and 0 <= st_idx < len(self.spritesheet_tile_tk_images):
                    self.level_canvas.create_image(x1, y1, anchor="nw", image=self.spritesheet_tile_tk_images[st_idx])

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
        self.refresh_available_spritesheets()
        self.update_status_label()
        self.redraw_level()

    def import_ascii_level(self):
        initial_dir = os.path.join(os.getcwd(), LEVELS_DIRNAME)
        if not os.path.isdir(initial_dir):
            initial_dir = os.getcwd()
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
        initial_dir = os.path.join(os.getcwd(), LEVELS_DIRNAME)
        if not os.path.isdir(initial_dir):
            initial_dir = os.getcwd()
        path = filedialog.asksaveasfilename(
            initialdir=initial_dir,
            defaultextension=".txt",
            filetypes=[("Textdateien", "*.txt")],
        )
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(self.project["level_rows"]) + "\n")
            messagebox.showinfo("Exportiert", f"ASCII-Level gespeichert unter:\n{path}")

    def load_project(self):
        path = filedialog.askopenfilename(filetypes=[("don24crk Projekt", "*.d24 *.json")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.project = json.load(f)
            self.project.setdefault("author", "don24crk")
            self.project["engine"] = GIANA_ENGINE_FILENAME
            self.project.setdefault("assets_dir", GIANA_ASSETS_DIRNAME)
            self.project.setdefault("level_rows", self._default_rows())
            self.project.setdefault("sheet_tiles", {})
            self.project.setdefault("sprites", {})
            self.project.setdefault("player_frames", [])
            self.project.setdefault("enemy_frames", [])
            self.project.setdefault("tile_variants", {})
            self.project.setdefault("spritesheets", [])
            self.project.setdefault("tilesheets", [])
            self.project_file = path
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.canvas_sprite_cache.clear()
            self.refresh_available_spritesheets()
            if self.project.get("tilesheet") and os.path.exists(self.project["tilesheet"]):
                self.slice_tilesheet(self.project["tilesheet"])
            if self.project.get("spritesheet") and os.path.exists(self.project["spritesheet"]):
                fw = self.project.get("spritesheet_frame_w", TILE_SIZE)
                fh = self.project.get("spritesheet_frame_h", TILE_SIZE)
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
            with open(self.project_file, "w", encoding="utf-8") as f:
                json.dump(self.project, f, indent=4)
            messagebox.showinfo("Gespeichert", f"Gespeichert unter:\n{self.project_file}")

    def save_project_as(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".d24",
            filetypes=[("don24crk Projekt", "*.d24"), ("JSON", "*.json")],
        )
        if path:
            self.project_file = path
            self.save_project()

    def open_player_editor(self):
        save_path = os.path.join(self.assets_dir, "player_sprite.png")
        SpriteEditorWindow(self.root, "Player Sprite erstellen", save_path, self.on_player_saved)

    def load_player_sprite(self):
        paths = filedialog.askopenfilenames(title="Player Sprite(s) laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return
        saved_paths: list[str] = []
        for idx, path in enumerate(paths):
            raw = make_sheet_background_transparent(load_pygame_image_alpha(path))
            processed = process_sprite_or_tile_surface(raw, PLAYER_SPRITE_SIZE, trim=True, semi_transparent=False)
            base_name = os.path.splitext(os.path.basename(path))[0]
            fname = f"player_sprite_{base_name}.png" if len(paths) == 1 else f"player_sprite_{idx}_{base_name}.png"
            dest = os.path.join(self.assets_dir, fname)
            pygame.image.save(processed, dest)
            saved_paths.append(dest)

        self.project["player_frames"] = saved_paths
        self.on_player_saved(saved_paths[0])
        if len(saved_paths) == 1:
            messagebox.showinfo("Player Sprite", "Player Sprite zugeschnitten, skaliert und gesetzt!")
        else:
            messagebox.showinfo("Player Sprites", f"{len(saved_paths)} Player Sprites geladen und als Player-Frames gesetzt!")

    def on_player_saved(self, path):
        self.project["sprites"]["player"] = path
        if not self.project.get("player_frames"):
            self.project["player_frames"] = [path]
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()

    def open_enemy_editor(self):
        save_path = os.path.join(self.assets_dir, "enemy_sprite.png")
        SpriteEditorWindow(self.root, "Gegner Sprite erstellen", save_path, self.on_enemy_saved)

    def load_enemy_sprite(self):
        paths = filedialog.askopenfilenames(title="Gegner Sprite(s) laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return
        saved_paths: list[str] = []
        for idx, path in enumerate(paths):
            raw = make_sheet_background_transparent(load_pygame_image_alpha(path))
            processed = process_sprite_or_tile_surface(raw, ENEMY_SPRITE_SIZE, trim=True, semi_transparent=False)
            base_name = os.path.splitext(os.path.basename(path))[0]
            fname = f"enemy_sprite_{base_name}.png" if len(paths) == 1 else f"enemy_sprite_{idx}_{base_name}.png"
            dest = os.path.join(self.assets_dir, fname)
            pygame.image.save(processed, dest)
            saved_paths.append(dest)

        self.project["enemy_frames"] = saved_paths
        self.on_enemy_saved(saved_paths[0])
        if len(saved_paths) == 1:
            messagebox.showinfo("Gegner Sprite", "Gegner Sprite zugeschnitten, skaliert und gesetzt!")
        else:
            messagebox.showinfo("Gegner Sprites", f"{len(saved_paths)} Gegner Sprites geladen und gesetzt!")

    def on_enemy_saved(self, path):
        self.project["sprites"]["enemy"] = path
        if not self.project.get("enemy_frames"):
            self.project["enemy_frames"] = [path]
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()

    def _ask_tile_sprite_type(self) -> str | None:
        chosen: dict[str, str | None] = {"key": None}
        dialog = tk.Toplevel(self.root)
        apply_maker_icon(dialog, self.assets_dir)
        dialog.title("Tile Sprite Typ wählen")
        dialog.geometry("320x230")
        dialog.resizable(False, False)
        dialog.grab_set()

        tk.Label(
            dialog,
            text="Für welches Tile soll das Sprite geladen werden?",
            font=("Arial", 10, "bold"),
            wraplength=280,
        ).pack(pady=(14, 8))

        type_var = tk.StringVar(value="dirt")
        for key, (label, _, _) in self.TILE_SPRITE_SPECS.items():
            tk.Radiobutton(dialog, text=label, variable=type_var, value=key).pack(anchor="w", padx=32, pady=2)

        def _ok():
            chosen["key"] = type_var.get()
            dialog.destroy()

        btn_row = tk.Frame(dialog)
        btn_row.pack(pady=14)
        tk.Button(btn_row, text="Datei wählen", bg="#4CAF50", fg="white", width=12, command=_ok).pack(side=tk.LEFT, padx=6)
        tk.Button(btn_row, text="Abbrechen", width=12, command=dialog.destroy).pack(side=tk.LEFT, padx=6)

        self.root.wait_window(dialog)
        return chosen["key"]

    def load_tile_sprite(self, tile_key: str | None = None):
        if tile_key not in self.TILE_SPRITE_SPECS:
            tile_key = self._ask_tile_sprite_type()
        if not tile_key or tile_key not in self.TILE_SPRITE_SPECS:
            return

        paths = filedialog.askopenfilenames(title="Tile Sprite(s) laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return

        label, target_size, trim_flag = self.TILE_SPRITE_SPECS[tile_key]
        saved_paths: list[str] = []
        for idx, path in enumerate(paths):
            raw = make_sheet_background_transparent(load_pygame_image_alpha(path))
            processed = process_sprite_or_tile_surface(
                raw,
                target_size,
                trim=trim_flag,
                semi_transparent=False,
            )
            base_name = os.path.splitext(os.path.basename(path))[0]
            fname = f"tile_{tile_key}_{base_name}.png" if len(paths) == 1 else f"tile_{tile_key}_{idx}_{base_name}.png"
            dest = os.path.join(self.assets_dir, fname)
            pygame.image.save(processed, dest)
            saved_paths.append(dest)

        self.project.setdefault("sprites", {})[tile_key] = saved_paths[0]
        self.project.setdefault("tile_variants", {})[tile_key] = saved_paths
        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()
        if len(saved_paths) == 1:
            messagebox.showinfo(
                "Tile Sprite geladen",
                f"Tile Sprite für '{label}' ({target_size[0]}x{target_size[1]} px) geladen und gesetzt!",
            )
        else:
            messagebox.showinfo(
                "Tile Sprites geladen",
                f"{len(saved_paths)} Tile Sprites für '{label}' ({target_size[0]}x{target_size[1]} px) geladen und gesetzt!",
            )

    def _infer_grid_cell_size(self, sheet_w: int, sheet_h: int) -> tuple[int, int]:
        if sheet_w >= TILE_SIZE and sheet_h >= TILE_SIZE:
            if sheet_w % TILE_SIZE == 0 and sheet_h % TILE_SIZE == 0:
                return TILE_SIZE, TILE_SIZE
        for cand in (16, 24, 32, 40, 48, 64):
            if sheet_w % cand == 0 and sheet_h % cand == 0 and (sheet_w // cand) >= 1 and (sheet_h // cand) >= 1:
                return cand, cand
        cols = max(1, min(8, sheet_w // max(1, TILE_SIZE)))
        rows = max(1, min(8, sheet_h // max(1, TILE_SIZE)))
        return max(8, sheet_w // cols), max(8, sheet_h // rows)

    def load_spritesheet(self):
        paths = filedialog.askopenfilenames(title="Spritesheet(s) laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return

        processed_sheets: list[tuple[str, int, int]] = []
        for s_idx, path in enumerate(paths):
            raw_sheet = make_sheet_background_transparent(load_pygame_image_alpha(path))
            dest = os.path.join(
                self.assets_dir, f"spritesheet_{s_idx}_{os.path.splitext(os.path.basename(path))[0]}_alpha.png"
            )
            pygame.image.save(raw_sheet, dest)
            fw, fh = self._infer_grid_cell_size(raw_sheet.get_width(), raw_sheet.get_height())
            processed_sheets.append((dest, fw, fh))

        primary_dest, primary_fw, primary_fh = processed_sheets[0]
        self.sheet_fw_var.set(str(primary_fw))
        self.sheet_fh_var.set(str(primary_fh))

        existing_sheets = [p for p in (self.project.get("spritesheets") or []) if p not in [x[0] for x in processed_sheets]]
        self.project["spritesheets"] = [x[0] for x in processed_sheets] + existing_sheets
        self.project["spritesheet"] = primary_dest
        self.project["spritesheet_frame_w"] = primary_fw
        self.project["spritesheet_frame_h"] = primary_fh
        self.refresh_available_spritesheets()

        self.slice_spritesheet(primary_dest, primary_fw, primary_fh)
        if self.spritesheet_tile_tk_images:
            self.selected_sheet_frame_id = 0
            self.current_tool.set("SS_TILE")

        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()
        messagebox.showinfo(
            "Spritesheet(s) geladen",
            f"{len(processed_sheets)} Spritesheet(s) geladen. Wähle einen Frame und nutze 'Spritesheet-Frame setzen', "
            "'Frame als Player Sprite' oder 'Frame als Gegner Sprite'.",
        )

    def slice_spritesheet(self, path, frame_w=TILE_SIZE, frame_h=TILE_SIZE) -> list[pygame.Surface]:
        self.spritesheet_tk_images.clear()
        self.spritesheet_tile_tk_images.clear()
        self.spritesheet_preview_tk_images.clear()
        self.spritesheet_listbox.delete(0, tk.END)
        extracted_surfaces: list[pygame.Surface] = []
        try:
            sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(path))
            cols = max(1, sheet_surf.get_width() // max(1, frame_w))
            rows = max(1, sheet_surf.get_height() // max(1, frame_h))
            idx = 0
            for r in range(rows):
                for c in range(cols):
                    rect = pygame.Rect(c * frame_w, r * frame_h, frame_w, frame_h)
                    if rect.right <= sheet_surf.get_width() and rect.bottom <= sheet_surf.get_height():
                        cell_surf = sheet_surf.subsurface(rect).copy()
                        extracted_surfaces.append(cell_surf)

                        preview_surf = process_sprite_or_tile_surface(
                            cell_surf, (TILE_SIZE, TILE_SIZE), trim=True, semi_transparent=False
                        )
                        tmp_png = os.path.join(self.cache_dir, f"ss_frame_{idx}_tk.png")
                        pygame.image.save(preview_surf, tmp_png)
                        self.spritesheet_tk_images.append(tk.PhotoImage(file=tmp_png))

                        tile_surf = process_sprite_or_tile_surface(
                            cell_surf, (TILE_SIZE, TILE_SIZE), trim=False, semi_transparent=False
                        )
                        tmp_tile_png = os.path.join(self.cache_dir, f"ss_tile_{idx}_tk.png")
                        pygame.image.save(tile_surf, tmp_tile_png)
                        self.spritesheet_tile_tk_images.append(tk.PhotoImage(file=tmp_tile_png))

                        box_surf = process_sprite_or_tile_surface(
                            cell_surf, (44, 44), trim=True, semi_transparent=False
                        )
                        tmp_box_png = os.path.join(self.cache_dir, f"ss_box_{idx}_tk.png")
                        pygame.image.save(box_surf, tmp_box_png)
                        self.spritesheet_preview_tk_images.append(tk.PhotoImage(file=tmp_box_png))

                        self.spritesheet_listbox.insert(tk.END, f"Frame {idx} ({c},{r})")
                        idx += 1
            if idx > 0:
                self.spritesheet_listbox.select_set(0)
                self.selected_sheet_frame_id = 0
                self.update_sheet_preview(0)
            else:
                self.update_sheet_preview(-1)
        except Exception as e:
            messagebox.showwarning("Spritesheet Hinweis", f"Konnte Spritesheet nicht zerlegen: {e}")
        return extracted_surfaces

    def _export_selected_frame(self, target_filename, target_size):
        sel = self.spritesheet_listbox.curselection()
        if not sel or not self.project.get("spritesheet"):
            messagebox.showwarning("Keine Auswahl", "Bitte zuerst ein Spritesheet laden und einen Frame auswählen.")
            return None
        idx = sel[0]
        sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(self.project["spritesheet"]))
        fw = self.project.get("spritesheet_frame_w", TILE_SIZE)
        fh = self.project.get("spritesheet_frame_h", TILE_SIZE)
        cols = max(1, sheet_surf.get_width() // max(1, fw))
        cx = (idx % cols) * fw
        cy = (idx // cols) * fh
        rect = pygame.Rect(cx, cy, fw, fh)
        if rect.right > sheet_surf.get_width() or rect.bottom > sheet_surf.get_height():
            return None
        raw_frame = sheet_surf.subsurface(rect).copy()
        processed = process_sprite_or_tile_surface(raw_frame, target_size, trim=True, semi_transparent=False)
        out_path = os.path.join(self.assets_dir, target_filename)
        pygame.image.save(processed, out_path)
        return out_path

    def assign_frame_to_player(self):
        out_path = self._export_selected_frame("player_from_sheet.png", PLAYER_SPRITE_SIZE)
        if out_path:
            self.on_player_saved(out_path)
            messagebox.showinfo("Player Sprite", "Ausgewählter Frame als Player Sprite gesetzt!")

    def assign_frame_to_enemy(self):
        out_path = self._export_selected_frame("enemy_from_sheet.png", ENEMY_SPRITE_SIZE)
        if out_path:
            self.project["enemy_frames"] = [out_path]
            self.on_enemy_saved(out_path)
            messagebox.showinfo("Gegner Sprite", "Ausgewählter Frame als Gegner Sprite gesetzt!")

    def load_tilesheet(self):
        paths = filedialog.askopenfilenames(title="Tilesheet(s) laden", filetypes=IMAGE_FILETYPES)
        if not paths:
            return

        processed_sheets: list[str] = []
        all_tile_surfaces: list[pygame.Surface] = []

        for t_idx, path in enumerate(paths):
            raw_sheet = make_sheet_background_transparent(load_pygame_image_alpha(path))
            dest = os.path.join(
                self.assets_dir, f"tilesheet_{t_idx}_{os.path.splitext(os.path.basename(path))[0]}_alpha.png"
            )
            pygame.image.save(raw_sheet, dest)
            processed_sheets.append(dest)
            all_tile_surfaces.extend(self.slice_tilesheet(dest))

        existing_ts = [p for p in (self.project.get("tilesheets") or []) if p not in processed_sheets]
        self.project["tilesheets"] = processed_sheets + existing_ts
        self.project["tilesheet"] = processed_sheets[0]
        self.slice_tilesheet(processed_sheets[0])

        if all_tile_surfaces:
            dirt_raw = all_tile_surfaces[0]
            grass_raw = all_tile_surfaces[1] if len(all_tile_surfaces) > 1 else all_tile_surfaces[0]
            plank_raw = all_tile_surfaces[2] if len(all_tile_surfaces) > 2 else all_tile_surfaces[0]

            dirt_proc = process_sprite_or_tile_surface(dirt_raw, DIRT_TILE_SIZE, trim=False, semi_transparent=False)
            grass_proc = process_sprite_or_tile_surface(grass_raw, GRASS_TILE_SIZE, trim=True, semi_transparent=False)
            plank_proc = process_sprite_or_tile_surface(plank_raw, PLANK_TILE_SIZE, trim=True, semi_transparent=False)

            dirt_out = os.path.join(self.assets_dir, "tile_auto_dirt.png")
            grass_out = os.path.join(self.assets_dir, "tile_auto_grass.png")
            plank_out = os.path.join(self.assets_dir, "tile_auto_plank.png")

            pygame.image.save(dirt_proc, dirt_out)
            pygame.image.save(grass_proc, grass_out)
            pygame.image.save(plank_proc, plank_out)

            self.project["sprites"]["dirt"] = dirt_out
            self.project["sprites"]["grass"] = grass_out
            self.project["sprites"]["plank"] = plank_out

        self.canvas_sprite_cache.clear()
        self.update_status_label()
        self.redraw_level()
        messagebox.showinfo(
            "Tilesheet(s) geladen",
            f"{len(processed_sheets)} Tilesheet(s) verarbeitet und Kacheln als Dirt (#), Grass und Plank (=) zugewiesen.",
        )

    def slice_tilesheet(self, path) -> list[pygame.Surface]:
        self.tilesheet_tk_images.clear()
        self.tile_listbox.delete(0, tk.END)
        extracted_surfaces: list[pygame.Surface] = []
        try:
            sheet_surf = make_sheet_background_transparent(load_pygame_image_alpha(path))
            fw, fh = self._infer_grid_cell_size(sheet_surf.get_width(), sheet_surf.get_height())
            cols = max(1, sheet_surf.get_width() // max(1, fw))
            rows = max(1, sheet_surf.get_height() // max(1, fh))
            idx = 0
            for r in range(rows):
                for c in range(cols):
                    rect = pygame.Rect(c * fw, r * fh, fw, fh)
                    if rect.right <= sheet_surf.get_width() and rect.bottom <= sheet_surf.get_height():
                        cell_surf = sheet_surf.subsurface(rect).copy()
                        extracted_surfaces.append(cell_surf)
                        preview_surf = process_sprite_or_tile_surface(
                            cell_surf, (TILE_SIZE, TILE_SIZE), trim=False, semi_transparent=False
                        )
                        tmp_png = os.path.join(self.cache_dir, f"ts_tile_{idx}_tk.png")
                        pygame.image.save(preview_surf, tmp_png)
                        sub = tk.PhotoImage(file=tmp_png)
                        self.tilesheet_tk_images.append(sub)
                        self.tile_listbox.insert(tk.END, f"Tilesheet ID {idx}")
                        idx += 1
            if idx > 0:
                self.tile_listbox.select_set(0)
                self.selected_tile_id = 0
        except Exception as e:
            messagebox.showwarning("Tilesheet Hinweis", f"Konnte Tilesheet-Vorschau nicht zerschneiden: {e}")
        return extracted_surfaces

    def edit_title_screen(self):
        win = tk.Toplevel(self.root)
        apply_maker_icon(win, self.assets_dir)
        win.title("Title Screen erstellen")
        win.geometry("380x240")

        tk.Label(win, text="Spieltitel / Überschrift:").pack(pady=4)
        title_entry = tk.Entry(win, width=42)
        title_entry.insert(0, self.project["screens"]["title_text"])
        title_entry.pack(pady=4)

        tk.Label(win, text="Spiel von (Author):").pack(pady=4)
        author_entry = tk.Entry(win, width=42)
        author_entry.insert(0, self.project.get("author", "don24crk"))
        author_entry.pack(pady=4)

        def choose_bg():
            p = filedialog.askopenfilename(title="Title-Hintergrundbild wählen", filetypes=IMAGE_FILETYPES)
            if p:
                ext = os.path.splitext(p)[1].lower() or ".png"
                dest = os.path.join(self.assets_dir, f"title_bg_{os.path.splitext(os.path.basename(p))[0]}{ext}")
                shutil.copy(p, dest)
                self.project["screens"]["title_bg"] = dest
                messagebox.showinfo("Hintergrund", "Title-Hintergrund gesetzt!")

        def save_title():
            self.project["screens"]["title_text"] = title_entry.get()
            self.project["title"] = title_entry.get()
            self.project["author"] = author_entry.get()
            self.update_status_label()
            win.destroy()

        tk.Button(win, text="Hintergrundbild wählen", command=choose_bg).pack(pady=5)
        tk.Button(win, text="Speichern", bg="#4CAF50", fg="white", command=save_title).pack(pady=8)

    def edit_gameover_screen(self):
        win = tk.Toplevel(self.root)
        apply_maker_icon(win, self.assets_dir)
        win.title("Gameover Screen erstellen")
        win.geometry("360x200")

        tk.Label(win, text="Game Over Text:").pack(pady=5)
        go_entry = tk.Entry(win, width=40)
        go_entry.insert(0, self.project["screens"]["gameover_text"])
        go_entry.pack(pady=5)

        def choose_bg():
            p = filedialog.askopenfilename(title="GameOver-Hintergrundbild wählen", filetypes=IMAGE_FILETYPES)
            if p:
                ext = os.path.splitext(p)[1].lower() or ".png"
                dest = os.path.join(self.assets_dir, f"gameover_bg_{os.path.splitext(os.path.basename(p))[0]}{ext}")
                shutil.copy(p, dest)
                self.project["screens"]["gameover_bg"] = dest
                messagebox.showinfo("Hintergrund", "GameOver-Hintergrund gesetzt!")

        def save_go():
            self.project["screens"]["gameover_text"] = go_entry.get()
            win.destroy()

        tk.Button(win, text="Hintergrundbild wählen", command=choose_bg).pack(pady=5)
        tk.Button(win, text="Speichern", bg="#4CAF50", fg="white", command=save_go).pack(pady=10)

    def import_music(self):
        path = filedialog.askopenfilename(
            title="Musik importieren (mp3, wav, ogg)",
            filetypes=[("Audio Dateien", "*.mp3 *.wav *.ogg")],
        )
        if path:
            dest = os.path.join(self.assets_dir, "bgm_" + os.path.basename(path))
            shutil.copy(path, dest)
            self.project["audio"]["bgm"] = dest
            self.update_status_label()
            messagebox.showinfo("Musik", "Musik erfolgreich importiert!")

    def import_sound(self):
        path = filedialog.askopenfilename(
            title="Sound importieren (mp3, wav, ogg)",
            filetypes=[("Audio Dateien", "*.mp3 *.wav *.ogg")],
        )
        if path:
            dest = os.path.join(self.assets_dir, "sfx_" + os.path.basename(path))
            shutil.copy(path, dest)
            self.project["audio"]["jump_sfx"] = dest
            self.update_status_label()
            messagebox.showinfo("Sound", "Sound erfolgreich importiert!")

    def _resolve_python_cmd(self) -> list[str]:
        candidates = []
        if os.name == "nt":
            candidates.append(["py", "-3.12"])
            candidates.append(["python"])
        candidates.append([sys.executable])

        seen = set()
        for cmd in candidates:
            key = tuple(cmd)
            if key in seen:
                continue
            seen.add(key)
            try:
                res = subprocess.run(
                    cmd + ["--version"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                if res.returncode == 0:
                    return cmd
            except OSError:
                continue
        return [sys.executable]

    def _ensure_pyinstaller_and_pygame(self, py_cmd: list[str]) -> bool:
        check = subprocess.run(
            py_cmd + ["-m", "PyInstaller", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if check.returncode == 0:
            return True

        messagebox.showinfo(
            "Abhängigkeiten installieren",
            "PyInstaller wurde nicht gefunden. Installiere pip, pyinstaller und pygame...",
        )
        install = subprocess.run(
            py_cmd + ["-m", "pip", "install", "--upgrade", "pip", "pyinstaller", "pygame"],
            check=False,
        )
        if install.returncode != 0:
            messagebox.showerror(
                "Fehler",
                "FEHLER: Installation von PyInstaller/Pygame fehlgeschlagen.",
            )
            return False
        return True

    def _load_external_engine_source(self, filename: str, fallback_code: str) -> str:
        for base in (os.getcwd(), os.path.dirname(os.path.abspath(__file__))):
            cand = os.path.join(base, filename)
            if os.path.isfile(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as f:
                        return f.read()
                except OSError:
                    pass
        return fallback_code

    def _ensure_standard_giana_engine(self) -> str:
        """Stellt don24crks_giana.py als Standard-Engine im Arbeitsverzeichnis bereit."""
        std_engine_path = os.path.join(os.getcwd(), GIANA_ENGINE_FILENAME)
        source_code = self._load_external_engine_source(GIANA_ENGINE_FILENAME, GIANA_ENGINE_TEMPLATE)
        try:
            with open(std_engine_path, "w", encoding="utf-8") as f:
                f.write(source_code)
        except OSError:
            pass
        return std_engine_path

    def prepare_pygame_project(self, build_dir):
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir)
        os.makedirs(build_dir, exist_ok=True)
        pkg_assets_dir = os.path.join(build_dir, GIANA_ASSETS_DIRNAME)
        os.makedirs(pkg_assets_dir, exist_ok=True)

        ensure_demo_level_3(os.getcwd())
        pkg_levels_dir = os.path.join(build_dir, LEVELS_DIRNAME)
        for local_levels_root in (
            os.path.join(os.getcwd(), LEVELS_DIRNAME),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), LEVELS_DIRNAME),
        ):
            if os.path.isdir(local_levels_root):
                os.makedirs(pkg_levels_dir, exist_ok=True)
                for fname in sorted(os.listdir(local_levels_root)):
                    src_l = os.path.join(local_levels_root, fname)
                    dst_l = os.path.join(pkg_levels_dir, fname)
                    if os.path.isfile(src_l) and not os.path.exists(dst_l):
                        try:
                            shutil.copy(src_l, dst_l)
                        except OSError:
                            pass

        for local_assets_root in (
            self.assets_dir,
            os.path.join(os.getcwd(), GIANA_ASSETS_DIRNAME),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), GIANA_ASSETS_DIRNAME),
            os.getcwd(),
            os.path.dirname(os.path.abspath(__file__)),
        ):
            if os.path.isdir(local_assets_root):
                for fname in sorted(os.listdir(local_assets_root)):
                    low = fname.lower()
                    in_assets = os.path.basename(local_assets_root).lower() == GIANA_ASSETS_DIRNAME
                    is_env_sheet = low.endswith(".png") and ("environment" in low or "enviroment" in low)
                    if in_assets or is_env_sheet:
                        src_p = os.path.join(local_assets_root, fname)
                        dst_p = os.path.join(pkg_assets_dir, fname)
                        if os.path.isfile(src_p) and not os.path.exists(dst_p):
                            try:
                                shutil.copy(src_p, dst_p)
                            except OSError:
                                pass

        export_project = copy.deepcopy(self.project)
        export_project["engine"] = GIANA_ENGINE_FILENAME
        export_project["assets_dir"] = GIANA_ASSETS_DIRNAME

        def copy_into_project(orig_path):
            if orig_path and os.path.exists(orig_path):
                fname = os.path.basename(orig_path)
                shutil.copy(orig_path, os.path.join(pkg_assets_dir, fname))
                return f"{GIANA_ASSETS_DIRNAME}/{fname}"
            return None

        export_project["tilesheet"] = copy_into_project(export_project.get("tilesheet"))
        export_project["tilesheets"] = [
            p for p in (copy_into_project(fp) for fp in export_project.get("tilesheets", [])) if p
        ]
        export_project["spritesheet"] = copy_into_project(export_project.get("spritesheet"))
        export_project["spritesheets"] = [
            p for p in (copy_into_project(fp) for fp in export_project.get("spritesheets", [])) if p
        ]
        export_project["player_frames"] = [
            p for p in (copy_into_project(fp) for fp in export_project.get("player_frames", [])) if p
        ]
        export_project["enemy_frames"] = [
            p for p in (copy_into_project(fp) for fp in export_project.get("enemy_frames", [])) if p
        ]
        export_project["tile_variants"] = {
            tk_name: [p for p in (copy_into_project(fp) for fp in (v_list or [])) if p]
            for tk_name, v_list in (export_project.get("tile_variants") or {}).items()
        }
        for k, v in list(export_project.get("sprites", {}).items()):
            export_project["sprites"][k] = copy_into_project(v)
        export_project["screens"]["title_bg"] = copy_into_project(export_project["screens"].get("title_bg"))
        export_project["screens"]["gameover_bg"] = copy_into_project(export_project["screens"].get("gameover_bg"))
        export_project["audio"]["bgm"] = copy_into_project(export_project["audio"].get("bgm"))
        export_project["audio"]["jump_sfx"] = copy_into_project(export_project["audio"].get("jump_sfx"))

        with open(os.path.join(build_dir, "project_data.json"), "w", encoding="utf-8") as f:
            json.dump(export_project, f, indent=4)

        giana_entry_script = os.path.join(build_dir, GIANA_ENGINE_FILENAME)
        with open(giana_entry_script, "w", encoding="utf-8") as f:
            f.write(self._load_external_engine_source(GIANA_ENGINE_FILENAME, GIANA_ENGINE_TEMPLATE))

        return giana_entry_script

    def cleanup_test_build(self):
        if self.test_process and self.test_process.poll() is None:
            return
        for d in (self.test_build_dir, self.cache_dir):
            if os.path.exists(d):
                try:
                    shutil.rmtree(d)
                except Exception:
                    pass

    def on_close(self):
        if self.test_process and self.test_process.poll() is None:
            if not messagebox.askyesno(
                "Testspiel läuft noch",
                "Das Pygame-Testspiel ist noch geöffnet. Maker trotzdem beenden?",
            ):
                return
        self.cleanup_test_build()
        self.root.destroy()

    def test_play(self):
        if self.test_process and self.test_process.poll() is None:
            messagebox.showinfo(
                "SPIEL TESTEN",
                "Das Pygame-Testspiel läuft bereits. Schließe das Spielfenster, um es neu zu starten.",
            )
            return

        if not self.project.get("level_rows"):
            messagebox.showerror("Fehler", "Keine gültigen Leveldaten vorhanden.")
            return

        try:
            py_cmd = self._resolve_python_cmd()
            giana_script = self.prepare_pygame_project(self.test_build_dir)
            self.test_process = subprocess.Popen(
                py_cmd + [giana_script],
                cwd=self.test_build_dir,
            )
            self.root.after(600, self._verify_test_process)
        except Exception as e:
            messagebox.showerror(
                "SPIEL TESTEN - Fehler",
                f"Das Pygame-Projekt konnte nicht gestartet werden:\n{e}",
            )

    def _verify_test_process(self):
        if self.test_process and self.test_process.poll() is not None:
            code = self.test_process.returncode
            if code != 0:
                messagebox.showerror(
                    "SPIEL TESTEN - Abgebrochen",
                    f"Das Pygame-Projekt wurde mit Fehlercode {code} beendet. "
                    f"Prüfe {GIANA_ASSETS_DIRNAME}/ (PNG-Sheets & Audio: mp3, wav, ogg).",
                )

    def compile_game(self):
        out_dir = filedialog.askdirectory(title="Zielordner für kompilierte Pygame-EXE auswählen")
        if not out_dir:
            return

        exe_name = "".join(c if c.isalnum() else "_" for c in self.project["title"]) or "don24crk_Giana"
        target_exe = os.path.join(out_dir, f"{exe_name}.exe")

        if os.path.exists(target_exe):
            try:
                os.remove(target_exe)
            except PermissionError:
                messagebox.showerror(
                    "KOMPILIEREN (EXE) - Datei gesperrt",
                    f"Die Zieldatei ist gerade in Benutzung oder gesperrt:\n{target_exe}\n\n"
                    "Bitte schließe das laufende Programm (ggf. im Task-Manager) und versuche es erneut.",
                )
                return

        py_cmd = self._resolve_python_cmd()
        if not self._ensure_pyinstaller_and_pygame(py_cmd):
            return

        build_dir = os.path.join(os.getcwd(), "_pyinstaller_giana_project")
        work_dir = os.path.join(os.getcwd(), "_pyinstaller_work")
        spec_dir = os.path.join(os.getcwd(), "_pyinstaller_spec")
        os.makedirs(work_dir, exist_ok=True)
        os.makedirs(spec_dir, exist_ok=True)
        giana_script = self.prepare_pygame_project(build_dir)

        sep = ";" if os.name == "nt" else ":"
        add_data_args = []

        proj_json = os.path.join(build_dir, "project_data.json")
        if os.path.exists(proj_json):
            add_data_args.extend(["--add-data", f"{proj_json}{sep}."])

        pkg_assets_dir = os.path.join(build_dir, GIANA_ASSETS_DIRNAME)
        if os.path.isdir(pkg_assets_dir):
            for fname in sorted(os.listdir(pkg_assets_dir)):
                full_asset = os.path.join(pkg_assets_dir, fname)
                if os.path.isfile(full_asset):
                    add_data_args.extend(["--add-data", f"{full_asset}{sep}{GIANA_ASSETS_DIRNAME}"])

        pkg_levels_dir = os.path.join(build_dir, LEVELS_DIRNAME)
        if os.path.isdir(pkg_levels_dir):
            for fname in sorted(os.listdir(pkg_levels_dir)):
                full_lvl = os.path.join(pkg_levels_dir, fname)
                if os.path.isfile(full_lvl):
                    add_data_args.extend(["--add-data", f"{full_lvl}{sep}{LEVELS_DIRNAME}"])

        icon_src = find_maker_icon_path(self.assets_dir)
        icon_args = []
        if icon_src and os.path.isfile(icon_src):
            clean_icon = os.path.abspath(icon_src).strip('"')
            icon_args = ["--icon", clean_icon, "--add-data", f"{clean_icon}{sep}."]

        cmd = py_cmd + [
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onefile",
            "--windowed",
            "--clean",
            *icon_args,
            "--name",
            exe_name,
            "--distpath",
            out_dir,
            "--workpath",
            work_dir,
            "--specpath",
            spec_dir,
            *add_data_args,
            giana_script,
        ]

        try:
            messagebox.showinfo(
                "KOMPILIEREN (EXE)",
                f"Kompiliere {exe_name}.exe mit PyInstaller ({GIANA_ENGINE_FILENAME})...",
            )
            subprocess.run(cmd, cwd=os.getcwd(), check=True)
            messagebox.showinfo(
                "FERTIG!",
                f"Die EXE liegt im Ordner:\n{os.path.join(out_dir, exe_name + '.exe')}",
            )
        except subprocess.CalledProcessError as e:
            messagebox.showerror(
                "KOMPILIEREN (EXE) - Fehler",
                f"FEHLER: Kompilierung ist fehlgeschlagen.\n{e}",
            )
        except FileNotFoundError:
            messagebox.showerror(
                "KOMPILIEREN (EXE) - Fehler",
                "FEHLER: Python oder PyInstaller wurde nicht gefunden.",
            )


if __name__ == "__main__":
    root = tk.Tk()
    app = JumpNRunMaker(root)
    root.mainloop()