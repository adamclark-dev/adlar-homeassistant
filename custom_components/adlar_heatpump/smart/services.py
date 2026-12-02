"""Integration-wide actions (ports of the Homey action Flow cards)."""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Any, cast

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.util import dt as dt_util
import probatio

from ..const import DOMAIN
from ..core.calculators import time_schedule
from ..core.calculators.linear_curve import calculate_curve_value, calculate_linear_heating_curve
from ..core.calculators.seasonal_mode import get_current_season
from .const import VALUE_KINDS
from .price_source import parse_price_payload
from .sources import SourceValueError, convert_value

if TYPE_CHECKING:
    from .manager import SmartManager

_LOGGER = logging.getLogger(__name__)

ATTR_DEVICE_ID = "device_id"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"

SERVICE_SET_EXTERNAL_VALUE = "set_external_value"
SERVICE_SET_ENERGY_PRICES = "set_energy_prices"
SERVICE_CALCULATE_CURVE_VALUE = "calculate_curve_value"
SERVICE_CALCULATE_LINEAR_CURVE = "calculate_linear_heating_curve"
SERVICE_CALCULATE_TIME_BASED_VALUE = "calculate_time_based_value"
SERVICE_CALCULATE_PREHEAT_TIME = "calculate_preheat_time"
SERVICE_GET_SEASONAL_MODE = "get_seasonal_mode"
SERVICE_GENERATE_REPORT = "generate_performance_report"
SERVICE_FORCE_INSIGHT_ANALYSIS = "force_insight_analysis"

_TARGET = {
    probatio.Optional(ATTR_DEVICE_ID): cv.string,
    probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
}

SET_EXTERNAL_VALUE_SCHEMA = probatio.Schema(
    {
        **_TARGET,
        probatio.Required("kind"): probatio.In(VALUE_KINDS),
        probatio.Required("value"): probatio.Coerce(float),
    }
)
SET_ENERGY_PRICES_SCHEMA = probatio.Schema(
    {**_TARGET, probatio.Required("prices"): probatio.Any(list, dict, cv.string)}
)
CURVE_SCHEMA = probatio.Schema(
    {
        probatio.Required("input_value"): probatio.Any(cv.string, probatio.Coerce(float)),
        probatio.Required("curve"): cv.string,
    }
)
LINEAR_CURVE_SCHEMA = probatio.Schema(
    {
        probatio.Required("outdoor_temp"): probatio.Any(cv.string, probatio.Coerce(float)),
        probatio.Required("reference_temp"): probatio.Coerce(float),
        probatio.Required("slope_grade"): probatio.Coerce(float),
    }
)
TIME_SCHEMA = probatio.Schema({probatio.Required("schedule"): cv.string})
PREHEAT_SCHEMA = probatio.Schema(
    {
        **_TARGET,
        probatio.Required("target_indoor_temp"): probatio.All(
            probatio.Coerce(float), probatio.Range(min=16, max=28)
        ),
        probatio.Required("target_clock_time"): cv.string,
    }
)
SEASONAL_SCHEMA = probatio.Schema({})
TARGET_SCHEMA = probatio.Schema(_TARGET)


def _error(key: str, **placeholders: Any) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={k: str(v) for k, v in placeholders.items()} or None,
    )


def _resolve_manager(hass: HomeAssistant, call: ServiceCall) -> SmartManager:
    """Find the loaded entry targeted by ``device_id`` or ``config_entry_id``."""
    entry_id: str | None = call.data.get(ATTR_CONFIG_ENTRY_ID)
    device_id: str | None = call.data.get(ATTR_DEVICE_ID)
    if entry_id is None and device_id is not None:
        device = dr.async_get(hass).async_get(device_id, include_child_devices=False)
        if (
            device is not None
            and (e := hass.config_entries.async_get_entry(device.config_entry_id)) is not None
            and e.domain == DOMAIN
        ):
            entry_id = e.entry_id
    if entry_id is None:
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if len(entries) == 1:
            entry_id = entries[0].entry_id
    if entry_id is None:
        raise _error("invalid_target")
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise _error("invalid_target")
    if entry.state is not ConfigEntryState.LOADED:
        raise _error("entry_not_loaded", name=entry.title)
    manager: SmartManager | None = entry.runtime_data.smart
    if manager is None:
        raise _error("smart_unavailable", name=entry.title)
    return manager


async def _set_external_value(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _resolve_manager(hass, call)
    kind: str = call.data["kind"]
    if not manager.full and kind != "power":
        raise _error("feature_unavailable", kind=kind, name=manager.entry.title)
    try:
        value = convert_value(hass, kind, float(call.data["value"]), None)
        manager.receive_external_value(kind, value)
    except SourceValueError as err:
        raise _error(
            "invalid_external_value", kind=kind, value=err.value, reason=err.reason
        ) from err
    except ValueError as err:
        raise _error(
            "invalid_external_value", kind=kind, value=call.data["value"], reason=err
        ) from err


async def _set_energy_prices(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _resolve_manager(hass, call)
    try:
        prices = parse_price_payload(call.data["prices"])
        manager.set_external_prices(prices)
    except ValueError as err:
        raise _error("invalid_prices", error=err) from err


async def _calculate_curve_value(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    try:
        result = calculate_curve_value(call.data["input_value"], call.data["curve"])
    except ValueError as err:
        raise _error("calculation_failed", error=err) from err
    return cast("ServiceResponse", dict(result))


async def _calculate_linear_curve(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    try:
        result = calculate_linear_heating_curve(
            call.data["outdoor_temp"], call.data["reference_temp"], call.data["slope_grade"]
        )
    except ValueError as err:
        raise _error("calculation_failed", error=err) from err
    return cast("ServiceResponse", dict(result))


async def _calculate_time_based_value(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    schedule: str = call.data["schedule"]
    if not schedule.strip():
        raise _error("calculation_failed", error="Schedule definition cannot be empty")
    try:
        value = time_schedule.evaluate(schedule, dt_util.utcnow(), hass.config.time_zone)
    except ValueError as err:
        raise _error("calculation_failed", error=err) from err
    return {"result_value": value}


async def _get_seasonal_mode(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    season = get_current_season(dt_util.utcnow(), hass.config.time_zone)
    return {
        "mode": season.mode,
        "is_heating_season": season.is_heating_season,
        "is_cooling_season": season.is_cooling_season,
        "days_until_season_change": season.days_until_season_change,
    }


def _parse_clock(text: str) -> tuple[int, int]:
    parts = text.strip().split(":")
    if len(parts) != 2:
        raise _error("invalid_time", value=text)
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError as err:
        raise _error("invalid_time", value=text) from err
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise _error("invalid_time", value=text)
    return hour, minute


async def _calculate_preheat_time(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    manager = _resolve_manager(hass, call)
    hour, minute = _parse_clock(call.data["target_clock_time"])
    try:
        result = manager.calculate_preheat(call.data["target_indoor_temp"], hour, minute)
    except ValueError as err:
        raise _error("calculation_failed", error=err) from err
    return {k: v for k, v in result.items() if not (isinstance(v, float) and not math.isfinite(v))}


async def _generate_report(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    manager = _resolve_manager(hass, call)
    if not manager.full:
        raise _error("feature_unavailable", kind="performance_report", name=manager.entry.title)
    return manager.generate_report()


async def _force_insight_analysis(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    manager = _resolve_manager(hass, call)
    if manager.sampler is None:
        raise _error("feature_unavailable", kind="building_insights", name=manager.entry.title)
    try:
        return manager.force_insight_analysis()
    except ValueError as err:
        raise _error("calculation_failed", error=err) from err


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration-wide actions."""

    def _bind(handler: Any) -> Any:
        async def _call(call: ServiceCall) -> Any:
            return await handler(hass, call)

        return _call

    register = hass.services.async_register
    register(
        DOMAIN, SERVICE_SET_EXTERNAL_VALUE, _bind(_set_external_value), SET_EXTERNAL_VALUE_SCHEMA
    )
    register(DOMAIN, SERVICE_SET_ENERGY_PRICES, _bind(_set_energy_prices), SET_ENERGY_PRICES_SCHEMA)
    only = SupportsResponse.ONLY
    register(
        DOMAIN,
        SERVICE_CALCULATE_CURVE_VALUE,
        _bind(_calculate_curve_value),
        CURVE_SCHEMA,
        supports_response=only,
    )
    register(
        DOMAIN,
        SERVICE_CALCULATE_LINEAR_CURVE,
        _bind(_calculate_linear_curve),
        LINEAR_CURVE_SCHEMA,
        supports_response=only,
    )
    register(
        DOMAIN,
        SERVICE_CALCULATE_TIME_BASED_VALUE,
        _bind(_calculate_time_based_value),
        TIME_SCHEMA,
        supports_response=only,
    )
    register(
        DOMAIN,
        SERVICE_CALCULATE_PREHEAT_TIME,
        _bind(_calculate_preheat_time),
        PREHEAT_SCHEMA,
        supports_response=only,
    )
    register(
        DOMAIN,
        SERVICE_GET_SEASONAL_MODE,
        _bind(_get_seasonal_mode),
        SEASONAL_SCHEMA,
        supports_response=only,
    )
    register(
        DOMAIN,
        SERVICE_GENERATE_REPORT,
        _bind(_generate_report),
        TARGET_SCHEMA,
        supports_response=only,
    )
    register(
        DOMAIN,
        SERVICE_FORCE_INSIGHT_ANALYSIS,
        _bind(_force_insight_analysis),
        TARGET_SCHEMA,
        supports_response=only,
    )
