"""Data-only DPS definitions shared by all heat pump profiles.

A profile describes, per Tuya datapoint (DPS), how to decode the raw value the device
reports, how to encode a value for writing, and which Home Assistant entity (if any)
exposes it. Entity platforms build their entities generically from these definitions;
only the main climate / water_heater entities have dedicated definitions.

Decoding is pure: ``decode()`` / ``encode()`` take raw values and never touch Home
Assistant state, so they can be unit tested and reused by the smart-features layer.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import logging
import math
from typing import Any, Literal

_LOGGER = logging.getLogger(__name__)

type DpsKind = Literal["bool", "number", "enum", "string"]
type DpsPlatform = Literal["sensor", "binary_sensor", "select", "number", "switch", "button"]
type DpsTransform = Literal["firmware"]
type EntityCategoryName = Literal["config", "diagnostic"]

_TRUTHY = frozenset({"1", "true", "on", "yes", "enable", "enabled", "open"})
_FALSY = frozenset({"0", "false", "off", "no", "disable", "disabled", "close", "closed"})


class DpsValueError(ValueError):
    """A value cannot be written to a DPS (out of range, unknown option, wrong type)."""

    def __init__(self, translation_key: str, placeholders: dict[str, str]) -> None:
        """Store the translation key and placeholders for a ServiceValidationError."""
        super().__init__(f"{translation_key}: {placeholders}")
        self.translation_key = translation_key
        self.placeholders = placeholders


@dataclass(frozen=True, slots=True)
class EnumOption:
    """One option of an enum DPS.

    ``key`` is the Home Assistant facing option (lowercase snake case, translatable).
    ``raw`` lists every raw value the device may report for this option; the first one
    is written unless the device last reported another accepted spelling.
    """

    key: str
    raw: tuple[Any, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class DpsDef:
    """Definition of one datapoint as exposed by one entity.

    Several definitions may share a ``dp`` (e.g. a fault code exposed both as an enum
    sensor and as a problem binary sensor); ``key`` is unique per profile.
    """

    dp: int
    key: str
    kind: DpsKind
    platform: DpsPlatform | None = None
    scale: int = 0
    unit: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    entity_category: EntityCategoryName | None = None
    enabled_default: bool = True
    translation_key: str | None = None
    writable: bool = False
    options: tuple[EnumOption, ...] | None = None
    unknown_option: str | None = None
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    write_int: bool = False
    suggested_display_precision: int | None = None
    # binary_sensor derived from a non-bool DPS: on when the raw value is NOT one of these
    off_values: tuple[Any, ...] | None = None
    # binary_sensor derived from a non-bool DPS: on only when the raw value is one of these
    on_values: tuple[Any, ...] | None = None
    # raw values meaning "no sensor / not connected" (decoded as None -> unavailable)
    unavailable_values: tuple[Any, ...] = ()
    transform: DpsTransform | None = None
    # expose the raw device value as a "code" state attribute (e.g. fault codes)
    expose_raw: bool = False
    # button: raw-compatible value written when pressed
    press_value: Any = None
    # only exposed when the unit heats a hot water tank (option of space-heating profiles)
    dhw_only: bool = False

    @property
    def tkey(self) -> str:
        """Translation key (defaults to the definition key)."""
        return self.translation_key or self.key

    @property
    def option_keys(self) -> list[str]:
        """Return the HA option keys of an enum DPS (including the unknown option)."""
        keys = [opt.key for opt in self.options or ()]
        if self.unknown_option and self.unknown_option not in keys:
            keys.append(self.unknown_option)
        return keys


@dataclass(frozen=True, slots=True)
class IntervalEnergyDef:
    """A DPS reporting energy consumed during the last fixed interval (a delta).

    The coordinator accumulates these deltas into a persisted ``total_increasing`` total;
    ``power_key`` is the sensor showing the average power of the latest interval.
    """

    dp: int
    key: str
    scale: int
    interval_minutes: int = 15
    power_key: str | None = None


@dataclass(frozen=True, slots=True)
class ModeComponents:
    """What a combined DP2-style mode means: space conditioning part and DHW part."""

    space: Literal["heat", "floor_heat", "cool"] | None
    dhw: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ModeModel:
    """Mapping of a combined operating-mode enum to (space, dhw) components."""

    key: str  # DpsDef key of the mode enum
    components: Mapping[str, ModeComponents]

    def compose(self, space: str | None, dhw: bool) -> str | None:
        """Return the mode option key for the given components (None = all off)."""
        if space is None and not dhw:
            return None
        for option, comp in self.components.items():
            if comp.space == space and comp.dhw == dhw:
                return option
        return None


@dataclass(frozen=True, slots=True, kw_only=True)
class ClimateDef:
    """Main climate entity of a space-heating heat pump."""

    power_dp: int
    target_dp: int
    current_dp: int
    mode: ModeModel
    preset_key: str | None = None
    compressor_dp: int | None = None
    defrost_dp: int | None = None
    min_temp: float
    max_temp: float
    step: float = 1.0


@dataclass(frozen=True, slots=True, kw_only=True)
class WaterHeaterDef:
    """Main (or secondary) water heater entity."""

    power_dp: int
    target_dp: int
    current_dp: int
    min_temp: float
    max_temp: float
    step: float = 1.0
    # Aurora style: DHW is part of a combined mode enum
    mode: ModeModel | None = None
    # Fjord style: operation modes come from an enum DPS (key), "off" via power_dp
    operation_key: str | None = None
    away_dp: int | None = None
    is_main: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Profile:
    """A supported heat pump model."""

    id: str
    name: str
    model: str
    dps: tuple[DpsDef, ...]
    features: frozenset[str]
    climate: ClimateDef | None = None
    water_heater: WaterHeaterDef | None = None
    interval_energy: tuple[IntervalEnergyDef, ...] = ()
    firmware_key: str | None = None
    # sensor key of the sum of all interval-energy totals (None = no combined sensor)
    energy_total_key: str | None = None
    # sensor key of the summed interval power (None = no combined power sensor)
    power_total_key: str | None = None
    # DpsDef key of the domestic hot water tank temperature (hot water estimate)
    tank_temperature_key: str | None = None
    # only create DPS entities for DPS present in the first status reply
    only_present_dps: bool = False
    default_protocol: str | None = None
    experimental: bool = False
    # DPS of which at least one must be present in a status() reply of this model; only
    # DPS the other models never report (Aurora and Fjord share e.g. 4 and 105)
    signature_dps: frozenset[int] = frozenset()
    _by_key: dict[str, DpsDef] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Index definitions by key and reject duplicates."""
        by_key: dict[str, DpsDef] = {}
        for defn in self.dps:
            if defn.key in by_key:
                raise ValueError(f"Duplicate DPS key {defn.key} in profile {self.id}")
            by_key[defn.key] = defn
        object.__setattr__(self, "_by_key", by_key)

    @property
    def dhw_optional(self) -> bool:
        """Space heating and hot water: the hot water tank can be switched off (options)."""
        return {"space_heating", "dhw"} <= self.features

    def get(self, key: str) -> DpsDef:
        """Return the definition with this key (KeyError if unknown)."""
        return self._by_key[key]

    def find(self, key: str) -> DpsDef | None:
        """Return the definition with this key or None."""
        return self._by_key.get(key)

    def writable_for_dp(self, dp: int) -> DpsDef:
        """Return the writable definition of a DPS (KeyError if there is none)."""
        for defn in self.dps:
            if defn.dp == dp and defn.writable:
                return defn
        raise KeyError(dp)

    def for_platform(self, platform: DpsPlatform) -> list[DpsDef]:
        """Return all definitions exposed on a platform."""
        return [defn for defn in self.dps if defn.platform == platform]

    @property
    def known_dps(self) -> frozenset[int]:
        """All DPS numbers this profile knows about."""
        dps = {defn.dp for defn in self.dps} | {e.dp for e in self.interval_energy}
        return frozenset(dps)


# --------------------------------------------------------------------------- decoding


def parse_bool(raw: Any) -> bool | None:
    """Leniently parse a Tuya boolean (bool, 0/1, 'true', 'enabled', ...)."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return raw != 0
    if isinstance(raw, str):
        lowered = raw.strip().lower()
        if lowered in _TRUTHY:
            return True
        if lowered in _FALSY:
            return False
    return None


def scale_number(raw: Any, scale: int) -> float | int | None:
    """Convert a raw Tuya integer to its real value (raw / 10**scale)."""
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        number = float(raw)
    except TypeError, ValueError:
        return None
    if not math.isfinite(number):
        return None
    if scale == 0:
        return int(number) if number.is_integer() else number
    return number / 10.0**scale


def format_firmware(raw: Any) -> str | None:
    """Format DPS 14 firmware the way device.ts does (433 -> 'v4.3.3', 1234 -> 'v12.3.4')."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, str):
        try:
            raw = float(raw)
        except ValueError:
            return raw or None
    if not isinstance(raw, (int, float)) or not math.isfinite(raw):
        return None
    num = math.floor(raw)
    if 0 < num < 10000:
        text = str(num)
        if len(text) == 3:
            return f"v{text[0]}.{text[1]}.{text[2]}"
        if len(text) == 4:
            return f"v{text[:2]}.{text[2]}.{text[3]}"
        return f"v{num}"
    return str(num)


def _option_for_raw(defn: DpsDef, raw: Any) -> EnumOption | None:
    for opt in defn.options or ():
        if raw in opt.raw and type(raw) is not bool:
            return opt
    if isinstance(raw, str):
        lowered = raw.lower()
        for opt in defn.options or ():
            if any(isinstance(r, str) and r.lower() == lowered for r in opt.raw):
                return opt
        # numeric enums reported as strings ("1")
        try:
            as_int = int(raw)
        except ValueError:
            return None
        for opt in defn.options or ():
            if as_int in opt.raw:
                return opt
    return None


def decode(defn: DpsDef, raw: Any) -> Any:
    """Decode a raw DPS value into the value the entity exposes."""
    if raw is None or (defn.unavailable_values and raw in defn.unavailable_values):
        return None
    if defn.transform == "firmware":
        return format_firmware(raw)
    if defn.on_values is not None:
        return raw in defn.on_values
    if defn.off_values is not None:
        return raw not in defn.off_values
    match defn.kind:
        case "bool":
            return parse_bool(raw)
        case "number":
            return scale_number(raw, defn.scale)
        case "enum":
            opt = _option_for_raw(defn, raw)
            if opt is not None:
                return opt.key
            if defn.unknown_option:
                return defn.unknown_option
            _LOGGER.debug("Unknown value %r for DPS %s (%s)", raw, defn.dp, defn.key)
            return None
        case "string":
            return str(raw)
    return raw  # pragma: no cover - exhaustive match


def encode(defn: DpsDef, value: Any, last_raw: Any = None) -> Any:
    """Validate and encode an entity value into the raw DPS value to send.

    Raises DpsValueError (with a translation key) for invalid input.
    """
    if not defn.writable:
        raise DpsValueError("not_writable", {"key": defn.key})
    match defn.kind:
        case "bool":
            parsed = parse_bool(value)
            if parsed is None:
                raise DpsValueError("invalid_value", {"key": defn.key, "value": str(value)})
            return parsed
        case "enum":
            for opt in defn.options or ():
                if opt.key == value:
                    if last_raw is not None and last_raw in opt.raw:
                        return last_raw
                    return opt.raw[0]
            raise DpsValueError(
                "invalid_option",
                {
                    "key": defn.key,
                    "value": str(value),
                    "options": ", ".join(o.key for o in defn.options or ()),
                },
            )
        case "number":
            return encode_number(defn, value)
        case "string":
            return str(value)
    raise DpsValueError("not_writable", {"key": defn.key})  # pragma: no cover


def round_half_up(value: float) -> int:
    """Round like JavaScript Math.round (half away from -inf), as the TS app did."""
    return math.floor(value + 0.5)


def encode_number(defn: DpsDef, value: Any) -> int | float:
    """Validate a numeric value against the definition range and encode it."""
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise DpsValueError("invalid_value", {"key": defn.key, "value": str(value)}) from err
    if not math.isfinite(number):
        raise DpsValueError("invalid_value", {"key": defn.key, "value": str(value)})
    check_range(defn.key, number, defn.min_value, defn.max_value)
    if defn.scale:
        return round_half_up(number * (10**defn.scale))
    if defn.write_int:
        return round_half_up(number)
    return int(number) if number.is_integer() else number


def check_range(key: str, number: float, min_value: float | None, max_value: float | None) -> None:
    """Raise DpsValueError when number is outside [min_value, max_value]."""
    if (min_value is not None and number < min_value) or (
        max_value is not None and number > max_value
    ):
        raise DpsValueError(
            "value_out_of_range",
            {
                "key": key,
                "value": f"{number:g}",
                "min": f"{min_value:g}" if min_value is not None else "-",
                "max": f"{max_value:g}" if max_value is not None else "-",
            },
        )
