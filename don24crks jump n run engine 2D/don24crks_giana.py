#!/usr/bin/env python3
"""
==========================================================
  don24crks jump n run engine  -  GIANA SISTERS Edition
  coded by don24crk
  Python 3.12  |  pygame 2.x   ->   pip install pygame
  (benoetigt don24crks_engine.py im selben Ordner)
==========================================================

Die Grafiken werden zur Laufzeit aus DEINEN Sprite-Sheets geschnitten.
Lege diese 3 PNG-Dateien in den Ordner  giana_assets/  neben dieses Script:
    ...Playable_Characters_-_Giana_Sisters.png   (Spielfigur + Items)
    ...Enemies___Bosses_-_Enemies.png            (Gegner)
    ...Stages_-_Stage_01.png                     (Bloecke, Boden, Rohre, Hoehle)
(Dateinamen muessen nur auf  giana_sisters.png / enemies.png / stage_01.png  enden.)

Start:  python don24crks_giana.py

Steuerung:  Pfeile / A D laufen | Leertaste / W / Pfeil hoch / Z springen
            ENTER Start/Weiter | P oder ESC Pause | M Ton an/aus | F11 Vollbild

Spielelemente:
    B  Ziegel (mit Punk-Power von unten zerstoerbar)
    ?  Bonusblock: Diamant        !  Bonusblock: Punk-Power (Ring)
    $  Bonusblock: Zufalls-Item (Blitz, Erdbeere, Uhr, Bombe, Lutscher)
    S  Treppenblock   T  Rohr   o  Diamant   P  Start   G  Hoehle (Ziel)
    E  Laeufer   e  Auge   c  Kaefer   m  Maske   F  fliegende Biene
    b  Busch (nur Deko)   M/V  bewegliche Plattformen
"""
from __future__ import annotations

import math
import random
import sys

from types import SimpleNamespace as NS

import pygame

import don24crks_engine as eng

TITLE = "don24crks jump n run engine - Giana Sisters Edition"
AUTHOR = "coded by don24crk"
eng.SOLID_CHARS = "#BSTU?!$"

TILE = eng.TILE
W, H = 960, 540
KEYS = ((64, 191, 191), (0, 127, 127))      # Hintergrund-/Zellfarben der Sheets
START_TIME = 300
GOLD = (255, 238, 0)
RED = (204, 34, 68)
BROWN = (136, 34, 34)


# ----------------------------------------------------------------------------
# Grafik aus den Sprite-Sheets schneiden
# ----------------------------------------------------------------------------
def find_sheet(suffix: str):
    for d in (eng.EXE_DIR / "giana_assets", eng.BASE_DIR / "giana_assets"):
        if d.is_dir():
            for f in sorted(d.glob("*.png")):
                if suffix in f.name.lower():
                    return f
    return None


def cut(sheet: pygame.Surface, x: int, y: int, w: int, h: int, trim: bool = False) -> pygame.Surface:
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.blit(sheet, (0, 0), pygame.Rect(x, y, w, h))
    for yy in range(h):
        for xx in range(w):
            c = s.get_at((xx, yy))
            if c.a == 0 or (c.r, c.g, c.b) in KEYS:
                s.set_at((xx, yy), (0, 0, 0, 0))
    if trim:
        s = s.subsurface(s.get_bounding_rect()).copy()
    return s


def scaled(s: pygame.Surface, k: float) -> pygame.Surface:
    return pygame.transform.scale(s, (max(1, int(s.get_width() * k)), max(1, int(s.get_height() * k))))


# Gegner-Layout im Enemies-Sheet: Zeile links/rechts (y), Zellhoehe/-breite, Frame-x, Tot-Frame-x, Hitbox, Tempo
ENEMY = {
    "E": dict(left=34, right=49, w=24, h=14, xs=[1, 26, 51], dead=76, hb=(38, 26), speed=60),    # Laeufer
    "e": dict(left=108, right=128, w=24, h=19, xs=[1, 26, 51], dead=76, hb=(38, 34), speed=50),  # Auge
    "c": dict(left=148, right=159, w=20, h=10, xs=[1, 22, 43, 64], dead=85, hb=(32, 18), speed=90),  # Kaefer
    "m": dict(left=1, right=1, w=24, h=17, xs=[1, 26], dead=51, hb=(38, 30), speed=75),          # Maske
}
BEE = dict(left=64, right=86, w=24, h=21, xs=[1, 26, 51, 76], hb=(34, 28))


class Art:
    def __init__(self):
        self.ok = False
        self.missing: list[str] = []
        files = {k: find_sheet(s) for k, s in (("player", "giana_sisters.png"), ("enemy", "enemies.png"),
                                               ("stage", "stage_01.png"))}
        file2 = find_sheet("stage_02.png")          # optional: Grafik fuer Stage 2
        self.missing = [s for k, s in (("player", "giana_sisters.png"), ("enemy", "enemies.png"),
                                       ("stage", "stage_01.png")) if files[k] is None]
        if self.missing:
            return
        load = lambda p: pygame.image.load(str(p)).convert_alpha()
        ps, es, st = load(files["player"]), load(files["enemy"]), load(files["stage"])

        # Giana: 24x21-Zellen, Raster 25x22; Zeile 0/1 normal rechts/links, 3/4 Punk rechts/links
        def frames(row):
            return [scaled(cut(ps, 1 + 25 * i, 1 + 22 * row, 24, 21), 2) for i in range(7)]
        self.pl = {("n", 1): frames(0), ("n", -1): frames(1), ("p", 1): frames(3), ("p", -1): frames(4)}
        self.skull = [scaled(cut(ps, 1 + 25 * i, 45, 24, 21), 2) for i in range(3)]
        self.cheer = scaled(cut(ps, 176, 1, 24, 21), 2)

        # Items
        self.items = {
            "punk": [scaled(cut(ps, 1 + 19 * i, 200, 18, 15), 2) for i in range(4)],
            "bolt": [scaled(cut(ps, 87, 200, 21, 15), 2)],
            "berry": [scaled(cut(ps, 109, 199, 22, 16), 2)],
            "clock": [scaled(cut(ps, 132, 199, 19, 16), 2)],
            "bomb": [scaled(cut(ps, 152, 199, 16, 16), 2)],
            "life": [scaled(cut(ps, 182, 199, 15, 16), 2)],
        }
        self.boom = [scaled(cut(ps, 1 + 17 * i, 225, 16, 13), 3) for i in range(4)]

        # Gegner
        self.en: dict[str, dict] = {}
        for kind, sp in list(ENEMY.items()) + [("F", BEE)]:
            d = {"L": [], "R": [], "dL": None, "dR": None}
            for side, key in (("L", "left"), ("R", "right")):
                d[side] = [scaled(cut(es, x, sp[key], sp["w"], sp["h"]), 2) for x in sp["xs"]]
                if "dead" in sp:
                    d["d" + side] = scaled(cut(es, sp["dead"], sp[key], sp["w"], sp["h"]), 2)
            self.en[kind] = d

        # Level-Kacheln aus den Stage-Bildern (je Stage ein Theme)
        def theme(sheet, ground, brick, star, stair, pipe_box, cave_box, cave_dx, bushes, water=None):
            tex = lambda r: pygame.transform.scale(cut(sheet, *r), (TILE, TILE))
            pipe = cut(sheet, *pipe_box, trim=True)
            pw, ph = pipe.get_size()
            return NS(ground=tex(ground), brick=tex(brick), star=tex(star), stair=tex(stair),
                      pipe_top=pygame.transform.scale(pipe.subsurface((0, 0, pw, ph // 2)).copy(), (TILE, TILE)),
                      pipe_bot=pygame.transform.scale(pipe.subsurface((0, ph // 2, pw, ph - ph // 2)).copy(), (TILE, TILE)),
                      cave=scaled(cut(sheet, *cave_box), 2), cave_dx=cave_dx, bushes=bushes, water=water)

        bushes = [scaled(cut(st, 54, 100, 46, 36, trim=True), 2), scaled(cut(st, 158, 100, 36, 36, trim=True), 2)]
        t1 = theme(st, (40, 136, 24, 24), (344, 24, 24, 16), (368, 24, 24, 16), (1640, 120, 24, 16),
                   (560, 60, 60, 76), (1984, 88, 64, 48), 28, bushes)
        self.themes = [t1]
        if file2:
            st2 = load(file2)
            water = pygame.transform.scale(cut(st2, 1800, 146, 32, 14), (TILE, 30))
            self.themes.append(theme(st2, (24, 128, 24, 24), (168, 80, 24, 16), (120, 80, 24, 16), (1136, 0, 24, 16),
                                     (310, 70, 70, 58), (1976, 72, 72, 56), 64, [], water))
        self.gem = scaled(cut(st, 1784, 80, 16, 16), 2)
        self.ok = True


# ----------------------------------------------------------------------------
# Gegner
# ----------------------------------------------------------------------------
class GEnemy(eng.Enemy):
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


# ----------------------------------------------------------------------------
# Level (eigene Gestaltung im Giana-Stil)
# ----------------------------------------------------------------------------
def _txt(g, c: int, r: int, s: str) -> None:
    for i, ch in enumerate(s):
        if ch != " ":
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
    for i, hgt in enumerate((1, 2, 3, 4)):               # Treppe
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
    """Stage 2 (Sprung x1.25): hohe Plattformen, 4er-Rohr, 6er-Treppe, Wasser in den Gruben."""
    g, put, ground = eng._grid(120)
    ground([(18, 3), (34, 12), (70, 4), (96, 4)])
    for x in range(120):
        g[0][x] = "S"                                   # Decke
    put(2, 11, "P")
    _txt(g, 10, 8, "B$B?B")
    put(13, 11, "E")
    put(18, 9, "o", 3)
    put(24, 11, "e"); put(30, 11, "c")
    put(34, 12, "M")                                    # Fahrstuhl ueber die grosse Grube
    put(36, 8, "o", 5)
    put(40, 5, "o", 5)                                  # nur mit dem hohen Sprung
    for k in range(4):                                  # 4er-Rohr
        put(46, 8 + k, "T")
    put(46, 7, "o")
    _txt(g, 50, 8, "B!B")                               # Block-Plattform (stehbar)
    put(51, 7, "o")
    put(52, 11, "m")
    for i, hgt in enumerate((1, 2, 3, 4, 5, 6)):        # 6er-Treppe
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


JUMP_BASE = eng.JUMP_SPEED
# (Name, Builder, Theme-Nr., Sprung-Faktor)  - Stage 2: hoeherer Sprung!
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


# ----------------------------------------------------------------------------
# Spiel
# ----------------------------------------------------------------------------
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
        self.sfx = eng.Sfx()
        self.state = "title"
        self.t = 0.0
        self.jump = False
        self.stars = [(random.random() * 3000, random.random() * 420, random.choice((0.1, 0.2, 0.35))) for _ in range(140)]
        self.load(0, full=True)

    # -- Aufbau --------------------------------------------------------------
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
        eng.RUN_SPEED = 300.0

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

    # -- Regeln ----------------------------------------------------------------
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
        self.burst(pk.x + 20, pk.y + 20, (255, 238, 0), 12, 240)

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

        # Kopf an Block gestossen?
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
                    p.vy = -eng.JUMP_SPEED * 0.7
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

    # -- Eingabe ---------------------------------------------------------------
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

    # -- Zeichnen ----------------------------------------------------------------
    def draw_tiles(self, s, ox, oy) -> None:
        a, tm = self.theme, self.tm
        for ty in range(max(0, oy // TILE), min(tm.h, oy // TILE + 15)):
            row = tm.rows[ty]
            for tx in range(max(0, ox // TILE), min(tm.w, ox // TILE + 26)):
                ch = row[tx]
                img = None
                if ch == "#":
                    img = a.ground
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

    def player_image(self):
        p = self.player
        frames = self.art.pl[("p" if self.punk else "n", 1 if p.facing > 0 else -1)]
        if not p.on_ground:
            return frames[5]
        if abs(p.vx) > 20:
            return frames[1 + int(self.anim * 10) % 4]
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
        if self.theme.water:                                    # Wasser in den Gruben
            w = self.theme.water
            for tx in range(max(0, ox // TILE), min(self.tm.w, ox // TILE + 26)):
                if self.tm.rows[13][tx] not in eng.SOLID_CHARS:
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
        s.fill((0, 0, 0))
        for sx, sy, f in self.stars:
            pygame.draw.rect(s, (90, 90, 130), ((sx - self.t * 30 * f * 3) % W, sy, 2, 2))
        text(s, "GIANA SISTERS", (W // 2, 120), 130, GOLD, center=True, shadow=RED, off=6)
        text(s, "don24crks jump n run engine  -  Edition", (W // 2, 200), 34, (255, 200, 200), center=True)
        a = self.art
        for i, (kind, x) in enumerate((("E", 170), ("e", 270), ("m", 690), ("c", 790))):
            d = a.en[kind]["L"]
            img = d[int(self.t * 7 + i) % len(d)]
            s.blit(img, (x, 420 - img.get_height()))
        giana = a.pl[("n", 1)]
        big = pygame.transform.scale(giana[1 + int(self.t * 10) % 4], (giana[0].get_width() * 3, giana[0].get_height() * 3))
        s.blit(big, (W // 2 - big.get_width() // 2, 420 - big.get_height()))
        for x in range(0, W, TILE):
            s.blit(a.themes[0].ground, (x, 420))
            s.blit(a.themes[0].ground, (x, 460))
        if int(self.t * 2) % 2 == 0:
            text(s, "PRESS ENTER", (W // 2, 500), 44, (255, 255, 255), center=True)
        text(s, AUTHOR, (W - 200, H - 26), 22, (200, 200, 230), shadow=None)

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
                skull = self.art.skull[int(self.t * 6) % 3]
                self.overlay(s, "GAME OVER", [f"Score {self.score}", "ENTER - Titelbildschirm"])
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
            while acc >= eng.DT:
                self.t += 0.0  # Zeit laeuft in update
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
        text(screen, "Sprite-Sheets fehlen", (W // 2, 80), 64, GOLD, center=True)
        lines = ["Lege deine Giana-Sheets (PNG) in den Ordner  giana_assets/  neben das Programm.",
                 "Benötigt werden Dateien, die auf diese Namen enden:", ""]
        lines += [f"   *{m}" for m in missing]
        lines += ["", "Ordner: " + str(eng.EXE_DIR / "giana_assets"), "", "ESC = Beenden"]
        for i, ln in enumerate(lines):
            text(screen, ln, (60, 150 + i * 32), 28, (255, 255, 255), shadow=None)
        pygame.display.flip()
        clock.tick(30)


def main() -> None:
    pygame.mixer.pre_init(eng.SAMPLE_RATE, -16, 1, 512)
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
