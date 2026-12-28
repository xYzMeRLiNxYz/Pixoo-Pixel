"""Diagnose zum Herunterladen. Ohne IP-Adresse und ohne den Inhalt der Seiten."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .regie import PixooEntry

NICHT_GELADEN = {"hinweis": "Die Integration ist gerade nicht geladen."}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: PixooEntry) -> dict[str, Any]:
    """Alles, was man zur Fehlersuche braucht."""
    raus: dict[str, Any] = {"zeit": dt_util.now().isoformat(), "optionen": dict(entry.options)}
    if (r := getattr(entry, "runtime_data", None)) is None:
        return raus | NICHT_GELADEN
    return raus | r.diagnose()
