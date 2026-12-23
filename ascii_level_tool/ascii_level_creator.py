#!/usr/bin/env python3.12
"""
don24crks ascii plain levels.txt creator
coded by don24crk
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

try:
    from PIL import Image
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False

APP_TITLE = "don24crks ascii plain levels.txt creator"
APP_AUTHOR = "coded by don24crk"

TILES: dict[str, tuple[str, str]] = {
    "1": (".", "Luft / Leer"),
    "2": ("#", "Boden / Mauerstein"),
    "3": ("=", "Plattform / Ziegel"),
    "4": ("?", "Item-Block"),
    "5": ("*", "Diamant / Sammelobjekt"),
    "6": ("~", "Wasser / Abgrund"),
    "7": ("|", "Röhre / Säule"),
    "8": ("^", "Stacheln / Gefahr"),
    "9": ("T", "Deko (Busch / Pilz / Baum)"),
    "0": ("F", "Ziel-Flagge / Ende"),
}


def classify_tile_rgb(pixels: list[tuple[int, int, int]]) -> str:
    """Analysiert die Pixel einer einzelnen Kachel und ordnet ein ASCII-Zeichen zu."""
    non_bg = [p for p in pixels if not (p[0] > 235 and p[1] > 235 and p[2] > 235)]
    if len(non_bg) < len(pixels) * 0.12:
        return "."

    r_avg = sum(p[0] for p in non_bg) / len(non_bg)
    g_avg = sum(p[1] for p in non_bg) / len(non_bg)
    b_avg = sum(p[2] for p in non_bg) / len(non_bg)

    if b_avg > 140 and b_avg > r_avg * 1.4 and b_avg > g_avg * 1.3:
        return "~"

    if r_avg > 150 and r_avg > g_avg * 1.45 and r_avg > b_avg * 1.35:
        return "*"

    if g_avg > 95 and g_avg > r_avg * 1.25 and g_avg > b_avg * 1.3:
        return "T"

    if r_avg > 165 and g_avg > 135 and b_avg < 95:
        fill_ratio = len(non_bg) / len(pixels)
        return "|" if fill_ratio > 0.72 else "?"

    fill_ratio = len(non_bg) / len(pixels)
    if fill_ratio < 0.55:
        return "="
    return "#"


def image_to_ascii_grid(
    image_path: str | Path,
    tile_size: int = 16,
    target_rows: int | None = None,
) -> list[list[str]]:
    """Konvertiert eine PNG/JPG-Levelgrafik in ein 2D-ASCII-Grid."""
    if not HAS_PILLOW:
        raise RuntimeError("Pillow ist nicht installiert. Bitte 'pip install pillow' ausführen.")

    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Bilddatei nicht gefunden: {path}")

    with Image.open(path) as img:
        rgb_img = img.convert("RGB")
        w, h = rgb_img.size

        if target_rows and target_rows > 0:
            tile_size = max(1, h // target_rows)

        cols = max(1, w // tile_size)
        rows = max(1, h // tile_size)

        grid: list[list[str]] = []
        for row_idx in range(rows):
            row_chars: list[str] = []
            for col_idx in range(cols):
                left = col_idx * tile_size
                upper = row_idx * tile_size
                right = min(w, left + tile_size)
                lower = min(h, upper + tile_size)

                crop = rgb_img.crop((left, upper, right, lower))
                pixels = list(crop.getdata())
                row_chars.append(classify_tile_rgb(pixels))
            grid.append(row_chars)

    return grid


def parse_levels_txt(txt_path: str | Path) -> list[list[list[str]]]:
    """Liest eine bestehende levels.txt (Einzel-Level oder Paket) in 2D-Grids ein."""
    path = Path(txt_path)
    if not path.exists():
        raise FileNotFoundError(f"ASCII-Datei nicht gefunden: {path}")

    raw_lines = path.read_text(encoding="utf-8").splitlines()
    parsed_levels: list[list[list[str]]] = []
    current_rows: list[list[str]] = []

    for line in raw_lines:
        stripped = line.strip()
        if stripped.startswith("# "):
            continue
        if stripped.startswith("--- LEVEL") and stripped.endswith("---"):
            if current_rows:
                parsed_levels.append(current_rows)
                current_rows = []
            continue
        if not stripped:
            if current_rows:
                parsed_levels.append(current_rows)
                current_rows = []
            continue
        current_rows.append(list(line.rstrip("\r\n")))

    if current_rows:
        parsed_levels.append(current_rows)

    if not parsed_levels:
        raise ValueError("Keine gültigen ASCII-Leveldaten in der Datei gefunden.")

    # Zeilenlängen pro Level bei Bedarf sauber auf maximale Breite auffüllen
    normalized_levels: list[list[list[str]]] = []
    for lvl in parsed_levels:
        max_w = max(len(r) for r in lvl)
        norm_lvl = [r + ["."] * (max_w - len(r)) for r in lvl]
        normalized_levels.append(norm_lvl)

    return normalized_levels


class LevelEditor:
    def __init__(self, width: int = 80, height: int = 14) -> None:
        self.levels: list[list[list[str]]] = [
            [["." for _ in range(width)] for _ in range(height)]
        ]
        self.current_level_idx = 0
        self.cursor_x = 0
        self.cursor_y = 0
        self.current_tile = "#"
        self.view_offset_x = 0
        self.view_width = 76
        self.status_msg = "Bereit! [L] levels.txt laden | [I] PNG importieren | [E] Paket exportieren"

    @property
    def grid(self) -> list[list[str]]:
        return self.levels[self.current_level_idx]

    @grid.setter
    def grid(self, new_grid: list[list[str]]) -> None:
        self.levels[self.current_level_idx] = new_grid

    @property
    def height(self) -> int:
        return len(self.grid)

    @property
    def width(self) -> int:
        return len(self.grid[0]) if self.height > 0 else 0

    def clear_screen(self) -> None:
        os.system("cls" if os.name == "nt" else "clear")

    def ensure_cursor_in_view(self) -> None:
        self.cursor_x = max(0, min(self.width - 1, self.cursor_x))
        self.cursor_y = max(0, min(self.height - 1, self.cursor_y))
        if self.cursor_x < self.view_offset_x:
            self.view_offset_x = self.cursor_x
        elif self.cursor_x >= self.view_offset_x + self.view_width:
            self.view_offset_x = self.cursor_x - self.view_width + 1

    def switch_level(self, delta: int) -> None:
        if len(self.levels) <= 1:
            self.status_msg = "Nur 1 Level im Paket vorhanden. Nutze [I], [L] oder [P] für weitere."
            return
        self.current_level_idx = (self.current_level_idx + delta) % len(self.levels)
        self.cursor_x = 0
        self.cursor_y = 0
        self.view_offset_x = 0
        self.status_msg = f"Gewechselt zu LEVEL {self.current_level_idx + 1} von {len(self.levels)}."

    def add_empty_level(self) -> None:
        new_grid = [["." for _ in range(80)] for _ in range(14)]
        self.levels.append(new_grid)
        self.current_level_idx = len(self.levels) - 1
        self.cursor_x = 0
        self.cursor_y = 0
        self.view_offset_x = 0
        self.status_msg = f"Neues leeres LEVEL {self.current_level_idx + 1} zum Paket hinzugefügt."

    def delete_current_level(self) -> None:
        if len(self.levels) <= 1:
            self.status_msg = "Das letzte verbleibende Level kann nicht gelöscht werden."
            return
        removed_num = self.current_level_idx + 1
        self.levels.pop(self.current_level_idx)
        self.current_level_idx = min(self.current_level_idx, len(self.levels) - 1)
        self.cursor_x = 0
        self.cursor_y = 0
        self.view_offset_x = 0
        self.status_msg = f"LEVEL {removed_num} entfernt. Jetzt aktiv: LEVEL {self.current_level_idx + 1}/{len(self.levels)}."

    def load_txt_prompt(self) -> None:
        txt_path = input("\nPfad zur levels.txt-Datei (Enter für 'levels.txt'): ").strip().strip('"').strip("'")
        if not txt_path:
            txt_path = "levels.txt"

        mode = input("Aktuelles Paket [E]rsetzen oder Levels [A]nhängen? (E/a): ").strip().lower()
        try:
            loaded = parse_levels_txt(txt_path)
            if mode == "a":
                self.levels.extend(loaded)
                self.current_level_idx = len(self.levels) - len(loaded)
            else:
                self.levels = loaded
                self.current_level_idx = 0

            self.cursor_x = 0
            self.cursor_y = 0
            self.view_offset_x = 0
            self.status_msg = (
                f"{len(loaded)} Level aus '{Path(txt_path).name}' geladen! "
                f"(Paket gesamt: {len(self.levels)} Level)"
            )
        except Exception as exc:
            self.status_msg = f"Lade-Fehler: {exc}"

    def import_from_image_prompt(self) -> None:
        if not HAS_PILLOW:
            self.status_msg = "Fehler: Pillow fehlt! Installiere es mit: pip install pillow"
            return

        img_path = input("\nPfad zur PNG/JPG-Bilddatei: ").strip().strip('"').strip("'")
        if not img_path:
            self.status_msg = "Bild-Import abgebrochen."
            return

        action = input("Als [N]eues Level ans Paket anhängen oder [A]ktuelles Level ersetzen? (N/a): ").strip().lower()
        mode = input("Raster über [1] Zeilenanzahl (z.B. 14) oder [2] Tile-Pixelgröße (z.B. 16)? (1/2): ").strip()

        try:
            if mode == "2":
                t_size = int(input("Tile-Größe in Pixeln (Standard 16): ").strip() or "16")
                new_grid = image_to_ascii_grid(img_path, tile_size=t_size)
            else:
                rows = int(input("Gewünschte Level-Höhe in Zeilen (Standard 14): ").strip() or "14")
                new_grid = image_to_ascii_grid(img_path, target_rows=rows)

            if action == "a":
                self.grid = new_grid
            else:
                self.levels.append(new_grid)
                self.current_level_idx = len(self.levels) - 1

            self.cursor_x = 0
            self.cursor_y = 0
            self.view_offset_x = 0
            self.status_msg = (
                f"'{Path(img_path).name}' als LEVEL {self.current_level_idx + 1}/{len(self.levels)} "
                f"({self.width}x{self.height}) geladen!"
            )
        except Exception as exc:
            self.status_msg = f"Import-Fehler: {exc}"


    def load_overworld_preset(self) -> None:
        w, h = 110, 14
        g = [["." for _ in range(w)] for _ in range(h)]

        # Ground sections with gaps between them.
        for start, end in [(0, 5), (20, 34), (36, 56), (58, 69), (71, 88), (91, 108)]:
            for x in range(start, end):
                g[12][x] = "#"
                g[13][x] = "#"

        for x in range(10, 15):
            g[9][x] = "*"
        for x in range(21, 27):
            g[6][x] = "="
            g[9][x] = "="
        g[11][27] = "T"
        g[10][30] = "|"
        g[11][30] = "|"
        for x in range(40, 50):
            g[6][x] = "?" if x % 2 == 0 else "="
            g[9][x] = "="
        for x, y in [(62, 5), (66, 5), (62, 8), (66, 8)]:
            g[y][x] = "?"
        for x, y in [(64, 5), (63, 6), (64, 6), (65, 6), (64, 7)]:
            g[y][x] = "*"
        for step in range(6):
            for row_h in range(step + 1):
                g[11 - row_h][98 + step] = "#"
        for y in range(4, 10):
            g[y][106] = "|"
            g[y][108] = "|"
        for y in range(2, 14):
            g[y][109] = "F"

        self.grid = g
        self.cursor_x, self.cursor_y, self.view_offset_x = 0, 11, 0
        self.status_msg = f"Oberwelt-Vorlage in LEVEL {self.current_level_idx + 1} geladen!"

    def load_cave_preset(self) -> None:
        w, h = 110, 14
        g = [["." for _ in range(w)] for _ in range(h)]
        for x in range(w):
            g[0][x] = "#"
            g[1][x] = "#"
            g[12][x] = "#"
            g[13][x] = "#"
        for x in range(0, 7):
            g[10][x] = "#"
            g[11][x] = "#"
        for x in range(18, 32):
            g[12][x] = "~"
            g[13][x] = "~"
        g[5][15] = "?"
        g[5][22] = "*"
        g[5][27] = "*"
        for x in range(36, 56):
            for y in range(2, 6):
                g[y][x] = "#"
        for x in range(40, 52):
            g[12][x] = "~"
            g[13][x] = "~"
            g[8][x] = "="
        for y in range(8, 14):
            g[y][40] = "|"
            g[y][46] = "|"
            g[y][52] = "|"
        for x in range(88, 108):
            for y in range(2, 9):
                g[y][x] = "."
        for x in range(88, 97):
            g[8][x] = "="
        for x in range(91, 96):
            for y in range(4, 8):
                g[y][x] = "."
        for x in range(100, 106):
            for y in range(5, 9):
                g[y][x] = "."
        for x in range(86, 100):
            g[12][x] = "~"
            g[13][x] = "~"
            g[11][x] = "^"

        self.grid = g
        self.cursor_x, self.cursor_y, self.view_offset_x = 0, 9, 0
        self.status_msg = f"Höhlen-Vorlage in LEVEL {self.current_level_idx + 1} geladen!"

    def render(self) -> None:
        self.clear_screen()
        self.ensure_cursor_in_view()
        print("=" * 84)
        print(f"  {APP_TITLE.upper()}")
        print(f"  {APP_AUTHOR} | Pillow-Import: {'AKTIV' if HAS_PILLOW else 'NICHT INSTALLIERT'}")
        print("=" * 84)
        end_x = min(self.width, self.view_offset_x + self.view_width)
        print(
            f"PAKET: LEVEL {self.current_level_idx + 1}/{len(self.levels)} | "
            f"Größe: {self.width}x{self.height} | Cursor: ({self.cursor_x}, {self.cursor_y}) | "
            f"Aktiv: [{self.current_tile}]"
        )
        print("-" * 84)
        for y in range(self.height):
            row_chars: list[str] = []
            for x in range(self.view_offset_x, end_x):
                ch = self.grid[y][x]
                if x == self.cursor_x and y == self.cursor_y:
                    row_chars.append(f"\033[7m{ch}\033[0m")
                else:
                    row_chars.append(ch)
            print(f"{y:02d} | " + "".join(row_chars))
        print("-" * 84)
        legend_items = [f"[{k}] {char}={desc}" for k, (char, desc) in TILES.items()]
        print("  " + " | ".join(legend_items[:5]))
        print("  " + " | ".join(legend_items[5:]))
        print("-" * 84)
        print(
            "Steuerung: [W/A/S/D] Bewegen | [Leertaste] Setzen | [1-0] Kachel | [F] Zeile füllen\n"
            "Paket/IO:  [I] PNG import | [L] levels.txt laden | [< / >] Level | [P] +Lvl | [X] -Lvl\n"
            "Vorlagen:  [O] Oberwelt | [C] Höhle | [N] Reset | [E] Paket speichern | [Q] Quit"
        )
        print(f"\nStatus: {self.status_msg}")

    def export_txt(self, filename: str | None = None, include_header: bool = False) -> None:
        if filename is None:
            filename = input("\nDateiname zum Speichern (Enter für 'levels.txt'): ").strip()
            if not filename:
                filename = "levels.txt"
            if not filename.endswith(".txt"):
                filename += ".txt"
            include_header = input("Header & Legende in Datei einschließen? (j/N): ").strip().lower() == "j"
        lines: list[str] = []
        if include_header:
            lines.append(f"# {APP_TITLE} - {APP_AUTHOR}")
            lines.append(f"# Anzahl Levels im Paket: {len(self.levels)}")
            legend = ", ".join(f"{char}={desc}" for char, desc in TILES.values())
            lines.append(f"# Legende: {legend}")
            lines.append("")
        for idx, lvl_grid in enumerate(self.levels, start=1):
            lines.append(f"--- LEVEL {idx} ---")
            for row in lvl_grid:
                lines.append("".join(row))
            if idx < len(self.levels):
                lines.append("")
        Path(filename).write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.status_msg = f"Paket ({len(self.levels)} Level) gespeichert unter: {Path(filename).resolve()}"

    def create_new_grid(self) -> None:
        try:
            w = int(input("\nNeue Breite (z.B. 80): ").strip() or "80")
            h = int(input("Neue Höhe (z.B. 14): ").strip() or "14")
            w = max(10, min(500, w))
            h = max(5, min(100, h))
            self.grid = [["." for _ in range(w)] for _ in range(h)]
            self.cursor_x = 0
            self.cursor_y = 0
            self.view_offset_x = 0
            self.status_msg = f"LEVEL {self.current_level_idx + 1} auf {w}x{h} zurückgesetzt."
        except ValueError:
            self.status_msg = "Ungültige Eingabe! Abgebrochen."

    def read_key(self) -> str:
        if os.name == "nt":
            import msvcrt
            ch = msvcrt.getch()
            if ch in (b"\x00", b"\xe0"):
                arrow = msvcrt.getch()
                return {b"H": "w", b"P": "s", b"K": "a", b"M": "d"}.get(arrow, "")
            return ch.decode("utf-8", errors="ignore").lower()
        else:
            import termios
            import tty
            fd = sys.stdin.fileno()
            old_settings = termios.tcgetattr(fd)
            try:
                tty.setraw(fd)
                ch = sys.stdin.read(1)
                if ch == "\x1b":
                    seq = sys.stdin.read(2)
                    return {"[A": "w", "[B": "s", "[D": "a", "[C": "d"}.get(seq, "")
                return ch.lower()
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)

    def run(self) -> None:
        while True:
            self.render()
            key = self.read_key()
            if key == "q":
                self.clear_screen()
                print(f"{APP_TITLE} beendet. ({APP_AUTHOR})")
                break
            elif key == "w":
                self.cursor_y = max(0, self.cursor_y - 1)
            elif key == "s":
                self.cursor_y = min(self.height - 1, self.cursor_y + 1)
            elif key == "a":
                self.cursor_x = max(0, self.cursor_x - 1)
            elif key == "d":
                self.cursor_x = min(self.width - 1, self.cursor_x + 1)
            elif key == " ":
                self.grid[self.cursor_y][self.cursor_x] = self.current_tile
                self.status_msg = f"'{self.current_tile}' gesetzt bei ({self.cursor_x}, {self.cursor_y})."
            elif key in TILES:
                self.current_tile = TILES[key][0]
                self.grid[self.cursor_y][self.cursor_x] = self.current_tile
                self.status_msg = f"Kachel gewählt & gesetzt: {TILES[key][1]} [{self.current_tile}]"
            elif key == "i":
                self.import_from_image_prompt()
            elif key == "l":
                self.load_txt_prompt()
            elif key in ("<", ","):
                self.switch_level(-1)
            elif key in (">", "."):
                self.switch_level(1)
            elif key == "p":
                self.add_empty_level()
            elif key == "x":
                self.delete_current_level()
            elif key == "f":
                for x in range(self.width):
                    self.grid[self.cursor_y][x] = self.current_tile
                self.status_msg = f"Zeile {self.cursor_y} mit '{self.current_tile}' gefüllt."
            elif key == "o":
                self.load_overworld_preset()
            elif key == "c":
                self.load_cave_preset()
            elif key == "e":
                self.export_txt()
            elif key == "n":
                self.create_new_grid()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"{APP_TITLE} ({APP_AUTHOR})")
    parser.add_argument(
        "images", nargs="*",
        help="PNG/JPG-Dateien per Drag & Drop auf die EXE ziehen (ein Bild = ein Level).",
    )
    parser.add_argument(
        "--load", type=str,
        help="Lädt eine bestehende levels.txt-Datei direkt beim Start in den Editor.",
    )
    parser.add_argument(
        "--import-img", nargs="+", type=str,
        help="Konvertiert ein oder mehrere PNG/JPG-Levelbilder direkt in ein Paket.",
    )
    parser.add_argument(
        "--out", type=str, default=None,
        help="Zielordner für level_1.txt, level_2.txt usw. (Standard: Ordner des ersten Bildes).",
    )
    parser.add_argument(
        "--rows", type=int, default=14,
        help="Ziel-Höhe in ASCII-Zeilen beim Bild-Import (Standard: 14).",
    )
    parser.add_argument(
        "--header", action="store_true",
        help="Fügt Titel & Legende als Kommentarzeilen in die levels.txt ein.",
    )
    return parser.parse_args()


def import_images_to_levels(image_files: list[str], output_dir: str | None, rows: int,
                            include_header: bool = False) -> list[Path]:
    """Erstellt für jedes Bild eine eigene Datei: level_1.txt, level_2.txt usw."""
    if not HAS_PILLOW:
        raise RuntimeError("Pillow fehlt. Bitte beim EXE-Build mit 'pip install pillow' installieren.")
    if not image_files:
        raise ValueError("Es wurden keine Bilddateien übergeben.")

    valid_images = [Path(name).expanduser().resolve() for name in image_files]
    for image_path in valid_images:
        if image_path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            raise ValueError(f"Nicht unterstütztes Bildformat: {image_path.name}")
        if not image_path.is_file():
            raise FileNotFoundError(f"Bilddatei nicht gefunden: {image_path}")

    # Standardmäßig neben den gezogenen Bildern speichern. Bei --out kann ein
    # gemeinsamer Zielordner angegeben werden.
    if output_dir:
        output_path = Path(output_dir).expanduser()
        if output_path.suffix.lower() == ".txt":
            output_path = output_path.parent
        destination_dir = output_path.resolve()
    else:
        destination_dir = valid_images[0].parent
    destination_dir.mkdir(parents=True, exist_ok=True)

    created_files: list[Path] = []
    for index, image_path in enumerate(valid_images, start=1):
        grid = image_to_ascii_grid(image_path, target_rows=rows)
        destination = destination_dir / f"level_{index}.txt"

        lines: list[str] = []
        if include_header:
            lines.extend([
                f"# {APP_TITLE} - {APP_AUTHOR}",
                "# Einzelnes importiertes Level",
                "# Legende: " + ", ".join(
                    f"{char}={desc}" for char, desc in TILES.values()
                ),
                "",
            ])
        lines.extend("".join(row) for row in grid)
        destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
        created_files.append(destination)

    return created_files


if __name__ == "__main__":
    args = parse_args()
    dragged_images = args.images or []
    import_images = args.import_img or []
    all_images = import_images + dragged_images

    if all_images:
        try:
            output_files = import_images_to_levels(
                all_images, args.out, args.rows, args.header
            )
            print(f"\nFertig! {len(output_files)} separate Level-Datei(en) erstellt:")
            for output_path in output_files:
                print(f"  {output_path}")
            # Bei Drag & Drop bleibt das Fenster offen, damit die Erfolgsmeldung lesbar ist.
            if dragged_images and sys.stdin is not None and sys.stdin.isatty():
                input("\nEnter drücken zum Schließen...")
        except Exception as exc:
            print(f"\nFehler beim PNG-Import: {exc}")
            if dragged_images and sys.stdin is not None and sys.stdin.isatty():
                input("\nEnter drücken zum Schließen...")
            raise SystemExit(1)
    else:
        editor = LevelEditor()
        if args.load:
            editor.levels = parse_levels_txt(args.load)
            editor.status_msg = f"{len(editor.levels)} Level aus '{args.load}' geladen!"
        editor.run()
