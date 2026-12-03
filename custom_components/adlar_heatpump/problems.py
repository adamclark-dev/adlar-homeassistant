"""Repair issues and fault events derived from the device state.

Fjord profiles (Fjord Pro Technical Manual, chapter 15):

* ``electric_only_heating`` (warning, fixable in ``repairs.py``): the unit is on and the
  electric heater is enabled while the heat pump (compressor) is disabled, continuously for
  30 minutes. Removed as soon as that ends.
* ``compressor_protection`` (error): the compressor stopped to protect itself (DPS 114 =
  ``lp`` / ``hp`` / ``temp``). One issue id per entry; the translation key carries the reason
  and its advice (``compressor_protection_lp`` / ``_hp`` / ``_temp``). Also fires ``fault_detected`` (``source: compressor``) when the
  state is entered at runtime. Removed when the compressor leaves those states.
* ``fault_detected`` when the controller's error log (DPS 155) changes to a fault at runtime;
  never for the first value seen after (re)connecting.

Aurora: ``device_fault`` (error) while the fault code (DPS 15) is not 0.

All issues of an entry are removed when the entry unloads.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    ISSUE_COMPRESSOR_PROTECTION,
    ISSUE_DEVICE_FAULT,
    ISSUE_ELECTRIC_ONLY,
)
from .profiles.fjord import COMPRESSOR_PROTECTION_STATES, FAULT_NONE

if TYPE_CHECKING:
    from . import AdlarConfigEntry
    from .coordinator import AdlarCoordinator, DpsUpdate

_LOGGER = logging.getLogger(__name__)

ELECTRIC_ONLY_DELAY = timedelta(minutes=30)
EVENT_FAULT_DETECTED = "fault_detected"


def issue_id(key: str, entry_id: str) -> str:
    """Issue id of a repair issue of one config entry."""
    return f"{key}_{entry_id}"


class ProblemMonitor:
    """Raises and clears the repair issues of one heat pump."""

    def __init__(
        self, hass: HomeAssistant, entry: AdlarConfigEntry, coordinator: AdlarCoordinator
    ) -> None:
        """Decide which checks apply to the profile."""
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        profile = coordinator.profile
        has = coordinator.has_dp

        def _defn_dp(key: str) -> int | None:
            defn = profile.find(key)
            return defn.dp if defn is not None and has(defn.dp) else None

        self._check_electric_only = all(
            _defn_dp(key) is not None
            for key in ("power", "heat_pump_enabled", "electric_heater_enabled")
        )
        self._compressor_dp = _defn_dp("compressor_state")
        fault = profile.find("fault")
        fault_dp = fault.dp if fault is not None and has(fault.dp) else None
        # Fjord: DPS 155 error log (translation "last_fault"); Aurora: DPS 15 live fault code
        self._fault_log_dp = fault_dp if fault is not None and fault.tkey == "last_fault" else None
        self._device_fault_dp = fault_dp if fault is not None and fault.tkey == "fault" else None

        self._labels: dict[str, str] = {}
        self._unsubs: list[CALLBACK_TYPE] = []
        self._electric_timer: CALLBACK_TYPE | None = None
        self._electric_since: datetime | None = None
        self._protection: str | None = None
        self._fault_log: Any = None
        self._device_fault: Any = None
        self._raised: set[str] = set()
        self._was_connected = coordinator.connected

    # ------------------------------------------------------------------ lifecycle

    async def async_start(self) -> None:
        """Load the labels, evaluate the current state and subscribe to updates."""
        language = self.hass.config.language
        # labels of the fault_detected event messages (English fallback is built in)
        self._labels = await async_get_translations(self.hass, language, "entity", {DOMAIN})
        self._evaluate(self.coordinator.dps, initial=True)
        self._unsubs.append(self.coordinator.async_add_dps_listener(self._on_dps))
        self._unsubs.append(self.coordinator.async_add_listener(self._on_coordinator_update))

    @callback
    def async_stop(self) -> None:
        """Unsubscribe and remove all issues of this entry."""
        while self._unsubs:
            self._unsubs.pop()()
        self._cancel_electric_timer()
        for key in list(self._raised):
            self._delete(key)

    # ------------------------------------------------------------------ updates

    @callback
    def _on_coordinator_update(self) -> None:
        connected = self.coordinator.connected
        if not connected and self._was_connected:
            # the first error-log value after reconnecting is a baseline, not an event
            self._fault_log = None
        self._was_connected = connected

    @callback
    def _on_dps(self, update: DpsUpdate) -> None:
        self._evaluate(update.received, initial=False, optimistic=update.optimistic)

    @callback
    def _evaluate(
        self, received: Mapping[int, Any], *, initial: bool, optimistic: bool = False
    ) -> None:
        if optimistic:
            # only what the device reports counts (e.g. the fix flow waits for its echo)
            return
        if self._check_electric_only:
            self._evaluate_electric_only()
        if self._compressor_dp is not None and self._compressor_dp in received:
            self._evaluate_compressor(initial=initial)
        if self._fault_log_dp is not None and self._fault_log_dp in received:
            self._evaluate_fault_log(received[self._fault_log_dp])
        if self._device_fault_dp is not None and self._device_fault_dp in received:
            self._evaluate_device_fault()

    # ---- electric heater only

    def _electric_only(self) -> bool:
        get = self.coordinator.get_value
        return (
            get("power") is True
            and get("electric_heater_enabled") is True
            and get("heat_pump_enabled") is False
        )

    @callback
    def _evaluate_electric_only(self) -> None:
        if not self._electric_only():
            self._electric_since = None
            self._cancel_electric_timer()
            self._delete(ISSUE_ELECTRIC_ONLY)
            return
        if self._electric_since is not None:
            return
        self._electric_since = dt_util.utcnow()
        self._electric_timer = async_call_later(
            self.hass, ELECTRIC_ONLY_DELAY.total_seconds(), self._electric_only_elapsed
        )

    @callback
    def _electric_only_elapsed(self, _now: datetime) -> None:
        self._electric_timer = None
        if not self._electric_only():
            self._electric_since = None
            return
        self._create(
            ISSUE_ELECTRIC_ONLY,
            severity=ir.IssueSeverity.WARNING,
            fixable=True,
            placeholders={},
        )

    @callback
    def _cancel_electric_timer(self) -> None:
        if self._electric_timer is not None:
            self._electric_timer()
            self._electric_timer = None

    # ---- compressor protection (DPS 114)

    @callback
    def _evaluate_compressor(self, *, initial: bool) -> None:
        state = self.coordinator.get_value("compressor_state")
        if state in COMPRESSOR_PROTECTION_STATES:
            if state == self._protection:
                return
            self._protection = state
            label = self._label(f"entity.sensor.compressor_state.state.{state}", state)
            self._create(
                ISSUE_COMPRESSOR_PROTECTION,
                severity=ir.IssueSeverity.ERROR,
                placeholders={},
                translation_key=f"{ISSUE_COMPRESSOR_PROTECTION}_{state}",
            )
            if not initial:
                self.coordinator.async_fire_event(
                    EVENT_FAULT_DETECTED,
                    {"code": state, "message": label, "source": "compressor"},
                )
        elif state is not None and self._protection is not None:
            self._protection = None
            self._delete(ISSUE_COMPRESSOR_PROTECTION)

    # ---- error log (DPS 155)

    @callback
    def _evaluate_fault_log(self, raw: Any) -> None:
        if raw is None:
            return
        previous, self._fault_log = self._fault_log, raw
        if previous is None or raw == previous or raw in (FAULT_NONE, ""):
            return
        option = self.coordinator.get_value("fault")
        message = self._label(f"entity.sensor.last_fault.state.{option}", str(raw))
        self.coordinator.async_fire_event(EVENT_FAULT_DETECTED, {"code": raw, "message": message})

    # ---- Aurora fault code (DPS 15)

    @callback
    def _evaluate_device_fault(self) -> None:
        raw = self.coordinator.get_raw(self._device_fault_dp or 0)
        code = raw if isinstance(raw, int) and not isinstance(raw, bool) else None
        if code is None and isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            code = int(raw)
        if not code:
            self._device_fault = None
            self._delete(ISSUE_DEVICE_FAULT)
            return
        if code == self._device_fault:
            return
        self._device_fault = code
        option = self.coordinator.get_value("fault")
        self._create(
            ISSUE_DEVICE_FAULT,
            severity=ir.IssueSeverity.ERROR,
            placeholders={
                "code": str(code),
                "fault": self._label(f"entity.sensor.fault.state.{option}", str(code)),
            },
        )

    # ------------------------------------------------------------------ helpers

    def _label(self, key: str, default: str) -> str:
        return self._labels.get(f"component.{DOMAIN}.{key}", default)

    @callback
    def _create(
        self,
        key: str,
        *,
        severity: ir.IssueSeverity,
        placeholders: dict[str, str],
        fixable: bool = False,
        translation_key: str | None = None,
    ) -> None:
        entry = self.entry
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id(key, entry.entry_id),
            is_fixable=fixable,
            is_persistent=False,
            config_entry_id=entry.entry_id,
            severity=severity,
            translation_key=translation_key or key,
            translation_placeholders={"name": entry.title, **placeholders},
            data={"entry_id": entry.entry_id},
        )
        self._raised.add(key)
        _LOGGER.debug("Repair issue %s raised for %s", key, entry.title)

    @callback
    def _delete(self, key: str) -> None:
        if key in self._raised:
            self._raised.discard(key)
            ir.async_delete_issue(self.hass, DOMAIN, issue_id(key, self.entry.entry_id))
