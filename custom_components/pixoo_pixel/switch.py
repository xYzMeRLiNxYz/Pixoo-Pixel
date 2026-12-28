"""Schalter für den Rundlauf und für jede Seite."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import seitenname
from .entity import PixooEntity
from .regie import PixooEntry


async def async_setup_entry(hass: HomeAssistant, entry: PixooEntry, add: AddConfigEntryEntitiesCallback) -> None:
    """Schalter anlegen, der Rundlauf kommt zuletzt, wenn die Seiten schon stehen."""
    add([*(Seitenschalter(entry, s) for s in entry.runtime_data.seiten), Rundlauf(entry, "rundlauf")])


class Rundlauf(PixooEntity, SwitchEntity, RestoreEntity):
    """Seiten im Wechsel zeigen. Beim ersten Mal aus, damit nichts dazwischenfunkt."""

    _attr_translation_key = "rundlauf"

    async def async_added_to_hass(self) -> None:
        """Letzten Stand holen."""
        await super().async_added_to_hass()
        if (alt := await self.async_get_last_state()) and alt.state == STATE_ON:
            self.regie.rundlauf_setzen(True)

    @property
    def is_on(self) -> bool:
        """Läuft er?"""
        return self.regie.rundlauf

    async def async_turn_on(self, **kwargs: Any) -> None:
        """An."""
        self.regie.rundlauf_setzen(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Aus."""
        self.regie.rundlauf_setzen(False)


class Seitenschalter(PixooEntity, SwitchEntity, RestoreEntity):
    """Darf diese Seite im Rundlauf vorkommen?"""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "seite"

    def __init__(self, entry: PixooEntry, seite: str) -> None:
        super().__init__(entry, f"seite_{seite}")
        self.seite = seite
        self._attr_translation_placeholders = {"seite": seitenname(seite)}

    async def async_added_to_hass(self) -> None:
        """Letzten Stand holen."""
        await super().async_added_to_hass()
        if (alt := await self.async_get_last_state()) and alt.state == STATE_OFF:
            self.regie.seite_schalten(self.seite, False)
            self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        """Darf sie?"""
        return self.seite not in self.regie.abgeschaltet

    async def async_turn_on(self, **kwargs: Any) -> None:
        """An."""
        self.regie.seite_schalten(self.seite, True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Aus."""
        self.regie.seite_schalten(self.seite, False)
        self.async_write_ha_state()
