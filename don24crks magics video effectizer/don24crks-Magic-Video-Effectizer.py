#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# don24crks Magic Video Effectizer — coded by don24crk
#
# INSTALLATION UND NUTZUNG (Python 3.12)
# 1. Python 3.12 mit Tk installieren. Unter Debian/Ubuntu ggf. „python3-tk“
#    passend zur Python-Installation ergänzen. Windows: bei python.org „Tcl/Tk“
#    mitinstallieren. Die Anwendung benötigt eine grafische Desktop-Sitzung.
# 2. FFmpeg und FFprobe (empfohlen: FFmpeg ab 6 mit libx264) installieren:
#    Debian/Ubuntu: sudo apt install ffmpeg | macOS: brew install ffmpeg
#    Windows: eine FFmpeg-Distribution installieren und deren bin-Ordner
#    zu PATH hinzufügen. Alternativ beide Pfade im Menü „Werkzeuge“ setzen.
# 3. Für Farbmaske und Gesichts-/Bildaufkleber, in der Shell ausführen:
#    python3.12 -m pip install opencv-python numpy Pillow
#    Windows: py -3.12 -m pip install opencv-python numpy Pillow
#    Pillow ist optional und berücksichtigt u. a. die EXIF-Bildausrichtung.
# 4. Start: python3.12 don24crks-Magic-Video-Effectizer.py
#    Windows: py -3.12 don24crks-Magic-Video-Effectizer.py
#    Rauchtest ohne Desktop: denselben Befehl mit --selbsttest starten.
# 5. Video und ggf. Referenzbilder importieren, Referenz auswählen, Effekte
#    per Doppelklick einstellen und aktivieren, Projekt (*.json) speichern.
#    Die Vorschau zeigt das Original. Exportformat unter „Exportoptionen“ wählen.
#
# MP4/H.264 (AVC1) speichert normalerweise keinen Alpha-Kanal. Beim MP4-Export
# wird Transparenz mit der eingestellten Hintergrundfarbe verrechnet. Für
# echten Alpha-Kanal MKV/FFV1 wählen; dieses Zwischenformat ist nicht für jeden
# Player geeignet. Optional wird die erste Audiospur übernommen. Farbmaske,
# Bildaufkleber und Rückwärtslauf arbeiten in konstanter Bildrate; VFR-Quellen
# werden dafür auf die ermittelte mittlere Bildrate gebracht. Die Anwendung ist
# auf SDR ausgelegt (keine HDR-Tonemapping- oder Mehrspur-Bearbeitung).
#
# Lizenz-/Modellhinweis: Lizenzbedingungen der installierten FFmpeg-, libx264-,
# OpenCV- und Modell-Distributionen prüfen, insbesondere vor Weitergabe.
# Nur Material und Abbilder verwenden, für deren Nutzung Rechte und ggf.
# Einwilligungen vorliegen. Das offizielle Haar-Modell kann bei Bedarf von
# GitHub in den lokalen Benutzer-Cache geladen werden; Projektdateien laden
# keine Modelle. Der MVP klebt einen Bildausschnitt auf, statt eine
# Identität realistisch zu ersetzen. Für hochwertige Gesichts- oder
# Ganzkörperersetzung ist ein separat installierter und lizenzierter Adapter
# mit eigenem Modell nötig (siehe PersonenAdapter). Keine Deepfake-Engine.

from __future__ import annotations

import argparse
import base64
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk
from typing import Callable


TITEL = "don24crks Magic Video Effectizer"
UNTERTITEL = "coded by don24crk"
SIGNATUR = "don24crks-magic-video-effectizer"
MP4 = "MP4 · H.264/AVC1"
MKV = "MKV · FFV1 mit Alpha"
GESICHT = "Gesichtsaufkleber (Haar)"
FEST = "Fester Bildaufkleber"
AKZENT = "#076D67"
CREATE_FLAGS = getattr(sp, "CREATE_NO_WINDOW", 0)
DATEITYPEN_VIDEO = [
    ("Videodateien", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.mpg *.mpeg *.mxf *.mts"),
    ("Alle Dateien", "*"),
]
DATEITYPEN_BILD = [
    ("Bilddateien", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"),
    ("Alle Dateien", "*"),
]
DATEITYPEN_PROJEKT = [("Effectizer-Projekt", "*.json"), ("Alle Dateien", "*")]


class EffektizerFehler(Exception):
    """Verständliche Meldung für den Projektdialog oder das Protokoll."""


class Abgebrochen(Exception):
    pass


@dataclass(frozen=True)
class Feld:
    schluessel: str
    titel: str
    standard: str | int | float
    min: float = 0
    max: float = 0
    auswahl: tuple[str, ...] = ()

    def pruefen(self, wert):
        if self.auswahl:
            if not isinstance(wert, str) or wert not in self.auswahl:
                raise EffektizerFehler(f"„{self.titel}“: Bitte einen Listeneintrag wählen.")
            return wert
        try:
            if isinstance(wert, bool):
                raise ValueError
            zahl = float(str(wert).strip().replace(",", "."))
            if not math.isfinite(zahl) or not self.min <= zahl <= self.max:
                raise ValueError
            if isinstance(self.standard, int):
                if not zahl.is_integer():
                    raise ValueError
                return int(zahl)
            return zahl
        except (ValueError, TypeError, OverflowError):
            art = "ganze Zahl" if isinstance(self.standard, int) else "Zahl"
            raise EffektizerFehler(
                f"„{self.titel}“: Bitte eine {art} von {self.min:g} bis {self.max:g} eingeben."
            ) from None


@dataclass(frozen=True)
class Effekt:
    titel: str
    hinweis: str
    felder: tuple[Feld, ...] = ()


# Die Reihenfolge gilt auch für die Verarbeitung (Farbregler teilen sich einen Filter).
EFFEKTE = {
    "chroma": Effekt("Chroma-Key (Grün/Blau)", "Macht den gewählten Farbton transparent. Die Toleranz ist in OpenCV-HSV-Stufen (0–179) angegeben. Die Kantenweichheit wird in Pixeln eingestellt.", (
        Feld("farbe", "Key-Farbe", "Grün", auswahl=("Grün", "Blau")),
        Feld("toleranz", "Farbtoleranz", 22, 1, 50),
        Feld("weich", "Kantenweichheit (px)", 2, 0, 24),
    )),
    "person": Effekt("Personenersetzung (Prototyp)", "Haar legt einen weichen Gesichtsausschnitt aus der aktiven Referenz über das jeweils größte erkannte Gesicht. Bei Nichterkennung bleibt das Bild unverändert. Der feste Bildaufkleber benötigt kein Haar-Modell; Position und Breite gelten nur in diesem Modus. Keine KI-Gesichts- oder Ganzkörperersetzung.", (
        Feld("modus", "Ersatzverfahren", GESICHT, auswahl=(GESICHT, FEST)),
        Feld("x", "Mitte X (%)", 50, 0, 100),
        Feld("y", "Mitte Y (%)", 40, 0, 100),
        Feld("groesse", "Bildbreite (%)", 28, 1, 100),
    )),
    "hell": Effekt("Helligkeit", "0 ist neutral.", (Feld("wert", "Helligkeit", 0.06, -1, 1),)),
    "kontrast": Effekt("Kontrast", "1 ist neutral.", (Feld("wert", "Kontrastfaktor", 1.2, 0, 3),)),
    "saettigung": Effekt("Sättigung", "1 ist neutral, 0 entfernt die Farbe.", (Feld("wert", "Sättigungsfaktor", 1.25, 0, 3),)),
    "unscharf": Effekt("Unschärfe", "Gaußsche Unschärfe der Farbkanäle; die Alpha-Maske bleibt unverändert.", (Feld("wert", "Sigma (px)", 3.0, 0.3, 20),)),
    "grau": Effekt("Schwarzweiß", "Entfernt die Farbe."),
    "spiegel": Effekt("Spiegeln", "Spiegelt das gesamte Bild horizontal, einschließlich der Maske."),
    "langsam": Effekt("Zeitlupe", "Verlangsamt auch den Ton und erhält dabei die Tonhöhe. Erzeugt keine künstlichen Zwischenbilder.", (Feld("faktor", "Wiedergabefaktor", 0.5, 0.25, 1),)),
    "rueck": Effekt("Rückwärtslauf", "Kehrt Bild und ggf. Ton um. FFmpeg puffert dafür den Clip im Arbeitsspeicher; lange oder hochauflösende Clips werden abgewiesen."),
}


def standard_effekte() -> dict:
    return {k: {"aktiv": False, "werte": {f.schluessel: f.standard for f in e.felder}}
            for k, e in EFFEKTE.items()}


def standard_export() -> dict:
    return {"format": MP4, "audio": True, "crf": 20, "preset": "medium", "hintergrund": "#000000"}


@dataclass
class Projekt:
    video: Path | None
    referenzen: list[Path]
    referenz: int | None
    effekte: dict
    export: dict
    vorschauzeit: float = 0.0

    @classmethod
    def neu(cls):
        return cls(None, [], None, standard_effekte(), standard_export())

    def aktiv(self, name: str) -> bool:
        return self.effekte[name]["aktiv"]

    def wert(self, name: str, parameter: str = "wert"):
        return self.effekte[name]["werte"][parameter]


def absolut(pfad: str | Path) -> Path:
    return Path(pfad).expanduser().resolve()


def gleicher_pfad(a: Path, b: Path) -> bool:
    if a == b:
        return True
    try:
        return a.samefile(b)
    except OSError:
        return False


def json_schreiben(pfad: Path, daten: dict):
    # Erst vollständig schreiben, dann austauschen: ein Fehler zerstört den Altstand nicht.
    fd, tmp = tempfile.mkstemp(prefix=".effectizer-", suffix=".tmp", dir=pfad.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as datei:
            json.dump(daten, datei, indent=2, ensure_ascii=False, allow_nan=False)
            datei.write("\n")
        os.replace(tmp, pfad)
    finally:
        Path(tmp).unlink(missing_ok=True)


def projekt_speichern(p: Projekt, pfad: Path):
    def pfad_text(datei: Path | None):
        if datei is None:
            return None
        try:
            return os.path.relpath(datei, pfad.parent)
        except ValueError:  # Unterschiedliche Windows-Laufwerke.
            return str(datei)

    for quelle in ([p.video] if p.video is not None else []) + p.referenzen:
        if gleicher_pfad(pfad, quelle):
            raise EffektizerFehler("Die Projektdatei darf eine Mediendatei nicht überschreiben.")
    json_schreiben(pfad, {
        "anwendung": SIGNATUR, "version": 1, "video": pfad_text(p.video),
        "referenzen": [pfad_text(b) for b in p.referenzen], "referenz": p.referenz,
        "effekte": p.effekte, "export": p.export,
        "einstellungen": {"vorschauzeit": p.vorschauzeit},
    })


def objekt(wert, name):
    if not isinstance(wert, dict):
        raise EffektizerFehler(f"Ungültiger JSON-Abschnitt: {name}.")
    return wert


def export_pruefen(daten: dict) -> dict:
    opts = standard_export() | daten
    if type(opts["audio"]) is not bool:
        raise EffektizerFehler("Audioübernahme muss ein- oder ausgeschaltet sein.")
    opts["format"] = Feld("format", "Exportformat", MP4, auswahl=(MP4, MKV)).pruefen(opts["format"])
    opts["preset"] = Feld("preset", "x264-Preset", "medium",
                         auswahl=("ultrafast", "veryfast", "fast", "medium", "slow", "veryslow")).pruefen(opts["preset"])
    opts["crf"] = Feld("crf", "x264-Qualität (CRF)", 20, 0, 51).pruefen(opts["crf"])
    farbe = opts["hintergrund"]
    if not isinstance(farbe, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", farbe):
        raise EffektizerFehler("Hintergrundfarbe bitte als #RRGGBB eingeben (z. B. #000000).")
    return {k: opts[k] for k in standard_export()}


def projekt_lesen(pfad: Path) -> Projekt:
    def dateipfad(wert):
        if not isinstance(wert, str) or not wert.strip() or "\0" in wert:
            raise EffektizerFehler("Das Projekt enthält einen ungültigen Medienpfad.")
        return (pfad.parent / Path(wert).expanduser()).resolve()

    with pfad.open(encoding="utf-8-sig") as datei:
        d = objekt(json.load(datei), "Projekt")
    if d.get("anwendung") != SIGNATUR or type(d.get("version")) is not int or d["version"] != 1:
        raise EffektizerFehler("Kein unterstütztes Effectizer-Projekt (erwartet: JSON-Version 1).")
    p = Projekt.neu()
    if d.get("video") is not None:
        p.video = dateipfad(d["video"])
    refs = d.get("referenzen", [])
    if not isinstance(refs, list):
        raise EffektizerFehler("Die Referenzbilder müssen als Liste gespeichert sein.")
    p.referenzen = [dateipfad(r) for r in refs]
    p.referenz = d.get("referenz")
    if p.referenz is not None and (type(p.referenz) is not int or not 0 <= p.referenz < len(p.referenzen)):
        raise EffektizerFehler("Die gespeicherte Referenzauswahl ist ungültig.")
    effekte = objekt(d.get("effekte", {}), "Effekte")
    for k, e in EFFEKTE.items():
        eintrag = objekt(effekte.get(k, {}), e.titel)
        aktiv = eintrag.get("aktiv", False)
        if type(aktiv) is not bool:
            raise EffektizerFehler(f"„{e.titel}“: Ungültiger Schaltzustand.")
        werte = objekt(eintrag.get("werte", {}), e.titel)
        p.effekte[k] = {"aktiv": aktiv, "werte": {
            f.schluessel: f.pruefen(werte.get(f.schluessel, f.standard)) for f in e.felder
        }}
    p.export = export_pruefen(objekt(d.get("export", {}), "Export"))
    einstellungen = objekt(d.get("einstellungen", {}), "Einstellungen")
    p.vorschauzeit = Feld("zeit", "Vorschauzeit", 0.0, 0, 10**9).pruefen(einstellungen.get("vorschauzeit", 0))
    return p


def konfigurationsdatei() -> Path:
    if os.name == "nt":
        basis = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        basis = Path.home() / "Library" / "Application Support"
    else:
        basis = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return basis / SIGNATUR / "einstellungen.json"


def programm_finden(eingabe: str, name: str) -> str:
    eingabe = eingabe.strip() or name
    if os.path.dirname(eingabe) or eingabe.startswith("~"):
        p = absolut(eingabe)
        gefunden = str(p) if p.is_file() and os.access(p, os.X_OK) else None
    else:
        gefunden = shutil.which(eingabe)
    if not gefunden:
        raise EffektizerFehler(f"{name} wurde nicht gefunden: {eingabe}\n"
                              "Bitte unter „Werkzeuge → FFmpeg-Pfade“ korrigieren.")
    return str(absolut(gefunden))


def medium_pruefen(datei: Path, art: str):
    if not datei.is_file():
        raise EffektizerFehler(f"{art} nicht gefunden:\n{datei}")


def txt(daten: bytes) -> str:
    return daten.decode("utf-8", errors="replace").strip()


def sekunden(wert) -> float | None:
    try:
        x = float(wert)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, OverflowError):
        return None


def zahl(x: float) -> str:
    return f"{x:.9f}".rstrip("0").rstrip(".")


def kommandopfad(p: Path) -> str:
    # Ein absoluter lokaler Pfad kann nicht als Option aufgefasst werden.
    return str(p.resolve())


class Auftrag:
    """Verwaltet Kindprozesse und schirmt GUI und Arbeiterthread voneinander ab."""

    def __init__(self, melden: Callable):
        self.melden = melden
        self.gesperrt = threading.Lock()
        self.gestoppt = threading.Event()
        self.prozesse: list[sp.Popen] = []
        self.veroeffentlicht = False

    def pruefen(self):
        if self.gestoppt.is_set():
            raise Abgebrochen()

    def starten(self, befehl: list[str], **optionen) -> sp.Popen:
        with self.gesperrt:
            self.pruefen()
            p = sp.Popen(befehl, shell=False, creationflags=CREATE_FLAGS, **optionen)
            self.prozesse.append(p)
            return p

    @staticmethod
    def beenden(p: sp.Popen):
        try:
            if p.poll() is None:
                p.kill()
        except OSError:
            pass

    def abbrechen(self) -> bool:
        with self.gesperrt:
            if self.veroeffentlicht:
                return False
            self.gestoppt.set()
            for p in self.prozesse:
                self.beenden(p)
            return True

    def aufraeumen(self):
        for p in self.prozesse:
            self.beenden(p)
        for p in self.prozesse:
            p.wait()
            for kanal in (p.stdin, p.stdout, p.stderr):
                if kanal is not None and not kanal.closed:
                    kanal.close()

    def einsetzen(self, tmp: Path, ziel: Path):
        with self.gesperrt:
            self.pruefen()
            os.replace(tmp, ziel)
            self.veroeffentlicht = True

    def erfassen(self, args: list[str], zweck: str, timeout: float = 20) -> bytes:
        p = self.starten(args, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE)
        try:
            out, err = p.communicate(timeout=timeout)
        except sp.TimeoutExpired:
            self.beenden(p)
            p.communicate()
            self.pruefen()
            raise EffektizerFehler(f"{zweck}: Zeitlimit erreicht.") from None
        self.pruefen()
        if p.returncode != 0:
            raise EffektizerFehler(f"{zweck} fehlgeschlagen.\n{txt(err)[-1800:] or 'Keine weitere Ausgabe.'}")
        return out


@dataclass(frozen=True)
class VideoInfo:
    breite: int
    hoehe: int
    fps: Fraction
    dauer: float | None
    index: int
    audio_index: int | None
    audio_last: int
    video_vorlauf: float
    sar: Fraction
    pix_fmt: str
    codec: str
    audio_codec: str

    def beschreibung(self):
        dauer = f"{self.dauer:.2f} s" if self.dauer is not None else "unbekannte Dauer"
        return (f"{self.breite} × {self.hoehe} px  ·  Ø {float(self.fps):.3f} fps  ·  {dauer}\n"
                f"Video: {self.codec} ({self.pix_fmt})  ·  Audio: {self.audio_codec or 'keine Spur'}")


def bruch(wert, standard: Fraction) -> Fraction:
    try:
        f = Fraction(str(wert).replace(":", "/"))
        return f if f > 0 else standard
    except (ValueError, ZeroDivisionError, OverflowError):
        return standard


def ffprobe_video(auftrag: Auftrag, ffprobe: str, video: Path) -> VideoInfo:
    medium_pruefen(video, "Videodatei")
    ausgabe = auftrag.erfassen(
        [ffprobe, "-v", "error", "-protocol_whitelist", "file,pipe",
         "-show_streams", "-show_format", "-of", "json", kommandopfad(video)], "Videoanalyse")
    d = json.loads(ausgabe)
    stroeme = d.get("streams", [])
    v = next((s for s in stroeme if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    if not v or not v.get("width") or not v.get("height"):
        raise EffektizerFehler("Die Datei enthält keine lesbare Videospur.")
    a = next((s for s in stroeme if s.get("codec_type") == "audio"), None)
    fmt = d.get("format", {})
    fstart = sekunden(fmt.get("start_time")) or 0.0
    vstart = sekunden(v.get("start_time"))
    vorlauf = max(0.0, vstart - fstart) if vstart is not None else 0.0
    dauer = sekunden(v.get("duration"))
    if not dauer:
        ticks = sekunden(v.get("duration_ts"))
        if ticks is not None:
            dauer = ticks * float(bruch(v.get("time_base"), Fraction(0)))
    if not dauer:
        # Matroska-Titel „DURATION“ ist häufig der Endzeitpunkt der Spur.
        tag = str((v.get("tags") or {}).get("DURATION", ""))
        if re.fullmatch(r"\d+:\d{2}:\d{2}(?:\.\d+)?", tag):
            h, m, s = map(float, tag.split(":"))
            dauer = h * 3600 + m * 60 + s - (vstart or 0)
    if not dauer or dauer <= 0:
        gesamt = sekunden(fmt.get("duration"))
        dauer = gesamt - vorlauf if gesamt is not None else None
    if dauer is not None and dauer <= 0:
        dauer = None
    fps = bruch(v.get("avg_frame_rate"), bruch(v.get("r_frame_rate"), Fraction(30)))
    fps = max(Fraction(1, 10), min(Fraction(240), fps)).limit_denominator(100_000)
    w, h = int(v["width"]), int(v["height"])
    sar = bruch(v.get("sample_aspect_ratio"), Fraction(1))
    rotation = next((s["rotation"] for s in v.get("side_data_list", ()) if "rotation" in s),
                    (v.get("tags") or {}).get("rotate", 0))
    if abs(((sekunden(rotation) or 0.0) % 180.0) - 90.0) < 1.0:
        w, h, sar = h, w, 1 / sar
    a_index = int(a["index"]) if a else None
    a_last = int(a.get("sample_rate", 48000)) * int(a.get("channels", 2)) * 8 if a else 0
    return VideoInfo(w, h, fps, dauer, int(v["index"]), a_index, a_last, vorlauf, sar,
                     v.get("pix_fmt", "unbekannt"), v.get("codec_name", "unbekannt"),
                     a.get("codec_name", "unbekannt") if a else "")


def ff_basis(ffmpeg: str) -> list[str]:
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "warning", "-nostats",
            "-filter_threads", "1", "-filter_complex_threads", "1"]


def lokales_input(p: Path) -> list[str]:
    return ["-protocol_whitelist", "file,pipe", "-threads", "2", "-i", kommandopfad(p)]


def vorschau(auftrag: Auftrag, ffmpeg: str, p: Path, info: VideoInfo | None, zeit: float) -> bytes:
    medium_pruefen(p, "Videodatei" if info else "Referenzbild")
    max_w, max_h = (445, 285) if info else (740, 520)
    # DAR enthält das Seitenverhältnis inkl. Pixelstreckung/Rotation.
    dimension = (f"scale=w='min({max_w},{max_h}*dar)':"
                 f"h='min({max_h},{max_w}/dar)',setsar=1")
    args = ff_basis(ffmpeg)
    if info and zeit > 0:
        args += ["-ss", zahl(zeit)]
    args += lokales_input(p) + [
        "-map", f"0:{info.index}" if info else "0:v:0", "-frames:v", "1",
        "-vf", dimension, "-an", "-sn", "-c:v", "png", "-threads", "1",
        "-f", "image2pipe", "pipe:1",
    ]
    out = auftrag.erfassen(args, "Vorschau")
    if not out.startswith(b"\x89PNG\r\n\x1a\n"):
        raise EffektizerFehler("An dieser Position ist kein Bild lesbar. Bitte eine frühere Zeit wählen.")
    return out


def cv_module():
    try:
        import cv2
        import numpy as np
    except (ImportError, OSError) as e:
        raise EffektizerFehler(
            "Farbmaske und Personenersetzung benötigen OpenCV und NumPy.\n"
            "Installation: python3.12 -m pip install opencv-python numpy"
        ) from e
    return cv2, np


def referenz_laden(pfad: Path, cv2, np):
    medium_pruefen(pfad, "Referenzbild")
    try:
        from PIL import Image, ImageOps
    except ImportError:
        bild = cv2.imdecode(np.frombuffer(pfad.read_bytes(), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if bild is None or bild.size == 0:
            raise EffektizerFehler(f"Das Referenzbild konnte nicht gelesen werden:\n{pfad}")
        if bild.dtype == np.uint16:
            bild = (bild >> 8).astype(np.uint8)
        if bild.ndim == 2:
            return cv2.cvtColor(bild, cv2.COLOR_GRAY2BGRA)
        return bild if bild.shape[2] == 4 else cv2.cvtColor(bild, cv2.COLOR_BGR2BGRA)
    try:
        with Image.open(pfad) as bild:
            if bild.width * bild.height > 40_000_000:
                raise EffektizerFehler("Das Referenzbild ist zu groß (maximal 40 Megapixel).")
            rgba = np.array(ImageOps.exif_transpose(bild).convert("RGBA"))
            return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise EffektizerFehler(f"Das Referenzbild konnte nicht gelesen werden:\n{pfad}\n{e}") from e


class PersonenAdapter:
    """Schnittstelle für lokal installierte Ersatzverfahren.

    vorbereiten: Referenzbild als uint8-BGRA (OpenCV-Kanalreihenfolge) laden.
    anwenden: zieldaten (editierbar) und original (nicht verändern) sind
    BGRA-Frames gleicher Größe. Der Adapter schreibt in zieldaten, erhält
    Transparenz außerhalb seines Eingriffs und liefert True bei Änderung.
    zeit ist die Zeit in Sekunden vor Zeitlupe/Rückwärtslauf. Es werden keine
    Module aus Projektdateien importiert. Anpassung nur über adapter_erstellen.
    """

    def vorbereiten(self, bild, optionen: dict):
        raise NotImplementedError

    def anwenden(self, zieldaten, original, zeit: float) -> bool:
        raise NotImplementedError


class AufkleberAdapter(PersonenAdapter):
    def __init__(self, cv2, np):
        self.cv2, self.np = cv2, np
        self.haar = None
        self.referenz = None
        self.optionen = {}

    def groesstes_gesicht(self, bild):
        cv = self.cv2
        h, w = bild.shape[:2]
        faktor = min(1.0, 720 / max(h, w))
        grau = cv.cvtColor(bild, cv.COLOR_BGRA2GRAY)
        if faktor < 1.0:
            grau = cv.resize(grau, (max(1, round(w * faktor)), max(1, round(h * faktor))),
                             interpolation=cv.INTER_AREA)
        if min(grau.shape) < 24:
            return None
        gesichter = self.haar.detectMultiScale(cv.equalizeHist(grau), scaleFactor=1.12,
                                              minNeighbors=5, minSize=(24, 24))
        if len(gesichter) == 0:
            return None
        x, y, bw, bh = (round(int(i) / faktor)
                        for i in max(gesichter, key=lambda r: int(r[2]) * int(r[3])))
        return max(0, x), max(0, y), min(w - x, bw), min(h - y, bh)

    def vorbereiten(self, bild, optionen: dict):
        self.optionen = optionen
        if optionen["modus"] == FEST:
            self.referenz = bild
            return

        modellname = "haarcascade_frontalface_default.xml"
        kandidaten = []
        cache = Path.home() / ".cache" / "don24crks-magic-video-effectizer" / "opencv"
        kandidaten.append(cache / modellname)
        konfiguriert = os.environ.get("OPENCV_HAAR_CASCADE", "").strip()
        if konfiguriert:
            kandidaten.append(Path(konfiguriert).expanduser())

        basis = getattr(getattr(self.cv2, "data", None), "haarcascades", None)
        if basis:
            kandidaten.append(Path(basis) / modellname)

        cv_datei = getattr(self.cv2, "__file__", None)
        if cv_datei:
            paket = Path(cv_datei).resolve().parent
            kandidaten.extend([
                paket / "data" / "haarcascades" / modellname,
                paket / "data" / modellname,
                paket.parent / "opencv" / "data" / "haarcascades" / modellname,
            ])
        kandidaten.extend([
            Path("/usr/share/opencv4/haarcascades") / modellname,
            Path("/usr/share/opencv/haarcascades") / modellname,
            Path("/usr/local/share/opencv4/haarcascades") / modellname,
            Path(__file__).resolve().parent / modellname,
        ])

        # Jede gefundene Datei tatsächlich mit OpenCV prüfen. Eine vorhandene,
        # aber beschädigte/inkompatible Cache-Datei darf den Download nicht blockieren.
        self.haar = None
        verwendeter_pfad = None
        pruef_fehler = []

        def kaskade_laden(pfad: Path):
            """Lädt nur eine Kaskade, die OpenCV als gültig akzeptiert."""
            try:
                if not pfad.is_file() or pfad.stat().st_size < 1000:
                    return None
                kaskade = self.cv2.CascadeClassifier(str(pfad.resolve()))
                if kaskade.empty():
                    pruef_fehler.append(f"{pfad}: CascadeClassifier.empty() ist True")
                    return None
                return kaskade
            except Exception as exc:
                pruef_fehler.append(f"{pfad}: {type(exc).__name__}: {exc}")
                return None

        # Bereits vorhandene Dateien prüfen (nicht nur den ersten Treffer nehmen).
        for kandidat in kandidaten:
            if kandidat.is_file():
                geladen = kaskade_laden(kandidat)
                if geladen is not None:
                    self.haar = geladen
                    verwendeter_pfad = kandidat.resolve()
                    break

        # Wenn keine lokale Datei funktioniert, frisches Modell laden.
        if self.haar is None:
            ziel = cache / modellname
            urls = (
                "https://raw.githubusercontent.com/opencv/opencv/4.x/data/haarcascades/" + modellname,
                "https://raw.githubusercontent.com/opencv/opencv/master/data/haarcascades/" + modellname,
            )
            download_fehler = []
            try:
                cache.mkdir(parents=True, exist_ok=True)
                for url in urls:
                    temp = None
                    try:
                        request = urllib.request.Request(
                            url, headers={"User-Agent": "don24crks-Magic-Video-Effectizer/1.0"}
                        )
                        with urllib.request.urlopen(request, timeout=30) as antwort:
                            daten = antwort.read(5 * 1024 * 1024 + 1)
                        if len(daten) > 5 * 1024 * 1024:
                            raise ValueError("Download ist unerwartet groß")
                        xml_text = daten.decode("utf-8-sig")
                        if "<opencv_storage" not in xml_text or "<cascade" not in xml_text:
                            raise ValueError("Download enthält keine gültige OpenCV-Haar-Kaskade")
                        fd, tempname = tempfile.mkstemp(prefix=".haar-", suffix=".xml", dir=cache)
                        temp = Path(tempname)
                        with os.fdopen(fd, "wb") as datei:
                            datei.write(daten)
                        # Erst temporäre Datei testen, dann atomar als Cache-Datei ablegen.
                        geladen = kaskade_laden(temp)
                        if geladen is None:
                            raise ValueError("OpenCV lehnt die heruntergeladene Kaskade ab")
                        os.replace(temp, ziel)
                        temp = None
                        self.haar = geladen
                        verwendeter_pfad = ziel.resolve()
                        break
                    except Exception as exc:
                        download_fehler.append(f"{url}: {type(exc).__name__}: {exc}")
                    finally:
                        if temp is not None:
                            temp.unlink(missing_ok=True)
                if self.haar is None:
                    raise OSError("; ".join(download_fehler))
            except Exception as exc:
                details = "\n".join(pruef_fehler + download_fehler)
                raise EffektizerFehler(
                    "OpenCV kann das Haar-Modell nicht laden.\n"
                    f"OpenCV-Version: {getattr(self.cv2, '__version__', 'unbekannt')}\n"
                    f"Cache-Ziel: {ziel}\n"
                    f"Ursache: {exc}\n"
                    + (f"Prüfdetails:\n{details}\n" if details else "")
                    + "Internetverbindung prüfen oder eine gültige "
                    "haarcascade_frontalface_default.xml neben das Programm legen."
                ) from exc

        # Zur Fehlersuche den tatsächlich geladenen Modellpfad im Objekt behalten.
        self.haar_pfad = str(verwendeter_pfad) if verwendeter_pfad else "unbekannt"

        gesicht = self.groesstes_gesicht(bild)
        if not gesicht:
            raise EffektizerFehler("In der Referenz wurde kein frontales Gesicht erkannt. "
                                   "Bitte ein gut beleuchtetes Porträt oder den festen Bildaufkleber wählen.")
        x, y, w, h = gesicht
        self.referenz = bild[y:y+h, x:x+w].copy()
        # Sanfte elliptische Kante, mit eventuell vorhandener Bildtransparenz multipliziert.
        nv = self.np
        yy, xx = nv.ogrid[-1:1:complex(0, h), -1:1:complex(0, w)]
        maske = nv.clip((1 - nv.sqrt((xx / .98)**2 + (yy / .98)**2)) / .28, 0, 1)
        self.referenz[:, :, 3] = nv.rint(self.referenz[:, :, 3] * maske).astype(nv.uint8)

    def anwenden(self, zieldaten, original, zeit: float) -> bool:
        vh, vw = zieldaten.shape[:2]
        if self.haar is not None:
            box = self.groesstes_gesicht(original)
            if box is None:
                return False
            x, y, bw, bh = box
        else:
            rh, rw = self.referenz.shape[:2]
            bw = max(1, round(vw * self.optionen["groesse"] / 100))
            # Ein extrem schmales Porträt nicht höher als das ganze Videobild skalieren.
            bh = max(1, round(bw * rh / rw))
            if bh > vh:
                bw, bh = max(1, round(vh * rw / rh)), vh
            x = round((vw - 1) * self.optionen["x"] / 100 - bw / 2 + .5)
            y = round((vh - 1) * self.optionen["y"] / 100 - bh / 2 + .5)
        l, t, r, b = max(x, 0), max(y, 0), min(vw, x+bw), min(vh, y+bh)
        if l >= r or t >= b:
            return False
        cv, np = self.cv2, self.np
        # Vormultipliziert skalieren: transparente Quellpixel erzeugen keine Farbsäume.
        ref = self.referenz.astype(np.float32) / 255
        ref[:, :, :3] *= ref[:, :, 3:4]
        res = cv.resize(ref, (bw, bh), interpolation=cv.INTER_AREA if bw < ref.shape[1] else cv.INTER_LINEAR)
        src = res[t-y:b-y, l-x:r-x]
        ziel = zieldaten[t:b, l:r]
        dst = ziel.astype(np.float32) / 255
        sa, da = src[:, :, 3:4], dst[:, :, 3:4]
        oa = sa + da * (1-sa)
        premul = src[:, :, :3] + dst[:, :, :3] * da * (1-sa)
        rgb = np.divide(premul, oa, out=np.zeros_like(premul), where=oa > 0)
        ziel[:, :, :3] = np.rint(np.clip(rgb, 0, 1) * 255).astype(np.uint8)
        ziel[:, :, 3:4] = np.rint(oa * 255).astype(np.uint8)
        return bool(np.any(sa > 0))


def adapter_erstellen(cv2, np) -> PersonenAdapter:
    # Bewusster Integrationspunkt für einen separat geprüften lokalen Adapter.
    return AufkleberAdapter(cv2, np)


def chroma_key(bild, optionen: dict, cv2, np):
    hsv = cv2.cvtColor(cv2.cvtColor(bild, cv2.COLOR_BGRA2BGR), cv2.COLOR_BGR2HSV)
    soll = 60 if optionen["farbe"] == "Grün" else 120
    dist = np.abs(hsv[:, :, 0].astype(np.int16) - soll)
    dist = np.minimum(dist, 180 - dist)
    opak = (dist > optionen["toleranz"]) | (hsv[:, :, 1] < 65) | (hsv[:, :, 2] < 32)
    maske = opak.astype(np.uint8) * 255
    r = optionen["weich"]
    if r:
        maske = cv2.GaussianBlur(maske, (2*r+1, 2*r+1), sigmaX=max(.5, r / 2))
    bild[:, :, 3] = ((bild[:, :, 3].astype(np.uint16) * maske + 127) // 255).astype(np.uint8)


def bildrate(info: VideoInfo) -> str:
    return f"{info.fps.numerator}/{info.fps.denominator}"


def audiofilter(p: Projekt, info: VideoInfo, quelle: int, tempo: float) -> str:
    kette = []
    if info.video_vorlauf > 0:
        vorlauf = zahl(info.video_vorlauf)
        kette += [f"atrim=start={vorlauf}", f"asetpts=PTS-{vorlauf}/TB"]
    # Fehlende Samples am Anfang auffüllen, damit Ton und Bild gleichzeitig starten.
    kette += ["aresample=async=1:first_pts=0"]
    if p.aktiv("rueck"):
        kette += ["apad", f"atrim=duration={zahl(info.dauer)}", "areverse", "asetpts=N/SR/TB"]
    rest = tempo
    while rest < .5:
        kette.append("atempo=0.5")
        rest *= 2
    if rest < 1:
        kette.append(f"atempo={zahl(rest)}")
    kette.append("apad")
    return f"[{quelle}:{info.audio_index}]" + ",".join(kette) + "[ton]"


def filtergraph(p: Projekt, info: VideoInfo, raw: bool, audio: bool, tempo: float) -> str:
    transparenz = raw or info.pix_fmt.startswith(
        ("rgba", "bgra", "argb", "abgr", "yuva", "gbrap", "ya", "ayuv", "vuya", "pal8"))
    quelle = "0:v:0" if raw else f"0:{info.index}"
    farbe = p.export["hintergrund"]
    farbkette = []
    if any(p.aktiv(k) for k in ("hell", "kontrast", "saettigung")):
        regs = {ff: zahl(p.wert(k)) for k, ff in (
            ("hell", "brightness"), ("kontrast", "contrast"), ("saettigung", "saturation")
        ) if p.aktiv(k)}
        farbkette.append("eq=" + ":".join(f"{ff}={v}" for ff, v in regs.items()))
    if p.aktiv("unscharf"):
        farbkette.append(f"gblur=sigma={zahl(p.wert('unscharf'))}:steps=2")
    if p.aktiv("grau"):
        farbkette.append("hue=s=0")

    graph = []
    if farbkette and transparenz:
        graph.extend([
            f"[{quelle}]format=bgra,split=2[farben][maske]",
            "[maske]alphaextract[alpha]",
            "[farben]format=yuv444p," + ",".join(farbkette) + ",format=bgra[bunt]",
            "[bunt][alpha]alphamerge[mitalpha]",
        ])
        quelle = "mitalpha"
        farbkette = []

    formen = farbkette
    if raw:
        formen.append(f"setsar={info.sar.numerator}/{info.sar.denominator}:max=10000")
    if p.aktiv("spiegel"):
        formen.append("hflip")
    formen.extend(["settb=AVTB", "setpts=PTS-STARTPTS"])
    if p.aktiv("rueck"):
        if not raw:
            formen.append(f"fps=fps={bildrate(info)}:start_time=0")
        formen.append("reverse")
    if tempo < 1:
        formen.append(f"setpts=PTS/{zahl(tempo)}")
    if p.export["format"] == MKV:
        graph.append(f"[{quelle}]{','.join(formen)},format=bgra[bild]")
    else:
        pad = f"pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=0x{farbe[1:]}"
        if transparenz:
            r, g, b = (int(farbe[n:n+2], 16) for n in (1, 3, 5))
            graph.extend([
                f"[{quelle}]{','.join(formen)},format=bgra,split=2[hinter][vorder]",
                f"[hinter]lutrgb=r={r}:g={g}:b={b}:a=255[einfarbig]",
                "[einfarbig][vorder]overlay=format=rgb:shortest=1,"
                f"format=rgb24,{pad},format=yuv420p[bild]",
            ])
        else:
            if info.breite % 2 or info.hoehe % 2:
                formen.append("format=yuv444p")
            formen += [pad, "format=yuv420p"]
            graph.append(f"[{quelle}]{','.join(formen)}[bild]")
    if audio:
        graph.append(audiofilter(p, info, 1 if raw else 0, tempo))
    return ";".join(graph)


def zeilenleser(kanal, verarbeiten: Callable[[str], None]) -> threading.Thread:
    def lesen():
        try:
            with kanal:
                for roh in kanal:
                    verarbeiten(txt(roh))
        except (OSError, ValueError):
            pass
    t = threading.Thread(target=lesen, daemon=True)
    t.start()
    return t


def frame_fuellen(kanal, puffer: bytearray) -> int:
    ansicht = memoryview(puffer)
    pos = 0
    while pos < len(puffer):
        n = kanal.readinto(ansicht[pos:])
        if not n:
            break
        pos += n
    return pos


def schreiben(kanal, daten):
    ansicht = memoryview(daten).cast("B")
    while len(ansicht):
        n = kanal.write(ansicht)
        if not n:
            raise BrokenPipeError("FFmpeg liest keine Videodaten mehr.")
        ansicht = ansicht[n:]


def exportieren(auftrag: Auftrag, p: Projekt, ziel: Path, ffmpeg: str, ffprobe: str):
    if p.video is None:
        raise EffektizerFehler("Bitte zuerst ein Video importieren.")
    if any(gleicher_pfad(ziel, q) for q in [p.video, *p.referenzen]):
        raise EffektizerFehler("Der Export darf die Originalmedien nicht überschreiben.")
    info = ffprobe_video(auftrag, ffprobe, p.video)
    audio = p.export["audio"] and info.audio_index is not None
    tempo = p.wert("langsam", "faktor") if p.aktiv("langsam") else 1.0
    raw = p.aktiv("chroma") or p.aktiv("person")
    if p.aktiv("rueck"):
        if info.dauer is None:
            raise EffektizerFehler("Rückwärtslauf benötigt eine ermittelbare Videodauer.")
        schaetzung = (info.breite * info.hoehe * 4 * math.ceil(float(info.fps) * info.dauer)
                      + (info.dauer * info.audio_last if audio else 0)) * 1.2
        if schaetzung > 650 * 1024**2:
            raise EffektizerFehler("Rückwärtslauf würde voraussichtlich mehr als 650 MiB puffern. "
                                   "Bitte einen kürzeren/niedriger aufgelösten Clip nutzen oder den Effekt deaktivieren.")
    if raw:
        if info.breite * info.hoehe > 40_000_000:
            raise EffektizerFehler("Die OpenCV-Effekte sind auf maximal 40 Megapixel pro Videobild begrenzt.")
        cv2, np = cv_module()
        cv2.setNumThreads(2)
        adapter = None
        if p.aktiv("person"):
            auftrag.melden("log", "Personenersetzung: einfacher Bild-/Gesichtsaufkleber, kein KI-Modell.")
            if p.referenz is None or not 0 <= p.referenz < len(p.referenzen):
                raise EffektizerFehler("Für die Personenersetzung ein Referenzbild importieren und auswählen.")
            adapter = adapter_erstellen(cv2, np)
            adapter.vorbereiten(referenz_laden(p.referenzen[p.referenz], cv2, np),
                                 p.effekte["person"]["werte"])
    auftrag.pruefen()
    erwartung = info.dauer / tempo if info.dauer else None
    auftrag.melden("log", f"Quelle: {p.video}\nZiel:   {ziel}")
    if raw or p.aktiv("rueck"):
        auftrag.melden("log", f"Verarbeitung in konstanter Bildrate: {bildrate(info)} fps.")
    if p.export["audio"] and not audio:
        auftrag.melden("log", "Keine Audiospur im Quellvideo; Export ohne Ton.")
    if p.export["format"] == MP4:
        auftrag.melden("log", "MP4/AVC1 hat keinen Alpha-Kanal. Hintergrund: " + p.export["hintergrund"])

    fd, name = tempfile.mkstemp(prefix=".effectizer-", suffix=ziel.suffix, dir=ziel.parent)
    os.close(fd)
    tmp = Path(name)
    dekoder = encoder = None
    leser = []
    enc_log, dec_log = deque(maxlen=12), deque(maxlen=12)

    def protokoll(zeile, sammlung):
        if zeile:
            sammlung.append(zeile)
            auftrag.melden("log", "FFmpeg: " + zeile)

    def fortschritt(zeile):
        if erwartung and zeile.startswith("out_time_us="):
            wert = sekunden(zeile.partition("=")[2])
            if wert is not None:
                auftrag.melden("fortschritt", max(0, min(99.5, 100 * wert / 1_000_000 / erwartung)))

    try:
        args = ff_basis(ffmpeg) + ["-y", "-progress", "pipe:1"]
        if raw:
            args += ["-f", "rawvideo", "-pixel_format", "bgra", "-video_size",
                     f"{info.breite}x{info.hoehe}", "-framerate", bildrate(info), "-i", "pipe:0"]
            if audio:
                args += lokales_input(p.video)
        else:
            args += lokales_input(p.video)
        args += ["-filter_complex", filtergraph(p, info, raw, audio, tempo),
                 "-map", "[bild]", "-map_metadata", "-1", "-map_chapters", "-1",
                 "-fps_mode", "vfr", "-enc_time_base", "1:90000", "-threads:v", "4"]
        if audio:
            args += ["-map", "[ton]", "-shortest"]
        if p.export["format"] == MP4:
            args += ["-c:v", "libx264", "-tag:v", "avc1", "-pix_fmt", "yuv420p",
                     "-preset", p.export["preset"], "-crf", str(p.export["crf"]), "-movflags", "+faststart"]
            if audio:
                args += ["-c:a", "aac", "-b:a", "192k"]
            args += ["-f", "mp4"]
        else:
            args += ["-c:v", "ffv1", "-level", "3", "-slicecrc", "1", "-pix_fmt", "bgra"]
            if audio:
                args += ["-c:a", "pcm_s24le"]
            args += ["-f", "matroska"]
        encoder = auftrag.starten(args + [kommandopfad(tmp)], stdin=sp.PIPE if raw else sp.DEVNULL,
                                  stdout=sp.PIPE, stderr=sp.PIPE, bufsize=0)
        leser.append(zeilenleser(encoder.stderr, lambda s: protokoll(s, enc_log)))
        leser.append(zeilenleser(encoder.stdout, fortschritt))
        frame_zahl = treffer = 0
        if raw:
            dec_args = ff_basis(ffmpeg) + lokales_input(p.video) + [
                "-map", f"0:{info.index}", "-an", "-sn", "-vf", "setpts=PTS-STARTPTS,"
                f"fps=fps={bildrate(info)}:start_time=0,scale={info.breite}:{info.hoehe},format=bgra",
                "-c:v", "rawvideo", "-pix_fmt", "bgra", "-threads:v", "1",
                "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1",
            ]
            dekoder = auftrag.starten(dec_args, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE, bufsize=0)
            dec_leser = zeilenleser(dekoder.stderr, lambda s: protokoll(s, dec_log))
            leser.append(dec_leser)
            puffer = bytearray(info.breite * info.hoehe * 4)
            frame = np.frombuffer(puffer, dtype=np.uint8).reshape(info.hoehe, info.breite, 4)
            while True:
                auftrag.pruefen()
                n = frame_fuellen(dekoder.stdout, puffer)
                auftrag.pruefen()
                if n == 0:
                    break
                if n != len(puffer):
                    raise EffektizerFehler("FFmpeg hat ein unvollständiges Videobild geliefert.")
                vorlage = frame.copy() if adapter and p.aktiv("chroma") else frame
                if p.aktiv("chroma"):
                    chroma_key(frame, p.effekte["chroma"]["werte"], cv2, np)
                if adapter:
                    # Bei Bedarf dürfen externe Adapter niemals dasselbe Array verändern und lesen.
                    if vorlage is frame:
                        vorlage = frame.copy()
                    treffer += adapter.anwenden(frame, vorlage, frame_zahl / float(info.fps))
                auftrag.pruefen()
                schreiben(encoder.stdin, puffer)
                frame_zahl += 1
            encoder.stdin.close()
            code = dekoder.wait()
            dec_leser.join()
            auftrag.pruefen()
            if code or frame_zahl == 0:
                raise EffektizerFehler("Video konnte nicht vollständig gelesen werden.\n" +
                                       ("\n".join(dec_log) or "Keine Videobilder erhalten."))
            if adapter:
                auftrag.melden("log", f"Aufkleber in {treffer} von {frame_zahl} Bildern angewendet.")
                if not treffer:
                    auftrag.melden("log", "Kein passendes Gesicht bzw. sichtbarer Aufkleber; Video sonst normal verarbeitet.")
        code = encoder.wait()
        for thread in leser:
            thread.join()
        auftrag.pruefen()
        if code:
            raise EffektizerFehler("FFmpeg konnte nicht exportieren.\n" + ("\n".join(enc_log) or f"Exit-Code {code}"))
        if tmp.stat().st_size == 0:
            raise EffektizerFehler("Der Encoder hat keine Ausgabedaten geschrieben.")
        ergebnis = ffprobe_video(auftrag, ffprobe, tmp)
        if p.export["format"] == MP4 and ergebnis.codec != "h264":
            raise EffektizerFehler("Die Exportprüfung hat keine H.264-Videospur gefunden.")
        if p.export["format"] == MKV and (ergebnis.codec != "ffv1" or ergebnis.pix_fmt != "bgra"):
            raise EffektizerFehler("Die Exportprüfung hat keine FFV1-Spur mit BGRA gefunden.")
        if audio and ergebnis.audio_index is None:
            raise EffektizerFehler("Die ausgewählte Audiospur fehlt im Export.")
        auftrag.einsetzen(tmp, ziel)
        auftrag.melden("fortschritt", 100)
        return ziel
    except BrokenPipeError:
        auftrag.pruefen()
        if encoder:
            try:
                encoder.wait(timeout=2)
            except sp.TimeoutExpired:
                Auftrag.beenden(encoder)
            for thread in leser[:2]:
                thread.join(timeout=1)
        raise EffektizerFehler("FFmpeg hat die Datenverbindung vorzeitig geschlossen.\n"
                               + ("\n".join(enc_log) or "Encoder und Quellmaterial prüfen.")) from None
    finally:
        for prozess in (dekoder, encoder):
            if prozess is not None:
                Auftrag.beenden(prozess)
        for prozess in (dekoder, encoder):
            if prozess is not None:
                prozess.wait()
                if prozess.stdin is not None and not prozess.stdin.closed:
                    prozess.stdin.close()
        for thread in leser:
            thread.join()
        tmp.unlink(missing_ok=True)


class EffectizerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.projekt = Projekt.neu()
        self.projektpfad: Path | None = None
        self.info: VideoInfo | None = None
        self.geaendert = False
        self.foto = None
        self.konfig = konfigurationsdatei()
        self.einstellungen = {"ffmpeg": "ffmpeg", "ffprobe": "ffprobe", "zuletzt": ""}
        self.ereignisse = queue.Queue()
        self.auftrag: Auftrag | None = None
        self.beim_erfolg = None
        self.schliessen_nach_auftrag = False
        self._referenz_zeilen = ()
        self.logfenster = None
        self.logfeld = None
        self.logzeilen = deque(maxlen=1000)

        root.title(TITEL)
        root.geometry("1100x760")
        root.minsize(930, 665)
        root.protocol("WM_DELETE_WINDOW", self.schliessen)
        self.oberflaeche()
        self.konfig_laden()
        self.anzeigen()
        root.after(80, self.ereignisse_lesen)
        self.protokoll("Bereit. Video importieren oder ein gespeichertes Projekt öffnen.")

    def oberflaeche(self):
        style = ttk.Style(self.root)
        style.configure("AppTitle.TLabel", font=("TkDefaultFont", 22, "bold"), foreground=AKZENT)
        style.configure("Accent.TLabel", foreground=AKZENT, font=("TkDefaultFont", 10, "bold"))
        style.configure("Section.TLabelframe.Label", font=("TkDefaultFont", 10, "bold"))
        style.configure("Treeview", rowheight=24)
        self.menue()

        rahmen = ttk.Frame(self.root, padding=(18, 12, 18, 12))
        rahmen.pack(fill="both", expand=True)
        kopf = ttk.Frame(rahmen)
        kopf.pack(fill="x", pady=(0, 12))
        ttk.Label(kopf, text=TITEL, style="AppTitle.TLabel").pack(anchor="w")
        ttk.Label(kopf, text=UNTERTITEL, style="Accent.TLabel").pack(anchor="w", pady=(2, 0))
        self.projekttitel = ttk.Label(kopf)
        self.projekttitel.pack(anchor="w", pady=(3, 0))

        flaeche = ttk.Frame(rahmen)
        flaeche.pack(fill="both", expand=True)
        flaeche.columnconfigure(0, weight=6, minsize=475)
        flaeche.columnconfigure(1, weight=5, minsize=390)
        flaeche.rowconfigure(0, weight=1)
        video = ttk.LabelFrame(flaeche, text="Video · Originalvorschau",
                               style="Section.TLabelframe", padding=10)
        video.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        rechts = ttk.Frame(flaeche)
        rechts.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        rechts.columnconfigure(0, weight=1)
        rechts.rowconfigure(1, weight=1)

        self.videoname = ttk.Label(video, text="Kein Video importiert", wraplength=420)
        self.videoname.pack(anchor="w", fill="x")
        vknopf = ttk.Frame(video)
        vknopf.pack(fill="x", pady=(6, 8))
        ttk.Button(vknopf, text="Video importieren …", command=self.video_import).pack(side="left")
        self.vinfo = ttk.Label(video, text="Datei öffnen, um Videoinformationen zu sehen.", wraplength=440)
        self.vinfo.pack(fill="x", pady=(0, 8))
        vorschaufeld = tk.Frame(video, background="#182625", height=285)
        vorschaufeld.pack(fill="both", expand=True)
        vorschaufeld.pack_propagate(False)
        self.vorschau_bild = tk.Label(vorschaufeld, text="Keine Vorschau", background="#182625",
                                     foreground="#FFFFFF", borderwidth=0)
        self.vorschau_bild.pack(fill="both", expand=True)
        seek = ttk.Frame(video)
        seek.pack(fill="x", pady=(8, 0))
        ttk.Label(seek, text="Position (Sekunden):").pack(side="left")
        self.zeit = tk.StringVar(value="0")
        zeitfeld = ttk.Entry(seek, width=9, textvariable=self.zeit)
        zeitfeld.pack(side="left", padx=6)
        zeitfeld.bind("<Return>", lambda _: self.vorschau_laden())
        zeitfeld.bind("<FocusOut>", lambda _: self.zeit_uebernehmen(stumm=True))
        self.zeit.trace_add("write", lambda *_: self.zeit_uebernehmen(stumm=True))
        ttk.Button(seek, text="Bild anzeigen", command=self.vorschau_laden).pack(side="left")
        ttk.Label(video, text="Effekte werden beim Export angewendet.").pack(anchor="w", pady=(5, 0))

        refbox = ttk.LabelFrame(rechts, text="Referenzbilder · aktive Datei für den Aufkleber",
                                style="Section.TLabelframe", padding=10)
        refbox.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        refzeile = ttk.Frame(refbox)
        refzeile.pack(fill="x")
        self.refliste = tk.Listbox(refzeile, height=3, exportselection=False,
                                   activestyle="none", selectbackground=AKZENT,
                                   selectforeground="#FFFFFF")
        self.refliste.pack(side="left", fill="both", expand=True)
        ref_scroll = ttk.Scrollbar(refzeile, orient="vertical", command=self.refliste.yview)
        ref_scroll.pack(side="right", fill="y")
        self.refliste.configure(yscrollcommand=ref_scroll.set)
        self.refliste.bind("<<ListboxSelect>>", self.referenz_setzen)
        self.refliste.bind("<Double-1>", lambda _: self.referenz_vorschau())
        refbuttons = ttk.Frame(refbox)
        refbuttons.pack(fill="x", pady=(6, 0))
        ttk.Button(refbuttons, text="Importieren …", command=self.bilder_import).pack(side="left")
        ttk.Button(refbuttons, text="Bild ansehen", command=self.referenz_vorschau).pack(side="left", padx=5)
        ttk.Button(refbuttons, text="Entfernen", command=self.bild_entfernen).pack(side="left")
        ttk.Label(refbox, text="Bild-/Gesichtsaufkleber, keine KI-Ersetzung.").pack(anchor="w", pady=(4, 0))

        effbox = ttk.LabelFrame(rechts, text="Effekte · Verarbeitungsreihenfolge",
                                style="Section.TLabelframe", padding=10)
        effbox.grid(row=1, column=0, sticky="nsew")
        listenrahmen = ttk.Frame(effbox)
        listenrahmen.pack(fill="both", expand=True)
        self.effektliste = ttk.Treeview(listenrahmen, columns=("an", "parameter"), selectmode="browse", height=9)
        self.effektliste.heading("#0", text="Effekt", anchor="w")
        self.effektliste.heading("an", text="Aktiv")
        self.effektliste.heading("parameter", text="Parameter", anchor="w")
        self.effektliste.column("#0", width=178, minwidth=145)
        self.effektliste.column("an", width=48, minwidth=42, anchor="center", stretch=False)
        self.effektliste.column("parameter", width=143, minwidth=90)
        self.effektliste.pack(side="left", fill="both", expand=True)
        ts = ttk.Scrollbar(listenrahmen, command=self.effektliste.yview)
        ts.pack(side="right", fill="y")
        self.effektliste.configure(yscrollcommand=ts.set)
        self.effektliste.bind("<Double-1>", lambda e: self.effekt_dialog() if self.effektliste.identify_row(e.y) else None)
        self.effektliste.bind("<space>", self.effekt_wechseln)
        for k, e in EFFEKTE.items():
            self.effektliste.insert("", "end", iid=k, text=e.titel)
        self.effektliste.selection_set("chroma")
        self.effektliste.focus("chroma")
        eb = ttk.Frame(effbox)
        eb.pack(fill="x", pady=(7, 0))
        ttk.Button(eb, text="Aktivieren / deaktivieren", command=self.effekt_wechseln).pack(side="left")
        ttk.Button(eb, text="Parameter …", command=self.effekt_dialog).pack(side="left", padx=6)

        ttk.Separator(rahmen).pack(fill="x", pady=(12, 8))
        export = ttk.Frame(rahmen)
        export.pack(fill="x")
        self.exporttext = ttk.Label(export, style="Accent.TLabel")
        self.exporttext.pack(side="left")
        self.exportknopf = ttk.Button(export, text="Exportieren …", command=self.export_start)
        self.exportknopf.pack(side="right")
        ttk.Button(export, text="Exportoptionen …", command=self.export_dialog).pack(side="right", padx=6)
        tt = ttk.Frame(rahmen)
        tt.pack(fill="x", pady=(7, 0))
        self.status = tk.StringVar(value="Bereit")
        ttk.Label(tt, textvariable=self.status, width=29).pack(side="left")
        self.balken = ttk.Progressbar(tt, maximum=100, mode="determinate")
        self.balken.pack(side="left", fill="x", expand=True, padx=7)
        ttk.Button(tt, text="Protokoll", command=self.protokoll_zeigen).pack(side="right", padx=(5, 0))
        self.abbruchknopf = ttk.Button(tt, text="Abbrechen", command=self.abbrechen, state="disabled")
        self.abbruchknopf.pack(side="right")

    def menue(self):
        leiste = tk.Menu(self.root)
        self.root.configure(menu=leiste)
        self.dateimenu = datei = tk.Menu(leiste, tearoff=False)
        leiste.add_cascade(label="Projekt", menu=datei)
        tasten = (("Neues Projekt", "Ctrl+N", "<Control-n>", self.neu),
                  ("Projekt öffnen …", "Ctrl+O", "<Control-o>", self.oeffnen),
                  ("Zuletzt verwendetes Projekt öffnen", "", "", self.zuletzt_oeffnen),
                  ("Projekt speichern", "Ctrl+S", "<Control-s>", self.speichern),
                  ("Projekt speichern unter …", "Ctrl+Shift+S", "<Control-Shift-S>", self.speichern_unter))
        for label, kuerzel, bind, fn in tasten:
            datei.add_command(label=label, accelerator=kuerzel, command=fn)
            if bind:
                self.root.bind(bind, lambda _, f=fn: (f(), "break")[1])
        datei.add_separator()
        datei.add_command(label="Beenden", command=self.schliessen)
        werkzeug = tk.Menu(leiste, tearoff=False)
        leiste.add_cascade(label="Werkzeuge", menu=werkzeug)
        werkzeug.add_command(label="FFmpeg-Pfade …", command=self.pfade_dialog)
        werkzeug.add_command(label="Protokoll anzeigen", command=self.protokoll_zeigen)
        hilfe = tk.Menu(leiste, tearoff=False)
        leiste.add_cascade(label="Hilfe", menu=hilfe)
        hilfe.add_command(label=f"Über {TITEL}", command=self.ueber)

    def konfig_laden(self):
        try:
            if self.konfig.is_file():
                d = objekt(json.loads(self.konfig.read_text(encoding="utf-8")), "Programmeinstellungen")
                self.einstellungen.update({k: d[k] for k in self.einstellungen
                                           if isinstance(d.get(k), str) and "\0" not in d[k]})
        except (OSError, UnicodeError, ValueError, EffektizerFehler) as e:
            self.protokoll(f"Programmeinstellungen konnten nicht geladen werden: {e}")

    def konfig_speichern(self):
        try:
            self.konfig.parent.mkdir(parents=True, exist_ok=True)
            json_schreiben(self.konfig, self.einstellungen)
        except OSError as e:
            self.protokoll(f"Programmeinstellungen konnten nicht gespeichert werden: {e}")
            messagebox.showwarning(TITEL, "Programmeinstellungen konnten nicht gespeichert werden.\n"
                                   "Details stehen im Protokoll.", parent=self.root)

    def ff_tools(self, *, probe=True):
        return (programm_finden(self.einstellungen["ffmpeg"], "ffmpeg"),
                programm_finden(self.einstellungen["ffprobe"], "ffprobe") if probe else None)

    def anzeigen(self):
        self.markieren(self.geaendert)
        pfad = self.projekt.video
        self.videoname.configure(text=pfad.name if pfad else "Kein Video importiert")
        self.vinfo.configure(text=self.info.beschreibung() if self.info else (
            "Videoinformationen noch nicht verfügbar." if pfad else "Datei öffnen, um Videoinformationen zu sehen."))
        zeilen = tuple(self.projekt.referenzen)
        if zeilen != self._referenz_zeilen:
            self.refliste.delete(0, "end")
            for ref in zeilen:
                self.refliste.insert("end", ref.name + (" (fehlt)" if not ref.is_file() else ""))
            self._referenz_zeilen = zeilen
        i = self.projekt.referenz
        soll = () if i is None else (i,)
        if self.refliste.curselection() != soll:
            self.refliste.selection_clear(0, "end")
            if i is not None:
                self.refliste.selection_set(i)
                self.refliste.see(i)
        for k, e in EFFEKTE.items():
            eintrag = self.projekt.effekte[k]
            werte = eintrag["werte"]
            if k == "chroma":
                text = f"{werte['farbe']} · T {werte['toleranz']} · {werte['weich']} px"
            elif k == "person":
                text = "Gesicht (Haar)" if werte["modus"] == GESICHT else f"Fest · {werte['groesse']} %"
            else:
                text = " / ".join(str(werte[f.schluessel]).replace(".", ",") for f in e.felder) or "—"
            self.effektliste.item(k, values=("An" if eintrag["aktiv"] else "Aus", text))
        exp = self.projekt.export
        ziel = "MP4 · H.264/AVC1 · ohne Alpha" if exp["format"] == MP4 else "MKV · FFV1 · mit Alpha"
        self.exporttext.configure(text=ziel + ("  /  Audio übernehmen" if exp["audio"] else "  /  ohne Audio"))
        self.dateimenu.entryconfigure(2, state="normal" if self.einstellungen["zuletzt"] else "disabled")
        self.exportknopf.configure(state="normal" if pfad and self.auftrag is None else "disabled")

    def markieren(self, veraendert=True):
        self.geaendert = veraendert
        titel = self.projektpfad.name if self.projektpfad else "Unbenanntes Projekt"
        plus = "  *" if veraendert else ""
        self.projekttitel.configure(text=titel + plus)
        self.root.title(f"{TITEL} — {titel}{plus}")

    def darf_aendern(self):
        if self.auftrag is None:
            return True
        messagebox.showinfo(TITEL, "Bitte den laufenden Vorgang beenden oder abbrechen.", parent=self.root)
        return False

    def speichern_bestaetigen(self):
        if not self.geaendert:
            return True
        wahl = messagebox.askyesnocancel(TITEL, "Änderungen am aktuellen Projekt speichern?", parent=self.root)
        return False if wahl is None else self.speichern() if wahl else True

    def projekt_setzen(self, projekt: Projekt, pfad: Path | None):
        self.projekt, self.projektpfad = projekt, pfad
        self.geaendert = False
        self.info = None
        self.foto = None
        self.vorschau_bild.configure(image="", text="Keine Vorschau")
        self.zeit.set(zahl(projekt.vorschauzeit).replace(".", ","))
        self.anzeigen()

    def neu(self):
        if self.darf_aendern() and self.speichern_bestaetigen():
            self.projekt_setzen(Projekt.neu(), None)
            self.status.set("Neues Projekt")

    def oeffnen(self):
        if not self.darf_aendern():
            return
        name = filedialog.askopenfilename(parent=self.root, title="Projekt öffnen", filetypes=DATEITYPEN_PROJEKT)
        if name:
            self.projekt_oeffnen(name)

    def zuletzt_oeffnen(self):
        if self.einstellungen["zuletzt"] and self.darf_aendern():
            self.projekt_oeffnen(self.einstellungen["zuletzt"])

    def projekt_oeffnen(self, name):
        try:
            pfad = absolut(name)
            projekt = projekt_lesen(pfad)
        except (OSError, UnicodeError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(f"Projekt konnte nicht geöffnet werden:\n{e}")
            return
        if not self.speichern_bestaetigen():
            return
        self.projekt_setzen(projekt, pfad)
        self.zuletzt_setzen(pfad)
        self.status.set("Projekt geöffnet")
        self.protokoll(f"Projekt geöffnet: {pfad}")
        for ref in projekt.referenzen:
            if not ref.is_file():
                self.protokoll(f"Referenz fehlt: {ref}")
        if projekt.video:
            if projekt.video.is_file():
                self.vorschau_laden()
            else:
                self.fehler(f"Das Projekt wurde geöffnet, aber das Video fehlt:\n{projekt.video}\n"
                            "Bitte die Datei erneut importieren.")

    def zuletzt_setzen(self, pfad: Path):
        if self.einstellungen["zuletzt"] != str(pfad):
            self.einstellungen["zuletzt"] = str(pfad)
            self.konfig_speichern()
        self.anzeigen()

    def speichern(self):
        if self.projektpfad is None:
            return self.speichern_unter()
        return self.speichern_in(self.projektpfad)

    def speichern_unter(self):
        name = filedialog.asksaveasfilename(parent=self.root, title="Projekt speichern unter",
                                            initialfile=self.projektpfad.name if self.projektpfad else "Projekt.json",
                                            defaultextension=".json", filetypes=DATEITYPEN_PROJEKT)
        if name:
            try:
                pfad = absolut(name)
                if pfad.suffix.lower() != ".json":
                    raise EffektizerFehler("Projektdateien benötigen die Endung .json.")
                return self.speichern_in(pfad)
            except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
                self.fehler(str(e))
        return False

    def speichern_in(self, pfad: Path):
        try:
            self.zeit_uebernehmen()
            projekt_speichern(self.projekt, pfad)
            self.projektpfad = pfad
            self.markieren(False)
            self.zuletzt_setzen(pfad)
            self.protokoll(f"Projekt gespeichert: {pfad}")
            if self.auftrag is None:
                self.status.set("Projekt gespeichert")
            return True
        except (OSError, UnicodeError, ValueError, EffektizerFehler) as e:
            self.fehler(f"Projekt konnte nicht gespeichert werden:\n{e}")
            return False

    def video_import(self):
        if not self.darf_aendern():
            return
        name = filedialog.askopenfilename(parent=self.root, title="Video importieren", filetypes=DATEITYPEN_VIDEO)
        if not name:
            return
        try:
            video = absolut(name)
            medium_pruefen(video, "Videodatei")
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(str(e))
            return
        self.projekt.video = video
        self.projekt.vorschauzeit = 0.0
        self.zeit.set("0")
        self.info, self.foto = None, None
        self.vorschau_bild.configure(image="", text="Keine Vorschau")
        self.markieren()
        self.anzeigen()
        self.vorschau_laden()

    def bilder_import(self):
        if not self.darf_aendern():
            return
        namen = filedialog.askopenfilenames(parent=self.root, title="Referenzbilder importieren",
                                            filetypes=DATEITYPEN_BILD)
        if not namen:
            return
        hinzu = []
        try:
            for name in namen:
                pfad = absolut(name)
                medium_pruefen(pfad, "Referenzbild")
                if pfad not in self.projekt.referenzen and pfad not in hinzu:
                    hinzu.append(pfad)
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(str(e))
            return
        if hinzu:
            if self.projekt.referenz is None:
                self.projekt.referenz = len(self.projekt.referenzen)
            self.projekt.referenzen.extend(hinzu)
            self.markieren()
            self.anzeigen()

    def referenz_setzen(self, _):
        auswahl = self.refliste.curselection()
        if auswahl and self.projekt.referenz != auswahl[0]:
            self.projekt.referenz = auswahl[0]
            self.markieren()

    def bild_entfernen(self):
        if not self.darf_aendern() or self.projekt.referenz is None:
            return
        i = self.projekt.referenz
        del self.projekt.referenzen[i]
        rest = len(self.projekt.referenzen)
        self.projekt.referenz = min(i, rest-1) if rest else None
        self.markieren()
        self.anzeigen()

    def zeit_uebernehmen(self, stumm=False):
        try:
            wert = Feld("zeit", "Vorschauposition in Sekunden", 0.0, 0, 10**9).pruefen(self.zeit.get())
        except EffektizerFehler:
            if stumm:
                return
            raise
        if wert != self.projekt.vorschauzeit:
            self.projekt.vorschauzeit = wert
            self.markieren()

    def vorschau_laden(self):
        if not self.darf_aendern():
            return
        pfad = self.projekt.video
        if pfad is None:
            self.fehler("Bitte zuerst ein Video importieren.")
            return
        try:
            self.zeit_uebernehmen()
            ff, probe = self.ff_tools()
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(str(e))
            return
        zeit = self.projekt.vorschauzeit

        def suchen(a):
            info = ffprobe_video(a, probe, pfad)
            a.melden("info", info)
            if info.dauer is not None and zeit >= info.dauer:
                raise EffektizerFehler("Die Position liegt am oder nach dem Videoende. Bitte früher wählen.")
            return vorschau(a, ff, pfad, info, zeit)

        def fertig(png):
            self.foto = tk.PhotoImage(master=self.root, data=base64.b64encode(png))
            self.vorschau_bild.configure(image=self.foto, text="")
            self.status.set(f"Originalvorschau · {zeit:.2f} s")

        self.auftrag_start("Lade Originalvorschau …", suchen, fertig)

    def referenz_vorschau(self):
        if not self.darf_aendern() or self.projekt.referenz is None:
            return
        pfad = self.projekt.referenzen[self.projekt.referenz]
        try:
            ff, _ = self.ff_tools(probe=False)
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(str(e))
            return

        def fertig(png):
            fenster = tk.Toplevel(self.root)
            fenster.title("Referenzbild — " + pfad.name)
            fenster.transient(self.root)
            fenster.foto = tk.PhotoImage(master=fenster, data=base64.b64encode(png))
            ttk.Label(fenster, image=fenster.foto, padding=(12, 12, 12, 6)).pack()
            ttk.Label(fenster, text=str(pfad), wraplength=720, padding=(12, 0, 12, 8)).pack()
            ttk.Button(fenster, text="Schließen", command=fenster.destroy).pack(pady=(0, 12))
            self.status.set("Referenzbild angezeigt")

        self.auftrag_start("Lade Referenzbild …", lambda a: vorschau(a, ff, pfad, None, 0), fertig)

    def gewaehlt(self):
        auswahl = self.effektliste.selection()
        return auswahl[0] if auswahl else None

    def effekt_wechseln(self, _=None):
        k = self.gewaehlt()
        if k and self.darf_aendern():
            eintrag = self.projekt.effekte[k]
            eintrag["aktiv"] = not eintrag["aktiv"]
            self.markieren()
            self.anzeigen()
        return "break"

    def dialog(self, titel: str, ausfuellen: Callable):
        fenster = tk.Toplevel(self.root)
        fenster.title(titel)
        fenster.transient(self.root)
        fenster.resizable(False, False)
        box = ttk.Frame(fenster, padding=16)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=titel, style="Accent.TLabel").pack(anchor="w", pady=(0, 8))
        speichern = ausfuellen(fenster, box)
        knoepfe = ttk.Frame(box)
        knoepfe.pack(anchor="e", pady=(13, 0))

        def anwenden(_=None):
            try:
                speichern()
            except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
                messagebox.showerror(TITEL, str(e), parent=fenster)
            else:
                fenster.destroy()
            return "break"

        ttk.Button(knoepfe, text="Abbrechen", command=fenster.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(knoepfe, text="Übernehmen", command=anwenden).pack(side="left")
        fenster.bind("<Return>", anwenden)
        fenster.bind("<Escape>", lambda _: fenster.destroy())
        fenster.wait_visibility()
        fenster.grab_set()
        fenster.focus_set()

    @staticmethod
    def formularfeld(rahmen, zeile, name, variable, auswahl=(), breite=29):
        ttk.Label(rahmen, text=name).grid(row=zeile, column=0, sticky="w", pady=3, padx=(0, 12))
        if auswahl:
            w = ttk.Combobox(rahmen, textvariable=variable, values=auswahl, width=breite, state="readonly")
        else:
            w = ttk.Entry(rahmen, textvariable=variable, width=breite+2)
        w.grid(row=zeile, column=1, sticky="w", pady=3)
        return w

    def effekt_dialog(self):
        k = self.gewaehlt()
        if not k or not self.darf_aendern():
            return
        e = EFFEKTE[k]

        def inhalt(fenster, box):
            ttk.Label(box, text=e.hinweis, wraplength=460, justify="left").pack(anchor="w", pady=(0, 8))
            jetzt = self.projekt.effekte[k]
            aktiv = tk.BooleanVar(fenster, value=jetzt["aktiv"])
            ttk.Checkbutton(box, text="Effekt aktiv", variable=aktiv).pack(anchor="w", pady=(0, 6))
            formular = ttk.Frame(box)
            formular.pack(anchor="w")
            vars_ = {}
            for zeile, feld in enumerate(e.felder):
                variable = tk.StringVar(fenster, value=str(jetzt["werte"][feld.schluessel]).replace(
                    ".", "," if not feld.auswahl else "."))
                vars_[feld.schluessel] = variable
                self.formularfeld(formular, zeile, feld.titel, variable, feld.auswahl)

            def speichern():
                werte = {f.schluessel: f.pruefen(vars_[f.schluessel].get()) for f in e.felder}
                stand = {"aktiv": aktiv.get(), "werte": werte}
                if stand != jetzt:
                    self.projekt.effekte[k] = stand
                    self.markieren()
                    self.anzeigen()
            return speichern

        self.dialog(e.titel, inhalt)

    def export_dialog(self):
        if not self.darf_aendern():
            return

        def inhalt(fenster, box):
            ttk.Label(box, text="MP4/H.264 speichert normalerweise kein Alpha. Transparente Stellen "
                      "werden in MP4 mit der Hintergrundfarbe ausgefüllt. Für verlustfreies Video "
                      "mit echtem Alpha MKV/FFV1 wählen.", wraplength=465, justify="left").pack(anchor="w", pady=(0, 8))
            d = self.projekt.export
            form = ttk.Frame(box)
            form.pack(anchor="w")
            fmt = tk.StringVar(fenster, d["format"])
            audio = tk.BooleanVar(fenster, d["audio"])
            crf = tk.StringVar(fenster, d["crf"])
            preset = tk.StringVar(fenster, d["preset"])
            bg = tk.StringVar(fenster, d["hintergrund"])
            self.formularfeld(form, 0, "Exportformat", fmt, (MP4, MKV))
            crf_box = self.formularfeld(form, 1, "x264-Qualität / CRF (0–51)", crf)
            pre_box = self.formularfeld(form, 2, "x264-Preset", preset,
                                        ("ultrafast", "veryfast", "fast", "medium", "slow", "veryslow"))
            bg_box = self.formularfeld(form, 3, "MP4-Hintergrund (#RRGGBB)", bg)

            def farbe():
                start = bg.get() if re.fullmatch(r"#[0-9a-fA-F]{6}", bg.get()) else "#000000"
                _, wahl = colorchooser.askcolor(start, title="MP4-Hintergrund", parent=fenster)
                if wahl:
                    bg.set(wahl)
            waehlen = ttk.Button(form, text="Wählen …", command=farbe)
            waehlen.grid(row=3, column=2, padx=(5, 0))
            ttk.Checkbutton(box, text="Erste Audiospur übernehmen (AAC in MP4 / PCM in MKV)",
                            variable=audio).pack(anchor="w", pady=(8, 0))

            def sperren(*_):
                mp4 = fmt.get() == MP4
                for w in (crf_box, bg_box, waehlen):
                    w.configure(state="normal" if mp4 else "disabled")
                pre_box.configure(state="readonly" if mp4 else "disabled")

            fmt.trace_add("write", sperren)
            sperren()

            def speichern():
                if fmt.get() == MKV:
                    crf.set(d["crf"])
                    preset.set(d["preset"])
                    bg.set(d["hintergrund"])
                stand = export_pruefen({"format": fmt.get(), "audio": audio.get(), "crf": crf.get(),
                                        "preset": preset.get(), "hintergrund": bg.get().strip()})
                if stand != d:
                    self.projekt.export = stand
                    self.markieren()
                    self.anzeigen()
            return speichern

        self.dialog("Exportoptionen", inhalt)

    def export_start(self):
        if not self.darf_aendern() or not self.projekt.video:
            return
        try:
            ff, probe = self.ff_tools()
            p = self.projekt
            suffix = ".mp4" if p.export["format"] == MP4 else ".mkv"
            name = filedialog.asksaveasfilename(
                parent=self.root, title="Video exportieren", initialdir=str(p.video.parent),
                initialfile=p.video.stem + "-Effekte" + suffix, defaultextension=suffix,
                filetypes=[(p.export["format"], "*" + suffix)],
            )
            if not name:
                return
            ziel = absolut(name)
            if ziel.suffix.lower() != suffix:
                raise EffektizerFehler(f"Das gewählte Exportformat benötigt die Endung {suffix}.")
            if self.projektpfad and gleicher_pfad(ziel, self.projektpfad):
                raise EffektizerFehler("Die Projektdatei darf nicht überschrieben werden.")
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(str(e))
            return
        # Der Worker verwendet während des Exports ausschließlich diesen Projektstand.
        snapshot = Projekt(p.video, list(p.referenzen), p.referenz,
                           {k: {"aktiv": e["aktiv"], "werte": dict(e["werte"])} for k, e in p.effekte.items()},
                           dict(p.export), p.vorschauzeit)

        def fertig(pfad):
            self.status.set("Export abgeschlossen")
            self.protokoll(f"Export fertig: {pfad}")
            if not self.schliessen_nach_auftrag:
                messagebox.showinfo(TITEL, f"Export abgeschlossen:\n{pfad}", parent=self.root)

        self.auftrag_start("Export läuft …", lambda a: exportieren(a, snapshot, ziel, ff, probe), fertig)

    def pfade_dialog(self):
        if not self.darf_aendern():
            return

        def inhalt(fenster, box):
            ttk.Label(box, text="Programmname für die PATH-Suche oder vollständigen Pfad zur "
                      "ausführbaren Datei eingeben. Diese Pfade werden nicht aus Projekten geladen.",
                      wraplength=480, justify="left").pack(anchor="w", pady=(0, 8))
            form = ttk.Frame(box)
            form.pack(anchor="w")
            vars_ = {}

            def waehlen(k):
                p = filedialog.askopenfilename(parent=fenster, title=f"{k} auswählen")
                if p:
                    vars_[k].set(p)

            for i, k in enumerate(("ffmpeg", "ffprobe")):
                vars_[k] = tk.StringVar(fenster, self.einstellungen[k])
                self.formularfeld(form, i, k, vars_[k], breite=42)
                ttk.Button(form, text="Datei …", command=lambda k=k: waehlen(k)).grid(row=i, column=2, padx=(5, 0))

            def speichern():
                daten = {k: var.get().strip() or k for k, var in vars_.items()}
                for k, pfad in daten.items():
                    programm_finden(pfad, k)
                self.einstellungen.update(daten)
                self.konfig_speichern()
                self.protokoll("FFmpeg- und FFprobe-Pfade gespeichert.")
            return speichern

        self.dialog("FFmpeg-Pfade", inhalt)

    def ueber(self):
        messagebox.showinfo(f"Über {TITEL}", f"{TITEL}\n{UNTERTITEL}", parent=self.root)

    def protokoll(self, meldung: str):
        for zeile in meldung.splitlines():
            self.logzeilen.append(zeile)
        if self.logfeld is not None and self.logfeld.winfo_exists():
            feld = self.logfeld
            feld.configure(state="normal")
            feld.insert("end", meldung + "\n")
            anzahl = int(feld.index("end-1c").split(".")[0])
            if anzahl > 1001:
                feld.delete("1.0", f"{anzahl-999}.0")
            feld.see("end")
            feld.configure(state="disabled")

    def protokoll_zeigen(self):
        if self.logfenster is not None and self.logfenster.winfo_exists():
            self.logfenster.deiconify()
            self.logfenster.lift()
            return
        self.logfenster = fenster = tk.Toplevel(self.root)
        fenster.title(f"Protokoll — {TITEL}")
        fenster.geometry("825x400")
        box = ttk.Frame(fenster, padding=12)
        box.pack(fill="both", expand=True)
        felder = ttk.Frame(box)
        felder.pack(fill="both", expand=True)
        self.logfeld = feld = tk.Text(felder, wrap="word", font="TkFixedFont", padx=8, pady=8)
        scroll = ttk.Scrollbar(felder, command=feld.yview)
        feld.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        feld.pack(side="left", fill="both", expand=True)
        if self.logzeilen:
            feld.insert("end", "\n".join(self.logzeilen) + "\n")
        feld.configure(state="disabled")
        feld.see("end")
        ttk.Button(box, text="Schließen", command=fenster.destroy).pack(anchor="e", pady=(7, 0))

    def fehler(self, meldung):
        self.protokoll("Fehler: " + meldung)
        messagebox.showerror(TITEL, meldung, parent=self.root)

    def auftrag_start(self, status, verarbeiten: Callable, erfolg: Callable):
        if self.auftrag is not None:
            return
        q = self.ereignisse
        a = self.auftrag = Auftrag(lambda art, wert: q.put((art, wert)))
        self.beim_erfolg = erfolg
        self.status.set(status)
        self.balken.configure(mode="indeterminate", value=0)
        self.balken.start(13)
        self.abbruchknopf.configure(state="normal")
        self.exportknopf.configure(state="disabled")

        def arbeiten():
            try:
                resultat = verarbeiten(a)
                if not a.veroeffentlicht:
                    a.pruefen()
                ergebnis = ("erfolg", resultat)
            except Abgebrochen:
                ergebnis = ("abbruch", None)
            except Exception as exc:
                if a.gestoppt.is_set():
                    ergebnis = ("abbruch", None)
                else:
                    ergebnis = ("fehler", str(exc) if isinstance(exc, EffektizerFehler)
                                else f"Vorgang fehlgeschlagen ({type(exc).__name__}): {exc}")
            finally:
                try:
                    a.aufraeumen()
                except OSError as exc:
                    q.put(("log", f"Hinweis beim Schließen des Prozesses: {exc}"))
            q.put(ergebnis)

        threading.Thread(target=arbeiten, daemon=True).start()

    def ereignisse_lesen(self):
        for _ in range(140):  # Logfluten sollen die GUI nicht blockieren.
            try:
                art, wert = self.ereignisse.get_nowait()
            except queue.Empty:
                break
            if art == "log":
                self.protokoll(wert)
            elif art == "info":
                self.info = wert
                self.anzeigen()
            elif art == "fortschritt":
                if str(self.balken["mode"]) != "determinate":
                    self.balken.stop()
                    self.balken.configure(mode="determinate")
                self.balken.configure(value=wert)
            else:
                cb = self.beim_erfolg
                self.auftrag = self.beim_erfolg = None
                self.balken.stop()
                wert_balken = 100 if art == "erfolg" and isinstance(wert, Path) else 0
                self.balken.configure(mode="determinate", value=wert_balken)
                self.abbruchknopf.configure(state="disabled")
                self.anzeigen()
                if art == "erfolg":
                    try:
                        if cb:
                            cb(wert)
                    except tk.TclError as e:
                        self.status.set("Vorschau fehlgeschlagen")
                        self.fehler(f"Bild konnte nicht angezeigt werden:\n{e}")
                elif art == "abbruch":
                    self.status.set("Abgebrochen")
                    self.protokoll("Vorgang abgebrochen. Nicht fertiggestellte Exporte wurden verworfen.")
                elif art == "fehler":
                    self.status.set("Fehlgeschlagen")
                    if self.schliessen_nach_auftrag:
                        self.protokoll(wert)
                    else:
                        self.fehler(wert)
                if self.schliessen_nach_auftrag:
                    self.root.destroy()
                    return
        self.root.after(80, self.ereignisse_lesen)

    def abbrechen(self):
        if self.auftrag and self.auftrag.abbrechen():
            self.abbruchknopf.configure(state="disabled")
            self.status.set("Breche ab …")

    def schliessen(self):
        if self.auftrag:
            if not messagebox.askyesno(TITEL, "Laufenden Vorgang abbrechen und Programm schließen?",
                                       parent=self.root):
                return
            if self.speichern_bestaetigen():
                if self.auftrag:
                    self.schliessen_nach_auftrag = True
                    self.abbrechen()
                else:
                    self.root.destroy()
        elif self.speichern_bestaetigen():
            self.root.destroy()


def selbsttest() -> int:
    """Erzeugt kurze Testmedien und führt einen echten End-to-End-Export aus."""
    ff = programm_finden("ffmpeg", "ffmpeg")
    probe = programm_finden("ffprobe", "ffprobe")
    a = Auftrag(lambda art, wert: print(wert) if art == "log" else None)
    try:
        with tempfile.TemporaryDirectory(prefix="effectizer-test-") as verzeichnis:
            basis = Path(verzeichnis)
            p = Projekt.neu()
            p.video = basis / "Testvideo mit Ton.mkv"
            a.erfassen(ff_basis(ff) + [
                "-f", "lavfi", "-i", "color=c=lime:s=160x96:r=12:d=1",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1",
                "-vf", "drawbox=x=60:y=24:w=40:h=48:color=red:t=fill",
                "-c:v", "ffv1", "-threads:v", "1", "-c:a", "pcm_s16le", str(p.video),
            ], "Testvideo erzeugen")
            p.effekte["spiegel"]["aktiv"] = True
            p.effekte["langsam"]["aktiv"] = True
            p.effekte["rueck"]["aktiv"] = True
            p.effekte["hell"]["aktiv"] = True
            projektdatei = basis / "Projekt.json"
            projekt_speichern(p, projektdatei)
            p = projekt_lesen(projektdatei)
            info = ffprobe_video(a, probe, p.video)
            png = vorschau(a, ff, p.video, info, .3)
            print(f"Projekt geladen; Testvorschau: {len(png)} Byte PNG.")
            mp4 = basis / "Testexport.mp4"
            exportieren(a, p, mp4, ff, probe)
            daten = json.loads(a.erfassen([probe, "-v", "error", "-show_streams", "-of", "json", str(mp4)],
                                         "MP4-Kontrolle"))
            v, ton = daten["streams"]
            if (v.get("codec_name"), v.get("codec_tag_string"), v.get("pix_fmt"), ton.get("codec_name")) != (
                    "h264", "avc1", "yuv420p", "aac"):
                raise EffektizerFehler("MP4-Test: falsche Video-/Audioparameter.")
            d = sekunden(v.get("duration"))
            if d is None or abs(d - 2) > .19:
                raise EffektizerFehler(f"MP4-Test: falsche Videodauer ({d}).")
            print("MP4 geprüft: H.264/AVC1, yuv420p, AAC, Zeitlupe und Rückwärtslauf.")
            try:
                cv_module()
            except EffektizerFehler:
                print("Alpha-Test übersprungen: OpenCV/NumPy fehlen.")
                return 0
            p.export["format"] = MKV
            p.effekte["chroma"]["aktiv"] = True
            p.effekte["langsam"]["aktiv"] = False
            p.effekte["rueck"]["aktiv"] = False
            p.effekte["chroma"]["werte"]["weich"] = 1
            p.effekte["unscharf"]["aktiv"] = True
            p.effekte["person"]["aktiv"] = True
            p.effekte["person"]["werte"].update(modus=FEST, x=82, y=40, groesse=12)
            bildpfad = basis / "Referenz – blau.png"
            a.erfassen(ff_basis(ff) + ["-f", "lavfi", "-i", "color=blue:s=32x32",
                                      "-frames:v", "1", "-c:v", "png", "-threads:v", "1",
                                      "-update", "1", str(bildpfad)], "Referenz erzeugen")
            p.referenzen, p.referenz = [bildpfad], 0
            mkv = basis / "Testexport mit Alpha.mkv"
            b = Auftrag(a.melden)
            try:
                exportieren(b, p, mkv, ff, probe)
            finally:
                b.aufraeumen()
            frame = a.erfassen(ff_basis(ff) + lokales_input(mkv) + [
                "-map", "0:v:0", "-frames:v", "1", "-pix_fmt", "bgra", "-c:v", "rawvideo",
                "-threads:v", "1", "-f", "rawvideo", "pipe:1"], "Alpha-Kontrolle")
            if len(frame) != 160*96*4 or frame[3] != 0 or frame[(48*160+80)*4+3] != 255:
                raise EffektizerFehler("Alpha-Test: Farbmaske nicht wie erwartet.")
            if frame[(38*160+29)*4+3] != 255:
                raise EffektizerFehler("Alpha-Test: Bildaufkleber fehlt.")
            print("MKV geprüft: FFV1/BGRA, transparente Ecken und deckender, gespiegelter Bildaufkleber.")
        return 0
    finally:
        a.aufraeumen()


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{TITEL} — {UNTERTITEL}")
    parser.add_argument("--selbsttest", action="store_true", help="FFmpeg-Export an kurzen Testmedien prüfen.")
    args = parser.parse_args()
    if args.selbsttest:
        try:
            return selbsttest()
        except (EffektizerFehler, OSError, ValueError) as e:
            print(f"Selbsttest fehlgeschlagen: {e}", file=sys.stderr)
            return 1
    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f"Desktop konnte nicht gestartet werden. Tk und eine grafische Sitzung sind erforderlich.\n{e}",
              file=sys.stderr)
        return 1
    EffectizerApp(root)
    root.mainloop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
