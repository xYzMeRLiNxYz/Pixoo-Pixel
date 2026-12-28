"""Einrichtung und Einstellungen."""

from __future__ import annotations

import ipaddress
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers import selector as sel
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN, OPT_DAUERN, OPT_REIHENFOLGE, seitenname
from .geraet import Pixoo, PixooFehler
from .regie import PixooEntry


class PixooFlow(ConfigFlow, domain=DOMAIN):
    """Fragt nur nach der Adresse."""

    async def _pruefen(self, host: str) -> dict[str, str]:
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return {CONF_HOST: "keine_ip"}
        try:
            await Pixoo(async_get_clientsession(self.hass), host).zustand()
        except PixooFehler:
            return {"base": "cannot_connect"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Neu einrichten."""
        fehler: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if not (fehler := await self._pruefen(host)):
                return self.async_create_entry(title="Pixoo Pixel", data={CONF_HOST: host})
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(ADRESSE, user_input), errors=fehler)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Adresse ändern."""
        entry, fehler = self._get_reconfigure_entry(), {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if not (fehler := await self._pruefen(host)):
                self.hass.config_entries.async_update_entry(entry, data={CONF_HOST: host})
                return self.async_abort(reason="reconfigure_successful")
        return self.async_show_form(
            step_id="reconfigure", data_schema=self.add_suggested_values_to_schema(ADRESSE, user_input or entry.data), errors=fehler
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: PixooEntry) -> OptionsFlow:
        """Einstellungen."""
        return PixooOptionen()


ADRESSE = vol.Schema({vol.Required(CONF_HOST): str})


class PixooOptionen(OptionsFlow):
    """Reihenfolge und Dauer der Seiten."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Was soll geändert werden?"""
        if getattr(self.config_entry, "runtime_data", None) is None:
            return self.async_abort(reason="nicht_geladen")
        return self.async_show_menu(step_id="init", menu_options=["verschieben", "dauer", "zuruecksetzen"])

    def _seite(self) -> sel.SelectSelector:
        r = self.config_entry.runtime_data
        liste = [sel.SelectOptionDict(value=s, label=f"{i}. {seitenname(s)} ({r.dauer(s)} s)") for i, s in enumerate(r.reihenfolge, 1)]
        return sel.SelectSelector(sel.SelectSelectorConfig(options=liste, mode=sel.SelectSelectorMode.DROPDOWN))

    @staticmethod
    def _zahl(von: int, bis: int, einheit: str | None = None) -> Any:
        k = sel.NumberSelectorConfig(min=von, max=bis, step=1, mode=sel.NumberSelectorMode.BOX)
        if einheit:
            k["unit_of_measurement"] = einheit
        return vol.All(sel.NumberSelector(k), vol.Coerce(int))

    async def async_step_verschieben(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Eine Seite an eine andere Stelle setzen."""
        folge = list(self.config_entry.runtime_data.reihenfolge)
        if user_input is not None:
            folge.remove(user_input["seite"])
            folge.insert(user_input["platz"] - 1, user_input["seite"])
            return self.async_create_entry(data={**self.config_entry.options, OPT_REIHENFOLGE: folge})
        schema = vol.Schema({vol.Required("seite"): self._seite(), vol.Required("platz", default=1): self._zahl(1, len(folge))})
        return self.async_show_form(step_id="verschieben", data_schema=schema)

    async def async_step_dauer(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Wie lange eine Seite steht."""
        if user_input is not None:
            dauern = {**self.config_entry.options.get(OPT_DAUERN, {}), user_input["seite"]: user_input["sekunden"]}
            return self.async_create_entry(data={**self.config_entry.options, OPT_DAUERN: dauern})
        schema = vol.Schema({vol.Required("seite"): self._seite(), vol.Required("sekunden", default=60): self._zahl(1, 3600, "s")})
        return self.async_show_form(step_id="dauer", data_schema=schema)

    async def async_step_zuruecksetzen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Alles wie am Anfang."""
        if user_input is not None:
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="zuruecksetzen", data_schema=vol.Schema({}))
