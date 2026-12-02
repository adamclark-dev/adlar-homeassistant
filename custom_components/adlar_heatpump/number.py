"""Number entities of the Adlar heat pump (setpoints, differentials)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AdlarCoordinator
from .entity import AdlarDpsEntity, dps_definitions, extra_entities
from .profiles import DpsDef

if TYPE_CHECKING:
    from . import AdlarConfigEntry

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdlarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up numbers from the device profile."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            *(
                AdlarDpsNumber(coordinator, defn)
                for defn in dps_definitions(coordinator, Platform.NUMBER)
            ),
            *extra_entities(entry, Platform.NUMBER),
        ]
    )


class AdlarDpsNumber(AdlarDpsEntity, NumberEntity):
    """Number writing a numeric DPS (ints where the device requires them)."""

    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: AdlarCoordinator, defn: DpsDef) -> None:
        """Initialise from a DPS definition."""
        super().__init__(coordinator, defn)
        self._attr_native_unit_of_measurement = defn.unit
        if defn.device_class is not None:
            self._attr_device_class = NumberDeviceClass(defn.device_class)
        if defn.min_value is not None:
            self._attr_native_min_value = defn.min_value
        if defn.max_value is not None:
            self._attr_native_max_value = defn.max_value
        if defn.step is not None:
            self._attr_native_step = defn.step

    @property
    def native_value(self) -> float | None:
        """Return the decoded value."""
        value = self.dps_value
        return float(value) if isinstance(value, (int, float)) else None

    async def async_set_native_value(self, value: float) -> None:
        """Write the value (validated and rounded by the coordinator)."""
        await self.async_write(value)
