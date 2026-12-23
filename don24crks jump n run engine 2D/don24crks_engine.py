#!/usr/bin/env python3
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
