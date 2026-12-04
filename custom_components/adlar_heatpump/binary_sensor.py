"""Binary sensors of the Adlar heat pump."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AdlarCoordinator
from .entity import AdlarDpsEntity, dps_definitions, extra_entities
from .profiles import DpsDef

if TYPE_CHECKING:
    from . import AdlarConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdlarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors from the device profile."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            *(
                AdlarDpsBinarySensor(coordinator, defn)
                for defn in dps_definitions(coordinator, Platform.BINARY_SENSOR)
            ),
            *extra_entities(entry, Platform.BINARY_SENSOR, async_add_entities),
        ]
    )


class AdlarDpsBinarySensor(AdlarDpsEntity, BinarySensorEntity):
    """Binary sensor showing one (derived) DPS."""

    def __init__(self, coordinator: AdlarCoordinator, defn: DpsDef) -> None:
        """Initialise from a DPS definition."""
        super().__init__(coordinator, defn)
        if defn.device_class is not None:
            self._attr_device_class = BinarySensorDeviceClass(defn.device_class)

    @property
    def is_on(self) -> bool | None:
        """Return the decoded state."""
        value = self.dps_value
        return None if value is None else bool(value)
