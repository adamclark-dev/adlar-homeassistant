"""Bind user-selected Home Assistant entities as external data sources.

Replaces the Homey ``receive_external_*`` flow cards: every source entity selected in the
options flow is tracked with ``async_track_state_change_event``; its value is converted to
the unit the core expects (°C, W, L/min, km/h, W/m²), validated with the ranges of the
flow-card handlers and handed to the manager with a receive timestamp (epoch ms). Like the
TS ``external_*_timestamp`` store values the timestamp drives the 1 h TTL; a value that is
re-reported unchanged (``last_reported``) keeps its source fresh.

An Octopus Energy price entity also tracks its day-rates event siblings (see
:mod:`.price_source`), so the next-day rates published in the afternoon are picked up.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import logging
import math
from typing import Any

from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfPower,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.unit_conversion import (
    PowerConverter,
    SpeedConverter,
    TemperatureConverter,
    VolumeFlowRateConverter,
)

from .const import (
    INDOOR_MAX,
    INDOOR_MIN,
    SOURCE_FLOW,
    SOURCE_INDOOR,
    SOURCE_OUTDOOR,
    SOURCE_POWER,
    SOURCE_PRICE,
    SOURCE_SOLAR_POWER,
    SOURCE_SOLAR_RADIATION,
    SOURCE_WIND,
    VALUE_KINDS,
    source_option,
)
from .price_source import octopus_base, octopus_rate_entity_ids

_LOGGER = logging.getLogger(__name__)

# Target unit, converter and valid range per kind (ranges of the flow-card handlers)
_TARGET: dict[str, tuple[str | None, Any, float, float]] = {
    SOURCE_INDOOR: (UnitOfTemperature.CELSIUS, TemperatureConverter, INDOOR_MIN, INDOOR_MAX),
    SOURCE_OUTDOOR: (UnitOfTemperature.CELSIUS, TemperatureConverter, -50.0, 60.0),
    SOURCE_POWER: (UnitOfPower.WATT, PowerConverter, 0.0, 100_000.0),
    SOURCE_FLOW: (UnitOfVolumeFlowRate.LITERS_PER_MINUTE, VolumeFlowRateConverter, 0.0, 500.0),
    SOURCE_WIND: (UnitOfSpeed.KILOMETERS_PER_HOUR, SpeedConverter, 0.0, 200.0),
    SOURCE_SOLAR_POWER: (UnitOfPower.WATT, PowerConverter, 0.0, 50_000.0),
    SOURCE_SOLAR_RADIATION: ("W/m²", None, 0.0, 1500.0),
}

# weather / climate entities: attribute holding the value and the attribute holding its unit
_ATTRIBUTE_SOURCES: dict[str, dict[str, tuple[str, str | None]]] = {
    "weather": {
        SOURCE_OUTDOOR: ("temperature", "temperature_unit"),
        SOURCE_INDOOR: ("temperature", "temperature_unit"),
        SOURCE_WIND: ("wind_speed", "wind_speed_unit"),
    },
    "climate": {
        SOURCE_INDOOR: ("current_temperature", None),
        SOURCE_OUTDOOR: ("current_temperature", None),
    },
}


class SourceValueError(HomeAssistantError):
    """A value cannot be used for a source kind (unit or range)."""

    def __init__(self, kind: str, value: Any, reason: str) -> None:
        """Store kind / value / reason for the ServiceValidationError translation."""
        super().__init__(f"{kind}: {value} ({reason})")
        self.kind = kind
        self.value = value
        self.reason = reason


def convert_value(hass: HomeAssistant, kind: str, value: float, unit: str | None) -> float:
    """Convert to the core unit and validate the range; raises SourceValueError."""
    target_unit, converter, lo, hi = _TARGET[kind]
    if not math.isfinite(value):
        raise SourceValueError(kind, value, "not_finite")
    if unit and target_unit and unit != target_unit:
        if converter is not None and unit in converter.VALID_UNITS:
            value = converter.convert(value, unit, target_unit)
        elif kind == SOURCE_SOLAR_RADIATION and unit.replace("2", "²") == "W/m²":
            pass
        else:
            raise SourceValueError(kind, value, f"unsupported unit {unit}")
    if value < lo or value > hi:
        raise SourceValueError(kind, value, f"outside {lo:g}..{hi:g}")
    return float(value)


def read_state(hass: HomeAssistant, kind: str, state: State | None) -> float | None:
    """Return converted value of a source entity state (None when unavailable / invalid)."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    domain = state.domain
    attr = _ATTRIBUTE_SOURCES.get(domain, {}).get(kind)
    if attr is not None:
        raw = state.attributes.get(attr[0])
        unit: str | None
        if attr[1] is not None:
            unit = state.attributes.get(attr[1])
        else:
            unit = hass.config.units.temperature_unit
    else:
        raw = state.state
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if raw is None:
        return None
    try:
        number = float(raw)
    except TypeError, ValueError:
        return None
    try:
        return convert_value(hass, kind, number, unit)
    except SourceValueError as err:
        _LOGGER.warning("Ignoring %s value %s from %s: %s", kind, raw, state.entity_id, err.reason)
        return None


def octopus_rate_states(hass: HomeAssistant, price_entity: str) -> list[State]:
    """Day-rates event states of an Octopus price entity (empty for other providers).

    By name first (``event.<base>_current_day_rates`` / ``_next_day_rates``); when those do
    not exist (renamed entities), every event entity with the same ``mpan`` and
    ``serial_number`` attributes as the selected entity.
    """
    base = octopus_base(price_entity)
    if base is None:
        return []
    states = [
        state
        for entity_id in octopus_rate_entity_ids(base)
        if (state := hass.states.get(entity_id)) is not None
    ]
    if states:
        return states
    selected = hass.states.get(price_entity)
    if selected is None:
        return []
    mpan = selected.attributes.get("mpan")
    serial = selected.attributes.get("serial_number")
    if not mpan or not serial:
        return []
    return [
        state
        for state in hass.states.async_all("event")
        if state.entity_id != price_entity
        and state.attributes.get("mpan") == mpan
        and state.attributes.get("serial_number") == serial
        and state.attributes.get("is_export") is not True
        and isinstance(state.attributes.get("rates"), list)
    ]


def reported_ms(state: State) -> float:
    """When a state was last reported (epoch ms)."""
    reported = getattr(state, "last_reported", None) or state.last_updated
    return reported.timestamp() * 1000


@dataclass(slots=True)
class SourceValue:
    """A received external value and when it was received (epoch ms)."""

    value: float
    timestamp: float


type ValueCallback = Callable[[str, float, float], None]
type PriceCallback = Callable[[State | None], None]


class SourceBinder:
    """Tracks the configured source entities and forwards converted values."""

    def __init__(
        self,
        hass: HomeAssistant,
        settings: Mapping[str, Any],
        kinds: tuple[str, ...],
        on_value: ValueCallback,
        on_price: PriceCallback | None,
    ) -> None:
        """Remember which entity serves which kind (only kinds this entry uses)."""
        self.hass = hass
        self.entities: dict[str, str] = {}
        for kind in kinds:
            entity_id = settings.get(source_option(kind))
            if isinstance(entity_id, str) and entity_id:
                self.entities[kind] = entity_id
        self._on_value = on_value
        self._on_price = on_price
        self._unsub: CALLBACK_TYPE | None = None
        self.last: dict[str, SourceValue] = {}
        self.price_rate_entities: list[str] = []
        """Extra entities (Octopus day-rates events) that update the price entity's prices."""

    @property
    def price_entity(self) -> str | None:
        """Configured price entity."""
        return self.entities.get(SOURCE_PRICE)

    def configured(self, kind: str) -> bool:
        """Whether a source entity is configured for a kind."""
        return kind in self.entities

    @callback
    def async_start(self) -> None:
        """Subscribe and push the current states."""
        if not self.entities:
            return
        if (price := self.price_entity) is not None and (base := octopus_base(price)):
            rate_ids = {*octopus_rate_entity_ids(base)}
            rate_ids.update(state.entity_id for state in octopus_rate_states(self.hass, price))
            self.price_rate_entities = sorted(rate_ids - {price})
        self._unsub = async_track_state_change_event(
            self.hass,
            list({*self.entities.values(), *self.price_rate_entities}),
            self._handle_event,
        )
        for kind, entity_id in self.entities.items():
            self._process(kind, self.hass.states.get(entity_id), initial=True)

    @callback
    def async_stop(self) -> None:
        """Unsubscribe."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @callback
    def _handle_event(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        new_state = event.data["new_state"]
        if entity_id in self.price_rate_entities and (price := self.price_entity) is not None:
            self._process(SOURCE_PRICE, self.hass.states.get(price), initial=False)
            return
        for kind, configured in self.entities.items():
            if configured == entity_id:
                self._process(kind, new_state, initial=False)

    @callback
    def _process(self, kind: str, state: State | None, *, initial: bool) -> None:
        if kind == SOURCE_PRICE:
            if self._on_price is not None:
                self._on_price(state)
            return
        if kind not in VALUE_KINDS:
            return
        value = read_state(self.hass, kind, state)
        if value is None or state is None:
            return
        timestamp = reported_ms(state)
        self.last[kind] = SourceValue(value, timestamp)
        self._on_value(kind, value, timestamp)

    @callback
    def async_refresh_timestamps(self) -> None:
        """Re-read the sources; an unchanged but re-reported value is received again.

        Sensors that report the same value without a state change (``last_reported``)
        would otherwise expire after the 1 h TTL, unlike a Homey flow that re-sends it.
        """
        for kind, entity_id in self.entities.items():
            if kind == SOURCE_PRICE:
                continue
            state = self.hass.states.get(entity_id)
            last = self.last.get(kind)
            if state is None or last is None:
                continue
            value = read_state(self.hass, kind, state)
            timestamp = reported_ms(state)
            if value == last.value and timestamp > last.timestamp:
                last.timestamp = timestamp
                self._on_value(kind, last.value, timestamp)
