"""
don24crks 2D Jump n Run Maker
Coded by don24crk in Python 3.12
Engine-Basis: don24crks_engine.py (coded by don24crk)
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
TILE_SIZE = 40
GRID_W = 80
GRID_H = 14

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


def prepare_tk_compatible_image(src_path, assets_dir, prefix="preview"):
    """Wandelt Grafiken (z. B. WebP oder JPEG) bei Bedarf in ein PNG für tkinter PhotoImage um."""
    ext = os.path.splitext(src_path)[1].lower()
    if ext in (".png", ".gif", ".pgm", ".ppm"):
        return src_path
    os.makedirs(assets_dir, exist_ok=True)
    safe_base = os.path.splitext(os.path.basename(src_path))[0]
    out_png = os.path.join(assets_dir, f"{prefix}_{safe_base}_tk.png")
    surf = pygame.image.load(src_path).convert_alpha()
    pygame.image.save(surf, out_png)
    return out_png


def write_ico_from_image(src_path: str, out_ico_path: str, sizes=(256, 64, 48, 32, 16)) -> str | None:
    """Wandelt ein Bild in eine gültige Windows-.ico-Datei mit PNG-Einträgen um."""
    if not src_path or not os.path.isfile(src_path):
        return None
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_ico_path)), exist_ok=True)
        base = pygame.image.load(src_path).convert_alpha()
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
            target_dir = assets_dir or os.path.join(os.getcwd(), "build_assets")
            created = write_ico_from_image(wpath, os.path.join(target_dir, ICON_FILENAME))
            if created and os.path.isfile(created):
                return created

    return None


def apply_maker_icon(window: tk.Misc, assets_dir: str | None = None) -> tk.PhotoImage | None:
    """Setzt don24crk_maker.ico und ersetzt das Standard-Tk-/Feder-Icon."""
    icon_src = find_maker_icon_path(assets_dir)
    if not icon_src:
        return None
    target_dir = assets_dir or os.path.join(os.getcwd(), "maker_assets")
    photo = None

    if os.name == "nt":
        try:
            window.iconbitmap(default=icon_src)
            if isinstance(window, (tk.Tk, tk.Toplevel)):
                window.iconbitmap(icon_src)
        except Exception:
            pass

    try:
        tk_ready = prepare_tk_compatible_image(
            icon_src,
            target_dir,
            prefix="maker_icon",
        )
        photo = tk.PhotoImage(file=tk_ready)
        window.iconphoto(True, photo)
        setattr(window, "_maker_icon_photo", photo)
    except Exception:
        photo = None

    return photo


# =====================================================================
# PYGAME ENGINE TEMPLATE (Basiert auf don24crks_engine.py)
# =====================================================================
RUNTIME_ENGINE_TEMPLATE = '''#!/usr/bin/env python3
from __future__ import annotations

import array
import json
import math
import os
import random
import sys
from pathlib import Path

import pygame


def resource_path(relative_path: str) -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path
    return Path(__file__).resolve().parent / relative_path


with open(resource_path("project_data.json"), "r", encoding="utf-8") as f:
    PROJECT = json.load(f)

TITLE = PROJECT.get("title", "don24crks jump n run engine")
AUTHOR = f"Spiel von {PROJECT.get('author', 'don24crk')}"

BASE_DIR = resource_path(".")
ASSET_DIR = BASE_DIR / "assets"
LEVEL_DIR = BASE_DIR / "levels"

W, H = 960, 540
TILE = int(PROJECT.get("tile_size", 40))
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

SKY_TOP = (88, 152, 232)
SKY_BOTTOM = (186, 226, 255)
C_DIRT = (122, 82, 52)
C_DIRT_DARK = (96, 62, 38)
C_GRASS = (74, 178, 84)
C_PLANK = (176, 128, 72)
C_COIN = (255, 214, 64)
C_PLAYER = (232, 70, 70)
C_ENEMY = (140, 70, 190)
C_SPIKE = (210, 214, 224)
C_STEEL = (150, 158, 178)
C_WHITE = (255, 255, 255)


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
    def __init__(self) -> None:
        self.ok = False
        self.muted = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.music_channel: pygame.mixer.Channel | None = None
        self.music: pygame.mixer.Sound | None = None
        self.custom_music_path: Path | None = None
        self.custom_music_active = False
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(SAMPLE_RATE, -16, 1, 512)
            self._build()
            self.ok = True
        except pygame.error:
            self.ok = False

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

        sfx_file = PROJECT.get("audio", {}).get("jump_sfx")
        if sfx_file:
            p = resource_path(sfx_file)
            if p.exists():
                try:
                    S["jump"] = pygame.mixer.Sound(str(p))
                except Exception:
                    pass

        bgm_file = PROJECT.get("audio", {}).get("bgm")
        if bgm_file:
            p = resource_path(bgm_file)
            if p.exists():
                try:
                    pygame.mixer.music.load(str(p))
                    self.custom_music_path = p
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


class Assets:
    SIZES = {
        "player": (28, 36),
        "enemy": (32, 30),
        "coin": (18, 18),
        "dirt": (TILE, TILE),
        "grass": (TILE, 12),
        "plank": (TILE, 12),
    }

    def __init__(self) -> None:
        self.img: dict[str, pygame.Surface] = {}
        for name, size in self.SIZES.items():
            candidates = []
            proj_spr = PROJECT.get("sprites", {}).get(name)
            if proj_spr:
                candidates.append(resource_path(proj_spr))
            candidates.append(ASSET_DIR / f"{name}.png")
            for f in candidates:
                if not f.exists():
                    continue
                try:
                    im = pygame.image.load(str(f)).convert_alpha()
                    if im.get_size() != size:
                        im = pygame.transform.scale(im, size)
                    self.img[name] = im
                    break
                except pygame.error:
                    pass

        self.tilesheet: pygame.Surface | None = None
        ts_path = PROJECT.get("tilesheet")
        if ts_path and resource_path(ts_path).exists():
            try:
                self.tilesheet = pygame.image.load(str(resource_path(ts_path))).convert_alpha()
            except pygame.error:
                pass

        self.sheet_frames: list[pygame.Surface] = []
        ss_path = PROJECT.get("spritesheet")
        if ss_path and resource_path(ss_path).exists():
            try:
                sheet = pygame.image.load(str(resource_path(ss_path))).convert_alpha()
                fw = int(PROJECT.get("spritesheet_frame_w", TILE))
                fh = int(PROJECT.get("spritesheet_frame_h", TILE))
                cols = max(1, sheet.get_width() // fw)
                rows = max(1, sheet.get_height() // fh)
                for r in range(rows):
                    for c in range(cols):
                        rect = pygame.Rect(c * fw, r * fh, fw, fh)
                        if rect.right <= sheet.get_width() and rect.bottom <= sheet.get_height():
                            self.sheet_frames.append(
                                pygame.transform.scale(sheet.subsurface(rect).copy(), self.SIZES["player"])
                            )
            except pygame.error:
                pass

    def get(self, name: str) -> pygame.Surface | None:
        return self.img.get(name)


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
                if tm.at(tx, ty) == "#":
                    self.x = tx * TILE - self.w
                    self.vx = 0.0
                    self.hit_wall = 1
                    break
        elif self.vx < 0:
            tx = int(self.x // TILE)
            for ty in range(y0, y1 + 1):
                if tm.at(tx, ty) == "#":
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
                if t == "#" or (t == "=" and prev_bottom <= ty * TILE + 0.5):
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
                if tm.at(tx, ty) == "#":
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
            if foot not in "#=" or mid in "#^":
                self.dir = -self.dir


def collect_levels() -> list[tuple[str, list[str]]]:
    levels: list[tuple[str, list[str]]] = []
    if PROJECT.get("ascii_levels"):
        for item in PROJECT["ascii_levels"]:
            levels.append((item.get("name", "Level"), item.get("rows", [])))
    if not levels and PROJECT.get("level_rows"):
        levels.append((PROJECT.get("level_name") or PROJECT.get("title", "Level"), PROJECT["level_rows"]))
    if LEVEL_DIR.is_dir():
        for f in sorted(LEVEL_DIR.glob("*.txt")):
            try:
                text = f.read_text(encoding="utf-8")
                rows = [line.rstrip("\\n") for line in text.splitlines() if line.strip() != ""]
                if rows:
                    levels.append((f.stem, rows))
            except OSError:
                pass
    if not levels:
        levels.append(("Level 1", ["#" * 30, "  P           o     E    G  ", "#" * 30]))
    return levels


class Game:
    def __init__(self, levels: list[tuple[str, list[str]]]):
        pygame.mixer.pre_init(SAMPLE_RATE, -16, 1, 512)
        pygame.init()
        flags = pygame.SCALED | pygame.RESIZABLE
        self.screen = pygame.display.set_mode((W, H), flags)
        pygame.display.set_caption(f"{TITLE} - {AUTHOR}")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 30)
        self.font_big = pygame.font.Font(None, 72)
        self.font_small = pygame.font.Font(None, 24)
        self.levels = levels
        self.assets = Assets()
        self.sfx = Sfx()
        self.sky = self._make_sky()
        self.title_bg = self._load_screen_bg(PROJECT.get("screens", {}).get("title_bg"))
        self.gameover_bg = self._load_screen_bg(PROJECT.get("screens", {}).get("gameover_bg"))
        self.state = "menu"
        self.jump_pressed = False
        self.t = 0.0
        self.level_index = 0
        self.lives = START_LIVES
        self.level_start_lives = START_LIVES
        self.run_coins = 0
        self.load(0, full=True)

    def _load_screen_bg(self, path_str: str | None) -> pygame.Surface | None:
        if not path_str:
            return None
        p = resource_path(path_str)
        if p.exists():
            try:
                img = pygame.image.load(str(p)).convert()
                return pygame.transform.scale(img, (W, H))
            except pygame.error:
                return None
        return None

    def _make_sky(self) -> pygame.Surface:
        s = pygame.Surface((W, H))
        for y in range(H):
            k = y / H
            col = tuple(int(lerp(a, b, k)) for a, b in zip(SKY_TOP, SKY_BOTTOM))
            pygame.draw.line(s, col, (0, y), (W, y))
        return s

    def set_state(self, state: str) -> None:
        self.state = state
        self.sfx.music_state(state == "play")

    def load(self, index: int, full: bool = False) -> None:
        self.level_index = index % len(self.levels)
        self.level_name, rows = self.levels[self.level_index]
        if full:
            self.lives = START_LIVES
            self.run_coins = 0
        self.level_start_lives = self.lives
        self.tm = Tilemap(list(rows))
        sx, sy = self.tm.spawn
        self.player = Player(sx, sy)
        self.enemies = [Enemy(x, y) for x, y in self.tm.enemies]
        self.platforms = [MovingPlatform(x, y, k) for x, y, k in self.tm.platforms]
        self.coins = [pygame.Rect(x * TILE + 10, y * TILE + 10, 20, 20) for x, y in self.tm.coins]
        self.total_coins = len(self.coins)
        self.collected = 0
        self.time = 0.0
        self.particles: list[list] = []
        self.shake = 0.0
        if self.tm.goal:
            gx, gy = self.tm.goal
            self.goal_rect = pygame.Rect(gx * TILE, gy * TILE - TILE, TILE, TILE * 2)
        else:
            self.goal_rect = pygame.Rect(-100, -100, 1, 1)
        self.cam_x, self.cam_y = self._cam_target(self.player)

    def restart_level(self) -> None:
        self.lives = self.level_start_lives
        self.load(self.level_index)

    def _cam_target(self, p: Player) -> tuple[float, float]:
        tx = p.x + p.w / 2 - W / 2
        ty = p.y + p.h / 2 - H / 2
        tx = max(0, min(tx, max(0, self.tm.pixel_w - W)))
        ty = max(0, min(ty, max(0, self.tm.pixel_h - H)))
        return tx, ty

    def burst(self, x: float, y: float, color, n: int = 10, speed: float = 220.0) -> None:
        for _ in range(n):
            a = random.uniform(0, math.tau)
            sp = random.uniform(0.3, 1.0) * speed
            self.particles.append([x, y, math.cos(a) * sp, math.sin(a) * sp,
                                   random.uniform(0.25, 0.6), color])

    def start_or_next(self) -> None:
        if self.state in ("menu", "gameover"):
            self.load(0, full=True)
        elif self.state == "win":
            if self.level_index + 1 < len(self.levels):
                self.load(self.level_index + 1)
            else:
                self.load(0, full=True)
        self.set_state("play")

    def handle_events(self) -> None:
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                self.quit()
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_F11:
                    pygame.display.toggle_fullscreen()
                elif e.key == pygame.K_m:
                    self.sfx.toggle_mute()
                    self.sfx.music_state(self.state == "play")
                elif e.key == pygame.K_ESCAPE:
                    if self.state == "play":
                        self.set_state("paused")
                    elif self.state == "paused":
                        self.set_state("play")
                    else:
                        self.quit()
                elif e.key in (pygame.K_SPACE, pygame.K_UP, pygame.K_w, pygame.K_z):
                    if self.state == "play":
                        self.jump_pressed = True
                    elif self.state in ("menu", "gameover", "win"):
                        self.start_or_next()
                elif e.key == pygame.K_RETURN and self.state in ("menu", "gameover", "win"):
                    self.start_or_next()
                elif e.key == pygame.K_r and self.state in ("play", "paused"):
                    self.restart_level()
                    self.set_state("play")

    @staticmethod
    def quit() -> None:
        pygame.quit()
        sys.exit(0)

    def kill_player(self) -> None:
        p = self.player
        self.burst(p.x + p.w / 2, p.y + p.h / 2, C_PLAYER, 24, 380)
        self.shake = 0.35
        self.lives -= 1
        if self.lives <= 0:
            self.sfx.play("gameover")
            self.set_state("gameover")
            return
        self.sfx.play("hurt")
        sx, sy = self.tm.spawn
        p.respawn(sx, sy)

    def update(self, dt: float) -> None:
        self.t += dt
        self._update_particles(dt)
        self.shake = max(0.0, self.shake - dt)
        if self.state != "play":
            self.jump_pressed = False
            return

        self.time += dt
        for pl in self.platforms:
            pl.update(dt)

        keys = pygame.key.get_pressed()
        left = keys[pygame.K_LEFT] or keys[pygame.K_a]
        right = keys[pygame.K_RIGHT] or keys[pygame.K_d]
        held = keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w] or keys[pygame.K_z]
        p = self.player
        p.update(self.tm, dt, int(right) - int(left), self.jump_pressed, held, self.platforms)
        self.jump_pressed = False

        pc = (p.x + p.w / 2, p.y + p.h)
        if p.jumped:
            self.sfx.play("jump")
            self.burst(*pc, (230, 230, 230), 6, 120)
        if p.landed:
            self.sfx.play("land")
            self.burst(*pc, (230, 230, 230), 8, 160)

        pr = p.rect
        for e in self.enemies:
            if not e.alive:
                continue
            e.update(self.tm, dt)
            if pr.colliderect(e.rect):
                if p.vy > 0 and (p.y + p.h) - e.y < 20:
                    e.alive = False
                    p.vy = -JUMP_SPEED * 0.7
                    self.sfx.play("stomp")
                    self.burst(e.x + e.w / 2, e.y + e.h / 2, C_ENEMY, 16, 300)
                elif p.invuln <= 0:
                    self.kill_player()
                    return
        self.enemies = [e for e in self.enemies if e.alive]

        for tx in range(int(p.x // TILE), int((p.x + p.w) // TILE) + 1):
            for ty in range(int(p.y // TILE), int((p.y + p.h) // TILE) + 1):
                if self.tm.at(tx, ty) == "^":
                    spike = pygame.Rect(tx * TILE + 8, ty * TILE + TILE // 2, TILE - 16, TILE // 2)
                    if pr.colliderect(spike) and p.invuln <= 0:
                        self.kill_player()
                        return

        if p.y > self.tm.pixel_h + 200:
            self.kill_player()
            return

        for c in self.coins[:]:
            if pr.colliderect(c):
                self.coins.remove(c)
                self.collected += 1
                self.sfx.play("coin")
                self.burst(c.centerx, c.centery, C_COIN, 10, 200)

        if self.tm.goal and pr.colliderect(self.goal_rect):
            self.run_coins += self.collected
            self.sfx.play("win")
            self.set_state("win")
            self.burst(self.goal_rect.centerx, self.goal_rect.centery, C_COIN, 40, 400)

        tx, ty = self._cam_target(p)
        k = min(1.0, 8.0 * dt)
        self.cam_x = lerp(self.cam_x, tx, k)
        self.cam_y = lerp(self.cam_y, ty, k)

    def _update_particles(self, dt: float) -> None:
        for pt in self.particles:
            pt[3] += 900 * dt
            pt[0] += pt[2] * dt
            pt[1] += pt[3] * dt
            pt[4] -= dt
        self.particles = [p for p in self.particles if p[4] > 0]

    def text(self, s: str, font, pos, color=C_WHITE, center=False) -> None:
        shadow = font.render(s, True, (20, 24, 40))
        img = font.render(s, True, color)
        r = img.get_rect()
        if center:
            r.center = pos
        else:
            r.topleft = pos
        self.screen.blit(shadow, r.move(2, 2))
        self.screen.blit(img, r)

    def draw_background(self) -> None:
        if self.state == "menu" and self.title_bg:
            self.screen.blit(self.title_bg, (0, 0))
            return
        if self.state == "gameover" and self.gameover_bg:
            self.screen.blit(self.gameover_bg, (0, 0))
            return
        self.screen.blit(self.sky, (0, 0))
        layers = [
            (0.15, 330, 70, 0.006, (112, 160, 214)),
            (0.30, 380, 55, 0.010, (84, 140, 190)),
            (0.50, 430, 40, 0.015, (60, 120, 150)),
        ]
        for factor, base, amp, freq, col in layers:
            off = self.cam_x * factor
            pts = [(0, H)]
            for x in range(0, W + 21, 20):
                wx = x + off
                y = base + math.sin(wx * freq) * amp + math.sin(wx * freq * 2.7) * amp * 0.3
                pts.append((x, y - self.cam_y * factor * 0.3))
            pts.append((W, H))
            pygame.draw.polygon(self.screen, col, pts)

    def draw_tiles(self, ox: int, oy: int) -> None:
        tm = self.tm
        dirt, grass, plank = self.assets.get("dirt"), self.assets.get("grass"), self.assets.get("plank")
        tx0 = max(0, ox // TILE)
        tx1 = min(tm.w, (ox + W) // TILE + 2)
        ty0 = max(0, oy // TILE)
        ty1 = min(tm.h, (oy + H) // TILE + 2)
        for ty in range(ty0, ty1):
            for tx in range(tx0, tx1):
                ch = tm.rows[ty][tx]
                if ch == " ":
                    continue
                r = pygame.Rect(tx * TILE - ox, ty * TILE - oy, TILE, TILE)
                if ch == "#":
                    if dirt:
                        self.screen.blit(dirt, r)
                    else:
                        pygame.draw.rect(self.screen, C_DIRT, r)
                        pygame.draw.rect(self.screen, C_DIRT_DARK, r, 2)
                    if tm.at(tx, ty - 1) != "#":
                        if grass:
                            self.screen.blit(grass, r.topleft)
                        else:
                            pygame.draw.rect(self.screen, C_GRASS, (r.x, r.y, TILE, 9))
                            pygame.draw.rect(self.screen, (52, 140, 66), (r.x, r.y + 9, TILE, 3))
                elif ch == "=":
                    if plank:
                        self.screen.blit(plank, r.topleft)
                    else:
                        pygame.draw.rect(self.screen, C_PLANK, (r.x, r.y, TILE, 12), border_radius=3)
                        pygame.draw.rect(self.screen, (120, 84, 44), (r.x, r.y, TILE, 12), 2, border_radius=3)
                elif ch == "^":
                    for i in range(2):
                        bx = r.x + i * (TILE // 2)
                        tri = [(bx, r.bottom), (bx + TILE // 4, r.y + TILE // 2), (bx + TILE // 2, r.bottom)]
                        pygame.draw.polygon(self.screen, C_SPIKE, tri)
                        pygame.draw.polygon(self.screen, (140, 146, 160), tri, 2)

    def draw_platform(self, pl: MovingPlatform, ox: int, oy: int) -> None:
        r = pl.rect.move(-ox, -oy)
        pygame.draw.rect(self.screen, C_STEEL, r, border_radius=4)
        pygame.draw.rect(self.screen, (90, 98, 120), r, 2, border_radius=4)
        for x in range(r.x + 10, r.right - 6, 16):
            pygame.draw.line(self.screen, (110, 118, 140), (x, r.y + 3), (x - 6, r.bottom - 3), 3)

    def draw_world(self) -> None:
        shake_x = shake_y = 0
        if self.shake > 0:
            shake_x = random.randint(-5, 5)
            shake_y = random.randint(-5, 5)
        ox = round(self.cam_x) + shake_x
        oy = round(self.cam_y) + shake_y

        self.draw_tiles(ox, oy)
        for pl in self.platforms:
            self.draw_platform(pl, ox, oy)

        if self.tm.goal:
            gx, gy = self.tm.goal
            px = gx * TILE + TILE // 2 - ox
            base = (gy + 1) * TILE - oy
            pygame.draw.rect(self.screen, (230, 230, 240), (px - 2, base - TILE * 2, 4, TILE * 2))
            wave = math.sin(self.t * 5) * 4
            pygame.draw.polygon(self.screen, (240, 200, 40), [
                (px + 2, base - TILE * 2), (px + 34, base - TILE * 2 + 12 + wave), (px + 2, base - TILE * 2 + 24)])

        coin_img = self.assets.get("coin")
        for c in self.coins:
            bob = math.sin(self.t * 4 + c.x * 0.1) * 3
            squash = abs(math.cos(self.t * 3 + c.x * 0.05))
            w = max(4, int(18 * squash))
            if coin_img:
                img = pygame.transform.scale(coin_img, (w, 18))
                self.screen.blit(img, img.get_rect(center=(c.centerx - ox, c.centery - oy + bob)))
            else:
                rect = pygame.Rect(0, 0, w, 18)
                rect.center = (c.centerx - ox, c.centery - oy + bob)
                pygame.draw.ellipse(self.screen, C_COIN, rect)
                pygame.draw.ellipse(self.screen, (200, 150, 20), rect, 2)

        enemy_img = self.assets.get("enemy")
        for e in self.enemies:
            r = e.rect.move(-ox, -oy)
            if enemy_img:
                img = enemy_img if e.dir > 0 else pygame.transform.flip(enemy_img, True, False)
                bob = 1 if int(self.t * 8) % 2 else 0
                self.screen.blit(img, (r.x, r.y + bob))
                continue
            pygame.draw.rect(self.screen, C_ENEMY, r, border_radius=8)
            pygame.draw.rect(self.screen, (90, 40, 130), r, 2, border_radius=8)
            eye_dx = 4 * e.dir
            for ex in (r.centerx - 7, r.centerx + 7):
                pygame.draw.circle(self.screen, C_WHITE, (ex, r.y + 11), 5)
                pygame.draw.circle(self.screen, (20, 20, 30), (ex + eye_dx // 2, r.y + 12), 2)
            step = int(self.t * 8) % 2
            pygame.draw.rect(self.screen, (90, 40, 130), (r.x + 3 + step * 2, r.bottom - 4, 10, 4))
            pygame.draw.rect(self.screen, (90, 40, 130), (r.right - 13 - step * 2, r.bottom - 4, 10, 4))

        p = self.player
        blink = p.invuln > 0 and int(p.invuln * 14) % 2 == 0
        if not blink and self.state != "gameover":
            r = p.rect.move(-ox, -oy)
            player_img = self.assets.get("player")
            if self.assets.sheet_frames and abs(p.vx) > 10:
                player_img = self.assets.sheet_frames[int(self.t * 10) % len(self.assets.sheet_frames)]
            stretch = 0
            if not p.on_ground:
                stretch = max(-4, min(6, int(-p.vy / 200)))
            body = pygame.Rect(r.x - stretch // 2, r.y - stretch, r.w + stretch, r.h + stretch)
            if player_img:
                img = player_img if p.facing > 0 else pygame.transform.flip(player_img, True, False)
                if stretch:
                    img = pygame.transform.scale(img, body.size)
                self.screen.blit(img, body.topleft)
            else:
                pygame.draw.rect(self.screen, C_PLAYER, body, border_radius=9)
                pygame.draw.rect(self.screen, (150, 36, 36), body, 2, border_radius=9)
                ex = body.centerx + 6 * p.facing
                pygame.draw.circle(self.screen, C_WHITE, (ex, body.y + 12), 6)
                pygame.draw.circle(self.screen, (20, 20, 30), (ex + 2 * p.facing, body.y + 12), 3)

        for x, y, _, _, life, col in self.particles:
            s = max(2, int(life * 9))
            pygame.draw.rect(self.screen, col, (x - ox - s // 2, y - oy - s // 2, s, s))

    def draw_hud(self) -> None:
        bar = pygame.Surface((W, 40), pygame.SRCALPHA)
        bar.fill((10, 14, 30, 130))
        self.screen.blit(bar, (0, 0))
        self.text(f"Leben: {self.lives}", self.font, (16, 10))
        self.text(f"Muenzen: {self.collected}/{self.total_coins}", self.font, (150, 10), C_COIN)
        self.text(f"Zeit: {self.time:6.1f}s", self.font, (320, 10))
        self.text(f"{self.level_name} ({self.level_index + 1}/{len(self.levels)})", self.font, (480, 10),
                  (200, 230, 255))
        tag = AUTHOR + ("  [stumm]" if self.sfx.muted else "")
        self.text(tag, self.font_small, (W - 250, H - 28), (200, 210, 235))

    def overlay(self, title: str, lines: list[str]) -> None:
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((8, 10, 24, 170))
        self.screen.blit(dim, (0, 0))
        self.text(title, self.font_big, (W // 2, H // 2 - 95), C_WHITE, center=True)
        for i, line in enumerate(lines):
            self.text(line, self.font, (W // 2, H // 2 - 15 + i * 32), (210, 220, 245), center=True)

    def draw(self) -> None:
        self.draw_background()
        self.draw_world()
        if self.state in ("play", "paused"):
            self.draw_hud()
        if self.state == "menu":
            title_txt = PROJECT.get("screens", {}).get("title_text") or TITLE.upper()
            self.overlay(title_txt, [
                AUTHOR,
                f"{len(self.levels)} Level",
                "ENTER / LEERTASTE - Start",
                "Pfeile / A D laufen | Leertaste springen | M Ton | ESC Pause",
            ])
        elif self.state == "paused":
            self.overlay("PAUSE", ["ESC - weiter", "R - Level neu", "M - Ton an/aus"])
        elif self.state == "gameover":
            go_txt = PROJECT.get("screens", {}).get("gameover_text") or "GAME OVER"
            self.overlay(go_txt, [
                AUTHOR,
                f"Muenzen gesamt: {self.run_coins + self.collected}",
                "ENTER - von vorn",
            ])
        elif self.state == "win":
            last = self.level_index + 1 >= len(self.levels)
            self.overlay("ALLE LEVEL GESCHAFFT!" if last else "LEVEL GESCHAFFT!", [
                f"Zeit: {self.time:.1f}s   Muenzen: {self.collected}/{self.total_coins}",
                f"Muenzen gesamt: {self.run_coins}",
                "ENTER - von vorn" if last else "ENTER - naechstes Level",
            ])

    def run(self) -> None:
        acc = 0.0
        while True:
            frame = self.clock.tick(FPS) / 1000.0
            acc += min(frame, 0.25)
            self.handle_events()
            while acc >= DT:
                self.update(DT)
                acc -= DT
            self.draw()
            pygame.display.flip()


def main() -> None:
    levels = collect_levels()
    Game(levels).run()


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
            ext = os.path.splitext(path)[1].lower() or ".png"
            base = os.path.splitext(self.save_path)[0]
            target = base + ext
            if os.path.abspath(path) != os.path.abspath(target):
                shutil.copy(path, target)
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
        scaled = pygame.transform.scale(surf, (TILE_SIZE, TILE_SIZE))
        pygame.image.save(scaled, self.save_path)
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
        self.title_var = tk.StringVar(value="don24crks jump n run engine")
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
        title = self.title_var.get().strip() or "don24crks jump n run engine"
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
        ("o", "Münze"),
        ("P", "Spieler-Start"),
        ("E", "Gegner"),
        ("G", "Ziel-Flagge"),
        ("M", "Horiz. Plattform"),
        ("V", "Vert. Plattform"),
    ]

    def __init__(self, root):
        self.root = root
        self.project_file = None
        self.assets_dir = os.path.join(os.getcwd(), "maker_assets")
        os.makedirs(self.assets_dir, exist_ok=True)

        apply_maker_icon(self.root, self.assets_dir)
        self.root.title(APP_TITLE)
        self.root.geometry("1280x800")

        self.test_process = None
        self.test_build_dir = os.path.join(os.getcwd(), "_temp_pygame_test_build")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.undo_stack = []
        self.redo_stack = []

        self.current_tool = tk.StringVar(value="SYM_#")
        self.selected_symbol = "#"
        self.selected_tile_id = 0
        self.tilesheet_tk_images = []
        self.spritesheet_tk_images = []

        self.init_new_project_data(title="don24crks jump n run engine", author="don24crk")
        self.build_menu()
        self.build_ui()
        self.bind_shortcuts()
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

    def init_new_project_data(self, title="don24crks jump n run engine", author="don24crk"):
        rows = self._default_rows()
        self.project = {
            "title": title,
            "author": author,
            "tile_size": TILE_SIZE,
            "level_name": "Level 1",
            "level_rows": rows,
            "tilesheet": None,
            "spritesheet": None,
            "spritesheet_frame_w": TILE_SIZE,
            "spritesheet_frame_h": TILE_SIZE,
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

        left_panel = tk.Frame(main_pane, width=290, bg="#f4f4f4", padx=8, pady=8)
        main_pane.add(left_panel)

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
        tk.Label(left_panel, text="Spritesheet Frames", font=("Arial", 10, "bold"), bg="#f4f4f4").pack(anchor="w")
        self.spritesheet_listbox = tk.Listbox(left_panel, height=4)
        self.spritesheet_listbox.pack(fill=tk.X, pady=2)
        self.spritesheet_listbox.insert(tk.END, "Kein Spritesheet geladen")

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

    def on_tile_select(self, event):
        sel = self.tile_listbox.curselection()
        if sel:
            self.selected_tile_id = sel[0]
            self.current_tool.set("TILE")

    def update_status_label(self):
        p_spr = os.path.basename(self.project["sprites"]["player"]) if self.project["sprites"]["player"] else "Engine-Sprite"
        e_spr = os.path.basename(self.project["sprites"]["enemy"]) if self.project["sprites"]["enemy"] else "Engine-Sprite"
        ss = os.path.basename(self.project["spritesheet"]) if self.project.get("spritesheet") else "Keines"
        ts = os.path.basename(self.project["tilesheet"]) if self.project["tilesheet"] else "Engine-Tiles"
        bgm = os.path.basename(self.project["audio"]["bgm"]) if self.project["audio"]["bgm"] else "Engine-Chiptune"
        sfx = os.path.basename(self.project["audio"]["jump_sfx"]) if self.project["audio"]["jump_sfx"] else "Engine-SFX"

        info = (
            f"Titel: {self.project['title']}\n"
            f"Spiel von: {self.project.get('author', 'don24crk')}\n"
            f"Player Sprite: {p_spr}\n"
            f"Gegner Sprite: {e_spr}\n"
            f"Spritesheet: {ss}\n"
            f"Tilesheet: {ts}\n"
            f"Musik: {bgm}\n"
            f"Jump Sound: {sfx}"
        )
        self.status_label.config(text=info)

    def push_undo_state(self):
        self.undo_stack.append(copy.deepcopy(self.project["level_rows"]))
        if len(self.undo_stack) > 50:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(copy.deepcopy(self.project["level_rows"]))
        self.project["level_rows"] = self.undo_stack.pop()
        self.redraw_level()

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(copy.deepcopy(self.project["level_rows"]))
        self.project["level_rows"] = self.redo_stack.pop()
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
            self._set_cell(gx, gy, " ")
            self.redraw_level()

    def apply_tool_at(self, raw_x, raw_y):
        gx = int(self.level_canvas.canvasx(raw_x)) // TILE_SIZE
        gy = int(self.level_canvas.canvasy(raw_y)) // TILE_SIZE
        if gx < 0 or gy < 0:
            return
        tool = self.current_tool.get()
        if tool == "ERASE":
            self._set_cell(gx, gy, " ")
        elif tool == "TILE":
            self._set_cell(gx, gy, "#")
        elif tool.startswith("SYM_"):
            self._set_cell(gx, gy, tool.split("_", 1)[1])
        self.redraw_level()

    def redraw_level(self):
        self.level_canvas.delete("all")
        rows = self.project["level_rows"]
        h = max(GRID_H, len(rows))
        w = max(GRID_W, max((len(r) for r in rows), default=GRID_W))
        self.level_canvas.config(scrollregion=(0, 0, w * TILE_SIZE, h * TILE_SIZE))

        for y in range(h):
            row = rows[y] if y < len(rows) else ""
            for x in range(w):
                ch = row[x] if x < len(row) else " "
                x1, y1 = x * TILE_SIZE, y * TILE_SIZE
                x2, y2 = x1 + TILE_SIZE, y1 + TILE_SIZE

                if ch == "#":
                    if self.tilesheet_tk_images and self.selected_tile_id < len(self.tilesheet_tk_images):
                        self.level_canvas.create_image(x1, y1, anchor="nw", image=self.tilesheet_tk_images[self.selected_tile_id])
                    else:
                        self.level_canvas.create_rectangle(x1, y1, x2, y2, fill="#7a5234", outline="#4a321f")
                elif ch == "=":
                    self.level_canvas.create_rectangle(x1, y1, x2, y1 + 14, fill="#b08048", outline="#5c4224")
                elif ch == "^":
                    self.level_canvas.create_polygon(x1 + 4, y2, x1 + TILE_SIZE // 2, y1 + 12, x2 - 4, y2, fill="#d2d6e0", outline="#555")
                elif ch == "o":
                    self.level_canvas.create_oval(x1 + 10, y1 + 10, x2 - 10, y2 - 10, fill="#ffd640", outline="#b8860b")
                elif ch == "P":
                    self.level_canvas.create_rectangle(x1 + 4, y1 + 2, x2 - 4, y2, fill="#e84646", outline="#222")
                    self.level_canvas.create_text(x1 + TILE_SIZE // 2, y1 + TILE_SIZE // 2, text="P", fill="white", font=("Arial", 11, "bold"))
                elif ch == "E":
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

    def new_project(self):
        if messagebox.askyesno("Neues Spiel", "Ungespeicherte Änderungen gehen verloren. Fortfahren?"):
            NewProjectDialog(self.root, self._create_new_project_with_meta)

    def _create_new_project_with_meta(self, title, author):
        self.project_file = None
        self.init_new_project_data(title=title, author=author)
        self.tilesheet_tk_images.clear()
        self.spritesheet_tk_images.clear()
        self.populate_default_tiles()
        self.spritesheet_listbox.delete(0, tk.END)
        self.spritesheet_listbox.insert(tk.END, "Kein Spritesheet geladen")
        self.update_status_label()
        self.redraw_level()

    def import_ascii_level(self):
        path = filedialog.askopenfilename(title="ASCII-Level (.txt) laden", filetypes=[("Textdateien", "*.txt"), ("Alle Dateien", "*.*")])
        if not path:
            return
        with open(path, "r", encoding="utf-8") as f:
            rows = [line.rstrip("\n") for line in f.read().splitlines() if line.strip() != ""]
        if rows:
            self.push_undo_state()
            self.project["level_rows"] = rows
            self.project["level_name"] = os.path.splitext(os.path.basename(path))[0]
            self.redraw_level()

    def export_ascii_level(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Textdateien", "*.txt")])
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
            self.project.setdefault("level_rows", self._default_rows())
            self.project.setdefault("sprites", {})
            self.project_file = path
            self.undo_stack.clear()
            self.redo_stack.clear()
            if self.project.get("tilesheet") and os.path.exists(self.project["tilesheet"]):
                self.slice_tilesheet(self.project["tilesheet"])
            if self.project.get("spritesheet") and os.path.exists(self.project["spritesheet"]):
                self.slice_spritesheet(
                    self.project["spritesheet"],
                    self.project.get("spritesheet_frame_w", TILE_SIZE),
                    self.project.get("spritesheet_frame_h", TILE_SIZE),
                )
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
        path = filedialog.askopenfilename(title="Player Sprite laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        ext = os.path.splitext(path)[1].lower() or ".png"
        dest = os.path.join(self.assets_dir, f"player_sprite_{os.path.splitext(os.path.basename(path))[0]}{ext}")
        if os.path.abspath(path) != os.path.abspath(dest):
            shutil.copy(path, dest)
        self.on_player_saved(dest)
        messagebox.showinfo("Player Sprite", "Player Sprite erfolgreich geladen!")

    def on_player_saved(self, path):
        self.project["sprites"]["player"] = path
        self.update_status_label()

    def open_enemy_editor(self):
        save_path = os.path.join(self.assets_dir, "enemy_sprite.png")
        SpriteEditorWindow(self.root, "Gegner Sprite erstellen", save_path, self.on_enemy_saved)

    def load_enemy_sprite(self):
        path = filedialog.askopenfilename(title="Gegner Sprite laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        ext = os.path.splitext(path)[1].lower() or ".png"
        dest = os.path.join(self.assets_dir, f"enemy_sprite_{os.path.splitext(os.path.basename(path))[0]}{ext}")
        if os.path.abspath(path) != os.path.abspath(dest):
            shutil.copy(path, dest)
        self.on_enemy_saved(dest)
        messagebox.showinfo("Gegner Sprite", "Gegner Sprite erfolgreich geladen!")

    def on_enemy_saved(self, path):
        self.project["sprites"]["enemy"] = path
        self.update_status_label()

    def load_spritesheet(self):
        path = filedialog.askopenfilename(title="Spritesheet laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        ext = os.path.splitext(path)[1].lower() or ".png"
        dest = os.path.join(self.assets_dir, f"spritesheet_{os.path.splitext(os.path.basename(path))[0]}{ext}")
        if os.path.abspath(path) != os.path.abspath(dest):
            shutil.copy(path, dest)
        self.project["spritesheet"] = dest
        self.project["spritesheet_frame_w"] = TILE_SIZE
        self.project["spritesheet_frame_h"] = TILE_SIZE
        self.slice_spritesheet(dest, TILE_SIZE, TILE_SIZE)
        self.update_status_label()
        messagebox.showinfo("Spritesheet", "Spritesheet erfolgreich geladen und in Frames zerlegt!")

    def slice_spritesheet(self, path, frame_w=TILE_SIZE, frame_h=TILE_SIZE):
        self.spritesheet_tk_images.clear()
        self.spritesheet_listbox.delete(0, tk.END)
        try:
            tk_ready_path = prepare_tk_compatible_image(path, self.assets_dir, prefix="ss")
            full_img = tk.PhotoImage(file=tk_ready_path)
            cols = max(1, full_img.width() // frame_w)
            rows = max(1, full_img.height() // frame_h)
            idx = 0
            for r in range(rows):
                for c in range(cols):
                    sub = tk.PhotoImage()
                    sub.tk.call(
                        sub, "copy", full_img,
                        "-from", c * frame_w, r * frame_h, (c + 1) * frame_w, (r + 1) * frame_h,
                        "-to", 0, 0,
                    )
                    self.spritesheet_tk_images.append(sub)
                    self.spritesheet_listbox.insert(tk.END, f"Frame {idx} ({c},{r})")
                    idx += 1
            if idx > 0:
                self.spritesheet_listbox.select_set(0)
        except Exception as e:
            messagebox.showwarning("Spritesheet Hinweis", f"Konnte Spritesheet nicht zerlegen: {e}")

    def _export_selected_frame(self, target_filename):
        sel = self.spritesheet_listbox.curselection()
        if not sel or not self.project.get("spritesheet"):
            messagebox.showwarning("Keine Auswahl", "Bitte zuerst ein Spritesheet laden und einen Frame auswählen.")
            return None
        idx = sel[0]
        sheet_surf = pygame.image.load(self.project["spritesheet"]).convert_alpha()
        fw = self.project.get("spritesheet_frame_w", TILE_SIZE)
        fh = self.project.get("spritesheet_frame_h", TILE_SIZE)
        cols = max(1, sheet_surf.get_width() // fw)
        cx = (idx % cols) * fw
        cy = (idx // cols) * fh
        rect = pygame.Rect(cx, cy, fw, fh)
        if rect.right > sheet_surf.get_width() or rect.bottom > sheet_surf.get_height():
            return None
        frame_surf = pygame.transform.scale(sheet_surf.subsurface(rect).copy(), (TILE_SIZE, TILE_SIZE))
        out_path = os.path.join(self.assets_dir, target_filename)
        pygame.image.save(frame_surf, out_path)
        return out_path

    def assign_frame_to_player(self):
        out_path = self._export_selected_frame("player_from_sheet.png")
        if out_path:
            self.on_player_saved(out_path)
            messagebox.showinfo("Player Sprite", "Ausgewählter Frame als Player Sprite gesetzt!")

    def assign_frame_to_enemy(self):
        out_path = self._export_selected_frame("enemy_from_sheet.png")
        if out_path:
            self.on_enemy_saved(out_path)
            messagebox.showinfo("Gegner Sprite", "Ausgewählter Frame als Gegner Sprite gesetzt!")

    def load_tilesheet(self):
        path = filedialog.askopenfilename(title="Tilesheet laden", filetypes=IMAGE_FILETYPES)
        if not path:
            return
        ext = os.path.splitext(path)[1].lower() or ".png"
        dest = os.path.join(self.assets_dir, f"tilesheet_{os.path.splitext(os.path.basename(path))[0]}{ext}")
        if os.path.abspath(path) != os.path.abspath(dest):
            shutil.copy(path, dest)
        self.project["tilesheet"] = dest
        self.slice_tilesheet(dest)
        self.update_status_label()
        self.redraw_level()

    def slice_tilesheet(self, path):
        self.tilesheet_tk_images.clear()
        self.tile_listbox.delete(0, tk.END)
        try:
            tk_ready_path = prepare_tk_compatible_image(path, self.assets_dir, prefix="ts")
            full_img = tk.PhotoImage(file=tk_ready_path)
            cols = max(1, full_img.width() // TILE_SIZE)
            rows = max(1, full_img.height() // TILE_SIZE)
            idx = 0
            for r in range(rows):
                for c in range(cols):
                    sub = tk.PhotoImage()
                    sub.tk.call(
                        sub, "copy", full_img,
                        "-from", c * TILE_SIZE, r * TILE_SIZE, (c + 1) * TILE_SIZE, (r + 1) * TILE_SIZE,
                        "-to", 0, 0,
                    )
                    self.tilesheet_tk_images.append(sub)
                    self.tile_listbox.insert(tk.END, f"Tilesheet ID {idx}")
                    idx += 1
            if idx > 0:
                self.tile_listbox.select_set(0)
                self.selected_tile_id = 0
        except Exception as e:
            messagebox.showwarning("Tilesheet Hinweis", f"Konnte Tilesheet-Vorschau nicht zerschneiden: {e}")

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

    def prepare_pygame_project(self, build_dir):
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir)
        os.makedirs(build_dir, exist_ok=True)
        pkg_assets_dir = os.path.join(build_dir, "assets")
        os.makedirs(pkg_assets_dir, exist_ok=True)

        export_project = copy.deepcopy(self.project)

        def copy_into_project(orig_path):
            if orig_path and os.path.exists(orig_path):
                fname = os.path.basename(orig_path)
                shutil.copy(orig_path, os.path.join(pkg_assets_dir, fname))
                return f"assets/{fname}"
            return None

        export_project["tilesheet"] = copy_into_project(export_project.get("tilesheet"))
        export_project["spritesheet"] = copy_into_project(export_project.get("spritesheet"))
        for k, v in list(export_project.get("sprites", {}).items()):
            export_project["sprites"][k] = copy_into_project(v)
        export_project["screens"]["title_bg"] = copy_into_project(export_project["screens"].get("title_bg"))
        export_project["screens"]["gameover_bg"] = copy_into_project(export_project["screens"].get("gameover_bg"))
        export_project["audio"]["bgm"] = copy_into_project(export_project["audio"].get("bgm"))
        export_project["audio"]["jump_sfx"] = copy_into_project(export_project["audio"].get("jump_sfx"))

        with open(os.path.join(build_dir, "project_data.json"), "w", encoding="utf-8") as f:
            json.dump(export_project, f, indent=4)

        pygame_entry_script = os.path.join(build_dir, "pygame_game.py")
        with open(pygame_entry_script, "w", encoding="utf-8") as f:
            f.write(RUNTIME_ENGINE_TEMPLATE)

        return pygame_entry_script

    def cleanup_test_build(self):
        if self.test_process and self.test_process.poll() is None:
            return
        if os.path.exists(self.test_build_dir):
            try:
                shutil.rmtree(self.test_build_dir)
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
            pygame_script = self.prepare_pygame_project(self.test_build_dir)
            self.test_process = subprocess.Popen(
                py_cmd + [pygame_script],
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
                    "Prüfe Grafiken (PNG, JPG, JPEG, WEBP, BMP, GIF) und Audio (mp3, wav, ogg).",
                )

    def compile_game(self):
        out_dir = filedialog.askdirectory(title="Zielordner für kompilierte Pygame-EXE auswählen")
        if not out_dir:
            return

        exe_name = "".join(c if c.isalnum() else "_" for c in self.project["title"]) or "don24crk_Pygame"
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

        build_dir = os.path.join(os.getcwd(), "_pyinstaller_pygame_project")
        work_dir = os.path.join(os.getcwd(), "_pyinstaller_work")
        spec_dir = os.path.join(os.getcwd(), "_pyinstaller_spec")
        os.makedirs(work_dir, exist_ok=True)
        os.makedirs(spec_dir, exist_ok=True)
        pygame_script = self.prepare_pygame_project(build_dir)

        sep = ";" if os.name == "nt" else ":"
        add_data_args = []

        proj_json = os.path.join(build_dir, "project_data.json")
        if os.path.exists(proj_json):
            add_data_args.extend(["--add-data", f"{proj_json}{sep}."])

        pkg_assets_dir = os.path.join(build_dir, "assets")
        if os.path.isdir(pkg_assets_dir):
            for fname in sorted(os.listdir(pkg_assets_dir)):
                full_asset = os.path.join(pkg_assets_dir, fname)
                if os.path.isfile(full_asset):
                    add_data_args.extend(["--add-data", f"{full_asset}{sep}assets"])

        icon_src = find_maker_icon_path(self.assets_dir)
        icon_args = []
        if icon_src and os.path.isfile(icon_src):
            icon_args = ["--icon", icon_src, "--add-data", f"{icon_src}{sep}."]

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
            pygame_script,
        ]

        try:
            messagebox.showinfo(
                "KOMPILIEREN (EXE)",
                f"Kompiliere {exe_name}.exe mit PyInstaller...",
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