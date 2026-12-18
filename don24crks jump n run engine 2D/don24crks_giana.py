#!/usr/bin/env python3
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
