"""Zeigt, welche Seite gerade läuft."""

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import seitenname
from .entity import PixooEntity
from .regie import PixooEntry


async def async_setup_entry(hass: HomeAssistant, entry: PixooEntry, add: AddConfigEntryEntitiesCallback) -> None:
    """Sensor anlegen."""
    add([PixooSeite(entry, "seite")])


class PixooSeite(PixooEntity, SensorEntity):
    """Aktuelle Seite."""

    _attr_translation_key = "seite"

    @property
    def available(self) -> bool:
        """Erreichbar?"""
        return self.regie.erreichbar

    @property
    def native_value(self) -> str:
        """Name der Seite."""
        if not self.regie.schirm_an:
            return "Aus"
        if self.regie.seite:
            return seitenname(self.regie.seite)
        return "Eigenes Bild" if self.regie.quelle else "Keine"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Einzelheiten."""
        r = self.regie
        return {"seite": r.seite, "quelle": r.quelle, "animiert": r.animiert, "abholzeit": r.abholzeit, "reihenfolge": r.reihenfolge}
