"""Push-based coordinator holding the latest DPS state of one heat pump.

``coordinator.data`` is the merged raw DPS state ``{dp_number: raw_value}``. The device
pushes updates (no polling interval); ``_async_update_data`` performs a full status query
and is used for the first refresh and for manual ``homeassistant.update_entity`` calls.

Extension API for the smart-features layer (``smart/``):

* ``async_add_dps_listener(cb)`` - ``cb(DpsUpdate)`` is called (in the event loop) for
  every message from the device, also when no value changed, and for optimistic writes
  (``update.optimistic``). Returns an unsubscribe callback.
* ``dps`` / ``get_raw(dp)`` / ``get_value(key)`` - latest raw / decoded values.
* ``async_write_values({key: value})`` / ``async_write_raw({dp: raw})`` - validated writes.
* ``connected``, ``last_data_received`` - connection state.
* ``interval_energy_total(key)`` - accumulated Fjord Pro interval energy (kWh).
* ``interval_power(key)`` - average power (W) of the latest counted interval.
* ``async_fire_event(type, tokens)`` - fire ``adlar_heatpump_event`` for this device.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import math
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEVICE_ID,
    DOMAIN,
    EVENT_ADLAR,
    ISSUE_INVALID_KEY,
    KEY_ERROR_ISSUE_THRESHOLD,
    MANUFACTURER,
    STORAGE_VERSION,
)
from .profiles import DpsValueError, Profile, decode, dhw_enabled, encode
from .profiles.base import IntervalEnergyDef, parse_bool, scale_number
from .tuya_client import TuyaClientError, TuyaErrorKind, TuyaLocalClient

if TYPE_CHECKING:
    from . import AdlarConfigEntry

_LOGGER = logging.getLogger(__name__)

_MISSING = object()

ENERGY_SAVE_DELAY = 30  # seconds
# Interval power drops to 0 W when no new interval was counted for this long (connected)
INTERVAL_POWER_STALE = timedelta(minutes=20)


@dataclass(slots=True, frozen=True)
class DpsUpdate:
    """One message from (or optimistic write to) the device."""

    received: Mapping[int, Any]
    """Raw DPS contained in this message."""
    changed: Mapping[int, Any]
    """Subset of ``received`` whose value differs from the previous state."""
    state: Mapping[int, Any]
    """Merged raw DPS state after applying this message."""
    full: bool
    """True when the message is the reply to a full status() query."""
    optimistic: bool
    """True when the values were written by Home Assistant and not yet confirmed."""
    timestamp: datetime
    counted_energy: Mapping[str, float] = field(default_factory=dict)
    """Interval-energy deltas (kWh, by accumulator key) counted from this message."""


type DpsListener = Callable[[DpsUpdate], None]


class IntervalEnergyAccumulator:
    """Accumulate a "energy used during the last N minutes" DPS into a running total.

    De-duplication heuristic (the Fjord Pro reports DPS 159/160 once per 15-minute
    accounting interval, and the same value is repeated by full status queries and
    reconnects):

    * a spontaneous push is counted, except when it repeats the last counted value
      within the same wall-clock interval window (``floor(t / 15 min)``);
    * a full status reply is only counted when both its value and its window differ
      from the last counted report - i.e. we missed the push (e.g. while disconnected).
      Otherwise status replies never count, so they cannot double count;
    * the very first value ever seen from a status reply only seeds the state.

    Pure logic: time is passed in. Negative / non-finite values are ignored.
    """

    def __init__(self, interval_minutes: int = 15) -> None:
        """Initialise an empty accumulator."""
        self.interval_seconds = interval_minutes * 60
        self.total = 0.0
        self.last_value: float | None = None
        self.last_window: int | None = None

    def window(self, now: datetime) -> int:
        """Return the interval window index of a timestamp."""
        return math.floor(now.timestamp() / self.interval_seconds)

    def update(self, value: float, now: datetime, *, full: bool) -> bool:
        """Process one reported interval value; return True if it was counted."""
        if not math.isfinite(value) or value < 0:
            return False
        window = self.window(now)
        if full:
            if self.last_value is None:
                self.last_value = value
                self.last_window = window
                return False
            if value == self.last_value or window == self.last_window:
                return False
        elif value == self.last_value and window == self.last_window:
            return False
        self.total = round(self.total + value, 6)
        self.last_value = value
        self.last_window = window
        return True

    def to_dict(self) -> dict[str, Any]:
        """Serialise for Store."""
        return {
            "total": self.total,
            "last_value": self.last_value,
            "last_window": self.last_window,
        }

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], interval_minutes: int = 15
    ) -> IntervalEnergyAccumulator:
        """Restore from Store data (tolerates missing / invalid fields)."""
        acc = cls(interval_minutes)
        try:
            acc.total = max(0.0, float(data.get("total", 0.0)))
        except TypeError, ValueError:
            acc.total = 0.0
        last_value = data.get("last_value")
        acc.last_value = float(last_value) if isinstance(last_value, (int, float)) else None
        last_window = data.get("last_window")
        acc.last_window = int(last_window) if isinstance(last_window, int) else None
        return acc


class AdlarCoordinator(DataUpdateCoordinator[dict[int, Any]]):
    """Holds the DPS state of one heat pump and routes reads and writes."""

    config_entry: AdlarConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: AdlarConfigEntry,
        profile: Profile,
        client: TuyaLocalClient,
    ) -> None:
        """Initialise the coordinator (push based: no update interval)."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=None,
        )
        self.profile = profile
        self.client = client
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        # hot water side used (option "heats a hot water tank"; changing it reloads the entry)
        self.dhw_enabled = dhw_enabled(profile, entry.options)
        self._dps_listeners: list[DpsListener] = []
        self._energy: dict[str, IntervalEnergyAccumulator] = {
            energy.key: IntervalEnergyAccumulator(energy.interval_minutes)
            for energy in profile.interval_energy
        }
        self._energy_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.energy"
        )
        self._firmware: str | None = None
        self._last_energy_counted = False
        # latest counted interval per accumulator: (kWh, counted at)
        self._interval_last: dict[str, tuple[float, datetime]] = {}
        self._power_expiry: CALLBACK_TYPE | None = None
        self.present_dps: frozenset[int] | None = None
        """DPS present in the first status reply (used by only_present_dps profiles)."""
        client.set_callbacks(self._handle_client_dps, self._handle_connection)

    # ---------------------------------------------------------------- public API

    @property
    def dps(self) -> Mapping[int, Any]:
        """Latest merged raw DPS state."""
        return self.data or {}

    @property
    def connected(self) -> bool:
        """True while the device connection is up."""
        return self.client.connected

    @property
    def last_data_received(self) -> datetime | None:
        """When the device last sent DPS data."""
        return self.client.last_data

    def get_raw(self, dp: int) -> Any:
        """Return the latest raw value of a DPS (None if never reported)."""
        return self.dps.get(dp)

    def get_value(self, key: str) -> Any:
        """Return the decoded value of a profile DPS definition (None if unknown)."""
        defn = self.profile.find(key)
        if defn is None:
            return None
        return decode(defn, self.dps.get(defn.dp))

    def compressor_running(self) -> bool | None:
        """Whether the compressor runs: frequency > 0 when a frequency is reported, else the flag.

        The Aurora's DPS 27 (*compressor*) can stay on while the compressor is stopped (seen
        on a live unit: it never left on while the frequency, DPS 20, dropped to 0 Hz between
        runs), so the frequency wins whenever the device reports one (0.11.0 fix). Without a
        frequency the climate definition's compressor DPS is used; None when neither is known.
        """
        frequency = self.get_value("compressor_frequency")
        if (
            isinstance(frequency, int | float)
            and not isinstance(frequency, bool)
            and math.isfinite(frequency)
        ):
            return frequency > 0
        climate = self.profile.climate
        if climate is None or climate.compressor_dp is None:
            return None
        return parse_bool(self.dps.get(climate.compressor_dp))

    @property
    def compressor_dps(self) -> frozenset[int]:
        """DPS whose change can change :meth:`compressor_running`."""
        dps: set[int] = set()
        if (frequency := self.profile.find("compressor_frequency")) is not None:
            dps.add(frequency.dp)
        if self.profile.climate is not None and self.profile.climate.compressor_dp is not None:
            dps.add(self.profile.climate.compressor_dp)
        return frozenset(dps)

    def has_dp(self, dp: int) -> bool:
        """Whether entities for this DPS should be created on this device."""
        if not self.profile.only_present_dps or self.present_dps is None:
            return True
        return dp in self.present_dps

    def interval_energy_total(self, key: str) -> float | None:
        """Return an accumulated interval-energy total in kWh.

        ``profile.energy_total_key`` returns the sum of all accumulators.
        """
        if key == self.profile.energy_total_key and self._energy:
            return round(sum(acc.total for acc in self._energy.values()), 6)
        acc = self._energy.get(key)
        return acc.total if acc is not None else None

    def interval_power(self, key: str, now: datetime | None = None) -> float | None:
        """Average power (W) of the latest counted interval of an accumulator.

        ``profile.energy_total_key`` returns the sum over all accumulators. None until a
        first interval was counted; 0 W when the latest one is older than 20 minutes.
        """
        keys = list(self._energy) if key == self.profile.energy_total_key else [key]
        now = now or dt_util.utcnow()
        total: float | None = None
        for acc_key in keys:
            if (last := self._interval_last.get(acc_key)) is None:
                continue
            kwh, counted_at = last
            minutes = self._energy[acc_key].interval_seconds / 60
            power = 0.0 if now - counted_at > INTERVAL_POWER_STALE else kwh * 60_000 / minutes
            total = (total or 0.0) + power
        return round(total, 1) if total is not None else None

    @callback
    def async_fire_event(self, event_type: str, tokens: Mapping[str, Any]) -> None:
        """Fire ``adlar_heatpump_event`` (type = Homey trigger id, tokens flattened)."""
        device = dr.async_get(self.hass).async_get_device_by_identifier(
            (DOMAIN, self.device_id), self.config_entry.entry_id
        )
        data: dict[str, Any] = {
            **{k: v for k, v in tokens.items() if k not in ("type", "device_id", "entry_id")},
            "device_id": device.id if device else None,
            "entry_id": self.config_entry.entry_id,
            "type": event_type,
        }
        _LOGGER.debug("Event %s: %s", event_type, data)
        self.hass.bus.async_fire(EVENT_ADLAR, data)

    @callback
    def async_add_dps_listener(self, listener: DpsListener) -> CALLBACK_TYPE:
        """Subscribe to every DPS message; returns an unsubscribe callback."""
        self._dps_listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._dps_listeners:
                self._dps_listeners.remove(listener)

        return _remove

    @property
    def device_info(self) -> DeviceInfo:
        """Device registry info shared by all entities."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_id)},
            manufacturer=MANUFACTURER,
            model=self.profile.model,
            name=self.config_entry.title,
            sw_version=self._firmware,
        )

    async def async_write_values(self, values: Mapping[str, Any]) -> None:
        """Validate, encode and write values keyed by profile DPS key."""
        raw: dict[int, Any] = {}
        for key, value in values.items():
            defn = self.profile.get(key)
            try:
                raw[defn.dp] = encode(defn, value, self.dps.get(defn.dp))
            except DpsValueError as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key=err.translation_key,
                    translation_placeholders=err.placeholders,
                ) from err
        await self.async_write_raw(raw)

    async def async_write_raw(self, values: Mapping[int, Any]) -> None:
        """Send raw DPS values, then apply them optimistically until the device confirms."""
        if not values:
            return
        if not self.client.connected:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="device_unavailable"
            )
        try:
            await self.client.async_set_dps(values)
        except TuyaClientError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="write_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._apply(dict(values), full=False, optimistic=True)

    async def async_start(self) -> None:
        """Start the push connection (after the first refresh succeeded)."""
        await self.client.async_start()

    async def async_stop(self) -> None:
        """Stop the connection and flush persisted state."""
        await self.client.async_stop()
        if self._power_expiry is not None:
            self._power_expiry()
            self._power_expiry = None
        if self._energy:
            await self._energy_store.async_save(self._energy_data())

    # ---------------------------------------------------------------- refresh

    async def _async_setup(self) -> None:
        """Load persisted interval-energy totals before the first refresh."""
        if not self._energy:
            return
        stored = await self._energy_store.async_load()
        if not stored:
            return
        for energy in self.profile.interval_energy:
            if isinstance(data := stored.get(energy.key), Mapping):
                self._energy[energy.key] = IntervalEnergyAccumulator.from_dict(
                    data, energy.interval_minutes
                )

    async def _async_update_data(self) -> dict[int, Any]:
        """Full status query (first refresh and manual refresh)."""
        try:
            dps = await self.client.async_fetch_status()
        except TuyaClientError as err:
            if err.kind is TuyaErrorKind.KEY_OR_VERSION:
                self._create_key_issue()
                raise UpdateFailed(
                    translation_domain=DOMAIN, translation_key="invalid_key"
                ) from err
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id)
        if self.present_dps is None:
            self.present_dps = frozenset(dps)
        return self._merge(dps, full=True, optimistic=False)

    # ---------------------------------------------------------------- internals

    @property
    def _issue_id(self) -> str:
        return f"{ISSUE_INVALID_KEY}_{self.config_entry.entry_id}"

    @callback
    def _handle_client_dps(self, dps: dict[int, Any], full: bool) -> None:
        self._apply(dps, full=full, optimistic=False)

    @callback
    def _apply(self, dps: dict[int, Any], *, full: bool, optimistic: bool) -> None:
        old = self.data or {}
        notify = any(old.get(dp, _MISSING) != value for dp, value in dps.items())
        new = self._merge(dps, full=full, optimistic=optimistic)
        notify = notify or self._last_energy_counted or not self.last_update_success
        if notify:
            self.async_set_updated_data(new)
        else:
            self.data = new

    @callback
    def _merge(self, dps: dict[int, Any], *, full: bool, optimistic: bool) -> dict[int, Any]:
        """Merge a message into the state, run side effects and notify DPS listeners."""
        now = dt_util.utcnow()
        old = self.data or {}
        changed = {dp: v for dp, v in dps.items() if old.get(dp, _MISSING) != v}
        new = {**old, **dps}
        self._last_energy_counted = False
        counted: dict[str, float] = {}
        if not optimistic:
            counted = self._update_energy(dps, now, full=full)
            self._update_firmware(new)
        update = DpsUpdate(
            received=dps,
            changed=changed,
            state=new,
            full=full,
            optimistic=optimistic,
            timestamp=now,
            counted_energy=counted,
        )
        # Listeners read through get_value()/get_raw(); they must see the merged state.
        self.data = new
        for listener in list(self._dps_listeners):
            try:
                listener(update)
            except Exception:
                _LOGGER.exception("Error in DPS listener %s", listener)
        return new

    @callback
    def _update_energy(
        self, dps: Mapping[int, Any], now: datetime, *, full: bool
    ) -> dict[str, float]:
        """Accumulate interval DPS; return the deltas (kWh) counted from this message."""
        counted: dict[str, float] = {}
        for energy in self.profile.interval_energy:
            if energy.dp not in dps:
                continue
            value = scale_number(dps[energy.dp], energy.scale)
            if value is None:
                continue
            if self._energy[energy.key].update(float(value), now, full=full):
                counted[energy.key] = float(value)
                self._interval_last[energy.key] = (float(value), now)
        if counted:
            self._last_energy_counted = True
            self._energy_store.async_delay_save(self._energy_data, ENERGY_SAVE_DELAY)
            self._schedule_power_expiry()
        elif self._energy and any(e.dp in dps for e in self.profile.interval_energy):
            # seeding a first value also needs persisting
            self._energy_store.async_delay_save(self._energy_data, ENERGY_SAVE_DELAY)
        return counted

    @callback
    def _schedule_power_expiry(self) -> None:
        """Re-render the interval power entities once the latest interval went stale."""
        if self._power_expiry is not None:
            self._power_expiry()

        @callback
        def _expired(_now: datetime) -> None:
            self._power_expiry = None
            self.async_update_listeners()

        self._power_expiry = async_call_later(
            self.hass, INTERVAL_POWER_STALE.total_seconds() + 1, _expired
        )

    def _energy_data(self) -> dict[str, Any]:
        return {key: acc.to_dict() for key, acc in self._energy.items()}

    @callback
    def _update_firmware(self, state: Mapping[int, Any]) -> None:
        key = self.profile.firmware_key
        if key is None:
            return
        defn = self.profile.get(key)
        firmware = decode(defn, state.get(defn.dp))
        if firmware is None or firmware == self._firmware:
            return
        self._firmware = firmware
        registry = dr.async_get(self.hass)
        if device := registry.async_get_device_by_identifier(
            (DOMAIN, self.device_id), self.config_entry.entry_id
        ):
            registry.async_update_device(device.id, sw_version=firmware)

    @callback
    def _handle_connection(self, connected: bool, error: TuyaClientError | None) -> None:
        if connected:
            ir.async_delete_issue(self.hass, DOMAIN, self._issue_id)
            return
        if (
            error is not None
            and error.kind is TuyaErrorKind.KEY_OR_VERSION
            and self.client.key_failures >= KEY_ERROR_ISSUE_THRESHOLD
        ):
            self._create_key_issue()
        self.async_set_update_error(
            UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="connection_lost",
                translation_placeholders={"error": str(error) if error else ""},
            )
        )

    @callback
    def _create_key_issue(self) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id,
            is_fixable=False,
            is_persistent=False,
            config_entry_id=self.config_entry.entry_id,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_INVALID_KEY,
            translation_placeholders={
                "name": self.config_entry.title,
                "host": self.client.host,
                "version": self.client.version,
            },
        )


def energy_def(profile: Profile, key: str) -> IntervalEnergyDef | None:
    """Return the interval-energy definition with this key."""
    return next((e for e in profile.interval_energy if e.key == key), None)
