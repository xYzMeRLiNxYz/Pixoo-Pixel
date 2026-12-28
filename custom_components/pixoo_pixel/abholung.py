"""Kleine Ausgabestelle, an der das Pixoo seine GIFs abholt."""

from __future__ import annotations

import asyncio
import secrets
from time import monotonic

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .const import ABHOLZEIT, DOMAIN

URL = "/api/pixoo_pixel/gif/{name}.gif"


class Abholstelle(HomeAssistantView):
    """Gibt GIFs nur unter zufälligem Namen, nur kurz und nur an das Pixoo heraus."""

    url = URL
    name = "api:pixoo_pixel:gif"
    requires_auth = False

    def __init__(self) -> None:
        self._gifs: dict[str, tuple[str, bytes, asyncio.Event, float]] = {}

    def hinlegen(self, host: str, daten: bytes) -> tuple[str, asyncio.Event]:
        """GIF bereitlegen, gibt Pfad und Abhol-Signal zurück."""
        jetzt = monotonic()
        self._gifs = {n: e for n, e in self._gifs.items() if e[3] > jetzt}
        name, geholt = secrets.token_hex(16), asyncio.Event()
        # etwas länger als die Wartezeit, falls das Pixoo zweimal fragt
        self._gifs[name] = (host, daten, geholt, jetzt + ABHOLZEIT + 2)
        return URL.format(name=name), geholt

    async def get(self, request: web.Request, name: str) -> web.Response:
        """Abholen."""
        eintrag = self._gifs.get(name)
        if eintrag is None or request.remote != eintrag[0] or eintrag[3] < monotonic():
            return web.Response(status=404)
        if request.method == "GET":
            eintrag[2].set()
        return web.Response(body=eintrag[1], content_type="image/gif")


def abholstelle(hass: HomeAssistant) -> Abholstelle:
    """Die eine Abholstelle, wird beim ersten Mal angemeldet."""
    if (stelle := hass.data.get(DOMAIN)) is None:
        stelle = hass.data[DOMAIN] = Abholstelle()
        hass.http.register_view(stelle)
    return stelle
