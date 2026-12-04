"""Base entities for the Adlar Heat Pump integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.const import EntityCategory, Platform
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import AdlarCoordinator
from .profiles import DpsDef, ModeComponents, ModeModel
from .profiles.base import parse_bool

if TYPE_CHECKING:
    from . import AdlarConfigEntry


class AdlarEntity(CoordinatorEntity[AdlarCoordinator]):
    """Base entity: one device per config entry, unique_id = <device id>_<key>."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: AdlarCoordinator, key: str) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_{key}"
        self._attr_device_info = coordinator.device_info


class AdlarDpsEntity(AdlarEntity):
    """Entity exposing one profile DPS definition."""

    def __init__(self, coordinator: AdlarCoordinator, defn: DpsDef) -> None:
        """Initialise from a DPS definition."""
        super().__init__(coordinator, defn.key)
        self.defn = defn
        self._attr_translation_key = defn.tkey
        self._attr_entity_registry_enabled_default = defn.enabled_default
        if defn.entity_category is not None:
            self._attr_entity_category = EntityCategory(defn.entity_category)

    @property
    def raw(self) -> Any:
        """Latest raw DPS value."""
        return self.coordinator.get_raw(self.defn.dp)

    @property
    def dps_value(self) -> Any:
        """Latest decoded value."""
        return self.coordinator.get_value(self.defn.key)

    @property
    def available(self) -> bool:
        """Unavailable while disconnected or when the device reports "not connected"."""
        if not super().available:
            return False
        raw = self.raw
        return not (self.defn.unavailable_values and raw in self.defn.unavailable_values)

    async def async_write(self, value: Any) -> None:
        """Write a value to this DPS (validated; optimistic until confirmed)."""
        await self.coordinator.async_write_values({self.defn.key: value})


def dps_definitions(coordinator: AdlarCoordinator, platform: str) -> list[DpsDef]:
    """Definitions of a platform that apply to this device (DHW-only ones need DHW)."""
    return [
        defn
        for defn in coordinator.profile.for_platform(platform)  # type: ignore[arg-type]
        if coordinator.has_dp(defn.dp) and (coordinator.dhw_enabled or not defn.dhw_only)
    ]


def select_options(coordinator: AdlarCoordinator, defn: DpsDef) -> list[str]:
    """Options of an enum select; without DHW the combined mode drops its hot water modes."""
    keys = [opt.key for opt in defn.options or ()]
    climate = coordinator.profile.climate
    if coordinator.dhw_enabled or climate is None or climate.mode.key != defn.key:
        return keys
    components = climate.mode.components
    return [key for key in keys if not ((comp := components.get(key)) and comp.dhw)]


def extra_entities(
    entry: AdlarConfigEntry,
    platform: Platform,
    async_add_entities: AddConfigEntryEntitiesCallback | None = None,
) -> list[Entity]:
    """Entities contributed by registered providers (e.g. smart features).

    ``async_add_entities`` is remembered for entities added later (heating hub rooms).
    """
    if async_add_entities is not None:
        entry.runtime_data.entity_adders[platform] = async_add_entities
    entities: list[Entity] = []
    for provider in entry.runtime_data.entity_providers.get(platform, []):
        entities.extend(provider(entry))
    return entities


# ------------------------------------------------------- combined mode (Aurora DP2)


def mode_state(
    coordinator: AdlarCoordinator, model: ModeModel, power_dp: int
) -> tuple[bool, ModeComponents | None]:
    """Return (power on, components of the current mode)."""
    power = bool(parse_bool(coordinator.get_raw(power_dp)))
    mode = coordinator.get_value(model.key)
    return power, model.components.get(mode) if mode is not None else None


async def async_write_mode(
    coordinator: AdlarCoordinator,
    model: ModeModel,
    power_dp: int,
    space: str | None,
    dhw: bool,
) -> None:
    """Write the combined mode for (space, dhw); everything off switches power off.

    Space heating/cooling (climate) and domestic hot water (water_heater) are
    independent views on one mode enum: changing one keeps the other part.
    """
    power, _ = mode_state(coordinator, model, power_dp)
    new_mode = model.compose(space, dhw)
    power_key = coordinator.profile.writable_for_dp(power_dp).key
    if new_mode is None:
        if power:
            await coordinator.async_write_values({power_key: False})
        return
    values: dict[str, Any] = {}
    if coordinator.get_value(model.key) != new_mode:
        values[model.key] = new_mode
    if not power:
        values[power_key] = True
    if values:
        await coordinator.async_write_values(values)
