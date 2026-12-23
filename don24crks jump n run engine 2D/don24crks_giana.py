#!/usr/bin/env python3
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
