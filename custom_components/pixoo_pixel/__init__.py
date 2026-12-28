"""Pixoo Pixel: eigene Seiten mit Animation auf einem Divoom Pixoo 64."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError, ServiceValidationError, TemplateError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.template import Template
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATTFORMEN, VORLAGE
from .geraet import Pixoo, PixooFehler
from .regie import Einblendung, PixooEntry, Regie, pruefen

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
ZEIT = {
    vol.Optional("dauer", default=20): vol.All(vol.Coerce(float), vol.Range(0.2, 3600)),
    vol.Optional("vorrang", default=50): vol.All(vol.Coerce(int), vol.Range(0, 100)),
}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Aktionen anmelden."""

    def regie() -> Regie:
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            return entry.runtime_data
        raise ServiceValidationError("Pixoo Pixel ist nicht eingerichtet oder nicht geladen")

    async def seite_zeigen(call: ServiceCall) -> ServiceResponse:
        r, seite = regie(), call.data["seite"]
        if not r.komponenten(seite):
            raise ServiceValidationError(f"Die Seite „{seite}“ gibt es nicht oder sie hat einen Fehler, siehe Protokoll")
        return {"gezeigt": await r.einblenden(Einblendung(call.data["dauer"], call.data["vorrang"], seite=seite))}

    async def bild_zeigen(call: ServiceCall) -> ServiceResponse:
        try:
            pruefen(call.data["komponenten"])
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        e = Einblendung(call.data["dauer"], call.data["vorrang"], komponenten=call.data["komponenten"])
        return {"gezeigt": await regie().einblenden(e)}

    async def summer(call: ServiceCall) -> None:
        try:
            await regie().summer(call.data["an"], call.data["aus"], call.data["gesamt"])
        except PixooFehler as err:
            raise HomeAssistantError(f"Pixoo: {err}") from err

    async def naechste_seite(call: ServiceCall) -> None:
        regie().weiter()

    antwort = {"supports_response": SupportsResponse.OPTIONAL}
    ms = vol.All(vol.Coerce(int), vol.Range(0, 60000))
    hass.services.async_register(
        DOMAIN, "seite_zeigen", seite_zeigen, vol.Schema({vol.Required("seite"): cv.slug, **ZEIT}), **antwort
    )
    hass.services.async_register(
        DOMAIN, "bild_zeigen", bild_zeigen, vol.Schema({vol.Required("komponenten"): [dict], **ZEIT}), **antwort
    )
    hass.services.async_register(DOMAIN, "summer", summer, vol.Schema({
        vol.Optional("an", default=500): ms, vol.Optional("aus", default=500): ms, vol.Optional("gesamt", default=3000): ms,
    }))
    hass.services.async_register(DOMAIN, "naechste_seite", naechste_seite, vol.Schema({}))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PixooEntry) -> bool:
    """Ein Pixoo einrichten."""
    pixoo = Pixoo(async_get_clientsession(hass), entry.data[CONF_HOST])
    try:
        an, hell = await pixoo.zustand()
    except PixooFehler as err:
        raise ConfigEntryNotReady(f"Pixoo {err}") from err
    try:
        seiten: Any = Template(f"{{% from '{VORLAGE}' import SEITEN %}}{{{{ SEITEN }}}}", hass).async_render()
    except TemplateError as err:
        raise ConfigEntryNotReady(f"custom_templates/{VORLAGE} fehlt oder hat einen Fehler: {err}") from err
    if not isinstance(seiten, list) or not seiten:
        raise ConfigEntryNotReady(f"In custom_templates/{VORLAGE} fehlt die Liste SEITEN")

    regie = entry.runtime_data = Regie(hass, entry, pixoo, [str(s) for s in seiten])
    regie.schirm_an, regie.helligkeit = regie.soll_an, regie.soll_helligkeit = an, hell
    entry.async_on_unload(regie.beenden)
    entry.async_on_unload(entry.add_update_listener(_optionen_geaendert))
    await hass.config_entries.async_forward_entry_setups(entry, PLATTFORMEN)
    regie.starten()
    return True


async def _optionen_geaendert(hass: HomeAssistant, entry: PixooEntry) -> None:
    if entry.data[CONF_HOST] != entry.runtime_data.pixoo.host:
        hass.config_entries.async_schedule_reload(entry.entry_id)
    else:
        entry.runtime_data.weiter()


async def async_unload_entry(hass: HomeAssistant, entry: PixooEntry) -> bool:
    """Wieder abmelden."""
    return await hass.config_entries.async_unload_platforms(entry, PLATTFORMEN)
