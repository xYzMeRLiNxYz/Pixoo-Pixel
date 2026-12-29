"""Spricht mit dem Pixoo im Heimnetz."""

from __future__ import annotations

import asyncio
import base64
import json
import socket
from typing import Any

import aiohttp


class PixooFehler(Exception):
    """Das Pixoo ist nicht erreichbar oder lehnt einen Befehl ab."""


class Pixoo:
    """Ein Pixoo 64. Befehle laufen streng nacheinander, mehrere gleichzeitig verträgt es nicht."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        self.host = host
        self._session = session
        self._sperre = asyncio.Lock()
        self._url: str | None = None
        self._bildnummer = 0
        self.verpasst = 0  # Antworten, die hintereinander ausgeblieben sind

    async def befehl(self, name: str, **werte: Any) -> dict[str, Any]:
        """Einen Befehl schicken. Neuere Firmware hört auf Port 9000."""
        urls = [self._url] if self._url else [f"http://{self.host}/post", f"http://{self.host}:9000/divoom_api"]
        fehler: Exception | None = None
        async with self._sperre:
            for url in urls:
                try:
                    async with self._session.post(
                        url, json={"Command": name, **werte}, timeout=aiohttp.ClientTimeout(total=8)
                    ) as antwort:
                        antwort.raise_for_status()
                        daten = json.loads(await antwort.text() or "{}")
                except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                    fehler = err
                    continue
                except RuntimeError as err:  # beim Herunterfahren ist die Verbindung schon zu
                    if not self._session.closed:
                        raise
                    raise PixooFehler("Home Assistant fährt herunter") from err
                self.verpasst = 0
                if not isinstance(daten, dict) or daten.get("error_code", 0) != 0:
                    raise PixooFehler(f"{name} abgelehnt: {str(daten)[:100]}")
                self._url = url
                return daten
        self._url = None
        self.verpasst += 1
        raise PixooFehler(f"nicht erreichbar ({type(fehler).__name__})")

    async def standbild(self, pixel: bytes) -> None:
        """64 x 64 RGB-Pixel anzeigen."""
        if self._bildnummer in (0, 31):
            await self.befehl("Draw/ResetHttpGifId")
            self._bildnummer = 0
        self._bildnummer += 1
        await self.befehl(
            "Draw/SendHttpGif", PicNum=1, PicWidth=64, PicOffset=0, PicID=self._bildnummer, PicSpeed=1000,
            PicData=base64.b64encode(pixel).decode(),
        )

    async def gif(self, url: str) -> None:
        """Das Pixoo holt sich ein GIF selbst ab und spielt es in Schleife."""
        self._bildnummer = 0
        await self.befehl("Device/PlayTFGif", FileType=2, FileName=url)

    async def zustand(self) -> tuple[bool, int]:
        """Bildschirm an und Helligkeit in Prozent."""
        daten = await self.befehl("Channel/GetAllConf")
        try:
            return int(daten["LightSwitch"]) == 1, int(daten["Brightness"])
        except (KeyError, TypeError, ValueError) as err:
            raise PixooFehler("unerwartete Antwort") from err

    async def bildschirm(self, an: bool) -> None:
        """Bildschirm an oder aus."""
        await self.befehl("Channel/OnOffScreen", OnOff=int(an))

    async def helligkeit(self, prozent: int) -> None:
        """Helligkeit 0 bis 100."""
        await self.befehl("Channel/SetBrightness", Brightness=max(0, min(100, prozent)))

    async def summer(self, an_ms: int, aus_ms: int, gesamt_ms: int) -> None:
        """Piepsen."""
        await self.befehl("Device/PlayBuzzer", ActiveTimeInCycle=an_ms, OffTimeInCycle=aus_ms, PlayTotalTime=gesamt_ms)

    async def neustart(self) -> None:
        """Gerät neu starten."""
        await self.befehl("Device/SysReboot")

    def eigene_adresse(self) -> str:
        """Unter welcher Adresse das Pixoo dieses Home Assistant erreicht."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((self.host, 80))
            return s.getsockname()[0]
