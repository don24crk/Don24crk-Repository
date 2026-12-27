#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# don24crk Magic Super Video Editor Pro — coded by don24crk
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
#    python3.12 -m pip install opencv-python numpy Pillow onnxruntime
#    Windows: py -3.12 -m pip install opencv-python numpy Pillow onnxruntime
#    onnxruntime wird nur für das KI-Kolorieren gebraucht.
#    Pillow ist optional und berücksichtigt u. a. die EXIF-Bildausrichtung.
# 4. Start: python3.12 don24crks-Magic-Video-Effectizer.py
#    Windows: py -3.12 don24crks-Magic-Video-Effectizer.py
#    Rauchtest ohne Desktop: denselben Befehl mit --selbsttest starten.
# 5. Video und ggf. Referenzbilder importieren, Referenz auswählen, Effekte
#    per Doppelklick einstellen und aktivieren, Projekt (*.json) speichern.
#    Die Vorschau zeigt das Original. Exportformat unter „Exportoptionen“ wählen.

from __future__ import annotations

import argparse
import base64
from collections import deque
import copy
from dataclasses import dataclass, field
import errno
from fractions import Fraction
import hashlib
import importlib.util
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
import traceback
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk
from typing import Callable
import urllib.request

TITEL = "don24crk Magic Super Video Editor Pro"
UNTERTITEL = "coded by don24crk"
SIGNATUR = "don24crk-magic-super-video-editor-pro"
MP4 = "MP4 · H.264/H.265"
MKV = "MKV · FFV1 mit Alpha"
GESICHT = "Gesichtsaufkleber"
GESICHT_ALT = "Gesichtsaufkleber (Haar)"
YUNET_NAME = "face_detection_yunet_2023mar.onnx"
YUNET_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/"
    "models/face_detection_yunet/" + YUNET_NAME
)
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
D_PERSON = "Person (Kopf und Oberkörper)"
D_GESICHT = "Nur Gesicht"
DEOLDIFY_VIDEO_NAME = "deoldify_video_fp16.onnx"
DEOLDIFY_STABLE_NAME = "deoldify_stable_fp16.onnx"
HAUT_NAME = "selfie_multiclass.onnx"
HAUT_URL = (
    "https://github.com/alphacharly91-create/pixel-studio-ai-models/releases/"
    "download/segment-v1/" + HAUT_NAME
)
HAUT_SHA256 = "15172dbc8614bedf552d83929b8466076ab2847c167844951dd4ff71eb898c1e"
VORGABE_FARBEN = {
    "Grau": (0, 0),
    "Braun": (13, 23),
    "Blau": (4, -36),
    "Beige": (3, 17),
    "Rot": (48, 32),
    "Grün": (-28, 24),
    "Gelb": (-3, 52),
    "Rosa": (28, 2),
}
KI_STUFEN = {"Schnell (256)": 256, "Gut (384)": 384, "Fein (512)": 512}
H_HIMMEL = "Himmel (erzeugt)"
H_VIDEO = "Originalvideo"
H_BILD = "Aktives Referenzbild"
S_FEST = "Feste Position"
S_MARKE = "Farbmarkierung verfolgen"
KLINGEN = {
    "Blau": (255, 110, 20),
    "Grün": (40, 255, 40),
    "Rot": (30, 30, 255),
    "Violett": (255, 40, 180),
}
MARKEN = {"Orange": 14, "Grün": 60, "Blau": 110, "Pink": 165}
FEST = "Fester Bildaufkleber"
AKZENT = "#7B61FF"
UI_BG = "#10131C"
UI_PANEL = "#191D29"
UI_INPUT = "#222737"
UI_BORDER = "#363C4E"
UI_FG = "#F2F2F2"
UI_MUTED = "#9AA3B8"
REFERENZ_DPI = 120
CREATE_FLAGS = getattr(sp, "CREATE_NO_WINDOW", 0)
GPU_ENCODER_CHOICES = ("auto", "libx264", "h264_nvenc", "libx265", "h265_nvenc")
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
            zahl_val = float(str(wert).strip().replace(",", "."))
            if not math.isfinite(zahl_val) or not self.min <= zahl_val <= self.max:
                raise ValueError
            if isinstance(self.standard, int):
                if not zahl_val.is_integer():
                    raise ValueError
                return int(zahl_val)
            return zahl_val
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


EFFEKTE = {
    "farbe": Effekt("Kolorieren (DeOldify Video + Stable)", "Färbt Schwarzweißvideos mit der kombinierten DeOldify-Video-/Stable-ONNX-Pipeline. Benötigt onnxruntime.", (
        Feld("qualitaet", "Qualität", "Schnell (256)", auswahl=("Schnell (256)", "Gut (384)", "Fein (512)")),
        Feld("intervall", "KI-Neuberechnung alle N Bilder", 6, 1, 48),
        Feld("saettigung", "Farbstärke", 1.0, 0.2, 2),
        Feld("haut", "Hautton-Korrektur (0 = aus)", 0.6, 0, 1),
        Feld("kleiderfix", "Alle Kleidung angleichen (0 = aus)", 0.0, 0, 1),
        Feld("referenz", "Referenzbild-Farben (0 = aus)", 0.0, 0, 1),
        Feld("maske", "Hautmaske anzeigen (Test)", "Nein", auswahl=("Nein", "Ja")),
    )),
    "chroma": Effekt("Chroma-Key (Grün/Blau)", "Macht den gewählten Farbton transparent.", (
        Feld("farbe", "Key-Farbe", "Grün", auswahl=("Grün", "Blau")),
        Feld("toleranz", "Farbtoleranz", 22, 1, 50),
        Feld("weich", "Kantenweichheit (px)", 2, 0, 24),
    )),
    "person": Effekt("Personenersetzung (Kopf + Oberkörper)", "Freistellung der Referenz und Anpassung an das größte erkannte Gesicht.", (
        Feld("modus", "Ersatzverfahren", GESICHT, auswahl=(GESICHT, FEST)),
        Feld("tracking", "Position verfolgen", "Motion Tracker", auswahl=("Motion Tracker", "KI-Erkennung pro Frame")),
        Feld("x", "Mitte X (%)", 50, 0, 100),
        Feld("y", "Mitte Y (%)", 40, 0, 100),
        Feld("groesse", "Bildbreite (%)", 28, 1, 100),
    )),
    "doppel": Effekt("Doppelgänger (Klon)", "Stellt die Person frei und setzt sie als deckenden Klon daneben.", (
        Feld("modus", "Ausschnitt", D_PERSON, auswahl=(D_PERSON, D_GESICHT)),
        Feld("versatz", "Versatz X (% der Breite)", 30, -100, 100),
        Feld("verzug", "Zeitverzögerung (s)", 0.0, 0, 2),
        Feld("spiegeln", "Klon spiegeln", "Nein", auswahl=("Nein", "Ja")),
    )),
    "hyper": Effekt("Sternensprung", "Zoom-Schlieren und fliegende Sternstreifen.", (
        Feld("staerke", "Stärke", 0.7, 0.1, 1),
        Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("anlauf", "Anlaufzeit (s)", 1.0, 0, 10),
    )),
    "speed": Effekt("Superspeed (Heldenlauf)", "Beschleunigter Lauf mit Nachbildern und Tempostreifen.", (
        Feld("start", "Beginn (s)", 1.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 1.5, 0.3, 60),
        Feld("strecke", "Strecke (% der Breite)", 120, 0, 200),
        Feld("richtung", "Richtung", "Rechts", auswahl=("Rechts", "Links")),
    )),
    "flug": Effekt("Superheldenflug", "Waagerecht gekippter Flug durchs Bild.", (
        Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 4.0, 0.5, 600),
        Feld("hintergrund", "Hintergrund", H_HIMMEL, auswahl=(H_HIMMEL, H_VIDEO, H_BILD)),
        Feld("richtung", "Richtung", "Rechts", auswahl=("Rechts", "Links")),
        Feld("neigung", "Kippwinkel (°)", 70, 0, 100),
        Feld("groesse", "Größe (%)", 70, 20, 150),
    )),
    "saber": Effekt("Lichtschwert", "Leuchtende Klinge, fest oder farbmarkierungsbasiert.", (
        Feld("modus", "Verfahren", S_FEST, auswahl=(S_FEST, S_MARKE)),
        Feld("farbe", "Klingenfarbe", "Blau", auswahl=tuple(KLINGEN)),
        Feld("marke", "Farbe des Stabs", "Orange", auswahl=tuple(MARKEN)),
        Feld("x", "Griff X (%)", 25, 0, 100),
        Feld("y", "Griff Y (%)", 90, 0, 100),
        Feld("winkel", "Winkel (° ab senkrecht)", 20, -180, 180),
        Feld("laenge", "Länge (% der Bildhöhe)", 70, 5, 150),
        Feld("schwung", "Schwung (°)", 15, 0, 90),
    )),
    "holo": Effekt("Star-Wars-Hologramm", "Blaugrünes Hologramm mit Scanlines und Flimmern.", (
        Feld("staerke", "Stärke", 0.65, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "bullet": Effekt("Matrix Bullet-In", "Grüne Matrix-Tunnelringe und Geschwindigkeitslinien.", (
        Feld("staerke", "Stärke", 0.7, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 2.0, 0.2, 30))),
    "xray": Effekt("Superman X-Ray Vision", "Kühle Röntgen-/Kantenansicht.", (
        Feld("staerke", "Stärke", 0.8, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "laser": Effekt("Superman Laseraugen", "Animierte rote Laserstrahlen.", (
        Feld("staerke", "Stärke", 0.8, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "intro": Effekt("Star-Wars-Intro", "Sternenfeld, blaue Intro-Zeile & gelber 3D-Lauftext (Kassel-Labs-Stil).", (
        Feld("staerke", "Stärke", 0.95, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "greenscreen": Effekt("Greenscreen ersetzen", "Ersetzt transparente Flächen durch ein Referenzbild."),
    "tracker": Effekt("Motion Tracker", "Verfolgt einen kontrastreichen Punkt.", (
        Feld("x", "Start X (%)", 50, 0, 100), Feld("y", "Start Y (%)", 50, 0, 100),
        Feld("groesse", "Suchbereich (%)", 12, 2, 40))),
    "saiyajin": Effekt("Super-Saiyajin", "Goldene Aura und Energieblitze.", (
        Feld("staerke", "Stärke", 0.8, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "kame": Effekt("Kamehameha", "Blauweiße Energiekugel mit Strahl.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.5, 0, 36000),
        Feld("dauer", "Dauer (s)", 2.5, 0.2, 30))),
    "hadouken": Effekt("Hadouken", "Leuchtende Energiehand und Projektilkugel.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "sprung": Effekt("Supersprung", "Vertikaler Superjump mit Nachbildern.", (
        Feld("staerke", "Stärke", 0.75, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 1.4, 0.2, 20))),
    "smallville": Effekt("Smallville Intro", "Goldene Titelkarte mit Lichtstrahl.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "feuerball": Effekt("Feuerbälle werfen", "Animierte Feuerbälle mit Schweif.", (
        Feld("staerke", "Stärke", 0.9, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 2.0, 0.2, 30))),
    "hulk": Effekt("Hulk-Out", "Grüne Verwandlungsenergie und Aura.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Transformationsdauer (s)", 1.8, 0.2, 20))),
    "cartoon_family": Effekt("Cartoonizer Family Guy", "Flache Farben mit dunklen Konturen.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "cartoon_simpsons": Effekt("Cartoonizer Simpsons", "Helle gelbe Cartoon-Palette.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "cartoon_caricature": Effekt("Cartoonizer Caricature", "Überzeichnete Kontraste und Konturen.", (
        Feld("staerke", "Stärke", 0.9, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "hell": Effekt("Helligkeit", "0 ist neutral.", (Feld("wert", "Helligkeit", 0.06, -1, 1),)),
    "kontrast": Effekt("Kontrast", "1 ist neutral.", (Feld("wert", "Kontrastfaktor", 1.2, 0, 3),)),
    "saettigung": Effekt("Sättigung", "1 ist neutral, 0 entfernt die Farbe.", (Feld("wert", "Sättigungsfaktor", 1.25, 0, 3),)),
    "unscharf": Effekt("Unschärfe", "Gaußsche Unschärfe der Farbkanäle.", (Feld("wert", "Sigma (px)", 3.0, 0.3, 20),)),
    "grau": Effekt("Schwarzweiß", "Entfernt die Farbe."),
    "sepia": Effekt("Sepia", "Warmer Braunton. 1 ist volle Stärke.", (Feld("wert", "Stärke", 1.0, 0, 1),)),
    "spiegel": Effekt("Spiegeln", "Spiegelt das Bild horizontal."),
    "langsam": Effekt("Zeitlupe", "Verlangsamt Bild und Ton.", (Feld("faktor", "Wiedergabefaktor", 0.5, 0.25, 1),)),
    "rueck": Effekt("Rückwärtslauf", "Kehrt Bild und ggf. Ton um."),
}


def standard_effekte() -> dict:
    return {
        k: {"aktiv": False, "werte": {f.schluessel: f.standard for f in e.felder}}
        for k, e in EFFEKTE.items()
    }


def standard_export() -> dict:
    return {
        "format": MP4,
        "audio": True,
        "crf": 20,
        "preset": "veryfast",
        "hintergrund": "#000000",
        "encoder": "auto",
        "gpu": True,
        "gpu_device": "",
    }


@dataclass
class Projekt:
    video: Path | None
    referenzen: list[Path]
    referenz: int | None
    effekte: dict
    export: dict
    vorschauzeit: float = 0.0
    farbpunkte: list = field(default_factory=list)
    keyframes: dict = field(default_factory=dict)
    plugins: dict = field(default_factory=dict)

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
        except ValueError:
            return str(datei)

    for quelle in ([p.video] if p.video is not None else []) + p.referenzen:
        if gleicher_pfad(pfad, quelle):
            raise EffektizerFehler("Die Projektdatei darf eine Mediendatei nicht überschreiben.")
    json_schreiben(
        pfad,
        {
            "anwendung": SIGNATUR,
            "version": 1,
            "video": pfad_text(p.video),
            "referenzen": [pfad_text(b) for b in p.referenzen],
            "referenz": p.referenz,
            "effekte": p.effekte,
            "export": p.export,
            "einstellungen": {"vorschauzeit": p.vorschauzeit},
            "farbpunkte": p.farbpunkte,
            "keyframes": p.keyframes,
            "plugins": p.plugins,
        },
    )


def objekt(wert, name):
    if not isinstance(wert, dict):
        raise EffektizerFehler(f"Ungültiger JSON-Abschnitt: {name}.")
    return wert


def export_pruefen(daten: dict) -> dict:
    opts = standard_export() | daten
    if type(opts["audio"]) is not bool:
        raise EffektizerFehler("Audioübernahme muss ein- oder ausgeschaltet sein.")
    opts["format"] = Feld("format", "Exportformat", MP4, auswahl=(MP4, MKV)).pruefen(opts["format"])
    opts["preset"] = Feld(
        "preset",
        "H.264/H.265-Preset",
        "veryfast",
        auswahl=("ultrafast", "veryfast", "fast", "medium", "slow", "veryslow"),
    ).pruefen(opts["preset"])
    opts["crf"] = Feld("crf", "x264-Qualität (CRF)", 20, 0, 51).pruefen(opts["crf"])
    farbe = opts["hintergrund"]
    if not isinstance(farbe, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", farbe):
        raise EffektizerFehler("Hintergrundfarbe bitte als #RRGGBB eingeben (z. B. #000000).")
    if opts["encoder"] not in GPU_ENCODER_CHOICES:
        raise EffektizerFehler("Encoder muss auto, libx264, h264_nvenc, libx265 oder h265_nvenc sein.")
    if type(opts["gpu"]) is not bool or not isinstance(opts["gpu_device"], str):
        raise EffektizerFehler("GPU-Einstellungen sind ungültig.")
    return {k: opts[k] for k in standard_export()}


def programmordner() -> Path:
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def plugin_ordner() -> list[Path]:
    return [programmordner() / "plugins", Path.home() / ".config" / SIGNATUR / "plugins"]


def plugins_laden() -> tuple[dict, list[str]]:
    plugins, fehler = {}, []
    for ordner in plugin_ordner():
        if not ordner.is_dir():
            continue
        for datei in sorted(ordner.glob("*.py")):
            if datei.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location("don24_plugin_" + datei.stem, datei)
                if spec is None or spec.loader is None:
                    raise ImportError("kein Loader")
                modul = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(modul)
                meta = getattr(modul, "PLUGIN", {})
                pid = str(meta.get("id", datei.stem)) if isinstance(meta, dict) else datei.stem
                if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", pid):
                    raise ValueError("ungültige Plugin-ID")
                plugins[pid] = modul
            except Exception as exc:
                fehler.append(f"{datei.name}: {type(exc).__name__}: {exc}")
    return plugins, fehler


def plugin_filter_chain(p: Projekt, info: "VideoInfo") -> list[str]:
    geladen, fehler = plugins_laden()
    if fehler:
        p._plugin_errors = fehler
    kette = []
    aktiv = p.plugins if isinstance(p.plugins, dict) else {}
    for pid, eintrag in aktiv.items():
        modul = geladen.get(pid)
        if modul is None or not (isinstance(eintrag, dict) and eintrag.get("aktiv", True)):
            continue
        fn = getattr(modul, "ffmpeg_filter", None)
        if callable(fn):
            fragment = fn(p, info)
            if fragment:
                kette.append(str(fragment))
    return kette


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
        if k == "person" and werte.get("modus") == GESICHT_ALT:
            werte = werte | {"modus": GESICHT}
        if k == "doppel" and werte.get("modus") not in (None, D_PERSON, D_GESICHT):
            werte = werte | {"modus": D_PERSON}
        p.effekte[k] = {
            "aktiv": aktiv,
            "werte": {f.schluessel: f.pruefen(werte.get(f.schluessel, f.standard)) for f in e.felder},
        }
    punkte = d.get("farbpunkte", [])
    try:
        p.farbpunkte = [
            {
                "t": float(q["t"]),
                "farbe": q["farbe"],
                "rahmen": [min(1.0, max(0.0, float(v))) for v in q["rahmen"]],
            }
            for q in punkte
        ]
        if any(q["farbe"] not in VORGABE_FARBEN or len(q["rahmen"]) != 4 for q in p.farbpunkte):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise EffektizerFehler("Die gespeicherten Farbvorgaben sind ungültig.") from None
    plugins = d.get("plugins", {})
    if not isinstance(plugins, dict):
        raise EffektizerFehler("Die Plugin-Einstellungen sind ungültig.")
    p.plugins = {str(k): dict(v) for k, v in plugins.items() if isinstance(k, str) and isinstance(v, dict)}
    p.export = export_pruefen(objekt(d.get("export", {}), "Export"))
    kfs = d.get("keyframes", {})
    if not isinstance(kfs, dict):
        raise EffektizerFehler("Die Keyframes müssen als Objekt gespeichert sein.")
    try:
        p.keyframes = {}
        for effekt, parameter in kfs.items():
            if effekt not in EFFEKTE or not isinstance(parameter, dict):
                raise ValueError
            p.keyframes[effekt] = {}
            for name, punkte_kf in parameter.items():
                if name not in {f.schluessel for f in EFFEKTE[effekt].felder} or not isinstance(punkte_kf, list):
                    raise ValueError
                p.keyframes[effekt][name] = [[float(t), float(v)] for t, v in punkte_kf]
                if any(not math.isfinite(t) or not math.isfinite(v) for t, v in p.keyframes[effekt][name]):
                    raise ValueError
                p.keyframes[effekt][name].sort(key=lambda q: q[0])
    except (TypeError, ValueError, KeyError):
        raise EffektizerFehler("Die gespeicherten Keyframes sind ungültig.") from None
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
        raise EffektizerFehler(
            f"{name} wurde nicht gefunden: {eingabe}\n"
            "Bitte unter „Werkzeuge → FFmpeg-Pfade“ korrigieren."
        )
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
    return str(p.resolve())


class Auftrag:
    """Verwaltet Kindprozesse und schirmt GUI und Arbeiterthread voneinander ab."""

    def __init__(self, melden: Callable):
        self.melden = melden
        self.gesperrt = threading.Lock()
        self.gestoppt = threading.Event()
        self.prozesse: list[sp.Popen] = []
        self.veroeffentlicht = False
        self.encoder_abbruch = False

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
    tag: str = ""

    def beschreibung(self):
        dauer_txt = f"{self.dauer:.2f} s" if self.dauer is not None else "unbekannte Dauer"
        return (
            f"{self.breite} × {self.hoehe} px  ·  Ø {float(self.fps):.3f} fps  ·  {dauer_txt}\n"
            f"Video: {self.codec} ({self.pix_fmt})  ·  Audio: {self.audio_codec or 'keine Spur'}"
        )


def bruch(wert, standard: Fraction) -> Fraction:
    try:
        f = Fraction(str(wert).replace(":", "/"))
        return f if f > 0 else standard
    except (ValueError, ZeroDivisionError, OverflowError):
        return standard


def ffprobe_video(auftrag: Auftrag, ffprobe: str, video: Path) -> VideoInfo:
    medium_pruefen(video, "Videodatei")
    ausgabe = auftrag.erfassen(
        [
            ffprobe,
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            kommandopfad(video),
        ],
        "Videoanalyse",
    )
    d = json.loads(ausgabe)
    stroeme = d.get("streams", [])
    v = next(
        (s for s in stroeme if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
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
    rotation = next(
        (s["rotation"] for s in v.get("side_data_list", ()) if "rotation" in s),
        (v.get("tags") or {}).get("rotate", 0),
    )
    if abs(((sekunden(rotation) or 0.0) % 180.0) - 90.0) < 1.0:
        w, h, sar = h, w, 1 / sar
    a_index = int(a["index"]) if a else None
    a_last = int(a.get("sample_rate", 48000)) * int(a.get("channels", 2)) * 8 if a else 0
    return VideoInfo(
        w,
        h,
        fps,
        dauer,
        int(v["index"]),
        a_index,
        a_last,
        vorlauf,
        sar,
        v.get("pix_fmt", "unbekannt"),
        v.get("codec_name", "unbekannt"),
        a.get("codec_name", "unbekannt") if a else "",
        v.get("codec_tag_string", ""),
    )


def ff_basis(ffmpeg: str) -> list[str]:
    return [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "warning",
        "-nostats",
        "-filter_threads",
        "1",
        "-filter_complex_threads",
        "1",
    ]


def lokales_input(p: Path) -> list[str]:
    return ["-protocol_whitelist", "file,pipe", "-threads", "2", "-i", kommandopfad(p)]


def vorschau(
    auftrag: Auftrag,
    ffmpeg: str,
    p: Path,
    info: VideoInfo | None,
    zeit: float,
    groesse: tuple[int, int] | None = None,
) -> bytes:
    medium_pruefen(p, "Videodatei" if info else "Referenzbild")
    max_w, max_h = groesse or ((445, 285) if info else (740, 520))
    dimension = f"scale=w='min({max_w},{max_h}*dar)':h='min({max_h},{max_w}/dar)',setsar=1"
    args = ff_basis(ffmpeg)
    if info and zeit > 0:
        args += ["-ss", zahl(zeit)]
    args += lokales_input(p) + [
        "-map",
        f"0:{info.index}" if info else "0:v:0",
        "-frames:v",
        "1",
        "-vf",
        dimension,
        "-an",
        "-sn",
        "-c:v",
        "png",
        "-threads",
        "1",
        "-f",
        "image2pipe",
        "pipe:1",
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
            "Farbmaske, Personenersetzung und Doppelgänger benötigen OpenCV und NumPy.\n"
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
            bild = ImageOps.exif_transpose(bild)
            bild.info["dpi"] = (REFERENZ_DPI, REFERENZ_DPI)
            rgba = np.array(bild.convert("RGBA"), dtype=np.uint8)
            return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise EffektizerFehler(f"Das Referenzbild konnte nicht gelesen werden:\n{pfad}\n{e}") from e


def yunet_datei() -> Path:
    cache = Path.home() / ".cache" / SIGNATUR / "opencv"
    kandidaten = [programmordner() / YUNET_NAME, cache / YUNET_NAME]
    eigene = os.environ.get("OPENCV_YUNET_MODEL", "").strip()
    if eigene:
        kandidaten.insert(0, Path(eigene).expanduser())

    def gueltig(daten: bytes) -> bool:
        return hashlib.sha256(daten).hexdigest() == YUNET_SHA256

    for pfad in kandidaten:
        try:
            if pfad.is_file() and gueltig(pfad.read_bytes()):
                return pfad
        except OSError:
            continue
    ziel, temp = cache / YUNET_NAME, None
    try:
        anfrage = urllib.request.Request(YUNET_URL, headers={"User-Agent": SIGNATUR})
        with urllib.request.urlopen(anfrage, timeout=30) as antwort:
            daten = antwort.read(2 * 1024 * 1024)
        if not gueltig(daten):
            raise ValueError("Prüfsumme des Downloads stimmt nicht")
        cache.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".yunet-", dir=cache)
        temp = Path(name)
        with os.fdopen(fd, "wb") as datei:
            datei.write(daten)
        os.replace(temp, ziel)
        return ziel
    except (OSError, ValueError) as e:
        raise EffektizerFehler(
            f"Das Gesichtsmodell konnte nicht geladen werden: {e}\n"
            f"Bitte manuell herunterladen:\n{YUNET_URL}\n"
            f"und als {YUNET_NAME} neben das Programm legen."
        ) from e
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def haut_datei(auftrag) -> Path:
    cache = Path.home() / ".cache" / SIGNATUR / "haut"

    def gueltig(daten: bytes) -> bool:
        return hashlib.sha256(daten).hexdigest() == HAUT_SHA256

    for pfad in (programmordner() / HAUT_NAME, cache / HAUT_NAME):
        if pfad.is_file() and gueltig(pfad.read_bytes()):
            return pfad
    temp = None
    try:
        auftrag.melden("log", "Lade Hautsegmentierungs-Modell (ca. 16 MB, nur einmal) …")
        anfrage = urllib.request.Request(HAUT_URL, headers={"User-Agent": SIGNATUR})
        with urllib.request.urlopen(anfrage, timeout=30) as antwort:
            daten = antwort.read(32 * 1024 * 1024)
        if not gueltig(daten):
            raise ValueError("Prüfsumme des Downloads stimmt nicht")
        cache.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".haut-", dir=cache)
        temp = Path(name)
        with os.fdopen(fd, "wb") as datei:
            datei.write(daten)
        os.replace(temp, cache / HAUT_NAME)
        return cache / HAUT_NAME
    except (OSError, ValueError) as e:
        raise EffektizerFehler(
            f"Das Hautmodell konnte nicht geladen werden: {e}\n"
            f"Manuell herunterladen:\n{HAUT_URL}\nund neben das Programm legen."
        ) from e
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def deoldify_dateien(auftrag) -> tuple[Path, Path]:
    cache = Path.home() / ".cache" / SIGNATUR / "deoldify"
    cache.mkdir(parents=True, exist_ok=True)
    namen = (("DEOLDIFY_VIDEO_MODEL", DEOLDIFY_VIDEO_NAME), ("DEOLDIFY_STABLE_MODEL", DEOLDIFY_STABLE_NAME))
    gefunden, fehlend = [], []
    for variable, name in namen:
        eigene = os.environ.get(variable, "").strip()
        kandidaten = ([Path(eigene).expanduser()] if eigene else []) + [
            programmordner() / name,
            Path.cwd() / name,
            cache / name,
        ]
        pfad = next((p for p in kandidaten if p.is_file() and p.stat().st_size > 10 * 1024**2), None)
        if pfad is None:
            fehlend.append(f"{name} (Umgebungsvariable {variable})")
        else:
            gefunden.append(pfad)
    if fehlend:
        raise EffektizerFehler(
            "Für die DeOldify-Pipeline fehlen folgende ONNX-Modelle:\n- "
            + "\n- ".join(fehlend)
            + "\nLege sie neben die Python-Datei oder setze die genannten Umgebungsvariablen."
        )
    auftrag.melden("log", "DeOldify-Pipeline: Video + Stable")
    return gefunden[0], gefunden[1]


def audiofilter(p: Projekt, info: VideoInfo, quelle: int, tempo: float) -> str:
    kette = []
    if info.video_vorlauf > 0:
        vorlauf = zahl(info.video_vorlauf)
        kette += [f"atrim=start={vorlauf}", f"asetpts=PTS-{vorlauf}/TB"]
    kette += ["aresample=async=1:first_pts=0"]
    if p.aktiv("rueck") and info.dauer is not None:
        kette += [
            f"apad=whole_dur={zahl(info.dauer)}",
            f"atrim=duration={zahl(info.dauer)}",
            "areverse",
            "asetpts=N/SR/TB",
        ]
    rest = tempo
    while rest < 0.5:
        kette.append("atempo=0.5")
        rest *= 2
    if rest < 1:
        kette.append(f"atempo={zahl(rest)}")
    if info.dauer:
        ende = zahl(info.dauer / tempo)
        kette += [f"apad=whole_dur={ende}", f"atrim=duration={ende}"]
    if not kette:
        kette = ["anull"]
    return f"[{quelle}:{info.audio_index}]" + ",".join(kette) + "[ton]"


def keyframe_expr(p: Projekt, effekt: str, parameter: str, fallback) -> str:
    punkte = p.keyframes.get(effekt, {}).get(parameter, [])
    if not punkte:
        return zahl(fallback)
    punkte = sorted((float(t), float(v)) for t, v in punkte)
    expr = zahl(punkte[-1][1])
    for i in range(len(punkte) - 2, -1, -1):
        t0, v0 = punkte[i]
        t1, v1 = punkte[i + 1]
        if t1 <= t0:
            continue
        linear = f"({zahl(v0)}+({zahl(v1)}-{zahl(v0)})*(t-{zahl(t0)})/{zahl(t1-t0)})"
        expr = f"if(lt(t\\,{zahl(t0)})\\,{zahl(v0)}\\,if(lt(t\\,{zahl(t1)})\\,{linear}\\,{expr}))"
    return expr


def bildrate(info: VideoInfo) -> str:
    return f"{info.fps.numerator}/{info.fps.denominator}"


def filtergraph(p: Projekt, info: VideoInfo, raw: bool, audio: bool, tempo: float) -> str:
    transparenz = raw or info.pix_fmt.startswith(
        ("rgba", "bgra", "argb", "abgr", "yuva", "gbrap", "ya", "ayuv", "vuya", "pal8")
    )
    quelle = "0:v:0" if raw else f"0:{info.index}"
    farbe = p.export["hintergrund"]
    farbkette = []
    if any(p.aktiv(k) for k in ("hell", "kontrast", "saettigung")):
        regs = {
            ff: keyframe_expr(p, k, "wert", p.wert(k))
            for k, ff in (("hell", "brightness"), ("kontrast", "contrast"), ("saettigung", "saturation"))
            if p.aktiv(k)
        }
        farbkette.append("eq=" + ":".join(f"{ff}={v}" for ff, v in regs.items()))
    if p.aktiv("unscharf"):
        farbkette.append(f"gblur=sigma={keyframe_expr(p, 'unscharf', 'wert', p.wert('unscharf'))}:steps=2")
    if p.aktiv("grau"):
        farbkette.append("hue=s=0")
    if p.aktiv("sepia"):
        k = p.wert("sepia")
        matrix = ((0.393, 0.769, 0.189), (0.349, 0.686, 0.168), (0.272, 0.534, 0.131))
        teile = [
            f"{z}{q}={zahl((1-k) * (z == q) + k * matrix[i][j])}"
            for i, z in enumerate("rgb")
            for j, q in enumerate("rgb")
        ]
        farbkette.append("format=gbrp,colorchannelmixer=" + ":".join(teile))
    farbkette.extend(plugin_filter_chain(p, info))

    graph = []
    if farbkette and transparenz:
        graph.extend(
            [
                f"[{quelle}]format=bgra,split=2[farben][maske]",
                "[maske]alphaextract[alpha]",
                "[farben]format=yuv444p," + ",".join(farbkette) + ",format=bgra[bunt]",
                "[bunt][alpha]alphamerge[mitalpha]",
            ]
        )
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
            r, g, b = (int(farbe[n : n + 2], 16) for n in (1, 3, 5))
            graph.extend(
                [
                    f"[{quelle}]{','.join(formen)},format=bgra,split=2[hinter][vorder]",
                    f"[hinter]lutrgb=r={r}:g={g}:b={b}:a=255[einfarbig]",
                    f"[einfarbig][vorder]overlay=format=rgb:shortest=1,format=rgb24,{pad},format=yuv420p[bild]",
                ]
            )
        else:
            if info.breite % 2 or info.hoehe % 2:
                formen.append("format=yuv444p")
            formen += [pad, "format=yuv420p"]
            graph.append(f"[{quelle}]{','.join(formen)}[bild]")
    if audio:
        graph.append(audiofilter(p, info, 1 if raw else 0, tempo))
    return ";".join(graph)


@dataclass
class TimelineClip:
    pfad: Path
    start: float = 0.0
    ende: float | None = None
    transition: str = "none"
    transition_dauer: float = 0.0


@dataclass
class AudioMixTrack:
    pfad: Path
    lautstaerke: float = 1.0
    start: float = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0


@dataclass
class ImageTrack:
    pfad: Path
    start: float = 0.0
    dauer: float = 4.0
    deckkraft: float = 1.0
    x_pct: float = 50.0
    y_pct: float = 50.0
    groesse_pct: float = 35.0
    fade_in: float = 0.0
    fade_out: float = 0.0


def mashup_erzeugen(
    auftrag: Auftrag,
    clips: list[TimelineClip],
    ziel: Path,
    ffmpeg: str,
    ffprobe: str,
    audio_tracks: list[AudioMixTrack] | None = None,
):
    if not clips:
        raise EffektizerFehler("Die Schnittliste ist leer.")
    audio_tracks = audio_tracks or []
    infos = []
    for c in clips:
        medium_pruefen(c.pfad, "Clip")
        info = ffprobe_video(auftrag, ffprobe, c.pfad)
        if info.dauer is None:
            raise EffektizerFehler(f"Clip ohne ermittelbare Dauer: {c.pfad.name}")
        st = max(0.0, c.start)
        en = info.dauer if c.ende is None else min(info.dauer, c.ende)
        if en <= st:
            raise EffektizerFehler(f"Ungültiger In-/Out-Bereich in {c.pfad.name}.")
        infos.append((c, info, st, en, en - st))
    w, h = infos[0][1].breite, infos[0][1].hoehe
    fps = bildrate(infos[0][1])
    args = ff_basis(ffmpeg) + ["-y"]
    for c, _, _, _, _ in infos:
        args += lokales_input(c.pfad)
    for track in audio_tracks:
        medium_pruefen(track.pfad, "Audiotrack")
        args += lokales_input(track.pfad)
    graph = []
    for n, (c, info, st, en, dur) in enumerate(infos):
        graph.append(
            f"[{n}:v:0]trim=start={zahl(st)}:end={zahl(en)},setpts=PTS-STARTPTS,"
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}[v{n}]"
        )
        if info.audio_index is not None:
            graph.append(
                f"[{n}:a:0]atrim=start={zahl(st)}:end={zahl(en)},asetpts=PTS-STARTPTS,aresample=async=1:first_pts=0[a{n}]"
            )
    vlabel = "[v0]"
    alabel = "[a0]" if infos[0][1].audio_index is not None else None
    elapsed = infos[0][4]
    for n in range(1, len(infos)):
        prev = infos[n - 1][0]
        d = min(max(0.0, prev.transition_dauer), infos[n - 1][4], infos[n][4]) if prev.transition != "none" else 0.0
        outv = f"[vx{n}]"
        typ = prev.transition if prev.transition != "none" else "fade"
        if d > 0:
            off = max(0.0, elapsed - d)
            graph.append(f"{vlabel}[v{n}]xfade=transition={typ}:duration={zahl(d)}:offset={zahl(off)}{outv}")
            if alabel is not None and infos[n][1].audio_index is not None:
                outa = f"[ax{n}]"
                graph.append(f"{alabel}[a{n}]acrossfade=d={zahl(d)}:c1=tri:c2=tri{outa}")
                alabel = outa
            else:
                alabel = None
            elapsed += infos[n][4] - d
        else:
            graph.append(f"{vlabel}[v{n}]concat=n=2:v=1:a=0{outv}")
            elapsed += infos[n][4]
        vlabel = outv
    if alabel is None:
        graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={zahl(elapsed)}[baseaudio]")
        alabel = "[baseaudio]"
    else:
        graph.append(f"{alabel}apad=whole_dur={zahl(elapsed)},atrim=duration={zahl(elapsed)}[baseaudio]")
        alabel = "[baseaudio]"
    mix_inputs = [alabel]
    for j, track in enumerate(audio_tracks):
        idx = len(infos) + j
        delay = max(0.0, track.start)
        chain = f"[{idx}:a:0]aresample=48000,volume={zahl(max(0.0, track.lautstaerke))}"
        if delay:
            chain += f",adelay={round(delay*1000)}|{round(delay*1000)}"
        if track.fade_in:
            chain += f",afade=t=in:st={zahl(delay)}:d={zahl(track.fade_in)}"
        if track.fade_out:
            chain += f",afade=t=out:st={zahl(max(delay, elapsed - track.fade_out))}:d={zahl(track.fade_out)}"
        label = f"[mix{j}]"
        graph.append(chain + label)
        mix_inputs.append(label)
    if len(mix_inputs) > 1:
        graph.append(
            "".join(mix_inputs)
            + f"amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.98[aout]"
        )
    else:
        graph.append(f"{alabel}anull[aout]")
    args += [
        "-filter_complex",
        ";".join(graph),
        "-map",
        vlabel,
        "-map",
        "[aout]",
        "-c:v",
        "ffv1",
        "-level",
        "3",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "pcm_s16le",
        "-shortest",
        "-threads:v",
        "2",
        kommandopfad(ziel),
    ]
    auftrag.erfassen(args, "Mashup mit Übergängen und Audiomix", timeout=3600)
    return ziel


class HautSegmentierer:
    """Gesichts- und Körperhaut per eigenem Segmentierungsnetz, Maske 0–1."""

    def __init__(self, cv2, np, onnxruntime, auftrag, providers=None):
        self.cv2, self.np = cv2, np
        try:
            self.netz = onnxruntime.InferenceSession(str(haut_datei(auftrag)),
                                                     providers=providers or ["CPUExecutionProvider"])
        except EffektizerFehler:
            raise
        except Exception as e:
            raise EffektizerFehler(f"Das Hautnetz konnte nicht gestartet werden:\n{e}") from e
        self.eingang = self.netz.get_inputs()[0].name

    def klassen(self, rgb):
        """Wahrscheinlichkeiten (h, w, 6) für einen Ausschnitt, verzerrungsfrei."""
        cv, np = self.cv2, self.np
        h, w = rgb.shape[:2]
        f = 256 / max(h, w)
        rw, rh = max(1, round(w*f)), max(1, round(h*f))
        x0, y0 = (256 - rw) // 2, (256 - rh) // 2
        eingabe = np.zeros((1, 256, 256, 3), np.float32)
        eingabe[0, y0:y0+rh, x0:x0+rw] = cv.resize(rgb, (rw, rh), interpolation=cv.INTER_AREA)
        roh = self.netz.run(None, {self.eingang: eingabe})[0][0]
        roh = np.exp(roh - roh.max(axis=2, keepdims=True))
        roh /= roh.sum(axis=2, keepdims=True)
        return cv.resize(roh[y0:y0+rh, x0:x0+rw], (w, h), interpolation=cv.INTER_LINEAR)

    def maske(self, bgr, grau):
        """bgr: float32 0–1. Zweiter Durchlauf im Personenausschnitt für feinere Kanten."""
        cv, np = self.cv2, self.np
        rgb = cv.cvtColor(bgr, cv.COLOR_BGR2RGB)
        p = self.klassen(rgb)
        haut = p[:, :, 2] + p[:, :, 3]  # Körperhaut + Gesichtshaut
        kleidung = p[:, :, 4].copy()
        person = (p[:, :, 0] < .5).astype(np.uint8)
        if person.any():
            x, y, w, h = cv.boundingRect(person)
            if w * h < .7 * person.size:  # Ausschnitt lohnt sich: höhere effektive Auflösung
                nah = self.klassen(rgb[y:y+h, x:x+w])
                # Beide Durchläufe mitteln: Fehltreffer eines einzelnen fallen weg.
                kleidung[y:y+h, x:x+w] = .5 * (kleidung[y:y+h, x:x+w] + nah[:, :, 4])
                haut[y:y+h, x:x+w] = .5 * (haut[y:y+h, x:x+w] + nah[:, :, 2] + nah[:, :, 3])
        # Guided Filter: die Maskenkante rastet an Helligkeitskanten des Originals ein.
        i = grau.astype(np.float32) / 255
        r = max(2, round(min(i.shape) / 180))
        box = lambda a: cv.boxFilter(a, -1, (2*r+1, 2*r+1))
        mi, mp = box(i), box(haut)
        a = (box(i*haut) - mi*mp) / (box(i*i) - mi*mi + .001)
        fein = box(a) * i + box(mp - a*mi)
        maske = np.clip((fein - .4) / .35, 0, 1)
        # Fast schwarze Stellen (dunkle Kleidung) nie als Haut behandeln.
        maske = (maske * np.clip((i - .07) / .1, 0, 1)).astype(np.float32)
        a_k = (box(i*kleidung) - mi*box(kleidung)) / (box(i*i) - mi*mi + .001)
        fein_k = box(a_k) * i + box(box(kleidung) - a_k*mi)
        return maske, np.clip((fein_k - .3) / .4, 0, 1).astype(np.float32), person


class KleidungsFarben:
    """Farbgedächtnis je Szene: (Höhe in der Person, Helligkeit) → a*/b*.

    Die Farbe eines Kleidungsstücks wird beim ersten Auftreten festgelegt und
    hängt danach nicht mehr von neuen KI-Schätzungen oder vom Optical Flow ab.
    """
    HOCH, HELL = 16, 10

    def __init__(self, cv2, np):
        self.cv2, self.np = cv2, np
        self.zuruecksetzen()

    def zuruecksetzen(self):
        np = self.np
        self.farbe = np.zeros((self.HOCH, self.HELL, 2), np.float32)
        self.bekannt = np.zeros((self.HOCH, self.HELL), bool)

    def lage(self, person):
        """Höhe jedes Pixels innerhalb seiner Person, 0 (oben) bis 1 (unten)."""
        cv, np = self.cv2, self.np
        anzahl, marken, werte, _ = cv.connectedComponentsWithStats(person)
        oben, hoehe = werte[:, cv.CC_STAT_TOP], np.maximum(werte[:, cv.CC_STAT_HEIGHT], 1)
        zeilen = np.arange(person.shape[0], dtype=np.float32)[:, None]
        return np.clip((zeilen - oben[marken]) / hoehe[marken], 0, 1).astype(np.float32)

    def anwenden(self, chroma, hell, kleidung, person, staerke: float):
        cv, np = self.cv2, self.np
        sicher = kleidung > .9
        if not (kleidung > .05).any():
            return chroma
        hoch = self.lage(person) * (self.HOCH - 1)
        ton = np.clip(hell / 100, 0, 1).astype(np.float32) * (self.HELL - 1)
        zellen = self.HOCH * self.HELL
        index = (np.rint(hoch[sicher]) * self.HELL + np.rint(ton[sicher])).astype(np.intp)
        anzahl = np.bincount(index, minlength=zellen).reshape(self.HOCH, self.HELL)
        genug = anzahl >= 12
        if genug.any():
            summe = np.stack([np.bincount(index, chroma[:, :, k][sicher], minlength=zellen)
                              for k in range(2)], axis=1).reshape(self.HOCH, self.HELL, 2)
            mittel = (summe / np.maximum(anzahl, 1)[:, :, None]).astype(np.float32)
            # Nur unbekannte Zellen werden gelernt; bekannte Farben bleiben fest.
            neu = genug & ~self.bekannt
            self.farbe[neu] = mittel[neu]
            self.bekannt |= neu
        if not self.bekannt.any():
            return chroma
        # Lücken aus den Nachbarzellen füllen (vorwiegend gleiche Höhe).
        g = self.bekannt.astype(np.float32)
        weich = lambda a: cv.GaussianBlur(a, (0, 0), sigmaX=1.5, sigmaY=.7)
        fuell = weich(self.farbe * g[:, :, None]) / np.maximum(weich(g), 1e-6)[:, :, None]
        tabelle = np.where(self.bekannt[:, :, None], self.farbe, fuell).astype(np.float32)
        fest = cv.remap(tabelle, ton, hoch, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
        # Zellen ohne jede Information behalten die KI-Farbe.
        nah = cv.remap((weich(g) > .02).astype(np.float32), ton, hoch, cv.INTER_LINEAR,
                       borderMode=cv.BORDER_REPLICATE)
        gewicht = (kleidung * nah * staerke)[:, :, None]
        return chroma * (1 - gewicht) + fest * gewicht


def bereich_finden(cv2, np, bgr, rahmen=None, vorher=None):
    """Objektmaske (0/1) per GrabCut aus Rahmen oder vorheriger Maske, sonst None."""
    h, w = bgr.shape[:2]
    f = min(1.0, 420 / max(h, w))
    gr = (max(16, round(w*f)), max(16, round(h*f)))
    klein = cv2.resize(bgr, gr, interpolation=cv2.INTER_AREA)
    roi = None
    if vorher is None:
        x0, y0, x1, y1 = rahmen
        l, t = round(x0 * gr[0]), round(y0 * gr[1])
        r, b = min(gr[0], round(x1 * gr[0])), min(gr[1], round(y1 * gr[1]))
        if r - l < 4 or b - t < 4:
            return None
        # GrabCut darf die erste Auswahl niemals in den ganzen Frame erweitern.
        # Der harte ROI ist zugleich die Grenze gegen globales Farbausbluten.
        roi = (l, t, r, b)
        maske = np.full((gr[1], gr[0]), cv2.GC_BGD, np.uint8)
        maske[t:b, l:r] = cv2.GC_PR_FGD
        kern_x, kern_y = round((r-l) * .38), round((b-t) * .38)
        maske[t+kern_y:b-kern_y, l+kern_x:r-kern_x] = cv2.GC_FGD
    else:
        alt = (cv2.resize(vorher, gr) > .5).astype(np.uint8)
        kern = np.ones((7, 7), np.uint8)
        erlaubter_bereich = cv2.dilate(alt, np.ones((15, 15), np.uint8), iterations=1)
        maske = np.full(alt.shape, cv2.GC_BGD, np.uint8)
        maske[cv2.dilate(alt, kern) > 0] = cv2.GC_PR_BGD
        maske[alt > 0] = cv2.GC_PR_FGD
        maske[cv2.erode(alt, kern, iterations=2) > 0] = cv2.GC_FGD
        if not (maske == cv2.GC_FGD).any():
            return None
    cv2.setRNGSeed(0)
    try:
        cv2.grabCut(klein, maske, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return None
    vorn = ((maske == cv2.GC_FGD) | (maske == cv2.GC_PR_FGD)).astype(np.float32)
    if roi is not None:
        l, t, r, b = roi
        begrenzt = np.zeros_like(vorn)
        begrenzt[t:b, l:r] = vorn[t:b, l:r]
        vorn = begrenzt
    elif vorher is not None:
        # Bei Folgeframes darf GrabCut die bereits verfolgte Fläche nur
        # innerhalb eines kleinen Bewegungsrings verändern, nie vergrößern.
        vorn *= erlaubter_bereich.astype(np.float32)
    if vorn.sum() < 30:
        return None
    # Eine Farbvorlage, die mehr als 60 % des Bildes umfasst, ist fast immer
    # eine fehlgelaufene Segmentierung und würde den kompletten Frame färben.
    if vorn.mean() > .60:
        return None
    return cv2.resize(vorn, (w, h))


class Farbvorgaben:
    """Feste Farben für angeklickte Objekte, verfolgt bis zum Szenenschnitt."""

    def __init__(self, cv2, np, punkte: list, fps: float):
        self.cv2, self.np = cv2, np
        self.offen = sorted(punkte, key=lambda p: p["t"])
        self.toleranz = .5 / max(fps, 1)
        self.aktiv = []  # [Farbe, Maske am letzten Schlüsselbild, Startfläche]

    def faellig(self, zeit: float) -> bool:
        return bool(self.offen) and zeit >= self.offen[0]["t"] - self.toleranz

    def anwenden(self, chroma, hell, bgr8, zeit, schluessel, schnitt, fluss_karte, haut):
        cv, np = self.cv2, self.np
        if schnitt:
            self.aktiv = []
        masken = []
        for eintrag in list(self.aktiv):
            farbe, basis, flaeche = eintrag
            maske = basis
            if fluss_karte is not None:
                maske = cv.remap(basis, fluss_karte[0], fluss_karte[1], cv.INTER_LINEAR,
                                 borderMode=cv.BORDER_CONSTANT, borderValue=0)
            # Manuelle Farbvorlagen müssen bei bewegter Kleidung und bei
            # strukturierten Wänden jedes Frame neu an den aktuellen Kanten
            # geprüft werden. Reines Optical-Flow-Warping lässt die Farbe
            # sonst bei Kamerabewegung oder Stofffalten wandern.
            neu = bereich_finden(cv, np, bgr8, vorher=maske)
            # Nur plausible Korrekturen übernehmen, sonst läuft die Fläche aus.
            if neu is not None and .55 * maske.sum() < neu.sum() < 1.45 * maske.sum():
                maske = neu
            if maske.sum() < .15 * flaeche:  # Objekt hat das Bild verlassen
                self.aktiv.remove(eintrag)
                continue
            eintrag[1] = maske
            masken.append((farbe, maske))
        while self.faellig(zeit):
            punkt = self.offen.pop(0)
            maske = bereich_finden(cv, np, bgr8, rahmen=punkt["rahmen"])
            if maske is not None:
                self.aktiv.append([punkt["farbe"], maske, maske.sum()])
                masken.append((punkt["farbe"], maske))
        for farbe, maske in masken:
            ziel = np.array(VORGABE_FARBEN[farbe], np.float32)
            skala = np.clip(hell / 55.0, .45, 1.1)[:, :, None]
            weich = cv.GaussianBlur(np.clip(maske, 0, 1).astype(np.float32), (0, 0), .7)
            # Innen nahezu vollständig ersetzen, nur die äußere Kante weich
            # ausblenden. Die alte 0..1-Mischung ließ die Originalfarbe oft
            # sichtbar und erzeugte beim Weichzeichnen einen Farbsaum.
            gewicht = np.clip((weich - .08) / .72, 0, 1)
            gewicht = np.maximum(gewicht, (maske > .55).astype(np.float32) * .98)
            # Eine explizite Farbvorlage soll auch Haut-/Kleidungsfarbe ersetzen;
            # die automatische Hautkorrektur bleibt davon getrennt.
            chroma = chroma * (1 - gewicht[:, :, None]) + ziel * skala * gewicht[:, :, None]
        return chroma


class Kolorierer:
    """DeOldify-Hybrid: Video-Netz plus Stable-Netz, Helligkeit bleibt original."""

    def __init__(self, cv2, np, optionen: dict, auftrag):
        self.cv2, self.np, self.o = cv2, np, optionen
        try:
            import onnxruntime
        except (ImportError, OSError) as e:
            raise EffektizerFehler("Zum Kolorieren wird onnxruntime benötigt:\n"
                                   "py -3.12 -m pip install onnxruntime") from e
        video_modell, stable_modell = deoldify_dateien(auftrag)
        auftrag.melden("log", "Starte DeOldify-Video/Stable-Pipeline …")
        try:
            anbieter = [a for a in ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider")
                        if a in onnxruntime.get_available_providers()]
            optionen_ort = onnxruntime.SessionOptions()
            if "DmlExecutionProvider" in anbieter:  # Vorgabe für DirectML
                optionen_ort.enable_mem_pattern = False
                optionen_ort.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
            self.netz_video = onnxruntime.InferenceSession(str(video_modell), sess_options=optionen_ort,
                                                           providers=anbieter)
            self.netz_stable = onnxruntime.InferenceSession(str(stable_modell), sess_options=optionen_ort,
                                                             providers=anbieter)
        except Exception as e:
            raise EffektizerFehler(f"Das Kolorierungsnetz konnte nicht gestartet werden:\n{e}") from e
        auftrag.melden("log", "KI läuft auf: " + self.netz_video.get_providers()[0])
        if self.netz_video.get_providers()[0] == "CPUExecutionProvider":
            auftrag.melden("log", "Tipp: Mit Grafikkarte deutlich schneller: py -3.12 -m pip uninstall "
                                  "onnxruntime, danach py -3.12 -m pip install onnxruntime-directml")
        self.eingang_video = self.netz_video.get_inputs()[0].name
        self.eingang_stable = self.netz_stable.get_inputs()[0].name
        self.seite = KI_STUFEN[optionen["qualitaet"]]
        self.ab = self.klein = self.grau_vorher = None
        self.alter = 0
        self.referenz_palette = None
        self.haut = self.hautmaske = self.ab_basis = self.grau_basis = None
        self.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
        self.masken_basis = self.vorgaben = None
        self.kleidung = KleidungsFarben(cv2, np) if optionen["kleiderfix"] > 0 else None
        if optionen["haut"] > 0 or optionen["kleiderfix"] > 0 or optionen["maske"] == "Ja":
            self.haut = HautSegmentierer(cv2, np, onnxruntime, auftrag, anbieter)
            auftrag.melden("log", "Neuronale Hautsegmentierung ist aktiviert.")

    def referenzen_vorbereiten(self, pfade):
        """Erzeugt aus Referenzbildern eine luminanzabhängige Lab-Farbpalette."""
        cv, np = self.cv2, self.np
        if not pfade:
            return
        sammlungen = [[] for _ in range(32)]
        for pfad in pfade:
            bild = referenz_laden(pfad, cv, np)
            bgr = bild[:, :, :3]
            # Kleine Stichprobe genügt; verhindert unnötig hohen Speicherbedarf.
            h, w = bgr.shape[:2]
            faktor = min(512 / max(w, h), 1.0)
            if faktor < 1:
                bgr = cv.resize(bgr, (max(1, round(w*faktor)), max(1, round(h*faktor))),
                                interpolation=cv.INTER_AREA)
            lab = cv.cvtColor(bgr, cv.COLOR_BGR2Lab)
            luminanz = lab[:, :, 0].astype(np.uint8)
            chroma = lab[:, :, 1:].astype(np.float32) - 128.0
            bins = np.minimum(luminanz.astype(np.int32) * 32 // 256, 31)
            # Neutrale Referenzpixel (Wände, Himmel, weiße Kleidung) dürfen
            # keine globale Farbstimmung auf das ganze Video übertragen.
            chroma_staerke = np.linalg.norm(chroma, axis=2)
            farbig = chroma_staerke >= 22.0
            for i in range(32):
                maske = (bins == i) & farbig
                if np.any(maske):
                    sammlungen[i].append(np.median(chroma[maske], axis=0))
        palette = np.zeros((32, 2), dtype=np.float32)
        vorhanden = np.zeros(32, dtype=bool)
        for i, werte in enumerate(sammlungen):
            if werte:
                palette[i] = np.mean(werte, axis=0)
                vorhanden[i] = True
        # Fehlende Helligkeitsbereiche bleiben neutral statt eine Rot-/Gelbfarbe
        # aus einem benachbarten Bereich zu übernehmen.
        self.referenz_palette = palette
        self.referenz_palette_vorhanden = vorhanden

    def referenz_farben_mischen(self, ab, bgr):
        if self.referenz_palette is None:
            return ab
        cv, np = self.cv2, self.np
        bgr8 = np.clip(bgr * 255.0, 0, 255).astype(np.uint8)
        lab = cv.cvtColor(bgr8, cv.COLOR_BGR2Lab)
        bins = np.minimum(lab[:, :, 0].astype(np.int32) * 32 // 256, 31)
        ref_ab = self.referenz_palette[bins]
        maske = self.referenz_palette_vorhanden[bins]
        # Nur tatsächlich farbige Referenzbereiche schwach einmischen. Die
        # Referenz ist eine Farbrichtung, kein globaler Rot-/Braunfilter.
        # Referenzfarben nur dort einmischen, wo DeOldify selbst bereits eine
        # belastbare Farbvorhersage liefert. Ohne diese Vertrauensmaske kann
        # ein einzelner roter/oranger Referenzbereich das gesamte Bild färben.
        sicherheit = np.linalg.norm(ab, axis=2)
        sicherheit = np.clip((sicherheit - 8.0) / 18.0, 0.0, 1.0)
        gewicht = (0.18 * self.o["referenz"] * maske.astype(np.float32) * sicherheit)[:, :, None]
        return ab * (1.0 - gewicht) + ref_ab * gewicht

    def hautton_korrigieren(self, chroma, hell, maske):
        """Zieht a*/b* auf der Haut zu einem natürlichen Ton (gegen Orange-/Graustich)."""
        np = self.np
        skala = np.clip(hell / 60.0, .35, 1.1)[:, :, None]
        ziel = np.array((13.0, 17.0), np.float32) * skala * self.o["saettigung"]
        gewicht = (maske * self.o["haut"])[:, :, None]
        return chroma * (1.0 - gewicht) + ziel * gewicht

    def farben_schaetzen(self, bgr):
        cv, np, n = self.cv2, self.np, self.seite
        h, w = bgr.shape[:2]
        # Beide DeOldify-Netze erhalten eine quadratische, normalisierte
        # Graustufen-RGB-Eingabe. Die Original-Luminanz wird später beibehalten.
        klein = cv.resize(bgr, (n, n), interpolation=cv.INTER_AREA).astype(np.float32)
        lab = cv.cvtColor(klein, cv.COLOR_BGR2Lab)
        lab[:, :, 1:] = 0.0
        rgb = np.clip(cv.cvtColor(lab, cv.COLOR_Lab2RGB), 0.0, 1.0).astype(np.float32)
        # Diese ONNX-Konvertierungen erwarten NCHW-RGB im Bereich 0..255.
        # Die enthaltene ImageNet-Normalisierung (Mittelwerte 0.485/0.456/0.406
        # und Standardabweichungen 0.229/0.224/0.225) darf nicht doppelt
        # angewendet werden; eine zusätzliche -1..1-Normierung erzeugt einen
        # starken Grün-/Blaustich.
        eingabe = (rgb * 255.0).astype(np.float32).transpose(2, 0, 1)[None]

        def ausgabe_ab(netz, eingangsname):
            roh = np.asarray(netz.run(None, {eingangsname: eingabe})[0])
            if roh.ndim == 4:
                roh = roh[0]
            if roh.ndim != 3:
                raise EffektizerFehler("DeOldify lieferte kein 3D-Farbresultat.")
            if roh.shape[0] in (2, 3, 4):
                roh = roh.transpose(1, 2, 0)
            if roh.shape[2] < 2:
                raise EffektizerFehler("DeOldify lieferte weniger als zwei Farbkanäle.")
            roh = roh[:, :, :3].astype(np.float32)
            if not np.isfinite(roh).all():
                raise EffektizerFehler("DeOldify lieferte ungültige Farbkanäle.")
            if roh.shape[2] == 2:
                # Typische DeOldify-ONNX-Ausgabe: normalisierte a*/b*-Kanäle.
                if float(np.max(np.abs(roh))) <= 2.5:
                    return roh[:, :, :2] * 110.0
                return roh[:, :, :2] - 128.0
            # Falls eine Konvertierung RGB statt a*/b* ausgibt, in Lab wandeln.
            if float(np.min(roh)) < -0.1:
                roh = (roh + 1.0) * .5
            elif float(np.max(roh)) > 1.5:
                roh = roh / 255.0
            # Bei float32-Lab liefert OpenCV a*/b* bereits um 0 zentriert;
            # die 128er-Verschiebung gilt nur für uint8-Lab und würde hier
            # einen starken blaugrünen Farbstich erzeugen.
            modell_lab = cv.cvtColor(np.clip(roh[:, :, :3], 0, 1).astype(np.float32),
                                     cv.COLOR_RGB2Lab)
            return modell_lab[:, :, 1:].astype(np.float32)

        video_ab = ausgabe_ab(self.netz_video, self.eingang_video)
        stable_ab = ausgabe_ab(self.netz_stable, self.eingang_stable)
        # Video bleibt dominant für Bewegungs-/Szenenkonstanz; Stable ergänzt
        # natürliche Haut- und Hintergrundtöne ohne Vollbild-Farbverschiebung.
        ab = .70 * video_ab + .30 * stable_ab
        return cv.resize(ab.astype(np.float32), (w, h), interpolation=cv.INTER_LINEAR)

    def chroma_kanten_schuetzen(self, ab, grau):
        """Korrigiert Farbsaum-Artefakte an feinen Konturen (z.B. Fingern)."""
        cv, np = self.cv2, self.np
        # Guided Filter: Die Helligkeitskanten des Originalbildes steuern die
        # Glättung. Anders als ein normaler Weichzeichner verwischt er die
        # Chromakanäle nicht über starke Objektgrenzen hinweg.
        guide = grau.astype(np.float32) / 255.0
        # Kleineres Fenster und strengere Regularisierung verhindern, dass die
        # Farbe einer Wand, Jacke oder Lampe über die ganze Nachbarschaft läuft.
        radius, eps = 2, 0.0012
        fenster = (2 * radius + 1, 2 * radius + 1)
        mittel_i = cv.boxFilter(guide, -1, fenster, normalize=True)
        mittel_ii = cv.boxFilter(guide * guide, -1, fenster, normalize=True)
        var_i = np.maximum(mittel_ii - mittel_i * mittel_i, 0.0)
        ausgabe = np.empty_like(ab, dtype=np.float32)
        for kanal in range(2):
            p = ab[:, :, kanal].astype(np.float32)
            mittel_p = cv.boxFilter(p, -1, fenster, normalize=True)
            mittel_ip = cv.boxFilter(guide * p, -1, fenster, normalize=True)
            kov = mittel_ip - mittel_i * mittel_p
            a = kov / (var_i + eps)
            b = mittel_p - a * mittel_i
            mittel_a = cv.boxFilter(a, -1, fenster, normalize=True)
            mittel_b = cv.boxFilter(b, -1, fenster, normalize=True)
            ausgabe[:, :, kanal] = mittel_a * guide + mittel_b
        # Nur sanft an den Helligkeitskanten ausrichten, nirgends entsättigen:
        # Abdunkeln der Farbkanäle an Kanten machte Kies und Laub fleckig.
        return 0.5 * ab + 0.5 * ausgabe

    def personenrand_schuetzen(self, chroma, person):
        """Entfernt den künstlichen Farbsaum außerhalb einer Personenkontur."""
        cv, np = self.cv2, self.np
        maske = (person > .5).astype(np.uint8)
        if not maske.any() or maske.mean() > .85:
            return chroma
        # Nur der Außenring wird neutralisiert; die Person selbst bleibt voll
        # koloriert. Mehrere Pixel Ringbreite decken Modell- und Resampling-Saum.
        aussen = cv.dilate(maske, np.ones((9, 9), np.uint8), iterations=1)
        ring = np.clip(aussen.astype(np.float32) - maske.astype(np.float32), 0, 1)
        ring = cv.GaussianBlur(ring, (0, 0), sigmaX=1.4, sigmaY=1.4)
        ring = np.clip(ring * 1.15, 0, .92)
        return chroma * (1.0 - ring[:, :, None])

    def anwenden(self, frame, zeit: float = 0.0):
        cv, np = self.cv2, self.np
        h, w = frame.shape[:2]
        bgr = frame[:, :, :3].astype(np.float32) / 255
        grau = cv.cvtColor(frame[:, :, :3], cv.COLOR_BGR2GRAY)
        klein = cv.resize(grau, (64, 36), interpolation=cv.INTER_AREA)

        # Szenenschnitt-Erkennung vor dem Warping verhindert Farbübertragungen
        # zwischen unterschiedlichen Einstellungen.
        schnitt = self.klein is not None and cv.absdiff(klein, self.klein).mean() > 36
        gewarpt = None
        # Kein globales Chroma-Warping im Standardpfad: Es kann bei gleichen
        # Helligkeiten Farben von Wänden/Kleidung auf Nachbarflächen ziehen.
        # Dadurch wird jeder Frame ausschließlich aus dem aktuellen Bild,
        # beiden DeOldify-Netzen und der Referenzpalette berechnet.
        flow_aktiv = True
        if flow_aktiv and self.ab is not None and not schnitt:
            # Rückwärtsfluss vom Schlüsselbild, verkleinert berechnet (schnell).
            f = min(1.0, 384 / max(h, w))
            gr = (max(32, round(w*f)), max(32, round(h*f)))
            # DIS liefert den Vorwärtsfluss vom gespeicherten Schlüsselbild
            # zum aktuellen Frame. Zuvor wurde die Richtung vertauscht und
            # anschließend mit dem falschen Vorzeichen remappt: Das erzeugte
            # die sichtbaren farbigen Geisterbilder und das Chroma-Lag.
            fluss = self.dis.calc(cv.resize(self.grau_basis, gr, interpolation=cv.INTER_AREA),
                                  cv.resize(grau, gr, interpolation=cv.INTER_AREA), None)
            fluss = cv.resize(fluss, (w, h))
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            # Für jeden aktuellen Pixel wird die Quellposition im Schlüsselbild
            # gesucht: aktuelle Position minus Vorwärtsfluss. BORDER_CONSTANT
            # verhindert, dass Randfarben in neue Bildbereiche kopiert werden.
            map_x = xx - fluss[:, :, 0] * (w / gr[0])
            map_y = yy - fluss[:, :, 1] * (h / gr[1])
            gewarpt = cv.remap(self.ab_basis, map_x, map_y, cv.INTER_LINEAR,
                               borderMode=cv.BORDER_CONSTANT, borderValue=0)
        schluessel = self.ab is None or schnitt or not flow_aktiv or self.alter >= self.o["intervall"]
        faellig = self.vorgaben is not None and self.vorgaben.faellig(zeit)
        schluessel = schluessel or faellig
        karte = gueltig = None
        if gewarpt is not None:
            karte = (map_x, map_y)
            # Wo das verschobene Schlüsselbild passt (ohne Helligkeitsflackern), gilt
            # die bisherige Farbe weiter.
            diff = cv.remap(self.grau_basis, map_x, map_y, cv.INTER_LINEAR,
                            borderMode=cv.BORDER_CONSTANT, borderValue=0).astype(np.float32) - grau
            diff = cv.blur(np.abs(diff - np.median(diff[::4, ::4])), (3, 3))
            gueltig = np.clip((21 - diff) / 11, 0, 1)
            # Helligkeit allein reicht bei Wänden und Kleidung nicht aus:
            # ähnliche Luma-Flächen können nebeneinander liegen. Wenn die
            # lokale Kantenstruktur des gewarpten Schlüsselbilds nicht zur
            # aktuellen Aufnahme passt, wird der Farbtransport an dieser
            # Grenze abgeschaltet statt in das Nachbarobjekt zu bluten.
            quelle = cv.remap(self.grau_basis, map_x, map_y, cv.INTER_LINEAR,
                              borderMode=cv.BORDER_CONSTANT, borderValue=0).astype(np.float32)
            sx = cv.Sobel(quelle, cv.CV_32F, 1, 0, ksize=3)
            sy = cv.Sobel(quelle, cv.CV_32F, 0, 1, ksize=3)
            tx = cv.Sobel(grau.astype(np.float32), cv.CV_32F, 1, 0, ksize=3)
            ty = cv.Sobel(grau.astype(np.float32), cv.CV_32F, 0, 1, ksize=3)
            kantenabweichung = np.abs(np.hypot(sx, sy) - np.hypot(tx, ty))
            kantenvertrauen = np.exp(-kantenabweichung / 28.0)
            gueltig *= np.clip(kantenvertrauen, 0, 1)
            # Passt kaum noch etwas zum Schlüsselbild, ist es ein Schnitt, auch wenn
            # sich beide Einstellungen in der Helligkeit ähneln.
            if gueltig.mean() < .35:
                schnitt = schluessel = True
                gewarpt = karte = gueltig = None
        if schluessel:
            neu = self.farben_schaetzen(bgr)
            neu = self.referenz_farben_mischen(neu, bgr)
            if self.ab is None or schnitt:
                self.ab = neu
            else:
                # Alte Farbe nur dort halten, wo sich das Bild nicht bewegt hat.
                # Bewegte Stellen bekommen sofort die neue Schätzung, sonst
                # bleibt z. B. die Jackenfarbe auf der Wand zurück.
                diff = cv.blur(cv.absdiff(grau, self.grau_vorher), (9, 9)).astype(np.float32)
                halten = (.85 * np.clip((10.0 - diff) / 6.0, 0.0, 1.0))[:, :, None]
                self.ab = halten * self.ab + (1.0 - halten) * neu
            self.alter = 0
            # Schlüsselbild merken: Der Optical Flow warpt immer direkt von hier,
            # damit sich keine Verschiebungen von Bild zu Bild aufsummieren.
            self.ab_basis, self.grau_basis = self.ab, grau.copy()
        elif gewarpt is not None:
            self.ab = gewarpt
        self.alter += 1
        self.klein = klein
        if schnitt and self.kleidung:
            self.kleidung.zuruecksetzen()

        # Float-Lab verwendet echte a*/b*-Werte um 0 (nicht uint8-Offsets
        # um 128). Ein +128 hier erzeugt einen massiven Rot-/Magenta-Stich.
        lab = cv.cvtColor(bgr, cv.COLOR_BGR2Lab)
        chroma = self.ab * self.o["saettigung"]
        # Kantenbewusste Nachbearbeitung reduziert Farbsäume an Händen,
        # Fingern, Haaren und Kleidung, ohne Konturen pauschal weichzuzeichnen.
        chroma = self.chroma_kanten_schuetzen(chroma, grau)
        hautmaske = None
        if self.haut is not None:
            if schluessel or self.masken_basis is None:
                # Das Hautnetz sieht das vorläufig kolorierte Bild.
                lab[:, :, 1:] = np.clip(chroma, -127.0, 127.0)
                self.masken_basis = self.haut.maske(cv.cvtColor(lab, cv.COLOR_Lab2BGR).clip(0, 1), grau)
                hautmaske, stoff, person = self.masken_basis
            else:  # Masken mit demselben Fluss wie die Farben verschieben
                hautmaske, stoff, person = (
                    cv.remap(m, map_x, map_y, art, borderMode=cv.BORDER_CONSTANT, borderValue=0)
                    for m, art in zip(self.masken_basis,
                                      (cv.INTER_LINEAR, cv.INTER_LINEAR, cv.INTER_NEAREST)))
            chroma = self.hautton_korrigieren(chroma, lab[:, :, 0], hautmaske)
            if self.kleidung:
                chroma = self.kleidung.anwenden(chroma, lab[:, :, 0], stoff * (1 - hautmaske),
                                                person, self.o["kleiderfix"])
            self.hautmaske = hautmaske
        if self.vorgaben is not None:
            if self.grau_vorher is not None and not schnitt:
                # Rückwärtsfluss: wo lag jeder aktuelle Pixel im vorigen Bild?
                fluss = self.dis.calc(grau, self.grau_vorher, None)
                yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
                karte = (xx + fluss[:, :, 0], yy + fluss[:, :, 1])
            lab[:, :, 1:] = np.clip(chroma, -127.0, 127.0)
            bild8 = np.clip(cv.cvtColor(lab, cv.COLOR_Lab2BGR) * 255, 0, 255).astype(np.uint8)
            chroma = self.vorgaben.anwenden(chroma, lab[:, :, 0], bild8, zeit, schluessel,
                                            schnitt, karte, hautmaske)
        self.grau_vorher = grau.copy()
        lab[:, :, 1:] = np.clip(chroma, -127.0, 127.0)
        farbig = cv.cvtColor(lab, cv.COLOR_Lab2BGR)
        frame[:, :, :3] = np.rint(np.clip(farbig, 0.0, 1.0) * 255).astype(np.uint8)
        if hautmaske is not None and self.o["maske"] == "Ja":
            g = (hautmaske * .65)[:, :, None]
            frame[:, :, :3] = (frame[:, :, :3] * (1 - g) + g * np.array((0, 255, 0), np.float32)).astype(np.uint8)


class GesichtsErkenner:
    """YuNet über cv2.FaceDetectorYN (OpenCV 4.x ab 4.8 und 5.x)."""
    SEITE = 640  # feste Eingabegröße des Modells

    def __init__(self, cv2, np):
        self.cv2, self.np = cv2, np
        if not hasattr(cv2, "FaceDetectorYN"):
            raise EffektizerFehler("Diese OpenCV-Version ist zu alt. Bitte aktualisieren:\n"
                                   "py -3.12 -m pip install -U opencv-python")
        modell = yunet_datei()
        try:
            # Als Bytes laden: OpenCV scheitert unter Windows an Umlauten im Pfad.
            puffer = np.frombuffer(modell.read_bytes(), dtype=np.uint8)
            self.netz = cv2.FaceDetectorYN.create(
                "onnx", puffer, np.empty(0, dtype=np.uint8), (self.SEITE, self.SEITE), 0.7, 0.3, 50)
        except (cv2.error, OSError) as e:
            raise EffektizerFehler(f"OpenCV kann das Gesichtsmodell nicht laden:\n{e}") from e

    def groesstes_gesicht(self, bild):
        cv, np, n = self.cv2, self.np, self.SEITE
        h, w = bild.shape[:2]
        bgr = cv.cvtColor(bild, cv.COLOR_BGRA2BGR)
        # Kleinere Stufen nur, falls nichts gefunden wird (bildfüllende Porträts).
        for ziel in (n, n // 2, n // 4):
            faktor = min(1.0, ziel / max(h, w))
            bw, bh = max(1, round(w * faktor)), max(1, round(h * faktor))
            flaeche = np.zeros((n, n, 3), dtype=np.uint8)
            flaeche[:bh, :bw] = cv.resize(bgr, (bw, bh), interpolation=cv.INTER_AREA)
            _, gesichter = self.netz.detect(flaeche)
            if gesichter is None or len(gesichter) == 0:
                continue
            x, y, gw, gh = max(gesichter, key=lambda g: g[2] * g[3])[:4] / faktor
            l, t = max(0, round(float(x))), max(0, round(float(y)))
            r, b = min(w, round(float(x + gw))), min(h, round(float(y + gh)))
            if r - l > 1 and b - t > 1:
                return l, t, r - l, b - t
        return None


def ueberlagern(zieldaten, src, x: int, y: int, np) -> bool:
    """Legt src (float32-BGRA, vormultipliziert, 0–1) an Position x/y über zieldaten."""
    vh, vw = zieldaten.shape[:2]
    bh, bw = src.shape[:2]
    l, t, r, b = max(x, 0), max(y, 0), min(vw, x+bw), min(vh, y+bh)
    if l >= r or t >= b:
        return False
    src = src[t-y:b-y, l-x:r-x]
    ziel = zieldaten[t:b, l:r]
    dst = ziel.astype(np.float32) / 255
    sa, da = src[:, :, 3:4], dst[:, :, 3:4]
    oa = sa + da * (1-sa)
    premul = src[:, :, :3] + dst[:, :, :3] * da * (1-sa)
    rgb = np.divide(premul, oa, out=np.zeros_like(premul), where=oa > 0)
    ziel[:, :, :3] = np.rint(np.clip(rgb, 0, 1) * 255).astype(np.uint8)
    ziel[:, :, 3:4] = np.rint(oa * 255).astype(np.uint8)
    return bool(np.any(sa > 0))


class Doppelgaenger:
    """Stellt die Person frei und setzt sie deckend als Klon ins Bild."""
    ARBEITSGROESSE = 320  # längste Seite für GrabCut

    def __init__(self, cv2, np, optionen: dict, fps: float, breite: int, hoehe: int):
        self.cv2, self.np, self.o = cv2, np, optionen
        verzug = round(optionen["verzug"] * fps)
        anteil = 0.6 if optionen["modus"] == D_PERSON else 0.15
        if verzug * breite * hoehe * 4 * anteil > 700 * 1024**2:
            raise EffektizerFehler("Doppelgänger: Die Verzögerung braucht bei dieser Auflösung zu viel "
                                   "Arbeitsspeicher. Bitte verkürzen.")
        self.puffer = deque(maxlen=verzug + 1)
        self.erkenner = GesichtsErkenner(cv2, np)
        self.vorher = None  # (Gesichtsbox, Maske in Bildgröße) gegen Flimmern

    def freistellen(self, bild, box):
        """Deckkraftmaske der Person in Bildgröße (uint8), sonst None."""
        cv, np = self.cv2, self.np
        x, y, w, h = box
        vh, vw = bild.shape[:2]
        if self.o["modus"] == D_PERSON:
            l, t, r, b = x - 1.5*w, y - 0.8*h, x + 2.5*w, vh
        else:
            l, t, r, b = x - 0.4*w, y - 0.6*h, x + 1.4*w, y + 1.4*h
        l, t, r, b = max(0, round(l)), max(0, round(t)), min(vw, round(r)), min(vh, round(b))
        f = min(1.0, self.ARBEITSGROESSE / max(r - l, b - t))
        gr = (max(8, round((r - l) * f)), max(8, round((b - t) * f)))
        klein = cv.resize(cv.cvtColor(bild[t:b, l:r], cv.COLOR_BGRA2BGR), gr, interpolation=cv.INTER_AREA)
        sx, sy = gr[0] / (r - l), gr[1] / (b - t)

        def punkt(px, py):  # in Gesichtsbreiten/-höhen relativ zur Gesichtsbox
            return round((x + px*w - l) * sx), round((y + py*h - t) * sy)

        def achsen(ax, ay):
            return max(1, round(ax*w*sx)), max(1, round(ay*h*sy))

        unten = (b - y) / h
        maske = np.full((gr[1], gr[0]), cv.GC_PR_BGD, np.uint8)
        # Grobe Silhouette als Vermutung, Kern als sicher.
        cv.ellipse(maske, punkt(.5, .42), achsen(.8, .85), 0, 0, 360, cv.GC_PR_FGD, -1)
        if self.o["modus"] == D_PERSON:
            schultern = [punkt(.1, 1.0), punkt(.9, 1.0), punkt(1.8, 1.45),
                         punkt(1.95, unten), punkt(-.95, unten), punkt(-.8, 1.45)]
            cv.fillPoly(maske, [np.array(schultern, np.int32)], cv.GC_PR_FGD)
            cv.rectangle(maske, punkt(.15, 1.45), punkt(.85, min(unten, 2.8)), cv.GC_FGD, -1)
            if unten > 1.7:  # Schultern und Jacke, auch bei dunkler Kleidung
                jacke = [punkt(-.1, 1.35), punkt(1.1, 1.35), punkt(1.75, 1.75),
                         punkt(1.85, unten), punkt(-.85, unten), punkt(-.75, 1.75)]
                cv.fillPoly(maske, [np.array(jacke, np.int32)], cv.GC_FGD)
        cv.ellipse(maske, punkt(.5, .52), achsen(.33, .42), 0, 0, 360, cv.GC_FGD, -1)
        rand = 3
        if t > 0:
            maske[:rand] = cv.GC_BGD
        if l > 0:
            maske[:, :rand] = cv.GC_BGD
        if r < vw:
            maske[:, -rand:] = cv.GC_BGD
        # Bereits transparente Stellen (Chroma-Key) sind sicher Hintergrund.
        maske[cv.resize(bild[t:b, l:r, 3], gr) < 128] = cv.GC_BGD
        if not np.any((maske == cv.GC_FGD) | (maske == cv.GC_PR_FGD)):
            return None
        cv.setRNGSeed(0)
        try:
            cv.grabCut(klein, maske, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv.GC_INIT_WITH_MASK)
        except cv.error:
            return None
        vorn = ((maske == cv.GC_FGD) | (maske == cv.GC_PR_FGD)).astype(np.uint8)
        vorn = cv.morphologyEx(vorn, cv.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        # Nur das Teil behalten, das zum Gesicht gehört (keine losen Flecken).
        anzahl, marken = cv.connectedComponents(vorn)
        mx, my = punkt(.5, .52)
        marke = marken[min(max(my, 0), gr[1]-1), min(max(mx, 0), gr[0]-1)]
        if anzahl < 2 or marke == 0:
            return None
        teil = cv.resize((marken == marke).astype(np.float32), (r - l, b - t))
        voll = np.zeros((vh, vw), np.float32)
        voll[t:b, l:r] = teil
        if self.vorher and abs(self.vorher[0][0] - x) < w * .25 and abs(self.vorher[0][1] - y) < h * .25:
            voll = .65 * voll + .35 * self.vorher[1]
        self.vorher = (box, voll)
        # Schmale Kante: innen voll deckend, kein Durchscheinen.
        return np.rint(np.clip((voll - .3) / .4, 0, 1) * 255).astype(np.uint8)

    def ausschnitt(self, original):
        """(Person als BGRA-Ausschnitt, x, y) oder None."""
        cv, np = self.cv2, self.np
        box = self.erkenner.groesstes_gesicht(original)
        maske = None if box is None else self.freistellen(original, box)
        if maske is None or not maske.any():
            self.vorher = None
            return None
        x, y, w, h = cv.boundingRect(maske)
        teil = original[y:y+h, x:x+w].copy()
        teil[:, :, 3] = np.minimum(teil[:, :, 3], maske[y:y+h, x:x+w])
        return teil, x, y

    def vormultipliziert(self, teil):
        src = teil.astype(self.np.float32) / 255
        src[:, :, :3] *= src[:, :, 3:4]
        return src

    def anwenden(self, zieldaten) -> bool:
        cv, np = self.cv2, self.np
        aktuell = self.ausschnitt(zieldaten.copy())
        self.puffer.append(aktuell)
        if len(self.puffer) < self.puffer.maxlen or self.puffer[0] is None:
            return False
        teil, x, y = self.puffer[0]
        src = self.vormultipliziert(teil)
        if self.o["spiegeln"] == "Ja":
            src = cv.flip(src, 1)
        gesetzt = ueberlagern(zieldaten, src, x + round(zieldaten.shape[1] * self.o["versatz"] / 100), y, np)
        if aktuell is not None:  # Original wieder nach vorne holen.
            vorn, ox, oy = aktuell
            ueberlagern(zieldaten, self.vormultipliziert(vorn), ox, oy, np)
        return gesetzt


class Hyperspeed:
    """Zoom-Schlieren und Sternstreifen aus der Bildmitte."""

    def __init__(self, cv2, np, optionen: dict, breite: int, hoehe: int):
        self.cv2, self.np, self.o = cv2, np, optionen
        zufall = np.random.default_rng(24)  # fester Startwert: reproduzierbar
        self.winkel = zufall.uniform(0, 2*np.pi, 180)
        self.phase = zufall.uniform(0, 1, 180)
        self.tempo = zufall.uniform(.45, 1.2, 180)
        yy, xx = np.ogrid[-1:1:complex(0, hoehe), -1:1:complex(0, breite)]
        # 0 in der Mitte, 1 am Rand.
        self.rand = np.clip((np.sqrt(xx**2 + yy**2) - .2) / .7, 0, 1).astype(np.float32)[:, :, None]

    def anwenden(self, bild, zeit: float):
        cv, np, o = self.cv2, self.np, self.o
        if zeit < o["start"]:
            return
        t = zeit - o["start"]
        kraft = o["staerke"] * (min(1.0, t / o["anlauf"]) if o["anlauf"] else 1.0)
        if kraft <= 0:
            return
        h, w = bild.shape[:2]
        mitte = ((w - 1) / 2, (h - 1) / 2)
        farbe = bild[:, :, :3].astype(np.float32)
        summe = farbe.copy()
        for i in range(1, 8):
            m = cv.getRotationMatrix2D(mitte, 0, 1 + i * .035 * kraft)
            summe += cv.warpAffine(farbe, m, (w, h), borderMode=cv.BORDER_REPLICATE)
        farbe += (summe / 8 - farbe) * self.rand
        sterne = np.zeros((h, w, 3), np.uint8)
        radius = math.hypot(w, h) / 2
        dicke = max(1, round(h / 360))
        anteile = (self.phase + t * self.tempo) % 1
        for winkel, a in zip(self.winkel, anteile):
            r1 = radius * (.3 + a*a)
            r0 = max(radius * .28, r1 - radius * (.03 + .35 * a * kraft))
            c, sn = math.cos(winkel), math.sin(winkel)
            p0 = (round(mitte[0] + c*r0), round(mitte[1] + sn*r0))
            p1 = (round(mitte[0] + c*r1), round(mitte[1] + sn*r1))
            cv.line(sterne, p0, p1, (255, 235, 200), dicke, cv.LINE_AA)
        farbe += sterne.astype(np.float32) * kraft
        farbe += self.rand * np.array((45, 15, 0), np.float32) * kraft  # Blaustich
        bild[:, :, :3] = np.clip(farbe, 0, 255).astype(np.uint8)
        bild[:, :, 3] = np.maximum(bild[:, :, 3], (sterne.max(axis=2) * kraft).astype(np.uint8))


class Lichtschwert:
    """Zeichnet Klinge mit Leuchtschein, fest positioniert oder an einem Farbstab."""

    def __init__(self, cv2, np, optionen: dict):
        self.cv2, self.np, self.o = cv2, np, optionen
        self.letzte = None  # zuletzt gefundene Stabenden

    def verfolgen(self, original):
        cv, np = self.cv2, self.np
        hsv = cv.cvtColor(cv.cvtColor(original, cv.COLOR_BGRA2BGR), cv.COLOR_BGR2HSV)
        dist = np.abs(hsv[:, :, 0].astype(np.int16) - MARKEN[self.o["marke"]])
        maske = ((np.minimum(dist, 180 - dist) <= 10) & (hsv[:, :, 1] > 110)
                 & (hsv[:, :, 2] > 70)).astype(np.uint8)
        anzahl, marken, werte, _ = cv.connectedComponentsWithStats(maske)
        mindest = max(30, maske.size // 4000)
        bestes = None
        for i in range(1, anzahl):
            if werte[i, cv.CC_STAT_AREA] < mindest:
                continue
            yy, xx = np.nonzero(marken == i)
            punkte = np.column_stack((xx, yy)).astype(np.float32)
            mitte = punkte.mean(axis=0)
            _, vektoren = np.linalg.eigh(np.cov((punkte - mitte).T))
            achse = vektoren[:, 1]
            lage = (punkte - mitte) @ achse
            quer = (punkte - mitte) @ vektoren[:, 0]
            laenge = float(np.ptp(lage))
            # Nur längliche Flächen gelten als Stab.
            if laenge < 3 * max(1.0, float(np.ptp(quer))):
                continue
            if bestes is None or laenge > bestes[0]:
                bestes = (laenge, mitte + achse * lage.min(), mitte + achse * lage.max())
        if bestes is None:
            return None
        a, b = bestes[1], bestes[2]
        if a[1] < b[1]:  # Griff unten
            a, b = b, a
        return a, b

    def anwenden(self, bild, original, zeit: float) -> bool:
        cv, np, o = self.cv2, self.np, self.o
        h, w = bild.shape[:2]
        if o["modus"] == S_MARKE:
            enden = self.verfolgen(original)
            if enden is None:
                return False
            a, b = enden
        else:
            a = np.array((w * o["x"] / 100, h * o["y"] / 100))
            winkel = math.radians(o["winkel"] + o["schwung"] * math.sin(zeit * 3.2))
            b = a + np.array((math.sin(winkel), -math.cos(winkel))) * h * o["laenge"] / 100
        p0 = (round(float(a[0])), round(float(a[1])))
        p1 = (round(float(b[0])), round(float(b[1])))
        dicke = max(3, round(h / 55))
        klinge = np.zeros((h, w), np.uint8)
        cv.line(klinge, p0, p1, 255, round(dicke * 1.7), cv.LINE_AA)
        schein = (cv.GaussianBlur(klinge, (0, 0), dicke * .7).astype(np.float32) * 1.2
                  + cv.GaussianBlur(klinge, (0, 0), dicke * 2.4).astype(np.float32) * 1.3) / 255
        schein = np.clip(schein * (.93 + .07 * math.sin(zeit * 47)), 0, 1)
        leucht = schein[:, :, None] * np.array(KLINGEN[o["farbe"]], np.float32)
        farbe = bild[:, :, :3].astype(np.float32)
        farbe = 255 - (255 - farbe) * (255 - leucht) / 255  # additiv („Screen“)
        kern = np.zeros((h, w), np.uint8)
        cv.line(kern, p0, p1, 255, dicke, cv.LINE_AA)
        k = kern.astype(np.float32)[:, :, None] / 255
        farbe = farbe * (1 - k) + 255 * k
        bild[:, :, :3] = np.rint(np.clip(farbe, 0, 255)).astype(np.uint8)
        alpha = np.maximum(np.rint(schein * 255).astype(np.uint8), kern)
        bild[:, :, 3] = np.maximum(bild[:, :, 3], alpha)
        return True


class SciFiEffekt:
    """Leichte, assetfreie OpenCV-Effekte für den Raw-BGRA-Export."""

    def __init__(self, cv2, np, art, optionen):
        self.cv2, self.np, self.art, self.o = cv2, np, art, optionen

    def aktiv(self, zeit):
        return zeit >= self.o.get("start", 0)

    def anwenden(self, bild, zeit):
        cv, np = self.cv2, self.np
        if not self.aktiv(zeit):
            return
        h, w = bild.shape[:2]
        st = float(self.o.get("staerke", .7))
        rgb = bild[:, :, :3].astype(np.float32)
        if self.art == "holo":
            cyan = np.empty_like(rgb)
            cyan[:, :, 0], cyan[:, :, 1], cyan[:, :, 2] = rgb[:, :, 0] * .72 + 35, rgb[:, :, 1] * 1.05 + 20, rgb[:, :, 2] * .35
            scan = (0.82 + 0.18 * ((np.arange(h)[:, None] % 6) < 2)).astype(np.float32)[:, :, None]
            rauschen = np.random.default_rng(int(zeit * 30) + 7).normal(0, 4, (h, w, 1)).astype(np.float32)
            rgb = rgb * (1 - st) + (cyan * scan + rauschen) * st
            if int(zeit * 18) % 13 == 0:
                y = int((zeit * 97) % max(1, h))
                rgb[max(0, y-2):min(h, y+3)] = np.roll(rgb[max(0, y-2):min(h, y+3)], int(w * .025), axis=1)
        elif self.art == "bullet":
            phase = min(1.0, max(0.0, (zeit - self.o.get("start", 0)) / max(.2, self.o.get("dauer", 2))))
            gruen = np.empty_like(rgb)
            gruen[:, :, 0], gruen[:, :, 1], gruen[:, :, 2] = rgb[:, :, 0] * .12, rgb[:, :, 1] * 1.05 + 18, rgb[:, :, 2] * .18
            tunnel = np.zeros((h, w, 3), np.uint8)
            mitte = (w // 2, h // 2)
            for i in range(9):
                r = int((.08 + ((i / 9 + phase * .7) % 1) * .95) * max(w, h))
                cv.ellipse(tunnel, mitte, (r, max(1, int(r * h / max(1, w)))), 0, 0, 360, (20, 180, 65), max(1, h // 420), cv.LINE_AA)
            rgb = rgb * (1 - .35 * st) + gruen * (.35 * st) + tunnel.astype(np.float32) * (.35 * st)
        elif self.art == "xray":
            grau = cv.cvtColor(np.clip(rgb, 0, 255).astype(np.uint8), cv.COLOR_BGR2GRAY)
            kanten = cv.Canny(grau, 35, 110)
            xr = np.zeros_like(rgb)
            xr[:, :, 0], xr[:, :, 1], xr[:, :, 2] = grau * .55 + kanten * .9, grau * .9 + kanten * .4, grau * .95 + kanten * .15
            rgb = rgb * (1 - st) + xr * st
        elif self.art == "laser":
            overlay = np.zeros((h, w, 3), np.uint8)
            y = int(h * .31)
            for x in (int(w * .43), int(w * .57)):
                cv.line(overlay, (x, y), (0 if x < w/2 else w, int(h * .78)), (0, 0, 255), max(2, h // 120), cv.LINE_AA)
                cv.circle(overlay, (x, y), max(3, h // 90), (30, 40, 255), -1, cv.LINE_AA)
            glow = cv.GaussianBlur(overlay, (0, 0), max(2, h / 90))
            rgb = np.clip(rgb + glow.astype(np.float32) * st * .8 + overlay.astype(np.float32) * st, 0, 255)
        elif self.art == "intro":
            # Star Wars Intro Creator Stil (Kassel Labs):
            # 1) Tiefschwarzes Sternenfeld, 2) blaue Intro-Zeile, 3) gelber 3D-Crawl-Text
            t_local = max(0.0, zeit - self.o.get("start", 0))
            bg_space = np.zeros((h, w, 3), np.uint8)
            rng = np.random.default_rng(1977)
            star_n = max(120, (w * h) // 3200)
            sx = rng.integers(0, w, size=star_n)
            sy = rng.integers(0, h, size=star_n)
            sb = rng.integers(140, 255, size=star_n)
            for px, py, br in zip(sx, sy, sb):
                cv.circle(bg_space, (int(px), int(py)), 1 if br < 225 else 2, (int(br), int(br), int(br)), -1)

            if t_local < 3.5:
                fade_in = min(1.0, t_local / 0.8)
                fade_out = min(1.0, max(0.0, (3.5 - t_local) / 0.8))
                a_txt = fade_in * fade_out
                lines = ["A long time ago in a galaxy far,", "far away...."]
                font = cv.FONT_HERSHEY_SIMPLEX
                scale = max(0.55, w / 1150.0)
                thick = max(1, int(round(scale * 2.2)))
                for li, line in enumerate(lines):
                    (tw, th), _ = cv.getTextSize(line, font, scale, thick)
                    tx = max(10, (w - tw) // 2)
                    ty = int(h * 0.46 + li * (th + max(10, h // 32)))
                    cv.putText(bg_space, line, (tx, ty), font, scale,
                               (int(235 * a_txt), int(205 * a_txt), int(75 * a_txt)), thick, cv.LINE_AA)
            else:
                ct = t_local - 3.5
                crawl_w, crawl_h = max(640, w), max(900, int(h * 2.4))
                flat = np.zeros((crawl_h, crawl_w, 3), np.uint8)
                gold = (35, 200, 255)  # BGR für klassisches Star-Wars-Gelb
                font = cv.FONT_HERSHEY_SIMPLEX
                ep_scale = max(0.8, crawl_w / 720.0)
                ep_thick = max(2, int(round(ep_scale * 2.6)))
                title_scale = max(1.1, crawl_w / 520.0)
                title_thick = max(2, int(round(title_scale * 3.0)))
                body_scale = max(0.62, crawl_w / 1020.0)
                body_thick = max(1, int(round(body_scale * 2.2)))
                y_scroll = int(crawl_h * 0.86 - ct * (crawl_h * 0.095))

                ep_txt = "EPISODE IV"
                (tw, th), _ = cv.getTextSize(ep_txt, font, ep_scale, ep_thick)
                cv.putText(flat, ep_txt, ((crawl_w - tw) // 2, y_scroll), font, ep_scale, gold, ep_thick, cv.LINE_AA)
                y_cur = y_scroll + int(th * 2.1)

                title_txt = "A NEW HOPE"
                (tw, th), _ = cv.getTextSize(title_txt, font, title_scale, title_thick)
                cv.putText(flat, title_txt, ((crawl_w - tw) // 2, y_cur), font, title_scale, gold, title_thick, cv.LINE_AA)
                y_cur += int(th * 2.3)

                body_lines = [
                    "It is a period of civil war.",
                    "Rebel spaceships, striking",
                    "from a hidden base, have won",
                    "their first victory against",
                    "the evil Galactic Empire.",
                    "",
                    "During the battle, Rebel",
                    "spies managed to steal secret",
                    "plans to the Empire's",
                    "ultimate weapon, the DEATH",
                    "STAR, an armored space",
                    "station with enough power to",
                    "destroy an entire planet.",
                ]
                for line in body_lines:
                    if line:
                        (tw, th), _ = cv.getTextSize(line, font, body_scale, body_thick)
                        cv.putText(flat, line, ((crawl_w - tw) // 2, y_cur), font, body_scale, gold, body_thick, cv.LINE_AA)
                    y_cur += int(max(24, crawl_h * 0.048))

                # 3D-Perspektive nach oben verjüngen
                src_pts = np.float32([[0, 0], [crawl_w - 1, 0], [crawl_w - 1, crawl_h - 1], [0, crawl_h - 1]])
                dst_pts = np.float32([
                    [w * 0.40, h * 0.14],
                    [w * 0.60, h * 0.14],
                    [w * 1.06, h * 1.04],
                    [-w * 0.06, h * 1.04],
                ])
                M = cv.getPerspectiveTransform(src_pts, dst_pts)
                warped = cv.warpPerspective(flat, M, (w, h), flags=cv.INTER_LINEAR)
                # Weiches Ausblenden Richtung Horizont
                fade = np.clip((np.linspace(0.0, 1.0, h, dtype=np.float32) - 0.14) / 0.34, 0.0, 1.0)[:, None, None]
                bg_space = np.clip(bg_space.astype(np.float32) + warped.astype(np.float32) * fade, 0, 255).astype(np.uint8)

            rgb = rgb * (1.0 - st) + bg_space.astype(np.float32) * st
        bild[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)


class AnimeEffekt:
    """Assetfreie Energie- und Titeloverlays für Anime-/Superhelden-Szenen."""

    def __init__(self, cv2, np, art, optionen):
        self.cv2, self.np, self.art, self.o = cv2, np, art, optionen

    def anwenden(self, bild, zeit):
        cv, np = self.cv2, self.np
        start = self.o.get("start", 0)
        if zeit < start:
            return
        t = zeit - start
        st = float(self.o.get("staerke", .8))
        h, w = bild.shape[:2]
        layer = np.zeros((h, w, 3), np.uint8)
        if self.art == "saiyajin":
            cx, cy = w // 2, int(h * .43)
            aura = np.zeros((h, w), np.uint8)
            cv.ellipse(aura, (cx, cy), (max(12, int(w*.18)), max(18, int(h*.42))), 0, 0, 360, 210, max(2, h//90))
            aura = cv.GaussianBlur(aura, (0, 0), max(3, h/35))
            layer[:, :, 0] = aura * .12; layer[:, :, 1] = aura * .62; layer[:, :, 2] = aura
            for i in range(12):
                x = cx + int(math.sin(i * 2.7 + t * 4) * w * .18)
                cv.line(layer, (cx, int(h*.55)), (x, int(h*.05 + (i%3)*h*.08)), (40, 190, 255), max(1, h//300), cv.LINE_AA)
        elif self.art in ("kame", "hadouken"):
            if self.art == "kame":
                cx, cy = int(w * (.28 + .10 * min(1, t / max(.2, self.o.get("dauer", 2))))), int(h * .56)
                farbe = (255, 220, 80)
                cv.line(layer, (cx, cy), (w, cy), (210, 100, 20), max(3, h//35), cv.LINE_AA)
                cv.line(layer, (cx, cy), (w, cy), (255, 255, 240), max(1, h//95), cv.LINE_AA)
            else:
                cx, cy = int(w*.40), int(h*.55); farbe = (255, 170, 25)
                cv.line(layer, (cx, cy), (min(w, cx + int(w*.55)), cy), (255, 80, 10), max(2, h//45), cv.LINE_AA)
            puls = 1 + .12 * math.sin(t * 16)
            r = max(8, int(h * .075 * puls))
            cv.circle(layer, (cx, cy), r * 2, farbe, max(2, h//80), cv.LINE_AA)
            cv.circle(layer, (cx, cy), r, (255, 255, 245), -1, cv.LINE_AA)
        elif self.art == "sprung":
            phase = min(1, t / max(.2, self.o.get("dauer", 1.4)))
            cy = int(h * (.72 - .42 * math.sin(math.pi * phase)))
            for i in range(14):
                x = int((i + .5) * w / 14)
                cv.line(layer, (x, h), (x + int(math.sin(i+t*5)*w*.025), cy + int(h*.08)), (230, 230, 190), max(1, h//260), cv.LINE_AA)
            cv.ellipse(layer, (w//2, int(h*.78)), (int(w*.18*(1-phase*.5)), max(2, int(h*.025*(1-phase)))), 0, 0, 360, (80, 170, 230), max(2, h//100), cv.LINE_AA)
        elif self.art == "smallville":
            text = "SMALLVILLE"
            cv.putText(layer, text, (int(w*.18), int(h*.62)), cv.FONT_HERSHEY_TRIPLEX, max(.7, w/900), (70, 220, 255), max(1, h//320), cv.LINE_AA)
            cv.line(layer, (int(w*.12), int(h*.68)), (int(w*.88), int(h*.68)), (40, 150, 255), max(1, h//420), cv.LINE_AA)
        elif self.art == "feuerball":
            phase = min(1, t / max(.2, self.o.get("dauer", 2)))
            for side in (-1, 1):
                sx, sy = int(w*(.48 + side*.06)), int(h*.58)
                ex = int(w*(.12 if side < 0 else .88))
                x = int(sx + (ex-sx)*phase); y = int(sy - h*.15*math.sin(math.pi*phase))
                for q in range(5, 0, -1):
                    px = x - int((x-sx)*q*.035); py = y + int(h*.015*q)
                    cv.circle(layer, (px, py), max(2, int(h*.025*(1+q/5))), (40, 100+q*20, 255), -1, cv.LINE_AA)
                cv.circle(layer, (x, y), max(5, int(h*.045)), (80, 180, 255), -1, cv.LINE_AA)
                cv.circle(layer, (x, y), max(2, int(h*.018)), (255, 255, 235), -1, cv.LINE_AA)
        elif self.art == "hulk":
            phase = min(1.0, t / max(.2, self.o.get("dauer", 1.8)))
            # Grüne, schrittweise zunehmende Haut-/Bildtönung.
            bildfarbe = bild[:, :, :3].astype(np.float32)
            gruen = np.empty_like(bildfarbe)
            gruen[:, :, 0] = bildfarbe[:, :, 0] * .32
            gruen[:, :, 1] = bildfarbe[:, :, 1] * 1.12 + 18
            gruen[:, :, 2] = bildfarbe[:, :, 2] * .38
            gewicht = st * (.18 + .55 * phase)
            bild[:, :, :3] = np.clip(bildfarbe * (1 - gewicht) + gruen * gewicht, 0, 255).astype(np.uint8)
            cx, cy = w // 2, int(h * .48)
            aura = np.zeros((h, w), np.uint8)
            cv.ellipse(aura, (cx, cy), (max(15, int(w*.23)), max(20, int(h*.46))), 0, 0, 360,
                       int(180 + 70 * phase), max(2, h//65))
            aura = cv.GaussianBlur(aura, (0, 0), max(3, h/30))
            layer[:, :, 0] = aura * .08; layer[:, :, 1] = aura * .72; layer[:, :, 2] = aura * .08
            # Riss-/Muskelblitze aus dem Transformationszentrum.
            for i in range(14):
                winkel = i * (math.tau / 14) + t * .7
                r1, r2 = h * .08, h * (.22 + .18 * phase)
                p0 = (int(cx + math.cos(winkel)*r1), int(cy + math.sin(winkel)*r1))
                p1 = (int(cx + math.cos(winkel+.16)*r2), int(cy + math.sin(winkel+.16)*r2))
                cv.line(layer, p0, p1, (35, 230, 70), max(1, h//260), cv.LINE_AA)
            # Kurzer weißgrüner Transformationsimpuls am Anfang.
            if phase < .22:
                blitz = (1 - phase / .22) * st
                layer[:] = np.clip(layer.astype(np.float32) + 245 * blitz, 0, 255).astype(np.uint8)
        elif self.art in ("cartoon_family", "cartoon_simpsons", "cartoon_caricature"):
            # Assetfreier Cartoonizer: Farbflächen vereinfachen, Kanten
            # extrahieren und anschließend je nach Stil anders einfärben.
            quelle = bild[:, :, :3]
            klein = cv.resize(quelle, (max(32, w//2), max(32, h//2)), interpolation=cv.INTER_AREA)
            weich = cv.bilateralFilter(klein, 7, 45, 45)
            flaechen = cv.resize(weich, (w, h), interpolation=cv.INTER_NEAREST)
            quant = (flaechen // 32) * 32 + 16
            grau = cv.cvtColor(flaechen, cv.COLOR_BGR2GRAY)
            kanten = cv.Canny(grau, 55, 125)
            kanten = cv.dilate(kanten, np.ones((2, 2), np.uint8), iterations=1)
            cartoon = quant.astype(np.float32)
            if self.art == "cartoon_family":
                hsv = cv.cvtColor(np.clip(cartoon, 0, 255).astype(np.uint8), cv.COLOR_BGR2HSV)
                hsv[:, :, 1] = np.clip(hsv[:, :, 1].astype(np.int16) * 1.28 + 12, 0, 255).astype(np.uint8)
                cartoon = cv.cvtColor(hsv, cv.COLOR_HSV2BGR).astype(np.float32)
                linienfarbe = 18
            elif self.art == "cartoon_simpsons":
                # Gelb-warme, helle TV-Cartoon-Palette ohne Gesichtsmodell.
                cartoon = cartoon * .88 + np.array((18, 36, 48), np.float32)
                cartoon[:, :, 0] *= .82
                cartoon[:, :, 1] *= 1.04
                cartoon[:, :, 2] *= 1.10
                linienfarbe = 12
            else:
                scharf = cv.addWeighted(np.clip(cartoon, 0, 255).astype(np.uint8), 1.45,
                                        cv.GaussianBlur(np.clip(cartoon, 0, 255).astype(np.uint8), (0, 0), 3), -.45, 0)
                cartoon = scharf.astype(np.float32)
                linienfarbe = 8
            cartoon[kanten > 0] = linienfarbe
            staerke = st * (.72 if self.art != "cartoon_caricature" else .9)
            bild[:, :, :3] = np.clip(quelle.astype(np.float32) * (1 - staerke) + cartoon * staerke, 0, 255).astype(np.uint8)
        glow = cv.GaussianBlur(layer, (0, 0), max(2, h/45))
        bild[:, :, :3] = np.clip(bild[:, :, :3].astype(np.float32) +
                                 glow.astype(np.float32) * (.35 * st) + layer.astype(np.float32) * st, 0, 255).astype(np.uint8)


class MotionTracker:
    """Robuster Punkttracker ohne opencv-contrib, mit Szenen-/Verlust-Reset."""

    def __init__(self, cv2, np, optionen):
        self.cv2, self.np, self.o = cv2, np, optionen
        self.punkt, self.altgrau, self.spur = None, None, deque(maxlen=28)

    def anwenden(self, bild):
        cv, np = self.cv2, self.np
        h, w = bild.shape[:2]
        grau = cv.cvtColor(bild[:, :, :3], cv.COLOR_BGR2GRAY)
        if self.punkt is None:
            x, y = int(w * self.o.get("x", 50) / 100), int(h * self.o.get("y", 50) / 100)
            r = max(8, int(min(w, h) * self.o.get("groesse", 12) / 200))
            maske = np.zeros_like(grau); cv.rectangle(maske, (max(0, x-r), max(0, y-r)), (min(w-1, x+r), min(h-1, y+r)), 255, -1)
            punkte = cv.goodFeaturesToTrack(grau, 1, .01, 5, mask=maske)
            self.punkt = punkte.reshape(-1, 1, 2) if punkte is not None else np.array([[[x, y]]], np.float32)
        elif self.altgrau is not None:
            neu, status, _ = cv.calcOpticalFlowPyrLK(self.altgrau, grau, self.punkt, None, winSize=(21, 21), maxLevel=3)
            if neu is None or not status[0, 0]:
                self.punkt = None; self.spur.clear(); self.altgrau = grau; return False
            self.punkt = neu
        self.altgrau = grau.copy()
        x, y = np.rint(self.punkt[0, 0]).astype(int)
        if not (0 <= x < w and 0 <= y < h):
            self.punkt = None; return False
        self.spur.append((int(x), int(y)))
        for a, b in zip(list(self.spur)[:-1], list(self.spur)[1:]): cv.line(bild, a, b, (255, 180, 30, 255), 2, cv.LINE_AA)
        cv.drawMarker(bild, (int(x), int(y)), (40, 255, 255, 255), cv.MARKER_CROSS, max(18, h // 18), 2, cv.LINE_AA)
        return True


class Heldeneffekt:
    """Superspeed und Superheldenflug mit freigestellter Person."""

    def __init__(self, cv2, np, art: str, optionen: dict, fps: float, breite: int, hoehe: int,
                 greenscreen: bool, hintergrund=None):
        self.cv2, self.np, self.art, self.o = cv2, np, art, optionen
        self.greenscreen = greenscreen
        self.freisteller = None if greenscreen else Doppelgaenger(
            cv2, np, {"modus": D_PERSON, "verzug": 0, "spiegeln": "Nein", "versatz": 0},
            fps, breite, hoehe)
        self.letzter, self.alter = None, 0
        self.haltezeit = round(fps / 2)  # kurze Erkennungslücken überbrücken
        self.wolken = self.bild = None
        if hintergrund is not None:
            f = max(breite / hintergrund.shape[1], hoehe / hintergrund.shape[0])
            gross = cv2.resize(hintergrund, (math.ceil(hintergrund.shape[1] * f),
                                             math.ceil(hintergrund.shape[0] * f)))[:hoehe, :breite]
            # Gespiegelt aneinandergesetzt läuft der Hintergrund ohne Naht.
            self.bild = np.concatenate((gross, gross[:, ::-1]), axis=1)

    def person(self, frame):
        """(BGRA-Ausschnitt, x, y) oder None."""
        cv, np = self.cv2, self.np
        if self.greenscreen:
            maske = (frame[:, :, 3] > 128).astype(np.uint8)
            if not maske.any() or maske.mean() > .9:
                return None
            x, y, w, h = cv.boundingRect(maske)
            return frame[y:y+h, x:x+w].copy(), x, y
        neu = self.freisteller.ausschnitt(frame.copy())
        if neu is not None:
            self.letzter, self.alter = neu, 0
            return neu
        self.alter += 1
        return self.letzter if self.alter <= self.haltezeit else None

    def ohne_person(self, frame, teil, x, y):
        """Füllt die Stelle der Person aus der Umgebung auf (Näherung)."""
        cv, np = self.cv2, self.np
        h, w = frame.shape[:2]
        maske = np.zeros((h, w), np.uint8)
        maske[y:y+teil.shape[0], x:x+teil.shape[1]] = (teil[:, :, 3] > 20) * 255
        maske = cv.dilate(maske, np.ones((9, 9), np.uint8))
        f = min(1.0, 320 / max(h, w))
        gr = (max(8, round(w*f)), max(8, round(h*f)))
        klein = cv.resize(cv.cvtColor(frame, cv.COLOR_BGRA2BGR), gr, interpolation=cv.INTER_AREA)
        mk = (cv.resize(maske, gr) > 0).astype(np.uint8)
        voll = cv.resize(cv.inpaint(klein, mk, 5, cv.INPAINT_TELEA), (w, h))
        frame[:, :, :3][maske > 0] = voll[maske > 0]

    def himmel(self, frame, t: float):
        cv, np = self.cv2, self.np
        h, w = frame.shape[:2]
        if self.wolken is None:
            zufall = np.random.default_rng(7)
            klein = zufall.random((9, 16)).astype(np.float32)
            fein = zufall.random((36, 64)).astype(np.float32)
            rauschen = (cv.resize(klein, (w, h), interpolation=cv.INTER_CUBIC) * .75
                        + cv.resize(fein, (w, h), interpolation=cv.INTER_CUBIC) * .25)
            wolke = np.clip((rauschen - .45) * 2.8, 0, 1)[:, :, None]
            verlauf = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
            blau = (1 - verlauf) * np.array((200, 105, 35), np.float32) + verlauf * np.array((250, 205, 150), np.float32)
            himmel = np.rint(blau * (1 - wolke) + 248 * wolke).astype(np.uint8)
            himmel = np.broadcast_to(himmel, (h, w, 3))
            self.wolken = np.concatenate((himmel, himmel[:, ::-1]), axis=1)
        self.scrollen(frame, self.wolken, t)

    def scrollen(self, frame, streifen, t: float):
        h, w = frame.shape[:2]
        schritt = round(t * w * .6) * (1 if self.o["richtung"] == "Rechts" else -1)
        spalten = (self.np.arange(w) + schritt) % streifen.shape[1]
        frame[:, :, :3] = streifen[:, spalten, :3]
        frame[:, :, 3] = 255

    def tempostreifen(self, frame, t: float, staerke: float):
        cv, np = self.cv2, self.np
        h, w = frame.shape[:2]
        linien = np.zeros((h, w), np.uint8)
        zufall = np.random.default_rng(int(t * 24) + 1)
        for _ in range(28):
            x, y = int(zufall.integers(-w // 4, w)), int(zufall.integers(0, h))
            laenge = int(zufall.integers(max(2, w // 10), max(3, w // 3)))
            cv.line(linien, (x, y), (x + laenge, y), 200, max(1, round(h / 400)), cv.LINE_AA)
        a = linien.astype(np.float32)[:, :, None] / 255 * staerke
        frame[:, :, :3] = (frame[:, :, :3] * (1 - a) + 255 * a).astype(np.uint8)
        frame[:, :, 3] = np.maximum(frame[:, :, 3], (linien * staerke).astype(np.uint8))

    def quelle(self, teil, deckkraft=1.0):
        src = teil.astype(self.np.float32) / 255
        src[:, :, 3] *= deckkraft
        src[:, :, :3] *= src[:, :, 3:4]
        return src

    def anwenden(self, frame, zeit: float) -> bool:
        cv, np, o = self.cv2, self.np, self.o
        t = zeit - o["start"]
        if not 0 <= t < o["dauer"]:
            return False
        gefunden = self.person(frame)
        if gefunden is None:
            return False
        teil, x, y = gefunden
        h, w = frame.shape[:2]
        anteil = t / o["dauer"]
        vor = 1 if o["richtung"] == "Rechts" else -1
        if self.art == "speed":
            if not self.greenscreen:
                self.ohne_person(frame, teil, x, y)
            weg = o["strecke"] / 100 * w
            jetzt = x + vor * round(weg * anteil**2)  # beschleunigt
            # Bewegungsunschärfe des Hintergrunds
            k = max(3, round(w * .06 * min(1.0, anteil * 3)))
            frame[:, :, :3] = cv.blur(frame[:, :, :3], (k, 1))
            self.tempostreifen(frame, t, .7 * min(1.0, anteil * 3))
            abstand = max(2, round(teil.shape[1] * .22 * min(1.0, anteil * 2.5)))
            for i in range(5, 0, -1):  # hinterstes Nachbild zuerst
                ueberlagern(frame, self.quelle(teil, .5 * (1 - i / 6)), jetzt - vor * i * abstand, y, np)
            ueberlagern(frame, self.quelle(teil), jetzt, y, np)
            return True
        # Flug
        if o["hintergrund"] == H_HIMMEL:
            self.himmel(frame, t)
        elif o["hintergrund"] == H_BILD:
            self.scrollen(frame, self.bild, t)
        elif not self.greenscreen:
            self.ohne_person(frame, teil, x, y)
        self.tempostreifen(frame, t, .55)
        # Drehen mit vergrößerter Leinwand, damit nichts abgeschnitten wird.
        th, tw = teil.shape[:2]
        f = o["groesse"] / 100 * h / max(th, tw)
        m = cv.getRotationMatrix2D((tw / 2, th / 2), -vor * o["neigung"], f)
        c, sn = abs(m[0, 0]), abs(m[0, 1])
        nw, nh = max(1, math.ceil(th * sn + tw * c)), max(1, math.ceil(th * c + tw * sn))
        m[0, 2] += nw / 2 - tw / 2
        m[1, 2] += nh / 2 - th / 2
        gedreht = cv.warpAffine(self.quelle(teil), m, (nw, nh))  # vormultipliziert
        weite = w + nw
        links = round(-nw + weite * anteil) if vor > 0 else round(w - weite * anteil)
        oben = round(h * (.6 - .25 * anteil) - nh / 2 + h * .04 * math.sin(t * 5))
        ueberlagern(frame, gedreht, links, oben, np)
        return True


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
        self.erkenner = None
        self.referenz = None
        self.optionen = {}
        self.ref_gesicht = None
        self.ref_crop = None
        self.track_box = None
        self.track_points = None
        self.track_gray = None
        self.track_frames = 0

    def vorbereiten(self, bild, optionen: dict):
        self.optionen = optionen
        if optionen["modus"] == FEST:
            self.referenz = bild
            return

        self.erkenner = GesichtsErkenner(self.cv2, self.np)
        gesicht = self.erkenner.groesstes_gesicht(bild)
        if not gesicht:
            raise EffektizerFehler("In der Referenz wurde kein Gesicht erkannt. "
                                   "Bitte ein gut beleuchtetes Porträt oder den festen Bildaufkleber wählen.")
        x, y, w, h = gesicht
        # Dieselbe GrabCut-Freistellung wie beim Clone-Effekt, jedoch auf dem
        # Referenzbild. Dadurch bleiben Kopf, Hals, Schultern und Oberkörper
        # erhalten statt nur ein ovaler Gesichtsausschnitt.
        freisteller = Doppelgaenger(self.cv2, self.np,
                                    {"modus": D_PERSON, "verzug": 0, "spiegeln": "Nein", "versatz": 0},
                                    25, bild.shape[1], bild.shape[0])
        maske = freisteller.freistellen(bild, gesicht)
        if maske is None:
            raise EffektizerFehler("Der Kopf/Oberkörper der Referenz konnte nicht freigestellt werden.")
        l, t, rw, rh = self.cv2.boundingRect(maske)
        self.referenz = bild[t:t+rh, l:l+rw].copy()
        self.referenz[:, :, 3] = self.np.minimum(self.referenz[:, :, 3], maske[t:t+rh, l:l+rw])
        self.ref_gesicht = (x - l, y - t, w, h)
        self.ref_crop = (l, t, rw, rh)

    def anwenden(self, zieldaten, original, zeit: float) -> bool:
        vh, vw = zieldaten.shape[:2]
        if self.erkenner is not None:
            cv, np = self.cv2, self.np
            grau = cv.cvtColor(original[:, :, :3], cv.COLOR_BGR2GRAY)
            box = None
            # YuNet liefert die KI-Anker. Zwischen den Ankern verfolgt
            # Lucas-Kanade die Gesichtsmerkmale und verhindert Aufkleber-
            # Nachziehen bei Kamerabewegung.
            motion = self.optionen.get("tracking", "Motion Tracker") == "Motion Tracker"
            if motion and self.track_points is not None and self.track_gray is not None:
                neu, status, _ = cv.calcOpticalFlowPyrLK(
                    self.track_gray, grau, self.track_points, None,
                    winSize=(25, 25), maxLevel=3,
                    criteria=(cv.TERM_CRITERIA_EPS | cv.TERM_CRITERIA_COUNT, 20, .03))
                if neu is not None and status is not None and int(status.sum()) >= 2:
                    delta = (neu[status.reshape(-1) > 0] -
                             self.track_points[status.reshape(-1) > 0]).reshape(-1, 2)
                    # OpenCV liefert die Punkte häufig als (N, 1, 2).
                    # Vor dem Entpacken explizit auf (N, 2) reduzieren;
                    # sonst entsteht: „not enough values to unpack (expected 2, got 1)“.
                    dx, dy = np.rint(np.median(delta, axis=0)).astype(int).tolist()
                    bx, by, bw0, bh0 = self.track_box
                    self.track_box = (bx + int(dx), by + int(dy), bw0, bh0)
                    box = self.track_box
                    self.track_points = neu[status.reshape(-1) > 0].reshape(-1, 1, 2)
                else:
                    self.track_points = None
            # Regelmäßige KI-Re-Akquisition korrigiert Drift und setzt den
            # Tracker nach Szenenschnitten oder verlorenen Merkmalen zurück.
            if box is None or not motion or self.track_frames % 12 == 0:
                erkannt = self.erkenner.groesstes_gesicht(original)
                if erkannt is not None:
                    box = erkannt
                    self.track_box = box
                    x0, y0, bw0, bh0 = box
                    roi = grau[max(0, y0):min(vh, y0+bh0), max(0, x0):min(vw, x0+bw0)]
                    punkte = cv.goodFeaturesToTrack(roi, maxCorners=12, qualityLevel=.01, minDistance=4)
                    if punkte is not None:
                        punkte[:, 0, 0] += max(0, x0); punkte[:, 0, 1] += max(0, y0)
                        self.track_points = punkte.astype(np.float32)
            self.track_gray = grau
            self.track_frames += 1
            if box is None:
                return False
            x, y, fw, fh = box
            # Referenzkopf auf Zielkopf skalieren; die Crop-Position hält den
            # gesamten Oberkörper relativ zum Gesicht an der richtigen Stelle.
            rx, ry, rw, rh = self.ref_gesicht
            faktor = fw / max(1, rw)
            bw, bh = max(1, round(self.referenz.shape[1] * faktor)), max(1, round(self.referenz.shape[0] * faktor))
            x = round(x - rx * faktor)
            y = round(y - ry * faktor)
        else:
            rh, rw = self.referenz.shape[:2]
            bw = max(1, round(vw * self.optionen["groesse"] / 100))
            # Ein extrem schmales Porträt nicht höher als das ganze Videobild skalieren.
            bh = max(1, round(bw * rh / rw))
            if bh > vh:
                bw, bh = max(1, round(vh * rw / rh)), vh
            x = round((vw - 1) * self.optionen["x"] / 100 - bw / 2 + .5)
            y = round((vh - 1) * self.optionen["y"] / 100 - bh / 2 + .5)
        cv, np = self.cv2, self.np
        # Vormultipliziert skalieren: transparente Quellpixel erzeugen keine Farbsäume.
        ref = self.referenz.astype(np.float32) / 255
        ref[:, :, :3] *= ref[:, :, 3:4]
        res = cv.resize(ref, (bw, bh), interpolation=cv.INTER_AREA if bw < ref.shape[1] else cv.INTER_LINEAR)
        return ueberlagern(zieldaten, res, x, y, np)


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
        try:
            n = kanal.write(ansicht)
        except OSError as e:
            # Windows meldet eine geschlossene Pipe oft als [Errno 22] statt EPIPE.
            if e.errno in (errno.EINVAL, errno.EPIPE):
                raise BrokenPipeError("FFmpeg hat die Verbindung geschlossen.") from e
            raise
        if not n:
            raise BrokenPipeError("FFmpeg liest keine Videodaten mehr.")
        ansicht = ansicht[n:]


def nvenc_testen(auftrag: Auftrag, ffmpeg: str, encoder: str, geraet: str = "") -> bool:
    """Prüft echte NVENC-Nutzung, nicht nur die Encoder-Liste der FFmpeg-Builds."""
    codec = "hevc_nvenc" if encoder in ("h265_nvenc", "hevc_nvenc") else encoder
    if codec not in ("h264_nvenc", "hevc_nvenc"):
        return False
    # NVENC lehnt winzige Bilder ab (H.264 mindestens ca. 145×49 Pixel).
    args = ff_basis(ffmpeg) + ["-f", "lavfi", "-i", "color=s=320x240:r=30", "-frames:v", "3",
                               "-pix_fmt", "yuv420p", "-c:v", codec, "-preset", "p1"]
    if geraet:
        args += ["-gpu", geraet]
    try:
        auftrag.erfassen(args + ["-f", "null", "-"], "NVENC-GPU-Test", timeout=20)
        return True
    except EffektizerFehler as e:
        auftrag.melden("log", f"NVENC-Test fehlgeschlagen: {str(e)[-600:]}")
        return False


def export_encoder(auftrag: Auftrag, p: Projekt, ffmpeg: str) -> tuple[str, bool]:
    requested = p.export.get("encoder", "auto")
    if requested in ("libx264", "libx265"):
        return requested, False
    nvenc = "h265_nvenc" if requested == "h265_nvenc" else "h264_nvenc"
    # Ein ausdrücklich gewählter NVENC-Encoder gilt auch ohne das GPU-Häkchen.
    use_nvenc = p.export.get("gpu", True) or requested.endswith("nvenc")
    if use_nvenc and nvenc_testen(auftrag, ffmpeg, nvenc, p.export.get("gpu_device", "").strip()):
        return nvenc, True
    if requested == "h265_nvenc":
        auftrag.melden("log", "H.265-NVENC nicht verfügbar; verwende libx265 als CPU-Fallback.")
        return "libx265", False
    if requested == "h264_nvenc":
        auftrag.melden("log", "H.264-NVENC nicht verfügbar; verwende libx264 als CPU-Fallback.")
        return "libx264", False
    if use_nvenc:
        auftrag.melden("log", f"{nvenc} nicht verfügbar; verwende libx264 als CPU-Fallback.")
    return "libx264", False


def exportieren(auftrag: Auftrag, p: Projekt, ziel: Path, ffmpeg: str, ffprobe: str):
    """Exportiert; bricht NVENC ab, wird einmal mit dem CPU-Encoder wiederholt."""
    auftrag.encoder_abbruch = False
    try:
        return export_durchlauf(auftrag, p, ziel, ffmpeg, ffprobe)
    except EffektizerFehler as e:
        wahl = p.export.get("encoder", "auto")
        mit_gpu = p.export.get("gpu", True) or wahl.endswith("nvenc")
        if not (auftrag.encoder_abbruch and p.export["format"] == MP4
                and mit_gpu and not wahl.startswith("lib")):
            raise
        ersatz = "libx265" if wahl == "h265_nvenc" else "libx264"
        auftrag.melden("log", f"NVENC-Export fehlgeschlagen:\n{e}\n"
                              f"Neuer Versuch von vorn mit {ersatz} (CPU) …")
        auftrag.melden("fortschritt", 0)
        cpu = copy.copy(p)
        cpu.export = p.export | {"encoder": ersatz, "gpu": False}
        return export_durchlauf(auftrag, cpu, ziel, ffmpeg, ffprobe)


def export_durchlauf(auftrag: Auftrag, p: Projekt, ziel: Path, ffmpeg: str, ffprobe: str):
    if p.video is None:
        raise EffektizerFehler("Bitte zuerst ein Video importieren.")
    if any(gleicher_pfad(ziel, q) for q in [p.video, *p.referenzen]):
        raise EffektizerFehler("Der Export darf die Originalmedien nicht überschreiben.")
    info = ffprobe_video(auftrag, ffprobe, p.video)
    if p.plugins:
        auftrag.melden("log", "Aktive Plugins: " + ", ".join(p.plugins))
    audio = p.export["audio"] and info.audio_index is not None
    tempo = p.wert("langsam", "faktor") if p.aktiv("langsam") else 1.0
    raw = any(p.aktiv(k) for k in ("farbe", "chroma", "person", "doppel", "hyper", "speed", "flug", "saber",
                                   "holo", "bullet", "xray", "laser", "intro", "greenscreen", "tracker",
                                   "saiyajin", "kame", "hadouken", "sprung", "smallville", "feuerball", "hulk",
                                   "cartoon_family", "cartoon_simpsons", "cartoon_caricature"))
    video_encoder, nvenc = export_encoder(auftrag, p, ffmpeg) if p.export["format"] == MP4 else ("ffv1", False)
    auftrag.melden("log", f"Videoencoder: {video_encoder}" + (" · GPU-Beschleunigung aktiv" if nvenc else " · CPU-Pfad"))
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
        adapter = doppel = hyper = saber = held = kolor = None
        scifi = []
        anime = []
        tracker = None
        greenscreen_bg = None
        if p.aktiv("farbe"):
            kolor = Kolorierer(cv2, np, p.effekte["farbe"]["werte"], auftrag)
            auftrag.melden("log", f"Kolorieren (Stand 25.12., Schnitt-Fix): {p.effekte['farbe']['werte']}; "
                                  f"Referenzbilder: {len(p.referenzen)}; Farbvorgaben: "
                                  f"{[q['farbe'] for q in p.farbpunkte]}")
            if p.referenzen and kolor.o["referenz"] > 0:
                kolor.referenzen_vorbereiten(p.referenzen)
                auftrag.melden("log", f"Kolorierung nutzt {len(p.referenzen)} Referenzbild(er) als zusätzliche Farbleitlinie.")
            if p.farbpunkte:
                kolor.vorgaben = Farbvorgaben(cv2, np, p.farbpunkte, float(info.fps))
                auftrag.melden("log", f"{len(p.farbpunkte)} Farbvorgabe(n) aktiv.")
            auftrag.melden("log", "Driftfreier Farbmodus: jeder Frame wird neu aus DeOldify und Referenzen berechnet; globales Farbwarping ist deaktiviert.")
            if p.aktiv("grau"):
                auftrag.melden("log", "Hinweis: „Schwarzweiß“ entfernt die KI-Farben wieder.")
        if p.aktiv("speed") and p.aktiv("flug"):
            raise EffektizerFehler("Bitte entweder Superspeed oder Superheldenflug aktivieren, nicht beide.")
        for art in ("speed", "flug"):
            if p.aktiv(art):
                werte, flaeche = p.effekte[art]["werte"], None
                if art == "flug" and werte["hintergrund"] == H_BILD:
                    if p.referenz is None or not 0 <= p.referenz < len(p.referenzen):
                        raise EffektizerFehler("Für den Flug-Hintergrund ein Referenzbild auswählen.")
                    flaeche = referenz_laden(p.referenzen[p.referenz], cv2, np)
                held = Heldeneffekt(cv2, np, art, werte, float(info.fps), info.breite, info.hoehe,
                                    p.aktiv("chroma"), flaeche)
        if p.aktiv("hyper"):
            hyper = Hyperspeed(cv2, np, p.effekte["hyper"]["werte"], info.breite, info.hoehe)
        if p.aktiv("saber"):
            saber = Lichtschwert(cv2, np, p.effekte["saber"]["werte"])
        for art in ("holo", "bullet", "xray", "laser", "intro"):
            if p.aktiv(art):
                scifi.append(SciFiEffekt(cv2, np, art, p.effekte[art]["werte"]))
        for art in ("saiyajin", "kame", "hadouken", "sprung", "smallville", "feuerball", "hulk",
                    "cartoon_family", "cartoon_simpsons", "cartoon_caricature"):
            if p.aktiv(art):
                anime.append(AnimeEffekt(cv2, np, art, p.effekte[art]["werte"]))
        if p.aktiv("tracker"):
            tracker = MotionTracker(cv2, np, p.effekte["tracker"]["werte"])
        if p.aktiv("greenscreen"):
            if p.referenz is None or not 0 <= p.referenz < len(p.referenzen):
                raise EffektizerFehler("Für Greenscreen-Ersatz ein JPG-, JPEG- oder PNG-Referenzbild auswählen.")
            greenscreen_bg = referenz_laden(p.referenzen[p.referenz], cv2, np)
        if p.aktiv("doppel"):
            doppel = Doppelgaenger(cv2, np, p.effekte["doppel"]["werte"], float(info.fps),
                                   info.breite, info.hoehe)
        if p.aktiv("person"):
            auftrag.melden("log", "Personenersetzung: KI-Gesichtserkennung + GrabCut-Kopf/Oberkörper + Motion Tracker.")
            if p.referenz is None or not 0 <= p.referenz < len(p.referenzen):
                raise EffektizerFehler("Für die Personenersetzung ein Referenzbild importieren und auswählen.")
            adapter = adapter_erstellen(cv2, np)
            person_werte = dict(p.effekte["person"]["werte"])
            if p.aktiv("tracker"):
                person_werte["tracking"] = "Motion Tracker"
            adapter.vorbereiten(referenz_laden(p.referenzen[p.referenz], cv2, np), person_werte)
    auftrag.pruefen()
    erwartung = info.dauer / tempo if info.dauer else None
    auftrag.melden("log", f"Quelle: {p.video}\nZiel:   {ziel}")
    if raw or p.aktiv("rueck"):
        auftrag.melden("log", f"Verarbeitung in konstanter Bildrate: {bildrate(info)} fps.")
    if p.export["audio"] and not audio:
        auftrag.melden("log", "Keine Audiospur im Quellvideo; Export ohne Ton.")
    if p.export["format"] == MP4:
        auftrag.melden("log", "MP4/AVC1 oder HVC1 hat keinen Alpha-Kanal. Hintergrund: " + p.export["hintergrund"])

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
            args += ["-map", "[ton]"]
        if p.export["format"] == MP4:
            video_tag = "hvc1" if video_encoder in ("libx265", "h265_nvenc") else "avc1"
            ffmpeg_vcodec = "hevc_nvenc" if video_encoder == "h265_nvenc" else video_encoder
            args += ["-c:v", ffmpeg_vcodec, "-tag:v", video_tag, "-pix_fmt", "yuv420p"]
            if nvenc:
                # P1 deaktiviert aufwendige Lookahead-/B-Frame-Entscheidungen und ist
                # für schnelle Vorschau- und Studioexporte deutlich schneller als P4.
                args += ["-preset", "p1", "-tune", "hq", "-rc:v", "vbr", "-cq:v", str(p.export["crf"]),
                         "-b:v", "0", "-rc-lookahead", "0", "-bf", "0", "-spatial_aq", "0"]
                if p.export.get("gpu_device", "").strip(): args += ["-gpu", p.export["gpu_device"].strip()]
            else:
                args += ["-preset", p.export["preset"], "-crf", str(p.export["crf"])]
            args += ["-movflags", "+faststart"]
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
        frame_zahl = treffer = kopien = klingen = helden = 0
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
                if kolor:
                    kolor_original = frame.copy()
                    try:
                        kolor.anwenden(frame, frame_zahl / float(info.fps))
                    except (cv2.error, ValueError, FloatingPointError) as e:
                        # Ein einzelner problematischer Bewegungs-/Maskenframe
                        # darf den gesamten Export nicht zerstören. Der aktuelle
                        # Frame bleibt im Originalzustand; weitere Effekte und
                        # die restliche Videodatei werden weiterhin verarbeitet.
                        frame[:, :, :] = kolor_original
                        auftrag.melden("log", f"Kolorierung in Frame {frame_zahl} übersprungen: {e}")
                # Unveränderte Vorlage für die Stabverfolgung.
                roh = frame.copy() if saber else None
                if p.aktiv("chroma"):
                    chroma_key(frame, p.effekte["chroma"]["werte"], cv2, np)
                if greenscreen_bg is not None:
                    if not p.aktiv("chroma"):
                        chroma_key(frame, {"farbe": "Grün", "toleranz": 22, "weich": 2}, cv2, np)
                    gh, gw = greenscreen_bg.shape[:2]
                    faktor = max(info.breite / max(1, gw), info.hoehe / max(1, gh))
                    bg = cv2.resize(greenscreen_bg, (max(info.breite, round(gw * faktor)),
                                                      max(info.hoehe, round(gh * faktor))), interpolation=cv2.INTER_LINEAR)
                    bg = bg[:info.hoehe, :info.breite]
                    alpha = frame[:, :, 3:4].astype(np.float32) / 255.0
                    frame[:, :, :3] = np.clip(frame[:, :, :3].astype(np.float32) * alpha +
                                              bg[:, :, :3].astype(np.float32) * (1 - alpha), 0, 255).astype(np.uint8)
                    frame[:, :, 3] = 255
                if adapter:
                    # Bei Bedarf dürfen externe Adapter niemals dasselbe Array verändern und lesen.
                    if vorlage is frame:
                        vorlage = frame.copy()
                    treffer += adapter.anwenden(frame, vorlage, frame_zahl / float(info.fps))
                if held:
                    helden += held.anwenden(frame, frame_zahl / float(info.fps))
                if doppel:
                    kopien += doppel.anwenden(frame)
                if hyper:
                    hyper.anwenden(frame, frame_zahl / float(info.fps))
                if saber:
                    klingen += saber.anwenden(frame, roh, frame_zahl / float(info.fps))
                zeit = frame_zahl / float(info.fps)
                for effekt in scifi:
                    effekt.anwenden(frame, zeit)
                for effekt in anime:
                    effekt.anwenden(frame, zeit)
                if tracker:
                    tracker.anwenden(frame)
                auftrag.pruefen()
                # Livebild während des Renderns: verkleinert und gedrosselt,
                # damit die GUI aktuell bleibt und der Export nicht ausgebremst wird.
                if frame_zahl % 5 == 0:
                    ph, pw = frame.shape[:2]
                    faktor = min(445 / pw, 285 / ph, 1.0)
                    if faktor < 1.0:
                        live = cv2.resize(frame[:, :, :3],
                                          (max(1, round(pw*faktor)), max(1, round(ph*faktor))),
                                          interpolation=cv2.INTER_AREA)
                    else:
                        live = frame[:, :, :3]
                    ok, png = cv2.imencode('.png', live)
                    if ok:
                        auftrag.melden("render_vorschau", png.tobytes())
                schreiben(encoder.stdin, puffer)
                frame_zahl += 1
            try:
                encoder.stdin.close()
            except OSError:
                pass  # Encoder bereits beendet; sein Exit-Code wird unten geprüft.
            code = dekoder.wait()
            dec_leser.join()
            auftrag.pruefen()
            if code or frame_zahl == 0:
                raise EffektizerFehler("Video konnte nicht vollständig gelesen werden.\n" +
                                       ("\n".join(dec_log) or "Keine Videobilder erhalten."))
            if doppel:
                auftrag.melden("log", f"Doppelgänger in {kopien} von {frame_zahl} Bildern eingesetzt.")
            if held:
                auftrag.melden("log", f"Superhelden-Effekt in {helden} von {frame_zahl} Bildern angewendet.")
                if not helden:
                    auftrag.melden("log", "Keine Person gefunden oder Beginn liegt hinter dem Videoende.")
            if saber:
                auftrag.melden("log", f"Lichtschwert in {klingen} von {frame_zahl} Bildern gezeichnet.")
            if adapter:
                auftrag.melden("log", f"KI-Personenersetzung in {treffer} von {frame_zahl} Bildern angewendet.")
                if not treffer:
                    auftrag.melden("log", "Kein passendes Gesicht bzw. kein stabiler Motion-Track; Video sonst normal verarbeitet.")
        code = encoder.wait()
        for thread in leser:
            thread.join()
        auftrag.pruefen()
        if code:
            auftrag.encoder_abbruch = True
            raise EffektizerFehler("FFmpeg konnte nicht exportieren.\n" + ("\n".join(enc_log) or f"Exit-Code {code}"))
        if tmp.stat().st_size == 0:
            raise EffektizerFehler("Der Encoder hat keine Ausgabedaten geschrieben.")
        ergebnis = ffprobe_video(auftrag, ffprobe, tmp)
        if p.export["format"] == MP4:
            h265 = video_encoder in ("libx265", "h265_nvenc")
            erwarteter_codec = "hevc" if h265 else "h264"
            erwarteter_tag = "hvc1" if h265 else "avc1"
            if ergebnis.codec != erwarteter_codec:
                raise EffektizerFehler(f"Die Exportprüfung hat keine {erwarteter_codec.upper()}-Videospur gefunden.")
            if ergebnis.tag and ergebnis.tag.lower() != erwarteter_tag:
                raise EffektizerFehler(f"Die Exportprüfung erwartet den MP4-Tag {erwarteter_tag}, gefunden wurde {ergebnis.tag}.")
        if p.export["format"] == MKV and (ergebnis.codec != "ffv1" or ergebnis.pix_fmt != "bgra"):
            raise EffektizerFehler("Die Exportprüfung hat keine FFV1-Spur mit BGRA gefunden.")
        if audio and ergebnis.audio_index is None:
            raise EffektizerFehler("Die ausgewählte Audiospur fehlt im Export.")
        auftrag.einsetzen(tmp, ziel)
        auftrag.melden("fortschritt", 100)
        return ziel
    except BrokenPipeError:
        auftrag.pruefen()
        auftrag.encoder_abbruch = True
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
                    try:
                        prozess.stdin.close()
                    except OSError:
                        pass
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
        root.geometry("1380x900")
        root.minsize(1120, 760)
        root.protocol("WM_DELETE_WINDOW", self.schliessen)
        self.oberflaeche()
        self.konfig_laden()
        self.anzeigen()
        root.after(80, self.ereignisse_lesen)
        self.protokoll("Bereit. Video importieren oder ein gespeichertes Projekt öffnen.")

    def oberflaeche(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.root.configure(background=UI_BG)
        self.root.option_add("*Menu.background", UI_PANEL)
        self.root.option_add("*Menu.foreground", UI_FG)
        self.root.option_add("*Menu.activeBackground", AKZENT)
        self.root.option_add("*Menu.activeForeground", UI_FG)
        style.configure("TFrame", background=UI_BG)
        style.configure("TLabel", background=UI_BG, foreground=UI_FG)
        style.configure("TLabelframe", background=UI_BG, foreground=UI_FG, bordercolor=UI_BORDER)
        style.configure("TLabelframe.Label", background=UI_BG, foreground=UI_FG)
        style.configure("TButton", background=UI_INPUT, foreground=UI_FG, bordercolor=UI_BORDER,
                        focuscolor=AKZENT, padding=(9, 5))
        style.map("TButton", background=[("active", AKZENT), ("pressed", "#05534F")],
                  foreground=[("disabled", "#666666"), ("active", "#FFFFFF")])
        style.configure("TEntry", fieldbackground=UI_INPUT, background=UI_INPUT,
                        foreground=UI_FG, insertcolor=UI_FG, bordercolor=UI_BORDER)
        style.configure("TCombobox", fieldbackground=UI_INPUT, background=UI_INPUT,
                        foreground=UI_FG, arrowcolor=UI_FG, bordercolor=UI_BORDER)
        style.map("TCombobox", fieldbackground=[("readonly", UI_INPUT)],
                  foreground=[("readonly", UI_FG)], background=[("active", AKZENT)])
        style.configure("TCheckbutton", background=UI_BG, foreground=UI_FG)
        style.configure("TRadiobutton", background=UI_BG, foreground=UI_FG)
        style.configure("TSeparator", background=UI_BORDER)
        style.configure("TProgressbar", troughcolor=UI_INPUT, background=AKZENT,
                        bordercolor=UI_BORDER, lightcolor=AKZENT, darkcolor=AKZENT)
        style.configure("TScrollbar", background=UI_INPUT, troughcolor=UI_BG,
                        bordercolor=UI_BORDER, arrowcolor=UI_FG)
        style.configure("Treeview", background=UI_INPUT, fieldbackground=UI_INPUT,
                        foreground=UI_FG, bordercolor=UI_BORDER, rowheight=24)
        style.configure("Treeview.Heading", background=UI_PANEL, foreground=UI_FG,
                        bordercolor=UI_BORDER)
        style.map("Treeview", background=[("selected", AKZENT)], foreground=[("selected", "#FFFFFF")])
        style.configure("AppTitle.TLabel", font=("TkDefaultFont", 16, "bold"), foreground=UI_FG)
        style.configure("Accent.TLabel", foreground=AKZENT, font=("TkDefaultFont", 10, "bold"))
        style.configure("StudioTab.TLabel", background=UI_BG, foreground=UI_MUTED,
                        font=("TkDefaultFont", 9, "bold"), padding=(13, 5))
        style.configure("StudioActive.TLabel", background=UI_BG, foreground="#BCAFFF",
                        font=("TkDefaultFont", 9, "bold"), padding=(13, 5))
        style.configure("Section.TLabelframe.Label", font=("TkDefaultFont", 10, "bold"))
        self.menue()

        rahmen = ttk.Frame(self.root, padding=(18, 12, 18, 12))
        rahmen.pack(fill="both", expand=True)
        kopf = ttk.Frame(rahmen)
        kopf.pack(fill="x", pady=(0, 8))
        marke = ttk.Frame(kopf)
        marke.pack(side="left")
        ttk.Label(marke, text="●", foreground="#FF6B72", background=UI_BG).pack(side="left", padx=(0, 8))
        ttk.Label(marke, text=TITEL, style="AppTitle.TLabel").pack(side="left")
        ttk.Label(marke, text="  /  coded by don24crk", style="Accent.TLabel").pack(side="left", padx=8)
        studio_tabs = ttk.Frame(kopf)
        studio_tabs.pack(side="right")
        for titel, aktiv in (("STORYBOARD", False), ("STILLS & MASHUPS", True),
                             ("EFFECT CONTROLS", False), ("AUDIO", False), ("EXPORT", False)):
            ttk.Label(studio_tabs, text=titel,
                      style="StudioActive.TLabel" if aktiv else "StudioTab.TLabel").pack(side="left")
        self.projekttitel = ttk.Label(kopf)
        self.projekttitel.pack(side="left", padx=(18, 0))

        flaeche = ttk.Frame(rahmen)
        flaeche.pack(fill="both", expand=True)
        flaeche.columnconfigure(0, weight=5, minsize=420)
        flaeche.columnconfigure(1, weight=6, minsize=560)
        flaeche.rowconfigure(0, weight=1)
        video = ttk.LabelFrame(flaeche, text="PROGRAM MONITOR · Vorschau",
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
        ttk.Button(vknopf, text="Bild importieren …", command=self.bilder_import).pack(side="left", padx=(6, 0))
        self.vinfo = ttk.Label(video, text="Datei öffnen, um Videoinformationen zu sehen.", wraplength=440)
        self.vinfo.pack(fill="x", pady=(0, 8))
        vorschaufeld = tk.Frame(video, background=UI_PANEL, height=285)
        vorschaufeld.pack(fill="both", expand=True)
        vorschaufeld.pack_propagate(False)
        self.vorschau_bild = tk.Label(vorschaufeld, text="Keine Vorschau", background=UI_PANEL,
                                     foreground=UI_FG, borderwidth=0)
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
        ttk.Label(video, text="Während des Exports erscheint hier die Echtzeit-Render-Vorschau.").pack(anchor="w", pady=(5, 0))
        self.monitor_transport = ttk.Frame(video)
        self.monitor_transport.pack(fill="x", pady=(6, 2))
        self.monitor_balken = ttk.Progressbar(video, maximum=100, mode="determinate")
        self.monitor_balken.pack(fill="x", pady=(2, 0))

        refbox = ttk.LabelFrame(rechts, text="STORYBOARD & STILLS BIN · Referenz-Assets",
                                style="Section.TLabelframe", padding=10)
        refbox.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        refzeile = ttk.Frame(refbox)
        refzeile.pack(fill="x")
        self.refliste = tk.Listbox(refzeile, height=3, exportselection=False,
                                   activestyle="none", background=UI_INPUT, foreground=UI_FG,
                                   selectbackground=AKZENT, selectforeground="#FFFFFF",
                                   highlightbackground=UI_BORDER, highlightcolor=AKZENT)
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
        ttk.Label(refbox, text="24-Bit RGB / 32-Bit RGBA · Referenzbasis 120 DPI · Alpha bleibt erhalten.").pack(
            anchor="w", pady=(4, 0))

        effbox = ttk.LabelFrame(rechts, text="EFFECT CONTROLS · Verarbeitungsreihenfolge",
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

        timeline = tk.Frame(rahmen, background=UI_PANEL, height=198,
                           highlightthickness=1, highlightbackground=UI_BORDER)
        timeline.pack(fill="x", pady=(10, 0))
        timeline.pack_propagate(False)
        tlkopf = tk.Frame(timeline, background=UI_PANEL)
        tlkopf.pack(fill="x", padx=10, pady=(6, 2))
        tk.Label(tlkopf, text="TIMELINE · VIDEO / TRANSITIONS / AUDIO/MUSIC / TITLE OVERLAY",
                 background=UI_PANEL, foreground=UI_FG,
                 font=("TkDefaultFont", 9, "bold")).pack(side="left")
        ttk.Button(tlkopf, text="Clips bearbeiten …",
                   command=self.timeline_dialog).pack(side="right", padx=(4, 0))
        ttk.Button(tlkopf, text="Abbrechen",
                   command=self.abbrechen).pack(side="right", padx=(4, 0))
        ttk.Button(tlkopf, text="Timeline exportieren …",
                   command=self.timeline_export_dialog).pack(side="right", padx=(4, 0))
        ttk.Button(tlkopf, text="Ripple-Löschen",
                   command=self.timeline_ripple_delete).pack(side="right", padx=(2, 0))
        ttk.Button(tlkopf, text="Trim Out",
                   command=self.timeline_trim_out_playhead).pack(side="right", padx=(2, 0))
        ttk.Button(tlkopf, text="Trim In",
                   command=self.timeline_trim_in_playhead).pack(side="right", padx=(2, 0))
        self.btn_view_switch = ttk.Button(tlkopf, text="Ansicht: Timeline ⇄ Storyboard",
                                          command=self.timeline_toggle_view)
        self.btn_view_switch.pack(side="right", padx=(6, 0))
        ttk.Button(tlkopf, text="Wiederholen",
                   command=self.timeline_redo).pack(side="right", padx=(2, 0))
        ttk.Button(tlkopf, text="Rückgängig",
                   command=self.timeline_undo).pack(side="right", padx=(2, 0))
        ttk.Button(tlkopf, text="Entf",
                   command=self.timeline_ripple_delete).pack(side="right", padx=(2, 0))
        ttk.Button(tlkopf, text="Teilen (S)",
                   command=self.timeline_split_at_playhead).pack(side="right", padx=(2, 0))
        ttk.Button(tlkopf, text="Auswählen",
                   command=self.timeline_select_tool).pack(side="right", padx=(2, 0))
        tlzeile = tk.Frame(timeline, background=UI_PANEL)
        tlzeile.pack(fill="both", expand=True, padx=10, pady=(0, 4))
        tlcanvas = tk.Canvas(tlzeile, height=142, background=UI_INPUT,
                             highlightthickness=0, xscrollincrement=24)
        tlscroll = ttk.Scrollbar(tlzeile, orient="horizontal", command=tlcanvas.xview)
        tlcanvas.configure(xscrollcommand=tlscroll.set)
        tlcanvas.pack(side="top", fill="both", expand=True)
        tlscroll.pack(side="bottom", fill="x")
        self.timeline_canvas = tlcanvas
        self.playhead_sec = 0.0
        self.selected_clip_idx: int | None = None
        tlcanvas.bind("<Button-1>", self._timeline_playhead_klick)
        tlcanvas.bind("<B1-Motion>", self._timeline_playhead_drag)
        tlcanvas.bind("<Double-Button-1>", lambda _e: self.timeline_dialog())
        self._build_v4_controls(timeline, tlcanvas)
        self.timeline_zeichnen(tlcanvas)
        ttk.Separator(rahmen).pack(fill="x", pady=(10, 8))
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
        werkzeug.add_command(label="Farbvorgaben fürs Kolorieren …", command=self.farbvorgaben_dialog)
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
                text = "Gesicht" if werte["modus"] == GESICHT else f"Fest · {werte['groesse']} %"
            elif k == "doppel":
                text = (f"{werte['modus'].split(' (')[0]} · {werte['versatz']:g} % · "
                        f"{werte['verzug']:g} s").replace(".", ",")
            elif k == "hyper":
                text = f"Stärke {werte['staerke']:g} · ab {werte['start']:g} s".replace(".", ",")
            elif k in ("speed", "flug"):
                text = f"ab {werte['start']:g} s · {werte['dauer']:g} s · {werte['richtung']}".replace(".", ",")
            elif k == "farbe":
                text = f"{werte['qualitaet']} · alle {werte['intervall']}"
            elif k == "saber":
                text = f"{werte['farbe']} · " + ("Fest" if werte["modus"] == S_FEST else "Verfolgung")
            else:
                text = " / ".join(str(werte[f.schluessel]).replace(".", ",") for f in e.felder) or "—"
            self.effektliste.item(k, values=("An" if eintrag["aktiv"] else "Aus", text))
        exp = self.projekt.export
        ziel = "MP4 · H.264/H.265 · ohne Alpha" if exp["format"] == MP4 else "MKV · FFV1 · mit Alpha"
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
        self.projekt.farbpunkte = []  # Vorgaben gehören zum alten Video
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

    def farbvorgaben_dialog(self):
        """Rahmen um ein Objekt ziehen und ihm eine feste Farbe geben."""
        if not self.darf_aendern():
            return
        projekt = self.projekt
        if projekt.video is None:
            self.fehler("Bitte zuerst ein Video importieren.")
            return
        fenster = tk.Toplevel(self.root)
        fenster.title("Farbvorgaben")
        fenster.transient(self.root)
        fenster.configure(background=UI_BG)
        leiste = ttk.Frame(fenster, padding=8)
        leiste.pack(fill="x")
        zeit = tk.StringVar(fenster, f"{projekt.vorschauzeit:g}")
        farbe = tk.StringVar(fenster, "Grau")
        ttk.Label(leiste, text="Zeit (s):").pack(side="left")
        ttk.Entry(leiste, textvariable=zeit, width=8).pack(side="left", padx=4)
        laden_knopf = ttk.Button(leiste, text="Bild laden")
        laden_knopf.pack(side="left")
        ttk.Label(leiste, text="Farbe:").pack(side="left", padx=(16, 4))
        ttk.Combobox(leiste, textvariable=farbe, values=list(VORGABE_FARBEN),
                     state="readonly", width=8).pack(side="left")
        ttk.Label(fenster, padding=(8, 0), text="Mit gedrückter Maustaste einen engen Rahmen um das Objekt "
                  "ziehen. Am besten im ersten Bild, in dem es in der Szene ganz sichtbar ist.").pack(anchor="w")
        flaeche = tk.Canvas(fenster, width=854, height=480, background=UI_PANEL, highlightthickness=0)
        flaeche.pack(padx=8, pady=8)
        liste = tk.Listbox(fenster, height=5, background=UI_INPUT, foreground=UI_FG,
                           selectbackground=AKZENT, selectforeground="#FFFFFF",
                           highlightbackground=UI_BORDER, highlightcolor=AKZENT)
        liste.pack(fill="x", padx=8)
        stand = {"foto": None, "zeit": 0.0, "start": None}

        def zeichnen():
            liste.delete(0, "end")
            flaeche.delete("rahmen")
            for q in projekt.farbpunkte:
                liste.insert("end", f"ab {q['t']:.2f} s · {q['farbe']}")
                if stand["foto"] and abs(q["t"] - stand["zeit"]) < .01:
                    bw, bh = stand["foto"].width(), stand["foto"].height()
                    x0, y0, x1, y1 = q["rahmen"]
                    flaeche.create_rectangle(x0*bw, y0*bh, x1*bw, y1*bh, outline="#00ff66",
                                             width=2, tags="rahmen")
                    flaeche.create_text(x0*bw + 4, y0*bh + 10, text=q["farbe"], anchor="w",
                                        fill="#00ff66", tags="rahmen")

        def laden():
            if not self.darf_aendern():
                return
            try:
                t = float(zeit.get().strip().replace(",", "."))
                if not 0 <= t < 10**7:
                    raise ValueError
                ff, probe = self.ff_tools()
            except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
                self.fehler(str(e) or "Bitte eine gültige Zeit eingeben.")
                return
            pfad = projekt.video

            def suchen(a):
                info = ffprobe_video(a, probe, pfad)
                return vorschau(a, ff, pfad, info, t, (854, 480))

            def fertig(png):
                if not fenster.winfo_exists():
                    return
                stand["foto"] = tk.PhotoImage(master=fenster, data=base64.b64encode(png))
                stand["zeit"] = t
                flaeche.delete("all")
                flaeche.configure(width=stand["foto"].width(), height=stand["foto"].height())
                flaeche.create_image(0, 0, image=stand["foto"], anchor="nw")
                zeichnen()

            self.auftrag_start("Lade Bild …", suchen, fertig)

        def druecken(e):
            stand["start"] = (e.x, e.y) if stand["foto"] else None

        def ziehen(e):
            if stand["start"]:
                flaeche.delete("neu")
                flaeche.create_rectangle(*stand["start"], e.x, e.y, outline="#ffff00", width=2, tags="neu")

        def loslassen(e):
            if not stand["start"] or not self.darf_aendern():
                return
            (ax, ay), stand["start"] = stand["start"], None
            flaeche.delete("neu")
            bw, bh = stand["foto"].width(), stand["foto"].height()
            x0, x1 = sorted((min(max(ax, 0), bw), min(max(e.x, 0), bw)))
            y0, y1 = sorted((min(max(ay, 0), bh), min(max(e.y, 0), bh)))
            if x1 - x0 < 8 or y1 - y0 < 8:
                return
            projekt.farbpunkte.append({"t": stand["zeit"], "farbe": farbe.get(),
                                       "rahmen": [x0/bw, y0/bh, x1/bw, y1/bh]})
            # Vorgaben wirken nur zusammen mit dem Kolorieren.
            projekt.effekte["farbe"]["aktiv"] = True
            self.anzeigen()
            self.markieren()
            zeichnen()

        def entfernen():
            auswahl = liste.curselection()
            if auswahl and self.darf_aendern():
                del projekt.farbpunkte[auswahl[0]]
                self.markieren()
                zeichnen()

        laden_knopf.configure(command=laden)
        flaeche.bind("<ButtonPress-1>", druecken)
        flaeche.bind("<B1-Motion>", ziehen)
        flaeche.bind("<ButtonRelease-1>", loslassen)
        ttk.Button(fenster, text="Ausgewählte Vorgabe entfernen", command=entfernen).pack(pady=8)
        zeichnen()
        laden()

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
            fenster.configure(background=UI_BG)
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
        fenster.configure(background=UI_BG)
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
            ttk.Label(box, text="MP4/H.264 oder H.265 speichert normalerweise kein Alpha. Transparente Stellen "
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
            encoder = tk.StringVar(fenster, d.get("encoder", "auto"))
            gpu = tk.BooleanVar(fenster, d.get("gpu", True))
            gpu_device = tk.StringVar(fenster, d.get("gpu_device", ""))
            self.formularfeld(form, 0, "Exportformat", fmt, (MP4, MKV))
            crf_box = self.formularfeld(form, 1, "H.264/H.265-Qualität / CRF (0–51)", crf)
            pre_box = self.formularfeld(form, 2, "H.264/H.265-Preset", preset,
                                        ("ultrafast", "veryfast", "fast", "medium", "slow", "veryslow"))
            bg_box = self.formularfeld(form, 3, "MP4-Hintergrund (#RRGGBB)", bg)
            enc_box = self.formularfeld(form, 4, "Videoencoder", encoder, GPU_ENCODER_CHOICES)
            gpu_box = self.formularfeld(form, 5, "GPU-Gerät (optional)", gpu_device)

            def farbe():
                start = bg.get() if re.fullmatch(r"#[0-9a-fA-F]{6}", bg.get()) else "#000000"
                _, wahl = colorchooser.askcolor(start, title="MP4-Hintergrund", parent=fenster)
                if wahl:
                    bg.set(wahl)
            waehlen = ttk.Button(form, text="Wählen …", command=farbe)
            waehlen.grid(row=3, column=2, padx=(5, 0))
            ttk.Checkbutton(box, text="Erste Audiospur übernehmen (AAC in MP4 / PCM in MKV)", variable=audio).pack(anchor="w", pady=(8, 0))
            ttk.Checkbutton(box, text="NVENC/GPU bevorzugen, automatisch auf CPU zurückfallen", variable=gpu).pack(anchor="w", pady=(4, 0))

            def sperren(*_):
                mp4 = fmt.get() == MP4
                for w in (crf_box, bg_box, waehlen, enc_box, gpu_box):
                    w.configure(state="normal" if mp4 else "disabled")
                pre_box.configure(state="readonly" if mp4 else "disabled")

            fmt.trace_add("write", sperren)
            sperren()

            def speichern():
                if fmt.get() == MKV:
                    crf.set(d["crf"])
                    preset.set(d["preset"]); bg.set(d["hintergrund"]); encoder.set(d.get("encoder", "auto")); gpu_device.set(d.get("gpu_device", ""))
                stand = export_pruefen({"format": fmt.get(), "audio": audio.get(), "crf": crf.get(),
                                        "preset": preset.get(), "hintergrund": bg.get().strip(), "encoder": encoder.get(), "gpu": gpu.get(), "gpu_device": gpu_device.get().strip()})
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
                           dict(p.export), p.vorschauzeit,
                           [dict(q) for q in p.farbpunkte])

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
        fenster.configure(background=UI_BG)
        fenster.title(f"Protokoll — {TITEL}")
        fenster.geometry("825x400")
        box = ttk.Frame(fenster, padding=12)
        box.pack(fill="both", expand=True)
        felder = ttk.Frame(box)
        felder.pack(fill="both", expand=True)
        self.logfeld = feld = tk.Text(felder, wrap="word", font="TkFixedFont", padx=8, pady=8,
                                      background=UI_INPUT, foreground=UI_FG,
                                      insertbackground=UI_FG, selectbackground=AKZENT,
                                      selectforeground="#FFFFFF", highlightbackground=UI_BORDER)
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
                if not isinstance(exc, EffektizerFehler) and not a.gestoppt.is_set():
                    q.put(("log", traceback.format_exc()))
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
            if art == "v4_play_frame":
                p_sec, p_png, p_info = wert
                if self.is_playing:
                    self.info = p_info
                    try:
                        self.foto = tk.PhotoImage(master=self.root, data=base64.b64encode(p_png))
                        self.vorschau_bild.configure(image=self.foto, text="")
                        self.status.set(f"Wiedergabe · {p_sec:.2f} s")
                    except tk.TclError:
                        pass
                continue
            elif art == "v4_play_end":
                self.vorschau_pause()
                self.status.set("Wiedergabe am Ende")
                continue
            elif art == "v4_play_done":
                self._play_busy = False
                continue
            if art == "log":
                self.protokoll(wert)
            elif art == "info":
                self.info = wert
                self.anzeigen()
            elif art == "render_vorschau":
                try:
                    self.foto = tk.PhotoImage(master=self.root, data=base64.b64encode(wert))
                    self.vorschau_bild.configure(image=self.foto, text="")
                    self.status.set("Export läuft · Live-Render-Vorschau")
                except tk.TclError:
                    pass
            elif art == "fortschritt":
                if str(self.balken["mode"]) != "determinate":
                    self.balken.stop()
                    self.balken.configure(mode="determinate")
                self.balken.configure(value=wert)
                if hasattr(self, "monitor_balken"):
                    self.monitor_balken.configure(value=wert)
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
        was_playing = getattr(self, "is_playing", False)
        if was_playing:
            self.vorschau_pause()
        if self.auftrag and self.auftrag.abbrechen():
            self.abbruchknopf.configure(state="disabled")
            self.status.set("Breche ab …")
        elif was_playing:
            self.status.set("Wiedergabe abgebrochen")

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




class _V4TimelineEnhancements:
    """Ergänzt Mehrspur-Auswahl, Play/Pause/Stop-Vorschau, Fortschritt/Abbrechen,
    Start-/Endpunkt-Bereich sowie Start-/End-Keyframe-Marker in der Timeline."""

    def _init_v4_state(self):
        self.range_start_sec: float | None = None
        self.range_end_sec: float | None = None
        self.selected_track_idx: int = 0
        self.is_playing: bool = False
        self._play_after_id = None
        self._play_busy: bool = False
        self._play_last_tick: float | None = None
        self._undo_stack: list = []
        self._redo_stack: list = []
        self.timeline_view_mode: str = "timeline"
        self.timeline_tool: str = "select"

    def _build_v4_controls(self, timeline_frame: tk.Frame, canvas: tk.Canvas):
        self._init_v4_state()
        bar = tk.Frame(timeline_frame, background=UI_PANEL)
        bar.pack(fill="x", padx=10, pady=(2, 4))

        # Transport-Buttons verknüpft mit Vorschau unter PROGRAMM MONITOR
        t_parent = getattr(self, "monitor_transport", bar)
        self.btn_play = ttk.Button(t_parent, text="▶ Play", command=self.vorschau_play)
        self.btn_play.pack(side="left", padx=(0, 3))
        self.btn_pause = ttk.Button(t_parent, text="⏸ Pause", command=self.vorschau_pause, state="disabled")
        self.btn_pause.pack(side="left", padx=(0, 3))
        self.btn_stop = ttk.Button(t_parent, text="⏹ Stop", command=self.vorschau_stop)
        self.btn_stop.pack(side="left", padx=(0, 10))
        self.lbl_monitor_sync = ttk.Label(t_parent, text="Vorschau-Kopplung: aktiv", foreground=UI_MUTED)
        self.lbl_monitor_sync.pack(side="right")

        # Startpunkt / Endpunkt (In / Out)
        ttk.Button(bar, text="Startpunkt [I]", command=self.timeline_set_startpunkt).pack(side="left", padx=(0, 3))
        ttk.Button(bar, text="Endpunkt [O]", command=self.timeline_set_endpunkt).pack(side="left", padx=(0, 3))
        ttk.Button(bar, text="Bereich aus", command=self.timeline_clear_bereich).pack(side="left", padx=(0, 10))

        # Start-Keyframe / End-Keyframe
        ttk.Button(bar, text="Start-KF", command=self.timeline_set_start_keyframe).pack(side="left", padx=(0, 3))
        ttk.Button(bar, text="End-KF", command=self.timeline_set_end_keyframe).pack(side="left", padx=(0, 10))

        # Mehrspur-Audio Schnellzugriff
        ttk.Button(bar, text="+ Audiospur", command=self.timeline_add_audio_track).pack(side="left", padx=(0, 3))
        ttk.Button(bar, text="+ Bildspur", command=self.timeline_add_image_track).pack(side="left", padx=(0, 3))
        ttk.Button(bar, text="Bildspuren …", command=self.timeline_image_tracks_dialog).pack(side="left", padx=(0, 10))

        self.lbl_bereich = ttk.Label(bar, text="In: –  Out: –", foreground=UI_MUTED)
        self.lbl_bereich.pack(side="right")

        # Canvas vergrößern für 5. Spur (Keyframes)
        canvas.configure(height=172)
        self.root.bind("<space>", self._v4_space_toggle)

    def _v4_space_toggle(self, event):
        if isinstance(self.root.focus_get(), (tk.Entry, ttk.Entry, tk.Text)):
            return
        if self.is_playing:
            self.vorschau_pause()
        else:
            self.vorschau_play()
        return "break"

    def _timeline_duration_hint(self) -> float:
        if self.info and self.info.dauer:
            return float(self.info.dauer)
        spans = self._timeline_clip_spans()
        if spans:
            return max(t1 for _, _, _, t1, _ in spans)
        return 35.0

    def _sync_playhead_to_preview(self, sec: float, render_frame: bool = True):
        sec = max(0.0, float(sec))
        self.playhead_sec = sec
        self.projekt.vorschauzeit = sec
        self.zeit.set(zahl(sec).replace(".", ","))
        dauer = max(0.001, self._timeline_duration_hint())
        pct = min(100.0, 100.0 * sec / dauer)
        if hasattr(self, "monitor_balken"):
            self.monitor_balken.configure(value=pct)
        if self.auftrag is None and str(self.balken["mode"]) == "determinate":
            self.balken.configure(value=pct)
        self.timeline_zeichnen()
        if render_frame and self.projekt.video and self.projekt.video.is_file() and not self._play_busy:
            self._render_playback_frame(sec)

    def _render_playback_frame(self, sec: float):
        if self.auftrag is not None:
            return
        try:
            ff, probe = self.ff_tools()
        except Exception:
            return
        pfad = self.projekt.video
        if pfad is None:
            return
        self._play_busy = True
        q = self.ereignisse
        a = Auftrag(lambda art, wert: q.put((art, wert)))

        def worker():
            try:
                info = self.info or ffprobe_video(a, probe, pfad)
                if info.dauer is not None and sec >= info.dauer:
                    q.put(("v4_play_end", None))
                    return
                png = vorschau(a, ff, pfad, info, sec)
                q.put(("v4_play_frame", (sec, png, info)))
            except Abgebrochen:
                pass
            except Exception:
                pass
            finally:
                a.aufraeumen()
                q.put(("v4_play_done", None))

        import threading
        threading.Thread(target=worker, daemon=True).start()

    def vorschau_play(self):
        if self.auftrag is not None:
            return
        if not self.projekt.video or not self.projekt.video.is_file():
            if not self.timeline:
                self.fehler("Bitte zuerst ein Video importieren.")
                return
        if self.range_start_sec is not None and self.playhead_sec < self.range_start_sec:
            self.playhead_sec = self.range_start_sec
        self.is_playing = True
        self._play_last_tick = None
        self.btn_play.configure(state="disabled")
        self.btn_pause.configure(state="normal")
        self.status.set("Wiedergabe läuft …")
        self._schedule_play_tick()

    def vorschau_pause(self):
        self.is_playing = False
        if self._play_after_id is not None:
            try:
                self.root.after_cancel(self._play_after_id)
            except tk.TclError:
                pass
            self._play_after_id = None
        self.btn_play.configure(state="normal")
        self.btn_pause.configure(state="disabled")
        if self.auftrag is None:
            self.status.set(f"Pause · {self.playhead_sec:.2f} s")

    def vorschau_stop(self):
        self.vorschau_pause()
        ziel = self.range_start_sec if self.range_start_sec is not None else 0.0
        self._sync_playhead_to_preview(ziel, render_frame=True)
        if self.auftrag is None:
            self.status.set(f"Gestoppt · {ziel:.2f} s")

    def _schedule_play_tick(self):
        if not self.is_playing:
            return
        import time
        now = time.monotonic()
        if self._play_last_tick is None:
            self._play_last_tick = now
        dt = min(0.25, max(0.0, now - self._play_last_tick))
        self._play_last_tick = now
        tempo = float(self.projekt.wert("langsam", "faktor")) if self.projekt.aktiv("langsam") else 1.0
        next_sec = self.playhead_sec + dt * tempo
        grenze = self.range_end_sec if self.range_end_sec is not None else (
            float(self.info.dauer) if (self.info and self.info.dauer) else None
        )
        if grenze is not None and next_sec >= grenze:
            self._sync_playhead_to_preview(grenze, render_frame=True)
            self.vorschau_pause()
            self.status.set(f"Ende erreicht · {grenze:.2f} s")
            return
        self._sync_playhead_to_preview(next_sec, render_frame=True)
        self._play_after_id = self.root.after(120, self._schedule_play_tick)

    def timeline_set_startpunkt(self):
        self.range_start_sec = round(float(self.playhead_sec), 3)
        if self.range_end_sec is not None and self.range_end_sec <= self.range_start_sec:
            self.range_end_sec = None
        self._update_bereich_label()
        self.markieren()
        self.timeline_zeichnen()
        self.status.set(f"Startpunkt gesetzt: {self.range_start_sec:.2f} s")

    def timeline_set_endpunkt(self):
        val = round(float(self.playhead_sec), 3)
        if self.range_start_sec is not None and val <= self.range_start_sec:
            messagebox.showinfo(TITEL, "Endpunkt muss nach dem Startpunkt liegen.", parent=self.root)
            return
        self.range_end_sec = val
        self._update_bereich_label()
        self.markieren()
        self.timeline_zeichnen()
        self.status.set(f"Endpunkt gesetzt: {self.range_end_sec:.2f} s")

    def timeline_clear_bereich(self):
        self.range_start_sec = None
        self.range_end_sec = None
        self._update_bereich_label()
        self.markieren()
        self.timeline_zeichnen()
        self.status.set("Start-/Endpunkt entfernt")

    def _update_bereich_label(self):
        if hasattr(self, "lbl_bereich"):
            s = "–" if self.range_start_sec is None else f"{self.range_start_sec:.2f}s"
            e = "–" if self.range_end_sec is None else f"{self.range_end_sec:.2f}s"
            self.lbl_bereich.configure(text=f"In: {s}  Out: {e}")

    def _selected_effect_key_and_param(self) -> tuple[str, str]:
        k = self.gewaehlt() or "hell"
        felder = EFFEKTE[k].felder
        param = felder[0].schluessel if felder else "wert"
        return k, param

    def _upsert_keyframe(self, eff: str, param: str, t: float, val: float):
        pts = self.projekt.keyframes.setdefault(eff, {}).setdefault(param, [])
        for entry in pts:
            if abs(float(entry[0]) - t) < 1e-3:
                entry[1] = float(val)
                break
        else:
            pts.append([float(t), float(val)])
        pts.sort(key=lambda q: q[0])
        self.projekt.effekte[eff]["aktiv"] = True

    def timeline_set_start_keyframe(self):
        eff, param = self._selected_effect_key_and_param()
        t = self.range_start_sec if self.range_start_sec is not None else round(float(self.playhead_sec), 3)
        val = float(self.projekt.effekte[eff]["werte"].get(param, 0.0))
        self._upsert_keyframe(eff, param, t, val)
        self.markieren()
        self.anzeigen()
        self.timeline_zeichnen()
        self.status.set(f"Start-Keyframe ({eff}.{param}) bei {t:.2f} s")

    def timeline_set_end_keyframe(self):
        eff, param = self._selected_effect_key_and_param()
        t = self.range_end_sec if self.range_end_sec is not None else round(float(self.playhead_sec), 3)
        val = float(self.projekt.effekte[eff]["werte"].get(param, 0.0))
        self._upsert_keyframe(eff, param, t, val)
        self.markieren()
        self.anzeigen()
        self.timeline_zeichnen()
        self.status.set(f"End-Keyframe ({eff}.{param}) bei {t:.2f} s")

    def _push_undo_state(self):
        if not hasattr(self, "_undo_stack"):
            self._undo_stack = []
            self._redo_stack = []
        state = [
            TimelineClip(c.pfad, c.start, c.ende, c.transition, c.transition_dauer)
            for c in getattr(self, "timeline", [])
        ]
        self._undo_stack.append(state)
        if len(self._undo_stack) > 50:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def timeline_undo(self):
        if not getattr(self, "_undo_stack", None):
            self.status.set("Nichts rückgängig zu machen")
            return
        cur = [
            TimelineClip(c.pfad, c.start, c.ende, c.transition, c.transition_dauer)
            for c in self.timeline
        ]
        self._redo_stack.append(cur)
        self.timeline = self._undo_stack.pop()
        self.selected_clip_idx = (len(self.timeline) - 1) if self.timeline else None
        self.markieren()
        self.timeline_zeichnen()
        self.status.set("Schritt rückgängig gemacht")

    def timeline_redo(self):
        if not getattr(self, "_redo_stack", None):
            self.status.set("Nichts zu wiederholen")
            return
        cur = [
            TimelineClip(c.pfad, c.start, c.ende, c.transition, c.transition_dauer)
            for c in self.timeline
        ]
        self._undo_stack.append(cur)
        self.timeline = self._redo_stack.pop()
        self.selected_clip_idx = (len(self.timeline) - 1) if self.timeline else None
        self.markieren()
        self.timeline_zeichnen()
        self.status.set("Schritt wiederholt")

    def timeline_select_tool(self):
        self.timeline_tool = "select"
        self.status.set("Werkzeug: Auswählen aktiv (Clip anklicken)")

    def timeline_toggle_view(self):
        cur = getattr(self, "timeline_view_mode", "timeline")
        self.timeline_view_mode = "storyboard" if cur == "timeline" else "timeline"
        if hasattr(self, "btn_view_switch"):
            lbl = "Ansicht: Storyboard ⇄ Timeline" if self.timeline_view_mode == "storyboard" else "Ansicht: Timeline ⇄ Storyboard"
            self.btn_view_switch.configure(text=lbl)
        self.timeline_zeichnen()
        self.status.set(f"Ansicht gewechselt: {self.timeline_view_mode.capitalize()}")

    def _draw_storyboard_view(self, canvas):
        canvas.delete("all")
        clips = getattr(self, "timeline", [])
        card_w, card_h, gap = 168, 118, 14
        x0, y0 = 16, 18
        sel_idx = getattr(self, "selected_clip_idx", None)
        if not clips:
            canvas.create_text(
                24, 70, anchor="w", fill=UI_MUTED, font=("TkDefaultFont", 10),
                text="Storyboard ist leer – Clips über „Clips bearbeiten …“ hinzufügen.",
            )
            canvas.configure(scrollregion=(0, 0, 600, 172))
            return
        for idx, clip in enumerate(clips):
            cx = x0 + idx * (card_w + gap)
            is_sel = (idx == sel_idx)
            tag = f"clip_{idx}"
            canvas.create_rectangle(
                cx, y0, cx + card_w, y0 + card_h,
                fill="#2C3A52" if is_sel else "#222938",
                outline="#FFD166" if is_sel else "#2F6FED",
                width=2.5 if is_sel else 1.5,
                tags=(tag,),
            )
            canvas.create_rectangle(cx + 2, y0 + 2, cx + card_w - 2, y0 + 26,
                                    fill="#2F6FED", outline="", tags=(tag,))
            canvas.create_text(cx + 10, y0 + 14, anchor="w", fill="#FFFFFF",
                               font=("TkDefaultFont", 9, "bold"),
                               text=f"Szene {idx + 1}", tags=(tag,))
            canvas.create_text(cx + 10, y0 + 48, anchor="w", fill=UI_FG,
                               font=("TkDefaultFont", 8, "bold"),
                               text=clip.pfad.name[:22], tags=(tag,))
            dauer_txt = f"{clip.start:g}s – {'Ende' if clip.ende is None else f'{clip.ende:g}s'}"
            canvas.create_text(cx + 10, y0 + 72, anchor="w", fill=UI_MUTED,
                               font=("TkDefaultFont", 8),
                               text=f"Bereich: {dauer_txt}", tags=(tag,))
            tr_txt = f"Übergang: {clip.transition} ({clip.transition_dauer:g}s)" if clip.transition != "none" else "Harter Schnitt"
            canvas.create_text(cx + 10, y0 + 96, anchor="w", fill="#FFE7BA",
                               font=("TkDefaultFont", 8),
                               text=tr_txt, tags=(tag,))
        total_w = max(600, x0 + len(clips) * (card_w + gap) + 24)
        canvas.configure(scrollregion=(0, 0, total_w, 172))

    def timeline_add_audio_track(self):
        if not self.darf_aendern():
            return
        names = filedialog.askopenfilenames(
            parent=self.root,
            title="Audiospur zur Mehrspur-Timeline hinzufügen",
            filetypes=[("Audiodateien", "*.wav *.mp3 *.m4a *.aac *.flac *.ogg"), ("Alle Dateien", "*")],
        )
        for name in names:
            self.audio_tracks.append(AudioMixTrack(absolut(name), 1.0, float(self.playhead_sec), 0.0, 0.0))
        if names:
            self.markieren()
            self.timeline_zeichnen()
            self.status.set(f"{len(names)} Audiospur(en) hinzugefügt")

    def timeline_add_image_track(self):
        if not self.darf_aendern():
            return
        names = filedialog.askopenfilenames(
            parent=self.root,
            title="Bilder zur Bildspur der Timeline hinzufügen",
            filetypes=DATEITYPEN_BILD,
        )
        for name in names:
            self.image_tracks.append(
                ImageTrack(
                    pfad=absolut(name),
                    start=float(self.playhead_sec),
                    dauer=4.0,
                    deckkraft=1.0,
                    x_pct=50.0,
                    y_pct=50.0,
                    groesse_pct=35.0,
                    fade_in=0.0,
                    fade_out=0.0,
                )
            )
        if names:
            self.markieren()
            self.timeline_zeichnen()
            self.status.set(f"{len(names)} Bildspur-Clip(s) hinzugefügt")

    def timeline_image_tracks_dialog(self):
        if not self.darf_aendern():
            return
        win = tk.Toplevel(self.root)
        win.title("Bildspur verwalten")
        win.transient(self.root)
        win.configure(background=UI_BG)
        win.geometry("740x430")
        box = ttk.Frame(win, padding=12)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="Timeline · Bildspur-Clips (Overlayers / Stills)", style="Accent.TLabel").pack(anchor="w")
        lb = tk.Listbox(
            box, height=8, exportselection=False,
            background=UI_INPUT, foreground=UI_FG,
            selectbackground=AKZENT, selectforeground="#FFFFFF",
            highlightbackground=UI_BORDER, highlightcolor=AKZENT,
        )
        lb.pack(fill="both", expand=True, pady=(6, 8))

        form = ttk.Frame(box)
        form.pack(fill="x")
        v_start = tk.StringVar(value="0")
        v_dur = tk.StringVar(value="4")
        v_alpha = tk.StringVar(value="1.0")
        v_x = tk.StringVar(value="50")
        v_y = tk.StringVar(value="50")
        v_scale = tk.StringVar(value="35")
        v_fi = tk.StringVar(value="0")
        v_fo = tk.StringVar(value="0")

        felder = (
            ("Start (s)", v_start), ("Dauer (s)", v_dur), ("Deckkraft (0–1)", v_alpha), ("Größe (%)", v_scale),
            ("X (%)", v_x), ("Y (%)", v_y), ("Fade In (s)", v_fi), ("Fade Out (s)", v_fo),
        )
        for idx, (lbl, var) in enumerate(felder):
            r, c = divmod(idx, 4)
            ttk.Label(form, text=lbl).grid(row=r, column=c * 2, sticky="w", padx=(0, 4), pady=2)
            ttk.Entry(form, textvariable=var, width=9).grid(row=r, column=c * 2 + 1, sticky="w", padx=(0, 12), pady=2)

        def refresh():
            lb.delete(0, "end")
            for i, t in enumerate(self.image_tracks, 1):
                lb.insert(
                    "end",
                    f"{i:02d}  {t.pfad.name} · ab {t.start:g}s · {t.dauer:g}s · "
                    f"Alpha {t.deckkraft:g} · {t.groesse_pct:g}% @ ({t.x_pct:g}%, {t.y_pct:g}%)",
                )
            self.timeline_zeichnen()

        def on_select(_=None):
            sel = lb.curselection()
            if not sel:
                return
            t = self.image_tracks[sel[0]]
            v_start.set(str(t.start))
            v_dur.set(str(t.dauer))
            v_alpha.set(str(t.deckkraft))
            v_x.set(str(t.x_pct))
            v_y.set(str(t.y_pct))
            v_scale.set(str(t.groesse_pct))
            v_fi.set(str(t.fade_in))
            v_fo.set(str(t.fade_out))

        def add_imgs():
            names = filedialog.askopenfilenames(parent=win, title="Bilder hinzufügen", filetypes=DATEITYPEN_BILD)
            for name in names:
                self.image_tracks.append(ImageTrack(absolut(name), float(self.playhead_sec), 4.0))
            if names:
                self.markieren()
                refresh()

        def apply_vals():
            sel = lb.curselection()
            if not sel:
                return
            try:
                st = max(0.0, float(v_start.get().replace(",", ".")))
                du = max(0.1, float(v_dur.get().replace(",", ".")))
                al = min(1.0, max(0.0, float(v_alpha.get().replace(",", "."))))
                sc = min(200.0, max(1.0, float(v_scale.get().replace(",", "."))))
                xp = min(100.0, max(0.0, float(v_x.get().replace(",", "."))))
                yp = min(100.0, max(0.0, float(v_y.get().replace(",", "."))))
                fi = max(0.0, float(v_fi.get().replace(",", ".")))
                fo = max(0.0, float(v_fo.get().replace(",", ".")))
            except ValueError:
                messagebox.showerror(TITEL, "Bitte gültige Zahlenwerte eingeben.", parent=win)
                return
            t = self.image_tracks[sel[0]]
            t.start, t.dauer, t.deckkraft = st, du, al
            t.groesse_pct, t.x_pct, t.y_pct = sc, xp, yp
            t.fade_in, t.fade_out = fi, fo
            self.markieren()
            refresh()
            lb.selection_set(sel[0])

        def remove_img():
            sel = lb.curselection()
            if not sel:
                return
            self.image_tracks.pop(sel[0])
            self.markieren()
            refresh()

        lb.bind("<<ListboxSelect>>", on_select)
        btns = ttk.Frame(box)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Bilder hinzufügen …", command=add_imgs).pack(side="left")
        ttk.Button(btns, text="Werte übernehmen", command=apply_vals).pack(side="left", padx=6)
        ttk.Button(btns, text="Entfernen", command=remove_img).pack(side="left")
        ttk.Button(btns, text="Schließen", command=win.destroy).pack(side="right")
        refresh()


class MagicVideoEditorApp(_V4TimelineEnhancements, EffectizerApp):
    """Effectizer-Vollversion mit zusätzlicher linearer Schnittliste."""
    def __init__(self, root):
        self.timeline: list[TimelineClip] = []
        self.audio_tracks: list[AudioMixTrack] = []
        self.image_tracks: list[ImageTrack] = []
        super().__init__(root)
        menu_path = root.cget("menu")
        if menu_path:
            menu = root.nametowidget(menu_path)
            schnitt = tk.Menu(menu, tearoff=False)
            menu.add_cascade(label="Schnitt", menu=schnitt)
            schnitt.add_command(label="Lineare Schnittliste / Mashup …", command=self.timeline_dialog)
            schnitt.add_command(label="Clip am Playhead teilen (S)", command=self.timeline_split_at_playhead)
            schnitt.add_command(label="Trim In am Playhead", command=self.timeline_trim_in_playhead)
            schnitt.add_command(label="Trim Out am Playhead", command=self.timeline_trim_out_playhead)
            schnitt.add_command(label="Ripple-Löschen", command=self.timeline_ripple_delete)
            schnitt.add_command(label="Timeline vollwertig exportieren …", command=self.timeline_export_dialog)
            schnitt.add_command(label="Schnittliste leeren", command=self.timeline_clear)
            schnitt.add_separator()
            schnitt.add_command(label="Keyframe-Editor …", command=self.keyframe_dialog)
            schnitt.add_command(label="Plugins anzeigen …", command=self.plugin_dialog)

    TRANSITION_CHOICES = (
        "none", "fade", "dissolve", "wipeleft", "wiperight",
        "slideleft", "slideright", "circleopen",
    )

    def _timeline_transition_at_event(self, event) -> int | None:
        canvas = getattr(self, "timeline_canvas", None)
        if canvas is None:
            return None
        x = canvas.canvasx(event.x)
        y = canvas.canvasy(event.y)
        for item_id in canvas.find_overlapping(x - 2, y - 2, x + 2, y + 2):
            for tag in canvas.gettags(item_id):
                if tag.startswith("transition_"):
                    try:
                        return int(tag.split("_", 1)[1])
                    except ValueError:
                        return None
        return None

    def _timeline_clip_spans(self):
        spans = []
        cursor = 0.0
        for idx, clip in enumerate(getattr(self, "timeline", [])):
            dur = max(1.0, (clip.ende - clip.start) if clip.ende is not None else 6.0)
            spans.append((idx, clip, cursor, cursor + dur, dur))
            cursor += dur + 0.25
        return spans

    def _timeline_clip_at_event(self, event) -> int | None:
        canvas = getattr(self, "timeline_canvas", None)
        if canvas is None:
            return None
        x = canvas.canvasx(event.x)
        y = canvas.canvasy(event.y)
        for item_id in canvas.find_overlapping(x - 1, y - 1, x + 1, y + 1):
            for tag in canvas.gettags(item_id):
                if tag.startswith("clip_"):
                    try:
                        return int(tag.split("_", 1)[1])
                    except ValueError:
                        return None
        return None

    def _timeline_playhead_klick(self, event):
        clip_idx = self._timeline_transition_at_event(event)
        if clip_idx is not None:
            self.selected_clip_idx = clip_idx
            self.uebergang_dialog(clip_idx)
            return
        clicked_clip = self._timeline_clip_at_event(event)
        if clicked_clip is not None:
            self.selected_clip_idx = clicked_clip
        canvas = getattr(self, "timeline_canvas", None)
        if canvas is None:
            return
        spur_breite = 112
        x = canvas.canvasx(event.x)
        if x < spur_breite:
            self.timeline_zeichnen(canvas)
            return
        self.playhead_sec = max(0.0, (x - spur_breite) / 24.0)
        self.projekt.vorschauzeit = self.playhead_sec
        self.zeit.set(zahl(self.playhead_sec).replace(".", ","))
        self.timeline_zeichnen(canvas)

    def _timeline_playhead_drag(self, event):
        canvas = getattr(self, "timeline_canvas", None)
        if canvas is None:
            return
        spur_breite = 112
        x = canvas.canvasx(event.x)
        if x < spur_breite:
            return
        self.playhead_sec = max(0.0, (x - spur_breite) / 24.0)
        self.projekt.vorschauzeit = self.playhead_sec
        self.zeit.set(zahl(self.playhead_sec).replace(".", ","))
        self.timeline_zeichnen(canvas)

    def _timeline_resolve_target(self):
        spans = self._timeline_clip_spans()
        if not spans:
            return None, None
        head = float(getattr(self, "playhead_sec", 0.0))
        for idx, clip, t0, t1, dur in spans:
            if t0 <= head <= t1:
                return idx, head - t0
        sel = getattr(self, "selected_clip_idx", None)
        if sel is not None and 0 <= sel < len(self.timeline):
            return sel, 0.0
        return 0, 0.0

    def timeline_split_at_playhead(self):
        if not self.darf_aendern():
            return
        idx, local_offset = self._timeline_resolve_target()
        if idx is None or not (0 <= idx < len(self.timeline)):
            messagebox.showinfo(TITEL, "Kein Clip zum Teilen auf der Timeline vorhanden.")
            return
        clip = self.timeline[idx]
        split_sec = clip.start + max(0.1, local_offset)
        if clip.ende is not None and split_sec >= clip.ende - 0.05:
            messagebox.showinfo(TITEL, "Playhead liegt am Clip-Ende; Teilen nicht möglich.")
            return
        self._push_undo_state()
        right_clip = TimelineClip(
            pfad=clip.pfad,
            start=round(split_sec, 3),
            ende=clip.ende,
            transition=clip.transition,
            transition_dauer=clip.transition_dauer,
        )
        clip.ende = round(split_sec, 3)
        clip.transition = "none"
        clip.transition_dauer = 0.0
        self.timeline.insert(idx + 1, right_clip)
        self.selected_clip_idx = idx + 1
        self.markieren()
        self.timeline_zeichnen()
        self.status.set(f"Clip V{idx + 1} bei {split_sec:.2f} s geteilt")

    def timeline_trim_in_playhead(self):
        if not self.darf_aendern():
            return
        idx, local_offset = self._timeline_resolve_target()
        if idx is None or not (0 <= idx < len(self.timeline)):
            return
        clip = self.timeline[idx]
        new_in = round(clip.start + max(0.0, local_offset), 3)
        if clip.ende is not None and new_in >= clip.ende - 0.05:
            messagebox.showinfo(TITEL, "In-Punkt darf nicht hinter dem Out-Punkt liegen.")
            return
        self._push_undo_state()
        clip.start = new_in
        self.markieren()
        self.timeline_zeichnen()
        self.status.set(f"V{idx + 1} Trim In auf {new_in:.2f} s gesetzt")

    def timeline_trim_out_playhead(self):
        if not self.darf_aendern():
            return
        idx, local_offset = self._timeline_resolve_target()
        if idx is None or not (0 <= idx < len(self.timeline)):
            return
        clip = self.timeline[idx]
        new_out = round(clip.start + max(0.1, local_offset), 3)
        if new_out <= clip.start + 0.05:
            messagebox.showinfo(TITEL, "Out-Punkt muss nach dem In-Punkt liegen.")
            return
        self._push_undo_state()
        clip.ende = new_out
        self.markieren()
        self.timeline_zeichnen()
        self.status.set(f"V{idx + 1} Trim Out auf {new_out:.2f} s gesetzt")

    def timeline_ripple_delete(self):
        if not self.darf_aendern():
            return
        idx = getattr(self, "selected_clip_idx", None)
        if idx is None or not (0 <= idx < len(self.timeline)):
            idx, _ = self._timeline_resolve_target()
        if idx is None or not (0 <= idx < len(self.timeline)):
            return
        self._push_undo_state()
        removed = self.timeline.pop(idx)
        self.selected_clip_idx = min(idx, len(self.timeline) - 1) if self.timeline else None
        self.markieren()
        self.timeline_zeichnen()
        self.status.set(f"Ripple-Löschen: {removed.pfad.name} entfernt")

    def timeline_export_dialog(self):
        if not self.timeline:
            messagebox.showinfo(TITEL, "Die Timeline enthält noch keine Clips.")
            return
        win = tk.Toplevel(self.root)
        win.title("Timeline vollwertig exportieren")
        win.transient(self.root)
        win.configure(background=UI_BG)
        win.resizable(False, False)
        box = ttk.Frame(win, padding=14)
        box.pack(fill="both", expand=True)

        fmt_var = tk.StringVar(win, value=self.projekt.export.get("format", MP4))
        enc_var = tk.StringVar(win, value=self.projekt.export.get("encoder", "auto"))
        eff_var = tk.BooleanVar(win, value=True)
        audio_var = tk.BooleanVar(win, value=bool(self.audio_tracks))
        crf_var = tk.StringVar(win, value=str(self.projekt.export.get("crf", 18)))
        preset_var = tk.StringVar(win, value=str(self.projekt.export.get("preset", "medium")))

        ttk.Label(box, text="Vollwertiger Timeline-Export", style="Accent.TLabel").pack(anchor="w", pady=(0, 8))
        grid = ttk.Frame(box)
        grid.pack(fill="x")
        self.formularfeld(grid, 0, "Format", fmt_var, (MP4, MKV), breite=18)
        self.formularfeld(grid, 1, "Encoder", enc_var, GPU_ENCODER_CHOICES, breite=18)
        self.formularfeld(grid, 2, "CRF (MP4)", crf_var, breite=18)
        self.formularfeld(grid, 3, "Preset (MP4)", preset_var, ("ultrafast", "fast", "medium", "slow"), breite=18)
        ttk.Checkbutton(box, text="Aktive Projekteffekte, Keyframes & Plugins anwenden", variable=eff_var).pack(anchor="w", pady=(8, 2))
        ttk.Checkbutton(box, text=f"Externe Audiomischung einbinden ({len(self.audio_tracks)} Tracks)", variable=audio_var).pack(anchor="w")
        img_var = tk.BooleanVar(win, value=bool(self.image_tracks))
        ttk.Checkbutton(box, text=f"Bildspur-Overlays einbinden ({len(self.image_tracks)} Bilder)", variable=img_var).pack(anchor="w")

        def start_export():
            fmt = fmt_var.get()
            ext = ".mkv" if fmt == MKV else ".mp4"
            ftypes = [("MKV · FFV1/BGRA Alpha", "*.mkv")] if fmt == MKV else [("MP4 · H.264/AVC1", "*.mp4")]
            name = filedialog.asksaveasfilename(parent=win, title="Timeline exportieren", defaultextension=ext, filetypes=ftypes)
            if not name:
                return
            try:
                ff, probe = self.ff_tools()
                ziel = absolut(name)
                crf_val = int(crf_var.get().strip())
            except Exception as exc:
                messagebox.showerror(TITEL, str(exc), parent=win)
                return

            snap = Projekt(
                None,
                list(self.projekt.referenzen),
                self.projekt.referenz,
                {k: {"aktiv": v["aktiv"], "werte": dict(v["werte"])} for k, v in self.projekt.effekte.items()},
                dict(self.projekt.export),
                float(self.playhead_sec),
                keyframes={k: {q: [list(x) for x in vals] for q, vals in d.items()} for k, d in self.projekt.keyframes.items()},
            )
            snap.plugins = {k: dict(v) for k, v in self.projekt.plugins.items()}
            enc_val = enc_var.get().strip() or "auto"
            snap.export["format"] = fmt
            snap.export["encoder"] = enc_val
            snap.export["gpu"] = enc_val.endswith("nvenc") or enc_val == "auto"
            snap.export["crf"] = max(0, min(51, crf_val))
            snap.export["preset"] = preset_var.get().strip() or "medium"

            clips_copy = list(self.timeline)
            tracks_copy = list(self.audio_tracks) if audio_var.get() else []
            imgs_copy = list(self.image_tracks) if img_var.get() else []
            apply_effects = eff_var.get()
            win.destroy()

            def work(a):
                with tempfile.TemporaryDirectory(prefix="don24crk-tl-export-") as tmp:
                    merged = Path(tmp) / "timeline_mashup.mkv"
                    mashup_erzeugen(a, clips_copy, merged, ff, probe, tracks_copy)
                    if imgs_copy:
                        info_m = ffprobe_video(a, probe, merged)
                        overlaid = Path(tmp) / "timeline_images.mkv"
                        args_ov = ff_basis(ff) + ["-y"] + lokales_input(merged)
                        for im in imgs_copy:
                            medium_pruefen(im.pfad, "Bildspur-Bild")
                            args_ov += ["-loop", "1", "-t", zahl(max(0.1, im.dauer))] + lokales_input(im.pfad)
                        fc_parts = []
                        cur = "[0:v]"
                        for i, im in enumerate(imgs_copy, 1):
                            iw = max(16, round(info_m.breite * im.groesse_pct / 100.0))
                            lbl = f"im{i}"
                            fc_parts.append(
                                f"[{i}:v]scale={iw}:-1:force_original_aspect_ratio=decrease,format=rgba,"
                                f"colorchannelmixer=aa={zahl(im.deckkraft)}[{lbl}]"
                            )
                            x_expr = f"(W-w)*{zahl(im.x_pct / 100.0)}"
                            y_expr = f"(H-h)*{zahl(im.y_pct / 100.0)}"
                            t0, t1 = zahl(im.start), zahl(im.start + im.dauer)
                            nxt = f"[vov{i}]"
                            fc_parts.append(f"{cur}[{lbl}]overlay=x={x_expr}:y={y_expr}:enable='between(t,{t0},{t1})'{nxt}")
                            cur = nxt
                        args_ov += [
                            "-filter_complex", ";".join(fc_parts),
                            "-map", cur, "-map", "0:a?",
                            "-c:v", "ffv1", "-level", "3", "-pix_fmt", "yuv420p",
                            "-c:a", "copy", kommandopfad(overlaid),
                        ]
                        a.erfassen(args_ov, "Bildspur-Overlays", timeout=3600)
                        merged = overlaid
                    if apply_effects:
                        snap.video = merged
                        exportieren(a, snap, ziel, ff, probe)
                    else:
                        if fmt == MKV:
                            shutil.copy2(merged, ziel)
                        else:
                            snap.video = merged
                            for k in snap.effekte:
                                snap.effekte[k]["aktiv"] = False
                            snap.keyframes.clear()
                            exportieren(a, snap, ziel, ff, probe)
                return ziel

            def done(path):
                self.status.set("Timeline-Export abgeschlossen")
                self.protokoll(f"Timeline exportiert: {path}")
                messagebox.showinfo(TITEL, f"Timeline exportiert:\n{path}", parent=self.root)

            self.auftrag_start("Vollwertiger Timeline-Export läuft …", work, done)

        btns = ttk.Frame(box)
        btns.pack(fill="x", pady=(12, 0))
        ttk.Button(btns, text="Abbrechen", command=win.destroy).pack(side="right")
        ttk.Button(btns, text="Export starten", command=start_export).pack(side="right", padx=(0, 6))

    def uebergang_dialog(self, clip_index: int):
        if not self.darf_aendern():
            return
        if not (0 <= clip_index < len(self.timeline)):
            return
        clip = self.timeline[clip_index]
        next_clip = self.timeline[clip_index + 1] if clip_index + 1 < len(self.timeline) else None

        win = tk.Toplevel(self.root)
        win.title(f"Übergang T{clip_index + 1} bearbeiten")
        win.transient(self.root)
        win.configure(background=UI_BG)
        win.resizable(False, False)

        box = ttk.Frame(win, padding=14)
        box.pack(fill="both", expand=True)
        ttk.Label(
            box,
            text=f"Clip V{clip_index + 1}: {clip.pfad.name}"
            + (f"  →  V{clip_index + 2}: {next_clip.pfad.name}" if next_clip else "  (kein Folgeclip)"),
            style="Accent.TLabel",
        ).pack(anchor="w", pady=(0, 8))

        form = ttk.Frame(box)
        form.pack(fill="x")
        trans_var = tk.StringVar(win, value=clip.transition)
        dur_var = tk.StringVar(win, value=str(clip.transition_dauer))
        self.formularfeld(form, 0, "Übergang (xfade)", trans_var, self.TRANSITION_CHOICES, breite=20)
        self.formularfeld(form, 1, "Dauer (Sekunden)", dur_var, breite=20)

        vorschau_lbl = tk.Label(
            box, text="Vorschau wird bei Bedarf erzeugt …",
            background=UI_PANEL, foreground=UI_FG, width=64, height=18,
        )
        vorschau_lbl.pack(pady=(10, 6))
        status_lbl = ttk.Label(
            box,
            text="" if next_clip else "Hinweis: Ohne Folgeclip hat der Übergang beim Export keine Wirkung.",
            foreground=UI_MUTED,
        )
        status_lbl.pack(anchor="w")

        def vorschau_rendern():
            if next_clip is None:
                status_lbl.configure(text="Für eine xfade-Vorschau wird ein Folgeclip benötigt.")
                return
            typ = trans_var.get()
            try:
                dauer = float(dur_var.get().strip().replace(",", "."))
                if dauer < 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror(TITEL, "Bitte eine gültige Dauer >= 0 eingeben.", parent=win)
                return
            if typ == "none" or dauer == 0:
                status_lbl.configure(text="Kein Übergang aktiv (harter Schnitt).")
                return
            try:
                ff, probe = self.ff_tools()
                info_a = ffprobe_video(Auftrag(lambda *_: None), probe, clip.pfad)
                info_b = ffprobe_video(Auftrag(lambda *_: None), probe, next_clip.pfad)
            except Exception as exc:
                messagebox.showerror(TITEL, str(exc), parent=win)
                return

            dur_a = max(0.5, (clip.ende if clip.ende is not None else (info_a.dauer or 3.0)) - clip.start)
            dur_b = max(0.5, (next_clip.ende if next_clip.ende is not None else (info_b.dauer or 3.0)) - next_clip.start)
            d = min(dauer, dur_a, dur_b)
            off = max(0.0, dur_a - d)
            w, h = 480, 270
            fps = bildrate(info_a)
            fc = (
                f"[0:v]trim=start={zahl(clip.start)}:duration={zahl(dur_a)},setpts=PTS-STARTPTS,"
                f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}[v0];"
                f"[1:v]trim=start={zahl(next_clip.start)}:duration={zahl(dur_b)},setpts=PTS-STARTPTS,"
                f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}[v1];"
                f"[v0][v1]xfade=transition={typ}:duration={zahl(d)}:offset={zahl(off)}[vx]"
            )
            mid_t = off + d * 0.5
            args = ff_basis(ff) + [
                "-ss", zahl(clip.start), *lokales_input(clip.pfad),
                "-ss", zahl(next_clip.start), *lokales_input(next_clip.pfad),
                "-filter_complex", fc, "-map", "[vx]", "-ss", zahl(mid_t),
                "-frames:v", "1", "-an", "-sn", "-c:v", "png", "-f", "image2pipe", "pipe:1",
            ]

            def work(a):
                return a.erfassen(args, "xfade-Vorschau", timeout=30)

            def done(png):
                if not win.winfo_exists():
                    return
                if not png.startswith(b"\x89PNG\r\n\x1a\n"):
                    status_lbl.configure(text="Keine Vorschau lesbar.")
                    return
                win._preview_img = tk.PhotoImage(master=win, data=base64.b64encode(png))
                vorschau_lbl.configure(image=win._preview_img, text="", width=0, height=0)
                status_lbl.configure(text=f"xfade „{typ}“ · Mitte bei {mid_t:.2f} s ({d:.2f} s)")

            self.auftrag_start("Erzeuge xfade-Vorschau …", work, done)

        def speichern():
            typ = trans_var.get()
            try:
                dauer = float(dur_var.get().strip().replace(",", "."))
                if dauer < 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror(TITEL, "Bitte eine gültige Dauer >= 0 eingeben.", parent=win)
                return
            clip.transition = typ
            clip.transition_dauer = 0.0 if typ == "none" else dauer
            self.markieren()
            self.timeline_zeichnen()
            win.destroy()

        btns = ttk.Frame(box)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="xfade-Vorschau laden", command=vorschau_rendern).pack(side="left")
        ttk.Button(btns, text="Abbrechen", command=win.destroy).pack(side="right")
        ttk.Button(btns, text="Übernehmen", command=speichern).pack(side="right", padx=(0, 6))

    def timeline_zeichnen(self, canvas=None):
        """Zeichnet Video-, Transitions-, Audio/Music- und Title-Overlay-Spur."""
        canvas = canvas or getattr(self, "timeline_canvas", None)
        if canvas is None:
            return
        if getattr(self, "timeline_view_mode", "timeline") == "storyboard":
            self._draw_storyboard_view(canvas)
            return
        canvas.delete("all")
        clips = getattr(self, "timeline", [])
        audio_tracks = getattr(self, "audio_tracks", [])
        spur_breite = 112
        lineal_h = 22
        spur_h = 28
        px_pro_sek = 24.0
        spur_anzahl = 6

        spuren = (
            ("Video", "#222938", "#2F6FED"),
            ("Transitions", "#1E2536", "#E09F3E"),
            ("Audio/Music", "#1D2433", "#7B4BB8"),
            ("Bildspur", "#1D2A30", "#38B000"),
            ("Title Overlay", "#191E2A", "#4B6584"),
            ("Keyframes", "#18202B", "#2EC4B6"),
        )

        clip_cursor = 0.0
        clip_bloecke = []
        transition_bloecke = []
        for index, clip in enumerate(clips):
            dauer = max(1.0, (clip.ende - clip.start) if clip.ende is not None else 6.0)
            clip_bloecke.append((index, clip, clip_cursor, dauer))
            if clip.transition != "none" and clip.transition_dauer > 0:
                t_dur = min(dauer, clip.transition_dauer)
                t_start = max(0.0, clip_cursor + dauer - t_dur)
                transition_bloecke.append((index, clip, t_start, t_dur))
            clip_cursor += dauer + 0.25

        img_tracks = getattr(self, "image_tracks", [])
        audio_end = max(
            [clip_cursor]
            + [max(0.0, t.start) + max(4.0, clip_cursor * 0.6) for t in audio_tracks]
            + [max(0.0, im.start) + max(0.5, im.dauer) for im in img_tracks],
        )
        gesamt_sek = max(35.0, clip_cursor + 8.0, audio_end)
        gesamt_px = spur_breite + gesamt_sek * px_pro_sek
        gesamt_h = lineal_h + spur_anzahl * spur_h

        # Zeitlineal
        canvas.create_rectangle(0, 0, gesamt_px, lineal_h, fill=UI_PANEL, outline=UI_BORDER)
        canvas.create_rectangle(0, 0, spur_breite, lineal_h, fill=UI_PANEL, outline=UI_BORDER)
        for sec in range(0, int(gesamt_sek) + 1, 10):
            tx = spur_breite + sec * px_pro_sek
            canvas.create_line(tx, 8, tx, lineal_h, fill=UI_MUTED)
            canvas.create_text(tx + 4, 3, text=f"0:{sec // 60}:{sec % 60:02d}:00",
                               anchor="nw", fill=UI_FG, font=("TkDefaultFont", 8))

        # Spurköpfe & Hintergründe
        for idx, (titel, bg_spur, akzent) in enumerate(spuren):
            y0 = lineal_h + idx * spur_h
            y1 = y0 + spur_h
            canvas.create_rectangle(spur_breite, y0, gesamt_px, y1, fill=bg_spur, outline="#262C3A")
            canvas.create_rectangle(0, y0, spur_breite, y1, fill=UI_PANEL, outline=UI_BORDER)
            canvas.create_rectangle(spur_breite - 4, y0 + 5, spur_breite, y1 - 5, fill=akzent, outline="")
            canvas.create_text(12, (y0 + y1) / 2, text=titel, anchor="w",
                               fill=UI_FG, font=("TkDefaultFont", 9, "bold"))

        # Video-Spur
        y_vid = lineal_h + 3
        sel_idx = getattr(self, "selected_clip_idx", None)
        for index, clip, start_sek, dauer in clip_bloecke:
            x0 = spur_breite + start_sek * px_pro_sek
            x1 = max(x0 + 96, x0 + dauer * px_pro_sek)
            ctag = f"clip_{index}"
            is_sel = (index == sel_idx)
            canvas.create_rectangle(x0, y_vid, x1, y_vid + spur_h - 6,
                                    fill="#364A70" if is_sel else "#2A354B",
                                    outline="#FFD166" if is_sel else "#2F6FED",
                                    width=2.5 if is_sel else 1.5,
                                    tags=(ctag,))
            canvas.create_rectangle(x0 + 1, y_vid + 1, min(x1 - 1, x0 + 34), y_vid + spur_h - 7,
                                    fill="#2F6FED", outline="")
            canvas.create_text(x0 + 17, y_vid + (spur_h - 6) / 2, text=f"V{index + 1}",
                               fill="#FFFFFF", font=("TkDefaultFont", 8, "bold"))
            label = f"{clip.pfad.name}  ({clip.start:g}s–{'Ende' if clip.ende is None else f'{clip.ende:g}s'})"
            canvas.create_text(x0 + 42, y_vid + (spur_h - 6) / 2, text=label,
                               anchor="w", fill="#E8ECF2", font=("TkDefaultFont", 8))
        if not clip_bloecke:
            canvas.create_text(spur_breite + 14, y_vid + (spur_h - 6) / 2,
                               text="Keine Videoclips – Doppelklick oder „Clips bearbeiten …“",
                               anchor="w", fill=UI_MUTED, font=("TkDefaultFont", 8))

        # Transitions-Spur (Übergangs-Effekte)
        y_trn = lineal_h + spur_h + 3
        for index, clip, start_sek, dauer in transition_bloecke:
            x0 = spur_breite + start_sek * px_pro_sek
            x1 = max(x0 + 64, x0 + dauer * px_pro_sek)
            tag = f"transition_{index}"
            canvas.create_rectangle(x0, y_trn, x1, y_trn + spur_h - 6,
                                    fill="#47361D", outline="#E09F3E", width=1.5, tags=(tag,))
            canvas.create_text(x0 + 8, y_trn + (spur_h - 6) / 2,
                               text=f"T{index + 1}: {clip.transition} ({dauer:g}s)",
                               anchor="w", fill="#FFE7BA", font=("TkDefaultFont", 8), tags=(tag,))
        if not transition_bloecke:
            canvas.create_text(spur_breite + 14, y_trn + (spur_h - 6) / 2,
                               text="Keine Übergänge aktiv",
                               anchor="w", fill=UI_MUTED, font=("TkDefaultFont", 8))

        # Audio/Music-Spur
        y_aud = lineal_h + 2 * spur_h + 3
        for track in audio_tracks:
            x0 = spur_breite + max(0.0, track.start) * px_pro_sek
            x1 = max(x0 + 110, x0 + max(6.0, clip_cursor) * px_pro_sek)
            canvas.create_rectangle(x0, y_aud, x1, y_aud + spur_h - 6,
                                    fill="#312547", outline="#7B4BB8", width=1.5)
            canvas.create_text(x0 + 10, y_aud + (spur_h - 6) / 2,
                               text=f"♪ {track.pfad.name}  (Vol {track.lautstaerke:g}x)",
                               anchor="w", fill="#EFE6FF", font=("TkDefaultFont", 8))

        # Bildspur (Overlayers / Stills)
        y_img = lineal_h + 3 * spur_h + 3
        for idx_im, im in enumerate(img_tracks):
            x0 = spur_breite + max(0.0, im.start) * px_pro_sek
            x1 = max(x0 + 84, x0 + max(0.5, im.dauer) * px_pro_sek)
            canvas.create_rectangle(x0, y_img, x1, y_img + spur_h - 6,
                                    fill="#203B1D", outline="#38B000", width=1.5)
            canvas.create_text(x0 + 8, y_img + (spur_h - 6) / 2,
                               text=f"🖼 {im.pfad.name} ({im.dauer:g}s · {im.groesse_pct:g}%)",
                               anchor="w", fill="#D8F3DC", font=("TkDefaultFont", 8))
        if not img_tracks:
            canvas.create_text(spur_breite + 14, y_img + (spur_h - 6) / 2,
                               text="Keine Bildspur-Clips – „+ Bildspur“ klicken",
                               anchor="w", fill=UI_MUTED, font=("TkDefaultFont", 8))

        # Title-Overlay-Spur
        y_ttl = lineal_h + 4 * spur_h + 3
        for key, label in (("intro", "Star-Wars-Intro"), ("smallville", "Smallville Intro")):
            eintrag = self.projekt.effekte.get(key)
            if eintrag and eintrag.get("aktiv"):
                start_t = float(eintrag.get("werte", {}).get("start", 0.0))
                x0 = spur_breite + start_t * px_pro_sek
                canvas.create_rectangle(x0, y_ttl, x0 + 180, y_ttl + spur_h - 6,
                                        fill="#23364C", outline="#5B9BFF", width=1.2)
                canvas.create_text(x0 + 10, y_ttl + (spur_h - 6) / 2, text=label,
                                   anchor="w", fill="#DCEBFF", font=("TkDefaultFont", 8))

        # Startpunkt / Endpunkt Bereich
        r_start = getattr(self, "range_start_sec", None)
        r_end = getattr(self, "range_end_sec", None)
        if r_start is not None:
            sx = spur_breite + max(0.0, r_start) * px_pro_sek
            ex = spur_breite + (max(r_start + 0.2, r_end) * px_pro_sek if r_end is not None else gesamt_sek * px_pro_sek)
            canvas.create_rectangle(sx, lineal_h, ex, gesamt_h, fill="#1B3A4B", stipple="gray25", outline="")
            canvas.create_line(sx, 0, sx, gesamt_h, fill="#2EC4B6", width=2, dash=(4, 2))
            canvas.create_text(sx + 4, 2, text="IN", anchor="nw", fill="#2EC4B6", font=("TkDefaultFont", 8, "bold"))
        if r_end is not None:
            ex = spur_breite + max(0.0, r_end) * px_pro_sek
            canvas.create_line(ex, 0, ex, gesamt_h, fill="#FF6B72", width=2, dash=(4, 2))
            canvas.create_text(ex + 4, 2, text="OUT", anchor="nw", fill="#FF6B72", font=("TkDefaultFont", 8, "bold"))

        # Start- & End-Keyframes auf Spur 5
        y_kf = lineal_h + 5 * spur_h + spur_h / 2
        for eff_k, params in self.projekt.keyframes.items():
            for p_name, pts in params.items():
                if not pts:
                    continue
                for idx_pt, (kt, kv) in enumerate(pts):
                    kx = spur_breite + max(0.0, float(kt)) * px_pro_sek
                    color = "#2EC4B6" if idx_pt == 0 else ("#FF6B72" if idx_pt == len(pts) - 1 else "#FFD166")
                    r = 6
                    canvas.create_polygon(kx, y_kf - r, kx + r, y_kf, kx, y_kf + r, kx - r, y_kf,
                                            fill=color, outline="#FFFFFF", width=1)
        canvas.create_text(spur_breite + 14, y_kf, text="Start-KF (grün) · End-KF (rot) · Zwischen-KF (gelb)",
                           anchor="w", fill=UI_MUTED, font=("TkDefaultFont", 8))

        # Playhead
        head_sec = getattr(self, "playhead_sec", self.projekt.vorschauzeit)
        px = spur_breite + max(0.0, head_sec) * px_pro_sek
        canvas.create_line(px, 0, px, gesamt_h, fill="#4EA1FF", width=2)
        canvas.create_polygon(px - 6, 0, px + 6, 0, px, 10, fill="#2F6FED", outline="#FFFFFF")

        canvas.configure(scrollregion=(0, 0, gesamt_px + 24, gesamt_h))

    def timeline_clear(self):
        if self.darf_aendern():
            self.timeline.clear()
            self.timeline_zeichnen()
            self.status.set("Schnittliste geleert")

    def plugin_dialog(self):
        geladen, fehler = plugins_laden(); win=tk.Toplevel(self.root); win.title("Plugins · Benutzerdefinierte Videoeffekte"); win.geometry("620x380"); win.transient(self.root); win.configure(background=UI_BG)
        box=ttk.Frame(win,padding=14); box.pack(fill="both",expand=True)
        ttk.Label(box,text="Lokale Effekt-Plugins",style="Accent.TLabel").pack(anchor="w")
        ttk.Label(box,text="Plugins liegen in plugins/ neben der Anwendung oder im Benutzerprofil. Nur vertrauenswürdige lokale Plugins laden.",wraplength=570).pack(anchor="w",pady=(4,8))
        lb=tk.Listbox(box,height=12,background=UI_INPUT,foreground=UI_FG,selectbackground=AKZENT,selectforeground="#FFFFFF",highlightbackground=UI_BORDER,highlightcolor=AKZENT); lb.pack(fill="both",expand=True)
        for pid,modul in geladen.items():
            meta=getattr(modul,"PLUGIN",{}) if isinstance(getattr(modul,"PLUGIN",{}),dict) else {}
            lb.insert("end",f"{meta.get('name',pid)} · {pid} · aktiv")
            self.projekt.plugins.setdefault(pid,{"aktiv":True})
        for f in fehler: lb.insert("end",f"FEHLER · {f}")
        ttk.Label(box,text="Plugin-API: PLUGIN = {id, name}; ffmpeg_filter(projekt, video_info) → Filterfragment.",foreground=UI_MUTED).pack(anchor="w",pady=(8,0))
        ttk.Button(box,text="Schließen",command=win.destroy).pack(anchor="e",pady=(8,0))

    def keyframe_dialog(self):
        if not self.darf_aendern(): return
        win=tk.Toplevel(self.root); win.title("Keyframe-Editor · After-Effects-Stil"); win.geometry("720x470"); win.transient(self.root); win.configure(background=UI_BG)
        box=ttk.Frame(win,padding=12); box.pack(fill="both",expand=True)
        ttk.Label(box,text="Zeitabhängige Effektsteuerung",style="Accent.TLabel").pack(anchor="w")
        ttk.Label(box,text="Numerische Parameter werden zwischen Keyframes linear interpoliert. Die Zeit ist die Timeline-Zeit in Sekunden.",wraplength=680).pack(anchor="w",pady=(3,8))
        top=ttk.Frame(box); top.pack(fill="x")
        eff=tk.StringVar(value="hell"); par=tk.StringVar(value="wert"); zeit=tk.StringVar(value="0"); wert=tk.StringVar(value="0")
        ttk.Label(top,text="Effekt").pack(side="left"); ttk.Combobox(top,textvariable=eff,values=("hell","kontrast","saettigung","unscharf"),state="readonly",width=14).pack(side="left",padx=4)
        ttk.Label(top,text="Parameter").pack(side="left"); ttk.Entry(top,textvariable=par,width=10).pack(side="left",padx=4)
        ttk.Label(top,text="Zeit (s)").pack(side="left"); ttk.Entry(top,textvariable=zeit,width=8).pack(side="left",padx=4)
        ttk.Label(top,text="Wert").pack(side="left"); ttk.Entry(top,textvariable=wert,width=8).pack(side="left",padx=4)
        lb=tk.Listbox(box,height=14,background=UI_INPUT,foreground=UI_FG,selectbackground=AKZENT,selectforeground="#FFFFFF",highlightbackground=UI_BORDER,highlightcolor=AKZENT); lb.pack(fill="both",expand=True,pady=8)
        def refresh():
            lb.delete(0,"end")
            for e,pars in self.projekt.keyframes.items():
                for q,pts in pars.items():
                    for t,v in pts: lb.insert("end",f"{e}.{q}   t={t:g}s   Wert={v:g}")
        def add():
            try:
                e=eff.get(); q=par.get().strip(); t=float(zeit.get().replace(',','.')); v=float(wert.get().replace(',','.'))
                if e not in EFFEKTE or q not in {f.schluessel for f in EFFEKTE[e].felder} or t<0: raise ValueError
                self.projekt.keyframes.setdefault(e,{}).setdefault(q,[]).append([t,v]); self.projekt.keyframes[e][q].sort(key=lambda x:x[0])
                self.projekt.effekte[e]["aktiv"]=True; self.markieren(); refresh()
            except ValueError: messagebox.showerror(TITEL,"Effekt, Parameter, Zeit und Wert prüfen.",parent=win)
        def remove():
            sel=lb.curselection()
            if not sel:return
            n=0
            for e,pars in list(self.projekt.keyframes.items()):
                for q,pts in list(pars.items()):
                    for i in range(len(pts)):
                        if n==sel[0]: pts.pop(i); refresh(); return
                        n+=1
        ttk.Button(top,text="Keyframe hinzufügen",command=add).pack(side="left",padx=6)
        ttk.Button(box,text="Ausgewählten Keyframe entfernen",command=remove).pack(anchor="e")
        refresh()

    def timeline_dialog(self):
        if not self.darf_aendern(): return
        win=tk.Toplevel(self.root); win.title("Lineare Schnittliste · Still & Mashup"); win.geometry("760x520"); win.transient(self.root); win.configure(background=UI_BG)
        box=ttk.Frame(win,padding=12); box.pack(fill="both",expand=True)
        ttk.Label(box,text="don24crk Magic Super Video Editor Pro · Lineare Timeline",style="Accent.TLabel").pack(anchor="w")
        ttk.Label(box,text="Clips in Reihenfolge einfügen, In/Out setzen und als ein H.264/H.265-Mashup exportieren.",wraplength=700).pack(anchor="w",pady=(3,8))
        row=ttk.Frame(box); row.pack(fill="both",expand=True)
        lb=tk.Listbox(row,exportselection=False,background=UI_INPUT,foreground=UI_FG,selectbackground=AKZENT,selectforeground="#FFFFFF",highlightbackground=UI_BORDER,highlightcolor=AKZENT); lb.pack(side="left",fill="both",expand=True)
        sb=ttk.Scrollbar(row,orient="vertical",command=lb.yview); sb.pack(side="right",fill="y"); lb.configure(yscrollcommand=sb.set)
        form=ttk.Frame(box); form.pack(fill="x",pady=8)
        start=tk.StringVar(value="0"); end=tk.StringVar(value="")
        ttk.Label(form,text="In (s)").grid(row=0,column=0,sticky="w"); ttk.Entry(form,textvariable=start,width=10).grid(row=0,column=1,padx=4)
        ttk.Label(form,text="Out (s, leer = Ende)").grid(row=0,column=2,sticky="w",padx=(15,0)); ttk.Entry(form,textvariable=end,width=12).grid(row=0,column=3,padx=4)
        trans=tk.StringVar(value="none"); td=tk.StringVar(value="0.0")
        ttk.Label(form,text="Übergang zum nächsten Clip").grid(row=0,column=4,sticky="w",padx=(15,0))
        ttk.Combobox(form,textvariable=trans,values=("none","fade","dissolve","wipeleft","wiperight","slideleft","slideright","circleopen"),state="readonly",width=12).grid(row=0,column=5,padx=4)
        ttk.Label(form,text="Dauer").grid(row=0,column=6,sticky="w"); ttk.Entry(form,textvariable=td,width=7).grid(row=0,column=7,padx=4)
        def refresh():
            lb.delete(0,"end")
            for i,c in enumerate(self.timeline,1): lb.insert("end",f"{i:02d}  {c.pfad.name}   {c.start:g} – {('Ende' if c.ende is None else f'{c.ende:g} s')}   · {c.transition} {c.transition_dauer:g}s")
            self.timeline_zeichnen()
        def add():
            names=filedialog.askopenfilenames(parent=win,title="Clips hinzufügen",filetypes=DATEITYPEN_VIDEO)
            for name in names:
                try: self.timeline.append(TimelineClip(absolut(name),0.0,None))
                except Exception as e: self.fehler(str(e))
            refresh()
        def update():
            sel=lb.curselection()
            if not sel:return
            try:
                st=float(start.get().replace(',','.')); en=end.get().strip(); en=None if not en else float(en.replace(',','.'))
                if st<0 or (en is not None and en<=st): raise ValueError
                self.timeline[sel[0]].start=st; self.timeline[sel[0]].ende=en; self.timeline[sel[0]].transition=trans.get(); self.timeline[sel[0]].transition_dauer=float(td.get().replace(",",".")) if trans.get() != "none" else 0.0; refresh(); lb.selection_set(sel[0])
            except ValueError: messagebox.showerror(TITEL,"In/Out bitte als gültige Sekunden eingeben.",parent=win)
        def select(_=None):
            sel=lb.curselection()
            if sel:
                c=self.timeline[sel[0]]; start.set(str(c.start)); end.set("" if c.ende is None else str(c.ende)); trans.set(c.transition); td.set(str(c.transition_dauer))
        def move(delta):
            sel=lb.curselection()
            if not sel:return
            i=sel[0]; j=i+delta
            if 0<=j<len(self.timeline): self.timeline[i],self.timeline[j]=self.timeline[j],self.timeline[i]; refresh(); lb.selection_set(j)
        def remove():
            sel=lb.curselection()
            if sel: self.timeline.pop(sel[0]); refresh()
        def export_mashup():
            if not self.timeline: messagebox.showinfo(TITEL,"Bitte zuerst Clips hinzufügen.",parent=win); return
            name=filedialog.asksaveasfilename(parent=win,title="Mashup exportieren",defaultextension=".mp4",filetypes=[("MP4 · H.264/AVC1","*.mp4")])
            if not name:return
            try: ff,probe=self.ff_tools(); ziel=absolut(name)
            except Exception as e: self.fehler(str(e)); return
            snap=Projekt(None,list(self.projekt.referenzen),self.projekt.referenz,{k:{"aktiv":v["aktiv"],"werte":dict(v["werte"])} for k,v in self.projekt.effekte.items()},dict(self.projekt.export),0.0, keyframes={k:{q:[list(x) for x in vals] for q,vals in d.items()} for k,d in self.projekt.keyframes.items()})
            snap.export["format"]=MP4
            def work(a):
                with tempfile.TemporaryDirectory(prefix="don24crk-mashup-") as d:
                    merged=Path(d)/"mashup.mkv"; mashup_erzeugen(a,list(self.timeline),merged,ff,probe,self.audio_tracks)
                    snap.video=merged
                    exportieren(a,snap,ziel,ff,probe)
                return ziel
            def done(path): self.status.set("Mashup-Export abgeschlossen"); self.protokoll(f"Mashup fertig: {path}"); messagebox.showinfo(TITEL,f"Mashup exportiert:\n{path}",parent=self.root)
            win.destroy(); self.auftrag_start("Lineares Mashup wird exportiert …",work,done)
        lb.bind("<<ListboxSelect>>",select)
        def add_images_to_track():
            names=filedialog.askopenfilenames(parent=win,title="Bilder zur Bildspur hinzufügen",filetypes=DATEITYPEN_BILD)
            for name in names:
                self.image_tracks.append(ImageTrack(absolut(name),float(self.playhead_sec),4.0))
            if names:
                self.markieren()
                self.timeline_zeichnen()
                self.status.set(f"{len(names)} Bildspur-Clip(s) hinzugefügt")
        for text,cmd in (("Clips hinzufügen …",add),("Bilder hinzufügen …",add_images_to_track),("In/Out übernehmen",update),("Nach oben",lambda:move(-1)),("Nach unten",lambda:move(1)),("Entfernen",remove)):
            ttk.Button(form,text=text,command=cmd).grid(row=1,column=len([x for x in form.grid_slaves(row=1)]),padx=3,pady=(8,0))
        audio_box=ttk.LabelFrame(box,text="Audiomischung",padding=6); audio_box.pack(fill="x",pady=(0,8))
        audio_lb=tk.Listbox(audio_box,height=3,exportselection=False,background=UI_INPUT,foreground=UI_FG,selectbackground=AKZENT,selectforeground="#FFFFFF",highlightbackground=UI_BORDER,highlightcolor=AKZENT); audio_lb.pack(side="left",fill="x",expand=True)
        audio_form=ttk.Frame(audio_box); audio_form.pack(side="left",padx=8)
        avol=tk.StringVar(value="1.0"); afin=tk.StringVar(value="0"); afout=tk.StringVar(value="0")
        ttk.Label(audio_form,text="Lautstärke").grid(row=0,column=0); ttk.Entry(audio_form,textvariable=avol,width=7).grid(row=0,column=1,padx=3)
        ttk.Label(audio_form,text="Fade in").grid(row=1,column=0); ttk.Entry(audio_form,textvariable=afin,width=7).grid(row=1,column=1,padx=3)
        ttk.Label(audio_form,text="Fade out").grid(row=2,column=0); ttk.Entry(audio_form,textvariable=afout,width=7).grid(row=2,column=1,padx=3)
        def refresh_audio():
            audio_lb.delete(0,"end")
            for t in self.audio_tracks: audio_lb.insert("end",f"{t.pfad.name} · Lautstärke {t.lautstaerke:g} · Fade in/out {t.fade_in:g}/{t.fade_out:g}s")
        def select_audio(_=None):
            sel=audio_lb.curselection()
            if sel:
                t=self.audio_tracks[sel[0]]; avol.set(str(t.lautstaerke)); afin.set(str(t.fade_in)); afout.set(str(t.fade_out))
        def apply_audio():
            sel=audio_lb.curselection()
            if not sel: return
            try:
                v=float(avol.get().replace(",",".")); fi=float(afin.get().replace(",",".")); fo=float(afout.get().replace(",","."))
                if v<0 or fi<0 or fo<0: raise ValueError
                t=self.audio_tracks[sel[0]]; t.lautstaerke=v; t.fade_in=fi; t.fade_out=fo; refresh_audio(); audio_lb.selection_set(sel[0])
            except ValueError: messagebox.showerror(TITEL,"Lautstärke und Fades müssen gültige positive Zahlen sein.",parent=win)
        def add_audio():
            names=filedialog.askopenfilenames(parent=win,title="Audiotracks hinzufügen",filetypes=[("Audiodateien","*.wav *.mp3 *.m4a *.aac *.flac *.ogg"),("Alle Dateien","*")])
            for name in names: self.audio_tracks.append(AudioMixTrack(absolut(name),1.0,0.0,0.0,0.0))
            refresh_audio()
        def remove_audio():
            sel=audio_lb.curselection()
            if sel: self.audio_tracks.pop(sel[0]); refresh_audio()
        audio_lb.bind("<<ListboxSelect>>",select_audio)
        ttk.Button(audio_box,text="Audio hinzufügen …",command=add_audio).pack(side="left",padx=4)
        ttk.Button(audio_box,text="Audio-Werte übernehmen",command=apply_audio).pack(side="left",padx=4)
        ttk.Button(audio_box,text="Ausgewählten Audiotrack entfernen",command=remove_audio).pack(side="left",padx=4)
        refresh_audio()
        buttons=ttk.Frame(box); buttons.pack(fill="x")
        ttk.Button(buttons,text="Mashup als MP4/H.264/AVC1 exportieren …",command=export_mashup).pack(side="left")
        ttk.Button(buttons,text="Schließen",command=win.destroy).pack(side="right")
        refresh()


def selbsttest():
    p = Projekt.neu()
    assert set(EFFEKTE) == set(p.effekte)
    assert export_pruefen(p.export)["format"] == MP4
    with tempfile.TemporaryDirectory() as tmp:
        ziel = Path(tmp) / "test.json"
        projekt_speichern(p, ziel)
        neu = projekt_lesen(ziel)
        assert neu.effekte == p.effekte and neu.export == p.export
        assert not any(ziel.parent.glob(".effectizer-*.tmp"))
    print("Selbsttest OK.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--selbsttest", action="store_true")
    args, _ = parser.parse_known_args(argv)
    if args.selbsttest:
        selbsttest()
        return 0
    root = tk.Tk()
    MagicVideoEditorApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
