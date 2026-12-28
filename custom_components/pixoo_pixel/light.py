"""Das Display als dimmbares Licht."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from homeassistant.helpers.restore_state import ExtraStoredData, RestoredExtraData, RestoreEntity

from .entity import PixooEntity
from .geraet import PixooFehler
from .regie import PixooEntry


async def async_setup_entry(hass: HomeAssistant, entry: PixooEntry, add: AddConfigEntryEntitiesCallback) -> None:
    """Licht anlegen."""
    add([PixooLicht(entry, "display")])


class PixooLicht(PixooEntity, LightEntity, RestoreEntity):
    """Bildschirm an/aus und Helligkeit."""

    _attr_translation_key = "display"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    async def async_added_to_hass(self) -> None:
        """War das Pixoo mit weg (Stromausfall), gilt die Helligkeit von vorher."""
        await super().async_added_to_hass()
        alt = (daten.as_dict() if (daten := await self.async_get_last_extra_data()) else {}).get("helligkeit")
        if isinstance(alt, int) and alt != 100 and self.regie.helligkeit == 100 and self.regie.schirm_an:
            try:
                await self.regie.bildschirm(True, alt)
            except PixooFehler:
                self.regie.soll_helligkeit = alt

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        """Gewünschte Helligkeit merken, auch wenn das Pixoo beim Beenden weg ist."""
        return RestoredExtraData({"helligkeit": self.regie.soll_helligkeit})

    @property
    def available(self) -> bool:
        """Erreichbar?"""
        return self.regie.erreichbar

    @property
    def is_on(self) -> bool:
        """Bildschirm an?"""
        return self.regie.schirm_an

    @property
    def brightness(self) -> int:
        """0 bis 255."""
        return round(self.regie.helligkeit * 255 / 100)

    async def _schalten(self, an: bool, prozent: int | None = None) -> None:
        try:
            await self.regie.bildschirm(an, prozent)
        except PixooFehler as err:
            raise HomeAssistantError(f"Pixoo: {err}") from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        """An, auf Wunsch mit Helligkeit."""
        hell = kwargs.get(ATTR_BRIGHTNESS)
        await self._schalten(True, None if hell is None else max(1, round(hell * 100 / 255)))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Aus."""
        await self._schalten(False)
