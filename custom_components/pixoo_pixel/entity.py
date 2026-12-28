"""Gemeinsames aller Entitäten."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .regie import PixooEntry


class PixooEntity(Entity):
    """Hört auf die Regie."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: PixooEntry, schluessel: str) -> None:
        self.regie = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{schluessel}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name=entry.title, manufacturer="Divoom", model="Pixoo 64"
        )

    async def async_added_to_hass(self) -> None:
        """Änderungen mitbekommen."""
        await super().async_added_to_hass()
        self.async_on_remove(self.regie.zuhoeren(self.async_write_ha_state))
