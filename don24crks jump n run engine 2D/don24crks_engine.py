#!/usr/bin/env python3
"""
==========================================================
  don24crks jump n run engine
  coded by don24crk
  Python 3.12  |  pygame 2.x   ->   pip install pygame
==========================================================

Start:
    python don24crks_engine.py                 # alle Level (eingebaute + levels/*.txt)
    python don24crks_engine.py mylevel.txt     # nur ein eigenes Level
    python don24crks_engine.py --make-assets   # Pixel-Sprites nach assets/ schreiben

Steuerung:
    Links/Rechts oder A/D ... laufen
    Leertaste / W / Pfeil hoch / Z ... springen (laenger halten = hoeher)
    ESC ... Pause     R ... Level neu     M ... Ton an/aus     F11 ... Vollbild

Level-Format (ASCII, eine Datei pro Level in levels/):
    #  Block (solide)            =  Plattform (von unten durchspringbar)
    ^  Stacheln                  o  Muenze
    P  Spieler-Start             E  Gegner (Patrouille)
    G  Ziel-Flagge               M  horizontale bewegliche Plattform (8 Felder Weg)
    V  vertikale bewegliche Plattform (faehrt 4 Felder nach oben)
    (Leerzeichen = Luft)

Sprites (optional): assets/player.png enemy.png coin.png dirt.png grass.png plank.png
Fehlt eine Datei, zeichnet die Engine die Figur selbst.
"""
from __future__ import annotations

import array
import math
import random
import sys
from pathlib import Path

import pygame

# ----------------------------------------------------------------------------
# Konfiguration
# ----------------------------------------------------------------------------
TITLE = "don24crks jump n run engine"
AUTHOR = "coded by don24crk"

if getattr(sys, "frozen", False):            # als EXE (PyInstaller) gestartet
    EXE_DIR = Path(sys.executable).resolve().parent
    BASE_DIR = Path(getattr(sys, "_MEIPASS", EXE_DIR))
else:
    EXE_DIR = BASE_DIR = Path(__file__).resolve().parent
# Ordner neben der EXE haben Vorrang -> Level/Sprites ohne Neu-Kompilieren austauschbar
ASSET_DIR = EXE_DIR / "assets" if (EXE_DIR / "assets").is_dir() else BASE_DIR / "assets"
LEVEL_DIR = EXE_DIR / "levels" if (EXE_DIR / "levels").is_dir() else BASE_DIR / "levels"

W, H = 960, 540
TILE = 40
FPS = 60
DT = 1.0 / 60.0  # fester Physik-Zeitschritt

GRAVITY = 2200.0
MAX_FALL = 1000.0
RUN_SPEED = 300.0
GROUND_ACC = 2600.0
AIR_ACC = 1700.0
JUMP_SPEED = 820.0
COYOTE_TIME = 0.10      # Sprung noch kurz nach Kante moeglich
JUMP_BUFFER = 0.12      # Sprung kurz vor Landung merken
CUT_GRAVITY = 2.4       # staerkere Schwerkraft bei losgelassener Sprungtaste
START_LIVES = 3
SOLID_CHARS = "#"       # Zeichen, die als feste Bloecke gelten (Erweiterungen koennen das aendern)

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


# ----------------------------------------------------------------------------
# Hilfsfunktionen
# ----------------------------------------------------------------------------
def approach(v: float, target: float, delta: float) -> float:
    if v < target:
        return min(v + delta, target)
    return max(v - delta, target)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


# ----------------------------------------------------------------------------
# Sound (komplett synthetisch, keine Dateien noetig)
# ----------------------------------------------------------------------------
SAMPLE_RATE = 22050


def midi_hz(n: int) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def render_notes(notes: list[tuple[float, float, float]], wave: str = "square",
                 vol: float = 0.3, decay: bool = True) -> list[float]:
    """notes: (freq_start, freq_end, dauer_s); freq 0 = Pause. Liefert Float-Samples."""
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
        # Hintergrundmusik: kleine Chiptune-Schleife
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
        if not self.ok or self.music is None:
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
        if self.muted and self.music_channel is not None:
            self.music_channel.pause()


# ----------------------------------------------------------------------------
# Sprites (optional) + Pixel-Art-Generator
# ----------------------------------------------------------------------------
class Assets:
    SIZES = {"player": (28, 36), "enemy": (32, 30), "coin": (18, 18),
             "dirt": (TILE, TILE), "grass": (TILE, 12), "plank": (TILE, 12)}

    def __init__(self) -> None:
        self.img: dict[str, pygame.Surface] = {}
        for name, size in self.SIZES.items():
            f = ASSET_DIR / f"{name}.png"
            if not f.exists():
                continue
            try:
                im = pygame.image.load(str(f)).convert_alpha()
                if im.get_size() != size:
                    im = pygame.transform.scale(im, size)
                self.img[name] = im
            except pygame.error:
                pass

    def get(self, name: str) -> pygame.Surface | None:
        return self.img.get(name)


PIX_PLAYER = [
    "....RRRRRR....", "...RRRRRRRR...", "..RRRRRRRRRR..", "..RRRRRRRRRR..",
    "..RRRRRRWWRR..", "..RRRRRRWKRR..", "..RRRRRRRRRR..", "...RRRRRRRR...",
    "..BBBBBBBBBB..", ".BBBBBBBBBBBB.", ".BBBBBBBBBBBB.", ".BBBBBBBBBBBB.",
    ".BBBBBBBBBBBB.", "..BBBBBBBBBB..", "..BBBBBBBBBB..", "..DDD....DDD..",
    "..DDD....DDD..", ".DDDD....DDDD.",
]
PIX_ENEMY = [
    "....PPPPPPPP....", "..PPPPPPPPPPPP..", ".PPPPPPPPPPPPPP.", ".PPWKPPPPPPKWPP.",
    ".PPPPPPPPPPPPPP.", ".PPPDDPPPPDDPPP.", ".PPPPPPPPPPPPPP.", "..PPPPPPPPPPPP..",
    "..LLLLLLLLLLLL..", "..LLLLLLLLLLLL..", "...PPPPPPPPPP...", "....PPPPPPPP....",
    "..FFFF....FFFF..", "..FFFF....FFFF..", ".FFFFF....FFFFF.",
]
PIX_COIN = [
    "..OOOOO..", ".OYYYYYO.", "OYYLLYYYO", "OYLYYYYYO", "OYLYYYYYO",
    "OYYYYYYYO", "OYYYYYYYO", ".OYYYYYO.", "..OOOOO..",
]
PIX_PALETTE = {
    "R": (232, 70, 70), "W": (255, 255, 255), "K": (24, 24, 36), "B": (58, 92, 200),
    "D": (92, 52, 30), "P": (150, 78, 200), "L": (206, 170, 236), "F": (70, 36, 100),
    "Y": (255, 214, 64), "O": (200, 140, 20),
}


def pixmap_surface(rows: list[str], scale: int) -> pygame.Surface:
    w, h = len(rows[0]), len(rows)
    for r in rows:
        assert len(r) == w, f"Pixmap-Zeile hat falsche Breite: {r!r}"
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in PIX_PALETTE:
                s.set_at((x, y), PIX_PALETTE[ch])
    return pygame.transform.scale(s, (w * scale, h * scale))


def make_assets() -> None:
    ASSET_DIR.mkdir(exist_ok=True)
    rng = random.Random(7)
    save = lambda name, surf: pygame.image.save(surf, str(ASSET_DIR / f"{name}.png"))
    save("player", pixmap_surface(PIX_PLAYER, 2))
    save("enemy", pixmap_surface(PIX_ENEMY, 2))
    save("coin", pixmap_surface(PIX_COIN, 2))

    dirt = pygame.Surface((TILE, TILE))
    dirt.fill(C_DIRT)
    for _ in range(60):
        x, y = rng.randrange(TILE - 3), rng.randrange(TILE - 3)
        pygame.draw.rect(dirt, rng.choice([C_DIRT_DARK, (140, 98, 64), (108, 72, 46)]),
                         (x, y, rng.choice([2, 3, 4]), rng.choice([2, 3])))
    pygame.draw.rect(dirt, C_DIRT_DARK, dirt.get_rect(), 2)
    save("dirt", dirt)

    grass = pygame.Surface((TILE, 12), pygame.SRCALPHA)
    pygame.draw.rect(grass, C_GRASS, (0, 0, TILE, 9))
    pygame.draw.rect(grass, (52, 140, 66), (0, 9, TILE, 3))
    for x in range(0, TILE, 5):
        pygame.draw.rect(grass, (110, 210, 110), (x, 0, 2, rng.choice([2, 3, 4])))
        pygame.draw.polygon(grass, (52, 140, 66), [(x, 9), (x + 5, 9), (x + 2, 12)])
    save("grass", grass)

    plank = pygame.Surface((TILE, 12), pygame.SRCALPHA)
    pygame.draw.rect(plank, C_PLANK, (0, 0, TILE, 12), border_radius=3)
    pygame.draw.rect(plank, (120, 84, 44), (0, 0, TILE, 12), 2, border_radius=3)
    pygame.draw.line(plank, (140, 100, 56), (6, 4), (TILE - 8, 4))
    save("plank", plank)
    print(f"Sprites geschrieben nach {ASSET_DIR}")


# ----------------------------------------------------------------------------
# Bewegliche Plattform
# ----------------------------------------------------------------------------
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


# ----------------------------------------------------------------------------
# Tilemap
# ----------------------------------------------------------------------------
class Tilemap:
    def __init__(self, rows: list[str]):
        width = max(len(r) for r in rows)
        self.rows = [list(r.ljust(width)) for r in rows]
        self.w = width
        self.h = len(rows)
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
            return "#"          # unsichtbare Seitenwaende
        if ty < 0 or ty >= self.h:
            return " "
        return self.rows[ty][tx]


# ----------------------------------------------------------------------------
# Koerper mit Tile-Kollision (Achsen getrennt)
# ----------------------------------------------------------------------------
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


# ----------------------------------------------------------------------------
# Spieler
# ----------------------------------------------------------------------------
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

    def update(self, tm: Tilemap, dt: float, direction: int, jump_pressed: bool,
               jump_held: bool, platforms: list[MovingPlatform]) -> None:
        self.jumped = self.landed = False
        was_ground = self.on_ground
        fall_speed = self.vy

        if self.ride is not None:               # von Plattform mitnehmen lassen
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
            g *= CUT_GRAVITY    # variable Sprunghoehe
        self.vy = min(self.vy + g * dt, MAX_FALL)

        self.move_x(tm, dt)
        self.move_y(tm, dt, platforms)

        if self.on_ground and not was_ground and fall_speed > 300:
            self.landed = True
        self.invuln = max(0.0, self.invuln - dt)


# ----------------------------------------------------------------------------
# Gegner
# ----------------------------------------------------------------------------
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


# ----------------------------------------------------------------------------
# Level
# ----------------------------------------------------------------------------
def _grid(w: int, h: int = 14):
    g = [[" "] * w for _ in range(h)]

    def put(c: int, r: int, ch: str, n: int = 1) -> None:
        for i in range(n):
            g[r][c + i] = ch

    def ground(pits: list[tuple[int, int]]) -> None:
        for c in range(w):
            if not any(a <= c < a + n for a, n in pits):
                g[12][c] = g[13][c] = "#"

    return g, put, ground


def build_level_1() -> list[str]:
    g, put, ground = _grid(104)
    ground([(18, 3), (51, 4), (80, 3)])
    put(2, 11, "P")
    put(13, 11, "o"); put(15, 11, "o")
    put(25, 11, "E")
    put(34, 11, "^", 2)
    put(46, 11, "o")
    put(57, 11, "E")
    put(64, 11, "o"); put(66, 11, "o")
    put(76, 11, "^", 3)
    put(84, 11, "o")
    put(95, 11, "E")
    put(102, 11, "G")
    put(17, 9, "=", 5)
    put(35, 9, "#", 3); put(35, 8, "o", 3)
    put(42, 9, "=", 4)
    put(44, 6, "#", 5); put(44, 5, "o", 3)
    put(52, 9, "=", 4)
    put(80, 9, "=", 5); put(82, 8, "o", 3)
    return ["".join(r) for r in g]


def build_level_2() -> list[str]:
    """Bewegliche Plattformen: M = horizontal, V = vertikal."""
    g, put, ground = _grid(96)
    ground([(20, 12), (45, 8), (70, 3)])
    put(2, 11, "P")
    put(6, 11, "o"); put(8, 11, "o")
    put(12, 11, "E")
    put(16, 11, "^", 2)
    put(20, 12, "M")                       # Fahrstuhl ueber die erste Grube
    put(24, 9, "o", 3)
    put(35, 11, "o"); put(37, 11, "o")
    put(38, 11, "E")
    put(41, 11, "^", 2)
    put(46, 12, "V")                       # Lift hoch zur Plattform
    put(50, 8, "#", 5)
    put(51, 7, "o", 3)
    put(58, 11, "o")
    put(60, 11, "E")
    put(63, 11, "o")
    put(66, 11, "^", 3)
    put(77, 11, "#"); put(78, 11, "#"); put(78, 10, "#")
    put(79, 11, "#"); put(79, 10, "#"); put(79, 9, "#")
    put(82, 11, "o"); put(84, 11, "o")
    put(88, 11, "E")
    put(93, 11, "G")
    return ["".join(r) for r in g]


def load_level_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [line.rstrip("\n") for line in text.splitlines() if line.strip() != ""]


def collect_levels() -> list[tuple[str, list[str]]]:
    levels = [("Level 1", build_level_1()), ("Level 2 - Plattformen", build_level_2())]
    if LEVEL_DIR.is_dir():
        for f in sorted(LEVEL_DIR.glob("*.txt")):
            try:
                levels.append((f.stem, load_level_file(f)))
            except (OSError, ValueError):
                pass
    return levels


# ----------------------------------------------------------------------------
# Spiel
# ----------------------------------------------------------------------------
class Game:
    def __init__(self, levels: list[tuple[str, list[str]]]):
        pygame.mixer.pre_init(SAMPLE_RATE, -16, 1, 512)
        pygame.init()
        flags = pygame.SCALED | pygame.RESIZABLE
        self.screen = pygame.display.set_mode((W, H), flags)
        pygame.display.set_caption(f"{TITLE} - {AUTHOR}")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 30)
        self.font_big = pygame.font.Font(None, 76)
        self.font_small = pygame.font.Font(None, 24)
        self.levels = levels
        self.assets = Assets()
        self.sfx = Sfx()
        self.sky = self._make_sky()
        self.state = "menu"          # menu | play | paused | gameover | win
        self.jump_pressed = False
        self.t = 0.0
        self.level_index = 0
        self.lives = START_LIVES
        self.level_start_lives = START_LIVES
        self.run_coins = 0
        self.load(0, full=True)

    # -- Setup ---------------------------------------------------------------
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

    # -- Partikel -------------------------------------------------------------
    def burst(self, x: float, y: float, color, n: int = 10, speed: float = 220.0) -> None:
        for _ in range(n):
            a = random.uniform(0, math.tau)
            sp = random.uniform(0.3, 1.0) * speed
            self.particles.append([x, y, math.cos(a) * sp, math.sin(a) * sp,
                                   random.uniform(0.25, 0.6), color])

    # -- Eingabe ---------------------------------------------------------------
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

    # -- Spiellogik --------------------------------------------------------------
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

    # -- Rendering --------------------------------------------------------------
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
        self.text(title, self.font_big, (W // 2, H // 2 - 90), C_WHITE, center=True)
        for i, line in enumerate(lines):
            self.text(line, self.font, (W // 2, H // 2 - 10 + i * 34), (210, 220, 245), center=True)

    def draw(self) -> None:
        self.draw_background()
        self.draw_world()
        if self.state in ("play", "paused"):
            self.draw_hud()
        if self.state == "menu":
            self.overlay(TITLE.upper(), [
                AUTHOR,
                f"{len(self.levels)} Level",
                "ENTER / LEERTASTE - Start",
                "Pfeile / A D laufen | Leertaste springen | M Ton | ESC Pause",
            ])
        elif self.state == "paused":
            self.overlay("PAUSE", ["ESC - weiter", "R - Level neu", "M - Ton an/aus"])
        elif self.state == "gameover":
            self.overlay("GAME OVER", [f"Muenzen gesamt: {self.run_coins + self.collected}",
                                       "ENTER - von vorn"])
        elif self.state == "win":
            last = self.level_index + 1 >= len(self.levels)
            self.overlay("ALLE LEVEL GESCHAFFT!" if last else "LEVEL GESCHAFFT!", [
                f"Zeit: {self.time:.1f}s   Muenzen: {self.collected}/{self.total_coins}",
                f"Muenzen gesamt: {self.run_coins}",
                "ENTER - von vorn" if last else "ENTER - naechstes Level"])

    # -- Hauptschleife -------------------------------------------------------------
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
    if "--make-assets" in sys.argv:
        pygame.init()
        make_assets()
        return
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args:
        path = Path(args[0])
        levels = [(path.stem, load_level_file(path))]
    else:
        levels = collect_levels()
    Game(levels).run()


if __name__ == "__main__":
    main()
