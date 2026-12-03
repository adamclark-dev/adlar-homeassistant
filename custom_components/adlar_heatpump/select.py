"""Selects of the Adlar heat pump (modes, curves, power module)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AdlarCoordinator
from .entity import AdlarDpsEntity, dps_definitions, extra_entities, select_options
from .profiles import DpsDef

if TYPE_CHECKING:
    from . import AdlarConfigEntry

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdlarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up selects from the device profile."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            *(
                AdlarDpsSelect(coordinator, defn)
                for defn in dps_definitions(coordinator, Platform.SELECT)
            ),
            *extra_entities(entry, Platform.SELECT),
        ]
    )


class AdlarDpsSelect(AdlarDpsEntity, SelectEntity):
    """Select writing an enum DPS."""

    def __init__(self, coordinator: AdlarCoordinator, defn: DpsDef) -> None:
        """Initialise from a DPS definition."""
        super().__init__(coordinator, defn)
        self._attr_options = select_options(coordinator, defn)

    @property
    def current_option(self) -> str | None:
        """Return the current option (None for unknown or hidden device values)."""
        value = self.dps_value
        return value if value in self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        """Write the selected option."""
        await self.async_write(option)
