#!/usr/bin/env python3
"""Magic Video Audio to MP4 Joiner (FFmpeg)
Coded by don24crk
Fügt eine Videodatei und eine Audiodatei per FFmpeg zu einer MP4-Datei zusammen (wahlweise verlustfrei per Stream-Copy oder mit Re-Encoding) – inkl. GUI & CLI auf Deutsch.
"""

import argparse
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


APP_NAME = "Magic Video Audio to MP4 Joiner (FFmpeg)"
APP_CREDIT = "Coded by don24crk | Basierend auf FFmpeg"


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


def get_media_duration_ms(media_path):
    """Ermittelt die Dauer einer Medien- oder Audiodatei in Millisekunden über ffprobe."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return 0
    try:
        res = subprocess.run(
            [
                ffprobe,
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            text=True,
        )
        val = res.stdout.strip()
        if val and val != "N/A":
            return int(float(val) * 1000.0)
    except Exception:
        pass
    return 0


def join_video_audio_to_mp4_ffmpeg(
    video_path,
    audio_path,
    output_mp4,
    video_mode="copy",
    audio_mode="aac",
    audio_bitrate="192k",
    shortest=True,
    replace_existing_audio=True,
    audio_offset_sec=0.0,
    on_status=None,
    on_progress=None,
    cancel_event=None,
):
    """Verbindet Video und Audio mithilfe von FFmpeg zu einer MP4-Datei."""
    emit_status = on_status or (lambda _m: None)
    emit_progress = on_progress or (lambda _p: None)

    v_src = Path(video_path).expanduser().resolve()
    a_src = Path(audio_path).expanduser().resolve()
    if not v_src.is_file():
        raise FileNotFoundError(f"Videodatei nicht gefunden: {v_src}")
    if not a_src.is_file():
        raise FileNotFoundError(f"Audiodatei nicht gefunden: {a_src}")

    dst = Path(output_mp4).expanduser().resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = resolve_ffmpeg()

    v_dur_ms = get_media_duration_ms(v_src)
    a_dur_ms = get_media_duration_ms(a_src)
    if shortest and v_dur_ms > 0 and a_dur_ms > 0:
        total_ms = min(v_dur_ms, a_dur_ms)
    else:
        total_ms = max(v_dur_ms, a_dur_ms)

    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(v_src)]

    offset_val = float(audio_offset_sec or 0.0)
    if abs(offset_val) > 1e-4:
        cmd.extend(["-itsoffset", f"{offset_val:.3f}"])
    cmd.extend(["-i", str(a_src)])

    cmd.extend(["-map", "0:v:0", "-map", "1:a:0"])
    if not replace_existing_audio:
        cmd.extend(["-map", "0:a?"])

    if video_mode == "copy":
        cmd.extend(["-c:v", "copy"])
    else:
        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"])

    if audio_mode == "copy":
        cmd.extend(["-c:a", "copy"])
    else:
        cmd.extend(["-c:a", "aac", "-b:a", str(audio_bitrate)])

    if shortest:
        cmd.append("-shortest")

    cmd.extend(["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(dst)])

    emit_status(f"Verbinde Video ({v_src.name}) und Audio ({a_src.name}) zu MP4...")
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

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
            if line.startswith("out_time_ms="):
                val = line.split("=", 1)[1].strip()
                if val.isdigit() and total_ms > 0:
                    cur_ms = int(val) / 1000.0
                    emit_progress(min(99.5, cur_ms * 100.0 / total_ms))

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
        "video_mode": video_mode,
        "audio_mode": audio_mode,
    }


def launch_gui():
    """Startet die deutsche Tkinter-Desktop-Oberfläche."""
    root = tk.Tk()
    root.title(f"{APP_NAME} — Coded by don24crk")
    root.geometry("760x450")
    root.minsize(680, 410)

    vid_var = tk.StringVar()
    aud_var = tk.StringVar()
    dst_var = tk.StringVar()
    vmode_var = tk.StringVar(value="copy")
    amode_var = tk.StringVar(value="aac")
    bitrate_var = tk.StringVar(value="192k")
    offset_var = tk.StringVar(value="0.0")
    shortest_var = tk.BooleanVar(value=True)
    replace_var = tk.BooleanVar(value=True)
    status_var = tk.StringVar(value="Bereit. Wähle Video, Audiodatei und Ziel-MP4 aus. (Coded by don24crk)")
    progress_var = tk.DoubleVar(value=0.0)
    cancel_evt = threading.Event()

    def browse_vid():
        path = filedialog.askopenfilename(
            title="Videodatei auswählen",
            filetypes=[
                ("Videodateien", "*.mp4 *.mkv *.avi *.mov *.webm *.wmv *.m4v"),
                ("Alle Dateien", "*.*"),
            ],
        )
        if path:
            vid_var.set(path)
            p = Path(path)
            dst_var.set(str(p.with_name(f"{p.stem}_mit_audio.mp4")))

    def browse_aud():
        path = filedialog.askopenfilename(
            title="Audiodatei auswählen",
            filetypes=[
                ("Audiodateien", "*.mp3 *.wav *.aac *.m4a *.flac *.ogg *.opus *.ac3"),
                ("Alle Dateien", "*.*"),
            ],
        )
        if path:
            aud_var.set(path)

    def browse_dst():
        path = filedialog.asksaveasfilename(
            title="Ziel-MP4-Datei speichern",
            defaultextension=".mp4",
            filetypes=[("MP4-Video", "*.mp4")],
        )
        if path:
            dst_var.set(path)

    def start_job():
        if not vid_var.get() or not aud_var.get() or not dst_var.get():
            messagebox.showwarning(APP_NAME, "Bitte wähle Video-, Audio- und Ziel-MP4-Datei aus.")
            return
        cancel_evt.clear()
        progress_var.set(0.0)
        status_var.set("Füge Video und Audio mit FFmpeg zusammen...")

        def worker():
            try:
                off_val = float(offset_var.get().strip().replace(",", ".") or "0.0")
                res = join_video_audio_to_mp4_ffmpeg(
                    vid_var.get(),
                    aud_var.get(),
                    dst_var.get(),
                    video_mode=vmode_var.get(),
                    audio_mode=amode_var.get(),
                    audio_bitrate=bitrate_var.get(),
                    shortest=shortest_var.get(),
                    replace_existing_audio=replace_var.get(),
                    audio_offset_sec=off_val,
                    on_status=lambda m: root.after(0, status_var.set, m),
                    on_progress=lambda p: root.after(0, progress_var.set, p),
                    cancel_event=cancel_evt,
                )
                if res.get("status") == "cancelled":
                    root.after(0, status_var.set, "Vorgang abgebrochen.")
                else:
                    root.after(0, status_var.set, f"Fertig: {res['output_path']}")
            except Exception as exc:
                root.after(0, status_var.set, f"Fehler: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    pad = {"padx": 10, "pady": 6}
    root.columnconfigure(1, weight=1)

    ttk.Label(root, text="Eingabevideo:").grid(row=0, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=vid_var).grid(row=0, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Video wählen", command=browse_vid).grid(row=0, column=2, **pad)

    ttk.Label(root, text="Eingabeaudio:").grid(row=1, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=aud_var).grid(row=1, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Audio wählen", command=browse_aud).grid(row=1, column=2, **pad)

    ttk.Label(root, text="Ziel-MP4-Datei:").grid(row=2, column=0, sticky="w", **pad)
    ttk.Entry(root, textvariable=dst_var).grid(row=2, column=1, sticky="ew", **pad)
    ttk.Button(root, text="Speichern unter", command=browse_dst).grid(row=2, column=2, **pad)

    opts = ttk.LabelFrame(root, text="FFmpeg-Muxing- & Codec-Einstellungen")
    opts.grid(row=3, column=0, columnspan=3, sticky="ew", padx=10, pady=8)

    r1 = ttk.Frame(opts)
    r1.pack(fill="x", padx=8, pady=6)
    ttk.Label(r1, text="Video-Modus:").pack(side="left")
    ttk.Combobox(r1, textvariable=vmode_var, values=("copy", "libx264"), state="readonly", width=10).pack(side="left", padx=(4, 16))
    ttk.Label(r1, text="Audio-Codec:").pack(side="left")
    ttk.Combobox(r1, textvariable=amode_var, values=("aac", "copy"), state="readonly", width=8).pack(side="left", padx=(4, 16))
    ttk.Label(r1, text="Audio-Bitrate:").pack(side="left")
    ttk.Combobox(r1, textvariable=bitrate_var, values=("128k", "192k", "256k", "320k"), state="readonly", width=8).pack(side="left", padx=(4, 0))

    r2 = ttk.Frame(opts)
    r2.pack(fill="x", padx=8, pady=(0, 6))
    ttk.Label(r2, text="Audio-Versatz (Sek.):").pack(side="left")
    ttk.Entry(r2, textvariable=offset_var, width=8).pack(side="left", padx=(4, 16))
    ttk.Checkbutton(r2, text="Auf kürzere Spur begrenzen (-shortest)", variable=shortest_var).pack(side="left", padx=(0, 12))
    ttk.Checkbutton(r2, text="Alte Tonspur ersetzen", variable=replace_var).pack(side="left")

    ctrl = ttk.Frame(root)
    ctrl.grid(row=4, column=0, columnspan=3, sticky="ew", **pad)
    ttk.Button(ctrl, text="Video & Audio zu MP4 verbinden", command=start_job).pack(side="left")
    ttk.Button(ctrl, text="Abbrechen", command=cancel_evt.set).pack(side="left", padx=(8, 12))
    ttk.Progressbar(ctrl, variable=progress_var, maximum=100.0).pack(side="left", fill="x", expand=True)

    ttk.Label(root, textvariable=status_var, wraplength=730).grid(row=5, column=0, columnspan=3, sticky="w", **pad)
    ttk.Label(root, text=APP_CREDIT, foreground="#555555").grid(row=6, column=0, columnspan=3, sticky="e", padx=10, pady=(4, 8))

    root.mainloop()


def build_cli_parser():
    parser = argparse.ArgumentParser(
        prog="magic-video-audio-to-mp4-joiner",
        description=f"{APP_NAME} — {APP_CREDIT}",
    )
    sub = parser.add_subparsers(dest="command")

    p_gui = sub.add_parser("gui", help="Startet die grafische Benutzeroberfläche.")
    p_gui.set_defaults(func=lambda _a: (launch_gui(), 0)[1])

    p_join = sub.add_parser("join", help="Verbindet eine Video- und eine Audiodatei zu einer MP4-Datei.")
    p_join.add_argument("video", help="Pfad zur Eingabevideodatei.")
    p_join.add_argument("audio", help="Pfad zur Eingabeaudiodatei.")
    p_join.add_argument("-o", "--output", required=True, help="Pfad zur Ziel-MP4-Datei.")
    p_join.add_argument("--video-mode", choices=("copy", "libx264"), default="copy", help="Video-Modus (copy oder libx264).")
    p_join.add_argument("--audio-mode", choices=("aac", "copy"), default="aac", help="Audio-Codec (aac oder copy).")
    p_join.add_argument("--bitrate", default="192k", help="Audio-Bitrate bei AAC (Standard: 192k).")
    p_join.add_argument("--offset", type=float, default=0.0, help="Audio-Versatz in Sekunden (positiv oder negativ).")
    p_join.add_argument("--no-shortest", action="store_true", help="Nicht auf die kürzere Spur begrenzen.")
    p_join.add_argument("--keep-original-audio", action="store_true", help="Vorhandene Tonspur des Videos zusätzlich behalten.")
    p_join.set_defaults(func=cmd_join)

    return parser


def cmd_join(args):
    res = join_video_audio_to_mp4_ffmpeg(
        args.video,
        args.audio,
        args.output,
        video_mode=args.video_mode,
        audio_mode=args.audio_mode,
        audio_bitrate=args.bitrate,
        shortest=not args.no_shortest,
        replace_existing_audio=not args.keep_original_audio,
        audio_offset_sec=args.offset,
        on_status=lambda m: print(f"[Status] {m}"),
    )
    print(f"Gespeichert: {res['output_path']} (Video: {res['video_mode']}, Audio: {res['audio_mode']})")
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
