"""Switches of the Adlar heat pump."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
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
    """Set up switches from the device profile."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            *(
                AdlarDpsSwitch(coordinator, defn)
                for defn in dps_definitions(coordinator, Platform.SWITCH)
            ),
            *extra_entities(entry, Platform.SWITCH, async_add_entities),
        ]
    )


class AdlarDpsSwitch(AdlarDpsEntity, SwitchEntity):
    """Switch writing a boolean DPS."""

    @property
    def is_on(self) -> bool | None:
        """Return the decoded state."""
        value = self.dps_value
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on."""
        await self.async_write(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self.async_write(False)
