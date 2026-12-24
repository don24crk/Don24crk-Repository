#!/usr/bin/env python3
"""
don24crk magic audio voice synchron dubber
coded by don24crk

Einzeldatei-App (Python 3.12 + FFmpeg) mit CLI & Tkinter-GUI:
- Optionale Vocal-Isolation (Demucs)
- Auto-Segmentierung (faster-whisper)
- Dialog-Integration + Projekt speichern / speichern unter / beenden
- GUI mit Menüleiste, Segment-Editor & Audio-Vorschau pro Segment
- MP4 H.264 (avc1) Export mit libx264
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    import tkinter as tk

APP_NAME = "don24crk magic audio voice synchron dubber"
CODED_BY = "coded by don24crk"


@dataclass
class DialogSegment:
    id: int
    speaker: str
    start: float
    end: float
    text: str
    target_voice: str = "default_clone"
    dub_audio: str | None = None
    meta: dict[str, str] = field(default_factory=lambda: {"credit": CODED_BY})


@dataclass
class ProjectState:
    app: str = APP_NAME
    coded_by: str = CODED_BY
    source_video: str = ""
    output_video: str = ""
    bg_volume: float = 0.25
    ref_voice: str | None = None
    voice_cmd: str | None = None
    use_demucs: bool = False
    use_whisper: bool = False
    segments: list[DialogSegment] = field(default_factory=list)


class VoiceBackend(Protocol):
    def synthesize(
        self,
        text: str,
        speaker: str,
        target_voice: str,
        reference_wav: Path | None,
        out_wav: Path,
    ) -> None: ...


class FallbackToneBackend:
    def synthesize(
        self,
        text: str,
        speaker: str,
        target_voice: str,
        reference_wav: Path | None,
        out_wav: Path,
    ) -> None:
        _ = (text, speaker, target_voice, reference_wav)
        run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=48000:cl=mono",
                "-t",
                "1.0",
                "-c:a",
                "pcm_s16le",
                str(out_wav),
            ]
        )


class CommandVoiceBackend:
    def __init__(self, command_template: str) -> None:
        self.command_template = command_template

    def synthesize(
        self,
        text: str,
        speaker: str,
        target_voice: str,
        reference_wav: Path | None,
        out_wav: Path,
    ) -> None:
        cmd_str = self.command_template.format(
            text=text.replace('"', '\\"'),
            speaker=speaker,
            voice=target_voice,
            ref=str(reference_wav) if reference_wav else "",
            out=str(out_wav),
        )
        subprocess.run(cmd_str, shell=True, check=True)


def check_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise RuntimeError(
            "FFmpeg / FFprobe wurde nicht im PATH gefunden. Bitte FFmpeg installieren."
        )


def run_ffmpeg(args: list[str]) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    subprocess.run(cmd, check=True)


def probe_duration(media_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(res.stdout.strip())


def extract_audio(video_path: Path, out_wav: Path) -> None:
    run_ffmpeg(
        [
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ]
    )


def separate_stems_demucs(audio_wav: Path, work_dir: Path) -> tuple[Path, Path]:
    if shutil.which("demucs") is None:
        print("Hinweis: 'demucs' nicht gefunden — nutze Original-Audio als Hintergrund.")
        return audio_wav, audio_wav

    out_root = work_dir / "demucs_out"
    cmd = ["demucs", "--two-stems", "vocals", "-o", str(out_root), str(audio_wav)]
    subprocess.run(cmd, check=True)

    track_name = audio_wav.stem
    matches = list(out_root.rglob(track_name))
    if not matches:
        return audio_wav, audio_wav

    stem_dir = matches[0]
    vocals = stem_dir / "vocals.wav"
    no_vocals = stem_dir / "no_vocals.wav"
    return (
        vocals if vocals.exists() else audio_wav,
        no_vocals if no_vocals.exists() else audio_wav,
    )


def transcribe_with_faster_whisper(
    audio_wav: Path,
    language: str | None = None,
    model_size: str = "medium",
) -> list[DialogSegment]:
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper ist nicht installiert. Installiere es mit: pip install faster-whisper"
        ) from exc

    model = WhisperModel(model_size, device="auto", compute_type="auto")
    segments_iter, _ = model.transcribe(str(audio_wav), language=language, vad_filter=True)

    segments: list[DialogSegment] = []
    for idx, seg in enumerate(segments_iter, start=1):
        text = seg.text.strip()
        if not text:
            continue
        segments.append(
            DialogSegment(
                id=idx,
                speaker=f"SPEAKER_{(idx % 2) + 1:02d}",
                start=round(float(seg.start), 3),
                end=round(max(float(seg.end), float(seg.start) + 0.3), 3),
                text=text,
                target_voice="new_voice_01",
            )
        )
    return segments


def save_project(project: ProjectState, path: Path) -> Path:
    target = path if path.suffix.lower() == ".json" else path.with_suffix(".json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(asdict(project), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Projekt gespeichert: {target}")
    return target


def load_or_init_manifest(
    project_path: Path | None,
    video_path: Path,
    duration: float,
    auto_segments: list[DialogSegment] | None = None,
    output_video: Path | None = None,
    bg_volume: float = 0.25,
    ref_voice: Path | None = None,
    voice_cmd: str | None = None,
    use_demucs: bool = False,
    use_whisper: bool = False,
) -> ProjectState:
    if project_path and project_path.exists():
        data = json.loads(project_path.read_text(encoding="utf-8"))
        segments = [DialogSegment(**seg) for seg in data.get("segments", [])]
        if auto_segments:
            segments = auto_segments
        return ProjectState(
            app=data.get("app", APP_NAME),
            coded_by=data.get("coded_by", CODED_BY),
            source_video=str(video_path),
            output_video=data.get("output_video", str(output_video or "")),
            bg_volume=float(data.get("bg_volume", bg_volume)),
            ref_voice=data.get("ref_voice", str(ref_voice) if ref_voice else None),
            voice_cmd=data.get("voice_cmd", voice_cmd),
            use_demucs=bool(data.get("use_demucs", use_demucs)),
            use_whisper=bool(data.get("use_whisper", use_whisper)),
            segments=segments,
        )

    segments = auto_segments or [
        DialogSegment(
            id=1,
            speaker="SPEAKER_01",
            start=0.0,
            end=min(duration, 5.0),
            text="Automatischer Dialog-Platzhalter — bitte Transkript einfügen.",
            target_voice="new_voice_01",
        )
    ]
    return ProjectState(
        source_video=str(video_path),
        output_video=str(output_video or ""),
        bg_volume=bg_volume,
        ref_voice=str(ref_voice) if ref_voice else None,
        voice_cmd=voice_cmd,
        use_demucs=use_demucs,
        use_whisper=use_whisper,
        segments=segments,
    )


def dialog_and_project_menu(
    project: ProjectState,
    current_project_path: Path | None,
) -> tuple[ProjectState, Path | None, bool]:
    dirty = False
    path = current_project_path

    while True:
        print(f"\n=== {APP_NAME} ({CODED_BY}) ===")
        print(
            f"Projektdatei: {path if path else '(noch nicht gespeichert)'} | "
            f"Ungespeichert: {'Ja' if dirty else 'Nein'}"
        )
        print("[1] Dialoge bearbeiten")
        print("[2] Projekt speichern")
        print("[3] Projekt speichern unter")
        print("[4] Weiter zum Rendern / Export")
        print("[5] Beenden")

        choice = input("Auswahl: ").strip()
        if choice == "1":
            for seg in project.segments:
                print(
                    f"  [{seg.id}] {seg.start:.2f}s - {seg.end:.2f}s | "
                    f"{seg.speaker} -> {seg.target_voice}"
                )
                print(f"      Text: {seg.text}")
                raw = input("      Neu ('text | voice', Enter = behalten): ").strip()
                if raw:
                    if "|" in raw:
                        txt, voice = [p.strip() for p in raw.split("|", 1)]
                        seg.text = txt or seg.text
                        seg.target_voice = voice or seg.target_voice
                    else:
                        seg.text = raw
                    seg.meta["dialog_engine"] = f"{APP_NAME} ({CODED_BY})"
                    dirty = True
        elif choice == "2":
            if path is None:
                raw_path = input("Dateipfad für Projekt (z. B. projekt.json): ").strip()
                if not raw_path:
                    print("Abgebrochen.")
                    continue
                path = Path(raw_path)
            path = save_project(project, path)
            dirty = False
        elif choice == "3":
            raw_path = input("Neuer Dateipfad (z. B. projekt_v2.json): ").strip()
            if not raw_path:
                print("Abgebrochen.")
                continue
            path = save_project(project, Path(raw_path))
            dirty = False
        elif choice == "4":
            return project, path, False
        elif choice == "5":
            if dirty:
                ans = input(
                    "Ungespeicherte Änderungen vorhanden. Vorher speichern? [j/N]: "
                ).strip().lower()
                if ans in {"j", "ja", "y", "yes"}:
                    if path is None:
                        raw_path = input("Dateipfad (z. B. projekt.json): ").strip()
                        if raw_path:
                            path = save_project(project, Path(raw_path))
                    else:
                        path = save_project(project, path)
            return project, path, True
        else:
            print("Ungültige Auswahl.")


def build_atempo_filter(factor: float) -> str:
    if factor <= 0:
        return "atempo=1.0"
    filters: list[str] = []
    remaining = factor
    while remaining > 2.0:
        filters.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        filters.append("atempo=0.5")
        remaining /= 0.5
    filters.append(f"atempo={remaining:.4f}")
    return ",".join(filters)


def fit_segment_to_window(
    raw_wav: Path,
    fitted_wav: Path,
    target_duration: float,
    max_stretch: float = 1.35,
) -> None:
    current_dur = max(probe_duration(raw_wav), 0.05)
    ratio = current_dur / max(target_duration, 0.05)
    clamped_ratio = max(1.0 / max_stretch, min(max_stretch, ratio))
    tempo_filter = build_atempo_filter(clamped_ratio)

    run_ffmpeg(
        [
            "-i",
            str(raw_wav),
            "-af",
            f"{tempo_filter},apad=whole_dur={target_duration:.3f},atrim=0:{target_duration:.3f}",
            "-ar",
            "48000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(fitted_wav),
        ]
    )


def mix_dub_track(
    background_wav: Path,
    fitted_segments: list[tuple[DialogSegment, Path]],
    total_duration: float,
    out_mix_wav: Path,
    bg_volume: float = 0.25,
) -> None:
    inputs: list[str] = ["-i", str(background_wav)]
    filter_parts: list[str] = [
        f"[0:a]volume={bg_volume:.2f},apad=whole_dur={total_duration:.3f}[bg]"
    ]

    mix_labels: list[str] = ["[bg]"]
    for idx, (seg, seg_wav) in enumerate(fitted_segments, start=1):
        inputs.extend(["-i", str(seg_wav)])
        delay_ms = max(0, int(seg.start * 1000))
        label = f"[v{idx}]"
        filter_parts.append(
            f"[{idx}:a]adelay={delay_ms}|{delay_ms},apad=whole_dur={total_duration:.3f}{label}"
        )
        mix_labels.append(label)

    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,volume=1.0[outa]"
    )

    run_ffmpeg(
        [
            *inputs,
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[outa]",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_mix_wav),
        ]
    )


def export_mp4_h264_avc1(
    video_path: Path,
    mixed_audio_wav: Path,
    out_video: Path,
    crf: int = 20,
    preset: str = "medium",
) -> None:
    run_ffmpeg(
        [
            "-i",
            str(video_path),
            "-i",
            str(mixed_audio_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-profile:v",
            "high",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            str(crf),
            "-preset",
            preset,
            "-movflags",
            "+faststart",
            "-brand",
            "mp42",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-metadata",
            f"title={APP_NAME}",
            "-metadata",
            f"comment={CODED_BY}",
            str(out_video),
        ]
    )


def _import_tkinter() -> tuple[Any, Any, Any, Any]:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "tkinter ist in dieser Python-/EXE-Umgebung nicht verfügbar. "
            "Installiere Python mit 'tcl/tk and IDLE' oder nutze den CLI-/Menü-Modus."
        ) from exc
    return tk, filedialog, messagebox, ttk


class DubberGUI:
    def __init__(
        self,
        root: tk.Tk,
        initial_project: ProjectState | None = None,
        initial_path: Path | None = None,
    ) -> None:
        tk, filedialog, messagebox, ttk = _import_tkinter()
        self.tk = tk
        self.filedialog = filedialog
        self.messagebox = messagebox
        self.ttk = ttk

        self.root = root
        self.root.title(f"{APP_NAME} — {CODED_BY}")
        self.root.geometry("1080x750")
        self.root.minsize(900, 620)

        self.project_path: Path | None = initial_path
        self.dirty = False
        self.project = initial_project or ProjectState()
        self.preview_cache_dir = Path(tempfile.mkdtemp(prefix="don24crk_preview_"))
        self.player_proc: subprocess.Popen[bytes] | None = None

        self.input_var = tk.StringVar(value=self.project.source_video)
        self.output_var = tk.StringVar(value=self.project.output_video)
        self.ref_voice_var = tk.StringVar(value=self.project.ref_voice or "")
        self.voice_cmd_var = tk.StringVar(value=self.project.voice_cmd or "")
        self.bg_vol_var = tk.StringVar(value=str(self.project.bg_volume))
        self.language_var = tk.StringVar(value="de")
        self.whisper_model_var = tk.StringVar(value="medium")
        self.use_whisper_var = tk.BooleanVar(value=self.project.use_whisper)
        self.use_demucs_var = tk.BooleanVar(value=self.project.use_demucs)
        self.status_var = tk.StringVar(value=f"Bereit | {CODED_BY}")

        self._build_menubar()
        self._build_ui()
        self._refresh_tree()
        self.root.protocol("WM_DELETE_WINDOW", self.exit_app)

    def _build_menubar(self) -> None:
        tk = self.tk
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Projekt laden…", command=self.load_project_dialog)
        file_menu.add_command(label="Projekt speichern", accelerator="Ctrl+S", command=self.save_project_action)
        file_menu.add_command(
            label="Projekt speichern unter…",
            accelerator="Ctrl+Shift+S",
            command=self.save_project_as_action,
        )
        file_menu.add_separator()
        file_menu.add_command(label="Beenden", accelerator="Ctrl+Q", command=self.exit_app)
        menubar.add_cascade(label="Datei", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Segment hinzufügen", command=self.add_segment_dialog)
        edit_menu.add_command(label="Ausgewähltes Segment bearbeiten", command=self.edit_selected_segment)
        edit_menu.add_command(label="Segment-Vorschau abspielen", command=self.preview_selected_segment_thread)
        edit_menu.add_command(label="Vorschau stoppen", command=self.stop_preview)
        menubar.add_cascade(label="Bearbeiten", menu=edit_menu)

        self.root.config(menu=menubar)
        self.root.bind_all("<Control-s>", lambda _e: self.save_project_action())
        self.root.bind_all("<Control-Shift-S>", lambda _e: self.save_project_as_action())
        self.root.bind_all("<Control-q>", lambda _e: self.exit_app())

    def _build_ui(self) -> None:
        tk, ttk = self.tk, self.ttk
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill=tk.BOTH, expand=True)

        header = ttk.Label(
            top,
            text=f"{APP_NAME}  ·  {CODED_BY}",
            font=("TkDefaultFont", 12, "bold"),
        )
        header.pack(anchor="w", pady=(0, 8))

        files_box = ttk.LabelFrame(top, text="Projekt & Mediendateien", padding=8)
        files_box.pack(fill=tk.X, pady=(0, 8))
        files_box.columnconfigure(1, weight=1)

        self._add_file_row(files_box, 0, "Quell-Film:", self.input_var, self.browse_input)
        self._add_file_row(files_box, 1, "Export MP4 (avc1):", self.output_var, self.browse_output_mp4)
        self._add_file_row(files_box, 2, "Referenz-Stimme:", self.ref_voice_var, self.browse_ref_voice)

        ttk.Label(files_box, text="Voice-CLI Hook:").grid(row=3, column=0, sticky="w", padx=(0, 6), pady=3)
        ttk.Entry(files_box, textvariable=self.voice_cmd_var).grid(row=3, column=1, columnspan=2, sticky="ew", pady=3)

        opts_box = ttk.LabelFrame(top, text="KI-Pipeline & Mixing", padding=8)
        opts_box.pack(fill=tk.X, pady=(0, 8))

        ttk.Checkbutton(opts_box, text="Auto-Segmente (faster-whisper)", variable=self.use_whisper_var).grid(
            row=0, column=0, sticky="w", padx=(0, 12)
        )
        ttk.Label(opts_box, text="Modell:").grid(row=0, column=1, sticky="e")
        ttk.Combobox(
            opts_box,
            textvariable=self.whisper_model_var,
            values=["tiny", "base", "small", "medium", "large-v3"],
            width=10,
            state="readonly",
        ).grid(row=0, column=2, padx=(4, 12))

        ttk.Label(opts_box, text="Sprache:").grid(row=0, column=3, sticky="e")
        ttk.Entry(opts_box, textvariable=self.language_var, width=6).grid(row=0, column=4, padx=(4, 12))

        ttk.Checkbutton(opts_box, text="Vocal-Isolation (Demucs)", variable=self.use_demucs_var).grid(
            row=0, column=5, sticky="w", padx=(0, 12)
        )

        ttk.Label(opts_box, text="Atmo-Vol:").grid(row=0, column=6, sticky="e")
        ttk.Entry(opts_box, textvariable=self.bg_vol_var, width=6).grid(row=0, column=7, padx=(4, 0))

        dlg_box = ttk.LabelFrame(top, text="Dialog-Segmente (Doppelklick zum Bearbeiten)", padding=8)
        dlg_box.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        columns = ("id", "speaker", "start", "end", "voice", "text")
        self.tree = ttk.Treeview(dlg_box, columns=columns, show="headings", height=10)
        for col, title, width in [
            ("id", "ID", 50),
            ("speaker", "Sprecher", 110),
            ("start", "Start (s)", 80),
            ("end", "Ende (s)", 80),
            ("voice", "Ziel-Stimme", 140),
            ("text", "Dialogtext", 500),
        ]:
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="w")
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<Double-1>", self.edit_selected_segment)

        scroll = ttk.Scrollbar(dlg_box, orient="vertical", command=self.tree.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scroll.set)

        btn_bar = ttk.Frame(top)
        btn_bar.pack(fill=tk.X, pady=(0, 8))

        ttk.Button(btn_bar, text="Projekt speichern", command=self.save_project_action).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_bar, text="Projekt speichern unter", command=self.save_project_as_action).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(btn_bar, text="+ Segment", command=self.add_segment_dialog).pack(side=tk.LEFT, padx=(14, 6))
        ttk.Button(btn_bar, text="Audio-Vorschau", command=self.preview_selected_segment_thread).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(btn_bar, text="Stopp", command=self.stop_preview).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_bar, text="Whisper starten", command=self.run_whisper_thread).pack(side=tk.LEFT, padx=(10, 6))
        ttk.Button(btn_bar, text="MP4 H.264 exportieren", command=self.run_export_thread).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(btn_bar, text="Beenden", command=self.exit_app).pack(side=tk.RIGHT)

        log_box = ttk.LabelFrame(top, text="Protokoll", padding=6)
        log_box.pack(fill=tk.BOTH, expand=False)
        self.log_text = tk.Text(log_box, height=7, wrap="word", state="disabled")
        self.log_text.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            self.root,
            textvariable=self.status_var,
            relief="sunken",
            anchor="w",
            padding=(8, 4),
        ).pack(fill=tk.X, side=tk.BOTTOM)

    def _add_file_row(self, parent: Any, row: int, label: str, var: Any, cmd: Any) -> None:
        ttk = self.ttk
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 6), pady=3)
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky="ew", pady=3)
        ttk.Button(parent, text="Durchsuchen…", command=cmd).grid(row=row, column=2, padx=(6, 0), pady=3)

    def log(self, msg: str) -> None:
        tk = self.tk

        def _append() -> None:
            self.log_text.configure(state="normal")
            self.log_text.insert(tk.END, msg + "\n")
            self.log_text.see(tk.END)
            self.log_text.configure(state="disabled")
            self.status_var.set(f"{msg} | {CODED_BY}")

        self.root.after(0, _append)

    def _sync_form_to_project(self) -> None:
        self.project.source_video = self.input_var.get().strip()
        self.project.output_video = self.output_var.get().strip()
        self.project.ref_voice = self.ref_voice_var.get().strip() or None
        self.project.voice_cmd = self.voice_cmd_var.get().strip() or None
        self.project.use_whisper = self.use_whisper_var.get()
        self.project.use_demucs = self.use_demucs_var.get()
        try:
            self.project.bg_volume = float(self.bg_vol_var.get().strip())
        except ValueError:
            self.project.bg_volume = 0.25

    def _refresh_tree(self) -> None:
        tk = self.tk
        for item in self.tree.get_children():
            self.tree.delete(item)
        for seg in self.project.segments:
            self.tree.insert(
                "",
                tk.END,
                iid=str(seg.id),
                values=(seg.id, seg.speaker, f"{seg.start:.2f}", f"{seg.end:.2f}", seg.target_voice, seg.text),
            )

    def _get_backend(self) -> VoiceBackend:
        if self.project.voice_cmd:
            return CommandVoiceBackend(self.project.voice_cmd)
        return FallbackToneBackend()

    def browse_input(self) -> None:
        p = self.filedialog.askopenfilename(
            filetypes=[("Video", "*.mp4 *.mkv *.mov *.avi"), ("Alle Dateien", "*.*")]
        )
        if p:
            self.input_var.set(p)
            self.dirty = True

    def browse_output_mp4(self) -> None:
        p = self.filedialog.asksaveasfilename(defaultextension=".mp4", filetypes=[("MP4 H.264 (avc1)", "*.mp4")])
        if p:
            self.output_var.set(p)
            self.dirty = True

    def browse_ref_voice(self) -> None:
        p = self.filedialog.askopenfilename(
            filetypes=[("Audio", "*.wav *.flac *.mp3"), ("Alle Dateien", "*.*")]
        )
        if p:
            self.ref_voice_var.set(p)
            self.dirty = True

    def load_project_dialog(self) -> None:
        p = self.filedialog.askopenfilename(
            filetypes=[("Projekt JSON", "*.json"), ("Alle Dateien", "*.*")]
        )
        if not p:
            return
        path = Path(p)
        data = json.loads(path.read_text(encoding="utf-8"))
        segments = [DialogSegment(**seg) for seg in data.get("segments", [])]
        self.project = ProjectState(
            app=data.get("app", APP_NAME),
            coded_by=data.get("coded_by", CODED_BY),
            source_video=data.get("source_video", ""),
            output_video=data.get("output_video", ""),
            bg_volume=float(data.get("bg_volume", 0.25)),
            ref_voice=data.get("ref_voice"),
            voice_cmd=data.get("voice_cmd"),
            use_demucs=bool(data.get("use_demucs", False)),
            use_whisper=bool(data.get("use_whisper", False)),
            segments=segments,
        )
        self.project_path = path
        self.input_var.set(self.project.source_video)
        self.output_var.set(self.project.output_video)
        self.ref_voice_var.set(self.project.ref_voice or "")
        self.voice_cmd_var.set(self.project.voice_cmd or "")
        self.bg_vol_var.set(str(self.project.bg_volume))
        self.use_whisper_var.set(self.project.use_whisper)
        self.use_demucs_var.set(self.project.use_demucs)
        self.dirty = False
        self._refresh_tree()
        self.log(f"Projekt geladen: {path}")

    def save_project_action(self) -> bool:
        if self.project_path is None:
            return self.save_project_as_action()
        self._sync_form_to_project()
        self.project_path = save_project(self.project, self.project_path)
        self.dirty = False
        self.log(f"Projekt gespeichert: {self.project_path}")
        return True

    def save_project_as_action(self) -> bool:
        p = self.filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("Projekt JSON", "*.json")],
            initialfile=self.project_path.name if self.project_path else "don24crk_projekt.json",
        )
        if not p:
            return False
        self._sync_form_to_project()
        self.project_path = save_project(self.project, Path(p))
        self.dirty = False
        self.log(f"Projekt gespeichert unter: {self.project_path}")
        return True

    def add_segment_dialog(self) -> None:
        next_id = max((s.id for s in self.project.segments), default=0) + 1
        seg = DialogSegment(
            id=next_id,
            speaker=f"SPEAKER_{(next_id % 2) + 1:02d}",
            start=0.0,
            end=3.0,
            text="Neuer Synchron-Dialog",
            target_voice="new_voice_01",
        )
        self.project.segments.append(seg)
        self.dirty = True
        self._refresh_tree()

    def edit_selected_segment(self, _event: Any = None) -> None:
        tk, ttk, messagebox = self.tk, self.ttk, self.messagebox
        sel = self.tree.selection()
        if not sel:
            return
        seg_id = int(sel[0])
        seg = next((s for s in self.project.segments if s.id == seg_id), None)
        if seg is None:
            return

        win = tk.Toplevel(self.root)
        win.title(f"Segment #{seg.id} bearbeiten — {CODED_BY}")
        win.geometry("540x250")

        speaker_var = tk.StringVar(value=seg.speaker)
        start_var = tk.StringVar(value=str(seg.start))
        end_var = tk.StringVar(value=str(seg.end))
        voice_var = tk.StringVar(value=seg.target_voice)
        text_var = tk.StringVar(value=seg.text)

        rows = [
            ("Sprecher:", speaker_var),
            ("Start (s):", start_var),
            ("Ende (s):", end_var),
            ("Ziel-Stimme:", voice_var),
            ("Text:", text_var),
        ]
        for idx, (lbl, var) in enumerate(rows):
            ttk.Label(win, text=lbl).grid(row=idx, column=0, sticky="w", padx=8, pady=6)
            ttk.Entry(win, textvariable=var, width=54).grid(row=idx, column=1, padx=8, pady=6)

        def _save_seg() -> None:
            try:
                seg.speaker = speaker_var.get().strip() or seg.speaker
                seg.start = float(start_var.get())
                seg.end = float(end_var.get())
                seg.target_voice = voice_var.get().strip() or seg.target_voice
                seg.text = text_var.get().strip()
                seg.meta["dialog_engine"] = f"{APP_NAME} ({CODED_BY})"
                self.dirty = True
                self._refresh_tree()
                win.destroy()
            except ValueError:
                messagebox.showerror("Fehler", "Start und Ende müssen gültige Zahlen sein.")

        ttk.Button(win, text="Übernehmen", command=_save_seg).grid(row=len(rows), column=1, sticky="e", padx=8, pady=10)

    def stop_preview(self) -> None:
        if self.player_proc and self.player_proc.poll() is None:
            self.player_proc.terminate()
            self.player_proc = None
            self.log("Audio-Vorschau gestoppt.")

    def preview_selected_segment_thread(self) -> None:
        sel = self.tree.selection()
        if not sel:
            self.messagebox.showinfo("Vorschau", "Bitte zuerst ein Segment in der Tabelle auswählen.")
            return
        seg_id = int(sel[0])
        seg = next((s for s in self.project.segments if s.id == seg_id), None)
        if seg is None:
            return
        self._sync_form_to_project()
        threading.Thread(target=self._preview_segment_worker, args=(seg,), daemon=True).start()

    def _preview_segment_worker(self, seg: DialogSegment) -> None:
        try:
            check_ffmpeg()
            self.stop_preview()
            win_dur = max(0.2, seg.end - seg.start)
            raw_wav = self.preview_cache_dir / f"raw_{seg.id}.wav"
            fit_wav = self.preview_cache_dir / f"fit_{seg.id}.wav"

            if seg.dub_audio and Path(seg.dub_audio).exists():
                raw_wav = Path(seg.dub_audio)
            else:
                self.log(f"Synthetisiere Vorschau für Segment #{seg.id}…")
                backend = self._get_backend()
                ref_voice = Path(self.project.ref_voice) if self.project.ref_voice else None
                backend.synthesize(seg.text, seg.speaker, seg.target_voice, ref_voice, raw_wav)

            fit_segment_to_window(raw_wav, fit_wav, win_dur)
            self._play_wav(fit_wav, seg.id)
        except Exception as exc:
            self.log(f"Vorschau-Fehler: {exc}")
            self.root.after(0, lambda err=str(exc): self.messagebox.showerror("Vorschau-Fehler", err))

    def _play_wav(self, wav_path: Path, seg_id: int) -> None:
        if sys.platform == "win32":
            import winsound

            self.log(f"Spiele Segment #{seg_id} (winsound)…")
            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            return

        for cmd in (
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "error", str(wav_path)],
            ["afplay", str(wav_path)],
            ["paplay", str(wav_path)],
            ["aplay", str(wav_path)],
        ):
            if shutil.which(cmd[0]):
                self.log(f"Spiele Segment #{seg_id} mit {cmd[0]}…")
                self.player_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return

        raise RuntimeError("Kein Audio-Player gefunden (ffplay, afplay, paplay oder aplay).")

    def run_whisper_thread(self) -> None:
        src = Path(self.input_var.get().strip())
        if not src.exists():
            self.messagebox.showerror("Fehler", "Bitte zuerst einen gültigen Quell-Film wählen.")
            return
        threading.Thread(target=self._run_whisper_worker, args=(src,), daemon=True).start()

    def _run_whisper_worker(self, src: Path) -> None:
        try:
            check_ffmpeg()
            self.log("Extrahiere Audio für faster-whisper…")
            with tempfile.TemporaryDirectory(prefix="don24crk_gui_w_") as tmp:
                tmp_dir = Path(tmp)
                wav = tmp_dir / "audio.wav"
                extract_audio(src, wav)
                audio_for_asr = wav
                if self.use_demucs_var.get():
                    self.log("Starte Vocal-Isolation (Demucs)…")
                    audio_for_asr, _ = separate_stems_demucs(wav, tmp_dir)
                self.log("Transkribiere Auto-Segmente…")
                segs = transcribe_with_faster_whisper(
                    audio_wav=audio_for_asr,
                    language=self.language_var.get().strip() or None,
                    model_size=self.whisper_model_var.get().strip() or "medium",
                )
            self.project.segments = segs
            self.dirty = True
            self.root.after(0, self._refresh_tree)
            self.log(f"{len(segs)} Segmente erzeugt.")
        except Exception as exc:
            self.log(f"Fehler: {exc}")
            self.root.after(0, lambda err=str(exc): self.messagebox.showerror("Whisper-Fehler", err))

    def run_export_thread(self) -> None:
        self._sync_form_to_project()
        src = Path(self.project.source_video)
        out = Path(self.project.output_video)
        if not src.exists():
            self.messagebox.showerror("Fehler", "Quell-Film nicht gefunden.")
            return
        if not out.suffix:
            out = out.with_suffix(".mp4")
        threading.Thread(target=self._run_export_worker, args=(src, out), daemon=True).start()

    def _run_export_worker(self, src: Path, out: Path) -> None:
        try:
            check_ffmpeg()
            total_dur = probe_duration(src)
            backend = self._get_backend()
            ref_voice = Path(self.project.ref_voice) if self.project.ref_voice else None

            with tempfile.TemporaryDirectory(prefix="don24crk_gui_dub_") as tmp:
                tmp_dir = Path(tmp)
                orig_wav = tmp_dir / "original.wav"
                extract_audio(src, orig_wav)

                bg_wav = orig_wav
                if self.project.use_demucs:
                    self.log("Vocal-Isolation mit Demucs…")
                    _, bg_wav = separate_stems_demucs(orig_wav, tmp_dir)

                fitted = []
                for seg in self.project.segments:
                    win_dur = max(0.2, seg.end - seg.start)
                    raw_wav = tmp_dir / f"raw_{seg.id}.wav"
                    fit_wav = tmp_dir / f"fit_{seg.id}.wav"
                    if seg.dub_audio and Path(seg.dub_audio).exists():
                        raw_wav = Path(seg.dub_audio)
                    else:
                        backend.synthesize(seg.text, seg.speaker, seg.target_voice, ref_voice, raw_wav)
                    fit_segment_to_window(raw_wav, fit_wav, win_dur)
                    fitted.append((seg, fit_wav))

                mix_wav = tmp_dir / "mix.wav"
                mix_dub_track(bg_wav, fitted, total_dur, mix_wav, bg_volume=self.project.bg_volume)

                out.parent.mkdir(parents=True, exist_ok=True)
                self.log("Exportiere MP4 H.264 (avc1) mit libx264…")
                export_mp4_h264_avc1(src, mix_wav, out)

            self.log(f"Export fertig: {out}")
            self.root.after(0, lambda dst=str(out): self.messagebox.showinfo("Fertig", f"Export abgeschlossen:\n{dst}"))
        except Exception as exc:
            self.log(f"Export-Fehler: {exc}")
            self.root.after(0, lambda err=str(exc): self.messagebox.showerror("Export-Fehler", err))

    def exit_app(self) -> None:
        if self.dirty:
            ans = self.messagebox.askyesnocancel(
                "Ungespeicherte Änderungen",
                "Projekt vor dem Beenden speichern?",
            )
            if ans is None:
                return
            if ans and not self.save_project_action():
                return
        self.stop_preview()
        shutil.rmtree(self.preview_cache_dir, ignore_errors=True)
        self.root.destroy()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} ({CODED_BY})")
    parser.add_argument("--gui", action="store_true", help="GUI-Fenster öffnen")
    parser.add_argument("--input", type=Path, default=None, help="Quell-Film (z. B. input.mp4)")
    parser.add_argument("--output", type=Path, default=None, help="Ziel-MP4 (H.264/avc1)")
    parser.add_argument("--project", type=Path, default=None, help="Projektdatei (.json) laden/speichern")
    parser.add_argument("--save-as", type=Path, default=None, help="Beim Start unter neuem Pfad speichern")
    parser.add_argument("--ref-voice", type=Path, default=None, help="Referenz-WAV für Voice Cloning")
    parser.add_argument("--voice-cmd", type=str, default=None, help="Externes CLI-Template für Voice Cloning")
    parser.add_argument("--bg-volume", type=float, default=0.25, help="Lautstärke Hintergrund/Atmo")
    parser.add_argument("--crf", type=int, default=20, help="libx264 CRF")
    parser.add_argument("--preset", type=str, default="medium", help="libx264 Preset")
    parser.add_argument("--whisper", action="store_true", help="Auto-Segmente via faster-whisper erzeugen")
    parser.add_argument("--whisper-model", type=str, default="medium", help="faster-whisper Modellgröße")
    parser.add_argument("--language", type=str, default=None, help="Sprachcode (z. B. de, en)")
    parser.add_argument("--demucs", action="store_true", help="Optionale Vocal-Isolation mit Demucs")
    parser.add_argument("--menu", action="store_true", help="Dialog- & Projekt-Menü öffnen")
    return parser.parse_args()


def launch_gui(initial_project: ProjectState | None = None, initial_path: Path | None = None) -> int:
    tk, _, _, _ = _import_tkinter()
    root = tk.Tk()
    DubberGUI(root, initial_project=initial_project, initial_path=initial_path)
    root.mainloop()
    return 0


def main() -> int:
    args = parse_args()

    if args.gui or (args.input is None and args.project is None):
        initial_project = None
        if args.project and args.project.exists():
            data = json.loads(args.project.read_text(encoding="utf-8"))
            segments = [DialogSegment(**seg) for seg in data.get("segments", [])]
            initial_project = ProjectState(
                app=data.get("app", APP_NAME),
                coded_by=data.get("coded_by", CODED_BY),
                source_video=data.get("source_video", str(args.input or "")),
                output_video=data.get("output_video", str(args.output or "")),
                bg_volume=float(data.get("bg_volume", args.bg_volume)),
                ref_voice=data.get("ref_voice", str(args.ref_voice) if args.ref_voice else None),
                voice_cmd=data.get("voice_cmd", args.voice_cmd),
                use_demucs=bool(data.get("use_demucs", args.demucs)),
                use_whisper=bool(data.get("use_whisper", args.whisper)),
                segments=segments,
            )
        return launch_gui(initial_project=initial_project, initial_path=args.project)

    check_ffmpeg()

    if args.input is None or not args.input.exists():
        print(f"Fehler: Eingabedatei nicht gefunden: {args.input}", file=sys.stderr)
        return 1

    out_path = args.output or args.input.with_name(f"{args.input.stem}_avc1.mp4")
    print(f"[{APP_NAME}] | {CODED_BY}")
    total_duration = probe_duration(args.input)

    with tempfile.TemporaryDirectory(prefix="don24crk_dub_") as tmp:
        tmp_dir = Path(tmp)
        orig_wav = tmp_dir / "original.wav"
        extract_audio(args.input, orig_wav)

        vocals_wav = orig_wav
        instrumental_wav = orig_wav
        if args.demucs:
            vocals_wav, instrumental_wav = separate_stems_demucs(orig_wav, tmp_dir)

        auto_segments: list[DialogSegment] | None = None
        if args.whisper:
            auto_segments = transcribe_with_faster_whisper(
                audio_wav=vocals_wav,
                language=args.language,
                model_size=args.whisper_model,
            )

        project = load_or_init_manifest(
            project_path=args.project,
            video_path=args.input,
            duration=total_duration,
            auto_segments=auto_segments,
            output_video=out_path,
            bg_volume=args.bg_volume,
            ref_voice=args.ref_voice,
            voice_cmd=args.voice_cmd,
            use_demucs=args.demucs,
            use_whisper=args.whisper,
        )

        project_path = args.project
        if args.save_as:
            project_path = save_project(project, args.save_as)

        if args.menu:
            project, project_path, should_exit = dialog_and_project_menu(project, project_path)
            if should_exit:
                print(f"Beendet. ({CODED_BY})")
                return 0

        backend: VoiceBackend = (
            CommandVoiceBackend(project.voice_cmd)
            if project.voice_cmd
            else FallbackToneBackend()
        )
        ref_voice = Path(project.ref_voice) if project.ref_voice else None

        fitted_segments: list[tuple[DialogSegment, Path]] = []
        for seg in project.segments:
            window_dur = max(0.2, seg.end - seg.start)
            raw_seg_wav = tmp_dir / f"raw_{seg.id}.wav"
            fitted_seg_wav = tmp_dir / f"fitted_{seg.id}.wav"

            if seg.dub_audio and Path(seg.dub_audio).exists():
                raw_seg_wav = Path(seg.dub_audio)
            else:
                backend.synthesize(
                    text=seg.text,
                    speaker=seg.speaker,
                    target_voice=seg.target_voice,
                    reference_wav=ref_voice,
                    out_wav=raw_seg_wav,
                )

            fit_segment_to_window(raw_seg_wav, fitted_seg_wav, window_dur)
            fitted_segments.append((seg, fitted_seg_wav))

        mix_wav = tmp_dir / "mixed_dub.wav"
        mix_dub_track(
            background_wav=instrumental_wav,
            fitted_segments=fitted_segments,
            total_duration=total_duration,
            out_mix_wav=mix_wav,
            bg_volume=project.bg_volume,
        )

        out_video = Path(project.output_video) if project.output_video else out_path
        out_video.parent.mkdir(parents=True, exist_ok=True)
        export_mp4_h264_avc1(
            video_path=args.input,
            mixed_audio_wav=mix_wav,
            out_video=out_video,
            crf=args.crf,
            preset=args.preset,
        )

    print(f"Fertig (H.264/avc1): {out_video} ({CODED_BY})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())