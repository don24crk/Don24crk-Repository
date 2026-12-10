#!/usr/bin/env python3
"""Magics Video to PNG JPG Extractor (FFmpeg)
Coded by don24crk
Extrahiert Einzelbilder (PNG / JPG) aus Videos mithilfe von FFmpeg – inkl. GUI & CLI auf Deutsch.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


APP_NAME = "Magics Video to PNG JPG Extractor (FFmpeg)"
APP_CREDIT = "Coded by don24crk | Basierend auf FFmpeg"
SUPPORTED_FORMATS = ("png", "jpg")


def resolve_ffmpeg():
    """Findet die FFmpeg-Programmdatei im System-PATH oder über Umgebungsvariable."""
    env_path = os.environ.get("FFMPEG_PATH", "").strip()
    if env_path and Path(env_path).is_file():
        return str(Path(env_path).resolve())
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(
        "FFmpeg wurde nicht gefunden! Bitte installiere FFmpeg und füge es zum System-PATH hinzu "
        "oder setze die Umgebungsvariable FFMPEG_PATH."
    )


def probe_video_info(video_path):
    """Liest FPS, Dauer und Bildanzahl eines Videos über ffprobe aus."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"fps": 25.0, "duration": 0.0, "total_frames": 0}
    try:
        res = subprocess.run(
            [
                ffprobe,
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=r_frame_rate,nb_frames:format=duration",
                "-of", "default=noprint_wrappers=1",
                str(video_path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            text=True,
        )
        fps = 25.0
        duration = 0.0
        nb_frames = 0
        for line in res.stdout.splitlines():
            if line.startswith("r_frame_rate="):
                val = line.split("=", 1)[1].strip()
                if "/" in val:
                    num, den = val.split("/", 1)
                    if float(den) > 0:
                        fps = float(num) / float(den)
                elif val:
                    fps = float(val)
            elif line.startswith("duration="):
                val = line.split("=", 1)[1].strip()
                if val and val != "N/A":
                    duration = float(val)
            elif line.startswith("nb_frames="):
                val = line.split("=", 1)[1].strip()
                if val and val.isdigit():
                    nb_frames = int(val)
        if nb_frames <= 0 and duration > 0 and fps > 0:
            nb_frames = int(round(duration * fps))
        return {"fps": fps, "duration": duration, "total_frames": nb_frames}
    except Exception:
        return {"fps": 25.0, "duration": 0.0, "total_frames": 0}


def extract_frames_ffmpeg(
    source_video,
    output_dir,
    img_format="png",
    fps_override=None,
    jpg_quality=2,
    prefix="frame",
    digits=6,
    on_status=None,
    on_progress=None,
    cancel_event=None,
):
    """Extrahiert alle oder zeitlich abgetastete Einzelbilder aus einem Video via FFmpeg."""
    emit_status = on_status or (lambda _m: None)
    emit_progress = on_progress or (lambda _p: None)

    src = Path(source_video).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Eingabevideo nicht gefunden: {src}")

    fmt = img_format.lower().strip().lstrip(".")
    if fmt == "jpeg":
        fmt = "jpg"
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError(f"Nicht unterstütztes Bildformat: {img_format} (erlaubt: png, jpg)")

    out_folder = Path(output_dir).expanduser().resolve()
    out_folder.mkdir(parents=True, exist_ok=True)

    ffmpeg = resolve_ffmpeg()
    info = probe_video_info(src)
    total_frames = info.get("total_frames", 0)
    if fps_override and float(fps_override) > 0 and info.get("duration", 0) > 0:
        total_frames = max(1, int(round(info["duration"] * float(fps_override))))

    pattern = str(out_folder / f"{prefix}_%0{int(digits)}d.{fmt}")
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(src)]

    if fps_override and float(fps_override) > 0:
        cmd.extend(["-vf", f"fps={float(fps_override)}"])
    else:
        cmd.extend(["-vsync", "0"])

    if fmt == "jpg":
        q_val = max(1, min(31, int(jpg_quality)))
        cmd.extend(["-q:v", str(q_val)])

    cmd.extend(["-progress", "pipe:1", "-nostats", pattern])

    emit_status(f"Starte FFmpeg-Extraktion nach {fmt.upper()} in: {out_folder}")
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

    extracted_frames = 0
    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return {"status": "cancelled", "output_dir": str(out_folder), "frames": extracted_frames}

            line = raw_line.strip()
            if line.startswith("frame="):
                val = line.split("=", 1)[1].strip()
                if val.isdigit():
                    extracted_frames = int(val)
                    if total_frames > 0:
                        emit_progress(min(99.5, extracted_frames * 100.0 / total_frames))
                    if extracted_frames % 50 == 0:
                        emit_status(f"{extracted_frames} Bilder extrahiert...")

        stderr_text = proc.stderr.read() if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg-Fehler (Code {ret}): {stderr_text.strip()[-400:]}")
    finally:
        if proc.poll() is None:
            proc.kill()

    files = sorted(out_folder.glob(f"{prefix}_*.{fmt}"))
    emit_progress(100.0)
    emit_status(f"Fertig! {len(files)} {fmt.upper()}-Dateien gespeichert.")
    return {
        "status": "done",
        "output_dir": str(out_folder),
        "format": fmt,
        "frames": len(files),
    }


def launch_gui():
    """Startet die deutsche Tkinter-Desktop-Oberfläche."""
    root = tk.Tk()
    root.title(f"{APP_NAME} — Coded by don24crk")
    root.geometry("740x430")
    root.minsize(660, 390)

    src_var = tk.StringVar()
    dst_var = tk.StringVar()
    fmt_var = tk.StringVar(value="png")
    fps_var = tk.StringVar(value="")
    qual_var = tk.IntVar(value=2)
    prefix_var = tk.StringVar(value="frame")
    digits_var = tk.IntVar(value=6)
    status_var = tk.StringVar(value="Bereit. Wähle ein Video und einen Zielordner aus. (Coded by don24crk)")
    progress_var = tk.DoubleVar(value=0.0)
    cancel_evt = threading.Event()

    def browse_src():
        path = filedialog.askopenfilename(
            title="Video auswählen",
            filetypes=[
                ("Videodateien", "*.mp4 *.avi *.mov *.mkv *.wmv *.webm *.flv *.m4v"),
                ("Alle Dateien", "*.*"),
            ],
        )
        if path:
            src_var.set(path)
            p = Path(path)
            dst_var.set(str(p.parent / f"{p.stem}_frames"))

    def browse_dst():
        folder = filedialog.askdirectory(title="Zielordner für PNG/JPG-Einzelbilder auswählen")
        if folder:
            dst_var.set(folder)

    def start_job():
        if not src_var.get() or not dst_var.get():
            messagebox.showwarning(APP_NAME, "Bitte wähle sowohl ein Eingabevideo als auch einen Zielordner aus.")
            return
        cancel_evt.clear()
        progress_var.set(0.0)
        status_var.set("Extraktion läuft...")

        def worker():
            try:
                fps_txt = fps_var.get().strip().replace(",", ".")
                fps_val = float(fps_txt) if fps_txt else None
                res = extract_frames_ffmpeg(
                    src_var.get(),
                    dst_var.get(),
                    img_format=fmt_var.get(),
                    fps_override=fps_val,
                    jpg_quality=qual_var.get(),
                    prefix=prefix_var.get().strip() or "frame",
                    digits=max(3, min(10, int(digits_var.get()))),
                    on_status=lambda m: root.after(0, status_var.set, m),
                    on_progress=lambda p: root.after(0, progress_var.set, p),
                    cancel_event=cancel_evt,
                )
                if res.get("status") == "cancelled":
                    root.after(0, status_var.set, "Vorgang abgebrochen.")
                else:
                    root.after(
                        0,
                        status_var.set,
                        f"Fertig: {res['frames']} {res['format'].upper()}-Bilder gespeichert in {res['output_dir']}",
                    )
            except Exception as exc:
                root.after(0, status_var.set, f"Fehler: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    pad = {"padx": 10, "pady": 6}
    root.columnconfigure(1, weight=1)

    ttk.Label(root, text="Eingabevideo:").grid(row=0, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=src_var).grid(row=0, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Durchsuchen", command=browse_src).grid(row=0, column=2, **pad)

    ttk.Label(root, text="Zielordner:").grid(row=1, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=dst_var).grid(row=1, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Ordner wählen", command=browse_dst).grid(row=1, column=2, **pad)

    opts = ttk.LabelFrame(root, text="FFmpeg-Extraktions-Einstellungen")
    opts.grid(row=2, column=0, columnspan=3, sticky="ew", padx=10, pady=8)

    row1 = ttk.Frame(opts)
    row1.pack(fill="x", padx=8, pady=6)
    ttk.Label(row1, text="Ausgabeformat:").pack(side="left")
    ttk.Combobox(row1, textvariable=fmt_var, values=("png", "jpg"), state="readonly", width=8).pack(side="left", padx=(4, 16))
    ttk.Label(row1, text="FPS (leer = Original):").pack(side="left")
    ttk.Entry(row1, textvariable=fps_var, width=8).pack(side="left", padx=(4, 16))
    ttk.Label(row1, text="JPG-Qualität (1=beste, 31=niedrig):").pack(side="left")
    ttk.Spinbox(row1, from_=1, to=31, textvariable=qual_var, width=5).pack(side="left", padx=(4, 0))

    row2 = ttk.Frame(opts)
    row2.pack(fill="x", padx=8, pady=(0, 6))
    ttk.Label(row2, text="Dateipräfix:").pack(side="left")
    ttk.Entry(row2, textvariable=prefix_var, width=14).pack(side="left", padx=(4, 16))
    ttk.Label(row2, text="Stellenanzahl (Nummerierung):").pack(side="left")
    ttk.Spinbox(row2, from_=3, to=10, textvariable=digits_var, width=5).pack(side="left", padx=(4, 0))

    ctrl = ttk.Frame(root)
    ctrl.grid(row=3, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Button(ctrl, text="Video in PNG / JPG extrahieren", command=start_job).pack(side="left")
    ttk.Button(ctrl, text="Abbrechen", command=cancel_evt.set).pack(side="left", padx=(8, 12))
    ttk.Progressbar(ctrl, variable=progress_var, maximum=100.0).pack(side="left", fill="x", expand=True)

    ttk.Label(root, textvariable=status_var, wraplength=710).grid(row=4, column=0, columnspan=3, sticky="w", **pad)
    ttk.Label(root, text=APP_CREDIT, foreground="#555555").grid(row=5, column=0, columnspan=3, sticky="e", padx=10, pady=(4, 8))

    root.mainloop()


def build_cli_parser():
    parser = argparse.ArgumentParser(
        prog="magics-video-to-png-jpg-extractor",
        description=f"{APP_NAME} — {APP_CREDIT}",
    )
    sub = parser.add_subparsers(dest="command")

    p_gui = sub.add_parser("gui", help="Startet die grafische Benutzeroberfläche.")
    p_gui.set_defaults(func=lambda _a: (launch_gui(), 0)[1])

    p_ext = sub.add_parser("extract", help="Extrahiert Einzelbilder (PNG/JPG) aus einem Video.")
    p_ext.add_argument("input", help="Pfad zur Eingabevideodatei.")
    p_ext.add_argument("-o", "--output-dir", required=True, help="Zielordner für die extrahierten Bilder.")
    p_ext.add_argument("-f", "--format", choices=("png", "jpg"), default="png", help="Zielformat (png oder jpg).")
    p_ext.add_argument("--fps", type=float, default=None, help="Optionale Ziel-FPS (leer = alle Originalbilder).")
    p_ext.add_argument("-q", "--quality", type=int, default=2, help="JPG-Qualität 1..31 (1 = höchste Qualität).")
    p_ext.add_argument("--prefix", default="frame", help="Dateinamen-Präfix (Standard: frame).")
    p_ext.add_argument("--digits", type=int, default=6, help="Anzahl der Ziffern für die Nummerierung.")
    p_ext.set_defaults(func=cmd_extract)

    return parser


def cmd_extract(args):
    res = extract_frames_ffmpeg(
        args.input,
        args.output_dir,
        img_format=args.format,
        fps_override=args.fps,
        jpg_quality=args.quality,
        prefix=args.prefix,
        digits=args.digits,
        on_status=lambda m: print(f"[Status] {m}"),
    )
    print(f"Gespeichert: {res['frames']} {res['format'].upper()}-Dateien in {res['output_dir']}")
    return 0


def main(argv=None):
    parser = build_cli_parser()
    if argv is None and len(sys.argv) == 1:
        launch_gui()
        return 0
    args = parser.parse_args(argv)
    if not args.command:
        launch_gui()
        return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
