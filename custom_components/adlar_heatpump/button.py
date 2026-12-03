"""Buttons of the Adlar heat pump (device actions and smart-feature resets)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import AdlarDpsEntity, dps_definitions, extra_entities

if TYPE_CHECKING:
    from . import AdlarConfigEntry

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdlarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up device buttons and the buttons contributed by the smart features."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            *(
                AdlarDpsButton(coordinator, defn)
                for defn in dps_definitions(coordinator, Platform.BUTTON)
            ),
            *extra_entities(entry, Platform.BUTTON),
        ]
    )


class AdlarDpsButton(AdlarDpsEntity, ButtonEntity):
    """Button writing a fixed value to a DPS (e.g. start disinfection)."""

    async def async_press(self) -> None:
        """Write the press value."""
        await self.async_write(self.defn.press_value)
