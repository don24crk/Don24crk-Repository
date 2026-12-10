#!/usr/bin/env python3
"""Magic Video PNG JPG to MP4 Joiner (FFmpeg)
Coded by don24crk
Fügt PNG- und JPG-Bildsequenzen (sowie optionale Audiospur) per FFmpeg zu einer MP4-Videodatei zusammen – inkl. GUI & CLI auf Deutsch.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


APP_NAME = "Magic Video PNG JPG to MP4 Joiner (FFmpeg)"
APP_CREDIT = "Coded by don24crk | Basierend auf FFmpeg"
SUPPORTED_IMAGE_EXTS = (".png", ".jpg", ".jpeg")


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


def natural_sort_key(path_obj):
    """Sortiert Dateinamen natürlich (z. B. frame_2.png vor frame_10.png)."""
    parts = re.split(r"(\d+)", Path(path_obj).name.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def collect_images_from_sources(sources):
    """Sammelt alle PNG- und JPG-Dateien aus Ordnern oder Dateilisten in natürlicher Reihenfolge."""
    if not sources:
        return []
    if isinstance(sources, (str, os.PathLike)):
        items = [str(sources)]
    else:
        items = [str(s) for s in sources if s]

    collected = []
    seen = set()
    for item in items:
        p = Path(item).expanduser()
        candidates = []
        if p.is_dir():
            for child in sorted(p.iterdir(), key=natural_sort_key):
                if child.is_file() and child.suffix.lower() in SUPPORTED_IMAGE_EXTS:
                    candidates.append(child)
        elif p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_EXTS:
            candidates.append(p)
        for c in candidates:
            key = str(c.resolve())
            if key not in seen:
                seen.add(key)
                collected.append(c.resolve())
    return collected


def join_images_to_mp4_ffmpeg(
    image_sources,
    output_mp4,
    fps=25.0,
    crf=18,
    preset="medium",
    audio_path=None,
    on_status=None,
    on_progress=None,
    cancel_event=None,
):
    """Fügt PNG/JPG-Bilder mithilfe von FFmpeg (concat demuxer + libx264 yuv420p) zu einer MP4-Datei zusammen."""
    emit_status = on_status or (lambda _m: None)
    emit_progress = on_progress or (lambda _p: None)

    images = collect_images_from_sources(image_sources)
    if not images:
        raise FileNotFoundError("Keine gültigen PNG- oder JPG-Bilder gefunden.")

    fps_val = float(fps)
    if fps_val <= 0:
        raise ValueError("FPS muss größer als 0 sein.")

    dst = Path(output_mp4).expanduser().resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = resolve_ffmpeg()

    frame_duration = 1.0 / fps_val
    total_frames = len(images)

    fd, concat_txt = tempfile.mkstemp(prefix="magic_img_join_", suffix=".txt")
    os.close(fd)
    try:
        with open(concat_txt, "w", encoding="utf-8") as f:
            for img_path in images:
                escaped = str(img_path).replace("\\", "/").replace("'", "'\\''")
                f.write(f"file '{escaped}'\n")
                f.write(f"duration {frame_duration:.8f}\n")
            last_escaped = str(images[-1]).replace("\\", "/").replace("'", "'\\''")
            f.write(f"file '{last_escaped}'\n")

        # Sicherstellen, dass Breite & Höhe gerade Zahlen sind (für yuv420p erforderlich)
        vf_filter = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", concat_txt,
        ]

        has_audio = bool(audio_path and Path(audio_path).expanduser().is_file())
        if has_audio:
            cmd.extend(["-i", str(Path(audio_path).expanduser().resolve())])

        cmd.extend([
            "-vf", vf_filter,
            "-r", f"{fps_val}",
            "-c:v", "libx264",
            "-preset", str(preset),
            "-crf", str(max(0, min(51, int(crf)))),
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
        ])

        if has_audio:
            cmd.extend(["-c:a", "aac", "-b:a", "192k", "-shortest"])

        cmd.extend(["-progress", "pipe:1", "-nostats", str(dst)])

        emit_status(f"Verbinde {total_frames} PNG/JPG-Bilder bei {fps_val:.2f} FPS zu MP4...")
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        encoded_frames = 0
        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if cancel_event is not None and cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    return {"status": "cancelled", "output_path": str(dst)}

                line = raw_line.strip()
                if line.startswith("frame="):
                    val = line.split("=", 1)[1].strip()
                    if val.isdigit():
                        encoded_frames = int(val)
                        emit_progress(min(99.5, encoded_frames * 100.0 / max(1, total_frames)))
                        if encoded_frames % 50 == 0:
                            emit_status(f"{encoded_frames} / {total_frames} Einzelbilder kodiert...")

            stderr_text = proc.stderr.read() if proc.stderr else ""
            ret = proc.wait()
            if ret != 0:
                raise RuntimeError(f"FFmpeg-Fehler (Code {ret}): {stderr_text.strip()[-400:]}")
        finally:
            if proc.poll() is None:
                proc.kill()

        emit_progress(100.0)
        emit_status(f"Fertig! MP4 gespeichert unter: {dst}")
        return {
            "status": "done",
            "output_path": str(dst),
            "frames": total_frames,
            "fps": fps_val,
            "audio_included": has_audio,
        }
    finally:
        if os.path.exists(concat_txt):
            try:
                os.remove(concat_txt)
            except OSError:
                pass


def launch_gui():
    """Startet die deutsche Tkinter-Desktop-Oberfläche."""
    root = tk.Tk()
    root.title(f"{APP_NAME} — Coded by don24crk")
    root.geometry("760x480")
    root.minsize(680, 430)

    dst_var = tk.StringVar()
    audio_var = tk.StringVar()
    fps_var = tk.StringVar(value="25")
    crf_var = tk.IntVar(value=18)
    preset_var = tk.StringVar(value="medium")
    status_var = tk.StringVar(value="Bereit. Füge PNG- oder JPG-Bilder hinzu und wähle die Ziel-MP4-Datei. (Coded by don24crk)")
    progress_var = tk.DoubleVar(value=0.0)
    cancel_evt = threading.Event()
    image_list = []

    def update_summary():
        summary_var.set(f"{len(image_list)} PNG/JPG-Bild(er) in der Warteschlange")

    def add_images():
        paths = filedialog.askopenfilenames(
            title="PNG- oder JPG-Bilder auswählen",
            filetypes=[("Bilder (PNG / JPG)", "*.png *.jpg *.jpeg"), ("Alle Dateien", "*.*")],
        )
        if paths:
            for p in collect_images_from_sources(paths):
                s = str(p)
                if s not in image_list:
                    image_list.append(s)
                    listbox.insert(tk.END, s)
            if not dst_var.get() and image_list:
                first_p = Path(image_list[0])
                dst_var.set(str(first_p.parent / f"{first_p.parent.name}_joined.mp4"))
            update_summary()

    def add_folder():
        folder = filedialog.askdirectory(title="Ordner mit PNG/JPG-Bildern auswählen")
        if folder:
            for p in collect_images_from_sources(folder):
                s = str(p)
                if s not in image_list:
                    image_list.append(s)
                    listbox.insert(tk.END, s)
            if not dst_var.get():
                f_path = Path(folder)
                dst_var.set(str(f_path.parent / f"{f_path.name}_joined.mp4"))
            update_summary()

    def clear_images():
        image_list.clear()
        listbox.delete(0, tk.END)
        update_summary()

    def browse_dst():
        path = filedialog.asksaveasfilename(
            title="Ziel-MP4-Datei speichern",
            defaultextension=".mp4",
            filetypes=[("MP4-Video", "*.mp4")],
        )
        if path:
            dst_var.set(path)

    def browse_audio():
        path = filedialog.askopenfilename(
            title="Optionale Audiospur auswählen",
            filetypes=[("Audiodateien", "*.mp3 *.wav *.aac *.m4a *.flac *.ogg *.opus"), ("Alle Dateien", "*.*")],
        )
        if path:
            audio_var.set(path)

    def start_job():
        if not image_list:
            messagebox.showwarning(APP_NAME, "Bitte füge zuerst mindestens ein PNG- oder JPG-Bild hinzu.")
            return
        if not dst_var.get():
            messagebox.showwarning(APP_NAME, "Bitte wähle einen Speicherort für die MP4-Datei aus.")
            return
        cancel_evt.clear()
        progress_var.set(0.0)
        status_var.set("Erstelle MP4-Video mit FFmpeg...")
        imgs_snapshot = list(image_list)

        def worker():
            try:
                fps_val = float(fps_var.get().strip().replace(",", ".") or "25")
                res = join_images_to_mp4_ffmpeg(
                    imgs_snapshot,
                    dst_var.get(),
                    fps=fps_val,
                    crf=crf_var.get(),
                    preset=preset_var.get(),
                    audio_path=audio_var.get().strip() or None,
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
                        f"Fertig: {res['output_path']} ({res['frames']} Bilder @ {res['fps']:.2f} FPS)",
                    )
            except Exception as exc:
                root.after(0, status_var.set, f"Fehler: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    pad = {"padx": 10, "pady": 5}
    root.columnconfigure(1, weight=1)

    list_frame = ttk.LabelFrame(root, text="PNG / JPG Bildsequenz (in Reihenfolge)")
    list_frame.grid(row=0, column=0, columnspan=3, sticky="nsew", padx=10, pady=6)
    list_frame.columnconfigure(0, weight=1)
    list_frame.rowconfigure(1, weight=1)
    root.rowconfigure(0, weight=1)

    summary_var = tk.StringVar(value="0 PNG/JPG-Bild(er) in der Warteschlange")
    ttk.Label(list_frame, textvariable=summary_var).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 2))
    listbox = tk.Listbox(list_frame, height=6)
    listbox.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=4)

    btns = ttk.Frame(list_frame)
    btns.grid(row=1, column=1, sticky="ns", padx=(4, 8), pady=4)
    ttk.Button(btns, text="Bilder hinzufügen…", command=add_images).pack(fill="x", pady=2)
    ttk.Button(btns, text="Ordner hinzufügen…", command=add_folder).pack(fill="x", pady=2)
    ttk.Button(btns, text="Liste leeren", command=clear_images).pack(fill="x", pady=2)

    ttk.Label(root, text="Optionale Audiospur:").grid(row=1, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=audio_var).grid(row=1, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Audio wählen", command=browse_audio).grid(row=1, column=2, **pad)

    ttk.Label(root, text="Ziel-MP4-Datei:").grid(row=2, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=dst_var).grid(row=2, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Speichern unter", command=browse_dst).grid(row=2, column=2, **pad)

    opts = ttk.Frame(root)
    opts.grid(row=3, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Label(opts, text="Bildrate (FPS):").pack(side="left")
    ttk.Entry(opts, textvariable=fps_var, width=8).pack(side="left", padx=(4, 16))
    ttk.Label(opts, text="Qualität (CRF 0-51, 18=hoch):").pack(side="left")
    ttk.Spinbox(opts, from_=0, to=51, textvariable=crf_var, width=5).pack(side="left", padx=(4, 16))
    ttk.Label(opts, text="Encoder-Preset:").pack(side="left")
    ttk.Combobox(
        opts,
        textvariable=preset_var,
        values=("ultrafast", "veryfast", "fast", "medium", "slow"),
        state="readonly",
        width=10,
    ).pack(side="left", padx=(4, 0))

    ctrl = ttk.Frame(root)
    ctrl.grid(row=4, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Button(ctrl, text="PNG / JPG zu MP4 zusammenfügen", command=start_job).pack(side="left")
    ttk.Button(ctrl, text="Abbrechen", command=cancel_evt.set).pack(side="left", padx=(8, 12))
    ttk.Progressbar(ctrl, variable=progress_var, maximum=100.0).pack(side="left", fill="x", expand=True)

    ttk.Label(root, textvariable=status_var, wraplength=730).grid(row=5, column=0, columnspan=3, sticky="w", **pad)
    ttk.Label(root, text=APP_CREDIT, foreground="#555555").grid(row=6, column=0, columnspan=3, sticky="e", padx=10, pady=(2, 8))

    root.mainloop()


def build_cli_parser():
    parser = argparse.ArgumentParser(
        prog="magic-video-png-jpg-to-mp4-joiner",
        description=f"{APP_NAME} — {APP_CREDIT}",
    )
    sub = parser.add_subparsers(dest="command")

    p_gui = sub.add_parser("gui", help="Startet die grafische Benutzeroberfläche.")
    p_gui.set_defaults(func=lambda _a: (launch_gui(), 0)[1])

    p_join = sub.add_parser("join", help="Fügt PNG/JPG-Bilder zu einer MP4-Datei zusammen.")
    p_join.add_argument("inputs", nargs="+", help="Ordner oder Pfade zu PNG/JPG-Bildern.")
    p_join.add_argument("-o", "--output", required=True, help="Pfad zur Ziel-MP4-Datei.")
    p_join.add_argument("--fps", type=float, default=25.0, help="Ziel-FPS (Standard: 25).")
    p_join.add_argument("--crf", type=int, default=18, help="H.264 CRF-Qualität (0-51, Standard: 18).")
    p_join.add_argument("--preset", default="medium", help="x264-Preset (Standard: medium).")
    p_join.add_argument("-a", "--audio", default=None, help="Optionale Audiodatei zum Einbetten.")
    p_join.set_defaults(func=cmd_join)

    return parser


def cmd_join(args):
    res = join_images_to_mp4_ffmpeg(
        args.inputs,
        args.output,
        fps=args.fps,
        crf=args.crf,
        preset=args.preset,
        audio_path=args.audio,
        on_status=lambda m: print(f"[Status] {m}"),
    )
    print(f"Gespeichert: {res['output_path']} ({res['frames']} Bilder @ {res['fps']:.2f} FPS)")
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
