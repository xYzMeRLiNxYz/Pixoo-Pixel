"""Knöpfe: nächste Seite und Neustart."""

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import PixooEntity
from .geraet import PixooFehler
from .regie import PixooEntry


async def async_setup_entry(hass: HomeAssistant, entry: PixooEntry, add: AddConfigEntryEntitiesCallback) -> None:
    """Knöpfe anlegen."""
    add([Weiter(entry, "weiter"), Neustart(entry, "neustart")])


class Weiter(PixooEntity, ButtonEntity):
    """Nächste Seite."""

    _attr_translation_key = "weiter"

    async def async_press(self) -> None:
        """Gedrückt."""
        self.regie.weiter()


class Neustart(PixooEntity, ButtonEntity):
    """Pixoo neu starten."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    async def async_press(self) -> None:
        """Gedrückt."""
        try:
            await self.regie.neustart()
        except PixooFehler as err:
            raise HomeAssistantError(f"Pixoo: {err}") from err
