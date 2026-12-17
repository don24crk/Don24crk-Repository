import argparse
import math
import sys
from collections import Counter
from pathlib import Path
from PIL import Image, ImageSequence

SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def detect_background_color(rgba: Image.Image) -> tuple[int, int, int, int] | None:
    """Prüft, ob das Bild Transparenz nutzt oder eine einfarbige Hintergrundfarbe hat."""
    extrema = rgba.getextrema()
    # Wenn echte Transparenz vorhanden ist, brauchen wir keine Farb-Erkennung
    if extrema[3][0] < 250:
        return None

    # Ecken des Bildes prüfen, um die Hintergrundfarbe zu ermitteln
    w, h = rgba.size
    corners = [
        rgba.getpixel((0, 0)),
        rgba.getpixel((w - 1, 0)),
        rgba.getpixel((0, h - 1)),
        rgba.getpixel((w - 1, h - 1)),
    ]
    most_common, count = Counter(corners).most_common(1)[0]
    if count >= 2:
        return most_common
    return None


def is_empty_tile(tile: Image.Image, bg_color: tuple[int, int, int, int] | None, tolerance: int = 15) -> bool:
    """Prüft, ob ein ausgeschnittenes Tile komplett leer ist."""
    extrema = tile.getextrema()
    if extrema[3][1] == 0:
        return True

    if bg_color is not None:
        for r, g, b, a in tile.getdata():
            if a > 10 and (
                abs(r - bg_color[0]) > tolerance
                or abs(g - bg_color[1]) > tolerance
                or abs(b - bg_color[2]) > tolerance
            ):
                return False
        return True
    return False


def save_frame(tile: Image.Image, out_path: Path, out_format: str) -> None:
    """Speichert einen Frame im gewünschten Format."""
    if out_format in ("jpg", "jpeg"):
        bg = Image.new("RGB", tile.size, (255, 255, 255))
        bg.paste(tile, mask=tile.split()[3])
        bg.save(out_path, quality=95)
    else:
        tile.save(out_path)


def extract_animated_frames(img: Image.Image, output_dir: Path, base_name: str, out_format: str) -> int:
    """Extrahiert alle Einzelbilder aus animierten GIFs oder WebPs."""
    count = 0
    for idx, frame in enumerate(ImageSequence.Iterator(img)):
        frame_rgba = frame.convert("RGBA")
        out_path = output_dir / f"{base_name}_frame_{idx:04d}.{out_format}"
        save_frame(frame_rgba, out_path, out_format)
        count += 1
    return count


def find_sprite_islands(
    rgba: Image.Image, bg_color: tuple[int, int, int, int] | None, tolerance: int = 15, min_size: int = 4
) -> list[tuple[int, int, int, int]]:
    """Sucht zusammenhängende Pixel-Inseln (Sprites) im Bild."""
    width, height = rgba.size
    pixels = rgba.load()

    def is_foreground(x: int, y: int) -> bool:
        r, g, b, a = pixels[x, y]
        if a <= 10:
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
            if (x, y) not in visited and is_foreground(x, y):
                min_x, max_x = x, x
                min_y, max_y = y, y
                stack = [(x, y)]
                visited.add((x, y))

                while stack:
                    cx, cy = stack.pop()
                    if cx < min_x: min_x = cx
                    if cx > max_x: max_x = cx
                    if cy < min_y: min_y = cy
                    if cy > max_y: max_y = cy

                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < width and 0 <= ny < height:
                                if (nx, ny) not in visited and is_foreground(nx, ny):
                                    visited.add((nx, ny))
                                    stack.append((nx, ny))

                if (max_x - min_x + 1) >= min_size and (max_y - min_y + 1) >= min_size:
                    boxes.append((min_x, min_y, max_x + 1, max_y + 1))

    # Sortieren nach Zeilen (von oben nach unten, links nach rechts)
    if boxes:
        avg_h = sum(b[3] - b[1] for b in boxes) / len(boxes)
        row_snap = max(1, int(avg_h * 0.5))
        boxes.sort(key=lambda b: (b[1] // row_snap, b[0]))

    return boxes


def guess_tile_size(width: int, height: int) -> tuple[int, int]:
    """Ermittelt automatisch eine passende Tile-Größe für dichte Tilesets ohne Ränder."""
    gcd = math.gcd(width, height)
    # Typische Standard-Tile-Größen bevorzugen, falls sie sauber aufgehen
    for size in (32, 16, 64, 48, 24, 128, 8):
        if width % size == 0 and height % size == 0:
            if (width // size) >= 2 or (height // size) >= 2:
                return size, size

    # Fallback über den größten gemeinsamen Teiler
    if 8 <= gcd <= 256 and (width // gcd >= 2 or height // gcd >= 2):
        return gcd, gcd

    # Notfall-Fallback: 8x8 Raster
    return max(8, width // 8), max(8, height // 8)


def auto_slice_sheet(img: Image.Image, output_dir: Path, base_name: str, out_format: str) -> tuple[str, int]:
    """Entscheidet vollautomatisch zwischen Sprite-Erkennung und Tileset-Raster."""
    rgba = img.convert("RGBA")
    width, height = rgba.size
    bg_color = detect_background_color(rgba)

    # 1. Versuch: Freistehende Sprites / getrennte Tiles erkennen
    boxes = find_sprite_islands(rgba, bg_color)

    # Prüfen, ob das gesamte Bild als ein einziger großer Block erkannt wurde (typisches dichtes Tileset)
    is_single_solid_block = (
        len(boxes) == 1
        and (boxes[0][2] - boxes[0][0]) >= width * 0.9
        and (boxes[0][3] - boxes[0][1]) >= height * 0.9
    )

    if len(boxes) > 1 and not is_single_solid_block:
        for idx, box in enumerate(boxes):
            tile = rgba.crop(box)
            out_path = output_dir / f"{base_name}_sprite_{idx:04d}.{out_format}"
            save_frame(tile, out_path, out_format)
        return "SPRITE-AUTO", len(boxes)

    # 2. Versuch: Dichtes Tileset automatisch in ein Raster zerlegen
    tile_w, tile_h = guess_tile_size(width, height)
    count = 0
    row = 0

    for y in range(0, height - tile_h + 1, tile_h):
        col = 0
        for x in range(0, width - tile_w + 1, tile_w):
            tile = rgba.crop((x, y, x + tile_w, y + tile_h))
            if not is_empty_tile(tile, bg_color):
                out_path = output_dir / f"{base_name}_tile_r{row:03d}_c{col:03d}.{out_format}"
                save_frame(tile, out_path, out_format)
                count += 1
            col += 1
        row += 1

    return f"TILESET-AUTO ({tile_w}x{tile_h}px)", count


def process_file(file_path: Path, output_root: Path, out_format: str) -> None:
    if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return

    base_name = file_path.stem
    target_dir = output_root / base_name
    target_dir.mkdir(parents=True, exist_ok=True)

    try:
        with Image.open(file_path) as img:
            is_animated = getattr(img, "is_animated", False) and img.n_frames > 1

            if is_animated:
                count = extract_animated_frames(img, target_dir, base_name, out_format)
                print(f"[ANIMATION]    {file_path.name} -> {count} Frames")
            else:
                mode, count = auto_slice_sheet(img, target_dir, base_name, out_format)
                print(f"[{mode}] {file_path.name} -> {count} Frames")

    except Exception as e:
        print(f"[FEHLER] {file_path.name}: {e}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(
        description="Vollautomatischer Sprite Sheet & Tileset Cutter (PNG, JPG, JPEG, WEBP, BMP, GIF)"
    )
    parser.add_argument("inputs", nargs="+", help="Bilddateien oder Ordner (unterstützt Drag & Drop)")
    parser.add_argument("-o", "--output", default=None, help="Zielordner (Standard: 'output_frames' neben der Datei)")
    parser.add_argument("-f", "--format", default="png", choices=["png", "webp", "jpg", "bmp"], help="Ausgabeformat (Standard: png)")

    args = parser.parse_args()

    for raw_input in args.inputs:
        input_path = Path(raw_input).resolve()
        if not input_path.exists():
            print(f"[ÜBERSPRUNGEN] Pfad nicht gefunden: {input_path}", file=sys.stderr)
            continue

        # Zielordner automatisch neben der Eingabedatei anlegen, falls nicht angegeben
        output_root = Path(args.output) if args.output else input_path.parent / "output_frames"

        if input_path.is_file():
            process_file(input_path, output_root, args.format)
        elif input_path.is_dir():
            files = [f for f in input_path.iterdir() if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS]
            if not files:
                print(f"[INFO] Keine unterstützten Bilder in '{input_path.name}' gefunden.")
                continue
            for file in files:
                process_file(file, output_root, args.format)


if __name__ == "__main__":
    main()
