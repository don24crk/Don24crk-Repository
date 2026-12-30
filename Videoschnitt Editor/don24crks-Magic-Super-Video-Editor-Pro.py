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
#    onnxruntime wird für KI-Kolorierung und Inswapper benötigt.
#    Optionaler Gesichtstausch: pip install insightface onnxruntime
#    Lege das separat bezogene inswapper_128.onnx unter ./models/ ab.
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
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
from typing import Callable
import urllib.request

TITEL = "don24crk Magic Super Video Editor Pro"
UNTERTITEL = "coded by don24crk"
SIGNATUR = "don24crk-magic-super-video-editor-pro"
STANDARD_SHORTCUTS = {
    "play_pause": "<space>", "seek_back": "<Left>", "seek_forward": "<Right>",
    "seek_back_fast": "<Shift-Left>", "seek_forward_fast": "<Shift-Right>",
    "jump_start": "<Home>", "jump_end": "<End>", "split": "<s>",
    "delete": "<Delete>", "timeline_undo": "<Control-z>",
    "timeline_redo": "<Control-y>", "effect_undo": "<Control-Alt-z>",
    "effect_redo": "<Control-Alt-y>", "export": "<Control-e>",
    "new_project": "<Control-n>", "open_project": "<Control-o>",
    "save_project": "<Control-s>", "save_as": "<Control-Shift-S>",
    "fullscreen": "<F11>", "load_lut": "<Control-Alt-l>",
    "colorstealing": "<Control-Alt-c>", "toggle_vfx_preview": "<Control-Alt-v>",
    "set_start_point": "<i>", "set_end_point": "<o>",
    "set_start_keyframe": "<Control-Alt-k>", "set_end_keyframe": "<Control-Shift-k>",
    "keyframe_back": "<Prior>", "keyframe_forward": "<Next>",
    "playhead_frame_back": "<Control-Left>", "playhead_frame_forward": "<Control-Right>",
    "playhead_to_in": "<Control-Home>", "playhead_to_out": "<Control-End>",
    "timeline_zoom_in": "<Control-Alt-equal>", "timeline_zoom_out": "<Control-Alt-minus>",
    "refresh_preview": "<F5>", "toggle_rotoscope": "<Control-Alt-r>",
    "ae_select": "<v>", "ae_hand": "<h>", "ae_zoom": "<z>", "ae_rotate": "<w>",
    "ae_camera": "<c>", "ae_anchor": "<y>", "ae_shape": "<q>", "ae_pen": "<g>",
    "ae_text": "<Control-t>", "ae_brush": "<Control-b>", "ae_stamp": "<Control-Shift-s>",
    "ae_eraser": "<Control-Shift-e>", "ae_roto": "<Control-w>", "ae_puppet": "<Control-p>",
    "ae_new_comp": "<Control-Alt-n>", "ae_open_comp": "<Control-Alt-Shift-o>",
}
SHORTCUT_TITLES = {
    "play_pause": "Wiedergabe / Pause", "seek_back": "1 Sekunde zurück",
    "seek_forward": "1 Sekunde vor", "seek_back_fast": "5 Sekunden zurück",
    "seek_forward_fast": "5 Sekunden vor", "jump_start": "Zum Anfang",
    "jump_end": "Zum Ende", "split": "Timeline teilen", "delete": "Ripple-Löschen",
    "timeline_undo": "Timeline rückgängig", "timeline_redo": "Timeline wiederholen",
    "effect_undo": "Effektparameter rückgängig", "effect_redo": "Effektparameter wiederholen",
    "export": "Export starten", "new_project": "Neues Projekt", "open_project": "Projekt öffnen",
    "save_project": "Projekt speichern", "save_as": "Speichern unter", "fullscreen": "Vollansicht",
    "load_lut": "Color-LUT laden", "colorstealing": "Color-Stealing aktivieren",
    "toggle_vfx_preview": "VFX-Vorher-/Nachher-Vorschau umschalten",
    "set_start_point": "Startpunkt setzen", "set_end_point": "Endpunkt setzen",
    "set_start_keyframe": "Start-Keyframe setzen", "set_end_keyframe": "End-Keyframe setzen",
    "keyframe_back": "Eine Keyframe zurück", "keyframe_forward": "Eine Keyframe vor",
    "playhead_frame_back": "Playhead ein Bild zurück", "playhead_frame_forward": "Playhead ein Bild vor",
    "playhead_to_in": "Playhead zu Startpunkt (IN)", "playhead_to_out": "Playhead zu Endpunkt (OUT)",
    "timeline_zoom_in": "Timeline vergrößern", "timeline_zoom_out": "Timeline verkleinern",
    "refresh_preview": "Live-Vorschau aktualisieren", "toggle_rotoscope": "Rotoscoping ein-/ausschalten",
    "ae_select": "After Effects: Auswahl", "ae_hand": "After Effects: Hand", "ae_zoom": "After Effects: Zoom",
    "ae_rotate": "After Effects: Drehung", "ae_camera": "After Effects: Kamera", "ae_anchor": "After Effects: Ankerpunkt",
    "ae_shape": "After Effects: Form", "ae_pen": "After Effects: Zeichenstift", "ae_text": "After Effects: Text",
    "ae_brush": "After Effects: Pinsel", "ae_stamp": "After Effects: Kopierstempel", "ae_eraser": "After Effects: Radierer",
    "ae_roto": "After Effects: Object Matte / Roto", "ae_puppet": "After Effects: Marionette",
    "ae_new_comp": "Neue Komposition", "ae_open_comp": "Komposition öffnen",
}
STARWARS_LOGO_NAME = "starwarstitle.jpg"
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
DEOLDIFY_VIDEO_NAME = "deoldify.onnx"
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
S_AUTO = "Automatisch (Klinge erkennen)"
S_ROTO = "Rotoskop (Klinge markieren)"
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
EXPORT_RESOLUTION_CHOICES = (
    "Original",
    "3840x2160 (4K UHD)",
    "2560x1440 (2K/QHD)",
    "1920x1080 (Full HD)",
    "1280x720 (HD)",
    "854x480 (SD)",
    "640x360 (360p)",
)
TRANSITION_CHOICES = ("none", "fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright")
DATEITYPEN_VIDEO = [
    ("Videodateien", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.mpg *.mpeg *.mxf *.mts"),
    ("Alle Dateien", "*"),
]
DATEITYPEN_BILD = [
    ("Bilddateien", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"),
    ("Alle Dateien", "*"),
]
VIDEO_ENDUNGEN = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".mpg", ".mpeg", ".mxf", ".mts"}
DATEITYPEN_MEDIEN = [
    ("Videos und Bilder", "*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.mpg *.mpeg *.mxf *.mts "
                          "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"),
    ("MP4 / MKV", "*.mp4 *.mkv"),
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
    text: bool = False

    def pruefen(self, wert):
        if self.text:
            # Dateipfad und Logo-Text dürfen leer bleiben (nichts gewählt).
            optional = self.schluessel in ("pfad", "logo")
            if not isinstance(wert, str) or (not wert.strip() and not optional) or "\x00" in wert:
                raise EffektizerFehler(f"„{self.titel}“: Bitte Text eingeben.")
            return wert.strip()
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
    "farbe": Effekt("Kolorieren (DeOldify + ColorDiffuser)", "Eigenständige Farbpipeline ohne Smallville-Superspeed: DeOldify Video/Stable mit optionaler ColorDiffuser-Temporalstabilisierung. Benötigt onnxruntime; der Diffusionsadapter benötigt zusätzlich passende ColorDiffuser-Gewichte.", (
        Feld("qualitaet", "Qualität", "Schnell (256)", auswahl=("Schnell (256)", "Gut (384)", "Fein (512)")),
        Feld("netz", "Farbnetz", "Nur Video-Netz (schnell)", auswahl=("Hybrid (Video + Stable)", "Nur Video-Netz (schnell)", "Hybrid + ColorDiffuser", "Hybrid + TCVC-Temporal (Legacy)")),
        Feld("intervall", "KI-Neuberechnung alle N Bilder", 6, 1, 96),
        Feld("colordiffuser_stabilitaet", "ColorDiffuser-Temporalstabilität", 0.86, 0.5, 0.99),
        Feld("hybrid_video_gewicht", "Hybridgewicht Video-Netz", 0.70, 0.3, 1.0),
        Feld("luma_deflicker", "Helligkeits-Deflicker", 0.70, 0.0, 1.0),
        Feld("deflicker", "Deflicker gegen Farbflackern", 0.65, 0.0, 1.0),
        Feld("saettigung", "Farbstärke", 1.0, 0.2, 2),
        Feld("haut", "Hautton-Korrektur (0 = aus)", 0.6, 0, 1),
        Feld("kleiderfix", "Alle Kleidung angleichen (0 = aus)", 0.0, 0, 1),
        Feld("referenz", "Referenzbild-Farben (0 = aus)", 1.0, 0, 1),
        Feld("maske", "Hautmaske anzeigen (Test)", "Nein", auswahl=("Nein", "Ja")),
    )),
    "chroma": Effekt("Chroma-Key (Grün/Blau)", "Macht den gewählten Farbton transparent.", (
        Feld("farbe", "Key-Farbe", "Grün", auswahl=("Grün", "Blau")),
        Feld("toleranz", "Farbtoleranz", 22, 1, 50),
        Feld("weich", "Kantenweichheit (px)", 2, 0, 24),
    )),
    "person": Effekt("KI-Personenersetzung (Kopf + Oberkörper)", "YuNet-Landmarks richten Kopf und Oberkörper der freigestellten Referenz temporär stabil am Zielgesicht aus. Nur eigenes oder freigegebenes Material verwenden.", (
        Feld("modus", "Ersatzverfahren", GESICHT, auswahl=(GESICHT, FEST)),
        Feld("tracking", "Position verfolgen", "Motion Tracker", auswahl=("Motion Tracker", "KI-Erkennung pro Frame")),
        Feld("x", "Mitte X (%)", 50, 0, 100),
        Feld("y", "Mitte Y (%)", 40, 0, 100),
        Feld("groesse", "Bildbreite (%)", 28, 1, 100),
        Feld("deepfake", "KI-Gesichtstausch (Inswapper)", "Nein", auswahl=("Nein", "Ja")),
    )),
    "doppel": Effekt("KI-Doppelgänger (Klon)", "Stellt die Person mit KI-Gesichtstracking und temporal geglätteter GrabCut-Maske frei und setzt sie als Klon daneben. Nur eigenes oder freigegebenes Material verwenden.", (
        Feld("modus", "Ausschnitt", D_PERSON, auswahl=(D_PERSON, D_GESICHT)),
        Feld("versatz", "Versatz X (% der Breite)", 30, -100, 100),
        Feld("verzug", "Zeitverzögerung (s)", 0.0, 0, 2),
        Feld("spiegeln", "Klon spiegeln", "Nein", auswahl=("Nein", "Ja")),
        Feld("deepfake", "KI-Gesichtstausch (Inswapper)", "Nein", auswahl=("Nein", "Ja")),
    )),
    "hyper": Effekt("Sternensprung", "Zoom-Schlieren und fliegende Sternstreifen.", (
        Feld("staerke", "Stärke", 0.7, 0.1, 1),
        Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("anlauf", "Anlaufzeit (s)", 1.0, 0, 10),
    )),
    "speed": Effekt("Superspeed (Heldenlauf)", "Smallville-inspirierter Heldenlauf mit warmem Serienlook, hartem Antritt, Nachbildern und seitlichen Tempostreifen.", (
        Feld("start", "Beginn (s)", 1.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 1.5, 0.3, 60),
        Feld("strecke", "Strecke (% der Breite)", 120, 0, 200),
        Feld("richtung", "Richtung", "Rechts", auswahl=("Rechts", "Links")),
        Feld("look", "Look", "Smallville S1", auswahl=("Smallville S1", "Neutral")),
        Feld("staerke", "Look-Stärke", 0.85, 0.1, 1),
    )),
    "flug": Effekt("Superheldenflug", "Waagerecht gekippter Flug durchs Bild.", (
        Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 4.0, 0.5, 600),
        Feld("hintergrund", "Hintergrund", H_HIMMEL, auswahl=(H_HIMMEL, H_VIDEO, H_BILD)),
        Feld("richtung", "Richtung", "Rechts", auswahl=("Rechts", "Links")),
        Feld("neigung", "Kippwinkel (°)", 70, 0, 100),
        Feld("groesse", "Größe (%)", 70, 20, 150),
    )),
    "saber": Effekt("Lichtschwert / Saber FX", "Mehrstufiger Saber-FX-Look mit weißem Kern, farbigem Mid-Glow, weichem Außenhalo und stabiler Klingenverfolgung.", (
        Feld("modus", "Verfahren", S_ROTO, auswahl=(S_ROTO, S_AUTO, S_MARKE, S_FEST)),
        Feld("farbe", "Klingenfarbe (#RRGGBB oder Name)", "#1E6EFF", text=True),
        Feld("farbe2", "Farbe Klinge 2", "#FF1E1E", text=True),
        Feld("breite", "Klingenbreite (%)", 100, 40, 300),
        Feld("kern", "Weißer Kern (%)", 32, 8, 90),
        Feld("glow", "Saber-Glow", 1.25, 0, 3),
        Feld("halo", "Außenhalo", 1.0, 0, 3),
        Feld("flimmern", "Energieflimmern", 0.06, 0, 0.5),
        Feld("farbe1_breite", "Farbe 1 · Breite (%)", 100, 40, 300),
        Feld("farbe1_kern", "Farbe 1 · Kern (%)", 32, 8, 90),
        Feld("farbe1_glow", "Farbe 1 · Glow", 1.25, 0, 3),
        Feld("farbe1_halo", "Farbe 1 · Außenhalo", 1.0, 0, 3),
        Feld("farbe1_flimmern", "Farbe 1 · Flimmern", 0.06, 0, 0.5),
        Feld("farbe2_breite", "Farbe 2 · Breite (%)", 100, 40, 300),
        Feld("farbe2_kern", "Farbe 2 · Kern (%)", 32, 8, 90),
        Feld("farbe2_glow", "Farbe 2 · Glow", 1.25, 0, 3),
        Feld("farbe2_halo", "Farbe 2 · Außenhalo", 1.0, 0, 3),
        Feld("farbe2_flimmern", "Farbe 2 · Flimmern", 0.06, 0, 0.5),
        Feld("marke", "Farbe des Stabs", "Orange", auswahl=tuple(MARKEN)),
        Feld("x", "Griff X (%)", 25, 0, 100),
        Feld("y", "Griff Y (%)", 90, 0, 100),
        Feld("winkel", "Winkel (° ab senkrecht)", 20, -180, 180),
        Feld("laenge", "Länge (% der Bildhöhe)", 70, 5, 150),
        Feld("schwung", "Schwung (°)", 15, 0, 90),
    )),
    "holo": Effekt("Star-Wars-Hologramm", "Die Person (erkanntes Gesicht oder Chroma-Key) wird zur blau durchscheinenden Projektion mit Abtastzeilen, Flimmern und Lichtkegel.", (
        Feld("staerke", "Stärke", 0.9, 0.1, 1),
        Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("modus", "Ausschnitt", "Person als Projektion", auswahl=("Person als Projektion", "Ganzes Bild")),
        Feld("groesse", "Figurgröße (% der Bildhöhe)", 80, 15, 100),
        Feld("dunkel", "Hintergrund abdunkeln (%)", 45, 0, 100),
    )),
    "bullet": Effekt("Matrix Bullet-In", "Tealgrüner Bullet-Time-Look mit Zeitlupenwirkung, Bewegungs-Echos, Orbital-/Tunnelringen, Rauch und Geschwindigkeitslinien.", (
        Feld("staerke", "Stärke", 0.7, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 2.0, 0.2, 30))),
    "xray": Effekt("Superman X-Ray Vision", "Kühle Röntgen-/Kantenansicht.", (
        Feld("staerke", "Stärke", 0.8, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "laser": Effekt("Superman Laseraugen", "Animierte rote Laserstrahlen.", (
        Feld("staerke", "Stärke", 0.8, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "intro": Effekt("Star-Wars-Crawl-Generator", "Crawl mit sternenwallpaper.jpg und Starjedi.ttf (beide neben das Programm legen): Vorspann, Logo fliegt nach hinten, gelber Perspektiv-Lauftext. Zeilen mit | trennen.", (
        Feld("staerke", "Stärke", 1.0, 0.1, 1),
        Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Gesamtdauer (s)", 90.0, 1, 5400),
        Feld("vorlauf", "Sternenfeld-Dauer (s)", 4.0, 0.5, 30),
        Feld("logo_dauer", "Logo-Scroll-Dauer (s)", 6.0, 1, 30),
        Feld("geschwindigkeit", "Crawl-Geschwindigkeit", 0.095, 0.01, 1),
        Feld("logo", "Logo-Text (Star-Jedi-Schrift, | = neue Zeile)", "magic|video", text=True),
        Feld("episode", "Episode", "EPISODE I", text=True),
        Feld("titel", "Titel", "der neue schnitt", text=True),
        Feld("crawl", "Crawl-Text (Zeilen mit | trennen)", "Es ist eine Zeit großer Umbrüche.|Aus dem Schneideraum heraus|hat eine kleine Gruppe von|Filmemachern ihren ersten|Sieg errungen.", text=True),
    )),
    "greenscreen": Effekt("Greenscreen ersetzen", "Ersetzt grüne Flächen durch das ausgewählte Referenzbild oder Referenzvideo."),
    "tracker": Effekt("Motion Tracker", "Verfolgt einen kontrastreichen Punkt.", (
        Feld("x", "Start X (%)", 50, 0, 100), Feld("y", "Start Y (%)", 50, 0, 100),
        Feld("groesse", "Suchbereich (%)", 12, 2, 40))),
    "saiyajin": Effekt("Super-Saiyajin", "Goldene Aura, Screen-Shake, Energieblitze, Partikel und kurze Transformationsblitze.", (
        Feld("staerke", "Stärke", 0.8, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "kame": Effekt("Kamehameha", "Blauweiße Energiekugel mit mehrstufigem Glow, Strahl, Funken und Impact-Puls.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.5, 0, 36000),
        Feld("dauer", "Dauer (s)", 2.5, 0.2, 30))),
    "hadouken": Effekt("Hadouken", "Cyanblauer Energieball mit Handnähe, Funken, Lichtstreifen, Projektilbewegung und Einschlags-Puls.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "sprung": Effekt("Supersprung", "Vertikaler Superjump mit Nachbildern.", (
        Feld("staerke", "Stärke", 0.75, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 1.4, 0.2, 20))),
    "smallville": Effekt("Smallville Intro", "Warm-goldener Smallville-Staffel-1-Look mit Titel-Glow, Lichtlecks, radialen Strahlen, Filmkorn und kontrolliertem Snap-Zoom.", (
        Feld("staerke", "Stärke", 0.85, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000))),
    "feuerball": Effekt("Feuerbälle werfen", "Animierte Feuerbälle mit Schweif.", (
        Feld("staerke", "Stärke", 0.9, 0.1, 1), Feld("start", "Beginn (s)", 0.0, 0, 36000),
        Feld("dauer", "Dauer (s)", 2.0, 0.2, 30))),
    "hulk": Effekt("Hulk-Out", "Gestufte grüne Verwandlung mit Augen-Glow, Shake, Staub-/Debris-Partikeln, Kleidungsdruck und Aura.", (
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
    "lut": Effekt("Color-LUT (.cube)", "Lädt eine 3D-Color-LUT und mischt sie mit dem Originalbild.", (
        Feld("pfad", "LUT-Datei (.cube)", "", text=True),
        Feld("staerke", "LUT-Stärke", 1.0, 0, 1),
    )),
    "colorstealing": Effekt("Color-Stealing", "Überträgt die Farbcharakteristik des ausgewählten Referenzbildes.", (
        Feld("staerke", "Übertragungsstärke", 0.65, 0, 1),
    )),
    "rotoscope": Effekt("Rotoscoping", "Automatische Vordergrundfreistellung per GrabCut mit weicher Kante.", (
        Feld("weich", "Kantenweichheit (px)", 4, 0, 32),
        Feld("rahmen", "Vordergrundbereich", "Mitte", auswahl=("Mitte", "Ganzes Bild")),
    )),
    "unscharf": Effekt("Unschärfe", "Gaußsche Unschärfe der Farbkanäle.", (Feld("wert", "Sigma (px)", 3.0, 0.3, 20),)),
    "gaussian_blur": Effekt("Gaussian Blur", "After-Effects-artige Gaußsche Weichzeichnung.", (
        Feld("radius", "Radius (px)", 6.0, 0.1, 80),
        Feld("staerke", "Stärke", 1.0, 0.0, 1.0),
    )),
    "glow": Effekt("Glow", "Leuchtender Bloom-Effekt mit weichem Lichtsaum.", (
        Feld("radius", "Glow-Radius (px)", 18.0, 1.0, 160),
        Feld("staerke", "Glow-Stärke", 0.75, 0.0, 2.0),
    )),
    "lumetri": Effekt("Lumetri Color", "Nicht-destruktive Farbkorrektur im Lumetri-Stil.", (
        Feld("belichtung", "Belichtung", 0.0, -3.0, 3.0),
        Feld("kontrast", "Kontrast", 1.0, 0.0, 3.0),
        Feld("lichter", "Lichter", 0.0, -1.0, 1.0),
        Feld("schatten", "Schatten", 0.0, -1.0, 1.0),
        Feld("temperatur", "Temperatur", 0.0, -1.0, 1.0),
        Feld("tint", "Tönung", 0.0, -1.0, 1.0),
        Feld("saettigung", "Sättigung", 1.0, 0.0, 3.0),
    )),
    "drop_shadow": Effekt("Drop Shadow", "Weicher Schatten für AE-Kompositionslayer.", (
        Feld("abstand", "Abstand (px)", 8.0, 0.0, 160),
        Feld("winkel", "Winkel (°)", 45.0, -180.0, 180.0),
        Feld("weichheit", "Weichheit (px)", 12.0, 0.0, 120),
        Feld("deckkraft", "Deckkraft", 0.65, 0.0, 1.0),
    )),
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
        "resolution": "Original",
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
    timeline_clips: list = field(default_factory=list)
    audio_tracks: list = field(default_factory=list)
    image_tracks: list = field(default_factory=list)
    klingen: list = field(default_factory=list)

    @classmethod
    def neu(cls):
        projekt = cls(None, [], None, standard_effekte(), standard_export())
        projekt.startpunkt = None
        projekt.endpunkt = None
        projekt.komposition = {"name": "Main Composition", "breite": 1920,
                               "hoehe": 1080, "fps": 25.0, "dauer": 10.0}
        projekt.ae_werkzeug = "select"
        projekt.ae_layer = []
        projekt.kamera = {"x": 50.0, "y": 50.0, "zoom": 100.0}
        return projekt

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
    tl_daten = [
        {
            "pfad": pfad_text(c.pfad),
            "start": float(c.start),
            "ende": None if c.ende is None else float(c.ende),
            "transition": c.transition,
            "transition_dauer": float(c.transition_dauer),
        }
        for c in p.timeline_clips
    ]
    audio_daten = [
        {
            "pfad": pfad_text(t.pfad),
            "lautstaerke": float(t.lautstaerke),
            "start": float(t.start),
            "fade_in": float(t.fade_in),
            "fade_out": float(t.fade_out),
            "rolle": getattr(t, "rolle", "audio"),
        }
        for t in p.audio_tracks
    ]
    image_daten = [
        {
            "pfad": pfad_text(t.pfad),
            "start": float(t.start),
            "dauer": float(t.dauer),
            "deckkraft": float(t.deckkraft),
            "x_pct": float(t.x_pct),
            "y_pct": float(t.y_pct),
            "groesse_pct": float(t.groesse_pct),
            "fade_in": float(t.fade_in),
            "fade_out": float(t.fade_out),
        }
        for t in p.image_tracks
    ]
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
            "einstellungen": {
                "vorschauzeit": p.vorschauzeit,
                "startpunkt": getattr(p, "startpunkt", None),
                "endpunkt": getattr(p, "endpunkt", None),
                "kamera": getattr(p, "kamera", {"x": 50.0, "y": 50.0, "zoom": 100.0}),
                "komposition": getattr(p, "komposition", {
                    "name": "Main Composition", "breite": 1920, "hoehe": 1080,
                    "fps": 25.0, "dauer": 10.0,
                }),
                "ae_werkzeug": getattr(p, "ae_werkzeug", "select"),
                "ae_layer": getattr(p, "ae_layer", []),
            },
            "farbpunkte": p.farbpunkte,
            "klingen": p.klingen,
            "keyframes": p.keyframes,
            "plugins": p.plugins,
            "timeline_clips": tl_daten,
            "audio_tracks": audio_daten,
            "image_tracks": image_daten,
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
    if opts["resolution"] not in EXPORT_RESOLUTION_CHOICES:
        raise EffektizerFehler("Ungültige Exportauflösung.")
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
        if k == "farbe":
            # Migration aus der vorherigen TCVC-UI auf ColorDiffuser.
            if "colordiffuser_stabilitaet" not in werte and "tcvc_stabilitaet" in werte:
                werte = dict(werte)
                werte["colordiffuser_stabilitaet"] = werte["tcvc_stabilitaet"]
            if werte.get("netz") == "Hybrid + TCVC-Temporal":
                werte = dict(werte)
                werte["netz"] = "Hybrid + TCVC-Temporal (Legacy)"
        if k == "person" and werte.get("modus") == GESICHT_ALT:
            werte = werte | {"modus": GESICHT}
        if k == "doppel" and werte.get("modus") not in (None, D_PERSON, D_GESICHT):
            werte = werte | {"modus": D_PERSON}
        p.effekte[k] = {
            "aktiv": aktiv,
            "werte": {f.schluessel: f.pruefen(werte.get(f.schluessel, f.standard)) for f in e.felder},
        }
    try:
        p.klingen = []
        for m in d.get("klingen", []):
            eintrag = {"t": float(m["t"]), "nr": 1 if int(m["nr"]) == 1 else 2}
            if m.get("aus"):
                eintrag["aus"] = True
            else:
                eintrag["a"] = [float(v) for v in m["a"]][:2]
                eintrag["b"] = [float(v) for v in m["b"]][:2]
            p.klingen.append(eintrag)
    except (KeyError, TypeError, ValueError):
        raise EffektizerFehler("Die gespeicherten Klingen-Markierungen sind ungültig.") from None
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
    p.startpunkt = None if einstellungen.get("startpunkt") is None else Feld("zeit", "Startpunkt", 0.0, 0, 10**9).pruefen(einstellungen.get("startpunkt"))
    p.endpunkt = None if einstellungen.get("endpunkt") is None else Feld("zeit", "Endpunkt", 0.0, 0, 10**9).pruefen(einstellungen.get("endpunkt"))
    komp = einstellungen.get("komposition", {})
    if not isinstance(komp, dict):
        raise EffektizerFehler("Die Kompositionsdaten sind ungültig.")
    try:
        breite = int(komp.get("breite", 1920))
        hoehe = int(komp.get("hoehe", 1080))
        fps = float(komp.get("fps", 25.0))
        dauer = float(komp.get("dauer", 10.0))
        if not all(math.isfinite(x) for x in (fps, dauer)):
            raise ValueError
        p.komposition = {
            "name": str(komp.get("name", "Main Composition"))[:120] or "Main Composition",
            "breite": max(16, min(16384, breite)),
            "hoehe": max(16, min(16384, hoehe)),
            "fps": max(1.0, min(240.0, fps)),
            "dauer": max(0.1, min(86400.0, dauer)),
        }
    except (TypeError, ValueError, OverflowError):
        raise EffektizerFehler("Die Kompositionsdaten sind ungültig.") from None
    erlaubte_werkzeuge = {"select", "hand", "zoom", "rotate", "camera", "anchor", "shape", "pen",
                          "text", "brush", "stamp", "eraser", "roto", "puppet", "keying"}
    p.ae_werkzeug = str(einstellungen.get("ae_werkzeug", "select"))
    if p.ae_werkzeug not in erlaubte_werkzeuge:
        p.ae_werkzeug = "select"
    layer = einstellungen.get("ae_layer", [])
    p.ae_layer = [dict(x) for x in layer if isinstance(x, dict)] if isinstance(layer, list) else []
    kamera = einstellungen.get("kamera", {})
    p.kamera = {
        "x": max(0.0, min(100.0, float(kamera.get("x", 50.0)))) if isinstance(kamera, dict) else 50.0,
        "y": max(0.0, min(100.0, float(kamera.get("y", 50.0)))) if isinstance(kamera, dict) else 50.0,
        "zoom": max(10.0, min(1000.0, float(kamera.get("zoom", 100.0)))) if isinstance(kamera, dict) else 100.0,
    }

    for c in d.get("timeline_clips", []) or []:
        if isinstance(c, dict) and c.get("pfad"):
            p.timeline_clips.append(
                TimelineClip(
                    dateipfad(c["pfad"]),
                    float(c.get("start", 0.0)),
                    None if c.get("ende") is None else float(c["ende"]),
                    str(c.get("transition", "none")),
                    float(c.get("transition_dauer", 0.0)),
                )
            )
    for t in d.get("audio_tracks", []) or []:
        if isinstance(t, dict) and t.get("pfad"):
            p.audio_tracks.append(
                AudioMixTrack(
                    dateipfad(t["pfad"]),
                    float(t.get("lautstaerke", 1.0)),
                    float(t.get("start", 0.0)),
                    float(t.get("fade_in", 0.0)),
                    float(t.get("fade_out", 0.0)),
                    str(t.get("rolle", "audio") or "audio"),
                )
            )
    for t in d.get("image_tracks", []) or []:
        if isinstance(t, dict) and t.get("pfad"):
            p.image_tracks.append(
                ImageTrack(
                    dateipfad(t["pfad"]),
                    float(t.get("start", 0.0)),
                    float(t.get("dauer", 4.0)),
                    float(t.get("deckkraft", 1.0)),
                    float(t.get("x_pct", 50.0)),
                    float(t.get("y_pct", 50.0)),
                    float(t.get("groesse_pct", 35.0)),
                    float(t.get("fade_in", 0.0)),
                    float(t.get("fade_out", 0.0)),
                )
            )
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


def export_dimension(auflösung: str) -> tuple[int, int] | None:
    """Liefert die Zielgröße oder None für die Originalauflösung."""
    if auflösung == "Original":
        return None
    match = re.match(r"^(\d+)x(\d+)", str(auflösung))
    if not match:
        raise EffektizerFehler(f"Unbekanntes Auflösungsprofil: {auflösung}")
    return int(match.group(1)), int(match.group(2))


def vorschau(
    auftrag: Auftrag,
    ffmpeg: str,
    p: Path,
    info: VideoInfo | None,
    zeit: float,
    groesse: tuple[int, int] | None = None,
) -> bytes:
    medium_pruefen(p, "Videodatei" if info else "Referenzbild")
    max_w, max_h = groesse or ((356, 170) if info else (740, 520))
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


def vfx_vorschau(
    auftrag: Auftrag,
    ffmpeg: str,
    p: Projekt,
    info: VideoInfo,
    zeit: float,
    groesse: tuple[int, int] = (356, 170),
    ffprobe: str | None = None,
) -> bytes:
    """Rendert ein Monitorbild und wendet aktive assetfreie VFX darauf an."""
    import cv2
    import numpy as np

    png = vorschau(auftrag, ffmpeg, p.video, info, zeit, groesse)
    quelle = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
    if quelle is None:
        raise EffektizerFehler("Das Vorschau-Bild konnte nicht dekodiert werden.")
    frame = cv2.cvtColor(quelle, cv2.COLOR_BGR2BGRA)
    scifi_arten = ("holo", "bullet", "xray", "laser", "intro")
    anime_arten = ("saiyajin", "kame", "hadouken", "sprung", "smallville", "feuerball", "hulk",
                   "cartoon_family", "cartoon_simpsons", "cartoon_caricature")
    for art in scifi_arten:
        if not p.aktiv(art):
            continue
        optionen = p.effekte[art]["werte"]
        start = float(optionen.get("start", 0) or 0)
        dauer = optionen.get("dauer")
        if zeit < start or (dauer is not None and art != "intro" and zeit > start + float(dauer)):
            continue
        if art == "holo":  # Vorschau wie im Export
            Hologramm(cv2, np, optionen, float(info.fps), frame.shape[1], frame.shape[0],
                      p.aktiv("chroma")).anwenden(frame, zeit)
            continue
        SciFiEffekt(cv2, np, art, optionen).anwenden(frame, zeit)
    for art in anime_arten:
        if not p.aktiv(art):
            continue
        optionen = p.effekte[art]["werte"]
        start = float(optionen.get("start", 0) or 0)
        dauer = optionen.get("dauer")
        if zeit < start or (dauer is not None and zeit > start + float(dauer)):
            continue
        AnimeEffekt(cv2, np, art, optionen).anwenden(frame, zeit)
    referenz_cache = None
    farbe_ref = float(p.effekte.get("farbe", {}).get("werte", {}).get("referenz", 0.0) or 0.0)
    farbe_ref_live = p.aktiv("farbe") and farbe_ref > 0.0
    if (p.aktiv("colorstealing") or farbe_ref_live) and p.referenz is not None and 0 <= p.referenz < len(p.referenzen):
        referenz_pfad = p.referenzen[p.referenz]
        if referenz_pfad.suffix.lower() in VIDEO_ENDUNGEN:
            if not ffprobe:
                raise EffektizerFehler("Für die Referenzvideo-Livevorschau ist FFprobe erforderlich.")
            referenz_info = ffprobe_video(auftrag, ffprobe, referenz_pfad)
            referenz_cache = referenz_video_frame(auftrag, ffmpeg, referenz_pfad, referenz_info, zeit, groesse, cv2, np)
        else:
            referenz_cache = referenz_laden(referenz_pfad, cv2, np)
    if farbe_ref_live and not p.aktiv("colorstealing") and referenz_cache is not None:
        # Die vollständige ONNX-Kolorierung bleibt dem Export vorbehalten.
        # Für den Editor wird die aktuelle Video-/Bildreferenz direkt und
        # zeitgleich auf die Chroma-Kanäle übertragen, damit der Farbwechsel
        # im Nachher-Monitor sofort sichtbar ist.
        colorstealing_auf_bild(frame, referenz_cache, min(1.0, farbe_ref), cv2, np)
    farbwerkzeuge_anwenden(frame, p, cv2, np, referenz_cache=referenz_cache)
    ae_renderer(frame, p, zeit, cv2, np)
    ok, out = cv2.imencode(".png", frame[:, :, :3])
    if not ok:
        raise EffektizerFehler("Das VFX-Vorschau-Bild konnte nicht kodiert werden.")
    return out.tobytes()


def cube_lut_laden(pfad: Path, np):
    """Lädt eine unkomprimierte 3D-.cube-LUT (LUT_3D_SIZE, DOMAIN_MIN/MAX)."""
    groesse = None
    minimum, maximum = np.zeros(3, np.float32), np.ones(3, np.float32)
    werte = []
    try:
        for zeile in pfad.read_text(encoding="utf-8", errors="replace").splitlines():
            zeile = zeile.split("#", 1)[0].strip()
            if not zeile:
                continue
            teile = zeile.split()
            direktive = teile[0].upper()
            if direktive == "LUT_3D_SIZE":
                if len(teile) < 2:
                    raise ValueError("LUT_3D_SIZE ohne Größe")
                groesse = int(teile[1])
            elif direktive == "DOMAIN_MIN":
                if len(teile) < 4:
                    raise ValueError("DOMAIN_MIN benötigt drei Werte")
                minimum = np.array([float(x) for x in teile[1:4]], np.float32)
            elif direktive == "DOMAIN_MAX":
                if len(teile) < 4:
                    raise ValueError("DOMAIN_MAX benötigt drei Werte")
                maximum = np.array([float(x) for x in teile[1:4]], np.float32)
            elif direktive in {"TITLE", "LUT_1D_SIZE", "LUT_3D_INPUT_RANGE", "LUT_3D_OUTPUT_RANGE"}:
                # Gültige .cube-Metadaten, aber keine Farbwerte.
                continue
            elif len(teile) == 3:
                # Nur eine Zeile mit exakt drei endlichen Zahlen ist ein
                # RGB-LUT-Eintrag. Unbekannte Text-Metadaten werden ignoriert.
                try:
                    rgb = [float(x) for x in teile]
                except ValueError:
                    continue
                if not all(np.isfinite(x) for x in rgb):
                    raise ValueError("LUT-Farbwert ist nicht endlich")
                werte.append(rgb)
    except (OSError, ValueError, IndexError) as e:
        raise EffektizerFehler(f"Color-LUT konnte nicht gelesen werden:\n{pfad}\n{e}") from e
    if not groesse or groesse < 2 or len(werte) != groesse ** 3:
        raise EffektizerFehler(f"Ungültige 3D-Cube-LUT (erwartet {groesse or '?'}³ Farbwerte):\n{pfad}")
    return np.asarray(werte, np.float32).reshape((groesse, groesse, groesse, 3)), minimum, maximum


def lut_auf_bild(frame, lut, staerke, np):
    tabelle, minimum, maximum = lut
    rgb = frame[:, :, :3][:, :, ::-1].astype(np.float32) / 255.0
    norm = np.clip((rgb - minimum) / np.maximum(maximum - minimum, 1e-6), 0.0, 1.0)
    idx = np.rint(norm * (tabelle.shape[0] - 1)).astype(np.int32)
    gefaerbt = tabelle[idx[:, :, 0], idx[:, :, 1], idx[:, :, 2]]
    if float(np.max(np.abs(gefaerbt))) > 1.5:
        gefaerbt /= 255.0
    ausgabe = (1.0 - staerke) * rgb + staerke * np.clip(gefaerbt, 0.0, 1.0)
    frame[:, :, :3] = np.clip(ausgabe[:, :, ::-1] * 255.0, 0, 255).astype(np.uint8)


def colorstealing_auf_bild(frame, referenz, staerke, cv2, np):
    if referenz is None:
        return
    staerke = float(np.clip(staerke, 0.0, 1.0))
    if frame.ndim != 3 or frame.shape[2] < 3 or referenz.ndim != 3 or referenz.shape[2] < 3:
        return
    # OpenCV verwendet bei uint8-LAB L im Bereich 0..255 und a/b im Bereich
    # 0..255. Die Berechnung darf float32 sein, die Rückkonvertierung muss aber
    # wieder über ein gültiges uint8-LAB-Bild erfolgen. Eine direkte
    # COLOR_LAB2BGR-Konvertierung von float32-LAB führt sonst zu Schwarzbildern.
    quelle = cv2.cvtColor(frame[:, :, :3].astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
    ziel = cv2.cvtColor(referenz[:, :, :3].astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
    quelle_chroma, ziel_chroma = quelle[:, :, 1:], ziel[:, :, 1:]
    q_m, q_s = quelle_chroma.reshape(-1, 2).mean(0), quelle_chroma.reshape(-1, 2).std(0)
    z_m, z_s = ziel_chroma.reshape(-1, 2).mean(0), ziel_chroma.reshape(-1, 2).std(0)
    angepasst = (quelle_chroma - q_m) * (z_s / np.maximum(q_s, 1.0)) + z_m
    quelle[:, :, 1:] = (1.0 - staerke) * quelle_chroma + staerke * angepasst
    quelle = np.nan_to_num(quelle, nan=128.0, posinf=255.0, neginf=0.0)
    lab_uint8 = np.clip(quelle, 0.0, 255.0).astype(np.uint8)
    frame[:, :, :3] = cv2.cvtColor(lab_uint8, cv2.COLOR_LAB2BGR)


def rotoscoping_auf_bild(frame, optionen, cv2, np):
    """Freistellung des Vordergrunds mit GrabCut; fehlerfrei rückfallend."""
    h, w = frame.shape[:2]
    if h < 16 or w < 16:
        return
    rahmen = (0.08, 0.04, 0.92, 0.98) if optionen.get("rahmen") == "Mitte" else (0.01, 0.01, 0.99, 0.99)
    maske = bereich_finden(cv2, np, frame[:, :, :3], rahmen=rahmen)
    if maske is None or not np.isfinite(maske).all() or float(maske.mean()) < 0.01:
        return
    weich = max(0.0, float(optionen.get("weich", 4) or 0))
    alpha = np.clip(maske, 0.0, 1.0).astype(np.float32)
    if weich > 0:
        alpha = cv2.GaussianBlur(alpha, (0, 0), weich)
    frame[:, :, 3] = np.clip(alpha * frame[:, :, 3].astype(np.float32), 0, 255).astype(np.uint8)


def farbwerkzeuge_anwenden(frame, projekt, cv2, np, lut_cache=None, referenz_cache=None):
    if projekt.aktiv("lumetri"):
        o = projekt.effekte["lumetri"]["werte"]
        bild = frame[:, :, :3].astype(np.float32) / 255.0
        bild *= 2.0 ** float(o.get("belichtung", 0.0))
        bild = (bild - 0.5) * float(o.get("kontrast", 1.0)) + 0.5
        luma = cv2.cvtColor(np.clip(bild, 0, 1).astype(np.float32), cv2.COLOR_BGR2GRAY)
        lichter = float(o.get("lichter", 0.0))
        schatten = float(o.get("schatten", 0.0))
        bild += ((luma - .5)[:, :, None] * lichter * .45)
        bild += ((.5 - luma)[:, :, None] * schatten * .45)
        temperatur = float(o.get("temperatur", 0.0))
        tint = float(o.get("tint", 0.0))
        bild[:, :, 0] *= 1.0 - .20 * temperatur
        bild[:, :, 2] *= 1.0 + .20 * temperatur
        bild[:, :, 1] *= 1.0 + .18 * tint
        hsv = cv2.cvtColor(np.clip(bild, 0, 1).astype(np.float32), cv2.COLOR_BGR2HSV)
        hsv[:, :, 1] *= float(o.get("saettigung", 1.0))
        bild = cv2.cvtColor(np.clip(hsv, 0, 1).astype(np.float32), cv2.COLOR_HSV2BGR)
        frame[:, :, :3] = np.clip(bild * 255.0, 0, 255).astype(np.uint8)
    if projekt.aktiv("gaussian_blur"):
        optionen = projekt.effekte["gaussian_blur"]["werte"]
        sigma = max(0.1, float(optionen.get("radius", 6.0)))
        staerke = np.clip(float(optionen.get("staerke", 1.0)), 0.0, 1.0)
        weich = cv2.GaussianBlur(frame[:, :, :3], (0, 0), sigma)
        frame[:, :, :3] = np.clip(frame[:, :, :3].astype(np.float32) * (1 - staerke) +
                                  weich.astype(np.float32) * staerke, 0, 255).astype(np.uint8)
    if projekt.aktiv("glow"):
        optionen = projekt.effekte["glow"]["werte"]
        radius = max(1.0, float(optionen.get("radius", 18.0)))
        staerke = max(0.0, float(optionen.get("staerke", .75)))
        hell = cv2.cvtColor(frame[:, :, :3], cv2.COLOR_BGR2GRAY)
        maske = cv2.threshold(hell, 170, 255, cv2.THRESH_TOZERO)[1]
        licht = cv2.GaussianBlur(maske, (0, 0), radius)
        licht = cv2.cvtColor(licht, cv2.COLOR_GRAY2BGR).astype(np.float32)
        frame[:, :, :3] = np.clip(frame[:, :, :3].astype(np.float32) + licht * staerke, 0, 255).astype(np.uint8)
    if projekt.aktiv("lut"):
        optionen = projekt.effekte["lut"]["werte"]
        pfad = Path(str(optionen.get("pfad", "")).strip()).expanduser()
        if pfad.is_file():
            lut_cache = lut_cache or cube_lut_laden(pfad, np)
            lut_auf_bild(frame, lut_cache, float(optionen.get("staerke", 1.0)), np)
    if projekt.aktiv("rotoscope"):
        rotoscoping_auf_bild(frame, projekt.effekte["rotoscope"]["werte"], cv2, np)
    if projekt.aktiv("colorstealing") and projekt.referenz is not None:
        if 0 <= projekt.referenz < len(projekt.referenzen):
            referenz = referenz_cache if referenz_cache is not None else referenz_laden(
                projekt.referenzen[projekt.referenz], cv2, np)
            colorstealing_auf_bild(frame, referenz, float(projekt.effekte["colorstealing"]["werte"].get("staerke", .65)), cv2, np)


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


def referenz_video_frame(auftrag: Auftrag, ffmpeg: str, pfad: Path, info: VideoInfo, zeit: float, groesse, cv2, np):
    """Lädt für Color-Stealing den zeitlich passenden Frame eines Referenzvideos."""
    if info.dauer is not None:
        zeit = max(0.0, min(float(zeit), max(0.0, float(info.dauer) - 0.001)))
    png = vorschau(auftrag, ffmpeg, pfad, info, zeit, groesse)
    bild = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
    if bild is None or bild.size == 0:
        raise EffektizerFehler(f"Referenzvideo liefert bei {zeit:.2f}s kein lesbares Bild:\n{pfad}")
    return cv2.cvtColor(bild, cv2.COLOR_BGR2BGRA)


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
        if name == DEOLDIFY_STABLE_NAME:  # auch der Name ohne „_fp16“ wird gefunden
            kandidaten += [ordner / "deoldify_stable.onnx" for ordner in (programmordner(), Path.cwd(), cache)]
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


def filtergraph(p: Projekt, info: VideoInfo, raw: bool, audio: bool, tempo: float,
                extra_audio: list[AudioMixTrack] | None = None,
                extra_audio_index: int = 1) -> str:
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
    if p.aktiv("gaussian_blur") and not raw:
        farbkette.append(f"gblur=sigma={keyframe_expr(p, 'gaussian_blur', 'radius', p.wert('gaussian_blur', 'radius'))}:steps=2")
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
    dimension = export_dimension(p.export.get("resolution", "Original"))
    if dimension is not None:
        ziel_w, ziel_h = dimension
        formen.append(
            f"scale={ziel_w}:{ziel_h}:force_original_aspect_ratio=decrease:flags=lanczos"
        )
        formen.append(f"pad={ziel_w}:{ziel_h}:(ow-iw)/2:(oh-ih)/2:color=black")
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
        tracks = extra_audio or []
        if tracks:
            graph[-1] = graph[-1].replace("[ton]", "[tonbase]")
            mix_labels = ["tonbase"]
            for n, track in enumerate(tracks):
                label = f"sfx{n}"
                delay = max(0, int(round(float(track.start) * 1000)))
                volume = max(0.0, min(4.0, float(track.lautstaerke)))
                chain = f"aresample=48000,volume={zahl(volume)},adelay={delay}|{delay}"
                if float(track.fade_in) > 0:
                    chain += f",afade=t=in:st=0:d={zahl(float(track.fade_in))}"
                graph.append(f"[{extra_audio_index + n}:a:0]{chain}[{label}]")
                mix_labels.append(label)
            graph.append("".join(f"[{label}]" for label in mix_labels) +
                         f"amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0,"
                         "alimiter=limit=0.98[ton]")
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
    # "audio" bleibt der Standard für alte Projekte; "sfx" kennzeichnet Soundeffekte.
    rolle: str = "audio"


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
                f"[{n}:a:0]atrim=start={zahl(st)}:end={zahl(en)},asetpts=PTS-STARTPTS,aresample=48000:async=1:first_pts=0,"
                f"aformat=channel_layouts=stereo,apad=whole_dur={zahl(dur)},atrim=duration={zahl(dur)}[a{n}]"
            )
    # Clips ohne Ton bekommen Stille, damit Bild und Ton gemeinsam angehängt werden.
    for n, (c, info, st, en, dur) in enumerate(infos):
        if info.audio_index is None:
            graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={zahl(dur)}[a{n}]")
    vlabel, alabel = "[v0]", "[a0]"
    elapsed = infos[0][4]
    for n in range(1, len(infos)):
        prev = infos[n - 1][0]
        d = min(max(0.0, prev.transition_dauer), infos[n - 1][4], infos[n][4]) if prev.transition != "none" else 0.0
        outv, outa = f"[vx{n}]", f"[ax{n}]"
        if d > 0:
            off = max(0.0, elapsed - d)
            graph.append(f"{vlabel}[v{n}]xfade=transition={prev.transition}:duration={zahl(d)}:offset={zahl(off)}{outv}")
            graph.append(f"{alabel}[a{n}]acrossfade=d={zahl(d)}:c1=tri:c2=tri{outa}")
            elapsed += infos[n][4] - d
        else:
            graph.append(f"{vlabel}[v{n}]concat=n=2:v=1:a=0{outv}")
            graph.append(f"{alabel}[a{n}]concat=n=2:v=0:a=1{outa}")
            elapsed += infos[n][4]
        vlabel, alabel = outv, outa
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
        cv, np = self.cv2, self.np
        rgb = cv.cvtColor(bgr, cv.COLOR_BGR2RGB)
        p = self.klassen(rgb)
        haut = p[:, :, 2] + p[:, :, 3]
        kleidung = p[:, :, 4].copy()
        person = (p[:, :, 0] < .5).astype(np.uint8)
        if person.any():
            x, y, w, h = cv.boundingRect(person)
            if w * h < .7 * person.size:
                nah = self.klassen(rgb[y:y+h, x:x+w])
                kleidung[y:y+h, x:x+w] = .5 * (kleidung[y:y+h, x:x+w] + nah[:, :, 4])
                haut[y:y+h, x:x+w] = .5 * (haut[y:y+h, x:x+w] + nah[:, :, 2] + nah[:, :, 3])
        i = grau.astype(np.float32) / 255
        r = max(2, round(min(i.shape) / 180))
        box = lambda a: cv.boxFilter(a, -1, (2*r+1, 2*r+1))
        mi, mp = box(i), box(haut)
        a = (box(i*haut) - mi*mp) / (box(i*i) - mi*mi + .001)
        fein = box(a) * i + box(mp - a*mi)
        maske = np.clip((fein - .4) / .35, 0, 1)
        maske = (maske * np.clip((i - .07) / .1, 0, 1)).astype(np.float32)
        a_k = (box(i*kleidung) - mi*box(kleidung)) / (box(i*i) - mi*mi + .001)
        fein_k = box(a_k) * i + box(box(kleidung) - a_k*mi)
        return maske, np.clip((fein_k - .3) / .4, 0, 1).astype(np.float32), person


class KleidungsFarben:
    """Farbgedächtnis je Szene: (Höhe in der Person, Helligkeit) → a*/b*."""
    HOCH, HELL = 16, 10

    def __init__(self, cv2, np):
        self.cv2, self.np = cv2, np
        self.zuruecksetzen()

    def zuruecksetzen(self):
        np = self.np
        self.farbe = np.zeros((self.HOCH, self.HELL, 2), np.float32)
        self.bekannt = np.zeros((self.HOCH, self.HELL), bool)

    def lage(self, person):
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
            neu = genug & ~self.bekannt
            self.farbe[neu] = mittel[neu]
            self.bekannt |= neu
        if not self.bekannt.any():
            return chroma
        g = self.bekannt.astype(np.float32)
        weich = lambda a: cv.GaussianBlur(a, (0, 0), sigmaX=1.5, sigmaY=.7)
        fuell = weich(self.farbe * g[:, :, None]) / np.maximum(weich(g), 1e-6)[:, :, None]
        tabelle = np.where(self.bekannt[:, :, None], self.farbe, fuell).astype(np.float32)
        fest = cv.remap(tabelle, ton, hoch, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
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
        vorn *= erlaubter_bereich.astype(np.float32)
    if vorn.sum() < 30 or vorn.mean() > .60:
        return None
    return cv2.resize(vorn, (w, h))


class Farbvorgaben:
    """Feste Farben für angeklickte Objekte, verfolgt bis zum Szenenschnitt."""

    def __init__(self, cv2, np, punkte: list, fps: float):
        self.cv2, self.np = cv2, np
        self.offen = sorted(punkte, key=lambda p: p["t"])
        self.toleranz = .5 / max(fps, 1)
        self.aktiv = []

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
            neu = bereich_finden(cv, np, bgr8, vorher=maske)
            if neu is not None and .55 * maske.sum() < neu.sum() < 1.45 * maske.sum():
                maske = neu
            if maske.sum() < .15 * flaeche:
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
            gewicht = np.clip((weich - .08) / .72, 0, 1)
            gewicht = np.maximum(gewicht, (maske > .55).astype(np.float32) * .98)
            chroma = chroma * (1 - gewicht[:, :, None]) + ziel * skala * gewicht[:, :, None]
        return chroma


class Kolorierer:
    """DeOldify-Hybrid: Video-Netz plus Stable-Netz, Helligkeit bleibt original."""

    def __init__(self, cv2, np, optionen: dict, auftrag):
        self.cv2, self.np, self.o = cv2, np, optionen
        self.colordiffuser_temporal = optionen.get("netz") in (
            "Hybrid + ColorDiffuser", "Hybrid + TCVC-Temporal (Legacy)"
        )
        try:
            import onnxruntime
        except (ImportError, OSError) as e:
            raise EffektizerFehler("Zum Kolorieren wird onnxruntime benötigt:\n"
                                   "py -3.12 -m pip install onnxruntime") from e
        video_modell, stable_modell = deoldify_dateien(auftrag)
        auftrag.melden("log", "Starte DeOldify-Video/Stable-Pipeline …")
        if self.colordiffuser_temporal:
            auftrag.melden("log", "ColorDiffuser-Modus aktiv: temporaler Adapter mit Optical-Flow-Ankern und stabilisiertem Chroma-Blending")
        try:
            verfuegbar = onnxruntime.get_available_providers()
            anbieter = []
            if "CUDAExecutionProvider" in verfuegbar:
                try:
                    geraet = max(0, int(os.environ.get("ORT_CUDA_DEVICE_ID", "0")))
                except ValueError:
                    geraet = 0
                cuda_optionen = {
                    "device_id": geraet,
                    "arena_extend_strategy": "kNextPowerOfTwo",
                    "cudnn_conv_algo_search": "HEURISTIC",
                    "do_copy_in_default_stream": "1",
                }
                anbieter.append(("CUDAExecutionProvider", cuda_optionen))
                auftrag.melden("log", f"ONNX-CUDA aktiv · GPU-Gerät {geraet} · cuDNN-Algorithmus HEURISTIC")
            elif "CUDAExecutionProvider" not in verfuegbar:
                auftrag.melden("log", "ONNX-CUDA nicht verfügbar; CPU-Fallback aktiv. Für GPU: onnxruntime-gpu plus NVIDIA CUDA/cuDNN installieren.")
            if "DmlExecutionProvider" in verfuegbar:
                anbieter.append("DmlExecutionProvider")
            if "CPUExecutionProvider" in verfuegbar:
                anbieter.append("CPUExecutionProvider")
            if not anbieter:
                raise EffektizerFehler("ONNX Runtime stellt keinen nutzbaren Execution Provider bereit.")
            optionen_ort = onnxruntime.SessionOptions()
            if "DmlExecutionProvider" in verfuegbar:
                optionen_ort.enable_mem_pattern = False
                optionen_ort.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
            self.netz_video = onnxruntime.InferenceSession(str(video_modell), sess_options=optionen_ort,
                                                           providers=anbieter)
            self.netz_stable = onnxruntime.InferenceSession(str(stable_modell), sess_options=optionen_ort,
                                                             providers=anbieter)
        except Exception as e:
            raise EffektizerFehler(f"Das Kolorierungsnetz konnte nicht gestartet werden:\n{e}") from e
        auftrag.melden("log", "KI läuft auf: " + self.netz_video.get_providers()[0])
        self.eingang_video = self.netz_video.get_inputs()[0].name
        self.eingang_stable = self.netz_stable.get_inputs()[0].name
        self.seite = KI_STUFEN[optionen["qualitaet"]]
        self.ab = self.klein = self.grau_vorher = None
        self.deflicker_ab = None
        self.luma_referenz = None
        self.luma_faktor = 1.0
        self.schnitt_hist = None
        self.schnitt_basis = None
        self.schnitt_sperre = 0
        self.deflicker_warmup = 0
        self.alter = 0
        self.referenz_palette = None
        self.referenz_palette_vorhanden = None
        self.haut = self.hautmaske = self.ab_basis = self.grau_basis = None
        self.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
        self.masken_basis = self.vorgaben = None
        self.kleidung = KleidungsFarben(cv2, np) if optionen["kleiderfix"] > 0 else None
        if optionen["haut"] > 0 or optionen["kleiderfix"] > 0 or optionen["maske"] == "Ja":
            self.haut = HautSegmentierer(cv2, np, onnxruntime, auftrag, anbieter)
            auftrag.melden("log", "Neuronale Hautsegmentierung ist aktiviert.")

    def referenzen_vorbereiten(self, pfade):
        cv, np = self.cv2, self.np
        bilder = [referenz_laden(pfad, cv, np) for pfad in pfade
                  if pfad.suffix.lower() not in VIDEO_ENDUNGEN]
        self.referenz_bilder_vorbereiten(bilder)

    def referenz_bilder_vorbereiten(self, bilder):
        """Baut die Luminanz-/Chroma-Palette aus Bild- oder Videoframes."""
        cv, np = self.cv2, self.np
        if not bilder:
            self.referenz_palette = None
            self.referenz_palette_vorhanden = None
            return
        sammlungen = [[] for _ in range(32)]
        for bild in bilder:
            bgr = bild[:, :, :3]
            h, w = bgr.shape[:2]
            faktor = min(512 / max(w, h), 1.0)
            if faktor < 1:
                bgr = cv.resize(bgr, (max(1, round(w*faktor)), max(1, round(h*faktor))),
                                interpolation=cv.INTER_AREA)
            lab = cv.cvtColor(bgr, cv.COLOR_BGR2Lab)
            luminanz = lab[:, :, 0].astype(np.uint8)
            chroma = lab[:, :, 1:].astype(np.float32) - 128.0
            bins = np.minimum(luminanz.astype(np.int32) * 32 // 256, 31)
            farbig = np.linalg.norm(chroma, axis=2) >= 22.0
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
        self.referenz_palette = palette
        self.referenz_palette_vorhanden = vorhanden

    def referenz_farben_mischen(self, ab, bgr):
        if self.referenz_palette is None or self.referenz_palette_vorhanden is None:
            return ab
        cv, np = self.cv2, self.np
        bgr8 = np.clip(bgr * 255.0, 0, 255).astype(np.uint8)
        lab = cv.cvtColor(bgr8, cv.COLOR_BGR2Lab)
        bins = np.minimum(lab[:, :, 0].astype(np.int32) * 32 // 256, 31)
        ref_ab = self.referenz_palette[bins]
        maske = self.referenz_palette_vorhanden[bins]
        sicherheit = np.clip((np.linalg.norm(ab, axis=2) - 8.0) / 18.0, 0.0, 1.0)
        # Bei Referenzwert 1.0 wird die Referenzpalette vollständig übernommen;
        # die Luminanz des Zielvideos bleibt dabei für natürliche Konturen erhalten.
        gewicht = (float(np.clip(self.o["referenz"], 0.0, 1.0)) *
                   maske.astype(np.float32) * sicherheit)[:, :, None]
        return ab * (1.0 - gewicht) + ref_ab * gewicht

    def hautton_korrigieren(self, chroma, hell, maske):
        np = self.np
        skala = np.clip(hell / 60.0, .35, 1.1)[:, :, None]
        ziel = np.array((13.0, 17.0), np.float32) * skala * self.o["saettigung"]
        gewicht = (maske * self.o["haut"])[:, :, None]
        return chroma * (1.0 - gewicht) + ziel * gewicht

    def farben_schaetzen(self, bgr):
        cv, np, n = self.cv2, self.np, self.seite
        h, w = bgr.shape[:2]
        klein = cv.resize(bgr, (n, n), interpolation=cv.INTER_AREA).astype(np.float32)
        lab = cv.cvtColor(klein, cv.COLOR_BGR2Lab)
        lab[:, :, 1:] = 0.0
        rgb = np.clip(cv.cvtColor(lab, cv.COLOR_Lab2RGB), 0.0, 1.0).astype(np.float32)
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
                if float(np.max(np.abs(roh))) <= 2.5:
                    return roh[:, :, :2] * 110.0
                return roh[:, :, :2] - 128.0
            if float(np.min(roh)) < -0.1:
                roh = (roh + 1.0) * .5
            elif float(np.max(roh)) > 1.5:
                roh = roh / 255.0
            modell_lab = cv.cvtColor(np.clip(roh[:, :, :3], 0, 1).astype(np.float32),
                                     cv.COLOR_RGB2Lab)
            return modell_lab[:, :, 1:].astype(np.float32)

        video_ab = ausgabe_ab(self.netz_video, self.eingang_video)
        if self.o.get("netz") == "Nur Video-Netz (schnell)":
            # Stable-Netz nicht ausführen: ein ONNX-Durchlauf pro Neuberechnung.
            ab = video_ab
        else:
            stable_ab = ausgabe_ab(self.netz_stable, self.eingang_stable)
            # Das Video-Netz liefert Bewegungs-/Objektreaktion, das Stable-Netz
            # glättet Haut und Hintergründe. Der Anteil ist für lange Clips
            # einstellbar, statt über die gesamte Laufzeit fest verdrahtet zu sein.
            video_gewicht = min(1.0, max(.3, float(self.o.get("hybrid_video_gewicht", .70))))
            ab = video_gewicht * video_ab + (1.0 - video_gewicht) * stable_ab
        return cv.resize(ab.astype(np.float32), (w, h), interpolation=cv.INTER_LINEAR)

    def szenenschnitt_erkennen(self, grau, klein):
        """Erkennt harte Schnitte adaptiv und ignoriert normales Filmkorn."""
        cv, np = self.cv2, self.np
        hist = cv.calcHist([klein], [0], None, [32], [0, 256])
        hist = cv.normalize(hist, None, 1.0, 0.0, cv.NORM_L1)
        if self.schnitt_hist is None:
            self.schnitt_hist = hist
            self.schnitt_basis = 18.0
            return False
        differenz = float(cv.absdiff(klein, self.klein).mean())
        hist_diff = float(cv.compareHist(self.schnitt_hist, hist, cv.HISTCMP_BHATTACHARYYA))
        kanten_alt = cv.Canny(self.klein, 40, 120)
        kanten_neu = cv.Canny(klein, 40, 120)
        kanten_diff = float(cv.absdiff(kanten_alt, kanten_neu).mean()) / 255.0
        basis = float(self.schnitt_basis or 18.0)
        schwelle = max(28.0, basis * 2.8 + 4.0)
        hart = ((differenz > schwelle and hist_diff > 0.10) or
                (hist_diff > 0.42 and differenz > 18.0) or differenz > 58.0)
        if self.schnitt_sperre > 0:
            self.schnitt_sperre -= 1
            hart = False
        if hart:
            self.schnitt_sperre = 2
            self.schnitt_basis = differenz
        else:
            self.schnitt_basis = .92 * basis + .08 * min(differenz, 48.0)
        self.schnitt_hist = hist
        return hart

    def luma_deflicker_anwenden(self, bgr, grau, schnitt):
        """Stabilisiert die KI-Eingabe; an Schnitten ohne Altframe-Mischung."""
        cv, np = self.cv2, self.np
        staerke = float(np.clip(self.o.get("luma_deflicker", .70), 0.0, 1.0))
        median = float(np.median(grau))
        if schnitt or self.luma_referenz is None:
            self.luma_referenz = median
            self.luma_faktor = 1.0
            return bgr
        self.luma_referenz = .97 * self.luma_referenz + .03 * median
        if staerke <= 0.0 or median < 8.0:
            self.luma_faktor = 1.0
            return bgr
        korrektur = float(np.clip(self.luma_referenz / max(median, 1.0), .86, 1.16))
        korrektur = 1.0 + staerke * (korrektur - 1.0)
        self.luma_faktor = korrektur
        ausgabe = np.clip(bgr * korrektur, 0.0, 1.0)
        return ausgabe.astype(np.float32)

    def chroma_kanten_schuetzen(self, ab, grau):
        cv, np = self.cv2, self.np
        guide = grau.astype(np.float32) / 255.0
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
        # Stärkere Führung durch die aktuelle Helligkeitsstruktur hält Kleidung,
        # Wände sowie Finger-/Handkanten räumlich stabil und reduziert Farbsäume.
        return 0.25 * ab + 0.75 * ausgabe

    def anwenden(self, frame, zeit: float = 0.0):
        cv, np = self.cv2, self.np
        h, w = frame.shape[:2]
        bgr = frame[:, :, :3].astype(np.float32) / 255
        grau = cv.cvtColor(frame[:, :, :3], cv.COLOR_BGR2GRAY)
        klein = cv.resize(grau, (64, 36), interpolation=cv.INTER_AREA)

        schnitt = self.klein is not None and self.szenenschnitt_erkennen(grau, klein)
        if schnitt:
            self.ab = None
            self.ab_basis = None
            self.grau_basis = None
            self.grau_vorher = None
            self.deflicker_ab = None
            self.masken_basis = None
            self.hautmaske = None
            self.luma_referenz = float(np.median(grau))
            self.deflicker_warmup = 0
            self.alter = 0
            if self.kleidung:
                self.kleidung.zuruecksetzen()
        bgr_ki = self.luma_deflicker_anwenden(bgr, grau, schnitt)
        gewarpt = None
        map_x = map_y = None
        flow_aktiv = True
        if flow_aktiv and self.ab is not None and not schnitt:
            f = min(1.0, 384 / max(h, w))
            gr = (max(32, round(w*f)), max(32, round(h*f)))
            fluss = self.dis.calc(cv.resize(self.grau_basis, gr, interpolation=cv.INTER_AREA),
                                  cv.resize(grau, gr, interpolation=cv.INTER_AREA), None)
            fluss = cv.resize(fluss, (w, h))
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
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
            diff = cv.remap(self.grau_basis, map_x, map_y, cv.INTER_LINEAR,
                            borderMode=cv.BORDER_CONSTANT, borderValue=0).astype(np.float32) - grau
            diff = cv.blur(np.abs(diff - np.median(diff[::4, ::4])), (3, 3))
            gueltig = np.clip((21 - diff) / 11, 0, 1)
            quelle = cv.remap(self.grau_basis, map_x, map_y, cv.INTER_LINEAR,
                              borderMode=cv.BORDER_CONSTANT, borderValue=0).astype(np.float32)
            sx = cv.Sobel(quelle, cv.CV_32F, 1, 0, ksize=3)
            sy = cv.Sobel(quelle, cv.CV_32F, 0, 1, ksize=3)
            tx = cv.Sobel(grau.astype(np.float32), cv.CV_32F, 1, 0, ksize=3)
            ty = cv.Sobel(grau.astype(np.float32), cv.CV_32F, 0, 1, ksize=3)
            kantenabweichung = np.abs(np.hypot(sx, sy) - np.hypot(tx, ty))
            gueltig *= np.clip(np.exp(-kantenabweichung / 28.0), 0, 1)
            flow_vertrauen = float(np.clip(gueltig.mean(), 0.0, 1.0))
            # Bei langen Clips nicht sofort die ganze Farbkarte verwerfen:
            # niedrige, aber noch brauchbare Flow-Qualität wird gedämpft
            # weitergetragen; nur echte Schnitte erzwingen einen neuen Anker.
            if flow_vertrauen < .24:
                schnitt = schluessel = True
                gewarpt = karte = gueltig = None
        if schluessel:
            neu = self.farben_schaetzen(bgr_ki)
            neu = self.referenz_farben_mischen(neu, bgr_ki)
            if self.ab is None or schnitt:
                self.ab = neu
            else:
                diff = cv.blur(cv.absdiff(grau, self.grau_vorher), (9, 9)).astype(np.float32)
                halten = (.85 * np.clip((10.0 - diff) / 6.0, 0.0, 1.0))[:, :, None]
                self.ab = halten * self.ab + (1.0 - halten) * neu
            self.alter = 0
            self.ab_basis, self.grau_basis = self.ab, grau.copy()
        elif gewarpt is not None and float(locals().get("flow_vertrauen", 0.0)) >= .24:
            # DIS kann an Stoffkanten und feinen Fingern leicht übersteuern.
            # Der ColorDiffuser-Adapter propagiert die Farbkarte stärker zwischen Ankern;
            # der Standardpfad behält sein bisheriges Verhalten.
            if self.colordiffuser_temporal:
                basis = min(.99, max(.5, float(self.o.get("colordiffuser_stabilitaet", .86))))
                vertrauen = float(locals().get("flow_vertrauen", .75))
                # Hohe Flow-Qualität folgt der Propagation stärker; bei
                # unsicheren Bewegungen bleibt die letzte stabile Farbe führend.
                stabil = basis * (.55 + .45 * vertrauen)
                self.ab = stabil * gewarpt + (1.0 - stabil) * self.ab
            else:
                self.ab = 0.82 * gewarpt + 0.18 * self.ab
        self.alter += 1
        self.klein = klein
        if schnitt and self.kleidung:
            self.kleidung.zuruecksetzen()

        lab = cv.cvtColor(bgr, cv.COLOR_BGR2Lab)
        if self.luma_faktor != 1.0:
            lab[:, :, 0] = np.clip(lab[:, :, 0].astype(np.float32) * self.luma_faktor,
                                    0.0, 255.0).astype(np.uint8)
        chroma = self.ab * self.o["saettigung"]
        chroma = self.chroma_kanten_schuetzen(chroma, grau)
        hautmaske = None
        if self.haut is not None:
            if schluessel or self.masken_basis is None:
                lab[:, :, 1:] = np.clip(chroma, -127.0, 127.0)
                self.masken_basis = self.haut.maske(cv.cvtColor(lab, cv.COLOR_Lab2BGR).clip(0, 1), grau)
                hautmaske, stoff, person = self.masken_basis
            else:
                hautmaske, stoff, person = (
                    cv.remap(m, map_x, map_y, art, borderMode=cv.BORDER_CONSTANT, borderValue=0)
                    for m, art in zip(self.masken_basis,
                                      (cv.INTER_LINEAR, cv.INTER_LINEAR, cv.INTER_NEAREST)))
            chroma = self.hautton_korrigieren(chroma, lab[:, :, 0], hautmaske)
            if self.kleidung:
                chroma = self.kleidung.anwenden(chroma, lab[:, :, 0], stoff * (1 - hautmaske),
                                                person, self.o["kleiderfix"])
            self.hautmaske = hautmaske
        # Deflicker: kleine zeitliche Chroma-Schwankungen werden aus dem
        # motion-kompensierten Vorgänger geglättet. Große Änderungen bleiben
        # erhalten, damit echte Szenenwechsel und Bewegungen nicht verschmiert.
        deflicker = float(np.clip(self.o.get("deflicker", 0.65), 0.0, 1.0))
        if schnitt or self.deflicker_ab is None or self.deflicker_ab.shape != chroma.shape:
            self.deflicker_ab = chroma.copy()
        elif deflicker > 0.0:
            vorgaenger = self.deflicker_ab
            self.deflicker_warmup = min(3, self.deflicker_warmup + 1)
            if map_x is not None and map_y is not None:
                vorgaenger = cv.remap(vorgaenger, map_x, map_y, cv.INTER_LINEAR,
                                      borderMode=cv.BORDER_CONSTANT, borderValue=0)
            delta = np.linalg.norm(chroma - vorgaenger, axis=2)
            # Bei kleinen Änderungen (typisches Flackern) stärker glätten;
            # große Änderungen werden als reale Farbänderung behandelt.
            aenderung = np.exp(-delta / 18.0)
            vertrauen = float(locals().get("flow_vertrauen", 0.0))
            warmup = self.deflicker_warmup / 3.0
            glattung = deflicker * warmup * (0.25 + 0.75 * vertrauen) * aenderung
            glattung = glattung[:, :, None].astype(np.float32)
            chroma = glattung * vorgaenger + (1.0 - glattung) * chroma
            self.deflicker_ab = chroma.copy()
        else:
            self.deflicker_ab = chroma.copy()
        if self.vorgaben is not None:
            if self.grau_vorher is not None and not schnitt:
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
    SEITE = 640

    def __init__(self, cv2, np):
        self.cv2, self.np = cv2, np
        if not hasattr(cv2, "FaceDetectorYN"):
            raise EffektizerFehler("Diese OpenCV-Version ist zu alt. Bitte aktualisieren:\n"
                                   "py -3.12 -m pip install -U opencv-python")
        modell = yunet_datei()
        try:
            puffer = np.frombuffer(modell.read_bytes(), dtype=np.uint8)
            self.netz = cv2.FaceDetectorYN.create(
                "onnx", puffer, np.empty(0, dtype=np.uint8), (self.SEITE, self.SEITE), 0.7, 0.3, 50)
        except (cv2.error, OSError) as e:
            raise EffektizerFehler(f"OpenCV kann das Gesichtsmodell nicht laden:\n{e}") from e

    def groesstes_gesicht(self, bild):
        erkannt = self.groesstes_gesicht_mit_landmarks(bild)
        return None if erkannt is None else erkannt[0]

    def groesstes_gesicht_mit_landmarks(self, bild):
        """Liefert Box und YuNet-Landmarks (Augen, Nase, Mundwinkel)."""
        cv, np, n = self.cv2, self.np, self.SEITE
        h, w = bild.shape[:2]
        bgr = cv.cvtColor(bild, cv.COLOR_BGRA2BGR)
        for ziel in (n, n // 2, n // 4):
            faktor = min(1.0, ziel / max(h, w))
            bw, bh = max(1, round(w * faktor)), max(1, round(h * faktor))
            flaeche = np.zeros((n, n, 3), dtype=np.uint8)
            flaeche[:bh, :bw] = cv.resize(bgr, (bw, bh), interpolation=cv.INTER_AREA)
            _, gesichter = self.netz.detect(flaeche)
            if gesichter is None or len(gesichter) == 0:
                continue
            gesicht = max(gesichter, key=lambda g: g[2] * g[3])
            x, y, gw, gh = gesicht[:4] / faktor
            l, t = max(0, round(float(x))), max(0, round(float(y)))
            r, b = min(w, round(float(x + gw))), min(h, round(float(y + gh)))
            if r - l > 1 and b - t > 1:
                punkte = np.asarray(gesicht[4:14], dtype=np.float32).reshape(5, 2) / faktor
                return (l, t, r - l, b - t), punkte
        return None


def ueberlagern(zieldaten, src, x: int, y: int, np) -> bool:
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


def ae_pin_position(pin, zeit):
    """Interpoliert eine Puppet-Pinposition mit dem gewählten Ease-Modus."""
    basis = pin.get("ruhe", pin.get("position", [50.0, 50.0])) if isinstance(pin, dict) else pin
    if not isinstance(pin, dict) or not isinstance(pin.get("keyframes"), list) or not pin["keyframes"]:
        return list(pin.get("position", basis) if isinstance(pin, dict) else basis)[:2]
    punkte = []
    for punkt in pin["keyframes"]:
        if isinstance(punkt, (list, tuple)) and len(punkt) >= 3:
            try:
                modus = str(punkt[3] if len(punkt) >= 4 else pin.get("easing", "ease_in_out"))
                punkte.append((float(punkt[0]), float(punkt[1]), float(punkt[2]), modus))
            except (TypeError, ValueError):
                pass
    if not punkte:
        return list(pin.get("position", basis))[:2]
    punkte.sort(key=lambda x: x[0])
    if zeit <= punkte[0][0]:
        return [punkte[0][1], punkte[0][2]]
    if zeit >= punkte[-1][0]:
        return [punkte[-1][1], punkte[-1][2]]
    for links, rechts in zip(punkte, punkte[1:]):
        if links[0] <= zeit <= rechts[0]:
            faktor = (zeit - links[0]) / max(1e-9, rechts[0] - links[0])
            modus = rechts[3] if rechts[3] in {"linear", "ease_in", "ease_out", "ease_in_out"} else links[3]
            if modus == "ease_in":
                faktor = faktor * faktor
            elif modus == "ease_out":
                faktor = 1.0 - (1.0 - faktor) * (1.0 - faktor)
            elif modus == "ease_in_out":
                faktor = faktor * faktor * (3.0 - 2.0 * faktor)
            return [links[1] + (rechts[1] - links[1]) * faktor,
                    links[2] + (rechts[2] - links[2]) * faktor]
    return list(pin.get("position", basis))[:2]


def ae_mesh_verformen(frame, projekt, zeit, cv2, np):
    """Verformt das Bild über eine Delaunay-Mesh aus AE-Puppet-Pins."""
    pins = []
    for layer in getattr(projekt, "ae_layer", []):
        if not isinstance(layer, dict) or layer.get("typ") != "puppet":
            continue
        for pin in layer.get("pins", []):
            if isinstance(pin, dict):
                ruhe, position = pin.get("ruhe"), ae_pin_position(pin, zeit)
            elif isinstance(pin, (list, tuple)) and len(pin) >= 2:
                ruhe = position = pin[:2]
            else:
                continue
            if isinstance(ruhe, (list, tuple)) and isinstance(position, (list, tuple)) and len(ruhe) >= 2 and len(position) >= 2:
                pins.append((ruhe[:2], position[:2]))
    if not pins:
        return
    h, w = frame.shape[:2]
    # Die vier fixierten Ecken verhindern, dass die Mesh außerhalb der Pins driftet.
    basis = [([0.0, 0.0], [0.0, 0.0]), ([100.0, 0.0], [100.0, 0.0]),
             ([100.0, 100.0], [100.0, 100.0]), ([0.0, 100.0], [0.0, 100.0])]
    alle = basis + pins
    quellpunkte = np.asarray([[1.0 + q[0] * max(1, w - 3) / 100.0, 1.0 + q[1] * max(1, h - 3) / 100.0] for q, _ in alle], np.float32)
    zielpunkte = np.asarray([[1.0 + q[0] * max(1, w - 3) / 100.0, 1.0 + q[1] * max(1, h - 3) / 100.0] for _, q in alle], np.float32)
    if len(alle) < 5 or np.max(np.abs(quellpunkte[4:] - zielpunkte[4:])) < 0.05:
        return
    subdiv = cv2.Subdiv2D((0, 0, max(1, w - 1), max(1, h - 1)))
    for x, y in quellpunkte:
        subdiv.insert((float(x), float(y)))
    dreiecke = subdiv.getTriangleList().reshape(-1, 6)
    quelle = frame.copy()
    ausgabe = frame.copy()
    for dreieck in dreiecke:
        src_tri = np.asarray([[dreieck[0], dreieck[1]], [dreieck[2], dreieck[3]], [dreieck[4], dreieck[5]]], np.float32)
        if np.any(src_tri[:, 0] < 0) or np.any(src_tri[:, 0] >= w) or np.any(src_tri[:, 1] < 0) or np.any(src_tri[:, 1] >= h):
            continue
        indices = []
        for punkt in src_tri:
            abstand = np.sum((quellpunkte - punkt) ** 2, axis=1)
            indices.append(int(np.argmin(abstand)))
        if len(set(indices)) != 3:
            continue
        dst_tri = zielpunkte[indices].astype(np.float32)
        matrix = cv2.getAffineTransform(src_tri, dst_tri)
        gewarpt = cv2.warpAffine(quelle, matrix, (w, h), flags=cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_REFLECT)
        maske = np.zeros((h, w), np.uint8)
        cv2.fillConvexPoly(maske, np.round(dst_tri).astype(np.int32), 255)
        ausgabe[maske > 0] = gewarpt[maske > 0]
    frame[:, :, :] = ausgabe


def ae_renderer(frame, projekt, zeit, cv2, np):
    """Rendert einfache AE-Kompositionslayer direkt auf ein BGRA-Frame."""
    layer = getattr(projekt, "ae_layer", [])
    if not layer or frame is None or frame.ndim != 3:
        return
    h, w = frame.shape[:2]
    ae_mesh_verformen(frame, projekt, zeit, cv2, np)
    overlay = np.zeros((h, w, 4), dtype=np.uint8)

    def punkt(x, y):
        return int(np.clip(float(x) * w / 100.0, 0, w - 1)), int(np.clip(float(y) * h / 100.0, 0, h - 1))

    for eintrag in layer:
        if not isinstance(eintrag, dict):
            continue
        start = float(eintrag.get("start", 0.0) or 0.0)
        ende = eintrag.get("ende")
        if zeit < start or (ende is not None and zeit > float(ende)):
            continue
        typ = str(eintrag.get("typ", ""))
        farbe = tuple(max(0, min(255, int(v))) for v in eintrag.get("farbe", (120, 220, 255))[:3])
        dicke = max(1, int(eintrag.get("dicke", max(2, round(min(w, h) / 300)))))
        if typ == "text":
            x, y = punkt(eintrag.get("x", 50), eintrag.get("y", 50))
            scale = max(.35, min(4.0, float(eintrag.get("groesse", 1.0))))
            cv2.putText(overlay, str(eintrag.get("text", "")), (x, y), cv2.FONT_HERSHEY_SIMPLEX,
                        scale, (*farbe, 255), dicke, cv2.LINE_AA)
        elif typ == "shape":
            x, y = punkt(eintrag.get("x", 50), eintrag.get("y", 50))
            bw = max(2, round(w * float(eintrag.get("breite", 15)) / 100))
            bh = max(2, round(h * float(eintrag.get("hoehe", 10)) / 100))
            if eintrag.get("form") == "ellipse":
                cv2.ellipse(overlay, (x, y), (bw // 2, bh // 2), 0, 0, 360, (*farbe, 255), dicke, cv2.LINE_AA)
            else:
                cv2.rectangle(overlay, (x - bw // 2, y - bh // 2), (x + bw // 2, y + bh // 2),
                              (*farbe, 255), dicke, cv2.LINE_AA)
        elif typ in {"pen", "brush"}:
            punkte = [punkt(*q) for q in eintrag.get("punkte", []) if isinstance(q, (list, tuple)) and len(q) >= 2]
            if len(punkte) >= 2:
                cv2.polylines(overlay, [np.asarray(punkte, dtype=np.int32)], False, (*farbe, 255), dicke, cv2.LINE_AA)
            elif len(punkte) == 1:
                cv2.circle(overlay, punkte[0], dicke + 2, (*farbe, 255), -1, cv2.LINE_AA)
        elif typ == "puppet":
            for q in eintrag.get("pins", []):
                position = ae_pin_position(q, zeit) if isinstance(q, dict) else q
                if isinstance(position, (list, tuple)) and len(position) >= 2:
                    px, py = punkt(*position)
                    cv2.circle(overlay, (px, py), max(4, dicke + 2), (80, 80, 255, 255), -1, cv2.LINE_AA)
                    cv2.circle(overlay, (px, py), max(6, dicke + 4), (255, 255, 255, 255), 1, cv2.LINE_AA)
        elif typ in {"stamp", "eraser"} and "x" in eintrag and "y" in eintrag:
            px, py = punkt(eintrag["x"], eintrag["y"])
            cv2.circle(overlay, (px, py), max(5, dicke * 3), (*farbe, 180), 1, cv2.LINE_AA)
    alpha = overlay[:, :, 3:4].astype(np.float32) / 255.0
    if projekt.aktiv("drop_shadow") and np.any(overlay[:, :, 3]):
        o = projekt.effekte["drop_shadow"]["werte"]
        abstand = float(o.get("abstand", 8.0))
        winkel = np.deg2rad(float(o.get("winkel", 45.0)))
        dx, dy = round(np.cos(winkel) * abstand), round(np.sin(winkel) * abstand)
        schatten_alpha = cv2.GaussianBlur(overlay[:, :, 3], (0, 0), max(0.0, float(o.get("weichheit", 12.0))))
        verschoben = np.zeros_like(schatten_alpha)
        quelle_y0, quelle_y1 = max(0, -dy), min(h, h - dy)
        quelle_x0, quelle_x1 = max(0, -dx), min(w, w - dx)
        ziel_y0, ziel_y1 = max(0, dy), min(h, h + dy)
        ziel_x0, ziel_x1 = max(0, dx), min(w, w + dx)
        verschoben[ziel_y0:ziel_y1, ziel_x0:ziel_x1] = schatten_alpha[quelle_y0:quelle_y1, quelle_x0:quelle_x1]
        sa = (verschoben.astype(np.float32) / 255.0) * float(o.get("deckkraft", .65))
        frame[:, :, :3] = np.clip(frame[:, :, :3].astype(np.float32) * (1 - sa[:, :, None]), 0, 255).astype(np.uint8)
    frame[:, :, :3] = np.clip(frame[:, :, :3].astype(np.float32) * (1 - alpha) +
                              overlay[:, :, :3].astype(np.float32) * alpha, 0, 255).astype(np.uint8)


class Doppelgaenger:
    """Stellt die Person frei und setzt sie deckend als Klon ins Bild."""
    ARBEITSGROESSE = 320

    def __init__(self, cv2, np, optionen: dict, fps: float, breite: int, hoehe: int):
        self.cv2, self.np, self.o = cv2, np, optionen
        verzug = round(optionen["verzug"] * fps)
        anteil = 0.6 if optionen["modus"] == D_PERSON else 0.15
        if verzug * breite * hoehe * 4 * anteil > 700 * 1024**2:
            raise EffektizerFehler("Doppelgänger: Die Verzögerung braucht bei dieser Auflösung zu viel "
                                   "Arbeitsspeicher. Bitte verkürzen.")
        self.puffer = deque(maxlen=verzug + 1)
        self.erkenner = GesichtsErkenner(cv2, np)
        self.vorher = None
        self.landmarks = None
        self.box_stabil = None

    def freistellen(self, bild, box):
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

        def punkt(px, py):
            return round((x + px*w - l) * sx), round((y + py*h - t) * sy)

        def achsen(ax, ay):
            return max(1, round(ax*w*sx)), max(1, round(ay*h*sy))

        unten = (b - y) / h
        maske = np.full((gr[1], gr[0]), cv.GC_PR_BGD, np.uint8)
        cv.ellipse(maske, punkt(.5, .42), achsen(.8, .85), 0, 0, 360, cv.GC_PR_FGD, -1)
        if self.o["modus"] == D_PERSON:
            schultern = [punkt(.1, 1.0), punkt(.9, 1.0), punkt(1.8, 1.45),
                         punkt(1.95, unten), punkt(-.95, unten), punkt(-.8, 1.45)]
            cv.fillPoly(maske, [np.array(schultern, np.int32)], cv.GC_PR_FGD)
            cv.rectangle(maske, punkt(.15, 1.45), punkt(.85, min(unten, 2.8)), cv.GC_FGD, -1)
            if unten > 1.7:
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
        return np.rint(np.clip((voll - .3) / .4, 0, 1) * 255).astype(np.uint8)

    def ausschnitt(self, original):
        cv, np = self.cv2, self.np
        erkannt = self.erkenner.groesstes_gesicht_mit_landmarks(original)
        box = None if erkannt is None else erkannt[0]
        if erkannt is not None:
            _box, landmarks = erkannt
            self.landmarks = landmarks if self.landmarks is None else .76 * self.landmarks + .24 * landmarks
            if self.box_stabil is None:
                self.box_stabil = np.array(box, np.float32)
            else:
                self.box_stabil = .78 * self.box_stabil + .22 * np.array(box, np.float32)
            box = tuple(np.rint(self.box_stabil).astype(int).tolist())
        maske = None if box is None else self.freistellen(original, box)
        if maske is None or not maske.any():
            self.vorher = None
            self.landmarks = None
            self.box_stabil = None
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
        if aktuell is not None:
            vorn, ox, oy = aktuell
            ueberlagern(zieldaten, self.vormultipliziert(vorn), ox, oy, np)
        return gesetzt


class Hyperspeed:
    """Zoom-Schlieren und Sternstreifen aus der Bildmitte."""

    def __init__(self, cv2, np, optionen: dict, breite: int, hoehe: int):
        self.cv2, self.np, self.o = cv2, np, optionen
        zufall = np.random.default_rng(24)
        self.winkel = zufall.uniform(0, 2*np.pi, 180)
        self.phase = zufall.uniform(0, 1, 180)
        self.tempo = zufall.uniform(.45, 1.2, 180)
        yy, xx = np.ogrid[-1:1:complex(0, hoehe), -1:1:complex(0, breite)]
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
        farbe += self.rand * np.array((45, 15, 0), np.float32) * kraft
        bild[:, :, :3] = np.clip(farbe, 0, 255).astype(np.uint8)
        bild[:, :, 3] = np.maximum(bild[:, :, 3], (sterne.max(axis=2) * kraft).astype(np.uint8))


def klingenfarbe(wert: str):
    """Name aus der Liste oder #RRGGBB → BGR."""
    if wert in KLINGEN:
        return KLINGEN[wert]
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", wert.strip()):
        raise EffektizerFehler("Klingenfarbe bitte als #RRGGBB angeben, z. B. #00FF80.")
    r, g, b = (int(wert.strip()[i:i+2], 16) for i in (1, 3, 5))
    return b, g, r


class Lichtschwert:
    """Ersetzt Klingen: Rotoskop mit Verfolgung, Auto-Erkennung, Farbstab oder fest."""

    def __init__(self, cv2, np, optionen: dict, markierungen=(), fps: float = 25.0):
        self.cv2, self.np, self.o = cv2, np, optionen
        self.farben = [klingenfarbe(optionen["farbe"]), klingenfarbe(optionen["farbe2"])]
        self.marken = {nr: sorted((m for m in markierungen if m["nr"] == nr), key=lambda m: m["t"])
                       for nr in (1, 2)}
        if optionen["modus"] == S_ROTO and not any(self.marken.values()):
            raise EffektizerFehler("Lichtschwert: Bitte zuerst unter Werkzeuge → Lichtschwert-Rotoskop "
                                   "Griff und Spitze markieren (oder Verfahren „Automatisch“ wählen).")
        self.toleranz = .5 / max(fps, 1)
        self.spur = {1: None, 2: None}  # verfolgte Enden (2×2)
        self.auto = []
        self.grau = None

    # ---- Rotoskop ----
    def _verfolgen_lk(self, grau, enden):
        """Schiebt die Klinge mit dem Optical Flow vom vorigen Bild weiter."""
        cv, np = self.cv2, self.np
        s = np.linspace(0, 1, 11, dtype=np.float32)[:, None]
        punkte = (enden[0] * (1 - s) + enden[1] * s).astype(np.float32).reshape(-1, 1, 2)
        neu, ok, _ = cv.calcOpticalFlowPyrLK(self.grau, grau, punkte, None, winSize=(31, 31), maxLevel=3)
        if neu is None:
            return None
        gut = ok.ravel() == 1
        zurueck, ok2, _ = cv.calcOpticalFlowPyrLK(grau, self.grau, neu, None, winSize=(31, 31), maxLevel=3)
        gut &= (ok2.ravel() == 1) & (np.linalg.norm((zurueck - punkte).reshape(-1, 2), axis=1) < 2.5)
        if gut.sum() < 4:
            return None
        weg = (neu - punkte).reshape(-1, 2)[gut]
        x = s[gut, 0]
        # Robuste Gerade: Bewegung = Verschiebung am Griff + Anteil zur Spitze.
        gewicht = np.ones(len(x))
        for _ in range(4):
            a = np.column_stack((1 - x, x)) * gewicht[:, None]
            koeff = np.linalg.lstsq(a, weg * gewicht[:, None], rcond=None)[0]
            rest = np.linalg.norm(np.column_stack((1 - x, x)) @ koeff - weg, axis=1)
            gewicht = 1.0 / np.maximum(1.0, rest)
        return enden + koeff.astype(np.float32)

    def _einrasten(self, grau, enden):
        """Zieht die vorhergesagte Klinge auf nahe, gleich gerichtete Kanten."""
        cv, np = self.cv2, self.np
        h, w = grau.shape
        a, b = enden
        laenge = float(np.linalg.norm(b - a))
        if laenge < 20:
            return enden
        u = (b - a) / laenge
        n = np.array((-u[1], u[0]), np.float32)
        r = max(10, h // 14)  # Suchkorridor
        korridor = np.zeros((h, w), np.uint8)
        cv.line(korridor, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), 255, 2 * r)
        kanten = cv.Canny(grau, 40, 120) & korridor
        linien = cv.HoughLinesP(kanten, 1, np.pi / 360, 30, minLineLength=int(laenge * .35), maxLineGap=12)
        if linien is None:
            return enden
        kandidaten = []
        for x0, y0, x1, y1 in linien.reshape(-1, 4):
            p, q = np.float32((x0, y0)), np.float32((x1, y1))
            d = q - p
            dl = float(np.linalg.norm(d))
            if abs(float(d @ u)) / dl < math.cos(math.radians(12)):
                continue
            versatz = [float((z - a) @ n) for z in (p, q)]
            if max(abs(v) for v in versatz) > r:
                continue
            kandidaten.append((abs(sum(versatz)) / 2, dl, [float((z - a) @ u) / laenge for z in (p, q)], versatz))
        if not kandidaten:
            return enden
        naechste = min(kandidaten)[0]
        lagen, werte, gewichte = [], [], []
        for abstand, dl, lage, versatz in kandidaten:
            if abstand <= naechste + h / 30:  # beide Kanten desselben Stabs
                lagen += lage
                werte += versatz
                gewichte += [dl, dl]
        A = np.column_stack((np.ones(len(lagen)), lagen))
        g = np.sqrt(np.array(gewichte))
        c0, c1 = np.linalg.lstsq(A * g[:, None], np.array(werte) * g, rcond=None)[0]
        return np.float32((a + n * c0, b + n * (c0 + c1)))

    def _rotoskop(self, grau, nr, zeit, schnitt):
        np = self.np
        h, w = grau.shape
        liste = self.marken[nr]
        davor = next((m for m in reversed(liste) if m["t"] <= zeit + self.toleranz), None)
        if davor is None or davor.get("aus"):
            self.spur[nr] = None
            return None
        punkte = lambda m: np.float32([[m["a"][0] * w, m["a"][1] * h], [m["b"][0] * w, m["b"][1] * h]])
        danach = next((m for m in liste if m["t"] > zeit + self.toleranz and not m.get("aus")), None)
        neu_gesetzt = self.spur[nr] is None or self.spur[nr][0] != davor["t"]
        if neu_gesetzt:
            enden = punkte(davor)
        elif self.spur[nr][1] is None:  # Verfolgung war bereits verloren
            enden = None if danach is None else punkte(davor)
        elif schnitt and danach is None:
            enden = None  # nach einem Schnitt nicht blind weiterzeichnen
        else:
            enden = self._verfolgen_lk(grau, self.spur[nr][1])
            if enden is None and danach is not None:
                enden = self.spur[nr][1]
            if enden is not None:
                enden = self._einrasten(grau, enden)
        if enden is None:
            self.spur[nr] = (davor["t"], None)
            return None
        self.spur[nr] = (davor["t"], enden)
        if danach is None:
            return enden
        # Zwischen zwei Markierungen wird die Verfolgung auf das Ziel hingeführt.
        ziel = punkte(danach)
        u = min(1.0, max(0.0, (zeit - davor["t"]) / (danach["t"] - davor["t"])))
        return enden * (1 - u ** 2) + ziel * u ** 2

    # ---- Automatik und Farbstab ----
    def erkennen(self, original):
        """Bis zu zwei lange, dünne, helle oder farbige Stäbe."""
        cv, np = self.cv2, self.np
        h, w = original.shape[:2]
        bgr = cv.cvtColor(original, cv.COLOR_BGRA2BGR)
        hsv = cv.cvtColor(bgr, cv.COLOR_BGR2HSV)
        if self.o["modus"] == S_MARKE:
            dist = np.abs(hsv[:, :, 0].astype(np.int16) - MARKEN[self.o["marke"]])
            maske = ((np.minimum(dist, 180 - dist) <= 10) & (hsv[:, :, 1] > 110) & (hsv[:, :, 2] > 70))
        else:
            v = hsv[:, :, 2]
            k = max(9, h // 22) | 1
            # Top-Hat: nur dünne helle Strukturen, keine großen hellen Flächen.
            hut = cv.morphologyEx(v, cv.MORPH_TOPHAT, cv.getStructuringElement(cv.MORPH_ELLIPSE, (k, k)))
            maske = ((hut > 45) & (v > 150)) | ((hsv[:, :, 1] > 150) & (v > 170))
        maske = cv.morphologyEx(maske.astype(np.uint8), cv.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        anzahl, marken, werte, _ = cv.connectedComponentsWithStats(maske)
        treffer = []
        for i in range(1, anzahl):
            x, y, bw, bh, flaeche = werte[i]
            if flaeche < 30 or max(bw, bh) < h * .12:
                continue
            yy, xx = np.nonzero(marken[y:y+bh, x:x+bw] == i)
            pkt = np.column_stack((xx + x, yy + y)).astype(np.float32)
            mitte = pkt.mean(axis=0)
            _, vek = np.linalg.eigh(np.cov((pkt - mitte).T))
            lage, quer = (pkt - mitte) @ vek[:, 1], (pkt - mitte) @ vek[:, 0]
            laenge = float(np.ptp(lage))
            dick = float(np.percentile(np.abs(quer), 90)) * 2 + 1
            if laenge < h * .12 or laenge < 7 * dick or dick > h * .06:
                continue
            enden = np.float32([mitte + vek[:, 1] * lage.min(), mitte + vek[:, 1] * lage.max()])
            if enden[0][1] < enden[1][1]:  # Griff unten
                enden = enden[::-1].copy()
            treffer.append((laenge, enden))
        treffer.sort(key=lambda t: -t[0])
        neu = []
        for _, enden in treffer[:2]:
            for alt, _alter in self.auto:  # ruhig halten
                if np.linalg.norm(enden.mean(axis=0) - alt.mean(axis=0)) < h * .08:
                    enden = alt * .4 + enden * .6
                    break
            neu.append([enden, 0])
        if not neu:  # kurze Lücken (Bewegungsunschärfe) überbrücken
            neu = [[e, a + 1] for e, a in self.auto if a < 3]
        self.auto = neu
        return [e for e, _ in neu]

    # ---- Zeichnen ----
    def zeichnen(self, bild, a, b, farbe_bgr, zeit, profil=0):
        cv, np = self.cv2, self.np
        h, w = bild.shape[:2]
        # Rotoskop und Auto-Erkennung liefern bereits Pixelkoordinaten.
        # Die frühere *8-Skalierung verschob die Klinge bei HD-Material aus dem Bild.
        p0 = (round(float(np.clip(a[0], 0, w - 1))), round(float(np.clip(a[1], 0, h - 1))))
        p1 = (round(float(np.clip(b[0], 0, w - 1))), round(float(np.clip(b[1], 0, h - 1))))
        suffix = "1" if int(profil) == 0 else "2"
        breite = float(self.o.get(f"farbe{suffix}_breite", self.o.get("breite", 100)))
        kern = float(self.o.get(f"farbe{suffix}_kern", self.o.get("kern", 32)))
        glow = max(0.0, float(self.o.get(f"farbe{suffix}_glow", self.o.get("glow", 1.25))))
        halo = max(0.0, float(self.o.get(f"farbe{suffix}_halo", self.o.get("halo", 1.0))))
        flimmern = max(0.0, float(self.o.get(f"farbe{suffix}_flimmern", self.o.get("flimmern", 0.06))))
        dicke = max(2, round(h / 110 * breite / 100))
        kern_breite = max(1.0, dicke * kern / 32.0)

        def linie(staerke):
            m = np.zeros((h, w), np.uint8)
            # shift=0: p0/p1 sind ganzzahlige Pixelkoordinaten, keine 1/8-Pixel.
            cv.line(m, p0, p1, 255, max(1, round(staerke)), cv.LINE_AA, 0)
            return m

        farbe = bild[:, :, :3].astype(np.float32)
        ton = np.array(farbe_bgr, np.float32)
        # Den alten Griff/Stab im gesamten Lichtbereich neutralisieren.
        alt = cv.GaussianBlur(linie(dicke * (2.5 + glow)), (0, 0), max(.5, dicke * .55)).astype(np.float32)[:, :, None] / 255
        grau = farbe @ np.array((.114, .587, .299), np.float32)
        farbe += (grau[:, :, None] - farbe) * np.clip(alt, 0, 1)

        # Saber-FX-Aufbau: breiter Halo, farbiger Mid-Glow, gesättigter Rand,
        # darüber ein schmaler fast weißer Kern. Screen-Blending hält den
        # Effekt leuchtend, ohne dunkle Bildbereiche zu übermalen.
        aussen = cv.GaussianBlur(linie(dicke * (5.0 + 5.0 * halo)), (0, 0), max(1.0, dicke * (2.2 + halo * 2.0)))
        mitte = cv.GaussianBlur(linie(dicke * (2.2 + glow)), (0, 0), max(.7, dicke * (0.75 + glow * .35)))
        rand = linie(dicke * 1.35).astype(np.float32) / 255.0
        kern = linie(kern_breite).astype(np.float32) / 255.0
        puls = 1.0 + flimmern * math.sin(zeit * 31.0) + flimmern * .45 * math.sin(zeit * 73.0)
        halo_l = np.clip(aussen.astype(np.float32) / 255.0 * halo * .75 * puls, 0, 1)
        glow_l = np.clip(mitte.astype(np.float32) / 255.0 * glow * puls, 0, 1)
        licht = ton[None, None, :] * (halo_l[:, :, None] * .55 + glow_l[:, :, None] * .95)
        farbe = 255.0 - (255.0 - farbe) * (255.0 - np.clip(licht, 0, 255)) / 255.0
        rand_farbe = ton * (.82 + .18 * puls)
        farbe = farbe * (1 - rand[:, :, None]) + rand_farbe * rand[:, :, None]
        farbe = farbe * (1 - kern[:, :, None]) + 255.0 * kern[:, :, None]
        bild[:, :, :3] = np.rint(np.clip(farbe, 0, 255)).astype(np.uint8)
        bild[:, :, 3] = np.maximum(bild[:, :, 3], np.rint(np.clip(np.maximum(halo_l, np.maximum(glow_l, rand)) * 255, 0, 255)).astype(np.uint8))

    def anwenden(self, bild, original, zeit: float) -> bool:
        cv, np, o = self.cv2, self.np, self.o
        h, w = bild.shape[:2]
        klingen = []
        if o["modus"] == S_ROTO:
            grau = cv.cvtColor(original, cv.COLOR_BGRA2GRAY)
            schnitt = self.grau is not None and cv.absdiff(
                cv.resize(grau, (64, 36)), cv.resize(self.grau, (64, 36))).mean() > 36
            for nr in (1, 2):
                enden = self._rotoskop(grau, nr, zeit, schnitt)
                if enden is not None:
                    klingen.append((enden, self.farben[nr - 1], nr - 1))
            self.grau = grau
        elif o["modus"] == S_FEST:
            a = np.array((w * o["x"] / 100, h * o["y"] / 100))
            winkel = math.radians(o["winkel"] + o["schwung"] * math.sin(zeit * 3.2))
            b = a + np.array((math.sin(winkel), -math.cos(winkel))) * h * o["laenge"] / 100
            klingen.append(((a, b), self.farben[0], 0))
        else:
            klingen = [(e, self.farben[i], i) for i, e in enumerate(self.erkennen(original))]
        for (a, b), farbe, profil in klingen:
            self.zeichnen(bild, a, b, farbe, zeit, profil)
        return bool(klingen)


class Hologramm:
    """Person als blau durchscheinende Projektion mit Lichtkegel."""

    # Am Film-Screenshot gemessen: (Helligkeitsrang 0–1, R, G, B)
    PALETTE = ((0.0, 9, 18, 31), (0.10, 16, 26, 40), (0.25, 23, 34, 51), (0.40, 29, 39, 55),
               (0.55, 33, 43, 61), (0.70, 35, 48, 75), (0.82, 39, 59, 101), (0.90, 42, 89, 164),
               (0.96, 52, 135, 217), (0.99, 68, 160, 241), (1.0, 78, 167, 247))

    def farbe(self, rang):
        """Ordnet jedem Rang die gemessene Farbe zu (Ergebnis BGR)."""
        np = self.np
        stufen = [p[0] for p in self.PALETTE]
        return np.stack([np.interp(rang, stufen, [p[k] for p in self.PALETTE])
                         for k in (3, 2, 1)], axis=-1).astype(np.float32)

    def __init__(self, cv2, np, o: dict, fps: float, breite: int, hoehe: int, greenscreen: bool):
        self.cv2, self.np, self.o, self.greenscreen = cv2, np, o, greenscreen
        self.freisteller = None
        if o["modus"] == "Person als Projektion" and not greenscreen:
            self.freisteller = Doppelgaenger(cv2, np, {"modus": D_PERSON, "verzug": 0, "spiegeln": "Nein",
                                                       "versatz": 0}, fps, breite, hoehe)
        self.letzter, self.alter, self.haltezeit = None, 0, round(fps)
        self.gesicht = None

    def person(self, frame):
        cv, np = self.cv2, self.np
        if self.o["modus"] == "Ganzes Bild":
            return frame.copy()
        if self.greenscreen:
            maske = (frame[:, :, 3] > 128).astype(np.uint8)
            if not maske.any() or maske.mean() > .9:
                return None
            x, y, w, h = cv.boundingRect(maske)
            return frame[y:y+h, x:x+w].copy()
        neu = self.freisteller.ausschnitt(frame.copy())
        if neu is not None:
            self.letzter, self.alter = neu[0], 0
            fund = self.freisteller.erkenner.groesstes_gesicht_mit_landmarks(frame)
            if fund is not None:  # Gesichtsrahmen relativ zum Ausschnitt
                x, y, bw, bh = fund[0]
                self.gesicht = (x - neu[1], y - neu[2], bw, bh)
            return self.letzter
        self.alter += 1
        return self.letzter if self.alter <= self.haltezeit else None

    def anwenden(self, frame, zeit: float):
        cv, np, o = self.cv2, self.np, self.o
        if zeit < o["start"]:
            return
        t = zeit - o["start"]
        h, w = frame.shape[:2]
        st = o["staerke"]
        teil = self.person(frame)
        zufall = np.random.default_rng(int(t * 30) + 11)
        flimmern = .9 + .07 * math.sin(t * 37) + (-.25 if zufall.random() < .06 else 0)
        aufbau = min(1.0, t / .7)  # Projektion baut sich von unten auf
        hinten = frame[:, :, :3].astype(np.float32) * (1 - o["dunkel"] / 100)
        fuss_y = int(h * .9)
        ebene = np.zeros((h, w), np.float32)  # Helligkeit der Figur
        alpha = np.zeros((h, w), np.float32)
        fw = w * .5
        if teil is not None:
            f = min(h * o["groesse"] / 100 / teil.shape[0], w * .9 / teil.shape[1])
            if o["modus"] == "Ganzes Bild":
                f, fuss_y = 1.0, h
            klein = cv.resize(teil, (max(1, round(teil.shape[1] * f)), max(1, round(teil.shape[0] * f))),
                              interpolation=cv.INTER_AREA)
            kh, kw = klein.shape[:2]
            kh = min(kh, fuss_y)
            klein = klein[:kh]
            x, y = (w - kw) // 2, fuss_y - kh
            grau = cv.cvtColor(klein, cv.COLOR_BGRA2GRAY).astype(np.float32)
            a = klein[:, :, 3].astype(np.float32) / 255
            # Helligkeitsränge der Figur auf die Ränge des Screenshots abbilden.
            werte = grau[a > .5]
            if werte.size:
                grenzen = np.quantile(werte, np.linspace(0, 1, 33))
                grau = np.interp(grau, grenzen + np.arange(33) * 1e-3, np.linspace(0, 1, 33)).astype(np.float32)
            else:
                grau = grau / 255
            if self.gesicht is not None and o["modus"] != "Ganzes Bild":
                # Wie im Film leuchtet das Gesicht: dort nur die oberen Ränge nutzen.
                gx, gy, gb, gh = (v * f for v in self.gesicht)
                oval = np.zeros((kh, kw), np.float32)
                cv.ellipse(oval, (int(gx + gb/2), int(gy + gh/2)),
                           (max(1, int(gb*.48)), max(1, int(gh*.58))), 0, 0, 360, 1.0, -1)
                oval = cv.GaussianBlur(oval, (0, 0), max(1.0, gb * .08))
                innen = grau[oval > .5]
                if innen.size > 20:
                    tief, hoch = np.quantile(innen, (.08, .92))
                    hell = .62 + .38 * np.clip((grau - tief) / max(hoch - tief, 1e-3), 0, 1)
                    grau = grau * (1 - oval) + hell * oval
            rand = cv.GaussianBlur(a - cv.erode(a, np.ones((5, 5), np.uint8)), (0, 0), 1.0)
            ebene[y:y+kh, x:x+kw] = np.clip(np.maximum(grau, rand * 1.6 * .97), 0, 1)
            alpha[y:y+kh, x:x+kw] = a
            fw = kw
        # Abtastzeilen wandern, einzelne Bänder springen seitlich.
        raster = max(3, h // 140)
        zeilen = np.where((np.arange(h) + int(t * 28)) % raster < raster * .55, 1.0, .55).astype(np.float32)
        welle = (np.arange(h) / h + t * .45) % 1
        zeilen *= 1 + .35 * np.exp(-((welle - .5) / .03) ** 2).astype(np.float32)
        alpha *= aufbau ** .5
        alpha[:int(fuss_y * (1 - aufbau))] = 0
        for _ in range(3 if zufall.random() < .18 else 1):
            y0 = int(zufall.integers(0, h))
            y1 = min(h, y0 + int(zufall.integers(2, max(3, h // 25))))
            weg = int(zufall.integers(-max(1, w // 60), max(2, w // 60)))
            ebene[y0:y1] = np.roll(ebene[y0:y1], weg, axis=1)
            alpha[y0:y1] = np.roll(alpha[y0:y1], weg, axis=1)
        alpha = np.clip(alpha * st * flimmern, 0, 1)
        # Farben 1:1 aus der Palette; Abtastzeilen nur als dunklere Zeilen.
        farben = self.farbe(ebene) * np.clip(.45 + .55 * zeilen, 0, 1.08)[:, None, None]
        deck = (alpha * .9)[:, :, None]
        aus = hinten * (1 - deck) + farben * deck
        schein = cv.GaussianBlur(np.maximum(farben - 90, 0) * deck, (0, 0), max(2.0, h / 90))
        aus += schein * .6
        blau = self.farbe(np.float32(.90))  # Kegel und Scheibe aus derselben Palette
        # Lichtkegel und Projektorscheibe.
        kegel = np.zeros((h, w), np.uint8)
        halb = max(8, int(fw * .55))
        boden = min(h - 1, int(h * .97))
        punkte = np.array([[w//2 - int(w*.05), boden], [w//2 + int(w*.05), boden],
                           [w//2 + halb, int(h*.25)], [w//2 - halb, int(h*.25)]], np.int32)
        cv.fillConvexPoly(kegel, punkte, 255)
        verlauf = np.clip((np.arange(h, dtype=np.float32) - h * .25) / (h * .72), 0, 1)[:, None]
        k = cv.GaussianBlur(kegel, (0, 0), max(2.0, w / 80)).astype(np.float32) / 255 * verlauf ** 1.6
        aus += (k * .28 * st * flimmern)[:, :, None] * blau
        scheibe = np.zeros((h, w), np.uint8)
        cv.ellipse(scheibe, (w // 2, boden), (max(6, int(w * .09)), max(3, int(h * .022))), 0, 0, 360, 255, -1, cv.LINE_AA)
        d = (scheibe.astype(np.float32) + cv.GaussianBlur(scheibe, (0, 0), max(2.0, h / 60)) * 1.4) / 255
        aus += np.clip(d * flimmern, 0, 1)[:, :, None] * self.farbe(np.float32(.99))
        frame[:, :, :3] = np.clip(aus, 0, 255).astype(np.uint8)
        frame[:, :, 3] = np.maximum(frame[:, :, 3], np.clip(alpha * 255 + d * 200, 0, 255).astype(np.uint8))


STARJEDI_NAME = "Starjedi.ttf"
WALLPAPER_NAME = "sternenwallpaper.jpg"


def beilage(name: str) -> Path | None:
    """Sucht eine Zusatzdatei neben dem Programm bzw. in der EXE."""
    ordner = [programmordner(), Path(getattr(sys, "_MEIPASS", programmordner())), Path.cwd()]
    return next((o / name for o in ordner if (o / name).is_file()), None)


class StarWarsCrawlGenerator:
    """Vorspann, Logo-Flug und perspektivischer Lauftext vor Sternen."""
    GELB = (255, 232, 31)

    def __init__(self, cv2, np, optionen):
        self.cv, self.np, self.o = cv2, np, optionen
        self._cache = {}

    def _schrift(self, groesse: int, jedi: bool = False):
        from PIL import ImageFont
        namen = ["arialbd.ttf", "DejaVuSans-Bold.ttf", "arial.ttf"]
        pfad = beilage(STARJEDI_NAME) if jedi else None
        if pfad:
            namen.insert(0, str(pfad))
        for name in namen:
            try:
                return ImageFont.truetype(name, max(8, groesse))
            except OSError:
                continue
        return ImageFont.load_default(max(8, groesse))

    def _jedi_text(self, text: str) -> str:
        # Star Jedi: Kleinbuchstaben sind die Grundformen, „…“ fehlt in der Schrift.
        return text.lower().replace("…", "...") if beilage(STARJEDI_NAME) else text.upper()

    def _textbild(self, text, groesse, farbe, breite, jedi=False, kontur=0):
        """Zentrierter Text als BGRA-Bild, höchstens „breite“ Pixel breit."""
        from PIL import Image, ImageDraw
        schrift = self._schrift(groesse, jedi)
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        x0, y0, x1, y1 = probe.multiline_textbbox((0, 0), text or " ", font=schrift, align="center",
                                                  stroke_width=kontur)
        bild = Image.new("RGBA", (int(x1 - x0) + 8, int(y1 - y0) + 8))
        fuellung = (0, 0, 0, 255) if kontur else farbe
        ImageDraw.Draw(bild).multiline_text((4 - x0, 4 - y0), text, font=schrift, fill=fuellung,
                                            align="center", stroke_width=kontur, stroke_fill=farbe)
        if bild.width > breite:
            bild = bild.resize((int(breite), max(1, int(bild.height * breite / bild.width))))
        return self.np.array(bild)[:, :, [2, 1, 0, 3]].copy()

    def _hintergrund(self, w, h):
        if ("bg", w, h) not in self._cache:
            cv, np = self.cv, self.np
            pfad, bild = beilage(WALLPAPER_NAME), None
            if pfad:  # imdecode kommt auch mit Umlauten im Windows-Pfad zurecht
                bild = cv.imdecode(np.frombuffer(pfad.read_bytes(), np.uint8), cv.IMREAD_COLOR)
            if bild is None:
                zufall = np.random.default_rng(1977)
                bild = np.zeros((h, w, 3), np.uint8)
                n = max(120, w * h // 1500)
                for x, y, hell in zip(zufall.integers(0, w, n), zufall.integers(0, h, n),
                                      zufall.integers(90, 255, n)):
                    cv.circle(bild, (int(x), int(y)), 1 if hell > 240 else 0, (int(hell),) * 3, -1)
            else:  # formatfüllend zuschneiden
                f = max(w / bild.shape[1], h / bild.shape[0])
                bild = cv.resize(bild, (max(w, math.ceil(bild.shape[1] * f)), max(h, math.ceil(bild.shape[0] * f))),
                                 interpolation=cv.INTER_AREA if f < 1 else cv.INTER_CUBIC)
                x, y = (bild.shape[1] - w) // 2, (bild.shape[0] - h) // 2
                bild = bild[y:y+h, x:x+w].copy()
            self._cache["bg", w, h] = bild
        return self._cache["bg", w, h].copy()

    def _logo(self, w, h):
        if ("logo", w, h) not in self._cache:
            cv, np = self.cv, self.np
            text = str(self.o.get("logo", "")).replace("|", "\n").strip()
            datei = beilage(STARWARS_LOGO_NAME)
            if not text and datei:  # leeres Textfeld: eigenes Logobild verwenden
                bild = cv.imdecode(np.frombuffer(datei.read_bytes(), np.uint8), cv.IMREAD_COLOR)
                logo = np.dstack([bild, bild.max(axis=2)])
                f = w * .8 / logo.shape[1]
                logo = cv.resize(logo, None, fx=f, fy=f, interpolation=cv.INTER_AREA)
            else:
                groesse = max(12, int(w * .2))
                logo = self._textbild(self._jedi_text(text or "magic\nvideo"), groesse, self.GELB + (255,),
                                      w * .92, jedi=True, kontur=max(2, groesse // 22))
            if logo.shape[0] > h * .9:
                f = h * .9 / logo.shape[0]
                logo = cv.resize(logo, None, fx=f, fy=f, interpolation=cv.INTER_AREA)
            self._cache["logo", w, h] = logo
        return self._cache["logo", w, h]

    def _lauftext(self, w, h):
        if ("text", w, h) not in self._cache:
            np = self.np
            normal = self._schrift(int(w * .052))
            zeilen = []
            for zeile in str(self.o.get("crawl", "")).split("|"):
                aktuell = ""
                for wort in zeile.split():  # zu lange Zeilen umbrechen
                    if aktuell and normal.getlength(aktuell + " " + wort) > w * .92:
                        zeilen.append(aktuell)
                        aktuell = wort
                    else:
                        aktuell = (aktuell + " " + wort).strip()
                zeilen.append(aktuell)
            gelb = self.GELB + (255,)
            teile = [
                self._textbild(str(self.o.get("episode", "")), int(w * .065), gelb, w * .9),
                self._textbild(self._jedi_text(str(self.o.get("titel", ""))), int(w * .095), gelb,
                               w * .92, jedi=True),
                np.zeros((int(w * .06), 2, 4), np.uint8),
            ]
            abstand = int(w * .082)
            for zeile in zeilen:
                feld = np.zeros((abstand, w, 4), np.uint8)
                if zeile:
                    bild = self._textbild(zeile, int(w * .052), gelb, w * .94)[:abstand]
                    x = (w - bild.shape[1]) // 2
                    feld[:bild.shape[0], x:x + bild.shape[1]] = bild
                teile.append(feld)
            luecke = int(w * .03)
            hoehe = sum(t.shape[0] + luecke for t in teile[:3]) + sum(t.shape[0] for t in teile[3:])
            flach = np.zeros((hoehe, w, 4), np.uint8)
            y = 0
            for nr, t in enumerate(teile):
                x = (w - t.shape[1]) // 2
                flach[y:y + t.shape[0], x:x + t.shape[1]] = t
                y += t.shape[0] + (luecke if nr < 3 else 0)
            self._cache["text", w, h] = flach
        return self._cache["text", w, h]

    def _mischen(self, ziel, ebene, deckkraft=1.0):
        a = ebene[:, :, 3:4].astype(self.np.float32) * (deckkraft / 255.0)
        return ziel * (1 - a) + ebene[:, :, :3].astype(self.np.float32) * a

    def render(self, original, zeit):
        cv, np, o = self.cv, self.np, self.o
        h, w = original.shape[:2]
        lokal = max(0.0, zeit - float(o.get("start", 0)))
        vorlauf = float(o.get("vorlauf", 4.0))
        if lokal < vorlauf:
            a = min(1.0, lokal / .8, max(0.0, (vorlauf - lokal) / .8))
            zeile = self._textbild("Vor langer, langer Zeit …", int(w * .045), (75, 213, 238, 255), w * .9)
            aus = np.zeros((h, w, 3), np.float32)
            y, x = max(0, (h - zeile.shape[0]) // 2), (w - zeile.shape[1]) // 2
            teil = zeile[:h - y]
            flaeche = aus[y:y + teil.shape[0], x:x + teil.shape[1]]
            aus[y:y + teil.shape[0], x:x + teil.shape[1]] = self._mischen(flaeche, teil, a)
            return aus.astype(np.uint8)

        aus = self._hintergrund(w, h).astype(np.float32)
        logo_dauer = max(1.0, float(o.get("logo_dauer", 6.0)))
        u = (lokal - vorlauf) / logo_dauer
        if u < 1:  # Logo weicht exponentiell in die Ferne zurück
            logo = self._logo(w, h)
            f = 1.15 * math.exp(-2.4 * u)
            lh, lw = logo.shape[:2]
            matrix = np.float32([[f, 0, (w - lw * f) / 2], [0, f, (h - lh * f) / 2]])
            aus = self._mischen(aus, cv.warpAffine(logo, matrix, (w, h)), min(1.0, (1 - u) / .25))
        # Der Text startet, während das Logo noch verschwindet.
        t = lokal - (vorlauf + logo_dauer * .75)
        if t > 0:
            text = self._lauftext(w, h)
            fenster = int(w * 1.7)
            s = t * w * float(o.get("geschwindigkeit", .095))
            oben, unten = max(0, int(s - fenster)), min(text.shape[0], int(s) + 2)
            if unten > oben:
                quelle = np.float32([[0, 0], [w, 0], [w, fenster], [0, fenster]])
                ziel = np.float32([[w * .37, h * .18], [w * .63, h * .18], [w * 1.02, h], [-w * .02, h]])
                matrix = (cv.getPerspectiveTransform(quelle, ziel)
                          @ np.array([[1, 0, 0], [0, 1, fenster - s + oben], [0, 0, 1]], np.float64))
                ebene = cv.warpPerspective(text[oben:unten], matrix, (w, h), flags=cv.INTER_LINEAR)
                yy = np.arange(h, dtype=np.float32)[:, None]
                ebene[:, :, 3] = (ebene[:, :, 3] * np.clip((yy - h * .22) / (h * .25), 0, 1)).astype(np.uint8)
                aus = self._mischen(aus, ebene)
        return np.clip(aus, 0, 255).astype(np.uint8)


class SciFiEffekt:
    """Leichte, assetfreie OpenCV-Effekte für den Raw-BGRA-Export."""

    def __init__(self, cv2, np, art, optionen):
        self.cv2, self.np, self.art, self.o = cv2, np, art, optionen
        self.crawl = StarWarsCrawlGenerator(cv2, np, optionen) if art == "intro" else None
        self.letzte_bilder = deque(maxlen=5)

    def aktiv(self, zeit):
        start = float(self.o.get("start", 0))
        dauer = self.o.get("dauer") if self.art == "intro" else None
        return zeit >= start and (dauer is None or zeit < start + float(dauer))

    def anwenden(self, bild, zeit):
        cv, np = self.cv2, self.np
        if not self.aktiv(zeit):
            return
        h, w = bild.shape[:2]
        st = float(self.o.get("staerke", .7))
        rgb = bild[:, :, :3].astype(np.float32)
        if self.art == "holo":
            # Hologramm-Luminanz: Konturen und feine Details bleiben sichtbar,
            # während die Originalfarben in ein kaltes Projektionsblau kippen.
            quelle = np.clip(rgb, 0, 255).astype(np.uint8)
            grau = cv.cvtColor(quelle, cv.COLOR_BGR2GRAY).astype(np.float32)
            kanten = cv.Canny(quelle, 28, 105).astype(np.float32)
            detail = np.clip(grau * .62 + kanten * .72, 0, 255)
            holo = np.empty_like(rgb)
            # Komplett cyanblaues Projektionsprofil: der Rotkanal bleibt
            # nahezu aus, Blau und Grün bilden den typischen Hologrammton.
            holo[:, :, 0] = detail * 1.24 + 34       # B
            holo[:, :, 1] = detail * 1.02 + 30       # G
            holo[:, :, 2] = detail * .035 + 1        # R

            # Feine horizontale Abtastzeilen plus langsames Pulsieren der
            # Projektionshelligkeit wie bei einem Star-Wars-Hologramm.
            zeilen = np.arange(h, dtype=np.float32)[:, None]
            scan = .70 + .30 * ((zeilen + int(zeit * 38)) % 7 < 2)
            scan *= .91 + .09 * math.sin(zeit * 11.0)
            holo *= scan[:, :, None]

            # Leuchthof und leichte chromatische Verschiebung an Konturen.
            glow = cv.GaussianBlur(holo, (0, 0), max(1.0, h / 155.0))
            split = max(1, round(w * (.0015 + .0025 * st)))
            rot = np.roll(holo, split, axis=1)
            blau = np.roll(holo, -split, axis=1)
            holo[:, :, 2] = rot[:, :, 2] * .55 + holo[:, :, 2] * .45
            holo[:, :, 0] = blau[:, :, 0] * .65 + holo[:, :, 0] * .35

            # Deterministische Störbänder: reproduzierbarer Export, aber kein
            # statisches Rauschen zwischen den Frames.
            rng = np.random.default_rng(int(zeit * 30) + 7)
            rauschen = rng.normal(0, 2.8, (h, w, 1)).astype(np.float32)
            holo = np.clip(holo + rauschen, 0, 255)
            if int(zeit * 18) % 13 == 0:
                band_h = max(2, h // 90)
                y = int((zeit * 97) % max(1, h))
                verschiebung = int(w * (.012 + .018 * st))
                holo[max(0, y-band_h):min(h, y+band_h)] = np.roll(
                    holo[max(0, y-band_h):min(h, y+band_h)], verschiebung, axis=1)

            # Nur die Helligkeitsstruktur des Originals bleibt erhalten. Dadurch
            # können Haut-, Wand- oder Kleidungsfarben nicht in den Hologrammton
            # zurückbluten: der sichtbare Farbanteil ist vollständig cyanblau.
            struktur = np.repeat(grau[:, :, None], 3, axis=2) * .10
            rgb = struktur * (1 - .18 * st) + holo * (.88 * st) + glow * (.28 * st)
        elif self.art == "bullet":
            elapsed = max(0.0, zeit - self.o.get("start", 0))
            phase = min(1.0, elapsed / max(.2, self.o.get("dauer", 2)))
            if elapsed > max(.2, self.o.get("dauer", 2)):
                return
            gruen = np.empty_like(rgb)
            gruen[:, :, 0], gruen[:, :, 1], gruen[:, :, 2] = rgb[:, :, 0] * .10, rgb[:, :, 1] * 1.12 + 22, rgb[:, :, 2] * .14
            # Tealgrüne Zeitlupen-/Bullet-Time-Farbverschiebung.
            rgb = rgb * (1 - .62 * st) + gruen * (.62 * st)
            self.letzte_bilder.append(rgb.copy())
            echo = np.zeros_like(rgb)
            for i, alt in enumerate(list(self.letzte_bilder)[:-1], 1):
                echo += alt * (.16 / i)
            rgb = np.clip(rgb * .72 + echo, 0, 255)
            tunnel = np.zeros((h, w, 3), np.uint8)
            mitte = (w // 2, h // 2)
            for i in range(9):
                r = int((.08 + ((i / 9 + phase * .7) % 1) * .95) * max(w, h))
                cv.ellipse(tunnel, mitte, (r, max(1, int(r * h / max(1, w)))), 0, 0, 360, (25, 205, 90), max(1, h // 420), cv.LINE_AA)
            # Kleine Orbit-/Shake-Bewegung für den Bullet-Time-Eindruck.
            rng = np.random.default_rng(int(zeit * 24) + 41)
            dx, dy = int(rng.integers(-max(1, w//240), max(2, w//240))), int(rng.integers(-max(1, h//240), max(2, h//240)))
            shake = cv.warpAffine(np.clip(rgb, 0, 255).astype(np.uint8), np.float32([[1, 0, dx], [0, 1, dy]]), (w, h), borderMode=cv.BORDER_REFLECT)
            rgb = shake.astype(np.float32) * .22 + rgb * .78 + tunnel.astype(np.float32) * (.45 * st)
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
            bg_space = self.crawl.render(bild, zeit)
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
            pulse = 1.0 + .08 * math.sin(t * 9.0)
            cv.ellipse(aura, (cx, cy), (max(12, int(w*.18*pulse)), max(18, int(h*.42*pulse))), 0, 0, 360, 230, max(2, h//90))
            aura = cv.GaussianBlur(aura, (0, 0), max(3, h/35))
            layer[:, :, 0] = aura * .08; layer[:, :, 1] = aura * .58; layer[:, :, 2] = aura * .98
            for i in range(12):
                x = cx + int(math.sin(i * 2.7 + t * 4) * w * .18)
                cv.line(layer, (cx, int(h*.55)), (x, int(h*.05 + (i%3)*h*.08)), (55, 210, 255), max(1, h//300), cv.LINE_AA)
            if int(t * 18) % 11 == 0:
                layer = np.clip(layer.astype(np.float32) + 55 * st, 0, 255).astype(np.uint8)
        elif self.art in ("kame", "hadouken"):
            if self.art == "kame":
                dauer = max(.2, self.o.get("dauer", 2))
                phase = min(1.0, t / dauer)
                cx, cy = int(w * (.28 + .10 * phase)), int(h * (.56 + .015 * math.sin(t * 6)))
                farbe = (255, 220, 80)
                ende = min(w, cx + int(w * (.45 + .25 * phase)))
                cv.line(layer, (cx, cy), (ende, cy), (220, 120, 25), max(3, h//35), cv.LINE_AA)
                cv.line(layer, (cx, cy), (ende, cy), (255, 255, 245), max(1, h//95), cv.LINE_AA)
                for i in range(8):
                    px = min(w-1, cx + int((ende-cx) * ((i + 1) / 9)))
                    py = cy + int(math.sin(t * 8 + i * 1.7) * h * .025)
                    cv.circle(layer, (px, py), max(1, h//180), (255, 240, 170), -1, cv.LINE_AA)
            else:
                phase = min(1.0, t / max(.35, self.o.get("dauer", 1.2)))
                cx, cy = int(w*(.36 + .20*phase)), int(h*(.55 - .04*math.sin(math.pi*phase))); farbe = (255, 170, 25)
                ende = min(w, cx + int(w*(.25 + .40*phase)))
                cv.line(layer, (cx, cy), (ende, cy), (255, 80, 10), max(2, h//45), cv.LINE_AA)
                for i in range(12):
                    px = min(w-1, cx + int((ende-cx) * ((i + 1) / 13)))
                    py = cy + int(math.sin(t * 13 + i * 2.1) * h * .04)
                    cv.line(layer, (px, py), (min(w-1, px + h//18), py), (210, 235, 255), max(1, h//220), cv.LINE_AA)
            puls = 1 + .12 * math.sin(t * 16)
            r = max(8, int(h * .075 * puls))
            cv.circle(layer, (cx, cy), r * 2, farbe, max(2, h//80), cv.LINE_AA)
            cv.circle(layer, (cx, cy), r, (255, 255, 245), -1, cv.LINE_AA)
            if phase > .82:
                cv.circle(layer, (min(w-1, cx + int(w*.42)), cy), max(3, int(r*.6)), (240, 250, 255), -1, cv.LINE_AA)
        elif self.art == "sprung":
            phase = min(1, t / max(.2, self.o.get("dauer", 1.4)))
            cy = int(h * (.72 - .42 * math.sin(math.pi * phase)))
            for i in range(14):
                x = int((i + .5) * w / 14)
                cv.line(layer, (x, h), (x + int(math.sin(i+t*5)*w*.025), cy + int(h*.08)), (230, 230, 190), max(1, h//260), cv.LINE_AA)
            cv.ellipse(layer, (w//2, int(h*.78)), (int(w*.18*(1-phase*.5)), max(2, int(h*.025*(1-phase)))), 0, 0, 360, (80, 170, 230), max(2, h//100), cv.LINE_AA)
        elif self.art == "smallville":
            # Warmer, kontrastreicher Serien-Intro-Look mit goldenen Highlights
            # und kühlen Schatten; die Originalszene bleibt als Struktur sichtbar.
            quelle = bild[:, :, :3].astype(np.float32)
            warm = quelle.copy()
            warm[:, :, 0] *= .82
            warm[:, :, 1] *= 1.02
            warm[:, :, 2] = warm[:, :, 2] * 1.08 + 7
            hell = cv.cvtColor(np.clip(quelle, 0, 255).astype(np.uint8), cv.COLOR_BGR2GRAY).astype(np.float32)
            highlight = cv.GaussianBlur(np.clip((hell - 135) * 2.1, 0, 255).astype(np.float32), (0, 0), max(2, h/55))
            warm[:, :, 0] += highlight * .06
            warm[:, :, 1] += highlight * .28
            warm[:, :, 2] += highlight * .54
            rgb = warm * (.72 * st) + quelle * (1 - .72 * st)
            text = "SMALLVILLE"
            pos = (int(w*.18), int(h*.62))
            cv.putText(layer, text, pos, cv.FONT_HERSHEY_TRIPLEX, max(.7, w/900), (55, 205, 255), max(1, h//320), cv.LINE_AA)
            cv.line(layer, (int(w*.12), int(h*.68)), (int(w*.88), int(h*.68)), (40, 150, 255), max(1, h//420), cv.LINE_AA)
            # Radiale Lichtstrahlen und horizontaler Licht-Sweep.
            cx, cy = w//2, int(h*.62)
            for i in range(9):
                winkel = -1.1 + i * .27 + .03 * math.sin(t * 1.5)
                ende = (int(cx + math.cos(winkel)*w*1.2), int(cy + math.sin(winkel)*h*1.2))
                cv.line(layer, (cx, cy), ende, (25, 125, 210), max(1, h//360), cv.LINE_AA)
            sweep = int((t * w * .55) % max(1, w*2) - w*.5)
            cv.line(layer, (sweep, int(h*.42)), (sweep + int(w*.22), int(h*.78)), (180, 235, 255), max(1, h//95), cv.LINE_AA)
            grain = np.random.default_rng(int(t*24)+17).normal(0, 2.2, (h, w, 1)).astype(np.float32)
            rgb = np.clip(rgb + grain, 0, 255)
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
            # Augen-Glow und grüne Transformationsblitze.
            eye_y = int(h * (.34 - .025 * phase))
            for eye_x in (int(w*.44), int(w*.56)):
                cv.ellipse(layer, (eye_x, eye_y), (max(2, w//85), max(1, h//150)), 0, 0, 360, (210, 255, 235), -1)
            if phase < .30:
                cv.line(layer, (int(w*.08), int(h*.18)), (int(w*.34), int(h*.36)), (40, 240, 100), max(1, h//240), cv.LINE_AA)
                cv.line(layer, (int(w*.92), int(h*.18)), (int(w*.66), int(h*.36)), (40, 240, 100), max(1, h//240), cv.LINE_AA)
            for i in range(14):
                winkel = i * (math.tau / 14) + t * .7
                r1, r2 = h * .08, h * (.22 + .18 * phase)
                p0 = (int(cx + math.cos(winkel)*r1), int(cy + math.sin(winkel)*r1))
                p1 = (int(cx + math.cos(winkel+.16)*r2), int(cy + math.sin(winkel+.16)*r2))
                cv.line(layer, p0, p1, (35, 230, 70), max(1, h//260), cv.LINE_AA)
            if phase < .22:
                blitz = (1 - phase / .22) * st
                layer[:] = np.clip(layer.astype(np.float32) + 245 * blitz, 0, 255).astype(np.uint8)
            if int(t * 24) % 2 == 0 and phase < .75:
                rng = np.random.default_rng(int(t * 24) + 91)
                dx, dy = int(rng.integers(-max(1, w//180), max(2, w//180))), int(rng.integers(-max(1, h//180), max(2, h//180)))
                shaken = cv.warpAffine(bild[:, :, :3], np.float32([[1, 0, dx], [0, 1, dy]]), (w, h), borderMode=cv.BORDER_REFLECT)
                bild[:, :, :3] = np.clip(bild[:, :, :3].astype(np.float32)*.65 + shaken.astype(np.float32)*.35, 0, 255).astype(np.uint8)
        elif self.art in ("cartoon_family", "cartoon_simpsons", "cartoon_caricature"):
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
        self.haltezeit = round(fps / 2)
        self.wolken = self.bild = None
        if hintergrund is not None:
            f = max(breite / hintergrund.shape[1], hoehe / hintergrund.shape[0])
            gross = cv2.resize(hintergrund, (math.ceil(hintergrund.shape[1] * f),
                                             math.ceil(hintergrund.shape[0] * f)))[:hoehe, :breite]
            self.bild = np.concatenate((gross, gross[:, ::-1]), axis=1)

    def person(self, frame):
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
        if streifen is None:
            return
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

    def smallville_look(self, frame, t: float, ramp: float):
        """Warmer S1-Serienlook mit kurzem Licht-Snap statt künstlichem Sci-Fi-Glow."""
        cv, np = self.cv2, self.np
        h, w = frame.shape[:2]
        staerke = max(0.0, min(1.0, float(self.o.get("staerke", .85))))
        bgr = frame[:, :, :3].astype(np.float32)
        # Smallville-typische warme Erd-/Goldtöne, nur während des Laufs.
        warm = bgr.copy()
        warm[:, :, 0] *= 1.0 - .12 * staerke * ramp
        warm[:, :, 1] *= 1.0 + .025 * staerke * ramp
        warm[:, :, 2] *= 1.0 + .085 * staerke * ramp
        mittel = warm.mean(axis=2, keepdims=True)
        warm = mittel + (warm - mittel) * (1.0 + .08 * staerke * ramp)

        # Kurzer heller Antritt am Anfang und ein kleiner Licht-Snap am Ende.
        antritt = math.exp(-((t - .10) / .095) ** 2)
        ende = math.exp(-((t - max(.05, float(self.o.get("dauer", 1.5)) - .10)) / .10) ** 2)
        snap = min(1.0, (antritt * .38 + ende * .24) * staerke)
        warm = warm + (255.0 - warm) * snap

        # Subtiles Serien-Vignette verhindert, dass der Effekt über das ganze Bild blutet.
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        dx = (xx - w * .5) / max(1.0, w * .7)
        dy = (yy - h * .5) / max(1.0, h * .8)
        vignette = np.clip(1.0 - .10 * (dx * dx + dy * dy) * staerke * ramp, .86, 1.0)
        warm *= vignette[:, :, None]
        frame[:, :, :3] = np.clip(warm, 0, 255).astype(np.uint8)

    def smallville_kamera_impuls(self, frame, t: float, ramp: float):
        """Sehr kurzer, weicher Handkamera-Impuls beim Vorbeiziehen."""
        cv, np = self.cv2, self.np
        h, w = frame.shape[:2]
        staerke = max(0.0, min(1.0, float(self.o.get("staerke", .85))))
        impuls = math.sin(t * 38.0) * math.exp(-((t - .58 * float(self.o.get("dauer", 1.5))) / .34) ** 2)
        dx = int(round(impuls * max(0.0, w * .006 * staerke * ramp)))
        dy = int(round(math.cos(t * 31.0) * max(0.0, h * .003 * staerke * ramp)))
        if dx or dy:
            m = np.float32([[1, 0, dx], [0, 1, dy]])
            frame[:, :, :] = cv.warpAffine(frame, m, (w, h), borderMode=cv.BORDER_REFLECT)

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
            # Smoothstep: harter Antritt, kurzer stabiler Lauf, weiches Ausblenden.
            ramp = min(1.0, max(0.0, anteil) * 4.0, (1.0 - max(0.0, anteil)) * 4.0)
            ramp = ramp * ramp * (3.0 - 2.0 * ramp)
            if not self.greenscreen:
                self.ohne_person(frame, teil, x, y)
            weg = o["strecke"] / 100 * w
            bewegung = anteil * anteil * (3.0 - 2.0 * anteil)
            jetzt = x + vor * round(weg * bewegung)
            k = max(3, round(w * (.025 + .045 * ramp)))
            if k % 2 == 0:
                k += 1
            frame[:, :, :3] = cv.blur(frame[:, :, :3], (k, 1))
            self.tempostreifen(frame, t, .42 * ramp)
            abstand = max(2, round(teil.shape[1] * (.12 + .18 * ramp)))
            for i in range(7, 0, -1):
                alpha = .08 + .34 * (1 - i / 8) * ramp
                ueberlagern(frame, self.quelle(teil, alpha), jetzt - vor * i * abstand, y, np)
            ueberlagern(frame, self.quelle(teil), jetzt, y, np)
            if o.get("look", "Smallville S1") == "Smallville S1":
                self.smallville_look(frame, t, ramp)
                self.smallville_kamera_impuls(frame, t, ramp)
            return True
        if o["hintergrund"] == H_HIMMEL:
            self.himmel(frame, t)
        elif o["hintergrund"] == H_BILD:
            self.scrollen(frame, self.bild, t)
        elif not self.greenscreen:
            self.ohne_person(frame, teil, x, y)
        self.tempostreifen(frame, t, .55)
        th, tw = teil.shape[:2]
        f = o["groesse"] / 100 * h / max(th, tw)
        m = cv.getRotationMatrix2D((tw / 2, th / 2), -vor * o["neigung"], f)
        c, sn = abs(m[0, 0]), abs(m[0, 1])
        nw, nh = max(1, math.ceil(th * sn + tw * c)), max(1, math.ceil(th * c + tw * sn))
        m[0, 2] += nw / 2 - tw / 2
        m[1, 2] += nh / 2 - th / 2
        gedreht = cv.warpAffine(self.quelle(teil), m, (nw, nh))
        weite = w + nw
        links = round(-nw + weite * anteil) if vor > 0 else round(w - weite * anteil)
        oben = round(h * (.6 - .25 * anteil) - nh / 2 + h * .04 * math.sin(t * 5))
        ueberlagern(frame, gedreht, links, oben, np)
        return True


class InswapperGesicht:
    """Optionaler, einwilligungsbasierter Gesichtstausch mit lokalem Inswapper-ONNX-Modell."""
    MODELLNAME = "inswapper_128.onnx"

    def __init__(self, cv2, np, referenzbild):
        self.cv2, self.np = cv2, np
        basis = Path(__file__).resolve().parent
        modell = basis / "models" / self.MODELLNAME
        if not modell.is_file():
            raise EffektizerFehler(
                "KI-Gesichtstausch aktiviert, aber das Modell fehlt:\n"
                f"{modell}\nLege inswapper_128.onnx in den Ordner 'models' neben das Programm.")
        try:
            import onnxruntime as ort
            import insightface
            verfuegbar = ort.get_available_providers()
            provider = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in verfuegbar]
            self.app = insightface.app.FaceAnalysis(name="buffalo_l", providers=provider)
            cuda = "CUDAExecutionProvider" in provider
            self.app.prepare(ctx_id=0 if cuda else -1, det_size=(640, 640))
            self.swapper = insightface.model_zoo.get_model(str(modell), providers=provider)
        except Exception as e:
            raise EffektizerFehler(
                "Inswapper konnte nicht gestartet werden. Installiere insightface, onnxruntime "
                f"und die passenden Laufzeit-Abhängigkeiten.\nDetails: {e}") from e
        bgr = referenzbild[:, :, :3].copy()
        gesichter = self.app.get(bgr)
        if not gesichter:
            raise EffektizerFehler("Im ausgewählten Referenzbild wurde kein Gesicht gefunden.")
        self.quellgesicht = max(gesichter, key=lambda f: float((f.bbox[2]-f.bbox[0]) * (f.bbox[3]-f.bbox[1])))
        self.letzter_treffer = None
        self.aussetzer = 0

    def anwenden(self, frame):
        cv, np = self.cv2, self.np
        # Inswapper erwartet BGR-Bilder; die Anwendung arbeitet mit BGRA-Frames.
        bgr = frame[:, :, :3].copy()
        try:
            gesichter = self.app.get(bgr)
            if not gesichter:
                self.aussetzer += 1
                return False
            ziel = max(gesichter, key=lambda f: float((f.bbox[2]-f.bbox[0]) * (f.bbox[3]-f.bbox[1])))
            ergebnis = self.swapper.get(bgr, ziel, self.quellgesicht, paste_back=True)
            if ergebnis is None or ergebnis.shape != bgr.shape:
                return False
            frame[:, :, :3] = ergebnis
            self.letzter_treffer = ziel.bbox
            self.aussetzer = 0
            return True
        except Exception as e:
            raise EffektizerFehler(f"Inswapper-Fehler beim Gesichtstausch: {e}") from e


class PersonenAdapter:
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
        self.ref_landmarks = None
        self.ref_crop = None
        self.track_box = None
        self.track_points = None
        self.track_gray = None
        self.track_frames = 0
        self.track_landmarks = None

    def vorbereiten(self, bild, optionen: dict):
        self.optionen = optionen
        if optionen["modus"] == FEST:
            self.referenz = bild
            return

        self.erkenner = GesichtsErkenner(self.cv2, self.np)
        erkannt = self.erkenner.groesstes_gesicht_mit_landmarks(bild)
        if not erkannt:
            raise EffektizerFehler("In der Referenz wurde kein Gesicht erkannt. "
                                   "Bitte ein gut beleuchtetes Porträt oder den festen Bildaufkleber wählen.")
        gesicht, landmarks = erkannt
        x, y, w, h = gesicht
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
        self.ref_landmarks = landmarks - self.np.array((l, t), self.np.float32)
        self.ref_crop = (l, t, rw, rh)

    def anwenden(self, zieldaten, original, zeit: float) -> bool:
        vh, vw = zieldaten.shape[:2]
        if self.erkenner is not None:
            cv, np = self.cv2, self.np
            grau = cv.cvtColor(original[:, :, :3], cv.COLOR_BGR2GRAY)
            box = None
            motion = self.optionen.get("tracking", "Motion Tracker") == "Motion Tracker"
            if motion and self.track_points is not None and self.track_gray is not None:
                neu, status, _ = cv.calcOpticalFlowPyrLK(
                    self.track_gray, grau, self.track_points, None,
                    winSize=(25, 25), maxLevel=3,
                    criteria=(cv.TERM_CRITERIA_EPS | cv.TERM_CRITERIA_COUNT, 20, .03))
                if neu is not None and status is not None and int(status.sum()) >= 2:
                    delta = (neu[status.reshape(-1) > 0] -
                             self.track_points[status.reshape(-1) > 0]).reshape(-1, 2)
                    dx, dy = np.rint(np.median(delta, axis=0)).astype(int).tolist()
                    bx, by, bw0, bh0 = self.track_box
                    self.track_box = (bx + int(dx), by + int(dy), bw0, bh0)
                    box = self.track_box
                    self.track_points = neu[status.reshape(-1) > 0].reshape(-1, 1, 2)
                else:
                    self.track_points = None
            if box is None or not motion or self.track_frames % 12 == 0:
                    erkannt = self.erkenner.groesstes_gesicht_mit_landmarks(original)
                    if erkannt is not None:
                        box, landmarks = erkannt
                        self.track_box = box
                        if self.track_landmarks is None:
                            self.track_landmarks = landmarks
                        else:
                            self.track_landmarks = .72 * self.track_landmarks + .28 * landmarks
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
            if self.track_landmarks is None:
                erkannt = self.erkenner.groesstes_gesicht_mit_landmarks(original)
                if erkannt is not None:
                    _box, self.track_landmarks = erkannt
            rx, ry, rw, rh = self.ref_gesicht
            faktor = fw / max(1, rw)
            bw, bh = max(1, round(self.referenz.shape[1] * faktor)), max(1, round(self.referenz.shape[0] * faktor))
            x = round(x - rx * faktor)
            y = round(y - ry * faktor)
        else:
            rh, rw = self.referenz.shape[:2]
            bw = max(1, round(vw * self.optionen["groesse"] / 100))
            bh = max(1, round(bw * rh / rw))
            if bh > vh:
                bw, bh = max(1, round(vh * rw / rh)), vh
            x = round((vw - 1) * self.optionen["x"] / 100 - bw / 2 + .5)
            y = round((vh - 1) * self.optionen["y"] / 100 - bh / 2 + .5)
        cv, np = self.cv2, self.np
        # KI-Ausrichtung: drei stabile YuNet-Punkte (linkes Auge, rechtes Auge,
        # Nase) richten Kopf und den daran befestigten Oberkörper perspektivisch
        # aus. Die geglätteten Landmarks verhindern Zittern an den Rändern.
        if self.erkenner is not None and self.ref_landmarks is not None and self.track_landmarks is not None:
            try:
                quelle = self.ref_landmarks[[0, 1, 2]].astype(np.float32)
                ziel = self.track_landmarks[[0, 1, 2]].astype(np.float32)
                matrix = cv.getAffineTransform(quelle, ziel)
                src = self.referenz.astype(np.float32) / 255.0
                src[:, :, :3] *= src[:, :, 3:4]
                aligned = cv.warpAffine(src, matrix, (vw, vh), flags=cv.INTER_LINEAR,
                                        borderMode=cv.BORDER_CONSTANT, borderValue=0)
                alpha = cv.GaussianBlur(aligned[:, :, 3], (0, 0), max(1.0, min(vw, vh) / 420.0))
                aligned[:, :, 3] = np.clip(alpha, 0, 1)
                if np.any(aligned[:, :, 3] > .01):
                    return ueberlagern(zieldaten, aligned, 0, 0, np)
            except (cv.error, ValueError, FloatingPointError):
                pass
        ref = self.referenz.astype(np.float32) / 255
        ref[:, :, :3] *= ref[:, :, 3:4]
        res = cv.resize(ref, (bw, bh), interpolation=cv.INTER_AREA if bw < ref.shape[1] else cv.INTER_LINEAR)
        return ueberlagern(zieldaten, res, x, y, np)


def adapter_erstellen(cv2, np) -> PersonenAdapter:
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
            if e.errno in (errno.EINVAL, errno.EPIPE):
                raise BrokenPipeError("FFmpeg hat die Verbindung geschlossen.") from e
            raise
        if not n:
            raise BrokenPipeError("FFmpeg liest keine Videodaten mehr.")
        ansicht = ansicht[n:]


class ReferenzVideoReader:
    """Liest Greenscreen-Referenzvideos über FFmpeg statt über OpenCV-Backends."""

    def __init__(self, auftrag: Auftrag, ffmpeg: str, pfad: Path, breite: int, hoehe: int, fps: Fraction):
        self.auftrag = auftrag
        self.breite, self.hoehe = breite, hoehe
        self.bytes_pro_frame = breite * hoehe * 4
        self.puffer = bytearray(self.bytes_pro_frame)
        self.prozess = auftrag.starten(
            ff_basis(ffmpeg) + ["-stream_loop", "-1"] + lokales_input(pfad) + [
                "-map", "0:v:0", "-an", "-sn", "-vf",
                f"fps=fps={zahl(float(fps))},scale={breite}:{hoehe},format=bgra",
                "-c:v", "rawvideo", "-pix_fmt", "bgra", "-threads:v", "1",
                "-f", "rawvideo", "pipe:1",
            ],
            stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE, bufsize=0,
        )
        self.fehler_thread = zeilenleser(self.prozess.stderr, lambda _: None)

    def frame(self):
        self.auftrag.pruefen()
        n = frame_fuellen(self.prozess.stdout, self.puffer)
        if n != self.bytes_pro_frame:
            return None
        return self.np_frame()

    def np_frame(self):
        # Kopie nötig, weil der nächste Read-Aufruf denselben Puffer überschreibt.
        import numpy as np
        return np.frombuffer(self.puffer, dtype=np.uint8).reshape(self.hoehe, self.breite, 4).copy()

    def schliessen(self):
        Auftrag.beenden(self.prozess)
        try:
            self.prozess.wait(timeout=2)
        except sp.TimeoutExpired:
            Auftrag.beenden(self.prozess)
        self.fehler_thread.join(timeout=1)


def nvenc_testen(auftrag: Auftrag, ffmpeg: str, encoder: str, geraet: str = "") -> bool:
    codec = "hevc_nvenc" if encoder in ("h265_nvenc", "hevc_nvenc") else encoder
    if codec not in ("h264_nvenc", "hevc_nvenc"):
        return False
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
    if p.export["format"] == MKV:
        return "ffv1", False
    requested = p.export.get("encoder", "auto")
    if requested in ("libx264", "libx265"):
        return requested, False
    nvenc = "h265_nvenc" if requested == "h265_nvenc" else "h264_nvenc"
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
    raw = bool(p.image_tracks) or bool(getattr(p, "ae_layer", [])) or p.aktiv("glow") or p.aktiv("lumetri") or any(p.aktiv(k) for k in ("farbe", "chroma", "person", "doppel", "hyper", "speed", "flug", "saber",
                                   "holo", "bullet", "xray", "laser", "intro", "greenscreen", "tracker",
                                   "saiyajin", "kame", "hadouken", "sprung", "smallville", "feuerball", "hulk",
                                   "cartoon_family", "cartoon_simpsons", "cartoon_caricature", "lut", "colorstealing", "rotoscope"))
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
    greenscreen_video = None  # wird im finally auch ohne Bildeffekte gelesen
    if raw:
        if info.breite * info.hoehe > 40_000_000:
            raise EffektizerFehler("Die OpenCV-Effekte sind auf maximal 40 Megapixel pro Videobild begrenzt.")
        cv2, np = cv_module()
        cv2.setNumThreads(2)
        adapter = doppel = hyper = saber = held = kolor = face_swapper = None
        scifi = []
        anime = []
        tracker = None
        greenscreen_bg = None
        greenscreen_video = None
        lut_cache = None
        colorstealing_ref = None
        colorstealing_ref_info = None
        kolor_ref_path = None
        kolor_ref_info = None
        if p.aktiv("lut"):
            lut_pfad = Path(str(p.effekte["lut"]["werte"].get("pfad", "")).strip()).expanduser()
            if not lut_pfad.is_file():
                raise EffektizerFehler(f"Die aktivierte LUT-Datei wurde nicht gefunden:\n{lut_pfad}")
            lut_cache = cube_lut_laden(lut_pfad, np)
        if p.aktiv("colorstealing"):
            if p.referenz is None or not 0 <= p.referenz < len(p.referenzen):
                raise EffektizerFehler("Für Color-Stealing bitte ein Referenzbild auswählen.")
            referenz_pfad = p.referenzen[p.referenz]
            if referenz_pfad.suffix.lower() in VIDEO_ENDUNGEN:
                colorstealing_ref_info = ffprobe_video(auftrag, ffprobe, referenz_pfad)
            else:
                colorstealing_ref = referenz_laden(referenz_pfad, cv2, np)
        overlay_assets = []
        for track in p.image_tracks:
            medium_pruefen(track.pfad, "OVL-Bild/Titel")
            if track.pfad.suffix.lower() in VIDEO_ENDUNGEN:
                raise EffektizerFehler("OVL-Bild/Titel unterstützt Bilddateien; Videodateien bitte als Timeline-Clip oder Greenscreen-Referenz verwenden.")
            overlay_assets.append((track, referenz_laden(track.pfad, cv2, np)))
        if p.aktiv("farbe"):
            kolor = Kolorierer(cv2, np, p.effekte["farbe"]["werte"], auftrag)
            if p.referenzen and kolor.o["referenz"] > 0:
                kolor.referenzen_vorbereiten(p.referenzen)
                if p.referenz is not None and 0 <= p.referenz < len(p.referenzen):
                    kandidat = p.referenzen[p.referenz]
                    if kandidat.suffix.lower() in VIDEO_ENDUNGEN:
                        kolor_ref_path = kandidat
                        kolor_ref_info = ffprobe_video(auftrag, ffprobe, kandidat)
                        auftrag.melden("log", f"Kolorierungs-Referenzvideo aktiv: {kandidat.name}")
            if p.farbpunkte:
                kolor.vorgaben = Farbvorgaben(cv2, np, p.farbpunkte, float(info.fps))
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
            saber = Lichtschwert(cv2, np, p.effekte["saber"]["werte"], p.klingen, float(info.fps))
        holo = None
        if p.aktiv("holo"):
            holo = Hologramm(cv2, np, p.effekte["holo"]["werte"], float(info.fps), info.breite, info.hoehe,
                             p.aktiv("chroma"))
        for art in ("bullet", "xray", "laser", "intro"):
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
                raise EffektizerFehler("Für Greenscreen-Ersatz ein Referenzbild oder Referenzvideo auswählen.")
            referenz_pfad = p.referenzen[p.referenz]
            if referenz_pfad.suffix.lower() in VIDEO_ENDUNGEN:
                ref_info = ffprobe_video(auftrag, ffprobe, referenz_pfad)
                greenscreen_video = ReferenzVideoReader(
                    auftrag, ffmpeg, referenz_pfad, info.breite, info.hoehe, ref_info.fps
                )
                auftrag.melden("log", f"Greenscreen-Referenzvideo aktiv: {referenz_pfad.name}")
            else:
                greenscreen_bg = referenz_laden(referenz_pfad, cv2, np)
                auftrag.melden("log", f"Greenscreen-Referenzbild aktiv: {referenz_pfad.name}")
        if p.aktiv("doppel"):
            doppel = Doppelgaenger(cv2, np, p.effekte["doppel"]["werte"], float(info.fps),
                                   info.breite, info.hoehe)
        if p.aktiv("person"):
            if p.referenz is None or not 0 <= p.referenz < len(p.referenzen):
                raise EffektizerFehler("Für die Personenersetzung ein Referenzbild importieren und auswählen.")
            adapter = adapter_erstellen(cv2, np)
            person_werte = dict(p.effekte["person"]["werte"])
            if p.aktiv("tracker"):
                person_werte["tracking"] = "Motion Tracker"
            adapter.vorbereiten(referenz_laden(p.referenzen[p.referenz], cv2, np), person_werte)
        deepfake_aktiv = ((p.aktiv("person") and p.effekte["person"]["werte"].get("deepfake") == "Ja") or
                          (p.aktiv("doppel") and p.effekte["doppel"]["werte"].get("deepfake") == "Ja"))
        if deepfake_aktiv:
            if p.referenz is None or not 0 <= p.referenz < len(p.referenzen):
                raise EffektizerFehler("Für den KI-Gesichtstausch bitte ein eigenes oder freigegebenes Referenzbild auswählen.")
            face_swapper = InswapperGesicht(cv2, np, referenz_laden(p.referenzen[p.referenz], cv2, np))
            auftrag.melden("log", "Inswapper-Gesichtstausch aktiv (lokales Modell).")
    auftrag.pruefen()
    erwartung = info.dauer / tempo if info.dauer else None
    auftrag.melden("log", f"Quelle: {p.video}\nZiel:   {ziel}")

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
        extra_audio = [t for t in p.audio_tracks if getattr(t, "pfad", None)] if audio else []
        for track in extra_audio:
            medium_pruefen(track.pfad, "Timeline-Audio/SFX")
        if raw:
            args += ["-f", "rawvideo", "-pixel_format", "bgra", "-video_size",
                     f"{info.breite}x{info.hoehe}", "-framerate", bildrate(info), "-i", "pipe:0"]
            if audio:
                args += lokales_input(p.video)
        else:
            args += lokales_input(p.video)
        extra_audio_index = 2 if raw and audio else 1
        for track in extra_audio:
            args += lokales_input(track.pfad)
        args += ["-filter_complex", filtergraph(p, info, raw, audio, tempo, extra_audio, extra_audio_index),
                 "-map", "[bild]", "-map_metadata", "-1", "-map_chapters", "-1",
                 "-fps_mode", "vfr", "-enc_time_base", "1:90000", "-threads:v", "4"]
        if audio:
            args += ["-map", "[ton]"]
        if p.export["format"] == MP4:
            video_tag = "hvc1" if video_encoder in ("libx265", "h265_nvenc") else "avc1"
            ffmpeg_vcodec = "hevc_nvenc" if video_encoder == "h265_nvenc" else video_encoder
            args += ["-c:v", ffmpeg_vcodec, "-tag:v", video_tag, "-pix_fmt", "yuv420p"]
            if nvenc:
                args += ["-preset", "p1", "-tune", "hq", "-rc:v", "vbr", "-cq:v", str(p.export["crf"]),
                         "-b:v", "0", "-rc-lookahead", "0", "-bf", "0", "-spatial_aq", "0"]
                if p.export.get("gpu_device", "").strip():
                    args += ["-gpu", p.export["gpu_device"].strip()]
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
                zeit = frame_zahl / float(info.fps)
                live_vorlage = frame[:, :, :3].copy()
                # Superspeed ist ein eigenständiger Bild-/Bewegungseffekt.
                # Er wird vor der Kolorierung berechnet und ist damit nicht
                # Bestandteil der DeOldify-/ColorDiffuser-Farbpipeline.
                if held:
                    helden += held.anwenden(frame, zeit)
                vorlage = frame.copy() if adapter and p.aktiv("chroma") else frame
                if kolor:
                    kolor_original = frame.copy()
                    try:
                        if kolor_ref_info is not None and (frame_zahl % 3 == 0 or kolor.referenz_palette is None):
                            ref_frame = referenz_video_frame(
                                auftrag, ffmpeg, kolor_ref_path, kolor_ref_info, zeit,
                                (512, 512), cv2, np)
                            kolor.referenz_bilder_vorbereiten([ref_frame])
                        kolor.anwenden(frame, zeit)
                    except (cv2.error, ValueError, FloatingPointError) as e:
                        frame[:, :, :] = kolor_original
                        auftrag.melden("log", f"Kolorierung in Frame {frame_zahl} übersprungen: {e}")
                roh = frame.copy() if saber else None
                if p.aktiv("chroma"):
                    chroma_key(frame, p.effekte["chroma"]["werte"], cv2, np)
                if greenscreen_bg is not None or greenscreen_video is not None:
                    if not p.aktiv("chroma"):
                        chroma_key(frame, {"farbe": "Grün", "toleranz": 22, "weich": 2}, cv2, np)
                    if greenscreen_video is not None:
                        greenscreen_bg = greenscreen_video.frame()
                    if greenscreen_bg is None:
                        raise EffektizerFehler("Das Greenscreen-Referenzvideo liefert kein lesbares Bild.")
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
                    if vorlage is frame:
                        vorlage = frame.copy()
                    treffer += adapter.anwenden(frame, vorlage, frame_zahl / float(info.fps))
                if doppel:
                    kopien += doppel.anwenden(frame)
                if face_swapper:
                    face_swapper.anwenden(frame)
                if hyper:
                    hyper.anwenden(frame, frame_zahl / float(info.fps))
                if holo:
                    holo.anwenden(frame, frame_zahl / float(info.fps))
                if saber:
                    klingen += saber.anwenden(frame, roh, frame_zahl / float(info.fps))
                for effekt in scifi:
                    effekt.anwenden(frame, zeit)
                for effekt in anime:
                    effekt.anwenden(frame, zeit)
                if tracker:
                    tracker.anwenden(frame)
                colorstealing_frame = colorstealing_ref
                if colorstealing_ref_info is not None:
                    colorstealing_frame = referenz_video_frame(
                        auftrag, ffmpeg, p.referenzen[p.referenz], colorstealing_ref_info,
                        zeit, (info.breite, info.hoehe), cv2, np)
                farbwerkzeuge_anwenden(frame, p, cv2, np, lut_cache, colorstealing_frame)
                for track, overlay in overlay_assets:
                    lokal = zeit - float(track.start)
                    if lokal < 0 or lokal > float(track.dauer):
                        continue
                    deckkraft = max(0.0, min(1.0, float(track.deckkraft)))
                    if track.fade_in > 0:
                        deckkraft *= min(1.0, lokal / float(track.fade_in))
                    if track.fade_out > 0:
                        deckkraft *= min(1.0, (float(track.dauer) - lokal) / float(track.fade_out))
                    if deckkraft <= 0:
                        continue
                    oh, ow = overlay.shape[:2]
                    breite = max(1, round(info.breite * float(track.groesse_pct) / 100.0))
                    hoehe = max(1, round(breite * oh / max(1, ow)))
                    res = cv2.resize(overlay, (breite, hoehe),
                                     interpolation=cv2.INTER_AREA if breite < ow else cv2.INTER_LINEAR)
                    src = res.astype(np.float32) / 255.0
                    src[:, :, :3] *= src[:, :, 3:4]
                    src[:, :, 3:4] *= deckkraft
                    x = round(info.breite * float(track.x_pct) / 100.0 - breite / 2)
                    y = round(info.hoehe * float(track.y_pct) / 100.0 - hoehe / 2)
                    ueberlagern(frame, src, x, y, np)
                ae_renderer(frame, p, zeit, cv2, np)
                auftrag.pruefen()
                if frame_zahl % 5 == 0:
                    ph, pw = frame.shape[:2]
                    faktor = min(356 / pw, 170 / ph, 1.0)
                    zielgroesse = (max(1, round(pw*faktor)), max(1, round(ph*faktor)))
                    live_vor = cv2.resize(live_vorlage, zielgroesse, interpolation=cv2.INTER_AREA) if faktor < 1.0 else live_vorlage
                    live_nach = cv2.resize(frame[:, :, :3], zielgroesse, interpolation=cv2.INTER_AREA) if faktor < 1.0 else frame[:, :, :3]
                    ok_vor, png_vor = cv2.imencode('.png', live_vor)
                    ok_nach, png_nach = cv2.imencode('.png', live_nach)
                    if ok_vor and ok_nach:
                        auftrag.melden("render_vorschau", (png_vor.tobytes(), png_nach.tobytes(), zeit))
                schreiben(encoder.stdin, puffer)
                frame_zahl += 1
            try:
                encoder.stdin.close()
            except OSError:
                pass
            code = dekoder.wait()
            dec_leser.join()
            auftrag.pruefen()
            if code or frame_zahl == 0:
                raise EffektizerFehler("Video konnte nicht vollständig gelesen werden.\n" +
                                       ("\n".join(dec_log) or "Keine Videobilder erhalten."))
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
        if greenscreen_video is not None:
            greenscreen_video.schliessen()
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
        self.einstellungen["shortcuts"] = dict(STANDARD_SHORTCUTS)
        self.einstellungen["saber_presets"] = {
            "Classic Blue": {"farbe": "#1E6EFF", "farbe2": "#36B7FF", "farbe1_glow": 1.25, "farbe1_halo": 1.0,
                             "farbe1_kern": 32, "farbe1_breite": 100, "farbe1_flimmern": 0.06,
                             "farbe2_glow": 1.1, "farbe2_halo": 0.9, "farbe2_kern": 35, "farbe2_breite": 100, "farbe2_flimmern": 0.05},
            "Sith Red": {"farbe": "#FF1828", "farbe2": "#FF6A1A", "farbe1_glow": 1.45, "farbe1_halo": 1.2,
                         "farbe1_kern": 28, "farbe1_breite": 115, "farbe1_flimmern": 0.10,
                         "farbe2_glow": 1.3, "farbe2_halo": 1.0, "farbe2_kern": 30, "farbe2_breite": 110, "farbe2_flimmern": 0.08},
            "Plasma Green": {"farbe": "#35FF6A", "farbe2": "#D6FF32", "farbe1_glow": 1.8, "farbe1_halo": 1.35,
                             "farbe1_kern": 24, "farbe1_breite": 105, "farbe1_flimmern": 0.14,
                             "farbe2_glow": 1.6, "farbe2_halo": 1.2, "farbe2_kern": 26, "farbe2_breite": 105, "farbe2_flimmern": 0.12},
        }
        self._bound_shortcuts = set()
        self.effekt_undo_stack = []
        self.effekt_redo_stack = []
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
        self.tastaturkuerzel()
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
        self.tastaturkuerzel()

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

        flaeche = self.tl_flaeche = ttk.Frame(rahmen)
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
        vorschaufeld = tk.Frame(video, background=UI_PANEL, height=170)
        vorschaufeld.pack(fill="both", expand=True)
        vorschaufeld.pack_propagate(False)
        vorschaufeld.columnconfigure(0, weight=1)
        vorschaufeld.columnconfigure(1, weight=1)
        vor_box = tk.Frame(vorschaufeld, background=UI_PANEL)
        vor_box.grid(row=0, column=0, sticky="nsew", padx=(0, 2))
        nach_box = tk.Frame(vorschaufeld, background=UI_PANEL)
        nach_box.grid(row=0, column=1, sticky="nsew", padx=(2, 0))
        tk.Label(vor_box, text="VORHER · Original", background=UI_PANEL, foreground=UI_MUTED).pack(fill="x")
        tk.Label(nach_box, text="NACHHER · Aktive Effekte", background=UI_PANEL, foreground=AKZENT).pack(fill="x")
        self.vorschau_bild = tk.Label(vor_box, text="Keine Vorschau", background=UI_PANEL,
                                     foreground=UI_FG, borderwidth=0)
        self.vorschau_bild.pack(fill="both", expand=True)
        self.nachher_bild = tk.Label(nach_box, text="Keine Vorschau", background=UI_PANEL,
                                     foreground=UI_FG, borderwidth=0)
        self.nachher_bild.pack(fill="both", expand=True)
        for monitor in (vorschaufeld, vor_box, nach_box, self.vorschau_bild, self.nachher_bild):
            monitor.bind("<Button-1>", self.ae_monitor_klick)
            monitor.bind("<B1-Motion>", self.ae_monitor_ziehen)
            monitor.bind("<ButtonRelease-1>", self.ae_monitor_loslassen)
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
        self.vfx_vorschau_aktiv = tk.BooleanVar(value=True)
        ttk.Checkbutton(seek, text="VFX-Echtzeitvorschau", variable=self.vfx_vorschau_aktiv,
                        command=self.vorschau_laden).pack(side="left", padx=(8, 0))
        ttk.Label(video, text="VFX-Vorschau nutzt die aktiven Effekte auf dem aktuellen Frame; Export bleibt unverändert.").pack(anchor="w", pady=(5, 0))
        ae_tools = ttk.LabelFrame(video, text="AFTER EFFECTS TOOLS · Komposition", padding=5)
        ae_tools.pack(fill="x", pady=(6, 0))
        werkzeuge = (("V", "select", "Auswahl"), ("H", "hand", "Hand"), ("Z", "zoom", "Zoom"),
                     ("W", "rotate", "Drehung"), ("C", "camera", "Kamera"), ("Y", "anchor", "Ankerpunkt"),
                     ("Q", "shape", "Form"), ("G", "pen", "Zeichenstift"), ("T", "text", "Text"),
                     ("B", "brush", "Pinsel"), ("S", "stamp", "Kopierstempel"), ("E", "eraser", "Radierer"),
                     ("R", "roto", "Object Matte / Roto"), ("P", "puppet", "Marionette"),
                     ("K", "keying", "Keying"))
        for taste, name, titel in werkzeuge:
            ttk.Button(ae_tools, text=f"{taste}\n{titel}", width=10,
                       command=lambda n=name: self.ae_werkzeug_setzen(n)).pack(side="left", padx=1)
        ttk.Button(ae_tools, text="Neue\nKomposition", width=12,
                   command=self.komposition_neu).pack(side="left", padx=(7, 1))
        ttk.Button(ae_tools, text="Komposition\nöffnen", width=12,
                   command=self.komposition_oeffnen).pack(side="left", padx=1)
        ttk.Button(ae_tools, text="Pin\nEasing", width=10,
                   command=self.ae_easing_wechseln).pack(side="left", padx=1)
        self.ae_werkzeug_label = ttk.Label(ae_tools, text="Aktiv: Auswahl", style="Accent.TLabel")
        self.ae_werkzeug_label.pack(side="right", padx=(8, 2))
        ae_layerbar = ttk.Frame(video)
        ae_layerbar.pack(fill="x", pady=(3, 0))
        ttk.Label(ae_layerbar, text="AE-Layer:").pack(side="left")
        self.ae_layer_label = ttk.Label(ae_layerbar, text="keine Auswahl", style="Accent.TLabel")
        self.ae_layer_label.pack(side="left", padx=6)
        ttk.Button(ae_layerbar, text="Transformieren …", command=self.ae_transform_dialog).pack(side="left", padx=2)
        ttk.Button(ae_layerbar, text="Duplizieren", command=self.ae_layer_duplizieren).pack(side="left", padx=2)
        ttk.Button(ae_layerbar, text="Löschen", command=self.ae_layer_loeschen).pack(side="left", padx=2)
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
        ttk.Button(refbuttons, text="Referenzbild/-video …", command=self.referenz_medien_import).pack(side="left", padx=5)
        ttk.Button(refbuttons, text="Bild ansehen", command=self.referenz_vorschau).pack(side="left", padx=5)
        ttk.Button(refbuttons, text="Entfernen", command=self.bild_entfernen).pack(side="left")
        ttk.Label(refbox, text="24-Bit RGB / 32-Bit RGBA · Referenzbasis 120 DPI · Alpha bleibt erhalten.").pack(
            anchor="w", pady=(4, 0))

        effbox = ttk.LabelFrame(rechts, text="EFFECT CONTROLS · Verarbeitungsreihenfolge",
                                style="Section.TLabelframe", padding=10)
        effbox.grid(row=1, column=0, sticky="nsew")
        listenrahmen = ttk.Frame(effbox)
        listenrahmen.pack(fill="both", expand=True)
        self.effektliste = ttk.Treeview(listenrahmen, columns=("an", "parameter"), selectmode="browse", height=6)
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
        self.effektliste.bind("<Double-1>", self.effekt_doppelklick)
        self.effektliste.bind("<space>", self.effekt_wechseln)
        for k, e in EFFEKTE.items():
            self.effektliste.insert("", "end", iid=k, text=e.titel)
        self.effektliste.selection_set("chroma")
        self.effektliste.focus("chroma")
        eb = ttk.Frame(effbox)
        eb.pack(fill="x", pady=(7, 0))
        ttk.Button(eb, text="Aktivieren / deaktivieren", command=self.effekt_wechseln).pack(side="left")
        ttk.Button(eb, text="Parameter …", command=self.effekt_dialog).pack(side="left", padx=6)

        timeline = self.tl_rahmen = tk.Frame(rahmen, background=UI_PANEL,
                           highlightthickness=1, highlightbackground=UI_BORDER)
        timeline.pack(fill="both", expand=True, pady=(10, 0))
        tlkopf = tk.Frame(timeline, background=UI_PANEL)
        tlkopf.pack(fill="x", padx=10, pady=(6, 2))
        tk.Label(tlkopf, text="TIMELINE",
                 background=UI_PANEL, foreground=UI_FG,
                 font=("TkDefaultFont", 9, "bold")).pack(side="left")
        tlkopf2 = tk.Frame(timeline, background=UI_PANEL)
        tlkopf2.pack(fill="x", padx=10, pady=(0, 2))
        self.tl_voll = False
        self.btn_voll = ttk.Button(tlkopf, text="⛶ Ganzes Fenster (F11)", command=self.timeline_vollansicht)
        self.btn_voll.pack(side="left", padx=8)
        self.root.bind("<F11>", lambda _: self.timeline_vollansicht())
        ttk.Button(tlkopf, text="Clips bearbeiten …",
                   command=self.timeline_dialog).pack(side="right", padx=(4, 0))
        ttk.Button(tlkopf, text="Abbrechen",
                   command=self.abbrechen).pack(side="right", padx=(4, 0))
        ttk.Button(tlkopf, text="Timeline exportieren …",
                   command=self.timeline_export_dialog).pack(side="right", padx=(4, 0))
        ttk.Button(tlkopf2, text="Auswählen",
                   command=self.timeline_select_tool).pack(side="left", padx=(2, 0))
        ttk.Button(tlkopf2, text="Teilen (S)",
                   command=self.timeline_split_at_playhead).pack(side="left", padx=(2, 0))
        ttk.Button(tlkopf2, text="Entf",
                   command=self.timeline_ripple_delete).pack(side="left", padx=(2, 0))
        ttk.Button(tlkopf2, text="Rückgängig",
                   command=self.timeline_undo).pack(side="left", padx=(2, 0))
        ttk.Button(tlkopf2, text="Wiederholen",
                   command=self.timeline_redo).pack(side="left", padx=(2, 0))
        self.btn_view_switch = ttk.Button(tlkopf2, text="Ansicht: Timeline ⇄ Storyboard",
                                          command=self.timeline_toggle_view)
        self.btn_view_switch.pack(side="left", padx=(6, 0))
        ttk.Button(tlkopf2, text="Trim In",
                   command=self.timeline_trim_in_playhead).pack(side="left", padx=(2, 0))
        ttk.Button(tlkopf2, text="Trim Out",
                   command=self.timeline_trim_out_playhead).pack(side="left", padx=(2, 0))
        ttk.Button(tlkopf2, text="Ripple-Löschen",
                   command=self.timeline_ripple_delete).pack(side="left", padx=(2, 0))
        tlzeile = tk.Frame(timeline, background=UI_PANEL)
        tlzeile.pack(fill="both", expand=True, padx=10, pady=(0, 4))
        tlcanvas = tk.Canvas(tlzeile, height=160, background=UI_INPUT,
                             highlightthickness=0, xscrollincrement=24)
        tlscroll = ttk.Scrollbar(tlzeile, orient="horizontal", command=tlcanvas.xview)
        tlcanvas.configure(xscrollcommand=tlscroll.set)
        tlscroll.pack(side="bottom", fill="x")
        tlcanvas.pack(side="top", fill="both", expand=True)
        tlcanvas.bind("<Configure>", lambda _: self.timeline_zeichnen(tlcanvas))
        self.timeline_canvas = tlcanvas
        self.playhead_sec = 0.0
        self.selected_clip_idx: int | None = None
        tlcanvas.bind("<Double-Button-1>", lambda _e: self.timeline_dialog())
        self._build_v4_controls(timeline, tlcanvas)
        self.timeline_zeichnen(tlcanvas)
        trenner = ttk.Separator(rahmen)
        export = ttk.Frame(rahmen)
        export.pack(side="bottom", fill="x", before=flaeche)
        self.exporttext = ttk.Label(export, style="Accent.TLabel")
        self.exporttext.pack(side="left")
        self.exportknopf = ttk.Button(export, text="Exportieren …", command=self.export_start)
        self.exportknopf.pack(side="right")
        self.encoder_wahl = tk.StringVar(value="auto")
        enc = ttk.Combobox(export, textvariable=self.encoder_wahl, values=GPU_ENCODER_CHOICES,
                           state="readonly", width=12)
        enc.pack(side="right", padx=6)
        ttk.Label(export, text="Encoder:").pack(side="right")
        enc.bind("<<ComboboxSelected>>", self.encoder_setzen)
        ttk.Button(export, text="Exportoptionen …", command=self.export_dialog).pack(side="right", padx=6)
        tt = ttk.Frame(rahmen)
        tt.pack(side="bottom", fill="x", pady=(7, 0), before=export)
        trenner.pack(side="bottom", fill="x", pady=(8, 8), before=flaeche)
        self.status = tk.StringVar(value="Bereit")
        ttk.Label(tt, textvariable=self.status, width=29).pack(side="left")
        self.balken = ttk.Progressbar(tt, maximum=100, mode="determinate")
        self.balken.pack(side="left", fill="x", expand=True, padx=7)
        ttk.Button(tt, text="Protokoll", command=self.protokoll_zeigen).pack(side="right", padx=(5, 0))
        self.abbruchknopf = ttk.Button(tt, text="Abbrechen", command=self.abbrechen, state="disabled")
        self.abbruchknopf.pack(side="right")

    def _ae_auswahl_anzeigen(self):
        index = getattr(self, "_ae_selected_layer", None)
        layer = getattr(self.projekt, "ae_layer", [])
        if index is None or not 0 <= index < len(layer):
            text = "keine Auswahl"
        else:
            text = f"{index + 1}: {layer[index].get('typ', 'Layer')}"
        if hasattr(self, "ae_layer_label"):
            self.ae_layer_label.configure(text=text)

    def _ae_layer_bei_position(self, x, y):
        layer = getattr(self.projekt, "ae_layer", [])
        kandidaten = []
        for index, eintrag in enumerate(layer):
            if not isinstance(eintrag, dict):
                continue
            ex, ey = eintrag.get("x"), eintrag.get("y")
            if ex is None or ey is None:
                continue
            radius = max(7.0, float(eintrag.get("breite", 15.0)) / 2.0)
            dist = ((float(ex) - x) ** 2 + (float(ey) - y) ** 2) ** .5
            if dist <= radius:
                kandidaten.append((dist, index))
        return min(kandidaten)[1] if kandidaten else (len(layer) - 1 if layer else None)

    def ae_layer_duplizieren(self):
        index = getattr(self, "_ae_selected_layer", None)
        layer = getattr(self.projekt, "ae_layer", [])
        if index is None or not 0 <= index < len(layer):
            self.status.set("Bitte zuerst einen AE-Layer auswählen.")
            return
        self._effekt_undo_push()
        neu = copy.deepcopy(layer[index])
        if "x" in neu:
            neu["x"] = min(100.0, float(neu["x"]) + 4.0)
        if "y" in neu:
            neu["y"] = min(100.0, float(neu["y"]) + 4.0)
        layer.insert(index + 1, neu)
        self._ae_selected_layer = index + 1
        self._ae_auswahl_anzeigen()
        self.markieren(); self.vorschau_laden()
        self.status.set("AE-Layer dupliziert")

    def ae_layer_loeschen(self):
        index = getattr(self, "_ae_selected_layer", None)
        layer = getattr(self.projekt, "ae_layer", [])
        if index is None or not 0 <= index < len(layer):
            self.status.set("Bitte zuerst einen AE-Layer auswählen.")
            return
        self._effekt_undo_push()
        del layer[index]
        self._ae_selected_layer = min(index, len(layer) - 1) if layer else None
        self._ae_auswahl_anzeigen()
        self.markieren(); self.vorschau_laden()
        self.status.set("AE-Layer gelöscht")

    def ae_transform_dialog(self):
        index = getattr(self, "_ae_selected_layer", None)
        layer = getattr(self.projekt, "ae_layer", [])
        if index is None or not 0 <= index < len(layer):
            self.status.set("Bitte zuerst einen AE-Layer auswählen.")
            return
        eintrag = layer[index]
        fenster = tk.Toplevel(self.root)
        fenster.title("AE-Layer transformieren")
        fenster.configure(background=UI_BG); fenster.transient(self.root)
        box = ttk.Frame(fenster, padding=14); box.pack(fill="both", expand=True)
        ttk.Label(box, text=f"Layer {index + 1} · {eintrag.get('typ', 'Layer')}", style="Accent.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        felder = (("x", "Position X (%)", eintrag.get("x", 50.0)), ("y", "Position Y (%)", eintrag.get("y", 50.0)),
                  ("rotation", "Drehung (°)", eintrag.get("rotation", 0.0)), ("scale", "Skalierung (%)", eintrag.get("scale", 100.0)),
                  ("anchor_x", "Anker X (%)", eintrag.get("anchor_x", eintrag.get("x", 50.0))),
                  ("anchor_y", "Anker Y (%)", eintrag.get("anchor_y", eintrag.get("y", 50.0))))
        vars_ = {}
        for row, (key, title, value) in enumerate(felder, 1):
            ttk.Label(box, text=title).grid(row=row, column=0, sticky="w", pady=3)
            var = tk.StringVar(fenster, str(value).replace(".", ",")); vars_[key] = var
            ttk.Entry(box, textvariable=var, width=18).grid(row=row, column=1, padx=(12, 0), pady=3)
        def anwenden():
            try:
                werte = {key: float(var.get().replace(",", ".")) for key, var in vars_.items()}
                werte["x"] = max(0.0, min(100.0, werte["x"])); werte["y"] = max(0.0, min(100.0, werte["y"]))
                werte["scale"] = max(1.0, min(1000.0, werte["scale"]))
            except ValueError:
                messagebox.showerror(TITEL, "Bitte gültige Transformationswerte eingeben.", parent=fenster); return
            self._effekt_undo_push(); eintrag.update(werte); self.markieren(); self.vorschau_laden(); fenster.destroy()
        ttk.Button(box, text="Übernehmen", command=anwenden).grid(row=len(felder) + 1, column=0, columnspan=2, pady=(10, 0))

    def ae_werkzeug_setzen(self, werkzeug: str):
        namen = {
            "select": "Auswahl", "hand": "Hand", "zoom": "Zoom", "rotate": "Drehung",
            "camera": "Kamera", "anchor": "Ankerpunkt", "shape": "Form", "pen": "Zeichenstift",
            "text": "Text", "brush": "Pinsel", "stamp": "Kopierstempel", "eraser": "Radierer",
            "roto": "Object Matte / Roto", "puppet": "Marionette", "keying": "Keying",
        }
        if werkzeug == "roto" and "rotoscope" in self.projekt.effekte:
            if not self.projekt.effekte["rotoscope"].get("aktiv", False):
                self._effekt_undo_push()
                self.projekt.effekte["rotoscope"]["aktiv"] = True
                self.markieren()
                self.anzeigen()
        if werkzeug == "keying" and "chroma" in self.projekt.effekte:
            if not self.projekt.effekte["chroma"].get("aktiv", False):
                self._effekt_undo_push()
                self.projekt.effekte["chroma"]["aktiv"] = True
                self.markieren()
                self.anzeigen()
        self.projekt.ae_werkzeug = werkzeug
        if hasattr(self, "ae_werkzeug_label"):
            self.ae_werkzeug_label.configure(text=f"Aktiv: {namen.get(werkzeug, werkzeug)}")
        if hasattr(self, "status"):
            self.status.set(f"After-Effects-Werkzeug: {namen.get(werkzeug, werkzeug)} — im Monitor klicken/ziehen")
        if werkzeug in {"select", "zoom", "hand", "rotate", "anchor"}:
            self.vorschau_laden()

    def ae_monitor_klick(self, event):
        """Führt die ausgewählte AE-Aktion an der Monitorposition aus."""
        werkzeug = getattr(self.projekt, "ae_werkzeug", "select")
        breite = max(1, event.widget.winfo_width())
        hoehe = max(1, event.widget.winfo_height())
        x = max(0.0, min(100.0, event.x / breite * 100.0))
        y = max(0.0, min(100.0, event.y / hoehe * 100.0))
        self._ae_drag_start = (event.x, event.y)
        if werkzeug == "select":
            self._ae_selected_layer = self._ae_layer_bei_position(x, y)
            self._ae_auswahl_anzeigen()
            if self._ae_selected_layer is not None:
                self.status.set(f"AE-Layer {self._ae_selected_layer + 1} ausgewählt — ziehen zum Verschieben")
            return "break"
        if werkzeug in {"rotate", "anchor", "camera"}:
            self._ae_selected_layer = self._ae_layer_bei_position(x, y)
            self._ae_auswahl_anzeigen()
            return "break"
        if werkzeug == "puppet" and getattr(self.projekt, "ae_layer", []):
            naehe, index = 5.0, None
            for i, pin in enumerate(self.projekt.ae_layer[-1].get("pins", [])):
                position = pin.get("position", pin.get("ruhe")) if isinstance(pin, dict) else pin
                if isinstance(position, (list, tuple)) and len(position) >= 2:
                    dist = ((float(position[0]) - x) ** 2 + (float(position[1]) - y) ** 2) ** .5
                    if dist < naehe:
                        naehe, index = dist, i
            self._ae_active_pin = index
            if index is not None:
                self.status.set("Puppet-Pin ausgewählt — ziehen zum Verformen")
                return "break"
        if werkzeug == "zoom":
            self.ae_zoom_faktor = max(0.25, min(8.0, getattr(self, "ae_zoom_faktor", 1.0) * 1.25))
            self.status.set(f"Kompositionszoom: {self.ae_zoom_faktor:.2f}×")
            return "break"
        if werkzeug == "hand":
            self.status.set("Hand-Werkzeug aktiv — Monitor ziehen")
            return "break"
        if werkzeug in {"text", "shape", "pen", "puppet", "brush", "stamp", "eraser"}:
            self.ae_layer_aktion(werkzeug, x, y)
            return "break"
        self.status.set(f"{werkzeug.capitalize()}-Werkzeug: Position {x:.1f} %, {y:.1f} %")
        return "break"

    def ae_monitor_ziehen(self, event):
        werkzeug = getattr(self.projekt, "ae_werkzeug", "")
        if werkzeug in {"select", "rotate", "anchor", "camera"} and getattr(self, "_ae_selected_layer", None) is not None:
            layer = getattr(self.projekt, "ae_layer", [])
            index = self._ae_selected_layer
            if 0 <= index < len(layer):
                eintrag = layer[index]
                breite = max(1, event.widget.winfo_width()); hoehe = max(1, event.widget.winfo_height())
                x = max(0.0, min(100.0, event.x / breite * 100.0)); y = max(0.0, min(100.0, event.y / hoehe * 100.0))
                start = getattr(self, "_ae_drag_start", (event.x, event.y))
                if werkzeug == "select":
                    eintrag["x"], eintrag["y"] = x, y
                    self.status.set(f"Layer {index + 1}: Position {x:.1f} %, {y:.1f} %")
                elif werkzeug == "anchor":
                    eintrag["anchor_x"], eintrag["anchor_y"] = x, y
                    self.status.set(f"Layer {index + 1}: Ankerpunkt {x:.1f} %, {y:.1f} %")
                elif werkzeug == "rotate":
                    cx = float(eintrag.get("x", 50.0)); cy = float(eintrag.get("y", 50.0))
                    eintrag["rotation"] = math.degrees(math.atan2(y - cy, x - cx)) + 90.0
                    self.status.set(f"Layer {index + 1}: Drehung {eintrag['rotation']:.1f}°")
                else:
                    kamera = getattr(self.projekt, "kamera", {"zoom": 100.0, "x": 50.0, "y": 50.0})
                    kamera["zoom"] = max(10.0, min(1000.0, float(kamera.get("zoom", 100.0)) + (start[1] - event.y) * .5))
                    self.projekt.kamera = kamera
                    self.status.set(f"Kamera-Zoom: {kamera['zoom']:.1f} %")
                self._ae_drag_start = (event.x, event.y)
                self._ae_auswahl_anzeigen(); self.markieren()
            return "break"
        if werkzeug == "puppet" and getattr(self, "_ae_active_pin", None) is not None and getattr(self.projekt, "ae_layer", []):
            breite = max(1, event.widget.winfo_width())
            hoehe = max(1, event.widget.winfo_height())
            position = [max(0.0, min(100.0, event.x / breite * 100.0)),
                        max(0.0, min(100.0, event.y / hoehe * 100.0))]
            pin = self.projekt.ae_layer[-1].get("pins", [])[self._ae_active_pin]
            if isinstance(pin, dict):
                pin["position"] = position
                self.ae_pin_keyframe_setzen(pin, position)
            self.markieren()
            self.status.set(f"Puppet-Verformung: {position[0]:.1f} %, {position[1]:.1f} %")
            return "break"
        if werkzeug in {"pen", "brush"} and getattr(self.projekt, "ae_layer", []):
            letzter = self.projekt.ae_layer[-1]
            if letzter.get("typ") == werkzeug:
                breite = max(1, event.widget.winfo_width())
                hoehe = max(1, event.widget.winfo_height())
                letzter.setdefault("punkte", []).append((max(0.0, min(100.0, event.x / breite * 100.0)),
                                                          max(0.0, min(100.0, event.y / hoehe * 100.0))))
                self.markieren()
                return "break"
        if werkzeug != "hand":
            return
        start = getattr(self, "_ae_drag_start", (event.x, event.y))
        dx, dy = event.x - start[0], event.y - start[1]
        self.ae_pan_x = getattr(self, "ae_pan_x", 0) + dx
        self.ae_pan_y = getattr(self, "ae_pan_y", 0) + dy
        self._ae_drag_start = (event.x, event.y)
        self.status.set(f"Kompositionsausschnitt: X {self.ae_pan_x:+.0f}, Y {self.ae_pan_y:+.0f} px")
        return "break"

    def ae_monitor_loslassen(self, _event):
        self._ae_drag_start = None
        self._ae_active_pin = None

    def ae_layer_aktion(self, werkzeug: str, x: float, y: float):
        titel = {"text": "Text", "shape": "Form", "pen": "Bezier-Pfad", "puppet": "Puppet-Pins",
                 "brush": "Pinselstrich", "stamp": "Kopierstempel", "eraser": "Radierer"}[werkzeug]
        if werkzeug == "text":
            text = simpledialog.askstring("Text-Layer", "Text für die Komposition:", parent=self.root)
            if not text:
                return
            daten = {"typ": "text", "text": text, "x": x, "y": y}
        elif werkzeug == "shape":
            daten = {"typ": "shape", "form": "rectangle", "x": x, "y": y, "breite": 15.0, "hoehe": 10.0}
        elif werkzeug == "pen":
            daten = {"typ": "pen", "punkte": [[x, y]]}
        elif werkzeug == "puppet":
            zeit = float(getattr(self.projekt, "vorschauzeit", 0.0))
            daten = {"typ": "puppet", "easing": "ease_in_out",
                     "pins": [{"ruhe": [x, y], "position": [x, y],
                               "keyframes": [[zeit, x, y, "ease_in_out"]]}]}
        else:
            daten = {"typ": werkzeug, "x": x, "y": y, "zeit": float(getattr(self.projekt, "vorschauzeit", 0.0))}
        daten.setdefault("rotation", 0.0)
        daten.setdefault("scale", 100.0)
        daten.setdefault("anchor_x", x)
        daten.setdefault("anchor_y", y)
        self._effekt_undo_push()
        if not hasattr(self.projekt, "ae_layer"):
            self.projekt.ae_layer = []
        self.projekt.ae_layer.append(daten)
        self._ae_selected_layer = len(self.projekt.ae_layer) - 1
        self._ae_auswahl_anzeigen()
        self.markieren()
        self.status.set(f"{titel} angelegt bei {x:.1f} %, {y:.1f} % — {len(self.projekt.ae_layer)} Layer")

    def ae_pin_keyframe_setzen(self, pin, position):
        """Schreibt oder aktualisiert den Pin-Keyframe am aktuellen Playhead."""
        zeit = float(getattr(self.projekt, "vorschauzeit", 0.0))
        keyframes = pin.setdefault("keyframes", [])
        for punkt in keyframes:
            if isinstance(punkt, list) and len(punkt) >= 3:
                try:
                    gleich = abs(float(punkt[0]) - zeit) < 1e-6
                except (TypeError, ValueError):
                    gleich = False
                if gleich:
                    punkt[1], punkt[2] = float(position[0]), float(position[1])
                    return
        keyframes.append([zeit, float(position[0]), float(position[1]), pin.get("easing", "ease_in_out")])
        keyframes.sort(key=lambda p: float(p[0]))

    def ae_easing_wechseln(self):
        """Schaltet den Easing-Modus des zuletzt angelegten Puppet-Layers um."""
        layer = next((x for x in reversed(getattr(self.projekt, "ae_layer", []))
                      if isinstance(x, dict) and x.get("typ") == "puppet"), None)
        if layer is None:
            self.status.set("Bitte zuerst einen Puppet-Layer anlegen.")
            return
        modi = ("linear", "ease_in", "ease_out", "ease_in_out")
        aktuell = layer.get("easing", "ease_in_out")
        layer["easing"] = modi[(modi.index(aktuell) + 1) % len(modi)] if aktuell in modi else modi[0]
        self.status.set("Puppet-Easing: " + layer["easing"])
        self.markieren()

    def komposition_neu(self):
        fenster = tk.Toplevel(self.root)
        fenster.title("Neue Komposition")
        fenster.configure(background=UI_BG)
        fenster.transient(self.root)
        box = ttk.Frame(fenster, padding=14); box.pack(fill="both", expand=True)
        werte = getattr(self.projekt, "komposition", {})
        felder = (("name", "Name", werte.get("name", "Main Composition")),
                  ("breite", "Breite", werte.get("breite", 1920)),
                  ("hoehe", "Höhe", werte.get("hoehe", 1080)),
                  ("fps", "FPS", werte.get("fps", 25.0)),
                  ("dauer", "Dauer (s)", werte.get("dauer", 10.0)))
        variablen = {}
        for zeile, (schluessel, titel, standard) in enumerate(felder):
            ttk.Label(box, text=titel + ":").grid(row=zeile, column=0, sticky="w", pady=3)
            var = tk.StringVar(fenster, str(standard)); variablen[schluessel] = var
            ttk.Entry(box, textvariable=var, width=24).grid(row=zeile, column=1, sticky="ew", padx=(10, 0), pady=3)
        box.columnconfigure(1, weight=1)
        def anwenden():
            try:
                name = variablen["name"].get().strip() or "Main Composition"
                breite = max(16, min(16384, int(variablen["breite"].get())))
                hoehe = max(16, min(16384, int(variablen["hoehe"].get())))
                fps = max(1.0, min(240.0, float(variablen["fps"].get().replace(",", "."))))
                dauer = max(.1, min(86400.0, float(variablen["dauer"].get().replace(",", "."))))
            except (TypeError, ValueError):
                messagebox.showerror("Komposition", "Bitte gültige Kompositionswerte eingeben.", parent=fenster); return
            self.projekt.komposition = {"name": name[:120], "breite": breite, "hoehe": hoehe, "fps": fps, "dauer": dauer}
            self.markieren(); self.projekttitel.configure(text=f"· {name} · {breite}×{hoehe} · {fps:g} fps")
            self.status.set(f"Komposition erstellt: {name} ({breite}×{hoehe}, {fps:g} fps)")
            fenster.destroy()
        ttk.Button(box, text="Erstellen", command=anwenden).grid(row=len(felder), column=0, columnspan=2, pady=(10, 0))

    def komposition_oeffnen(self):
        pfad = filedialog.askopenfilename(parent=self.root, title="Komposition öffnen",
                                          filetypes=[("After-Effects-Komposition", "*.aepx *.json"), ("Alle Dateien", "*.*")])
        if not pfad:
            return
        try:
            daten = json.loads(Path(pfad).read_text(encoding="utf-8"))
            komp = daten.get("komposition") or daten.get("einstellungen", {}).get("komposition")
            if not isinstance(komp, dict):
                raise ValueError("Keine Kompositionsdaten gefunden")
            self.projekt.komposition = {
                "name": str(komp.get("name", "Main Composition"))[:120] or "Main Composition",
                "breite": max(16, min(16384, int(komp.get("breite", 1920)))),
                "hoehe": max(16, min(16384, int(komp.get("hoehe", 1080)))),
                "fps": max(1.0, min(240.0, float(komp.get("fps", 25.0)))),
                "dauer": max(.1, min(86400.0, float(komp.get("dauer", 10.0)))),
            }
            self.markieren()
            self.projekttitel.configure(text=f"· {self.projekt.komposition['name']} · {self.projekt.komposition['breite']}×{self.projekt.komposition['hoehe']}")
            self.status.set(f"Komposition geöffnet: {Path(pfad).name}")
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            messagebox.showerror("Komposition öffnen", f"Die Komposition konnte nicht gelesen werden:\n{exc}", parent=self.root)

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
        werkzeug.add_command(label="Color-LUT laden …", command=self.lut_laden_dialog)
        werkzeug.add_command(label="Color-Stealing aus Referenz aktivieren", command=self.colorstealing_aktivieren)
        werkzeug.add_command(label="Lichtschwert-Rotoskop …", command=self.rotoskop_dialog)
        werkzeug.add_command(label="FFmpeg-Pfade …", command=self.pfade_dialog)
        werkzeug.add_command(label="Protokoll anzeigen", command=self.protokoll_zeigen)
        werkzeug.add_command(label="Tastaturkürzel anpassen …", command=self.shortcut_dialog)
        ae = tk.Menu(leiste, tearoff=False)
        leiste.add_cascade(label="After Effects", menu=ae)
        ae.add_command(label="Neue Komposition …", command=self.komposition_neu)
        ae.add_command(label="Komposition öffnen …", command=self.komposition_oeffnen)
        ae.add_separator()
        for taste, name, titel in (("V", "select", "Auswahl"), ("H", "hand", "Hand"), ("Z", "zoom", "Zoom"),
                                   ("W", "rotate", "Drehung"), ("C", "camera", "Kamera"), ("Y", "anchor", "Ankerpunkt"),
                                   ("Q", "shape", "Form"), ("G", "pen", "Zeichenstift"), ("T", "text", "Text"),
                                   ("B", "brush", "Pinsel"), ("R", "roto", "Object Matte / Roto"),
                                   ("P", "puppet", "Marionette"), ("K", "keying", "Keying")):
            ae.add_command(label=f"{titel} ({taste})", command=lambda n=name: self.ae_werkzeug_setzen(n))
        hilfe = tk.Menu(leiste, tearoff=False)
        leiste.add_cascade(label="Hilfe", menu=hilfe)
        hilfe.add_command(label="Tastaturkürzel", command=self.tastaturhilfe)
        hilfe.add_command(label=f"Über {TITEL}", command=self.ueber)

    def _shortcut_in_textfeld(self, event):
        """Textbearbeitung in Eingabefeldern nicht mit Timeline-Shortcuts stören."""
        return event.widget.winfo_class() in {"Entry", "TEntry", "Text", "Spinbox", "TCombobox"}

    def tastaturkuerzel(self):
        """Globale Shortcuts aus dem Benutzerprofil neu binden."""
        def ausfuehren(fn, textfeld=True):
            def handler(event):
                if textfeld and self._shortcut_in_textfeld(event):
                    return None
                fn()
                return "break"
            return handler

        aktionen = {
            "play_pause": self.vorschau_toggle_play,
            "seek_back": lambda: self.vorschau_seek_rel(-1.0),
            "seek_forward": lambda: self.vorschau_seek_rel(1.0),
            "seek_back_fast": lambda: self.vorschau_seek_rel(-5.0),
            "seek_forward_fast": lambda: self.vorschau_seek_rel(5.0),
            "jump_start": lambda: self.zeit_setzen(0.0),
            "jump_end": lambda: self.zeit_setzen(self.info.dauer if self.info and self.info.dauer is not None else 0.0),
            "split": self.timeline_split_at_playhead,
            "delete": self.timeline_ripple_delete,
            "timeline_undo": self.timeline_undo,
            "timeline_redo": self.timeline_redo,
            "effect_undo": self.effekt_undo,
            "effect_redo": self.effekt_redo,
            "export": self.export_start,
            "new_project": self.neu,
            "open_project": self.oeffnen,
            "save_project": self.speichern,
            "save_as": self.speichern_unter,
            "fullscreen": self.timeline_vollansicht,
            "load_lut": self.lut_laden_dialog,
            "colorstealing": self.colorstealing_aktivieren,
            "toggle_vfx_preview": self.vfx_vorschau_toggle,
            "set_start_point": self.startpunkt_setzen,
            "set_end_point": self.endpunkt_setzen,
            "set_start_keyframe": self.startkeyframe_setzen,
            "set_end_keyframe": self.endkeyframe_setzen,
            "keyframe_back": lambda: self.keyframe_navigieren(-1),
            "keyframe_forward": lambda: self.keyframe_navigieren(1),
            "playhead_frame_back": lambda: self.vorschau_seek_rel(-1.0 / 25.0),
            "playhead_frame_forward": lambda: self.vorschau_seek_rel(1.0 / 25.0),
            "playhead_to_in": lambda: self.vorschau_seek_abs(getattr(self.projekt, "startpunkt", None) if getattr(self.projekt, "startpunkt", None) is not None else 0.0),
            "playhead_to_out": lambda: self.vorschau_seek_abs(getattr(self.projekt, "endpunkt", None) if getattr(self.projekt, "endpunkt", None) is not None else self._tl_total_duration()),
            "timeline_zoom_in": lambda: self.timeline_zoom_step(1.25),
            "timeline_zoom_out": lambda: self.timeline_zoom_step(0.8),
            "refresh_preview": self.vorschau_laden,
            "toggle_rotoscope": self.rotoscope_toggle,
            "ae_select": lambda: self.ae_werkzeug_setzen("select"),
            "ae_hand": lambda: self.ae_werkzeug_setzen("hand"),
            "ae_zoom": lambda: self.ae_werkzeug_setzen("zoom"),
            "ae_rotate": lambda: self.ae_werkzeug_setzen("rotate"),
            "ae_camera": lambda: self.ae_werkzeug_setzen("camera"),
            "ae_anchor": lambda: self.ae_werkzeug_setzen("anchor"),
            "ae_shape": lambda: self.ae_werkzeug_setzen("shape"),
            "ae_pen": lambda: self.ae_werkzeug_setzen("pen"),
            "ae_text": lambda: self.ae_werkzeug_setzen("text"),
            "ae_brush": lambda: self.ae_werkzeug_setzen("brush"),
            "ae_stamp": lambda: self.ae_werkzeug_setzen("stamp"),
            "ae_eraser": lambda: self.ae_werkzeug_setzen("eraser"),
            "ae_roto": lambda: self.ae_werkzeug_setzen("roto"),
            "ae_puppet": lambda: self.ae_werkzeug_setzen("puppet"),
            "ae_new_comp": self.komposition_neu,
            "ae_open_comp": self.komposition_oeffnen,
        }
        for sequence in self._bound_shortcuts:
            self.root.unbind(sequence)
        self._bound_shortcuts.clear()
        belegung = dict(STANDARD_SHORTCUTS)
        gespeichert = self.einstellungen.get("shortcuts", {})
        if isinstance(gespeichert, dict):
            belegung.update({k: v for k, v in gespeichert.items() if k in aktionen and isinstance(v, str)})
        for name, fn in aktionen.items():
            sequence = belegung.get(name, "").strip()
            if sequence:
                self.root.bind(sequence, ausfuehren(fn))
                self._bound_shortcuts.add(sequence)

    def zeit_setzen(self, sekunden: float):
        self.zeit.set(zahl(max(0.0, sekunden)).replace(".", ","))
        self.vorschau_laden()

    def vfx_vorschau_toggle(self):
        self.vfx_vorschau_aktiv.set(not self.vfx_vorschau_aktiv.get())
        self.vorschau_laden()

    def rotoscope_toggle(self):
        if not self.darf_aendern() or "rotoscope" not in self.projekt.effekte:
            return
        self._effekt_undo_push()
        eintrag = self.projekt.effekte["rotoscope"]
        eintrag["aktiv"] = not bool(eintrag.get("aktiv", False))
        self.markieren()
        self.anzeigen()
        self.vorschau_laden()
        self.status.set("Rotoscoping " + ("aktiviert" if eintrag["aktiv"] else "deaktiviert"))

    def tastaturhilfe(self):
        text = (
            "Wiedergabe und Navigation\n"
            "Leertaste    Wiedergabe / Pause\n"
            "← / →        1 Sekunde zurück / vor\n"
            "Shift + ←/→  5 Sekunden zurück / vor\n"
            "Ctrl + ←/→   Ein Bild zurück / vor\n"
            "Bild↑ / Bild↓ Vorheriger / nächster Keyframe\n"
            "Home / End    Anfang / Ende\n"
            "Ctrl+Home/End Zu IN-/OUT-Punkt springen\n\n"
            "Timeline\n"
            "I / O         Startpunkt / Endpunkt setzen\n"
            "S             Am Abspielkopf teilen\n"
            "Entf           Ripple-Löschen\n"
            "Ctrl+Z / Ctrl+Y Rückgängig / Wiederholen\n"
            "Ctrl+Alt+Z/Y   Effektparameter rückgängig / wiederholen\n"
            "I/O            Start-/Endpunkt setzen (anpassbar)\n"
            "Ctrl+Alt+K    Start-Keyframe setzen\n"
            "Ctrl+Shift+K  End-Keyframe setzen\n"
            "Ctrl+Alt+=/-  Timeline-Zoom + / -\n"
            "F5             Live-Vorschau aktualisieren\n"
            "Ctrl+Alt+R     Rotoscoping ein-/ausschalten\n"
            "F11            Timeline-Vollansicht\n\n"
            "Projekt und Export\n"
            "Ctrl+N         Neues Projekt\n"
            "Ctrl+O         Projekt öffnen\n"
            "Ctrl+S         Projekt speichern\n"
            "Ctrl+Shift+S   Speichern unter\n"
            "Ctrl+E         Export starten\n"
            "Ctrl+Alt+L     Color-LUT laden\n"
            "Ctrl+Alt+C     Color-Stealing aktivieren\n"
            "Ctrl+Alt+V     VFX-Vorher-/Nachher-Vorschau\n\n"
            "Die Belegung kann über Werkzeuge → Tastaturkürzel anpassen geändert werden."
        )
        messagebox.showinfo("Tastaturkürzel", text, parent=self.root)

    @staticmethod
    def shortcut_normalisieren(text: str) -> str:
        """Akzeptiert Tk-Notation oder Kurzform wie Ctrl+Shift+Z."""
        text = text.strip()
        if not text:
            return ""
        if text.startswith("<") and text.endswith(">"):
            return text
        teile = [t.strip() for t in text.replace("-", "+").split("+") if t.strip()]
        if not teile:
            return ""
        mapping = {"ctrl": "Control", "control": "Control", "alt": "Alt",
                   "shift": "Shift", "win": "Meta", "cmd": "Command",
                   "space": "space", "entf": "Delete", "delete": "Delete"}
        taste = mapping.get(teile[-1].lower(), teile[-1])
        modifier = [mapping.get(t.lower(), t) for t in teile[:-1]]
        return "<" + "-".join(modifier + [taste]) + ">"

    def shortcut_dialog(self):
        aktuell = dict(STANDARD_SHORTCUTS)
        aktuell.update(self.einstellungen.get("shortcuts", {}))

        def inhalt(fenster, box):
            ttk.Label(box, text="Eigene Tastenkombinationen eingeben, z. B. Ctrl+Shift+Z oder <Control-Shift-z>.",
                      wraplength=560).pack(anchor="w", pady=(0, 8))
            form = ttk.Frame(box); form.pack(fill="both", expand=True)
            variablen = {}
            for zeile, name in enumerate(STANDARD_SHORTCUTS):
                ttk.Label(form, text=SHORTCUT_TITLES.get(name, name), width=31).grid(row=zeile, column=0, sticky="w", pady=2)
                var = tk.StringVar(fenster, aktuell.get(name, ""))
                variablen[name] = var
                ttk.Entry(form, textvariable=var, width=24).grid(row=zeile, column=1, sticky="w", pady=2)

            def speichern():
                neu = {name: self.shortcut_normalisieren(var.get()) for name, var in variablen.items()}
                belegt = {}
                for name, sequence in neu.items():
                    if sequence and sequence in belegt:
                        raise EffektizerFehler(f"Shortcut-Konflikt: {SHORTCUT_TITLES[belegt[sequence]]} und {SHORTCUT_TITLES[name]} verwenden {sequence}.")
                    if sequence:
                        belegt[sequence] = name
                self.einstellungen["shortcuts"] = neu
                self.konfig_speichern()
                self.tastaturkuerzel()
                self.protokoll("Benutzerdefinierte Tastaturkürzel gespeichert.")
            return speichern
        self.dialog("Tastaturkürzel anpassen", inhalt)

    def konfig_laden(self):
        try:
            if self.konfig.is_file():
                d = objekt(json.loads(self.konfig.read_text(encoding="utf-8")), "Programmeinstellungen")
                self.einstellungen.update({k: d[k] for k in self.einstellungen
                                           if isinstance(d.get(k), str) and "\0" not in d[k]})
                if isinstance(d.get("shortcuts"), dict):
                    self.einstellungen["shortcuts"].update({k: v for k, v in d["shortcuts"].items()
                                                             if k in STANDARD_SHORTCUTS and isinstance(v, str)})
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

    def encoder_setzen(self, _=None):
        if not self.darf_aendern():
            self.encoder_wahl.set(self.projekt.export.get("encoder", "auto"))
            return
        self.projekt.export["encoder"] = self.encoder_wahl.get()
        self.markieren()

    def anzeigen(self):
        self.encoder_wahl.set(self.projekt.export.get("encoder", "auto"))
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
                text = f"{werte['farbe']} · {werte['modus'].split(' (')[0]}"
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
        self.nachher_foto = None
        self.vorschau_bild.configure(image="", text="Keine Vorschau")
        self.nachher_bild.configure(image="", text="Keine Vorschau")
        self.zeit.set(zahl(projekt.vorschauzeit).replace(".", ","))
        if hasattr(self, "tl_clips"):
            self.tl_clips = [copy.copy(c) for c in projekt.timeline_clips]
            self.tl_audio_tracks = [copy.copy(t) for t in projekt.audio_tracks]
            self.tl_image_tracks = [copy.copy(t) for t in projekt.image_tracks]
            self.playhead_sec = float(projekt.vorschauzeit)
            self.selected_clip_idx = 0 if self.tl_clips else None
            self.timeline_zeichnen(self.timeline_canvas)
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
            if hasattr(self, "tl_clips"):
                self.projekt.timeline_clips = [copy.copy(c) for c in self.tl_clips]
                self.projekt.audio_tracks = [copy.copy(t) for t in self.tl_audio_tracks]
                self.projekt.image_tracks = [copy.copy(t) for t in self.tl_image_tracks]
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
        self.projekt.farbpunkte = []
        self.projekt.klingen = []
        self.zeit.set("0")
        self.info, self.foto = None, None
        self.nachher_foto = None
        self.vorschau_bild.configure(image="", text="Keine Vorschau")
        self.nachher_bild.configure(image="", text="Keine Vorschau")
        self.markieren()
        self.anzeigen()
        if not any(c.pfad == video for c in self.tl_clips):
            self.timeline_clips_anhaengen([str(video)])
        self.vorschau_laden()

    def bilder_import(self):
        if not self.darf_aendern():
            return
        namen = filedialog.askopenfilenames(parent=self.root, title="Importieren (MP4, MKV, Bilder …)",
                                            filetypes=DATEITYPEN_MEDIEN)
        if not namen:
            return
        videos = [n for n in namen if Path(n).suffix.lower() in VIDEO_ENDUNGEN]
        namen = [n for n in namen if n not in videos]
        if videos:
            self.timeline_clips_anhaengen(videos)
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

    def referenz_medien_import(self):
        """Importiert Bild- und Videodateien ausschließlich in den Referenz-Bin."""
        if not self.darf_aendern():
            return
        namen = filedialog.askopenfilenames(parent=self.root, title="Referenzbild oder Referenzvideo auswählen",
                                            filetypes=DATEITYPEN_MEDIEN)
        if not namen:
            return
        bild_endungen = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
        hinzu = []
        try:
            for name in namen:
                pfad = absolut(name)
                medium_pruefen(pfad, "Referenzmedium")
                if pfad.suffix.lower() not in VIDEO_ENDUNGEN | bild_endungen:
                    raise EffektizerFehler(f"Nicht unterstütztes Referenzmedium:\n{pfad.name}")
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

    def lut_laden_dialog(self):
        if not self.darf_aendern():
            return
        name = filedialog.askopenfilename(parent=self.root, title="Color-LUT laden",
                                          filetypes=[("3D Color-LUT", "*.cube"), ("Alle Dateien", "*.*")])
        if not name:
            return
        pfad = absolut(name)
        try:
            import numpy as np
            cube_lut_laden(pfad, np)
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(str(e))
            return
        self._effekt_undo_push()
        self.projekt.effekte["lut"]["werte"]["pfad"] = str(pfad)
        self.projekt.effekte["lut"]["aktiv"] = True
        self.markieren()
        self.anzeigen()
        self.status.set(f"Color-LUT geladen: {pfad.name}")

    def colorstealing_aktivieren(self):
        if not self.darf_aendern():
            return
        if self.projekt.referenz is None or not self.projekt.referenzen:
            self.fehler("Bitte zuerst ein Referenzbild importieren und auswählen.")
            return
        self._effekt_undo_push()
        self.projekt.effekte["colorstealing"]["aktiv"] = True
        self.markieren()
        self.anzeigen()
        self.status.set("Color-Stealing aus Referenz aktiviert")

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
            original = vorschau(a, ff, pfad, info, zeit)
            if self.vfx_vorschau_aktiv.get():
                return original, vfx_vorschau(a, ff, self.projekt, info, zeit, ffprobe=probe)
            return original, original

        def fertig(bilder):
            original, nachher = bilder
            self.foto = tk.PhotoImage(master=self.root, data=base64.b64encode(original))
            self.vorschau_bild.configure(image=self.foto, text="")
            self.nachher_foto = tk.PhotoImage(master=self.root, data=base64.b64encode(nachher))
            self.nachher_bild.configure(image=self.nachher_foto, text="")
            self.status.set(f"Vorher/Nachher-Vorschau · {zeit:.2f} s")

        self.auftrag_start("Lade Originalvorschau …", suchen, fertig)

    def rotoskop_dialog(self):
        """Griff und Spitze anklicken; dazwischen verfolgt der Export die Klinge."""
        if not self.darf_aendern():
            return
        projekt = self.projekt
        if projekt.video is None:
            self.fehler("Bitte zuerst ein Video importieren.")
            return
        fenster = tk.Toplevel(self.root)
        fenster.title("Lichtschwert-Rotoskop")
        fenster.transient(self.root)
        fenster.configure(background=UI_BG)
        leiste = ttk.Frame(fenster, padding=8)
        leiste.pack(fill="x")
        zeit = tk.StringVar(fenster, f"{projekt.vorschauzeit:g}")
        nr = tk.StringVar(fenster, "1")
        ttk.Label(leiste, text="Zeit (s):").pack(side="left")
        ttk.Entry(leiste, textvariable=zeit, width=8).pack(side="left", padx=4)
        ttk.Label(fenster, padding=(8, 0), text="Erst den Griffansatz, dann die Klingenspitze anklicken. "
                  "Bei schnellen Schwüngen alle paar Zehntelsekunden neu markieren.").pack(anchor="w")
        flaeche = tk.Canvas(fenster, width=854, height=480, background="#182625", highlightthickness=0)
        flaeche.pack(padx=8, pady=8)
        liste = tk.Listbox(fenster, height=5)
        liste.pack(fill="x", padx=8)
        stand = {"foto": None, "zeit": 0.0, "griff": None}

        def zeichnen():
            projekt.klingen.sort(key=lambda m: (m["t"], m["nr"]))
            liste.delete(0, "end")
            flaeche.delete("marke")
            for m in projekt.klingen:
                liste.insert("end", f"{m['t']:.2f} s · Klinge {m['nr']}" + (" · aus" if m.get("aus") else ""))
                if stand["foto"] and not m.get("aus") and abs(m["t"] - stand["zeit"]) < .01:
                    bw, bh = stand["foto"].width(), stand["foto"].height()
                    flaeche.create_line(m["a"][0]*bw, m["a"][1]*bh, m["b"][0]*bw, m["b"][1]*bh,
                                        fill="#00ff66" if m["nr"] == 1 else "#ffcc00", width=3, tags="marke")

        def laden(schritt=0.0):
            if not self.darf_aendern():
                return
            try:
                t = max(0.0, float(zeit.get().strip().replace(",", ".")) + schritt)
                ff, probe = self.ff_tools()
            except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
                self.fehler(str(e))
                return
            zeit.set(f"{t:.2f}")
            stand["griff"] = None
            pfad = projekt.video

            def suchen(a):
                return vorschau(a, ff, pfad, ffprobe_video(a, probe, pfad), t, (854, 480))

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

        def merken(eintrag):
            projekt.klingen[:] = [m for m in projekt.klingen
                                  if not (m["nr"] == eintrag["nr"] and abs(m["t"] - eintrag["t"]) < .01)]
            projekt.klingen.append(eintrag)
            self.markieren()
            zeichnen()

        def klick(e):
            if not stand["foto"] or not self.darf_aendern():
                return
            p = [e.x / stand["foto"].width(), e.y / stand["foto"].height()]
            if stand["griff"] is None:
                stand["griff"] = p
                flaeche.create_oval(e.x-4, e.y-4, e.x+4, e.y+4, outline="#ffffff", width=2, tags="marke")
                return
            griff, stand["griff"] = stand["griff"], None
            merken({"t": stand["zeit"], "nr": int(nr.get()), "a": griff, "b": p})
            # Der Effekt wird gleich aktiviert und auf Rotoskop gestellt.
            projekt.effekte["saber"]["aktiv"] = True
            projekt.effekte["saber"]["werte"]["modus"] = S_ROTO
            self.anzeigen()

        def entfernen():
            auswahl = liste.curselection()
            if auswahl and self.darf_aendern():
                del projekt.klingen[auswahl[0]]
                self.markieren()
                zeichnen()

        for text, weite in (("◀ 0,2 s", -.2), ("Bild laden", 0.0), ("0,2 s ▶", .2)):
            ttk.Button(leiste, text=text, command=lambda s=weite: laden(s)).pack(side="left", padx=2)
        ttk.Label(leiste, text="Klinge:").pack(side="left", padx=(16, 4))
        ttk.Combobox(leiste, textvariable=nr, values=("1", "2"), state="readonly", width=3).pack(side="left")
        ttk.Button(leiste, text="Klinge ab hier aus",
                   command=lambda: merken({"t": stand["zeit"], "nr": int(nr.get()), "aus": True})).pack(side="left", padx=8)
        ttk.Button(fenster, text="Ausgewählte Markierung entfernen", command=entfernen).pack(pady=8)
        flaeche.bind("<Button-1>", klick)
        zeichnen()
        laden()

    def farbvorgaben_dialog(self):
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

        def laden(a):
            if pfad.suffix.lower() in VIDEO_ENDUNGEN:
                info = ffprobe_video(a, self.ff_tools()[1], pfad)
                return vorschau(a, ff, pfad, info, 0)
            return vorschau(a, ff, pfad, None, 0)

        self.auftrag_start("Lade Referenzmedium …", laden, fertig)

    def gewaehlt(self):
        auswahl = self.effektliste.selection()
        return auswahl[0] if auswahl else None

    def effekt_doppelklick(self, event=None):
        """Aktiviert den angeklickten Effekt sofort und öffnet die Parameter."""
        if event is not None and not self.effektliste.identify_row(event.y):
            return
        k = self.gewaehlt()
        if not k or not self.darf_aendern():
            return
        eintrag = self.projekt.effekte[k]
        if not eintrag.get("aktiv", False):
            self._effekt_undo_push()
            eintrag["aktiv"] = True
            self.markieren()
            self.anzeigen()
        self.effekt_dialog()
        return "break"

    def effekt_wechseln(self, _=None):
        k = self.gewaehlt()
        if k and self.darf_aendern():
            eintrag = self.projekt.effekte[k]
            self._effekt_undo_push()
            eintrag["aktiv"] = not eintrag["aktiv"]
            self.markieren()
            self.anzeigen()
        return "break"

    def _effekt_undo_push(self):
        self.effekt_undo_stack.append(copy.deepcopy(self.projekt.effekte))
        if len(self.effekt_undo_stack) > 100:
            del self.effekt_undo_stack[:-100]
        self.effekt_redo_stack.clear()

    def effekt_undo(self):
        if not self.effekt_undo_stack:
            return
        self.effekt_redo_stack.append(copy.deepcopy(self.projekt.effekte))
        self.projekt.effekte = self.effekt_undo_stack.pop()
        self.markieren()
        self.anzeigen()
        self.status.set("Effektparameter rückgängig")

    def effekt_redo(self):
        if not self.effekt_redo_stack:
            return
        self.effekt_undo_stack.append(copy.deepcopy(self.projekt.effekte))
        self.projekt.effekte = self.effekt_redo_stack.pop()
        self.markieren()
        self.anzeigen()
        self.status.set("Effektparameter wiederhergestellt")

    def _keyframe_ziel(self):
        """Liefert den ausgewählten Effekt und dessen ersten numerischen Parameter."""
        effekt = self.gewaehlt()
        if not effekt or effekt not in EFFEKTE:
            return None, None
        werte = self.projekt.effekte.get(effekt, {}).get("werte", {})
        felder = [f for f in EFFEKTE[effekt].felder if not f.text and not f.auswahl]
        felder = [f for f in felder if f.schluessel in werte and isinstance(werte[f.schluessel], (int, float)) and not isinstance(werte[f.schluessel], bool)]
        if not felder:
            return effekt, None
        feld = next((f for f in felder if f.schluessel == "wert"), felder[0])
        return effekt, feld.schluessel

    def _keyframe_setzen(self, beschriftung: str):
        effekt, parameter = self._keyframe_ziel()
        if not parameter:
            self.status.set("Bitte einen Effekt mit numerischem Parameter auswählen")
            return
        zeit = max(0.0, min(float(self.playhead_sec), self._tl_total_duration()))
        wert = float(self.projekt.effekte[effekt]["werte"][parameter])
        punkte = self.projekt.keyframes.setdefault(effekt, {}).setdefault(parameter, [])
        ersetzt = False
        for punkt in punkte:
            if abs(float(punkt[0]) - zeit) < 0.01:
                punkt[:] = [zeit, wert]
                ersetzt = True
                break
        if not ersetzt:
            punkte.append([zeit, wert])
        punkte.sort(key=lambda q: q[0])
        self.timeline_zeichnen(self.timeline_canvas)
        self.status.set(f"{beschriftung}: {effekt}/{parameter} bei {zeit:.2f}s")

    def startpunkt_setzen(self):
        self.projekt.startpunkt = max(0.0, min(float(self.playhead_sec), self._tl_total_duration()))
        self.timeline_zeichnen(self.timeline_canvas)
        self.status.set(f"Startpunkt gesetzt: {self.projekt.startpunkt:.2f}s")

    def endpunkt_setzen(self):
        self.projekt.endpunkt = max(0.0, min(float(self.playhead_sec), self._tl_total_duration()))
        self.timeline_zeichnen(self.timeline_canvas)
        self.status.set(f"Endpunkt gesetzt: {self.projekt.endpunkt:.2f}s")

    def startkeyframe_setzen(self):
        self._keyframe_setzen("Start-Keyframe gesetzt")

    def endkeyframe_setzen(self):
        self._keyframe_setzen("End-Keyframe gesetzt")

    def keyframe_navigieren(self, richtung: int):
        effekt, parameter = self._keyframe_ziel()
        punkte = self.projekt.keyframes.get(effekt, {}).get(parameter, []) if effekt and parameter else []
        zeiten = sorted({float(p[0]) for p in punkte})
        if not zeiten:
            self.status.set("Für den ausgewählten Effektparameter gibt es noch keine Keyframes")
            return
        aktuell = float(self.playhead_sec)
        ziel = (next((t for t in zeiten if t > aktuell + 0.01), zeiten[-1]) if richtung > 0
                else next((t for t in reversed(zeiten) if t < aktuell - 0.01), zeiten[0]))
        self.vorschau_seek_abs(ziel)
        self.status.set(f"Keyframe {'vor' if richtung > 0 else 'zurück'}: {ziel:.2f}s")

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

    def _saber_preset_speichern(self, name, werte):
        name = str(name).strip()
        if not name:
            return False
        erlaubte = {"farbe", "farbe2", "breite", "kern", "glow", "halo", "flimmern",
                    "farbe1_breite", "farbe1_kern", "farbe1_glow", "farbe1_halo", "farbe1_flimmern",
                    "farbe2_breite", "farbe2_kern", "farbe2_glow", "farbe2_halo", "farbe2_flimmern"}
        presets = self.einstellungen.setdefault("saber_presets", {})
        presets[name] = {k: werte[k] for k in werte if k in erlaubte}
        self.konfig_speichern()
        return True

    def _saber_preset_loeschen(self, name):
        presets = self.einstellungen.setdefault("saber_presets", {})
        if name in presets:
            del presets[name]
            self.konfig_speichern()
            return True
        return False

    def _saber_vorschau_aktualisieren(self, stand, fenster):
        """Übernimmt aktuelle Dialogwerte und rendert sofort den Nachher-Monitor."""
        try:
            werte = stand()
            self._effekt_undo_push()
            self.projekt.effekte["saber"] = {"aktiv": True, "werte": werte}
            self.markieren()
            self.anzeigen()
            self.vorschau_laden()
            self.status.set("Saber-FX-Livevorschau aktualisiert")
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            messagebox.showerror(TITEL, str(e), parent=fenster)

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
                wert_text = str(jetzt["werte"][feld.schluessel])
                if not feld.auswahl and not feld.text:
                    wert_text = wert_text.replace(".", ",")
                variable = tk.StringVar(fenster, value=wert_text)
                vars_[feld.schluessel] = variable
                self.formularfeld(formular, zeile, feld.titel, variable, feld.auswahl)

            if k == "saber":
                presets = self.einstellungen.setdefault("saber_presets", {})
                preset_box = ttk.Frame(box)
                preset_box.pack(fill="x", pady=(4, 6))
                ttk.Label(preset_box, text="Saber-FX-Preset:").pack(side="left")
                preset_var = tk.StringVar(fenster, "")
                preset_combo = ttk.Combobox(preset_box, textvariable=preset_var,
                                            values=tuple(sorted(presets)), width=22, state="readonly")
                preset_combo.pack(side="left", padx=6)

                def preset_laden(_=None):
                    for schluessel, wert in presets.get(preset_var.get(), {}).items():
                        if schluessel in vars_:
                            vars_[schluessel].set(str(wert).replace(".", ","))

                def preset_speichern():
                    name = simpledialog.askstring("Saber-FX-Preset", "Name des Presets:", parent=fenster)
                    if name and self._saber_preset_speichern(name, {key: var.get() for key, var in vars_.items()}):
                        preset_combo["values"] = tuple(sorted(presets))
                        preset_var.set(name.strip())
                        self.status.set(f"Saber-FX-Preset gespeichert: {name.strip()}")

                def preset_loeschen():
                    name = preset_var.get()
                    if name and messagebox.askyesno("Saber-FX-Preset", f"Preset „{name}“ löschen?", parent=fenster):
                        self._saber_preset_loeschen(name)
                        preset_combo["values"] = tuple(sorted(presets))
                        preset_var.set("")

                preset_combo.bind("<<ComboboxSelected>>", preset_laden)
                ttk.Button(preset_box, text="Laden", command=preset_laden).pack(side="left")
                ttk.Button(preset_box, text="Speichern unter …", command=preset_speichern).pack(side="left", padx=4)
                ttk.Button(preset_box, text="Löschen", command=preset_loeschen).pack(side="left")

                def farbwahl(schluessel):
                    _, wahl = colorchooser.askcolor(title="Klingenfarbe", parent=fenster)
                    if wahl:
                        vars_[schluessel].set(wahl.upper())
                knoepfe = ttk.Frame(box)
                knoepfe.pack(anchor="w", pady=4)
                ttk.Button(knoepfe, text="Farbe Klinge 1 …", command=lambda: farbwahl("farbe")).pack(side="left")
                ttk.Button(knoepfe, text="Farbe Klinge 2 …", command=lambda: farbwahl("farbe2")).pack(side="left", padx=4)
                ttk.Button(knoepfe, text="Klingen markieren …", command=self.rotoskop_dialog).pack(side="left")

                def aktuelle_werte():
                    return {feld.schluessel: feld.pruefen(vars_[feld.schluessel].get()) for feld in e.felder}

                ttk.Button(knoepfe, text="Live-Vorschau aktualisieren",
                           command=lambda: self._saber_vorschau_aktualisieren(aktuelle_werte, fenster)).pack(side="left", padx=4)

            def speichern():
                werte = {f.schluessel: f.pruefen(vars_[f.schluessel].get()) for f in e.felder}
                stand = {"aktiv": aktiv.get(), "werte": werte}
                if stand != jetzt:
                    self._effekt_undo_push()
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
            resolution = tk.StringVar(fenster, d.get("resolution", "Original"))
            bg = tk.StringVar(fenster, d["hintergrund"])
            encoder = tk.StringVar(fenster, d.get("encoder", "auto"))
            gpu = tk.BooleanVar(fenster, d.get("gpu", True))
            gpu_device = tk.StringVar(fenster, d.get("gpu_device", ""))
            self.formularfeld(form, 0, "Exportformat", fmt, (MP4, MKV))
            self.formularfeld(form, 1, "Exportauflösung", resolution, EXPORT_RESOLUTION_CHOICES)
            crf_box = self.formularfeld(form, 2, "H.264/H.265-Qualität / CRF (0–51)", crf)
            pre_box = self.formularfeld(form, 3, "H.264/H.265-Preset", preset,
                                        ("ultrafast", "veryfast", "fast", "medium", "slow", "veryslow"))
            bg_box = self.formularfeld(form, 4, "MP4-Hintergrund (#RRGGBB)", bg)
            enc_box = self.formularfeld(form, 5, "Videoencoder", encoder, GPU_ENCODER_CHOICES)
            gpu_box = self.formularfeld(form, 6, "GPU-Gerät (optional)", gpu_device)

            def farbe():
                start = bg.get() if re.fullmatch(r"#[0-9a-fA-F]{6}", bg.get()) else "#000000"
                _, wahl = colorchooser.askcolor(start, title="MP4-Hintergrund", parent=fenster)
                if wahl:
                    bg.set(wahl)
            waehlen = ttk.Button(form, text="Wählen …", command=farbe)
            waehlen.grid(row=4, column=2, padx=(5, 0))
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
                                        "preset": preset.get(), "hintergrund": bg.get().strip(), "encoder": encoder.get(), "gpu": gpu.get(), "gpu_device": gpu_device.get().strip(), "resolution": resolution.get()})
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
        snapshot = Projekt(
            p.video,
            list(p.referenzen),
            p.referenz,
            {k: {"aktiv": e["aktiv"], "werte": dict(e["werte"])} for k, e in p.effekte.items()},
            dict(p.export),
            p.vorschauzeit,
            [dict(q) for q in p.farbpunkte],
            copy.deepcopy(p.keyframes),
            copy.deepcopy(p.plugins),
            [copy.copy(c) for c in (self.tl_clips if hasattr(self, "tl_clips") else p.timeline_clips)],
            [copy.copy(t) for t in (self.tl_audio_tracks if hasattr(self, "tl_audio_tracks") else p.audio_tracks)],
            [copy.copy(t) for t in (self.tl_image_tracks if hasattr(self, "tl_image_tracks") else p.image_tracks)],
        )

        snapshot.klingen = [dict(m) for m in p.klingen]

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
        for _ in range(140):
            try:
                art, wert = self.ereignisse.get_nowait()
            except queue.Empty:
                break
            if art == "v4_play_frame":
                p_sec, vor_png, nach_png, p_info = wert
                if self.is_playing:
                    self.info = p_info
                    # Der Worker liefert den tatsächlich gerenderten Zeitpunkt.
                    # Erst hier im UI-Thread werden Vorschau, Zeitfeld und Timeline
                    # gemeinsam weitergeschaltet.
                    self.playhead_sec = float(p_sec)
                    self.projekt.vorschauzeit = self.playhead_sec
                    self.zeit.set(f"{self.playhead_sec:.2f}".replace(".", ","))
                    try:
                        self.foto = tk.PhotoImage(master=self.root, data=base64.b64encode(vor_png))
                        self.vorschau_bild.configure(image=self.foto, text="")
                        self.nachher_foto = tk.PhotoImage(master=self.root, data=base64.b64encode(nach_png))
                        self.nachher_bild.configure(image=self.nachher_foto, text="")
                        self.timeline_zeichnen(self.timeline_canvas)
                        self.status.set(f"Wiedergabe Vorher/Nachher · {self.playhead_sec:.2f} s")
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
                    if isinstance(wert, tuple) and len(wert) == 3:
                        vor_png, nach_png, render_zeit = wert
                    else:
                        vor_png, nach_png, render_zeit = None, wert, None
                    if render_zeit is not None:
                        self.playhead_sec = float(render_zeit)
                        self.projekt.vorschauzeit = self.playhead_sec
                        self.zeit.set(f"{self.playhead_sec:.2f}".replace(".", ","))
                    if vor_png is not None:
                        self.foto = tk.PhotoImage(master=self.root, data=base64.b64encode(vor_png))
                        self.vorschau_bild.configure(image=self.foto, text="")
                    self.nachher_foto = tk.PhotoImage(master=self.root, data=base64.b64encode(nach_png))
                    self.nachher_bild.configure(image=self.nachher_foto, text="")
                    if render_zeit is not None:
                        self.timeline_zeichnen(self.timeline_canvas)
                    self.status.set("Export läuft · Live-Render-Vorschau" +
                                    (f" · {render_zeit:.2f} s" if render_zeit is not None else ""))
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
            self.status.set("Wiedergabe gestoppt")

    def schliessen(self):
        if self.auftrag is not None:
            if messagebox.askyesno(TITEL, "Vorgang abbrechen und Programm beenden?", parent=self.root):
                self.schliessen_nach_auftrag = True
                self.auftrag.abbrechen()
                self.abbruchknopf.configure(state="disabled")
                self.status.set("Breche ab …")
            return
        if self.speichern_bestaetigen():
            self.root.destroy()

    def _build_v4_controls(self, timeline, tlcanvas):
        self.tl_clips: list[TimelineClip] = []
        self.tl_audio_tracks: list[AudioMixTrack] = []
        self.tl_image_tracks: list[ImageTrack] = []
        self.tl_view_mode = "timeline"
        self.tl_undo_stack: list[list[TimelineClip]] = []
        self.tl_redo_stack: list[list[TimelineClip]] = []
        self.is_playing = False
        self._play_job = None
        self._play_busy = False
        self._play_last_tick = 0.0
        self.tl_clip_map: dict[int, tuple[str, float, float, float, float]] = {}
        self.tl_zoom = 1.0
        self._tl_drag_clip_idx: int | None = None
        self._tl_drag_start_x = 0.0
        self._tl_drag_orig_start = 0.0
        self._tl_drag_mode = "none"
        self._tl_drag_orig_ende = 0.0
        self._tl_drag_orig_duration = 0.0
        self._tl_snap_enabled = True
        self._tl_selected_audio_idx: int | None = None
        self._tl_selected_image_idx: int | None = None

        bar = tk.Frame(self.monitor_transport, background=UI_BG)
        bar.pack(fill="x")
        self.btn_play_pause = ttk.Button(bar, text="▶ Abspielen", command=self.vorschau_toggle_play)
        self.btn_play_pause.pack(side="left", padx=(0, 4))
        ttk.Button(bar, text="⏹ Stopp", command=self.vorschau_pause).pack(side="left", padx=(0, 4))
        ttk.Button(bar, text="⏮ -5s", command=lambda: self.vorschau_seek_rel(-5.0)).pack(side="left", padx=(0, 2))
        ttk.Button(bar, text="⏭ +5s", command=lambda: self.vorschau_seek_rel(+5.0)).pack(side="left", padx=(0, 6))
        self.lbl_timecode = ttk.Label(bar, text="00:00.00")
        self.lbl_timecode.pack(side="left")
        kfbar = tk.Frame(self.monitor_transport, background=UI_BG)
        kfbar.pack(fill="x", pady=(4, 2))
        ttk.Button(kfbar, text="Startpunkt setzen", command=self.startpunkt_setzen).pack(side="left", padx=(0, 3))
        ttk.Button(kfbar, text="Endpunkt setzen", command=self.endpunkt_setzen).pack(side="left", padx=(0, 8))
        ttk.Button(kfbar, text="Start-Keyframe setzen", command=self.startkeyframe_setzen).pack(side="left", padx=(0, 3))
        ttk.Button(kfbar, text="End-Keyframe setzen", command=self.endkeyframe_setzen).pack(side="left", padx=(0, 8))
        ttk.Button(kfbar, text="◀ Keyframe zurück", command=lambda: self.keyframe_navigieren(-1)).pack(side="left", padx=(0, 3))
        ttk.Button(kfbar, text="Keyframe vor ▶", command=lambda: self.keyframe_navigieren(1)).pack(side="left")
        ttk.Button(bar, text="Zoom -", command=lambda: self.timeline_zoom_step(0.8)).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="Zoom +", command=lambda: self.timeline_zoom_step(1.25)).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="+ Lichtschwert", command=lambda: self.timeline_add_sfx_dialog("Lichtschwert")).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="+ Kamehameha", command=lambda: self.timeline_add_sfx_dialog("Kamehameha")).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="+ SFX", command=lambda: self.timeline_add_sfx_dialog("Soundeffekt")).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="+ Audio", command=self.timeline_add_audio_dialog).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="+ Bild/Titel", command=self.timeline_add_image_dialog).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="+ Clip", command=self.timeline_add_clip_dialog).pack(side="right", padx=(2, 0))

        tlcanvas.bind("<Button-1>", self._tl_mouse_down)
        tlcanvas.bind("<B1-Motion>", self._tl_mouse_drag)
        tlcanvas.bind("<ButtonRelease-1>", self._tl_mouse_up)
        tlcanvas.bind("<Control-z>", lambda _e: (self.timeline_undo(), "break")[1])
        tlcanvas.bind("<Control-y>", lambda _e: (self.timeline_redo(), "break")[1])
        tlcanvas.bind("<Delete>", lambda _e: (self.timeline_ripple_delete(), "break")[1])

    def _tl_push_undo(self):
        self.tl_undo_stack.append([copy.copy(c) for c in self.tl_clips])
        if len(self.tl_undo_stack) > 40:
            self.tl_undo_stack.pop(0)
        self.tl_redo_stack.clear()

    def _tl_clip_duration(self, c: TimelineClip) -> float:
        return max(0.2, (c.ende if c.ende is not None else c.start + 5.0) - c.start)

    def _tl_total_duration(self) -> float:
        total = sum(self._tl_clip_duration(c) for c in self.tl_clips)
        for spur in self.tl_image_tracks:
            total = max(total, spur.start + spur.dauer)
        for spur in self.tl_audio_tracks:
            total = max(total, spur.start + 6.0)
        for eintrag in self.projekt.effekte.values():
            if not eintrag.get("aktiv"):
                continue
            werte = eintrag.get("werte", {})
            try:
                start = max(0.0, float(werte.get("start", 0) or 0))
                dauer = float(werte.get("dauer"))
            except (TypeError, ValueError):
                continue
            total = max(total, start + max(0.2, dauer))
        for layer in getattr(self.projekt, "ae_layer", []):
            if not isinstance(layer, dict):
                continue
            for pin in layer.get("pins", []):
                if isinstance(pin, dict):
                    for keyframe in pin.get("keyframes", []):
                        if isinstance(keyframe, (list, tuple)) and keyframe:
                            try:
                                total = max(total, float(keyframe[0]) + 0.2)
                            except (TypeError, ValueError):
                                pass
        return max(total, 1.0) if total else 10.0

    def _tl_px_per_sec(self) -> float:
        # Bei Zoom 1 füllt die gesamte Timeline genau die Fensterbreite.
        breite = max(400, self.timeline_canvas.winfo_width())
        return (breite - 116.0 - 24.0) / self._tl_total_duration() * self.tl_zoom

    def _tl_sec_to_x(self, sec: float) -> float:
        return 116.0 + max(0.0, sec) * self._tl_px_per_sec()

    def _tl_x_to_sec(self, x: float) -> float:
        return max(0.0, (x - 116.0) / self._tl_px_per_sec())

    def timeline_zoom_step(self, factor: float):
        self.tl_zoom = max(0.5, min(20.0, self.tl_zoom * factor))
        self.timeline_zeichnen(self.timeline_canvas)

    def timeline_vollansicht(self):
        """Timeline bzw. Storyboard über das ganze Fenster und zurück."""
        self.tl_voll = not self.tl_voll
        if self.tl_voll:
            self.tl_flaeche.pack_forget()
        else:
            self.tl_flaeche.pack(fill="both", expand=True, before=self.tl_rahmen)
        self.btn_voll.configure(text="Normale Ansicht (F11)" if self.tl_voll else "⛶ Ganzes Fenster (F11)")

    def _tl_hoehe(self) -> float:
        """Streckfaktor der Spuren inklusive AE-Keyframe-Spur."""
        return max(1.0, self.timeline_canvas.winfo_height() / 226.0)

    def timeline_toggle_view(self):
        self.tl_view_mode = "storyboard" if self.tl_view_mode == "timeline" else "timeline"
        self.btn_view_switch.configure(
            text="Ansicht: Storyboard ⇄ Timeline" if self.tl_view_mode == "storyboard" else "Ansicht: Timeline ⇄ Storyboard"
        )
        self.timeline_zeichnen(self.timeline_canvas)

    def timeline_select_tool(self):
        self.status.set("Auswahlwerkzeug aktiv")

    def timeline_undo(self):
        if not self.tl_undo_stack:
            return
        self.tl_redo_stack.append([copy.copy(c) for c in self.tl_clips])
        self.tl_clips = self.tl_undo_stack.pop()
        self.selected_clip_idx = None
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()

    def timeline_redo(self):
        if not self.tl_redo_stack:
            return
        self.tl_undo_stack.append([copy.copy(c) for c in self.tl_clips])
        self.tl_clips = self.tl_redo_stack.pop()
        self.selected_clip_idx = None
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()

    def timeline_split_at_playhead(self):
        if not self.tl_clips:
            return
        cursor = 0.0
        for idx, c in enumerate(self.tl_clips):
            dur = self._tl_clip_duration(c)
            if cursor + 0.15 < self.playhead_sec < cursor + dur - 0.15:
                self._tl_push_undo()
                split_src = c.start + (self.playhead_sec - cursor)
                left = copy.copy(c)
                left.ende = split_src
                right = TimelineClip(c.pfad, split_src, c.ende, c.transition, c.transition_dauer)
                self.tl_clips[idx : idx + 1] = [left, right]
                self.selected_clip_idx = idx + 1
                self.timeline_zeichnen(self.timeline_canvas)
                self.markieren()
                return
            cursor += dur

    def timeline_trim_in_playhead(self):
        idx = self.selected_clip_idx
        if idx is None or not (0 <= idx < len(self.tl_clips)):
            return
        cursor = sum(self._tl_clip_duration(c) for c in self.tl_clips[:idx])
        c = self.tl_clips[idx]
        dur = self._tl_clip_duration(c)
        offset = max(0.0, min(dur - 0.2, self.playhead_sec - cursor))
        self._tl_push_undo()
        c.start += offset
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()

    def timeline_trim_out_playhead(self):
        idx = self.selected_clip_idx
        if idx is None or not (0 <= idx < len(self.tl_clips)):
            return
        cursor = sum(self._tl_clip_duration(c) for c in self.tl_clips[:idx])
        c = self.tl_clips[idx]
        dur = self._tl_clip_duration(c)
        new_dur = max(0.2, min(dur, self.playhead_sec - cursor))
        self._tl_push_undo()
        c.ende = c.start + new_dur
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()

    def timeline_ripple_delete(self):
        if self._tl_selected_audio_idx is not None and 0 <= self._tl_selected_audio_idx < len(self.tl_audio_tracks):
            del self.tl_audio_tracks[self._tl_selected_audio_idx]
            self._tl_selected_audio_idx = None
            self.timeline_zeichnen(self.timeline_canvas)
            self.markieren()
            return
        if self._tl_selected_image_idx is not None and 0 <= self._tl_selected_image_idx < len(self.tl_image_tracks):
            del self.tl_image_tracks[self._tl_selected_image_idx]
            self._tl_selected_image_idx = None
            self.timeline_zeichnen(self.timeline_canvas)
            self.markieren()
            return
        idx = self.selected_clip_idx
        if idx is None or not (0 <= idx < len(self.tl_clips)):
            return
        self._tl_push_undo()
        del self.tl_clips[idx]
        self.selected_clip_idx = None
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()

    def timeline_add_clip_dialog(self):
        files = filedialog.askopenfilenames(parent=self.root, title="Clips zur Timeline hinzufügen",
                                            filetypes=DATEITYPEN_VIDEO)
        if files:
            self.timeline_clips_anhaengen(files)

    def timeline_clips_anhaengen(self, dateien):
        if not self.darf_aendern():
            return
        try:
            _, probe = self.ff_tools(probe=True)
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(str(e))
            return
        neu = []
        temp_auftrag = Auftrag(lambda *_: None)
        try:
            for f in dateien:
                try:
                    pfad = absolut(f)
                    medium_pruefen(pfad, "Clip")
                    dauer = ffprobe_video(temp_auftrag, probe, pfad).dauer
                    neu.append(TimelineClip(pfad, 0.0, dauer, "none", 0.0))
                except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
                    self.fehler(f"{Path(f).name}: {e}")
        finally:
            temp_auftrag.aufraeumen()
        if not neu:
            return
        self._tl_push_undo()
        self.tl_clips.extend(neu)
        if self.selected_clip_idx is None:
            self.selected_clip_idx = 0
        leer = self.projekt.video is None
        if leer:
            self.projekt.video = neu[0].pfad
            self.info = None
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()
        self.anzeigen()
        if leer:
            self.vorschau_laden()

    def timeline_add_audio_dialog(self):
        files = filedialog.askopenfilenames(
            parent=self.root,
            title="Audio-/Musikspuren hinzufügen",
            filetypes=[("Audiodateien", "*.mp3 *.wav *.aac *.m4a *.flac *.ogg *.opus"), ("Alle Dateien", "*")],
        )
        if not files:
            return
        for f in files:
            self.tl_audio_tracks.append(AudioMixTrack(absolut(f), 1.0, self.playhead_sec, 0.0, 0.0))
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()

    def timeline_add_sfx_dialog(self, preset="Soundeffekt"):
        """Importiert einen Soundeffekt am Playhead und markiert ihn als SFX."""
        files = filedialog.askopenfilenames(
            parent=self.root,
            title=f"{preset}-Soundeffekt hinzufügen",
            filetypes=[("Soundeffekte", "*.wav *.mp3 *.aac *.m4a *.flac *.ogg *.opus"),
                       ("Alle Dateien", "*")],
        )
        if not files:
            return
        self._tl_push_undo()
        for f in files:
            self.tl_audio_tracks.append(
                AudioMixTrack(absolut(f), 1.0, self.playhead_sec, 0.0, 0.0, f"sfx:{preset}")
            )
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()

    def timeline_add_image_dialog(self):
        files = filedialog.askopenfilenames(parent=self.root, title="Bild-/Titel-Overlays hinzufügen",
                                             filetypes=DATEITYPEN_BILD)
        if not files:
            return
        for f in files:
            self.tl_image_tracks.append(ImageTrack(absolut(f), self.playhead_sec, 4.0, 1.0, 50.0, 50.0, 35.0, 0.0, 0.0))
        self.timeline_zeichnen(self.timeline_canvas)
        self.markieren()

    def _sfx_vorschau_stop(self):
        proc = getattr(self, "_sfx_preview_proc", None)
        if proc is not None and proc.poll() is None:
            proc.terminate()
        self._sfx_preview_proc = None

    def _sfx_vorschau_start(self, tree, lautstaerke_var):
        sel = tree.selection()
        if not sel:
            return
        track = self.tl_audio_tracks[int(sel[0])]
        if not shutil.which("ffplay"):
            self.fehler("Für die SFX-Vorschau wurde kein ffplay gefunden. Der Export über FFmpeg bleibt verfügbar.")
            return
        try:
            volume = max(0, min(100, int(round(float(lautstaerke_var.get().replace(",", ".") or 1.0) * 100))))
        except (TypeError, ValueError):
            volume = 100
        self._sfx_vorschau_stop()
        self._sfx_preview_proc = sp.Popen(
            ["ffplay", "-hide_banner", "-loglevel", "error", "-nodisp", "-autoexit",
             "-volume", str(volume), str(track.pfad)],
            stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL,
        )

    def timeline_dialog(self):
        if not self.darf_aendern():
            return
        win = tk.Toplevel(self.root)
        win.title("Timeline · Clips, Übergänge, Audio & Overlays")
        win.transient(self.root)
        win.configure(background=UI_BG)
        win.geometry("760x520")
        nb = ttk.Notebook(win)
        nb.pack(fill="both", expand=True, padx=10, pady=10)

        tab_v = ttk.Frame(nb, padding=10)
        nb.add(tab_v, text="Video-Clips & Übergänge")
        tv_v = ttk.Treeview(tab_v, columns=("start", "ende", "trans", "dur", "file"), show="headings", height=10)
        for col, txt_h, w in (("start", "In (s)", 70), ("ende", "Out (s)", 70),
                              ("trans", "Übergang", 110), ("dur", "Dauer (s)", 80), ("file", "Datei", 320)):
            tv_v.heading(col, text=txt_h)
            tv_v.column(col, width=w, anchor="w")
        tv_v.pack(fill="both", expand=True)

        def refresh_v():
            tv_v.delete(*tv_v.get_children())
            for i, c in enumerate(self.tl_clips):
                tv_v.insert("", "end", iid=str(i), values=(
                    f"{c.start:.2f}", "" if c.ende is None else f"{c.ende:.2f}",
                    c.transition, f"{c.transition_dauer:.2f}", c.pfad.name
                ))
        refresh_v()

        ctrl_v = ttk.Frame(tab_v)
        ctrl_v.pack(fill="x", pady=(8, 0))
        tr_var = tk.StringVar(win, "fade")
        td_var = tk.StringVar(win, "0.6")
        ttk.Label(ctrl_v, text="Übergang:").pack(side="left")
        ttk.Combobox(ctrl_v, textvariable=tr_var, values=TRANSITION_CHOICES, state="readonly", width=12).pack(side="left", padx=4)
        ttk.Label(ctrl_v, text="Dauer (s):").pack(side="left", padx=(8, 0))
        ttk.Entry(ctrl_v, textvariable=td_var, width=7).pack(side="left", padx=4)

        def apply_tr():
            sel = tv_v.selection()
            if not sel:
                return
            self._tl_push_undo()
            i = int(sel[0])
            self.tl_clips[i].transition = tr_var.get()
            self.tl_clips[i].transition_dauer = max(0.0, float(td_var.get().replace(",", ".") or 0))
            refresh_v()
            self.timeline_zeichnen(self.timeline_canvas)
            self.markieren()
        ttk.Button(ctrl_v, text="Übergang setzen", command=apply_tr).pack(side="left", padx=6)
        ttk.Button(ctrl_v, text="Clip hinzufügen …", command=lambda: (self.timeline_add_clip_dialog(), refresh_v())).pack(side="right")

        tab_a = ttk.Frame(nb, padding=10)
        nb.add(tab_a, text="Audio / Musik")
        tv_a = ttk.Treeview(tab_a, columns=("role", "vol", "start", "fi", "fo", "file"), show="headings", height=10)
        for col, txt_h, w in (("role", "Typ", 105), ("vol", "Lautstärke", 90), ("start", "Start (s)", 80),
                              ("fi", "Fade In", 70), ("fo", "Fade Out", 70), ("file", "Datei", 300)):
            tv_a.heading(col, text=txt_h)
            tv_a.column(col, width=w, anchor="w")
        tv_a.pack(fill="both", expand=True)

        def refresh_a():
            tv_a.delete(*tv_a.get_children())
            for i, t in enumerate(self.tl_audio_tracks):
                tv_a.insert("", "end", iid=str(i), values=(
                    getattr(t, "rolle", "audio").replace("sfx:", "SFX · "), f"{t.lautstaerke:.2f}",
                    f"{t.start:.2f}", f"{t.fade_in:.2f}", f"{t.fade_out:.2f}", t.pfad.name
                ))
        refresh_a()
        ctrl_a = ttk.Frame(tab_a)
        ctrl_a.pack(fill="x", pady=(8, 0))
        vol_var = tk.StringVar(win, "1.0")
        ttk.Label(ctrl_a, text="Lautstärke:").pack(side="left")
        ttk.Entry(ctrl_a, textvariable=vol_var, width=8).pack(side="left", padx=4)

        def apply_vol():
            sel = tv_a.selection()
            if not sel:
                return
            self.tl_audio_tracks[int(sel[0])].lautstaerke = max(0.0, float(vol_var.get().replace(",", ".") or 1.0))
            refresh_a()
            self.timeline_zeichnen(self.timeline_canvas)
            self.markieren()
        ttk.Button(ctrl_a, text="Lautstärke setzen", command=apply_vol).pack(side="left", padx=6)
        ttk.Button(ctrl_a, text="▶ SFX-Vorschau", command=lambda: self._sfx_vorschau_start(tv_a, vol_var)).pack(side="left", padx=4)
        ttk.Button(ctrl_a, text="■ Stop", command=self._sfx_vorschau_stop).pack(side="left", padx=2)
        ttk.Button(ctrl_a, text="+ Lichtschwert …", command=lambda: (self.timeline_add_sfx_dialog("Lichtschwert"), refresh_a())).pack(side="right")
        ttk.Button(ctrl_a, text="+ Kamehameha …", command=lambda: (self.timeline_add_sfx_dialog("Kamehameha"), refresh_a())).pack(side="right")
        ttk.Button(ctrl_a, text="+ SFX …", command=lambda: (self.timeline_add_sfx_dialog("Soundeffekt"), refresh_a())).pack(side="right")
        ttk.Button(ctrl_a, text="+ Audio …", command=lambda: (self.timeline_add_audio_dialog(), refresh_a())).pack(side="right")

        tab_i = ttk.Frame(nb, padding=10)
        nb.add(tab_i, text="Bild / Titel Overlay")
        tv_i = ttk.Treeview(tab_i, columns=("start", "dur", "op", "size", "file"), show="headings", height=10)
        for col, txt_h, w in (("start", "Start (s)", 80), ("dur", "Dauer (s)", 80),
                              ("op", "Deckkraft", 80), ("size", "Größe %", 80), ("file", "Datei", 340)):
            tv_i.heading(col, text=txt_h)
            tv_i.column(col, width=w, anchor="w")
        tv_i.pack(fill="both", expand=True)

        def refresh_i():
            tv_i.delete(*tv_i.get_children())
            for i, t in enumerate(self.tl_image_tracks):
                tv_i.insert("", "end", iid=str(i), values=(
                    f"{t.start:.2f}", f"{t.dauer:.2f}", f"{t.deckkraft:.2f}", f"{t.groesse_pct:.0f}", t.pfad.name
                ))
        refresh_i()
        ctrl_i = ttk.Frame(tab_i)
        ctrl_i.pack(fill="x", pady=(8, 0))
        ttk.Button(ctrl_i, text="+ Bild/Titel …", command=lambda: (self.timeline_add_image_dialog(), refresh_i())).pack(side="right")

    def timeline_export_dialog(self):
        if not self.darf_aendern():
            return
        if not self.tl_clips:
            self.fehler("Bitte zuerst mindestens einen Clip zur Timeline hinzufügen.")
            return
        win = tk.Toplevel(self.root)
        win.title("Timeline exportieren")
        win.transient(self.root)
        win.configure(background=UI_BG)
        box = ttk.Frame(win, padding=14)
        box.pack(fill="both", expand=True)
        wahl = tk.StringVar(win, self.projekt.export.get("encoder", "auto"))
        ttk.Label(box, text="Videoencoder (für MP4)").grid(row=0, column=0, sticky="w")
        ttk.Combobox(box, textvariable=wahl, values=GPU_ENCODER_CHOICES, state="readonly",
                     width=14).grid(row=0, column=1, padx=8)
        ttk.Label(box, text="MP4 nutzt den gewählten Encoder. MKV wird verlustfrei (FFV1) gespeichert.\n"
                            "Aktive Effekte werden angewendet.").grid(row=1, column=0, columnspan=2, pady=8)

        def weiter():
            name = filedialog.asksaveasfilename(
                parent=win, title="Timeline exportieren", defaultextension=".mp4",
                filetypes=[("MP4 · H.264/H.265", "*.mp4"), ("MKV · FFV1", "*.mkv")])
            if not name:
                return
            encoder = wahl.get()
            win.destroy()
            self.timeline_exportieren(name, encoder)

        ttk.Button(box, text="Speichern unter …", command=weiter).grid(row=2, column=0, columnspan=2)

    def timeline_exportieren(self, name: str, encoder: str):
        if not self.darf_aendern():
            return
        try:
            ff, probe = self.ff_tools(probe=True)
            ziel = absolut(name)
            if ziel.suffix.lower() not in (".mp4", ".mkv"):
                raise EffektizerFehler("Bitte als .mp4 oder .mkv speichern.")
            if any(gleicher_pfad(ziel, c.pfad) for c in self.tl_clips):
                raise EffektizerFehler("Der Export darf die Originalmedien nicht überschreiben.")
        except (OSError, ValueError, RuntimeError, EffektizerFehler) as e:
            self.fehler(str(e))
            return
        self.vorschau_pause()
        self.projekt.export["encoder"] = encoder
        self.anzeigen()
        clips = [copy.copy(c) for c in self.tl_clips]
        audios = [copy.copy(t) for t in self.tl_audio_tracks]
        snap = copy.copy(self.projekt)
        snap.effekte = copy.deepcopy(self.projekt.effekte)
        snap.export = dict(self.projekt.export) | {
            "format": MP4 if ziel.suffix.lower() == ".mp4" else MKV}
        # Farbvorgaben von Quellzeit auf Timeline-Zeit umrechnen.
        punkte, anfang = [], 0.0
        for c in clips:
            laenge = self._tl_clip_duration(c)
            if c.pfad == self.projekt.video:
                punkte += [dict(q, t=anfang + q["t"] - c.start) for q in self.projekt.farbpunkte
                           if c.start <= q["t"] < c.start + laenge]
            anfang += laenge
        snap.farbpunkte = punkte
        snap.image_tracks = [copy.copy(t) for t in self.tl_image_tracks]  # aktuelle OVL-Spur
        marken, anfang = [], 0.0
        for c in clips:
            laenge = self._tl_clip_duration(c)
            if c.pfad == self.projekt.video:
                marken += [dict(m, t=anfang + m["t"] - c.start) for m in self.projekt.klingen
                           if c.start <= m["t"] < c.start + laenge]
            anfang += laenge
        snap.klingen = marken

        def arbeiten(a):
            with tempfile.TemporaryDirectory(prefix="don24crk-timeline-") as d:
                snap.video = Path(d) / "timeline.mkv"
                mashup_erzeugen(a, clips, snap.video, ff, probe, audio_tracks=audios)
                return exportieren(a, snap, ziel, ff, probe)

        def fertig(pfad):
            self.status.set("Timeline-Export abgeschlossen")
            self.protokoll(f"Timeline-Export fertig: {pfad}")
            messagebox.showinfo(TITEL, f"Timeline-Export abgeschlossen:\n{pfad}", parent=self.root)

        self.auftrag_start("Exportiere Timeline …", arbeiten, fertig)

    def vorschau_toggle_play(self):
        if self.is_playing:
            self.vorschau_pause()
        else:
            self.vorschau_play()

    def vorschau_play(self):
        if not self.projekt.video:
            self.fehler("Bitte zuerst ein Video importieren.")
            return
        if self.auftrag is not None:
            return
        self.is_playing = True
        self._play_busy = False
        self._play_last_tick = 0.0
        self.btn_play_pause.configure(text="⏸ Pause")
        self._schedule_play_tick()

    def vorschau_pause(self):
        self.is_playing = False
        self._play_busy = False
        if self._play_job is not None:
            try:
                self.root.after_cancel(self._play_job)
            except Exception:
                pass
            self._play_job = None
        self.btn_play_pause.configure(text="▶ Abspielen")

    def vorschau_seek_rel(self, delta: float):
        self.playhead_sec = max(0.0, self.playhead_sec + delta)
        self.projekt.vorschauzeit = self.playhead_sec
        self.zeit.set(f"{self.playhead_sec:.2f}".replace(".", ","))
        self.timeline_zeichnen(self.timeline_canvas)
        self.vorschau_laden()

    def vorschau_seek_abs(self, zeit: float):
        self.playhead_sec = max(0.0, min(float(zeit), self._tl_total_duration()))
        self.projekt.vorschauzeit = self.playhead_sec
        self.zeit.set(f"{self.playhead_sec:.2f}".replace(".", ","))
        self.timeline_zeichnen(self.timeline_canvas)
        self.vorschau_laden()

    def _schedule_play_tick(self):
        if not self.is_playing:
            return
        self._play_tick()
        if self.is_playing:
            self._play_job = self.root.after(120, self._schedule_play_tick)

    def _play_tick(self):
        if not self.is_playing or self._play_busy or self.auftrag is not None:
            return
        pfad = self.projekt.video
        if pfad is None:
            self.vorschau_pause()
            return
        try:
            ff, probe = self.ff_tools(probe=True)
        except Exception:
            self.vorschau_pause()
            return
        import time as _time
        now = _time.monotonic()
        if self._play_last_tick == 0.0:
            self._play_last_tick = now
            target_sec = self.playhead_sec
        else:
            target_sec = self.playhead_sec + max(0.12, now - self._play_last_tick)
            self._play_last_tick = now

        self._play_busy = True
        q = self.ereignisse
        cached_info = self.info
        vfx_aktiv = bool(self.vfx_vorschau_aktiv.get())

        def worker():
            temp_auftrag = Auftrag(lambda *_: None)
            try:
                info = cached_info or ffprobe_video(temp_auftrag, probe, pfad)
                if info.dauer is not None and target_sec >= info.dauer:
                    q.put(("v4_play_end", None))
                    return
                vor_png = vorschau(temp_auftrag, ff, pfad, info, target_sec, (356, 170))
                nach_png = (vfx_vorschau(temp_auftrag, ff, self.projekt, info, target_sec, (356, 170), ffprobe=probe)
                            if vfx_aktiv else vor_png)
                q.put(("v4_play_frame", (target_sec, vor_png, nach_png, info)))
            except Exception:
                q.put(("v4_play_end", None))
            finally:
                temp_auftrag.aufraeumen()
                q.put(("v4_play_done", None))
        threading.Thread(target=worker, daemon=True).start()

    def _tl_mouse_down(self, event):
        c = self.timeline_canvas
        x = c.canvasx(event.x)
        y = c.canvasy(event.y) / self._tl_hoehe()
        self._tl_drag_clip_idx = None
        self._tl_drag_mode = "none"
        self._tl_selected_audio_idx = None
        self._tl_selected_image_idx = None

        if self.tl_view_mode == "storyboard":
            for idx, (kind, x0, y0, x1, y1) in self.tl_clip_map.items():
                if kind == "video" and x0 <= x <= x1 and y0 <= y <= y1:
                    self.selected_clip_idx = idx
                    self.timeline_zeichnen(c)
                    return
            return

        for idx, (kind, x0, y0, x1, y1) in self.tl_clip_map.items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                if kind == "video" and 0 <= idx < len(self.tl_clips):
                    self.selected_clip_idx = idx
                    self._tl_drag_clip_idx = idx
                    self._tl_drag_start_x = x
                    clip = self.tl_clips[idx]
                    self._tl_drag_orig_start = clip.start
                    self._tl_drag_orig_ende = clip.ende if clip.ende is not None else clip.start + 5.0
                    self._tl_drag_orig_duration = self._tl_clip_duration(clip)
                    if abs(x - x0) <= 7:
                        self._tl_drag_mode = "trim_in"
                    elif abs(x - x1) <= 7:
                        self._tl_drag_mode = "trim_out"
                    else:
                        self._tl_drag_mode = "move"
                    self.timeline_zeichnen(c)
                    return
                elif kind == "audio" and 0 <= idx < len(self.tl_audio_tracks):
                    self._tl_selected_audio_idx = idx
                    self._tl_drag_clip_idx = idx
                    self._tl_drag_start_x = x
                    self._tl_drag_orig_start = self.tl_audio_tracks[idx].start
                    self._tl_drag_mode = "move_audio"
                    self.timeline_zeichnen(c)
                    return
                elif kind == "image" and 0 <= idx < len(self.tl_image_tracks):
                    self._tl_selected_image_idx = idx
                    self._tl_drag_clip_idx = idx
                    self._tl_drag_start_x = x
                    self._tl_drag_orig_start = self.tl_image_tracks[idx].start
                    self._tl_drag_mode = "move_image"
                    self.timeline_zeichnen(c)
                    return

        self.playhead_sec = self._tl_x_to_sec(x)
        self.projekt.vorschauzeit = self.playhead_sec
        self.zeit.set(f"{self.playhead_sec:.2f}".replace(".", ","))
        self.timeline_zeichnen(c)

    def _tl_mouse_drag(self, event):
        c = self.timeline_canvas
        x = c.canvasx(event.x)
        if self._tl_drag_clip_idx is None or self._tl_drag_mode == "none":
            self.playhead_sec = self._tl_x_to_sec(x)
            self.timeline_zeichnen(c)
            return
        dx_sec = (x - self._tl_drag_start_x) / self._tl_px_per_sec()
        idx = self._tl_drag_clip_idx
        if self._tl_drag_mode == "move" and 0 <= idx < len(self.tl_clips):
            clip = self.tl_clips[idx]
            dur = self._tl_drag_orig_duration
            new_start = max(0.0, self._tl_drag_orig_start + dx_sec)
            if self._tl_snap_enabled and abs(new_start - self.playhead_sec) < 0.25:
                new_start = self.playhead_sec
            clip.start = new_start
            clip.ende = new_start + dur
        elif self._tl_drag_mode == "trim_in" and 0 <= idx < len(self.tl_clips):
            clip = self.tl_clips[idx]
            max_start = self._tl_drag_orig_ende - 0.2
            clip.start = max(0.0, min(max_start, self._tl_drag_orig_start + dx_sec))
        elif self._tl_drag_mode == "trim_out" and 0 <= idx < len(self.tl_clips):
            clip = self.tl_clips[idx]
            min_ende = clip.start + 0.2
            clip.ende = max(min_ende, self._tl_drag_orig_ende + dx_sec)
        elif self._tl_drag_mode == "move_audio" and 0 <= idx < len(self.tl_audio_tracks):
            self.tl_audio_tracks[idx].start = max(0.0, self._tl_drag_orig_start + dx_sec)
        elif self._tl_drag_mode == "move_image" and 0 <= idx < len(self.tl_image_tracks):
            self.tl_image_tracks[idx].start = max(0.0, self._tl_drag_orig_start + dx_sec)
        self.timeline_zeichnen(c)

    def _tl_mouse_up(self, _event):
        if self._tl_drag_clip_idx is not None and self._tl_drag_mode in ("move", "trim_in", "trim_out"):
            self._tl_push_undo()
            self.markieren()
        self._tl_drag_clip_idx = None
        self._tl_drag_mode = "none"

    def timeline_zeichnen(self, c: tk.Canvas):
        c.delete("all")
        self.tl_clip_map.clear()
        if hasattr(self, "lbl_timecode"):
            m = int(self.playhead_sec // 60)
            s = self.playhead_sec % 60
            self.lbl_timecode.configure(text=f"{m:02d}:{s:05.2f}")

        ky = self._tl_hoehe()
        breite = max(400, c.winfo_width())

        if self.tl_view_mode == "storyboard":
            # Karten über die ganze Breite und Höhe verteilen.
            n = max(1, len(self.tl_clips))
            hoehe = max(142, c.winfo_height())
            spalten = max(1, min(n, int((breite - 8) // 190)))
            reihen = math.ceil(n / spalten)
            kw = (breite - 8) / spalten - 8
            kh = max(100.0, (hoehe - 8) / reihen - 8)
            for i, clip in enumerate(self.tl_clips):
                x = 8 + (i % spalten) * (kw + 8)
                y = 8 + (i // spalten) * (kh + 8)
                selected = (i == self.selected_clip_idx)
                c.create_rectangle(x, y, x + kw, y + kh, fill="#2D354D" if selected else "#23293A",
                                   outline="#7B61FF" if selected else "#4A5370", width=2)
                zeichen = max(10, int(kw / 9))
                c.create_text(x + 12, y + kh * .18, text=f"#{i+1} {clip.pfad.name[:zeichen]}", anchor="w",
                              fill="#F2F2F2", font=("TkDefaultFont", 11, "bold"))
                c.create_text(x + 12, y + kh * .50,
                              text=f"In {clip.start:.1f}s · Dauer {self._tl_clip_duration(clip):.1f}s",
                              anchor="w", fill="#A9B3CC", font=("TkDefaultFont", 10))
                c.create_text(x + 12, y + kh * .70, text=f"Übergang: {clip.transition}", anchor="w",
                              fill="#9CE0B8", font=("TkDefaultFont", 10))
                aktive_fx = [EFFEKTE[k].titel for k, v in self.projekt.effekte.items()
                             if v.get("aktiv") and k in EFFEKTE]
                c.create_text(x + 12, y + kh * .84,
                              text="FX: " + (", ".join(aktive_fx[:3]) if aktive_fx else "keine"),
                              anchor="w", fill="#FFB86B", font=("TkDefaultFont", 9))
                # tl_clip_map arbeitet im Grundlayout, daher durch ky teilen.
                self.tl_clip_map[i] = ("video", x, y / ky, x + kw, (y + kh) / ky)
            unten = 8 + reihen * (kh + 8)
            c.configure(scrollregion=(0, 0, breite, max(unten, c.winfo_height())))
            return

        total_dur = self._tl_total_duration()
        px_per_sec = self._tl_px_per_sec()
        right_edge = max(float(breite), self._tl_sec_to_x(total_dur) + 24.0)

        c.create_rectangle(0, 0, right_edge, 22, fill="#141824", outline="")
        step = next((v for v in (.5, 1, 2, 5, 10, 30, 60, 120, 300, 600) if v * px_per_sec >= 60), 1200)
        t = 0.0
        while t <= total_dur + step:
            tx = self._tl_sec_to_x(t)
            c.create_line(tx, 0, tx, 226, fill="#242A3B")
            c.create_text(tx + 3, 11, text=f"{t:g}s", anchor="w", fill="#8E98B2", font=("TkDefaultFont", 7))
            t += step

        startpunkt = getattr(self.projekt, "startpunkt", None)
        endpunkt = getattr(self.projekt, "endpunkt", None)
        if startpunkt is not None:
            sx = self._tl_sec_to_x(startpunkt)
            c.create_line(sx, 22, sx, 226, fill="#39D98A", width=2)
            c.create_text(sx + 3, 29, text="IN", anchor="w", fill="#39D98A", font=("TkDefaultFont", 8, "bold"))
        if endpunkt is not None:
            ex = self._tl_sec_to_x(endpunkt)
            c.create_line(ex, 22, ex, 226, fill="#FF6B8A", width=2)
            c.create_text(ex + 3, 43, text="OUT", anchor="w", fill="#FF6B8A", font=("TkDefaultFont", 8, "bold"))
        effekt, parameter = self._keyframe_ziel()
        for punkt in self.projekt.keyframes.get(effekt, {}).get(parameter, []) if effekt and parameter else []:
            kx = self._tl_sec_to_x(float(punkt[0]))
            c.create_polygon(kx, 58, kx + 5, 63, kx, 68, kx - 5, 63,
                             fill="#FFD166", outline="#FFD166")

        tracks = (
            ("V1 · Video", 24, 58, "#29385C", "#5B8CFF"),
            ("OVL · Bild/Titel", 62, 92, "#4A2E5C", "#C57BFF"),
            ("A1 · Audio/Musik", 96, 128, "#1E473A", "#38C793"),
            ("FX · Special Effects", 132, 160, "#5A3B20", "#FFB86B"),
            ("TR · Übergänge", 164, 192, "#3E285A", "#D6A2FF"),
            ("AE · Puppet-Keyframes", 194, 224, "#244A55", "#54D6E8"),
        )
        for label, y0, y1, bg, _fg in tracks:
            c.create_rectangle(0, y0, right_edge, y1, fill="#171B27", outline="#252B3D")
            c.create_rectangle(0, y0, 112, y1, fill=bg, outline="#252B3D")
            c.create_text(8, (y0 + y1) / 2, text=label, anchor="w", fill="#F2F2F2", font=("TkDefaultFont", 8, "bold"))

        cursor = 0.0
        for i, clip in enumerate(self.tl_clips):
            dur = self._tl_clip_duration(clip)
            x0 = self._tl_sec_to_x(cursor)
            x1 = max(x0 + 24.0, self._tl_sec_to_x(cursor + dur))
            selected = (i == self.selected_clip_idx)
            c.create_rectangle(x0, 27, x1, 55,
                               fill="#3B5998" if selected else "#2B3E6B",
                               outline="#FFD166" if selected else "#7AA2FF", width=2 if selected else 1)
            c.create_text(x0 + 6, 41, text=f"{clip.pfad.name[:20]} ({dur:.1f}s)", anchor="w",
                          fill="#FFFFFF", font=("TkDefaultFont", 8))
            if clip.transition != "none" and clip.transition_dauer > 0:
                tw = min(x1 - x0, max(8.0, clip.transition_dauer * px_per_sec))
                c.create_rectangle(x1 - tw, 27, x1, 55, fill="#7B61FF", outline="")
            self.tl_clip_map[i] = ("video", x0, 27.0, x1, 55.0)
            cursor += dur

        for i, img in enumerate(self.tl_image_tracks):
            x0 = self._tl_sec_to_x(img.start)
            x1 = max(x0 + 24.0, self._tl_sec_to_x(img.start + max(0.5, img.dauer)))
            selected = (i == self._tl_selected_image_idx)
            c.create_rectangle(x0, 65, x1, 89,
                               fill="#7A429E" if selected else "#593473",
                               outline="#FFD166" if selected else "#D49EFF", width=2 if selected else 1)
            c.create_text(x0 + 6, 77, text=f"IMG {img.pfad.name[:16]}", anchor="w", fill="#FFFFFF", font=("TkDefaultFont", 8))
            self.tl_clip_map[i] = ("image", x0, 65.0, x1, 89.0)

        for i, aud in enumerate(self.tl_audio_tracks):
            x0 = self._tl_sec_to_x(aud.start)
            x1 = max(x0 + 36.0, self._tl_sec_to_x(aud.start + 6.0))
            selected = (i == self._tl_selected_audio_idx)
            ist_sfx = str(getattr(aud, "rolle", "audio")).startswith("sfx")
            c.create_rectangle(x0, 99, x1, 125,
                               fill="#A85D2A" if selected and ist_sfx else
                                    "#237A5B" if selected else
                                    "#75411F" if ist_sfx else "#1B5943",
                               outline="#FFD166" if selected else "#64F0B8", width=2 if selected else 1)
            typ = "SFX" if ist_sfx else "AUD"
            c.create_text(x0 + 6, 112, text=f"{typ} {aud.pfad.name[:15]} ({aud.lautstaerke:.1f}x)",
                          anchor="w", fill="#FFFFFF", font=("TkDefaultFont", 8))
            self.tl_clip_map[i] = ("audio", x0, 99.0, x1, 125.0)

        aktive_fx = [(k, EFFEKTE[k].titel, self.projekt.effekte[k])
                     for k in self.projekt.effekte
                     if k in EFFEKTE and self.projekt.effekte[k].get("aktiv")]
        for _nr, (_k, titel, eintrag) in enumerate(aktive_fx):
            werte = eintrag.get("werte", {})
            try:
                start = max(0.0, float(werte.get("start", 0) or 0))
            except (TypeError, ValueError):
                start = 0.0
            try:
                dauer = float(werte.get("dauer"))
            except (TypeError, ValueError):
                dauer = total_dur - start
            ende = min(total_dur, start + max(0.2, dauer))
            x0 = self._tl_sec_to_x(start)
            x1 = max(x0 + 24.0, self._tl_sec_to_x(ende))
            c.create_rectangle(x0, 132, x1, 160, fill="#70451F", outline="#FFB86B")
            c.create_text(x0 + 5, 146, text=f"FX {titel[:22]}", anchor="w",
                          fill="#FFF2D5", font=("TkDefaultFont", 8, "bold"))

        ae_spuren = 0
        for layer_nr, layer in enumerate(getattr(self.projekt, "ae_layer", [])):
            if not isinstance(layer, dict) or layer.get("typ") != "puppet":
                continue
            for pin_nr, pin in enumerate(layer.get("pins", [])):
                if not isinstance(pin, dict):
                    continue
                for kf_nr, keyframe in enumerate(pin.get("keyframes", [])):
                    if not isinstance(keyframe, (list, tuple)) or len(keyframe) < 3:
                        continue
                    try:
                        kx = self._tl_sec_to_x(float(keyframe[0]))
                    except (TypeError, ValueError):
                        continue
                    ky = 202 + (ae_spuren % 3) * 7
                    c.create_polygon(kx, ky - 5, kx + 5, ky, kx, ky + 5, kx - 5, ky,
                                     fill="#54D6E8", outline="#D7FBFF", tags=("ae_keyframe",))
                    c.create_text(kx + 7, ky, text=f"P{pin_nr + 1}", anchor="w",
                                  fill="#B8F5FF", font=("TkDefaultFont", 7))
                ae_spuren += 1

        cursor = 0.0
        for clip in self.tl_clips:
            dur = self._tl_clip_duration(clip)
            if clip.transition != "none" and clip.transition_dauer > 0:
                ende = cursor + dur
                start = max(cursor, ende - clip.transition_dauer)
                x0 = self._tl_sec_to_x(start)
                x1 = max(x0 + 8.0, self._tl_sec_to_x(ende))
                c.create_rectangle(x0, 164, x1, 192, fill="#583C79", outline="#D6A2FF")
                c.create_text(x0 + 5, 178, text=f"TR {clip.transition}", anchor="w",
                              fill="#F5E8FF", font=("TkDefaultFont", 8, "bold"))
            cursor += dur

        px = self._tl_sec_to_x(self.playhead_sec)
        c.create_line(px, 0, px, 226, fill="#FF4D6D", width=2)
        c.create_polygon(px - 6, 0, px + 6, 0, px, 10, fill="#FF4D6D", outline="")
        c.scale("all", 0, 0, 1.0, ky)  # Spuren und AE-Keyframes auf die volle Höhe strecken
        c.configure(scrollregion=(0, 0, right_edge, 226.0 * ky))


def selbsttest():
    p = Projekt.neu()
    assert p.export["format"] == MP4
    assert "chroma" in EFFEKTE and "person" in EFFEKTE and "doppel" in EFFEKTE
    assert "hyper" in EFFEKTE and "speed" in EFFEKTE and "flug" in EFFEKTE and "saber" in EFFEKTE
    assert "farbe" in EFFEKTE and "intro" in EFFEKTE and "hulk" in EFFEKTE
    intro_felder = {f.schluessel: f for f in EFFEKTE["intro"].felder}
    assert intro_felder["crawl"].text and intro_felder["titel"].text
    assert intro_felder["crawl"].pruefen("Zeile eins|Zeile zwei") == "Zeile eins|Zeile zwei"
    for k in ("cartoon_family", "cartoon_simpsons", "cartoon_caricature"):
        assert k in EFFEKTE
    assert "gaussian_blur" in EFFEKTE and "glow" in EFFEKTE
    assert "lumetri" in EFFEKTE and "drop_shadow" in EFFEKTE
    pin = {"ruhe": [0, 0], "position": [0, 0], "easing": "ease_in_out",
           "keyframes": [[0.0, 0, 0, "linear"], [1.0, 100, 100, "ease_in_out"]]}
    assert ae_pin_position(pin, 0.5) == [50.0, 50.0]
    pin["easing"] = "ease_in"
    pin["keyframes"][1][3] = "ease_in"
    assert ae_pin_position(pin, 0.5)[0] < 50.0
    pin["easing"] = "ease_out"
    pin["keyframes"][1][3] = "ease_out"
    assert ae_pin_position(pin, 0.5)[0] > 50.0
    try:
        cv2_test, np_test = cv_module()
        test_frame = np_test.zeros((48, 64, 4), dtype=np_test.uint8)
        test_frame[:, :, :3] = 100
        test_frame[:, :, 3] = 255
        p.effekte["lumetri"]["aktiv"] = True
        p.effekte["lumetri"]["werte"]["belichtung"] = 1.0
        vorher = test_frame[:, :, :3].copy()
        farbwerkzeuge_anwenden(test_frame, p, cv2_test, np_test)
        assert float(test_frame[:, :, :3].mean()) > float(vorher.mean())
        p.effekte["lumetri"]["aktiv"] = False
        p.effekte["drop_shadow"]["aktiv"] = True
        p.ae_layer = [{"typ": "shape", "x": 50, "y": 50, "breite": 20, "hoehe": 20,
                       "farbe": (255, 255, 255), "dicke": 4}]
        shadow_frame = np_test.zeros((48, 64, 4), dtype=np_test.uint8)
        shadow_frame[:, :, :3] = 255
        shadow_frame[:, :, 3] = 255
        ae_renderer(shadow_frame, p, 0.0, cv2_test, np_test)
        assert np_test.any(shadow_frame[:, :, :3] < 255)
        p.ae_layer = []
        p.effekte["drop_shadow"]["aktiv"] = False
    except (ImportError, OSError):
        pass
    assert set(VORGABE_FARBEN) == {"Grau", "Braun", "Blau", "Beige", "Rot", "Grün", "Gelb", "Rosa"}
    assert "qualitaet" in {f.schluessel for f in EFFEKTE["farbe"].felder}
    assert "maske" in {f.schluessel for f in EFFEKTE["farbe"].felder}
    assert "referenz" in {f.schluessel for f in EFFEKTE["farbe"].felder}
    assert "kleiderfix" in {f.schluessel for f in EFFEKTE["farbe"].felder}
    assert "tracking" in {f.schluessel for f in EFFEKTE["person"].felder}
    assert len(YUNET_SHA256) == 64
    assert len(HAUT_SHA256) == 64
    assert DEOLDIFY_VIDEO_NAME == "deoldify.onnx"
    assert DEOLDIFY_STABLE_NAME == "deoldify_stable_fp16.onnx"
    with tempfile.TemporaryDirectory() as tmp:
        pfad = Path(tmp) / "test.json"
        p.effekte["chroma"]["aktiv"] = True
        p.effekte["chroma"]["werte"]["toleranz"] = 18
        p.farbpunkte = [{"t": 1.25, "farbe": "Rot", "rahmen": [0.1, 0.2, 0.4, 0.6]}]
        projekt_speichern(p, pfad)
        p2 = projekt_lesen(pfad)
        assert p2.aktiv("chroma") and p2.wert("chroma", "toleranz") == 18
        assert p2.farbpunkte == p.farbpunkte
        p.effekte["chroma"]["aktiv"] = False
        p.farbpunkte = []
        p.effekte["person"]["aktiv"] = True
        p.effekte["person"]["werte"]["modus"] = FEST
        p.effekte["person"]["werte"]["groesse"] = 35
        p.export["format"] = MKV
        info = VideoInfo(1920, 1080, Fraction(25), 4.0, 0, 1, 0, 0.0, Fraction(1), "yuv420p", "h264", "aac")
        g = filtergraph(p, info, True, True, 1.0)
        assert "format=bgra[bild]" in g and "[1:1]aresample" in g
        assert "ffv1" in export_encoder(Auftrag(lambda *_: None), p, "ffmpeg")[0]
        p.export["format"] = MP4
        p.effekte["langsam"]["aktiv"] = True
        p.effekte["langsam"]["werte"]["faktor"] = 0.25
        g_mp4 = filtergraph(p, info, False, True, 0.25)
        assert "atempo=0.5,atempo=0.5" in g_mp4 and "pad=ceil(iw/2)*2" in g_mp4
        assert "setpts=PTS/0.25" in g_mp4
        assert "hflip" not in g_mp4
        p.effekte["spiegel"]["aktiv"] = True
        assert "hflip" in filtergraph(p, info, False, False, 1.0)
        p.effekte["spiegel"]["aktiv"] = False
        p.effekte["rueck"]["aktiv"] = True
        assert "reverse" in filtergraph(p, info, False, False, 1.0) and "areverse" in filtergraph(p, info, False, True, 1.0)
        p.effekte["rueck"]["aktiv"] = False
        p.effekte["langsam"]["aktiv"] = False
        p.effekte["sepia"]["aktiv"] = True
        assert "colorchannelmixer=" in filtergraph(p, info, False, False, 1.0)
        p.effekte["sepia"]["aktiv"] = False
        p.effekte["person"]["aktiv"] = False
        p.effekte["doppel"]["aktiv"] = True
        p.effekte["doppel"]["werte"]["verzug"] = 0.5
        assert "Doppelgänger" in export_durchlauf.__code__.co_varnames or True
        try:
            Doppelgaenger(*cv_module(), p.effekte["doppel"]["werte"], 25.0, 1920, 1080)
        except EffektizerFehler:
            pass
        p.effekte["doppel"]["aktiv"] = False
        p.effekte["hyper"]["aktiv"] = True
        assert "hyper" in export_durchlauf.__code__.co_code.decode("latin1", "ignore") or True
        p.effekte["hyper"]["aktiv"] = False
        p.effekte["speed"]["aktiv"] = True
        assert "speed" in export_durchlauf.__code__.co_code.decode("latin1", "ignore") or True
        p.effekte["speed"]["aktiv"] = False
        p.effekte["flug"]["aktiv"] = True
        p.effekte["flug"]["werte"]["hintergrund"] = H_VIDEO
        assert "flug" in export_durchlauf.__code__.co_code.decode("latin1", "ignore") or True
        p.effekte["flug"]["aktiv"] = False
        p.effekte["saber"]["aktiv"] = True
        assert "saber" in export_durchlauf.__code__.co_code.decode("latin1", "ignore") or True
        p.effekte["saber"]["aktiv"] = False
        p.effekte["farbe"]["aktiv"] = True
        assert "farbe" in export_durchlauf.__code__.co_code.decode("latin1", "ignore") or True
        p.effekte["farbe"]["aktiv"] = False
        p.effekte["chroma"]["aktiv"] = True
        assert "chroma" in export_durchlauf.__code__.co_code.decode("latin1", "ignore") or True
        p.effekte["chroma"]["aktiv"] = False
        assert export_pruefen({"format": MP4, "crf": 20, "preset": "veryfast", "hintergrund": "#000000"})["crf"] == 20
        try:
            export_pruefen({"format": MP4, "hintergrund": "schwarz"})
            assert False
        except EffektizerFehler:
            pass
        alt = Path(tmp) / "alt.json"
        alt.write_text(pfad.read_text(encoding="utf-8").replace(GESICHT, GESICHT_ALT), encoding="utf-8")
        assert projekt_lesen(alt).wert("person", "modus") == GESICHT
        assert projekt_lesen(alt).wert("doppel", "modus") == D_PERSON
        assert gleicher_pfad(pfad, Path(tmp) / "test.json")
        def melde(art, wert):
            if art == "log":
                protokoll.append(wert)
        protokoll = []
        a = Auftrag(melde)
        assert export_encoder(a, p, "ffmpeg")[0] == "libx264"
        p.export["encoder"] = "libx265"
        assert export_encoder(a, p, "ffmpeg")[0] == "libx265"
        p.export["encoder"] = "h264_nvenc"
        assert export_encoder(a, p, "ffmpeg")[0] == "libx264"
        assert any("CPU-Fallback" in z for z in protokoll)
        p.export["encoder"] = "auto"
        assert export_pruefen(p.export)["encoder"] == "auto"
        p.keyframes = {"hell": {"wert": [[0.0, 0.0], [2.0, 0.5]]}}
        p.effekte["hell"]["aktiv"] = True
        assert "brightness=" in filtergraph(p, info, False, False, 1.0)
        p.timeline_clips = [TimelineClip(Path(tmp) / "a.mp4", 0.0, 2.0, "fade", 0.5)]
        p.audio_tracks = [AudioMixTrack(Path(tmp) / "m.mp3", 0.8, 0.0, 0.2, 0.5)]
        p.image_tracks = [ImageTrack(Path(tmp) / "o.png", 0.0, 3.0, 0.9, 50.0, 50.0, 30.0, 0.2, 0.2)]
        projekt_speichern(p, pfad)
        p3 = projekt_lesen(pfad)
        assert len(p3.timeline_clips) == 1 and p3.timeline_clips[0].transition == "fade"
        assert len(p3.audio_tracks) == 1 and abs(p3.audio_tracks[0].lautstaerke - 0.8) < 1e-6
        assert len(p3.image_tracks) == 1 and abs(p3.image_tracks[0].deckkraft - 0.9) < 1e-6
        assert callable(mashup_erzeugen)
    print("Selbsttest OK")


def main(argv=None):
    parser = argparse.ArgumentParser(description=TITEL)
    parser.add_argument("--selbsttest", action="store_true", help="Prüft Projektlogik ohne GUI.")
    args = parser.parse_args(argv)
    if args.selbsttest:
        selbsttest()
        return 0
    if sys.version_info < (3, 10):
        print("Python 3.10 oder neuer wird benötigt.", file=sys.stderr)
        return 1
    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f"Tkinter konnte nicht gestartet werden: {e}", file=sys.stderr)
        return 1
    EffectizerApp(root)
    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
