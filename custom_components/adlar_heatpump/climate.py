"""Climate entity (space heating / cooling) of the Aurora heat pump.

HVAC modes come from the combined DPS 2 mode:

* power (DPS 1) off, or a hot-water-only mode -> ``off``;
* heating / floor heating (with or without hot water) -> ``heat``;
* cold (with or without hot water) -> ``cool``.

Changing the HVAC mode keeps the hot-water part of the mode (the water heater entity
controls that part) and the radiator / floor-heating choice; switching the climate off
while hot water is active selects the hot-water-only mode instead of powering the unit
off. The raw mode select and the power switch remain available for full control.

When the entry's "heats a hot water tank" option is off, mode changes never include hot
water (a hot water mode the device is still in is replaced by the space-only mode).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_WHOLE, Platform, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AdlarCoordinator
from .entity import AdlarEntity, async_write_mode, extra_entities, mode_state
from .profiles import ClimateDef
from .profiles.base import parse_bool, scale_number

if TYPE_CHECKING:
    from . import AdlarConfigEntry

PARALLEL_UPDATES = 1

_SPACE_TO_HVAC = {"heat": HVACMode.HEAT, "floor_heat": HVACMode.HEAT, "cool": HVACMode.COOL}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdlarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the climate entity when the profile has one."""
    coordinator = entry.runtime_data.coordinator
    entities: list[Any] = []
    if (climate := coordinator.profile.climate) is not None:
        entities.append(AdlarClimate(coordinator, climate))
    async_add_entities([*entities, *extra_entities(entry, Platform.CLIMATE, async_add_entities)])


class AdlarClimate(AdlarEntity, ClimateEntity):
    """Main climate entity of a space-heating heat pump."""

    _attr_name = None
    _attr_translation_key = "heat_pump"
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL]  # noqa: RUF012 - HA entity attribute
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_WHOLE

    def __init__(self, coordinator: AdlarCoordinator, climate: ClimateDef) -> None:
        """Initialise from the profile climate definition."""
        super().__init__(coordinator, "climate")
        self._def = climate
        self._attr_min_temp = climate.min_temp
        self._attr_max_temp = climate.max_temp
        self._attr_target_temperature_step = climate.step
        features = (
            ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.TURN_ON
            | ClimateEntityFeature.TURN_OFF
        )
        profile = coordinator.profile
        if climate.preset_key is not None:
            features |= ClimateEntityFeature.PRESET_MODE
            self._attr_preset_modes = profile.get(climate.preset_key).option_keys
        self._attr_supported_features = features
        self._target_key = profile.writable_for_dp(climate.target_dp).key

    def _number(self, dp: int) -> float | None:
        value = scale_number(self.coordinator.get_raw(dp), 0)
        return float(value) if value is not None else None

    @property
    def native_current_temperature(self) -> float | None:
        """Return the water inlet temperature (as make-all/tuya-local does)."""
        return self._number(self._def.current_dp)

    @property
    def native_target_temperature(self) -> float | None:
        """Return the heat pump setpoint."""
        return self._number(self._def.target_dp)

    @property
    def hvac_mode(self) -> HVACMode | None:
        """Return the HVAC mode derived from power and the combined mode."""
        power, comp = mode_state(self.coordinator, self._def.mode, self._def.power_dp)
        if not power:
            return HVACMode.OFF
        if comp is None:
            return None
        return _SPACE_TO_HVAC.get(comp.space or "", HVACMode.OFF)

    @property
    def hvac_action(self) -> HVACAction | None:
        """Return what the heat pump is doing for space conditioning."""
        power, comp = mode_state(self.coordinator, self._def.mode, self._def.power_dp)
        if not power or comp is None or comp.space is None:
            return HVACAction.OFF
        if self._def.compressor_dp is None:
            return None
        if not parse_bool(self.coordinator.get_raw(self._def.compressor_dp)):
            return HVACAction.IDLE
        if self._def.defrost_dp is not None and parse_bool(
            self.coordinator.get_raw(self._def.defrost_dp)
        ):
            return HVACAction.DEFROSTING
        return HVACAction.COOLING if comp.space == "cool" else HVACAction.HEATING

    @property
    def preset_mode(self) -> str | None:
        """Return the work mode (eco / normal / boost)."""
        if self._def.preset_key is None:
            return None
        value = self.coordinator.get_value(self._def.preset_key)
        return value if isinstance(value, str) else None

    def _space_for(self, hvac_mode: HVACMode) -> str | None:
        if hvac_mode == HVACMode.COOL:
            return "cool"
        if hvac_mode == HVACMode.HEAT:
            # keep the radiator / floor heating choice of the current (or last) mode
            mode = self.coordinator.get_value(self._def.mode.key)
            comp = self._def.mode.components.get(mode) if mode else None
            return "floor_heat" if comp is not None and comp.space == "floor_heat" else "heat"
        return None

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set the space conditioning mode, keeping the hot-water part (if DHW is used)."""
        power, comp = mode_state(self.coordinator, self._def.mode, self._def.power_dp)
        dhw = self.coordinator.dhw_enabled and bool(power and comp is not None and comp.dhw)
        await async_write_mode(
            self.coordinator,
            self._def.mode,
            self._def.power_dp,
            self._space_for(hvac_mode),
            dhw,
        )

    async def async_turn_on(self) -> None:
        """Turn space conditioning on (cooling if the last mode was cooling)."""
        mode = self.coordinator.get_value(self._def.mode.key)
        comp = self._def.mode.components.get(mode) if mode else None
        await self.async_set_hvac_mode(
            HVACMode.COOL if comp is not None and comp.space == "cool" else HVACMode.HEAT
        )

    async def async_turn_off(self) -> None:
        """Turn space conditioning off."""
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the setpoint (sent as int) and optionally the HVAC mode."""
        if (hvac_mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.async_set_hvac_mode(HVACMode(hvac_mode))
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.coordinator.async_write_values({self._target_key: temperature})

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set the work mode."""
        if self._def.preset_key is not None:
            await self.coordinator.async_write_values({self._def.preset_key: preset_mode})
