"""Entscheidet, was gerade auf dem Pixoo läuft: Rundlauf, eilige Seiten und Einblendungen."""

from __future__ import annotations

import ast
import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from pathlib import Path
import tempfile
from time import monotonic
from typing import Any

import aiohttp
import yarl

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import TemplateError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import (
    TrackTemplate,
    TrackTemplateResult,
    async_track_template_result,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.template import Template

from .abholung import abholstelle
from .const import (
    ABFRAGE,
    ABHOLZEIT,
    BILDER,
    DAUERN,
    EILIG,
    FRISCH,
    MILLISEKUNDEN,
    MILLISEKUNDEN_LANG,
    MIN_DAUER_ANIMATION,
    NEUSTART,
    OPT_DAUERN,
    OPT_REIHENFOLGE,
    PIEP_PAUSE,
    STANDARD_DAUER,
    SUCHE,
    VORLAGE,
    WARTEZEIT,
    WIEDERHOLUNG,
)
from .geraet import Pixoo, PixooFehler
from .zeichnen import als_gif, anzahl_bilder, ist_bewegt, zeichnen

_LOGGER = logging.getLogger(__name__)
type PixooEntry = ConfigEntry[Regie]


@dataclass(eq=False)
class Einblendung:
    """Etwas, das den Rundlauf kurz unterbricht."""

    dauer: float
    vorrang: int
    seite: str | None = None
    komponenten: list[dict[str, Any]] | None = None
    angefragt: float = field(default_factory=monotonic)
    ende: float | None = None
    fertig: asyncio.Future[bool] | None = None

    def melden(self, gezeigt: bool) -> None:
        """Dem Aufrufer sagen, ob es geklappt hat."""
        if self.fertig and not self.fertig.done():
            self.fertig.set_result(gezeigt)


class Regie:
    """Steuert ein Pixoo."""

    def __init__(self, hass: HomeAssistant, entry: PixooEntry, pixoo: Pixoo, seiten: list[str]) -> None:
        self.hass, self.entry, self.pixoo, self.seiten = hass, entry, pixoo, seiten
        self.rundlauf = False
        self.abgeschaltet: set[str] = set()
        self.erreichbar = True
        self.schirm_an = True
        self.helligkeit = 100
        self.soll_an = True
        self.soll_helligkeit: int | None = None
        self.abholzeit: float | None = None
        self.seite: str | None = None
        self.quelle: str | None = None
        self.animiert = False
        self._hoerer: list[Callable[[], None]] = []
        self._wecker = asyncio.Event()
        self._einblendung: Einblendung | None = None
        self._schlange: list[Einblendung] = []
        self._letzte: str | None = None
        self._naechste: str | None = None
        self._ende = 0.0
        self._auffrischen = False
        self._zuletzt: Any = None
        self._gewarnt: set[str] = set()
        self.fehler: dict[str, str] = {}
        self._laden = asyncio.Lock()
        self._piept_bis = 0.0
        self._suche = False
        self._such_pause = SUCHE
        self._frisch_bis = 0.0
        self._nachfrage: asyncio.Task[None] | None = None

    # ---- Leben --------------------------------------------------------------------------------

    @callback
    def starten(self) -> None:
        """Beobachter und Hauptschleife anwerfen."""
        ab = self.entry.async_on_unload
        ab(async_track_time_change(self.hass, self._minute, second=0))
        ab(async_track_time_interval(self.hass, self._abfragen, timedelta(seconds=ABFRAGE)))
        if eilig := [s for s in EILIG if s in self.seiten]:
            vorlagen = {self._vorlage("an", s): s for s in eilig}

            @callback
            def geaendert(_event: Any, treffer: list[TrackTemplateResult]) -> None:
                for t in treffer:
                    if not isinstance(t.result, TemplateError):
                        self._eilig(vorlagen[t.template], _wahr(t.result))

            info = async_track_template_result(self.hass, [TrackTemplate(v, None) for v in vorlagen], geaendert)
            ab(info.async_remove)

        @callback
        def los(_hass: HomeAssistant) -> None:
            # Erst wenn Home Assistant ganz oben ist, kann das Pixoo auch GIFs abholen
            self.entry.async_create_background_task(self.hass, self._schleife(), "pixoo_pixel Regie")

        ab(async_at_started(self.hass, los))

    @callback
    def beenden(self) -> None:
        """Wartende Aufrufer nicht hängen lassen."""
        for e in [*self._schlange, *([self._einblendung] if self._einblendung else [])]:
            e.melden(False)

    @callback
    def zuhoeren(self, wer: Callable[[], None]) -> Callable[[], None]:
        """Bei Änderungen Bescheid bekommen."""
        self._hoerer.append(wer)
        return lambda: self._hoerer.remove(wer)

    @callback
    def _melden(self) -> None:
        for h in list(self._hoerer):
            h()

    # ---- Einstellungen ------------------------------------------------------------------------

    @property
    def reihenfolge(self) -> list[str]:
        """Eigene Reihenfolge, neue Seiten hinten dran."""
        eigene = [s for s in self.entry.options.get(OPT_REIHENFOLGE, []) if s in self.seiten]
        return eigene + [s for s in self.seiten if s not in eigene]

    def dauer(self, seite: str) -> int:
        """Wie lange eine Seite steht."""
        return int(self.entry.options.get(OPT_DAUERN, {}).get(seite, DAUERN.get(seite, STANDARD_DAUER)))

    @callback
    def rundlauf_setzen(self, an: bool) -> None:
        """Rundlauf an oder aus."""
        self.rundlauf = an
        if an:
            self._ende = 0
        elif self.quelle == "rundlauf":
            self.seite = self.quelle = None
            self.animiert = False
        self._melden()
        self._wecker.set()

    @callback
    def seite_schalten(self, seite: str, an: bool) -> None:
        """Eine Seite im Rundlauf an oder aus."""
        (self.abgeschaltet.discard if an else self.abgeschaltet.add)(seite)
        if not an and self.quelle == "rundlauf" and self.seite == seite:
            self.weiter()

    @callback
    def weiter(self) -> None:
        """Nächste Seite, eine Einblendung endet sofort."""
        if self._einblendung:
            self._einblendung.melden(False)
            self._einblendung = None
        self._ende = 0
        self._wecker.set()

    # ---- Einblendungen ------------------------------------------------------------------------

    async def einblenden(self, neu: Einblendung) -> bool:
        """Zeigen, sobald nichts Wichtigeres läuft. True, wenn es sofort zu sehen war."""
        if not self.schirm_an or not self.erreichbar:
            return False
        neu.fertig = self.hass.loop.create_future()
        jetzt = self._einblendung
        if jetzt and neu.vorrang < jetzt.vorrang and (jetzt.ende is None or jetzt.ende > monotonic()):
            self._schlange.append(neu)
            self._schlange.sort(key=lambda e: -e.vorrang)
            return False
        if jetzt:
            jetzt.melden(False)
        self._einblendung = neu
        self._wecker.set()
        return await neu.fertig

    # ---- Auslöser -----------------------------------------------------------------------------

    @callback
    def _eilig(self, seite: str, an: bool) -> None:
        if not self.rundlauf or seite in self.abgeschaltet:
            return
        if an:
            self._naechste, self._ende = seite, 0
        elif self.quelle == "rundlauf" and self.seite == seite:
            self._ende = 0
        self._wecker.set()

    @callback
    def _minute(self, _jetzt: datetime) -> None:
        # Seiten, die länger als eine Minute stehen, bekommen zur vollen Minute die neue Uhrzeit
        if self.quelle == "rundlauf" and self.seite and self.dauer(self.seite) > 60 and not self._einblendung:
            self._auffrischen = True
            self._wecker.set()

    async def _abfragen(self, _jetzt: datetime | None = None) -> None:
        if self.hass.is_stopping:
            return
        try:
            an, hell = await self.pixoo.zustand()
        except PixooFehler as err:
            if self._nur_einmal(err):
                self._bald_wieder()
            else:
                self._erreichbar(False, err)
            return
        if not self.erreichbar or monotonic() < self._frisch_bis:
            try:
                an, hell = await self._wiederherstellen(an, hell)
            except PixooFehler:
                return  # doch noch nicht ganz da, gleich noch mal
        else:
            self.soll_an, self.soll_helligkeit = an, hell
        if not self.erreichbar:
            self._frisch_bis = monotonic() + FRISCH
        geweckt = not self.erreichbar or (an and not self.schirm_an)
        geaendert = geweckt or (an, hell) != (self.schirm_an, self.helligkeit)
        self.schirm_an, self.helligkeit = an, hell
        self._erreichbar(True)
        if geweckt:
            self._zuletzt, self._ende = None, 0
            self._wecker.set()
        if geaendert:
            self._melden()

    def _nur_einmal(self, err: Exception) -> bool:
        """Eine einzelne verpasste Antwort kommt im WLAN vor, erst die zweite hintereinander zählt."""
        if not self.erreichbar or self.pixoo.verpasst != 1:
            return False
        _LOGGER.debug("Eine Antwort vom Pixoo fehlt: %s", err)
        return True

    @callback
    def _bald_wieder(self) -> None:
        """Nach einer verpassten Antwort nicht bis zur nächsten Runde warten."""
        if self._nachfrage is None or self._nachfrage.done():
            self._nachfrage = self.entry.async_create_background_task(self.hass, self._nachfragen(), "pixoo_pixel Nachfrage")

    async def _nachfragen(self) -> None:
        await asyncio.sleep(SUCHE)
        if self.erreichbar and self.pixoo.verpasst:
            await self._abfragen()

    async def _wiederherstellen(self, an: bool, hell: int) -> tuple[bool, int]:
        """Nach einem Neustart steht das Pixoo auf 100 % und an, dann gilt wieder der alte Stand."""
        if hell == 100 and self.soll_helligkeit not in (None, 100):
            await self.pixoo.helligkeit(self.soll_helligkeit)
            hell = self.soll_helligkeit
        if an and not self.soll_an:
            await self.pixoo.bildschirm(False)
            an = False
        return an, hell

    async def _suchen(self) -> None:
        """Ist es weg, öfter nachsehen, damit es nach einem Neustart schnell weitergeht."""
        self._suche = True
        try:
            while not self.erreichbar:
                await asyncio.sleep(self._such_pause)
                self._such_pause = SUCHE
                await self._abfragen()
        finally:
            self._suche = False

    async def neustart(self) -> None:
        """Pixoo neu starten."""
        await self.pixoo.neustart()
        self._such_pause = NEUSTART  # es antwortet noch ein paar Sekunden, bevor es ausgeht
        self._erreichbar(False, PixooFehler("startet neu"))

    async def summer(self, an_ms: int, aus_ms: int, gesamt_ms: int) -> None:
        """Piepsen, aber nie während eine Animation geladen wird."""
        async with self._laden:
            await self.pixoo.summer(an_ms, aus_ms, gesamt_ms)
            self._piept_bis = monotonic() + gesamt_ms / 1000 + PIEP_PAUSE

    @callback
    def _erreichbar(self, ja: bool, grund: Exception | None = None) -> None:
        if ja == self.erreichbar:
            return
        self.erreichbar = ja
        if ja:
            _LOGGER.info("Pixoo ist wieder erreichbar")
        else:
            _LOGGER.warning("Pixoo ist gerade weg: %s", grund)
            self._zuletzt = None
            if not self._suche:
                self.entry.async_create_background_task(self.hass, self._suchen(), "pixoo_pixel Suche")
        self._melden()

    async def bildschirm(self, an: bool, prozent: int | None = None) -> None:
        """Vom Licht aus geschaltet. Der Wunsch gilt auch, wenn das Pixoo gerade weg ist."""
        self.soll_an = an
        if prozent is not None:
            self.soll_helligkeit = prozent
        if prozent is not None:
            await self.pixoo.helligkeit(prozent)
            self.helligkeit = prozent
        if an != self.schirm_an or prozent is None:
            await self.pixoo.bildschirm(an)
        if an and not self.schirm_an:
            self._zuletzt, self._ende = None, 0
        self.schirm_an = an
        self._melden()
        self._wecker.set()

    # ---- Hauptschleife ------------------------------------------------------------------------

    async def _schleife(self) -> None:
        while True:
            self._wecker.clear()
            try:
                pause = await self._schritt()
            except PixooFehler as err:
                self._zuletzt = None
                if self._nur_einmal(err):
                    # Gleich noch mal dieselbe Seite, eine Einblendung bleibt dran
                    if not self._einblendung:
                        self._naechste, self._ende = self._naechste or self._letzte, 0
                    await self._pause(SUCHE)
                    continue
                self._erreichbar(False, err)
                if self._einblendung:
                    self._einblendung.melden(False)
                    self._einblendung = None
                pause = WIEDERHOLUNG
            except Exception:  # Eine kaputte Seite darf den Rundlauf nicht anhalten
                _LOGGER.exception("Seite %s ließ sich nicht zeigen", self._letzte)
                if self._einblendung:
                    self._einblendung.melden(False)
                    self._einblendung = None
                pause = 2
                self._ende = 0
            await self._pause(pause)

    async def _pause(self, dauer: float | None) -> None:
        """Warten, bis etwas Neues ansteht, höchstens so lange."""
        try:
            async with asyncio.timeout(dauer):
                await self._wecker.wait()
        except TimeoutError:
            pass

    async def _schritt(self) -> float | None:
        """Tut, was gerade dran ist, und sagt, wie lange danach Ruhe ist."""
        jetzt = monotonic()
        if not self.erreichbar or not self.schirm_an:
            for e in [*self._schlange, *([self._einblendung] if self._einblendung else [])]:
                e.melden(False)
            self._schlange, self._einblendung = [], None
            return None  # _abfragen weckt
        if (e := self._einblendung) is not None:
            if e.ende is None:
                komponenten = e.komponenten if e.seite is None else self.komponenten(e.seite)
                if komponenten:
                    await self._zeigen(komponenten, e.dauer >= MIN_DAUER_ANIMATION)
                    self._stand(e.seite, "einblendung")
                e.ende = monotonic() + (e.dauer if komponenten else 0)
                e.melden(bool(komponenten))
            if self._einblendung is not e:
                return 0
            if (rest := e.ende - monotonic()) > 0:
                return rest
            self._einblendung = None
        while self._schlange:
            e = self._schlange.pop(0)
            if jetzt - e.angefragt < WARTEZEIT:
                self._einblendung = e
                return 0
            e.melden(False)
        if not self.rundlauf:
            if self.quelle == "einblendung":
                self._stand(None, None)
            return None
        if self.quelle == "rundlauf" and jetzt < self._ende:
            if self._auffrischen and self.seite and (neu := self.komponenten(self.seite)):
                await self._zeigen(neu, True)
            self._auffrischen = False
            return max(0, self._ende - monotonic())
        self._auffrischen = False
        if (seite := self._waehlen()) is None:
            self._stand(None, None)
            self._ende = 0
            return WIEDERHOLUNG
        dauer = self.dauer(seite)
        self._ende = jetzt + dauer
        if neu := self.komponenten(seite):
            await self._zeigen(neu, dauer >= MIN_DAUER_ANIMATION)
            self._stand(seite, "rundlauf")
        else:
            self._ende = 0
            return 1
        return max(0, self._ende - monotonic())

    def _waehlen(self) -> str | None:
        """Nächste Seite, die an ist."""
        folge = self.reihenfolge
        if self._naechste in folge:
            erste, self._naechste = self._naechste, None
            if erste not in self.abgeschaltet and self.ist_an(erste):
                self._letzte = erste
                return erste
        start = folge.index(self._letzte) + 1 if self._letzte in folge else 0
        for seite in folge[start:] + folge[:start]:
            if seite not in self.abgeschaltet and self.ist_an(seite):
                self._letzte = seite
                return seite
        return None

    @callback
    def _stand(self, seite: str | None, quelle: str | None) -> None:
        if (seite, quelle) != (self.seite, self.quelle):
            self.seite, self.quelle = seite, quelle
            self._melden()

    # ---- Vorlagen -----------------------------------------------------------------------------

    def _vorlage(self, was: str, seite: str) -> Template:
        return Template(f"{{% from '{VORLAGE}' import {was} %}}{{{{ {was}('{seite}') }}}}", self.hass)

    def _warnen(self, seite: str, text: str) -> None:
        self.fehler[seite] = text[:300]
        if seite not in self._gewarnt:
            self._gewarnt.add(seite)
            _LOGGER.warning("Seite %s: %s", seite, text)

    def ist_an(self, seite: str) -> bool:
        """Ist die Seite laut Vorlage gerade dran?"""
        try:
            return _wahr(self._vorlage("an", seite).async_render())
        except TemplateError as err:
            self._warnen(seite, str(err))
            return False

    def komponenten(self, seite: str) -> list[dict[str, Any]] | None:
        """Inhalt einer Seite, None bei einem Fehler."""
        try:
            liste = ast.literal_eval(self._vorlage("seite", seite).async_render(parse_result=False).strip())
            pruefen(liste)
        except (TemplateError, ValueError, SyntaxError) as err:
            self._warnen(seite, str(err)[:300])
            return None
        self._gewarnt.discard(seite)
        self.fehler.pop(seite, None)
        return liste

    def diagnose(self) -> dict[str, Any]:
        """Stand für die Fehlersuche. Prüft dabei jede Seite einmal."""
        seiten = {}
        for s in self.reihenfolge:
            an, k = self.ist_an(s), self.komponenten(s)
            seiten[s] = {
                "an": an, "abgeschaltet": s in self.abgeschaltet, "dauer": self.dauer(s), "teile": None if k is None else len(k),
                "fehler": self.fehler.get(s),
            }
        e = self._einblendung
        return {
            "erreichbar": self.erreichbar, "verpasste_antworten": self.pixoo.verpasst, "schirm_an": self.schirm_an, "helligkeit": self.helligkeit,
            "abholzeit": self.abholzeit, "rundlauf": self.rundlauf, "seite": self.seite, "quelle": self.quelle, "animiert": self.animiert,
            "einblendung": e and {"seite": e.seite, "dauer": e.dauer, "vorrang": e.vorrang}, "wartend": len(self._schlange), "seiten": seiten,
        }

    # ---- Ausgabe ------------------------------------------------------------------------------

    async def _bilder_holen(self, komponenten: list[dict[str, Any]]) -> dict[str, bytes]:
        geholt: dict[str, bytes] = {}
        for c in komponenten:
            if c.get("type") != "image" or not (url := c.get("image_url")) or url in geholt:
                continue
            try:
                ziel = yarl.URL(url)
                if not ziel.is_absolute():
                    ziel = yarl.URL(get_url(self.hass, allow_external=False)).join(ziel)
                async with async_get_clientsession(self.hass).get(ziel, timeout=aiohttp.ClientTimeout(total=8)) as r:
                    r.raise_for_status()
                    geholt[url] = await r.content.read(5_000_000)
            except (aiohttp.ClientError, TimeoutError, ValueError, NoURLAvailableError) as err:
                _LOGGER.debug("Bild nicht geladen: %s", err)
        return geholt

    def _pfade_pruefen(self, komponenten: list[dict[str, Any]]) -> list[dict[str, Any]]:
        def erlaubt(pfad: str) -> bool:
            echt = Path(pfad).resolve()
            return echt.is_relative_to(Path(tempfile.gettempdir()).resolve()) or self.hass.config.is_allowed_path(str(echt))

        return [c for c in komponenten if "image_path" not in c or erlaubt(str(c["image_path"]))]

    async def _zeigen(self, komponenten: list[dict[str, Any]], bewegen: bool) -> None:
        geholt = await self._bilder_holen(komponenten)
        bewegt = bewegen and ist_bewegt(komponenten)

        anzahl = anzahl_bilder(komponenten) if bewegt else 1
        ms = MILLISEKUNDEN_LANG if anzahl > BILDER else MILLISEKUNDEN

        def malen() -> tuple[bytes, bytes | None]:
            bilder = zeichnen(self._pfade_pruefen(komponenten), anzahl, geholt)
            return bilder[0].tobytes(), als_gif(bilder, ms) if bewegt else None

        standbild, gif = await self.hass.async_add_executor_job(malen)
        if (stand := gif or standbild) == self._zuletzt:
            return  # genau das ist schon zu sehen
        self._zuletzt = None
        if gif is not None and (rest := self._piept_bis - monotonic()) > 0:
            # Erst zu Ende piepen lassen, so lange steht schon mal das Standbild da
            await self.pixoo.standbild(standbild)
            self.animiert = False
            vorher = (self._einblendung, self._naechste, self._ende)
            while monotonic() < self._piept_bis:
                await asyncio.sleep(0.1)
                if (self._einblendung, self._naechste, self._ende) != vorher:
                    return  # inzwischen ist etwas anderes dran
        if gif is None:
            self.animiert = False
        else:
            async with self._laden:
                self.animiert = await self._abspielen(gif)
        if not self.animiert:
            await self.pixoo.standbild(standbild)
        self._zuletzt = stand if gif is None or self.animiert else None

    async def _abspielen(self, gif: bytes) -> bool:
        stelle = abholstelle(self.hass)
        if self.hass.config.api is None or self.hass.config.api.use_ssl:
            self._warnen("Animation", "geht nur, wenn Home Assistant im Heimnetz ohne https läuft")
            return False
        adresse = await self.hass.async_add_executor_job(self.pixoo.eigene_adresse)
        pfad, geholt = stelle.hinlegen(self.pixoo.host, gif)
        beginn = monotonic()
        await self.pixoo.gif(f"http://{adresse}:{self.hass.config.api.port}{pfad}")
        # Kommt inzwischen etwas Neues, wird nicht weiter gewartet
        warten = {self.hass.async_create_task(e.wait(), eager_start=False) for e in (geholt, self._wecker)}
        try:
            await asyncio.wait(warten, timeout=ABHOLZEIT, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for w in warten:
                w.cancel()
        if geholt.is_set():
            self.abholzeit = round(monotonic() - beginn, 2)
            self._gewarnt.discard("Animation")
        elif not self._wecker.is_set():
            self._warnen("Animation", "Das Pixoo hat das GIF nicht abgeholt, zeige das Standbild. Blockt die Firewall?")
            return False
        return True


def _wahr(wert: Any) -> bool:
    return str(wert).strip().lower() in ("true", "1", "yes", "on")


def pruefen(liste: Any) -> None:
    """Grobe Prüfung, damit Tippfehler früh und verständlich auffallen."""
    if not isinstance(liste, list) or not liste:
        raise ValueError("Die Seite ist leer oder keine Liste")
    for i, c in enumerate(liste, 1):
        if not isinstance(c, dict) or c.get("type") not in ("rectangle", "text", "image"):
            raise ValueError(f"Teil {i}: type muss rectangle, text oder image sein")
        noetig = {"rectangle": "size", "text": "content"}.get(c["type"])
        if not isinstance(c.get("position"), (list, tuple)) or len(c["position"]) != 2 or (noetig and noetig not in c):
            raise ValueError(f"Teil {i}: position oder {noetig} fehlt")
