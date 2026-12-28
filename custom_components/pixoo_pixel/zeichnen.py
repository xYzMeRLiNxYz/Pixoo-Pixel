"""Macht aus einer Komponentenliste ein Standbild oder eine Animation.

Komponenten: rectangle, text und image wie bei divoom_pixoo. Bewegung über Zusatzangaben
(f = Bildnummer): dx/dy = Versatz je Bild, an = sichtbar je Bild, fall/zieh = [Tempo, Strecke],
farben = Farbe je Bild (nur rectangle).
"""

from __future__ import annotations

import base64
import binascii
import io
import logging
from pathlib import Path
from typing import Any

from PIL import Image, ImageColor

from .const import BILDER, MAX_BILDER
from .schrift.bdf import FontManager

_LOGGER = logging.getLogger(__name__)
BEWEGUNG = {"dx", "dy", "an", "fall", "zieh", "farben"}
MODI = {
    "nearest": Image.Resampling.NEAREST, "pixel_art": Image.Resampling.NEAREST, "bilinear": Image.Resampling.BILINEAR,
    "hamming": Image.Resampling.HAMMING, "bicubic": Image.Resampling.BICUBIC, "lanczos": Image.Resampling.LANCZOS,
    "antialias": Image.Resampling.LANCZOS,
}
_schriften: FontManager | None = None


def schriften() -> FontManager:
    """Schriften einmal laden."""
    global _schriften  # noqa: PLW0603
    if _schriften is None:
        _schriften = FontManager([str(Path(__file__).parent / "schrift")])
    return _schriften


class _Flaeche:
    """64 x 64 Pixel, auf die auch die Schriften zeichnen."""

    def __init__(self) -> None:
        self.bild = Image.new("RGB", (64, 64))
        self._pixel = self.bild.load()

    def draw_pixel(self, xy: tuple[int, int], rgb: tuple[int, int, int]) -> None:
        x, y = int(xy[0]), int(xy[1])
        if 0 <= x < 64 and 0 <= y < 64:
            self._pixel[x, y] = tuple(rgb[:3])


def _farbe(wert: Any) -> tuple[int, int, int]:
    if isinstance(wert, str):
        return ImageColor.getrgb(wert)[:3]
    if wert is None:
        return (255, 255, 255)
    return tuple(max(0, min(255, int(float(v)))) for v in list(wert)[:3])


def _zahl(wert: Any) -> int:
    return int(float(wert))


def ist_bewegt(komponenten: list[dict[str, Any]]) -> bool:
    """Hat die Seite Bewegung?"""
    return any(BEWEGUNG & c.keys() for c in komponenten)


def anzahl_bilder(komponenten: list[dict[str, Any]]) -> int:
    """So viele Bilder braucht die Animation, bestimmt durch die längste Liste."""
    laengste = max((len(c[k]) for c in komponenten for k in ("dx", "dy", "an", "farben") if k in c), default=0)
    return min(MAX_BILDER, max(BILDER, laengste))


def _laden(c: dict[str, Any], geholt: dict[str, bytes]) -> Image.Image | None:
    if c.get("image_data"):
        quelle: Any = io.BytesIO(base64.b64decode(c["image_data"]))
    elif c.get("image_path"):
        quelle = c["image_path"]
    elif c.get("image_url") in geholt:
        quelle = io.BytesIO(geholt[c["image_url"]])
    else:
        return None
    with Image.open(quelle) as roh:
        bild = roh.convert("RGBA")
    modus = MODI.get(str(c.get("resample_mode", "box")).lower(), Image.Resampling.BOX)
    b, h = c.get("width"), c.get("height")
    if b and h:
        bild = bild.resize((_zahl(b), _zahl(h)), modus)
    elif b or h:
        bild.thumbnail((_zahl(b or 100), _zahl(h or 100)), modus)
    if bild.width > 64 or bild.height > 64:
        bild.thumbnail((64, 64), modus)
    return bild


def _ein_bild(komponenten: list[dict[str, Any]], f: int, bilder: dict[int, Image.Image | None]) -> Image.Image:
    flaeche = _Flaeche()
    for i, c in enumerate(komponenten):
        if "an" in c and not c["an"][f % len(c["an"])]:
            continue
        x, y = _zahl(c["position"][0]), _zahl(c["position"][1])
        if "dx" in c:
            x += c["dx"][f % len(c["dx"])]
        if "dy" in c:
            y += c["dy"][f % len(c["dy"])]
        if "fall" in c:
            y = (y + c["fall"][0] * f) % c["fall"][1]
        art = c["type"]
        if art == "rectangle":
            b, h = _zahl(c["size"][0]), _zahl(c["size"][1])
            if "zieh" in c:
                x = (x + b + c["zieh"][0] * f) % c["zieh"][1] - b
            farbe = _farbe(c["farben"][f % len(c["farben"])] if "farben" in c else c.get("color"))
            if b < 1 or h < 1:
                continue
            if str(c.get("filled", True)).lower() not in ("false", "0", "no", "off"):
                flaeche.bild.paste(farbe, (x, y, x + b, y + h))
            else:
                for r in ((x, y, x + b, y + 1), (x, y + h - 1, x + b, y + h), (x, y, x + 1, y + h), (x + b - 1, y, x + b, y + h)):
                    flaeche.bild.paste(farbe, r)
        elif art == "text":
            schrift = schriften().get_font(c.get("font", ""))
            schrift.draw_text(flaeche, str(c["content"]), (x, y), _farbe(c.get("color")), str(c.get("align", "")).lower())
        elif art == "image" and (bild := bilder.get(i)) is not None:
            maske = bild.getchannel("A").point(lambda v: 255 if v else 0)
            flaeche.bild.paste(bild.convert("RGB"), (x, y), maske)
    return flaeche.bild


def zeichnen(komponenten: list[dict[str, Any]], anzahl: int, geholt: dict[str, bytes]) -> list[Image.Image]:
    """Alle Bilder einer Seite. Eine kaputte Bilddatei lässt nur dieses eine Bild weg."""
    bilder: dict[int, Image.Image | None] = {}
    for i, c in enumerate(komponenten):
        if c.get("type") != "image":
            continue
        try:
            bilder[i] = _laden(c, geholt)
        except (OSError, ValueError, binascii.Error, Image.DecompressionBombError) as err:
            _LOGGER.debug("Bild übersprungen: %s", err)
            bilder[i] = None
    return [_ein_bild(komponenten, f, bilder) for f in range(anzahl)]


def als_gif(bilder: list[Image.Image], ms: int) -> bytes:
    """GIF, in dem jedes Bild vollständig steht. Nur geänderte Teile bringen das Pixoo zum Flackern."""
    streifen = Image.new("RGB", (64, 64 * len(bilder)))
    for i, b in enumerate(bilder):
        streifen.paste(b, (0, 64 * i))
    if farben := streifen.getcolors(256):
        tabelle = Image.new("P", (1, 1))
        flach = [v for _, c in farben for v in c]
        tabelle.putpalette(flach + flach[:3] * (256 - len(farben)))
    else:
        tabelle = streifen.quantize(256, dither=Image.Dither.NONE)
    aus = io.BytesIO()
    for i, b in enumerate(bilder):
        einzeln = io.BytesIO()
        b.quantize(palette=tabelle, dither=Image.Dither.NONE).save(einzeln, "GIF", optimize=False, interlace=0)
        e = einzeln.getvalue()
        kopf = 13 + 3 * (2 << (e[10] & 7))
        if i == 0:
            aus.write(b"GIF89a" + e[6:kopf] + b"!\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00")
        aus.write(b"!\xf9\x04\x04" + (ms // 10).to_bytes(2, "little") + b"\x00\x00" + e[e.index(b",\x00\x00\x00\x00", kopf):-1])
    aus.write(b";")
    return aus.getvalue()
