"""Heating hub manager: runs the pure ``core/hub`` logic for one Aurora config entry.

The hub owns the room configuration (Store ``adlar_heatpump.<entry_id>.hub``), watches the
rooms' TRVs, temperature sensors, valve entities and window sensors, writes the TRVs
(``climate.set_temperature`` / ``climate.set_hvac_mode``), switches the heat pump's space
heating on/off and feeds the adaptive control.

Control precedence (one writer per output, never two competing ones):

1. **TRVs** are written only by the hub (while it is enabled). A manual TRV change is
   overwritten at the next evaluation; change the room's climate entity instead.
2. **Heat pump setpoint (DPS 4)** is written only by adaptive control
   (``SmartManager._async_apply_recommendation``, needs *Adaptive control* and *Apply adaptive
   setpoint* on). While the hub is enabled, has rooms and ``flow_control`` is not ``off``, it is
   an *input* of adaptive control (:meth:`SmartManager.set_hub_input`):

   * the weighted room temperature and weighted room target replace the indoor temperature
     source and the *Desired indoor temperature* number;
   * ``valve_led``: the valve-led flow adjustment (±3 °C) is added in the adaptive cycle like
     the wind correction; ``deficit``: no adjustment, the adaptive PI works on the weighted
     room deficit.

   Without adaptive control applying its setpoint, the hub's flow adjustment is computed and
   shown but not applied (warning ``adaptive_control_off``). With no heated room that has a
   temperature, adaptive control falls back to its configured indoor source.
3. **Heat pump on/off**: only the hub switches space heating off (ran ``min_run`` and, since
   0.12.1 by default, every room warm by ``heat_off_margin_c`` for ``heat_off_delay_min`` or
   warm outside; with ``heat_off_when_satisfied`` as soon as no room calls for heat with all
   room temperatures known: :func:`..core.hub.flow.heat_request`) and on again (only when the
   hub switched it off, after ``min_off``), through the same mode composition as the climate entity, so a hot water
   part of the mode is kept. A unit that is cooling, or that the user switched off, is not
   switched on. Disabling the hub (or ``flow_control = off``) switches heating back on if the
   hub had switched it off (after ``min_off``, like every hub switch). Removing the
   integration switches heating back on if the hub had switched it off
   (:func:`.async_restore_heating_on_removal`).

Room targets (0.7.0): schedules, presence, holiday and overrides are resolved by
:func:`..core.hub.room.evaluate_room` (precedence in that module). Schedules use the Home
Assistant time zone. Status pushes carry ``config_version`` (bumped on every configuration
change) so the panel can re-fetch the configuration. Stopping the hub closes the status
subscriptions (an event ``{"closed": true, "reason": "hub_stopped"}``, then an error result).

Learning, pre-heat and prices (0.8.0): every evaluation feeds the room's heat-up episodes
(:mod:`..core.hub.learning`) with the room temperature, its target without price adjustment and
the outdoor temperature (the smart manager's fresh external outdoor source, else the heat pump's
ambient sensor). Auto rooms pre-heat towards a comfort period (:mod:`..core.hub.preheat`) with
the learned rate. Price levels come from the smart manager's hourly prices (the data behind the
cheap-hours sensor, :func:`..core.hub.price.classify_hours`); without prices the price-aware
feature is inactive (warning ``no_price_data`` while it is enabled). Learned samples and the
pre-heat accuracy log are persisted with the room runtime (Store v3).

Rooms from areas (0.9.0): with ``auto_rooms`` on, every Home Assistant area with a radiator
valve becomes a room that follows the area (:mod:`..core.hub.areas`). The sync runs on start,
when ``auto_rooms`` is switched on, on ``areas/sync`` and (debounced, ``AREA_SYNC_DELAY``) after
area / device / entity registry changes. Deleting a room linked to an area marks the area
*Don't manage* (``excluded_areas``) so the sync does not create it again. The area snapshot of
the last sync is cached for the status ``areas`` list. Store v4.

Water heaters (0.9.0): the status lists every other loaded entry of this integration whose
profile is a water heater without space heating (Fjord) as ``water_heaters``, read only (until
0.13.0 the hub never wrote to them; see the hot water schedule below). Their coordinators and
smart managers push status updates; the subscriptions follow those entries being loaded and
unloaded (``SIGNAL_CONFIG_ENTRY_CHANGED``).

0.9.1: area rooms only take climate entities that look like radiator valves
(:func:`..core.hub.areas.looks_like_trv`). A TRV whose writes fail backs off (1, 2, 4, ...
up to 30 minutes, :class:`..core.hub.trv.TrvBackoff`; reset on success or when it reports a new
HVAC mode / setpoint) with warning ``trv_not_responding``; only the first failure is logged as
a warning. Warning ``heating_curve_active`` while adaptive control applies its setpoint but the
heat pump's own heating curve (DPS 13) is on and overrides it.

0.10.0, TRV external sensor (:mod:`..core.hub.external`): in a room with ``trv_external_sensor:
auto``, a fresh temperature sensor of its own (not one on a TRV) and mode other than off, every
TRV with an external-sensor number (Sonoff TRVZB on ZHA / Zigbee2MQTT) gets the room temperature
written (>= 0.2 °C change or every 30 min, not while the window is open) and is switched to its
external sensor; while it is, its setpoint is the room target (no compensation). A stale or
unavailable sensor, room off / deleted, ``off``, hub disabled or unload switch it back to its
internal sensor (best effort) and compensation resumes. Writes share the TRV back-off (keyed by
the value entity). Which TRVs the hub switched is persisted (``external_managed``).

0.10.0, compressor cycles (:mod:`..core.hub.cycling`): the heat pump's compressor state is
tracked on every coordinator update (``cycling`` status, *Compressor starts (24 h)* sensor,
:attr:`HubManager.cycling` for the weekly report). The cycle guard (``cycle_guard``) keeps space
heating off at the end of a run after three short runs while every room is comfortable, through
the same heat on/off path (``min_run`` / ``min_off`` apply), until a room is more than 0.3 °C
below its target, a room boosts / pre-heats or ``cycle_guard_max_off_min`` passed (flow reason
``cycle_guard``). Store v5.

0.11.0: the TRV back-off (failures, back-off end, start of the outage) is persisted (Store v6):
after a restart during an outage the next failure continues the count and is logged at debug
level; only an outage that starts after a successful write logs the warning again. Warning
``trv_not_responding`` carries ``since`` (start of the outage) and, when known, ``last_seen``
with ``last_seen_kind``: ``last_seen`` from a *last seen* timestamp sensor of the TRV's device
(Zigbee2MQTT ``sensor.*_last_seen``), else ``last_report``, the TRV climate entity's
``last_reported`` (ZHA keeps its last-seen time in its gateway, which has no public API).

0.12.0, load shifting: price levels come from the smart manager's ``price_slots`` at the price
source's native resolution (Octopus half-hour rates; hourly ``hour_prices`` when a source has
no slots), so a 23:30 off-peak start is cheap from 23:30, not for the whole 23:00 hour
(:class:`..core.hub.price.PriceTimeline`). The cheap-hour boost goes up to 2 °C, the opt-in
comfort dip (``price_comfort_dip_c``) lowers comfort rooms in expensive hours, and the weighted
price adjustment is sent to adaptive control as ``HubInput.price_shift_c`` (a target shift: no
integral wind-up). Octopus Intelligent dispatch (``dispatch_entity``: auto = the single
``octopus_energy`` ``binary_sensor.*_intelligent_dispatching``, ``none``, or an entity id):
while it is ``on`` the price level is ``cheap`` (source ``dispatch``) and its planned
dispatches count as cheap for pre-heat (:mod:`..core.hub.dispatch`). Store v7.

0.12.1: heating stays on at low power instead of on/off thermostat control (see 3. above). The
outdoor temperature of the heat-off rule is the one the learning uses (smart manager source,
else the heat pump's ambient sensor). Events ``hub_heat_off`` carry the reason (``rooms_warm``,
``rooms_off``, ``outdoor_warm``, ``satisfied``, ``cycle_guard``); the flow status adds
``heat_off_rule``, ``warm_since``, ``heat_off_by_hub`` and ``heat_off_reason``.

0.13.0: TRV strategy ``limiter`` (:func:`..core.hub.trv.trv_limiter_offset`): heating rooms get
the regulate setpoint + ``trv_limiter_offset_c`` so the valves stay open (room status
``trv_strategy``). A dispatch counts as cheap only when it is not a bump / boost charge and the
charging entity (``dispatch_charging_entity``; auto = the single ``battery_charging`` binary
sensor, Tesla Wall Connector first) is on (price status ``dispatch_ignored_reason``,
``charging_entity``). Hot water schedule (``dhw_schedule = cheap``, :mod:`..core.hub.dhw`): the
hub heats every Fjord in ``water_heaters`` in cheap periods (written through the Fjord's
coordinator, like its own entities, only at transitions; a user change is respected until the
next one) and reports it as ``water_heaters[].schedule``; with the schedule off, the hub
disabled or unloaded the Fjord is left as it is. The runtime is persisted (``dhw``; no Store
version change).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
import logging
import re
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ATTR_HVAC_MODES,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
)
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_FRIENDLY_NAME,
    ATTR_TEMPERATURE,
    EVENT_HOMEASSISTANT_STOP,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
    UnitOfTemperature,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from ..const import DOMAIN
from ..core.hub.areas import (
    AreaDevices,
    AreaEntity,
    AreaSyncResult,
    apply_area,
    area_snapshot,
    sync_rooms,
)
from ..core.hub.cycling import (
    CompressorCycles,
    CycleGuard,
    guard_may_engage,
    guard_release_reason,
)
from ..core.hub.demand import (
    DemandResult,
    house_demand,
    weighted_indoor,
    weighted_price_shift,
)
from ..core.hub.dhw import (
    KEY_HEAT_PUMP,
    KEY_HEATER,
    KEY_HEATER_SETPOINT,
    KEY_SETPOINT,
    DhwDevice,
    DhwPlan,
    DhwRuntime,
    DhwSettings,
    plan_dhw,
)
from ..core.hub.dispatch import (
    CHARGING_DEVICE_CLASS,
    DISPATCH_AUTO,
    DISPATCH_SUFFIX,
    evaluate_dispatch,
    is_dispatch_entity,
    pick_charging_entity,
    pick_dispatch_entity,
)
from ..core.hub.errors import HubValidationError
from ..core.hub.external import (
    ExternalEntities,
    ExternalInfo,
    ExternalPlan,
    ExternalRuntime,
    mode_from_state,
    pick_external_entities,
    plan_external,
    read_options,
    select_option,
)
from ..core.hub.flow import (
    OFF_REASONS,
    FlowState,
    flow_step,
    heat_request,
    heat_wait_reason,
)
from ..core.hub.learning import RateEstimate, RoomLearning
from ..core.hub.model import Holiday, HubConfig, HubSettings, Room, migrate_stored
from ..core.hub.override import Override, make_override, override_until
from ..core.hub.preheat import (
    AccuracyEntry,
    AccuracyLog,
    PreheatState,
    needed_minutes,
    preheat_start_ms,
)
from ..core.hub.presence import PresenceState, anyone_home
from ..core.hub.price import (
    CHEAP,
    SOURCE_DISPATCH,
    LevelSlot,
    PriceTimeline,
    classify_slots,
    hour_slots,
)
from ..core.hub.room import RoomState, WindowState, evaluate_room, room_temperature
from ..core.hub.schedule import next_change, scheduled_mode
from ..core.hub.trv import (
    VALVE_ATTRIBUTES,
    TrvBackoff,
    TrvCommand,
    TrvInfo,
    backoff_delay_ms,
    parse_pct,
    plan_trv,
    trv_limiter_offset,
    trv_reported_change,
    valve_entity_rank,
    valve_from_attributes,
)
from ..core.util.jscompat import js_round_to
from ..entity import async_write_mode, mode_state
from ..smart.const import SOURCE_INDOOR
from ..smart.manager import HubInput
from ..smart.sources import read_state, reported_ms
from .const import (
    AREA_SYNC_DELAY,
    CONFLICT_NAMES,
    CONFLICT_PLATFORMS,
    EVALUATE_DELAY,
    EVENT_HUB_HEAT_OFF,
    EVENT_HUB_HEAT_ON,
    FIRST_EVALUATE_DELAY,
    HOUSE_ENTITY_KEYS,
    HUB_SAVE_DELAY,
    HUB_STORE_VERSION,
    ROOM_ENTITY_KINDS,
    SENSOR_STALE_MS,
    SOMEONE_HOME_KEY,
    TICK_INTERVAL,
    TRV_WRITE_TIMEOUT,
    WATER_HEATER_ENTITY_KEYS,
    hub_store_key,
    room_device_identifier,
    room_unique_id,
)

if TYPE_CHECKING:
    from .. import AdlarConfigEntry
    from ..coordinator import AdlarCoordinator
    from ..smart.manager import SmartManager

_LOGGER = logging.getLogger(__name__)

HEATING_SPACES = frozenset({"heat", "floor_heat"})


def _now_ms() -> float:
    return dt_util.utcnow().timestamp() * 1000


def trv_last_seen(hass: HomeAssistant, entity_id: str) -> tuple[str | None, str | None]:
    """(ISO time, kind) a TRV was last heard of; kind ``last_seen`` or ``last_report``.

    A timestamp sensor named *last seen* on the TRV's device (Zigbee2MQTT) is the radio's own
    last contact; otherwise the climate entity's ``last_reported`` (its state was last written
    by its integration, also when unchanged) is the best public signal.
    """
    registry = er.async_get(hass)
    entry = registry.async_get(entity_id)
    if entry is not None and entry.device_id is not None:
        for other in er.async_entries_for_device(registry, entry.device_id):
            if other.domain != "sensor" or other.disabled_by is not None:
                continue
            if not (
                other.entity_id.endswith("_last_seen")
                or other.translation_key == "last_seen"
                or (other.original_name or "").lower() == "last seen"
            ):
                continue
            state = hass.states.get(other.entity_id)
            parsed = dt_util.parse_datetime(state.state) if state is not None else None
            if parsed is not None:
                return dt_util.as_utc(parsed).isoformat(), "last_seen"
    state = hass.states.get(entity_id)
    if state is None:
        return None, None
    return state.last_reported.isoformat(), "last_report"


def iso_from_ms(value: float | None) -> str | None:
    """ISO 8601 UTC timestamp (status payloads), None for None / 0."""
    if not value:
        return None
    return datetime.fromtimestamp(value / 1000, tz=UTC).isoformat()


def accuracy_status(entry: AccuracyEntry) -> dict[str, Any]:
    """``{change_at, reached_at, minutes_late}`` of a pre-heat accuracy entry (ISO times)."""
    return {
        "change_at": iso_from_ms(entry.change_ms),
        "reached_at": iso_from_ms(entry.reached_ms),
        "minutes_late": int(entry.minutes_late) if entry.minutes_late is not None else None,
    }


@dataclass(slots=True, frozen=True)
class _RoomInputs:
    """Per-evaluation inputs of a room besides its runtime state."""

    temperature: float | None
    boost_active: bool
    valve_pct: float | None
    house_away: bool
    holiday_temp: float | None


def _datetime_ms(value: datetime) -> float:
    return value.timestamp() * 1000


def _float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except TypeError, ValueError:
        return None


class HubStore(Store[dict[str, Any]]):
    """Hub Store with the migrations of :func:`..core.hub.model.migrate_stored` (v1 -> v7)."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: dict[str, Any]
    ) -> dict[str, Any]:
        return migrate_stored(old_major_version, old_data)


@dataclass(slots=True)
class RoomRuntime:
    """Runtime state of one room (boost, override and last modes are persisted).

    ``last_on_mode`` is the last mode other than off (auto / comfort / eco, used by turn on),
    ``last_manual_mode`` the last comfort / eco (used by HVAC mode *heat*).
    ``scheduled`` / ``next_change`` are the schedule's mode and next change (auto rooms).
    ``learning`` (samples persisted) and ``accuracy`` (entries persisted) are the learned
    heat-up rate and the pre-heat accuracy log, ``delta_t`` the latest indoor - outdoor difference.
    """

    window: WindowState = field(default_factory=WindowState)
    calling: bool = False
    boost_until_ms: float = 0
    last_on_mode: str = "comfort"
    last_manual_mode: str = "comfort"
    override: Override | None = None
    state: RoomState | None = None
    scheduled: str | None = None
    next_change: tuple[float, str] | None = None
    learning: RoomLearning = field(default_factory=RoomLearning)
    preheat: PreheatState = field(default_factory=PreheatState)
    accuracy: AccuracyLog = field(default_factory=AccuracyLog)
    delta_t: float | None = None

    def remember_mode(self, mode: str) -> None:
        """Track the last on / manual modes."""
        if mode != "off":
            self.last_on_mode = mode
        if mode in ("comfort", "eco"):
            self.last_manual_mode = mode


def find_valve_entity(hass: HomeAssistant, trv_entity_id: str) -> str | None:
    """Best same-device sensor / number reporting the valve opening of a TRV."""
    registry = er.async_get(hass)
    entry = registry.async_get(trv_entity_id)
    if entry is None or entry.device_id is None:
        return None
    best: tuple[int, str] | None = None
    for other in er.async_entries_for_device(registry, entry.device_id):
        if other.entity_id == trv_entity_id or other.disabled_by is not None:
            continue
        rank = valve_entity_rank(
            other.domain,
            (
                other.entity_id.split(".", 1)[1],
                other.unique_id,
                other.original_name or "",
                other.translation_key or "",
            ),
        )
        if rank is not None and (best is None or (rank, other.entity_id) < best):
            best = (rank, other.entity_id)
    return best[1] if best else None


def find_external_entities(hass: HomeAssistant, trv_entity_id: str) -> ExternalEntities | None:
    """Same-device external-sensor entities of a TRV (None when it has no value number)."""
    registry = er.async_get(hass)
    entry = registry.async_get(trv_entity_id)
    if entry is None or entry.device_id is None:
        return None
    return pick_external_entities(
        [
            (
                other.entity_id,
                other.domain,
                (
                    other.entity_id.split(".", 1)[1],
                    other.unique_id,
                    other.original_name or "",
                    other.translation_key or "",
                ),
            )
            for other in er.async_entries_for_device(registry, entry.device_id)
            if other.entity_id != trv_entity_id and other.disabled_by is None
        ]
    )


def conflict_name(hass: HomeAssistant, trv_entity_id: str) -> str | None:
    """Display name of another integration controlling this TRV (``TrvStatus.conflict``)."""
    platform = detect_conflict(hass, trv_entity_id)
    return CONFLICT_NAMES.get(platform, platform) if platform is not None else None


def detect_conflict(hass: HomeAssistant, trv_entity_id: str) -> str | None:
    """Platform of another controller of this TRV (Better Thermostat / RoomMind), best effort."""
    registry = er.async_get(hass)
    entry = registry.async_get(trv_entity_id)
    if entry is not None:
        if entry.platform in CONFLICT_PLATFORMS:
            return entry.platform
        if entry.device_id is not None:
            for other in er.async_entries_for_device(registry, entry.device_id):
                if other.domain == CLIMATE_DOMAIN and other.platform in CONFLICT_PLATFORMS:
                    return other.platform
    pattern = re.compile(re.escape(trv_entity_id) + r"(?![a-z0-9_])")
    for domain in CONFLICT_PLATFORMS:
        for config_entry in hass.config_entries.async_entries(domain):
            if pattern.search(repr(dict(config_entry.data))) or pattern.search(
                repr(dict(config_entry.options))
            ):
                return domain
    return None


def _conflict_config_text(hass: HomeAssistant) -> str:
    """Return the data and options of every RoomMind / Better Thermostat entry."""
    return "\n".join(
        f"{dict(config_entry.data)!r}\n{dict(config_entry.options)!r}"
        for domain in CONFLICT_PLATFORMS
        for config_entry in hass.config_entries.async_entries(domain)
    )


class HubManager:
    """Owns the heating hub of one Aurora config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: AdlarConfigEntry,
        coordinator: AdlarCoordinator,
        smart: SmartManager | None,
    ) -> None:
        """Create an empty hub (the configuration is loaded in :meth:`async_start`)."""
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self.smart = smart
        self.config = HubConfig()
        self.flow = FlowState()
        self.rooms_rt: dict[str, RoomRuntime] = {}
        self.room_states: list[RoomState] = []
        self.demand = DemandResult(0, None)
        self.warnings: list[dict[str, str]] = []
        self._room_status: list[dict[str, Any]] = []
        self._trv_writes: dict[str, float] = {}
        self._trv_commands: dict[str, TrvCommand] = {}
        self._trv_backoff = TrvBackoff()  # failing TRV writes back off (1 .. 30 min)
        self._wait_reason: str | None = None
        self.price_level: str | None = None
        self.price_source: str | None = None  # "tariff" / "dispatch" (None without a level)
        self.price_until_ms: float | None = None  # end of the current level's run, if known
        self._dispatch_entity_id: str | None = None
        self._charging_entity_id: str | None = None  # 0.13.0: a dispatch needs it charging
        self.dispatch_ignored_reason: str | None = None  # "boost" / "not_charging"
        self._dhw: dict[str, DhwRuntime] = {}  # 0.13.0: hot water schedule per Fjord entry
        self._dhw_plans: dict[str, DhwPlan] = {}
        self._dhw_active = False
        self._store = HubStore(hass, HUB_STORE_VERSION, hub_store_key(entry.entry_id))
        self.presence = PresenceState()
        self.config_version = 0
        self._listeners: list[CALLBACK_TYPE] = []
        self._status_listeners: list[CALLBACK_TYPE] = []
        self._closers: list[CALLBACK_TYPE] = []
        self._presence_entity_added = False
        self._unsubs: list[CALLBACK_TYPE] = []
        self._track_unsub: CALLBACK_TYPE | None = None
        self._flow_unsub: CALLBACK_TYPE | None = None
        self._soon_unsub: CALLBACK_TYPE | None = None
        self._due_unsub: CALLBACK_TYPE | None = None
        self._stop_unsub: CALLBACK_TYPE | None = None
        self._area_unsub: CALLBACK_TYPE | None = None
        self._area_snapshot: dict[str, AreaDevices] = {}
        self._too_many_rooms = False
        self._water_unsubs: list[CALLBACK_TYPE] = []
        self._lock = asyncio.Lock()
        self._started = False
        self.cycles = CompressorCycles()
        self.guard = CycleGuard()
        self._external: dict[str, ExternalRuntime] = {}  # per TRV entity id
        self._external_status: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ properties

    @property
    def device_id(self) -> str:
        """Tuya device id of the heat pump (prefix of unique ids)."""
        return self.coordinator.device_id

    @callback
    def heat_pump_device_registry_id(self) -> str:
        """Device registry id of the heat pump (registered here if not yet, so rooms can link)."""
        device = dr.async_get(self.hass).async_get_or_create_from_info(
            config_entry_id=self.entry.entry_id, device_info=self.coordinator.device_info
        )
        return device.id

    @property
    def cycling(self) -> CompressorCycles | None:
        """Compressor cycle tracker (read only for other modules, e.g. the weekly report)."""
        return self.cycles

    @property
    def settings(self) -> HubSettings:
        """Current hub settings."""
        return self.config.settings

    @property
    def flow_active(self) -> bool:
        """The hub feeds adaptive control and switches heating (enabled, rooms, flow on)."""
        return (
            self.config.enabled and bool(self.config.rooms) and self.settings.flow_control != "off"
        )

    def room(self, room_id: str) -> Room | None:
        """Return a configured room by id."""
        return self.config.room(room_id)

    def runtime(self, room_id: str) -> RoomRuntime:
        """Runtime state of a room (created on demand)."""
        return self.rooms_rt.setdefault(room_id, RoomRuntime())

    def room_state(self, room_id: str) -> RoomState | None:
        """Latest evaluated state of a room."""
        rt = self.rooms_rt.get(room_id)
        return rt.state if rt else None

    def boost_active(self, room_id: str) -> bool:
        """Return whether the room's boost runs."""
        rt = self.rooms_rt.get(room_id)
        return rt is not None and rt.boost_until_ms > _now_ms()

    @property
    def time_zone(self) -> tzinfo:
        """House time zone (schedules are local wall-clock times)."""
        return dt_util.get_default_time_zone()

    @property
    def house_home(self) -> bool:
        """Presence: someone is home (always True without presence entities)."""
        return self.presence.home or not self.settings.presence_configured

    # ------------------------------------------------------------------ listeners

    @callback
    def async_add_listener(self, update_callback: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Entity update callback (hub state changed); returns the remover."""
        self._listeners.append(update_callback)
        return lambda: self._listeners.remove(update_callback)

    @callback
    def async_add_status_listener(self, update_callback: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Status subscription callback (also called on heat pump updates)."""
        self._status_listeners.append(update_callback)
        return lambda: self._status_listeners.remove(update_callback)

    @callback
    def async_add_closer(self, close_callback: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Register a callback run once when the hub stops; returns the remover."""
        self._closers.append(close_callback)

        def remove() -> None:
            if close_callback in self._closers:
                self._closers.remove(close_callback)

        return remove

    @callback
    def _notify(self) -> None:
        for update_callback in list(self._listeners):
            update_callback()
        self._notify_status()

    @callback
    def _notify_status(self) -> None:
        for update_callback in list(self._status_listeners):
            update_callback()

    # ------------------------------------------------------------------ persistence

    def _data_to_save(self) -> dict[str, Any]:
        return {
            "config": self.config.to_dict(),
            "flow": self.flow.to_dict(),
            "rooms": {
                room_id: {
                    "boost_until_ms": rt.boost_until_ms,
                    "last_on_mode": rt.last_on_mode,
                    "last_manual_mode": rt.last_manual_mode,
                    "override": rt.override.to_dict() if rt.override is not None else None,
                    "learning": rt.learning.to_dict(),
                    "accuracy": rt.accuracy.to_list(),
                }
                for room_id, rt in self.rooms_rt.items()
                if self.config.room(room_id) is not None
            },
            "cycles": self.cycles.to_dict(),
            "cycle_guard": self.guard.to_dict(),
            "external_managed": sorted(
                entity_id for entity_id, ext in self._external.items() if ext.managed
            ),
            "trv_backoff": self._trv_backoff.to_dict(),
            "dhw": {
                entry_id: rt.to_dict()
                for entry_id, rt in self._dhw.items()
                if self.hass.config_entries.async_get_entry(entry_id) is not None
            },
        }

    @callback
    def _schedule_save(self) -> None:
        self._store.async_delay_save(self._data_to_save, HUB_SAVE_DELAY)

    def _restore(self, data: Mapping[str, Any]) -> None:
        self.config = HubConfig.from_dict(data.get("config"))
        self.flow = FlowState.from_dict(data.get("flow"))
        self.cycles = CompressorCycles.from_dict(data.get("cycles"))
        self.guard = CycleGuard.from_dict(data.get("cycle_guard"))
        self._trv_backoff = TrvBackoff.from_dict(data.get("trv_backoff"))
        dhw = data.get("dhw")
        if isinstance(dhw, Mapping):
            self._dhw = {str(entry_id): DhwRuntime.from_dict(raw) for entry_id, raw in dhw.items()}
            self._dhw_active = any(rt.phase is not None for rt in self._dhw.values())
        managed = data.get("external_managed")
        if isinstance(managed, list):
            for entity_id in managed:
                if isinstance(entity_id, str):
                    self._external_rt(entity_id).managed = True
        rooms = data.get("rooms")
        if not isinstance(rooms, Mapping):
            return
        for room in self.config.rooms:
            raw = rooms.get(room.id)
            if not isinstance(raw, Mapping):
                continue
            rt = self.runtime(room.id)
            rt.boost_until_ms = _float(raw.get("boost_until_ms")) or 0
            if raw.get("last_on_mode") in ("auto", "comfort", "eco"):
                rt.last_on_mode = raw["last_on_mode"]
            if raw.get("last_manual_mode") in ("comfort", "eco"):
                rt.last_manual_mode = raw["last_manual_mode"]
            elif rt.last_on_mode in ("comfort", "eco"):
                rt.last_manual_mode = rt.last_on_mode
            rt.override = Override.from_dict(raw.get("override"))
            rt.learning = RoomLearning.from_dict(raw.get("learning"))
            rt.accuracy = AccuracyLog.from_list(raw.get("accuracy"))

    async def async_remove_store(self) -> None:
        """Delete the persisted hub (entry removed)."""
        await self._store.async_remove()

    # ------------------------------------------------------------------ lifecycle

    async def async_start(self) -> None:
        """Load the configuration, watch the room entities and start the timers."""
        self._restore(await self._store.async_load() or {})
        self._remove_orphan_devices()
        if self._sync_areas():
            self._config_bumped()
        if not self.settings.presence_configured:
            self._sync_presence_entity()
        self._resubscribe()
        self._start_flow_timer()
        self._unsubs.append(async_track_time_interval(self.hass, self._async_tick, TICK_INTERVAL))
        self._unsubs.append(self.coordinator.async_add_listener(self._on_coordinator_update))
        if self.smart is not None:
            self._unsubs.append(self.smart.async_add_listener(self._notify_status))
        self._resubscribe_water_heaters()
        self._unsubs.append(
            async_dispatcher_connect(
                self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._on_config_entry_changed
            )
        )
        for event_type in (
            ar.EVENT_AREA_REGISTRY_UPDATED,
            dr.EVENT_DEVICE_REGISTRY_UPDATED,
            er.EVENT_ENTITY_REGISTRY_UPDATED,
        ):
            self._unsubs.append(self.hass.bus.async_listen(event_type, self._on_registry_updated))
        self._stop_unsub = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._async_on_hass_stop
        )
        self._started = True
        self._schedule_evaluate(FIRST_EVALUATE_DELAY)

    async def _async_on_hass_stop(self, _event: Event) -> None:
        self._stop_unsub = None
        await self.async_stop()

    async def async_stop(self) -> None:
        """Stop timers and listeners, release the adaptive control input, save."""
        if not self._started:
            return
        self._started = False
        while self._closers:
            try:
                self._closers.pop()()
            except Exception:
                _LOGGER.debug("Closing a heating hub subscription failed", exc_info=True)
        for unsub in (
            self._track_unsub,
            self._flow_unsub,
            self._soon_unsub,
            self._due_unsub,
            self._stop_unsub,
            self._area_unsub,
        ):
            if unsub is not None:
                unsub()
        self._track_unsub = self._flow_unsub = self._soon_unsub = None
        self._due_unsub = self._stop_unsub = self._area_unsub = None
        while self._unsubs:
            self._unsubs.pop()()
        while self._water_unsubs:
            self._water_unsubs.pop()()
        if self.smart is not None:
            self.smart.set_hub_input(None)
        await self._async_restore_external_sensors()
        await self._store.async_save(self._data_to_save())

    @callback
    def _resubscribe(self) -> None:
        """Watch the state of every entity the rooms use."""
        if self._track_unsub is not None:
            self._track_unsub()
            self._track_unsub = None
        watched: set[str] = set()
        for room in self.config.rooms:
            watched.update(room.trvs)
            watched.update(room.window_sensors)
            watched.update(room.valve_entities.values())
            if room.temperature_sensor:
                watched.add(room.temperature_sensor)
            for trv in room.trvs:
                if trv not in room.valve_entities and (valve := find_valve_entity(self.hass, trv)):
                    watched.add(valve)
        watched.update(self.settings.presence_entities)
        self._dispatch_entity_id = self._resolve_dispatch_entity()
        if self._dispatch_entity_id is not None:
            watched.add(self._dispatch_entity_id)
        self._charging_entity_id = (
            self._resolve_charging_entity() if self._dispatch_entity_id is not None else None
        )
        if self._charging_entity_id is not None:
            watched.add(self._charging_entity_id)
        if watched:
            self._track_unsub = async_track_state_change_event(
                self.hass, sorted(watched), self._on_state_change
            )

    @callback
    def _on_state_change(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if self._trv_backoff.failing(entity_id):
            old, new = event.data["old_state"], event.data["new_state"]
            if trv_reported_change(
                old.state if old is not None else None,
                old.attributes if old is not None else {},
                new.state if new is not None else None,
                new.attributes if new is not None else {},
            ):
                # the TRV responds again: write it at the next evaluation
                self._trv_backoff.reset(entity_id)
                self._schedule_save()
        self._schedule_evaluate(EVALUATE_DELAY)

    @callback
    def _start_flow_timer(self) -> None:
        if self._flow_unsub is not None:
            self._flow_unsub()
        self._flow_unsub = async_track_time_interval(
            self.hass,
            self._async_flow_tick,
            timedelta(minutes=self.settings.control_interval_min),
        )

    @callback
    def _schedule_evaluate(self, delay: float) -> None:
        """Evaluate soon (debounced: an already pending evaluation is kept)."""
        if self._soon_unsub is not None or not self._started:
            return

        async def _run(_now: datetime) -> None:
            self._soon_unsub = None
            await self.async_evaluate()

        self._soon_unsub = async_call_later(self.hass, delay, _run)

    @callback
    def _schedule_due(self, due_ms: float | None, now_ms: float) -> None:
        """Evaluate again when a window delay / boost / TRV rate limit ends."""
        if self._due_unsub is not None:
            self._due_unsub()
            self._due_unsub = None
        if due_ms is None or not self._started:
            return

        async def _run(_now: datetime) -> None:
            self._due_unsub = None
            await self.async_evaluate()

        self._due_unsub = async_call_later(
            self.hass, max(0.5, (due_ms - now_ms) / 1000 + 0.5), _run
        )

    async def _async_tick(self, _now: datetime) -> None:
        await self.async_evaluate()

    async def _async_flow_tick(self, _now: datetime) -> None:
        await self.async_flow_step()

    # ------------------------------------------------------------------ evaluation

    async def async_evaluate(self) -> None:
        """Re-evaluate rooms, write TRVs, switch heating, feed adaptive control."""
        async with self._lock:
            await self._async_evaluate()

    async def async_flow_step(self) -> None:
        """One flow-control step (control interval)."""
        async with self._lock:
            await self._async_evaluate()
            if self.flow_active:
                step = flow_step(self.flow, self.room_states, self.settings, _now_ms())
                if step:
                    _LOGGER.debug(
                        "%s: heating hub flow adjustment %+.1f °C (%s)",
                        self.entry.title,
                        step,
                        self.flow.reason,
                    )
                self._push_smart_input()
                self._schedule_save()
                self._notify()

    def _evaluate_house(self, now_dt: datetime, now: float, due: list[float]) -> float | None:
        """Holiday expiry and presence; return the holiday target (None = not on holiday)."""
        holiday = self.config.holiday
        if holiday.enabled and not holiday.active(now_dt):
            _LOGGER.info("%s: heating hub holiday mode ended", self.entry.title)
            self.config.holiday = Holiday()
            self._config_bumped()
        elif holiday.enabled and holiday.until is not None:
            due.append(_datetime_ms(holiday.until))
        settings = self.settings
        if settings.presence_configured:
            home = anyone_home(
                (entity_id, state.state if (state := self.hass.states.get(entity_id)) else None)
                for entity_id in settings.presence_entities
            )
            if (
                presence_due := self.presence.evaluate(home, now, settings.away_delay_min)
            ) is not None:
                due.append(presence_due)
        else:
            self.presence = PresenceState()
        return settings.holiday_temp if self.config.holiday.active(now_dt) else None

    def _room_state(
        self,
        room: Room,
        rt: RoomRuntime,
        inputs: _RoomInputs,
        *,
        preheat: bool = False,
        price_level: str | None = None,
    ) -> RoomState:
        settings = self.settings
        return evaluate_room(
            room,
            temperature=inputs.temperature,
            window_open=rt.window.effective,
            boost_active=inputs.boost_active,
            was_calling=rt.calling,
            valve_pct=inputs.valve_pct,
            boost_delta_c=settings.boost_delta_c,
            scheduled=rt.scheduled,
            override=rt.override,
            house_away=inputs.house_away,
            away_temp=settings.away_temp,
            holiday_temp=inputs.holiday_temp,
            preheat=preheat,
            price_level=price_level,
            price_preheat_c=settings.price_preheat_c,
            price_setback_c=settings.price_setback_c,
            price_floor_temp=settings.holiday_temp,
            price_comfort_dip_c=settings.price_comfort_dip_c,
        )

    def _preheat_change(
        self, room: Room, rt: RoomRuntime, base: RoomState, now: float
    ) -> float | None:
        """Return the next comfort change of an auto eco-period room within the pre-heat window."""
        if room.mode != "auto" or base.effective_mode != "eco" or rt.next_change is None:
            return None
        change_ms, mode = rt.next_change
        if mode != "comfort" or not 0 < change_ms - now <= self.settings.max_preheat_min * 60_000:
            return None
        return change_ms

    def _learn(
        self,
        room: Room,
        rt: RoomRuntime,
        *,
        state: RoomState,
        inputs: _RoomInputs,
        now: float,
        was_calling: bool,
        outdoor: float | None,
        upcoming: float | None,
    ) -> None:
        """Feed the heat-up episode and the pre-heat accuracy log of a room."""
        base_target = (
            js_round_to(state.target - state.price_adjust_c, 2)
            if state.target is not None
            else None
        )
        sample = rt.learning.observe(
            now,
            temperature=inputs.temperature,
            target=base_target,
            calling=state.calling,
            was_calling=was_calling,
            outdoor=outdoor,
        )
        if sample is not None:
            _LOGGER.debug(
                "%s: heating hub learned %.2f °C/h for %s", self.entry.title, sample.rate, room.name
            )
            self._schedule_save()
        entry = rt.accuracy.observe(
            now,
            temperature=inputs.temperature,
            upcoming_change_ms=upcoming,
            comfort=room.comfort_temp,
            in_comfort=state.effective_mode == "comfort",
        )
        if entry is not None:
            self._schedule_save()

    def _outdoor_temperature(self, now: float) -> float | None:
        """Outdoor temperature: the smart manager's source (fresh external, else DPS 26)."""
        if self.smart is not None:
            return self.smart.outdoor_with_fallback(now)
        return _float(self.coordinator.get_value("ambient_temperature"))

    def _resolve_dispatch_entity(self) -> str | None:
        """Return the Octopus Intelligent dispatching entity the ``dispatch_entity`` setting names."""
        setting = self.settings.dispatch_entity
        candidates: list[str] = []
        if setting == DISPATCH_AUTO:
            candidates = [
                entry.entity_id
                for entry in er.async_get(self.hass).entities.values()
                if entry.disabled_by is None and is_dispatch_entity(entry.entity_id, entry.platform)
            ]
            if len(candidates) > 1:
                _LOGGER.debug(
                    "%s: several Octopus dispatching entities (%s); pick one in the hub settings",
                    self.entry.title,
                    ", ".join(sorted(candidates)),
                )
        return pick_dispatch_entity(setting, candidates)

    def _resolve_charging_entity(self) -> str | None:
        """Return the charging entity the ``dispatch_charging_entity`` setting names (0.13.0).

        Automatic: ``binary_sensor`` entities with device class ``battery_charging`` (registry
        device class / original device class, or the state's ``device_class`` attribute).
        """
        setting = self.settings.dispatch_charging_entity
        candidates: dict[str, str | None] = {}
        if setting == "":
            for entry in er.async_get(self.hass).entities.values():
                if (
                    entry.domain == "binary_sensor"
                    and entry.disabled_by is None
                    and (entry.device_class or entry.original_device_class) == CHARGING_DEVICE_CLASS
                ):
                    candidates[entry.entity_id] = entry.platform
            for state in self.hass.states.async_all("binary_sensor"):
                if (
                    state.entity_id not in candidates
                    and state.attributes.get("device_class") == CHARGING_DEVICE_CLASS
                ):
                    registry_entry = er.async_get(self.hass).async_get(state.entity_id)
                    candidates[state.entity_id] = (
                        registry_entry.platform if registry_entry is not None else None
                    )
        return pick_charging_entity(setting, candidates.items())

    def _price_timeline(self, now: float) -> tuple[PriceTimeline, bool]:
        """Price levels (native resolution, dispatch windows on top) and whether dispatch is on.

        Uses the smart manager's ``price_slots`` (``hour_prices`` as one-hour slots when a
        source has none). 0.13.0: a dispatch counts only when it is not a bump / boost charge
        and the charging entity (if any) is on; :attr:`dispatch_ignored_reason` says why one
        was ignored.
        """
        smart = self.smart
        tariff: list[LevelSlot] = []
        if smart is not None:
            slots = smart.price_slots or hour_slots(smart.hour_prices)
            tariff = classify_slots(slots, smart.tz)
        active = False
        ignored: str | None = None
        windows: list[tuple[float, float]] = []
        if self._dispatch_entity_id is not None:
            state = self.hass.states.get(self._dispatch_entity_id)
            if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                charging: bool | None = None
                if self._charging_entity_id is not None:
                    charging_state = self.hass.states.get(self._charging_entity_id)
                    charging = charging_state is not None and charging_state.state == STATE_ON
                result = evaluate_dispatch(
                    state_on=state.state == STATE_ON,
                    attributes=state.attributes,
                    now_ms=now,
                    charging=charging,
                )
                active, windows, ignored = result.active, result.windows, result.ignored_reason
        if ignored != self.dispatch_ignored_reason:
            if ignored is not None:
                _LOGGER.info(
                    "%s: Octopus dispatch ignored (%s): not billed at the cheap rate",
                    self.entry.title,
                    "bump / boost charge" if ignored == "boost" else "the car is not charging",
                )
            elif self.dispatch_ignored_reason is not None:
                _LOGGER.info("%s: Octopus dispatch no longer ignored", self.entry.title)
        self.dispatch_ignored_reason = ignored
        return PriceTimeline(tariff, windows), active

    def _evaluate_schedule(self, room: Room, rt: RoomRuntime, now_dt: datetime) -> None:
        """Scheduled mode and next change of an auto room (None otherwise)."""
        if room.mode != "auto":
            rt.scheduled = None
            rt.next_change = None
            return
        tz = self.time_zone
        rt.scheduled = scheduled_mode(room.schedule, now_dt, tz)
        change = next_change(room.schedule, now_dt, tz)
        rt.next_change = (_datetime_ms(change[0]), change[1]) if change is not None else None

    async def _async_evaluate(self) -> None:
        now_dt = dt_util.utcnow()
        now = _datetime_ms(now_dt)
        settings = self.settings
        warnings: list[dict[str, str]] = []
        states: list[RoomState] = []
        statuses: list[dict[str, Any]] = []
        writes: list[tuple[str, TrvCommand]] = []
        external_writes: list[tuple[str, ExternalInfo, ExternalPlan]] = []
        seen_trvs: set[str] = set()
        due: list[float] = []
        valve_rooms = 0  # heated rooms with TRVs under valve-led flow control
        no_valve_rooms: list[str] = []
        holiday_temp = self._evaluate_house(now_dt, now, due)
        house_away = not self.house_home
        outdoor = self._outdoor_temperature(now)
        levels, dispatch_active = self._price_timeline(now)
        self._observe_compressor(now)
        if dispatch_active:
            # the dispatching entity is the truth for now, whatever the tariff says
            self.price_level, self.price_source = CHEAP, SOURCE_DISPATCH
            run = levels.run_bounds(now) if levels.level_at(now) == CHEAP else None
            self.price_until_ms = run[1] if run is not None else None
        else:
            current = levels.at(now)
            self.price_level = current.level if current is not None else None
            self.price_source = current.source if current is not None else None
            self.price_until_ms = levels.run_end(now)
        price_on = settings.price_aware and self.price_level is not None
        if settings.price_aware and (change := levels.next_change(now)) is not None:
            due.append(change)  # re-evaluate exactly at the next level change (23:30, not 23:31)
        if settings.price_aware and self.price_level is None and self.config.rooms:
            warnings.append({"key": "no_price_data"})
        for room in self.config.rooms:
            rt = self.runtime(room.id)
            self._evaluate_schedule(room, rt, now_dt)
            if rt.next_change is not None:
                due.append(rt.next_change[0])
            if rt.override is not None and rt.override.expired(now):
                rt.override = None
                self._schedule_save()
            elif rt.override is not None and rt.override.until_ms is not None:
                due.append(rt.override.until_ms)
            trvs = [self._trv_info(entity_id) for entity_id in room.trvs]
            valves = {trv.entity_id: self._valve_pct(room, trv.entity_id) for trv in trvs}
            sensor = self._sensor_temperature(room, now, warnings)
            temperature = room_temperature(
                sensor,
                [
                    trv.current_temperature
                    for trv in trvs
                    if trv.available and trv.current_temperature is not None
                ],
            )
            if temperature is None and room.mode != "off":
                warnings.append({"key": "no_temperature", "room_id": room.id})
            rt.window.observe(self._window_raw(room), now)
            if (
                window_due := rt.window.evaluate(
                    now, settings.window_open_delay_s, settings.window_close_delay_s
                )
            ) is not None:
                due.append(window_due)
            boost_active = rt.boost_until_ms > now
            if rt.boost_until_ms and not boost_active:
                rt.boost_until_ms = 0
                self._schedule_save()
            elif boost_active:
                due.append(rt.boost_until_ms)
            known = [value for value in valves.values() if value is not None]
            inputs = _RoomInputs(
                temperature=temperature,
                boost_active=boost_active,
                valve_pct=max(known) if known else None,
                house_away=house_away,
                holiday_temp=holiday_temp,
            )
            base = self._room_state(room, rt, inputs)
            upcoming = self._preheat_change(room, rt, base, now)
            delta_t = (
                temperature - outdoor if temperature is not None and outdoor is not None else None
            )
            rt.delta_t = delta_t
            rate = rt.learning.estimate(delta_t).rate_c_per_h
            start: float | None = None
            if upcoming is not None and settings.preheat_enabled and temperature is not None:
                start = preheat_start_ms(
                    upcoming,
                    needed_minutes(room.comfort_temp, temperature, rate),
                    settings.max_preheat_min,
                    levels if settings.price_aware else None,
                )
            preheat = rt.preheat.update(now, upcoming if start is not None else None, start)
            if start is not None and not preheat and start > now:
                due.append(start)
            state = self._room_state(
                room,
                rt,
                inputs,
                preheat=preheat,
                price_level=self.price_level if price_on else None,
            )
            was_calling = rt.calling
            rt.calling = state.calling
            rt.state = state
            states.append(state)
            self._learn(
                room,
                rt,
                state=state,
                inputs=inputs,
                now=now,
                was_calling=was_calling,
                outdoor=outdoor,
                upcoming=upcoming,
            )

            use_external = (
                self.config.enabled
                and room.trv_external_sensor == "auto"
                and room.mode != "off"
                and sensor is not None
                and self._sensor_usable_for_trvs(room, now)
            )
            trv_status: list[dict[str, Any]] = []
            # 0.13.0: limiter strategy = valves open, closing only above target + offset
            limiter_offset = trv_limiter_offset(
                settings.trv_strategy,
                state.effective_mode,
                state.target,
                settings.trv_limiter_offset_c,
            )
            for trv in trvs:
                seen_trvs.add(trv.entity_id)
                external_active = self._plan_external_sensor(
                    trv.entity_id,
                    use=use_external,
                    room_temperature=sensor,
                    hold=state.target is None,
                    now=now,
                    writes=external_writes,
                    due=due,
                )
                compensate = room.trv_compensation and sensor is not None and not external_active
                conflict = conflict_name(self.hass, trv.entity_id)
                if conflict is not None:
                    warnings.append(
                        {"key": "conflict", "room_id": room.id, "entity_id": trv.entity_id}
                    )
                if not trv.available:
                    warnings.append(
                        {"key": "trv_unavailable", "room_id": room.id, "entity_id": trv.entity_id}
                    )
                if self._trv_backoff.failing(trv.entity_id):
                    warnings.append(self._not_responding(room.id, trv.entity_id))
                blocked = self._trv_backoff.blocked_until(trv.entity_id, now)
                if self.config.enabled and blocked is not None:
                    due.append(blocked)  # write again when the back-off ends
                elif self.config.enabled:
                    plan = plan_trv(
                        trv,
                        state.target,
                        room_temperature=sensor,
                        compensate=compensate,
                        last_write_ms=self._trv_writes.get(trv.entity_id),
                        now_ms=now,
                        last_command=self._trv_commands.get(trv.entity_id),
                        offset=limiter_offset,
                    )
                    if plan.command is not None:
                        writes.append((trv.entity_id, plan.command))
                        self._trv_writes[trv.entity_id] = now
                        self._trv_commands[trv.entity_id] = plan.command
                    if plan.retry_at_ms is not None:
                        due.append(plan.retry_at_ms)
                trv_status.append(
                    self._trv_status(
                        trv,
                        valves[trv.entity_id],
                        conflict,
                        self._external_status.get(trv.entity_id),
                    )
                )
            if (
                self.config.enabled
                and settings.flow_control == "valve_led"
                and trvs
                and state.heated
            ):
                valve_rooms += 1
                if not known:
                    no_valve_rooms.append(room.id)
            statuses.append(
                self._room_status_dict(
                    room,
                    rt,
                    state,
                    trv_status,
                    trv_strategy="limiter" if limiter_offset > 0 else "regulate",
                )
            )

        # TRVs the hub switched to their external sensor that left every room: switch them back
        for entity_id, ext in list(self._external.items()):
            if entity_id in seen_trvs:
                continue
            if ext.managed:
                self._plan_external_sensor(
                    entity_id,
                    use=False,
                    room_temperature=None,
                    hold=True,
                    now=now,
                    writes=external_writes,
                    due=due,
                )
            else:
                self._external.pop(entity_id, None)
                self._external_status.pop(entity_id, None)

        # one house warning when no valve reports its position at all (TRV model limitation)
        if no_valve_rooms and len(no_valve_rooms) == valve_rooms:
            warnings.append({"key": "no_valve_any"})
        else:
            warnings.extend({"key": "no_valve", "room_id": room_id} for room_id in no_valve_rooms)
        self.room_states = states
        self._room_status = statuses
        if self.config.enabled and not self.config.rooms:
            warnings.append({"key": "no_rooms"})
        if self._too_many_rooms:
            warnings.append({"key": "too_many_rooms"})
        self.demand = house_demand(states)
        dhw_writes = self._evaluate_dhw(
            now, levels, dispatch_active or levels.level_at(now) == CHEAP, due
        )
        await self._async_control_heat_pump(now, warnings)
        self._push_smart_input()
        if self.flow_active and self.smart is not None and not self.smart.applies_setpoint:
            warnings.append({"key": "adaptive_control_off"})
        if self.smart is not None and (curve := self.smart.heating_curve_conflict) is not None:
            # the heat pump's own curve overrides the setpoint adaptive control writes
            warnings.append({"key": "heating_curve_active", "curve": curve})
        self.warnings = warnings
        if writes:
            self.entry.async_create_task(
                self.hass, self._async_write_trvs(writes), "adlar_heatpump hub TRV writes"
            )
        if external_writes:
            self.entry.async_create_task(
                self.hass,
                self._async_write_external_sensors(external_writes),
                "adlar_heatpump hub TRV external sensor writes",
            )
        for entry_id, values in dhw_writes:
            self.entry.async_create_task(
                self.hass,
                self._async_write_dhw(entry_id, values),
                "adlar_heatpump hub hot water schedule writes",
            )
        self._schedule_due(min(due) if due else None, now)
        self._notify()

    # ---- inputs

    def _to_celsius(self, value: Any) -> float | None:
        number = _float(value)
        if number is None:
            return None
        unit = self.hass.config.units.temperature_unit
        if unit != UnitOfTemperature.CELSIUS:
            number = TemperatureConverter.convert(number, unit, UnitOfTemperature.CELSIUS)
        return number

    def _from_celsius(self, value: float) -> float:
        unit = self.hass.config.units.temperature_unit
        if unit != UnitOfTemperature.CELSIUS:
            return round(TemperatureConverter.convert(value, UnitOfTemperature.CELSIUS, unit), 1)
        return value

    def _trv_info(self, entity_id: str) -> TrvInfo:
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return TrvInfo(entity_id, available=False)
        attrs = state.attributes
        step = _float(attrs.get("target_temp_step"))
        celsius = self.hass.config.units.temperature_unit == UnitOfTemperature.CELSIUS
        return TrvInfo(
            entity_id,
            available=True,
            hvac_mode=state.state,
            hvac_modes=tuple(str(mode) for mode in attrs.get("hvac_modes") or ()),
            current_temperature=self._to_celsius(attrs.get("current_temperature")),
            setpoint=self._to_celsius(attrs.get(ATTR_TEMPERATURE)),
            min_temp=self._to_celsius(attrs.get("min_temp")) or 5.0,
            max_temp=self._to_celsius(attrs.get("max_temp")) or 30.0,
            step=step if celsius and step and step > 0 else 0.5,
        )

    def _valve_pct(self, room: Room, trv_entity_id: str) -> float | None:
        if (explicit := room.valve_entities.get(trv_entity_id)) is not None:
            return self._state_pct(explicit)
        state = self.hass.states.get(trv_entity_id)
        if state is not None and (value := valve_from_attributes(state.attributes)) is not None:
            return value
        if (auto := find_valve_entity(self.hass, trv_entity_id)) is not None:
            return self._state_pct(auto)
        return None

    def _state_pct(self, entity_id: str) -> float | None:
        state = self.hass.states.get(entity_id)
        return parse_pct(state.state) if state is not None else None

    def _sensor_temperature(
        self, room: Room, now: float, warnings: list[dict[str, str]]
    ) -> float | None:
        if room.temperature_sensor is None:
            return None
        state = self.hass.states.get(room.temperature_sensor)
        value = read_state(self.hass, SOURCE_INDOOR, state)
        if value is None or state is None:
            warnings.append(
                {
                    "key": "sensor_unavailable",
                    "room_id": room.id,
                    "entity_id": room.temperature_sensor,
                }
            )
            return None
        if now - reported_ms(state) > SENSOR_STALE_MS:
            warnings.append(
                {"key": "sensor_stale", "room_id": room.id, "entity_id": room.temperature_sensor}
            )
        return value

    def _sensor_usable_for_trvs(self, room: Room, now: float) -> bool:
        """Return whether the room sensor is fresh and not on one of its TRVs."""
        if room.temperature_sensor is None:
            return False
        state = self.hass.states.get(room.temperature_sensor)
        if state is None or read_state(self.hass, SOURCE_INDOOR, state) is None:
            return False
        if now - reported_ms(state) > SENSOR_STALE_MS:
            return False
        registry = er.async_get(self.hass)
        sensor_entry = registry.async_get(room.temperature_sensor)
        if sensor_entry is None or sensor_entry.device_id is None:
            return True
        return not any(
            (trv_entry := registry.async_get(trv)) is not None
            and trv_entry.device_id == sensor_entry.device_id
            for trv in room.trvs
        )

    def _window_raw(self, room: Room) -> bool:
        return any(
            (state := self.hass.states.get(entity_id)) is not None and state.state == STATE_ON
            for entity_id in room.window_sensors
        )

    # ---- outputs

    async def _async_write_trvs(self, writes: list[tuple[str, TrvCommand]]) -> None:
        await asyncio.gather(*(self._async_write_trv(eid, cmd) for eid, cmd in writes))

    async def _async_write_trv(self, entity_id: str, command: TrvCommand) -> None:
        try:
            async with asyncio.timeout(TRV_WRITE_TIMEOUT):
                if command.temperature is not None:
                    data: dict[str, Any] = {
                        ATTR_ENTITY_ID: entity_id,
                        ATTR_TEMPERATURE: self._from_celsius(command.temperature),
                    }
                    if command.hvac_mode is not None:
                        data[ATTR_HVAC_MODE] = command.hvac_mode
                    _LOGGER.debug("Heating hub: %s -> %s", entity_id, data)
                    await self.hass.services.async_call(
                        CLIMATE_DOMAIN, SERVICE_SET_TEMPERATURE, data, blocking=True
                    )
                elif command.hvac_mode is not None:
                    _LOGGER.debug("Heating hub: %s -> %s", entity_id, command.hvac_mode)
                    await self.hass.services.async_call(
                        CLIMATE_DOMAIN,
                        SERVICE_SET_HVAC_MODE,
                        {ATTR_ENTITY_ID: entity_id, ATTR_HVAC_MODE: command.hvac_mode},
                        blocking=True,
                    )
        except Exception as err:  # noqa: BLE001 - one failing TRV must not stop the others
            failures = self._trv_backoff.failed(entity_id, _now_ms())
            delay_min = backoff_delay_ms(failures) / 60_000
            if failures == 1:
                _LOGGER.warning(
                    "Heating hub: writing %s failed: %s (retrying in %.0f min, then less often)",
                    entity_id,
                    err,
                    delay_min,
                )
            else:
                _LOGGER.debug(
                    "Heating hub: writing %s failed again (%d times): %s; next try in %.0f min",
                    entity_id,
                    failures,
                    err,
                    delay_min,
                )
            # re-evaluate: shows the warning and schedules the retry at the end of the back-off
            self._schedule_evaluate(EVALUATE_DELAY)
            self._schedule_save()
            return
        if self._trv_backoff.reset(entity_id):
            _LOGGER.info("Heating hub: %s responds again", entity_id)
            self._schedule_evaluate(EVALUATE_DELAY)
            self._schedule_save()

    def _not_responding(self, room_id: str, entity_id: str) -> dict[str, str]:
        """Warning ``trv_not_responding`` with the outage start and the last contact."""
        warning = {"key": "trv_not_responding", "room_id": room_id, "entity_id": entity_id}
        if since := iso_from_ms(self._trv_backoff.failing_since(entity_id)):
            warning["since"] = since
        last_seen, kind = trv_last_seen(self.hass, entity_id)
        if last_seen is not None and kind is not None:
            warning["last_seen"] = last_seen
            warning["last_seen_kind"] = kind
        return warning

    # ---- TRV external sensor

    def _external_rt(self, trv_entity_id: str) -> ExternalRuntime:
        return self._external.setdefault(trv_entity_id, ExternalRuntime())

    def _external_info(self, entities: ExternalEntities) -> ExternalInfo:
        """Read the state of a TRV's external-sensor entities (min / max in °C)."""
        value_state = self.hass.states.get(entities.value)
        available = value_state is not None and value_state.state != STATE_UNAVAILABLE
        attrs = value_state.attributes if value_state is not None else {}
        mode: bool | None = None
        mode_entity = entities.enable or entities.select
        if mode_entity is not None:
            mode_state = self.hass.states.get(mode_entity)
            if mode_state is None or mode_state.state == STATE_UNAVAILABLE:
                available = False
            elif mode_state.state != STATE_UNKNOWN:
                mode = mode_from_state(
                    entities, mode_state.state, read_options(mode_state.attributes)
                )
        step = _float(attrs.get("step"))
        return ExternalInfo(
            entities=entities,
            available=available,
            mode=mode,
            min_value=self._to_celsius(attrs.get("min")) or 0.0,
            max_value=self._to_celsius(attrs.get("max")) or 99.9,
            step=step if step and step > 0 else 0.1,
        )

    def _plan_external_sensor(
        self,
        trv_entity_id: str,
        *,
        use: bool,
        room_temperature: float | None,
        hold: bool,
        now: float,
        writes: list[tuple[str, ExternalInfo, ExternalPlan]],
        due: list[float],
    ) -> bool:
        """Plan the external-sensor writes of a TRV; returns whether it uses the room sensor."""
        entities = find_external_entities(self.hass, trv_entity_id)
        rt = self._external.get(trv_entity_id)
        if entities is None:
            self._external_status.pop(trv_entity_id, None)
            if rt is not None and not rt.managed:
                self._external.pop(trv_entity_id, None)
            return False
        rt = self._external_rt(trv_entity_id)
        info = self._external_info(entities)
        blocked = self._trv_backoff.blocked_until(entities.value, now)
        plan = plan_external(
            info, rt, use=use, room_temperature=room_temperature, hold=hold, now_ms=now
        )
        if not use and info.available and (not entities.has_mode or info.mode is False):
            if rt.managed:
                _LOGGER.info(
                    "Heating hub: %s uses its internal temperature sensor again", trv_entity_id
                )
            rt.managed = False
            rt.value_c = rt.written_ms = None
        if blocked is not None and (plan.value is not None or plan.mode is not None):
            due.append(blocked)
        elif plan.value is not None or plan.mode is not None:
            if plan.value is not None:
                rt.value_attempt_ms = now
            if plan.mode is not None:
                rt.mode_attempt_ms = now
            writes.append((trv_entity_id, info, plan))
        if plan.retry_at_ms is not None:
            due.append(plan.retry_at_ms)
        self._external_status[trv_entity_id] = {
            "supported": True,
            "active": plan.active,
            "last_written": iso_from_ms(rt.written_ms) if use else None,
        }
        return plan.active

    async def _async_write_external_sensors(
        self, writes: list[tuple[str, ExternalInfo, ExternalPlan]]
    ) -> None:
        await asyncio.gather(
            *(self._async_write_external(trv, info, plan) for trv, info, plan in writes)
        )

    async def _async_write_external(
        self, trv_entity_id: str, info: ExternalInfo, plan: ExternalPlan
    ) -> bool:
        """Write the value, then the mode; True when everything was written."""
        entities = info.entities
        rt = self._external_rt(trv_entity_id)
        try:
            async with asyncio.timeout(TRV_WRITE_TIMEOUT):
                if plan.value is not None:
                    await self.hass.services.async_call(
                        "number",
                        "set_value",
                        {ATTR_ENTITY_ID: entities.value, "value": self._from_celsius(plan.value)},
                        blocking=True,
                    )
                    first = rt.written_ms is None
                    rt.value_c = plan.value
                    rt.written_ms = _now_ms()
                    rt.managed = True
                    log = _LOGGER.info if first else _LOGGER.debug
                    log(
                        "Heating hub: %s external temperature %.1f °C (%s)",
                        trv_entity_id,
                        plan.value,
                        entities.value,
                    )
                if plan.mode is not None:
                    await self._async_write_external_mode(entities, plan.mode)
                    if plan.mode:
                        rt.managed = True
                        _LOGGER.info(
                            "Heating hub: %s now regulates on the room temperature",
                            trv_entity_id,
                        )
                    else:
                        rt.managed = False
                        rt.value_c = rt.written_ms = None
                        _LOGGER.info(
                            "Heating hub: %s switched back to its internal temperature sensor",
                            trv_entity_id,
                        )
        except Exception as err:  # noqa: BLE001 - one failing TRV must not stop the others
            failures = self._trv_backoff.failed(entities.value, _now_ms())
            log = _LOGGER.warning if failures == 1 else _LOGGER.debug
            log(
                "Heating hub: writing the external sensor of %s failed (%d times): %s",
                trv_entity_id,
                failures,
                err,
            )
            self._schedule_evaluate(EVALUATE_DELAY)
            self._schedule_save()
            return False
        self._trv_backoff.reset(entities.value)
        if (status := self._external_status.get(trv_entity_id)) is not None:
            status["last_written"] = iso_from_ms(rt.written_ms)
        self._schedule_save()
        self._schedule_evaluate(EVALUATE_DELAY)
        self._notify_status()
        return True

    async def _async_write_external_mode(self, entities: ExternalEntities, external: bool) -> None:
        if entities.enable is not None:
            await self.hass.services.async_call(
                "switch",
                "turn_on" if external else "turn_off",
                {ATTR_ENTITY_ID: entities.enable},
                blocking=True,
            )
            return
        if entities.select is None:
            return
        state = self.hass.states.get(entities.select)
        options = read_options(state.attributes) if state is not None else ()
        option = select_option(options, external)
        if option is None:
            raise HomeAssistantError(
                f"{entities.select} has no {'external' if external else 'internal'} option"
            )
        await self.hass.services.async_call(
            "select",
            "select_option",
            {ATTR_ENTITY_ID: entities.select, "option": option},
            blocking=True,
        )

    async def _async_restore_external_sensors(self) -> None:
        """Unload: switch every TRV the hub manages back to its internal sensor (best effort)."""
        tasks = []
        for trv_entity_id, rt in self._external.items():
            if not rt.managed:
                continue
            entities = find_external_entities(self.hass, trv_entity_id)
            if entities is None or not entities.has_mode:
                rt.managed = False
                continue
            info = self._external_info(entities)
            if not info.available:
                continue  # stays managed: switched back at the next start if no longer used
            tasks.append(self._async_write_external(trv_entity_id, info, ExternalPlan(mode=False)))
        if not tasks:
            return
        try:
            async with asyncio.timeout(TRV_WRITE_TIMEOUT):
                await asyncio.gather(*tasks)
        except TimeoutError:
            _LOGGER.warning("Heating hub: switching TRVs back to their internal sensor timed out")

    # ---- compressor cycles

    def _compressor_running(self) -> bool | None:
        """Compressor frequency > 0, else DPS 27 (see the coordinator); None when unknown."""
        if not self.coordinator.connected:
            return None
        return self.coordinator.compressor_running()

    def _observe_compressor(self, now: float) -> str | None:
        change = self.cycles.observe(self._compressor_running(), now)
        if change is not None:
            _LOGGER.debug("%s: compressor %s", self.entry.title, change)
            self._schedule_save()
        return change

    @callback
    def _on_coordinator_update(self) -> None:
        """Heat pump update: track compressor starts / stops, push the status."""
        if self._started and self._observe_compressor(_now_ms()) is not None:
            # a run ended / started: the cycle guard may act now
            self._schedule_evaluate(EVALUATE_DELAY)
            self._notify()
            return
        self._notify_status()

    def _heat_pump_mode(self) -> tuple[bool, str | None, bool] | None:
        """(space heating runs, space component, hot water part) or None when unknown."""
        climate = self.coordinator.profile.climate
        if climate is None or not self.coordinator.connected:
            return None
        if self.coordinator.get_raw(climate.power_dp) is None:
            return None
        power, comp = mode_state(self.coordinator, climate.mode, climate.power_dp)
        if power and comp is None:
            return None
        space = comp.space if power and comp is not None else None
        dhw = self.coordinator.dhw_enabled and bool(power and comp is not None and comp.dhw)
        return space in HEATING_SPACES, space, dhw

    async def _async_control_heat_pump(self, now: float, warnings: list[dict[str, str]]) -> None:
        mode = self._heat_pump_mode()
        if mode is None:
            if self.config.rooms:
                warnings.append({"key": "heat_pump_unavailable"})
            return
        running, space, dhw = mode
        self.flow.observe_heat(running, space, now)
        self._wait_reason = None
        if space == "cool" and self.flow_active:
            warnings.append({"key": "heat_pump_cooling"})
        if self.guard.active and (
            not self.flow_active or not self.settings.cycle_guard or space == "cool"
        ):
            self._release_guard("disabled")
        if not self.flow_active:
            # give back heating the hub switched off, once it has been off for min_off (the
            # 60 s tick re-evaluates until then)
            if (
                self.flow.heat_off_by_hub
                and not running
                and space != "cool"
                and now - self.flow.heat_changed_ms >= self.settings.min_off_min * 60_000
            ):
                await self._async_switch_heat("on", space, dhw, now, "hub_inactive")
            self.flow.warm_since_ms = None
            return
        if await self._async_cycle_guard(now, running, space, dhw):
            self._wait_reason = "cycle_guard"
            self.flow.warm_since_ms = None
            return
        outdoor = self._outdoor_temperature(now)
        request = heat_request(
            self.flow, self.room_states, self.settings, now, space=space, outdoor=outdoor
        )
        if request is not None:
            await self._async_switch_heat(
                request, space, dhw, now, self.flow.request_reason or "rooms"
            )
            return
        self._wait_reason = heat_wait_reason(
            self.flow, self.room_states, self.settings, now, space=space, outdoor=outdoor
        )
        if (
            not running
            and space != "cool"
            and not self.flow.heat_off_by_hub
            and any(state.calling for state in self.room_states)
        ):
            # switched off (or hot water only) by the user: the hub does not switch it on
            warnings.append({"key": "dhw_only" if dhw else "heat_pump_off"})

    def _boost_or_preheat(self) -> bool:
        return any(state.effective_mode in ("boost", "preheat") for state in self.room_states)

    @callback
    def _release_guard(self, reason: str) -> None:
        _LOGGER.info(
            "%s: heating hub cycle guard ends (%s); heating resumes normally",
            self.entry.title,
            reason,
        )
        self.guard.release()
        self._schedule_save()

    async def _async_cycle_guard(
        self, now: float, running: bool, space: str | None, dhw: bool
    ) -> bool:
        """Run the cycle guard; True while it holds space heating off."""
        settings = self.settings
        if not settings.cycle_guard or space == "cool":
            return False
        if self.guard.active:
            reason = guard_release_reason(
                self.guard,
                self.room_states,
                now_ms=now,
                boost_or_preheat=self._boost_or_preheat(),
                heat_running=running,
            )
            if reason is None:
                return True
            self._release_guard(reason)
            return False
        if not running or (now - self.flow.heat_changed_ms) / 60_000 < settings.min_run_min:
            return False
        if not guard_may_engage(
            self.cycles,
            self.room_states,
            now_ms=now,
            min_run_min=settings.min_run_min,
            defrost=self.coordinator.get_value("defrost") is True,
            boost_or_preheat=self._boost_or_preheat(),
        ):
            return False
        await self._async_switch_heat("off", space, dhw, now, "cycle_guard")
        if self.flow.heat_running or not self.flow.heat_off_by_hub:
            return False  # switching failed
        self.guard.engage(now, settings.cycle_guard_max_off_min)
        _LOGGER.info(
            "%s: heating hub cycle guard holds space heating off for at most %d min "
            "(last runs shorter than %d min, every room within 0.3 °C of its target)",
            self.entry.title,
            settings.cycle_guard_max_off_min,
            settings.min_run_min,
        )
        self._schedule_save()
        return True

    async def _async_switch_heat(
        self, request: str, space: str | None, dhw: bool, now: float, reason: str
    ) -> None:
        climate = self.coordinator.profile.climate
        if climate is None:
            return
        if request == "off":
            new_space: str | None = None
            before = space
        else:
            new_space = self.flow.space_before_off or "heat"
            before = None
        _LOGGER.info(
            "%s: heating hub switches space heating %s (%s)", self.entry.title, request, reason
        )
        try:
            await async_write_mode(self.coordinator, climate.mode, climate.power_dp, new_space, dhw)
        except HomeAssistantError as err:
            _LOGGER.warning("Heating hub: switching heating %s failed: %s", request, err)
            return
        self.flow.heat_running = request == "on"
        self.flow.heat_changed_ms = now
        self.flow.heat_off_by_hub = request == "off"
        self.flow.warm_since_ms = None
        if request == "off":
            self.flow.space_before_off = before
            self.flow.off_reason = reason if reason in OFF_REASONS else None
        else:
            self.flow.off_reason = None
        self.coordinator.async_fire_event(
            EVENT_HUB_HEAT_ON if request == "on" else EVENT_HUB_HEAT_OFF, {"reason": reason}
        )
        self._schedule_save()

    @callback
    def _push_smart_input(self) -> None:
        if self.smart is None:
            return
        indoor = weighted_indoor(self.room_states) if self.flow_active else None
        if indoor is None:
            self.smart.set_hub_input(None)
            return
        offset = self.flow.adjustment_c if self.settings.flow_control == "valve_led" else 0.0
        self.smart.set_hub_input(
            HubInput(indoor.temperature, indoor.target, offset, price_shift_c=indoor.price_shift_c)
        )

    # ------------------------------------------------------------------ status

    def _trv_status(
        self,
        trv: TrvInfo,
        valve: float | None,
        conflict: str | None,
        external: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        state = self.hass.states.get(trv.entity_id)
        name = state.attributes.get(ATTR_FRIENDLY_NAME) if state is not None else None
        return {
            "entity_id": trv.entity_id,
            "name": str(name) if name else trv.entity_id,
            "available": trv.available,
            "temperature": trv.current_temperature,
            "setpoint": trv.setpoint,
            "hvac_mode": trv.hvac_mode,
            "valve_pct": valve,
            "conflict": conflict,
            "external_sensor": external
            or {"supported": False, "active": False, "last_written": None},
        }

    def _room_status_dict(
        self,
        room: Room,
        rt: RoomRuntime,
        state: RoomState,
        trvs: list[dict[str, Any]],
        *,
        trv_strategy: str = "regulate",
    ) -> dict[str, Any]:
        return {
            "id": room.id,
            "name": room.name,
            "area_id": room.area_id,
            "temperature": state.temperature,
            "target": state.target,
            "mode": room.mode,
            "effective_mode": state.effective_mode,
            "boost_until": iso_from_ms(rt.boost_until_ms),
            "calling": state.calling,
            "window_open": rt.window.effective,
            "valve_pct": state.valve_pct,
            "deficit": state.deficit,
            "trvs": trvs,
            "scheduled_mode": rt.scheduled,
            "next_change": {"at": iso_from_ms(rt.next_change[0]), "mode": rt.next_change[1]}
            if rt.next_change is not None
            else None,
            "override": self.override_status(rt),
            "use_presence": room.use_presence,
            "learning": self.learning_status(rt),
            "preheat": {
                "active": rt.preheat.active,
                "start_at": iso_from_ms(rt.preheat.start_ms),
                "for_change_at": iso_from_ms(rt.preheat.for_change_ms),
            },
            "price_adjust_c": state.price_adjust_c,
            "trv_strategy": trv_strategy,  # 0.13.0: the strategy applied to this room now
            "accuracy": [accuracy_status(entry) for entry in rt.accuracy.entries[-5:]],
            "entities": {
                kind: self._entity_id(platform, room_unique_id(self.device_id, room.id, kind))
                for platform, kind in ROOM_ENTITY_KINDS
                if kind != "window"
            },
        }

    @staticmethod
    def rate_estimate(rt: RoomRuntime) -> RateEstimate:
        """Learned heat-up rate of a room at its latest indoor - outdoor difference."""
        return rt.learning.estimate(rt.delta_t)

    @classmethod
    def learning_status(cls, rt: RoomRuntime) -> dict[str, Any]:
        """``{rate_c_per_h, samples, confidence}`` of a room's learned heat-up rate."""
        return cls.rate_estimate(rt).to_dict()

    def _entity_id(self, platform: str, unique_id: str) -> str | None:
        """Entity id of one of this integration's entities (None when missing / disabled)."""
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id)
        if entity_id is None:
            return None
        entry = registry.async_get(entity_id)
        return entity_id if entry is not None and entry.disabled_by is None else None

    def house_entities(self) -> dict[str, str | None]:
        """Entity ids the panel reads history / statistics of (None when missing)."""
        result: dict[str, str | None] = {}
        for name, house_keys in HOUSE_ENTITY_KEYS.items():
            keys = house_keys
            if name == "energy_today" and self.smart is not None:
                keys = self.smart.daily_energy_keys()  # the real source, not a 0 meter (0.10.0)
            result[name] = next(
                (
                    entity_id
                    for key in keys
                    if (entity_id := self._entity_id("sensor", f"{self.device_id}_{key}"))
                ),
                None,
            )
        return result

    def room_insights(self, room_id: str) -> dict[str, Any]:
        """``{learning, accuracy}`` of a room (all entries, learned points); raises KeyError."""
        if self.config.room(room_id) is None:
            raise KeyError(room_id)
        rt = self.runtime(room_id)
        learning = self.learning_status(rt)
        learning["points"] = [
            {
                "at": iso_from_ms(sample.at_ms),
                "rate_c_per_h": sample.rate,
                "delta_t": sample.delta_t,
            }
            for sample in rt.learning.samples
        ]
        return {
            "learning": learning,
            "accuracy": [accuracy_status(entry) for entry in rt.accuracy.entries],
        }

    async def async_reset_learning(self, room_id: str | None = None) -> None:
        """Forget the learned heat-up rate of one room (None = every room); raises KeyError."""
        if room_id is not None and self.config.room(room_id) is None:
            raise KeyError(room_id)
        for room in self.config.rooms:
            if room_id is None or room.id == room_id:
                rt = self.runtime(room.id)
                rt.learning.reset()
        _LOGGER.info(
            "%s: heating hub learning reset (%s)", self.entry.title, room_id or "all rooms"
        )
        self._schedule_save()
        await self.async_evaluate()

    @staticmethod
    def override_status(rt: RoomRuntime) -> dict[str, Any] | None:
        """``{target, mode, until}`` of a room's override (None without one)."""
        if rt.override is None:
            return None
        return {
            "target": rt.override.target,
            "mode": rt.override.mode,
            "until": iso_from_ms(rt.override.until_ms),
        }

    def _heat_pump_status(self) -> dict[str, Any]:
        get = self.coordinator.get_value
        values = self.smart.values if self.smart is not None else {}

        def num(value: Any) -> float | None:
            return _float(value) if value is not None else None

        def flag(value: Any) -> bool | None:
            return value if isinstance(value, bool) else None

        power_w = values.get("measured_power")
        if power_w is None:
            power_w = get("electric_power")
        mode = get("mode")
        return {
            "available": self.coordinator.connected,
            "power": flag(get("power")),
            "mode": mode if isinstance(mode, str) else None,
            "compressor_running": self.coordinator.compressor_running(),
            "defrost": flag(get("defrost")),
            "flow_temp": num(get("outlet_temperature")),
            "return_temp": num(get("inlet_temperature")),
            "outdoor_temp": num(get("ambient_temperature")),
            "setpoint": num(get("target_temperature")),
            "cop": num(values.get("cop")),
            "power_w": num(power_w),
            "daily_cost": num(values.get("energy_cost_daily")),
        }

    @property
    def flow_reason(self) -> str:
        """``flow.reason``: hub / flow control off, a waiting heat request, else the step's."""
        if not self.config.enabled:
            return "disabled"
        if self.settings.flow_control == "off":
            return "off"
        if not self.config.rooms:
            return "no_demand"
        return self._wait_reason or self.flow.reason

    def status(self) -> dict[str, Any]:
        """Return the websocket ``HubStatus``."""
        return {
            "enabled": self.config.enabled,
            "heat_pump": self._heat_pump_status(),
            "demand_pct": self.demand.demand_pct,
            "demand_room_id": self.demand.demand_room_id,
            "flow": {
                "adjustment_c": self.flow.adjustment_c,
                "reason": self.flow_reason,
                "next_step_at": iso_from_ms(self.flow.next_step_at(self.settings))
                if self.flow_active
                else None,
                # 0.12.1: heat-off rule, start of the warm period and why the hub switched off
                "heat_off_rule": "satisfied" if self.settings.heat_off_when_satisfied else "warm",
                "warm_since": iso_from_ms(self.flow.warm_since_ms),
                "heat_off_by_hub": self.flow.heat_off_by_hub,
                "heat_off_reason": self.flow.off_reason if self.flow.heat_off_by_hub else None,
            },
            "rooms": [*self._room_status],
            "warnings": [*self.warnings],
            "cycling": self.cycling_status(),
            "presence": {
                "configured": self.settings.presence_configured,
                "home": self.house_home,
                "away_since": iso_from_ms(self.presence.away_since_ms)
                if self.settings.presence_configured
                else None,
            },
            "holiday": self.config.holiday.to_dict(),
            "price": self.price_status(),
            "entities": self.house_entities(),
            "areas": self.areas_status(),
            "water_heaters": [
                self._water_heater_status(entry) for entry in self._water_heater_entries()
            ],
            "config_version": self.config_version,
        }

    def price_status(self) -> dict[str, Any]:
        """``PriceStatus``: level, its source, the weighted boost and when the level ends."""
        return {
            "enabled": self.settings.price_aware,
            "level": self.price_level,
            "source": self.price_source,
            "boost_c": weighted_price_shift(self.room_states) if self.settings.price_aware else 0.0,
            "until": iso_from_ms(self.price_until_ms),
            "dispatch_entity": self._dispatch_entity_id,
            # 0.13.0: why the dispatch is not counted as cheap ("boost" / "not_charging")
            "dispatch_ignored_reason": self.dispatch_ignored_reason,
            "charging_entity": self._charging_entity_id,
        }

    def cycling_status(self) -> dict[str, Any]:
        """``CyclingStatus``: compressor starts, median run / off and the cycle guard."""
        cycles = self.cycles.to_status()
        return {
            "running": cycles["running"],
            "starts_24h": cycles["starts_24h"],
            "starts_2h": cycles["starts_2h"],
            "median_run_min": cycles["median_run_min"],
            "median_off_min": cycles["median_off_min"],
            "guard_enabled": self.settings.cycle_guard,
            "guard_active": self.guard.active,
            "guard_since": iso_from_ms(self.guard.since_ms) if self.guard.active else None,
            "guard_until": iso_from_ms(self.guard.until_ms) if self.guard.active else None,
        }

    def diagnostics(self) -> dict[str, Any]:
        """Hub configuration and latest status for config-entry diagnostics."""
        return {
            "config": self.config.to_dict(),
            "flow": self.flow.to_dict(),
            "flow_active": self.flow_active,
            "status": self.status(),
        }

    # ------------------------------------------------------------------ configuration

    @callback
    def _config_bumped(self) -> None:
        """Save a configuration change and bump ``config_version``."""
        self.config_version += 1
        self._schedule_save()

    async def _async_config_changed(self, *, timers: bool = False) -> None:
        self._config_bumped()
        self._resubscribe()
        if timers:
            self._start_flow_timer()
        await self.async_evaluate()

    async def async_set_enabled(self, enabled: bool) -> None:
        """Master switch."""
        self.config.enabled = enabled
        await self._async_config_changed()

    async def async_save_settings(self, data: Mapping[str, Any]) -> None:
        """Apply (partial) settings; raises HubValidationError."""
        previous = self.settings
        self.config.settings = previous.merged(data)
        if previous.presence_entities != self.settings.presence_entities:
            self.presence = PresenceState()
        self._sync_presence_entity()
        if self.settings.auto_rooms and not previous.auto_rooms:
            self._sync_areas()
        elif not self.settings.auto_rooms:
            self._too_many_rooms = False
        await self._async_config_changed(
            timers=previous.control_interval_min != self.settings.control_interval_min
        )

    async def async_save_room(self, data: Mapping[str, Any]) -> Room:
        """Create or update a room; raises KeyError / HubValidationError.

        A room saved with ``follow_area`` takes its devices from its area right away, and
        that area is no longer marked *Don't manage*.
        """
        snapshot: dict[str, AreaDevices] | None = None

        def follow(room: Room) -> Room:
            nonlocal snapshot
            if not room.follow_area or room.area_id is None:
                return room
            if snapshot is None:
                snapshot = self._refresh_area_snapshot()
            area = snapshot.get(room.area_id)
            if area is None:
                raise HubValidationError("area_id", "unknown area")
            taken = {
                trv for other in self.config.rooms if other.id != room.id for trv in other.trvs
            }
            followed = apply_area(room, area, taken)
            if not followed.trvs:
                raise HubValidationError(
                    "follow_area", f"{area.name} has no radiator valves that are free to use"
                )
            return followed

        room, created = self.config.save_room(data, uuid4().hex, follow)
        if room.follow_area and room.area_id in self.config.excluded_areas:
            # following the area again: the sync must not remove the room as Don't manage
            self.config.excluded_areas.remove(room.area_id)
        self.runtime(room.id).remember_mode(room.mode)
        if created:
            self._add_room_entities(room)
        else:
            self._update_room_device(room)
        await self._async_config_changed()
        return room

    async def async_delete_room(self, room_id: str) -> None:
        """Delete a room, its entities and its device; raises KeyError.

        The room's area (if any) is marked *Don't manage* so the area sync does not create a
        room for it again.
        """
        room = self.config.remove_room(room_id)
        if room.area_id is not None and room.area_id not in self.config.excluded_areas:
            self.config.excluded_areas.append(room.area_id)
        self._drop_room(room_id)
        await self._async_config_changed()

    @callback
    def _drop_room(self, room_id: str) -> None:
        self.rooms_rt.pop(room_id, None)
        self._remove_room_entities(room_id)

    async def async_set_boost(self, room_id: str, minutes: int | None) -> None:
        """Boost a room for ``minutes`` (None = the setting, 0 = cancel); raises KeyError."""
        if self.config.room(room_id) is None:
            raise KeyError(room_id)
        if minutes is None:
            minutes = self.settings.boost_minutes
        rt = self.runtime(room_id)
        rt.boost_until_ms = _now_ms() + minutes * 60_000 if minutes > 0 else 0
        self._schedule_save()
        await self.async_evaluate()

    async def async_set_mode(self, room_id: str, mode: str) -> Room:
        """Set a room's mode (auto / comfort / eco / off); cancels a boost and an override.

        Raises KeyError.
        """
        if self.config.room(room_id) is None:
            raise KeyError(room_id)
        room, _created = self.config.save_room({"id": room_id, "mode": mode}, room_id)
        rt = self.runtime(room_id)
        rt.boost_until_ms = 0
        rt.override = None
        rt.remember_mode(mode)
        await self._async_config_changed()
        return room

    async def async_set_override(
        self,
        room_id: str,
        *,
        target: float | None = None,
        mode: str | None = None,
        duration: str | None = None,
    ) -> Room:
        """Override a room's target / mode (duration None = the settings default).

        Raises KeyError / HubValidationError.
        """
        room = self.config.room(room_id)
        if room is None:
            raise KeyError(room_id)
        now_dt = dt_util.utcnow()
        now = _datetime_ms(now_dt)
        rt = self.runtime(room_id)
        self._evaluate_schedule(room, rt, now_dt)
        until = override_until(
            duration or self.settings.override_default,
            now,
            rt.next_change[0] if rt.next_change is not None else None,
        )
        rt.override = make_override(target, mode, until)
        rt.boost_until_ms = 0
        self._schedule_save()
        await self.async_evaluate()
        return room

    async def async_clear_override(self, room_id: str) -> Room:
        """Clear a room's override; raises KeyError."""
        room = self.config.room(room_id)
        if room is None:
            raise KeyError(room_id)
        self.runtime(room_id).override = None
        self._schedule_save()
        await self.async_evaluate()
        return room

    async def async_set_holiday(self, enabled: bool, until: Any = None) -> None:
        """Holiday mode on (until an ISO date-time, None = indefinite) or off.

        Raises HubValidationError (bad / past ``until``).
        """
        self.config.holiday = Holiday.parse(enabled, until, now=dt_util.utcnow(), tz=self.time_zone)
        await self._async_config_changed()

    # ------------------------------------------------------------------ room entities / devices

    @callback
    def presence_entity_created(self) -> None:
        """Record that the *Someone home* entity exists (platform setup or later)."""
        self._presence_entity_added = True

    @callback
    def _sync_presence_entity(self) -> None:
        """Add the *Someone home* sensor when presence is configured, remove it when not."""
        from .entities import SomeoneHomeSensor  # noqa: PLC0415 - entities import this module

        if self.settings.presence_configured:
            adder = self.entry.runtime_data.entity_adders.get(Platform.BINARY_SENSOR)
            if not self._presence_entity_added and adder is not None:
                adder([SomeoneHomeSensor(self)])
            return
        self._presence_entity_added = False
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id(
            Platform.BINARY_SENSOR, DOMAIN, f"{self.device_id}_{SOMEONE_HOME_KEY}"
        )
        if entity_id is not None:
            registry.async_remove(entity_id)

    @callback
    def _add_room_entities(self, room: Room) -> None:
        from .entities import room_entities  # noqa: PLC0415 - entities import this module

        adders = self.entry.runtime_data.entity_adders
        for platform in (Platform.CLIMATE, Platform.BINARY_SENSOR, Platform.SENSOR):
            adder = adders.get(platform)
            entities = room_entities(self, room, platform)
            if adder is not None and entities:
                adder(entities)

    @callback
    def _update_room_device(self, room: Room) -> None:
        registry = dr.async_get(self.hass)
        device = registry.async_get_device_by_identifier(
            (DOMAIN, room_device_identifier(self.device_id, room.id)), self.entry.entry_id
        )
        if device is not None and device.name != room.name:
            registry.async_update_device(device.id, name=room.name)

    @callback
    def _remove_room_entities(self, room_id: str) -> None:
        entities = er.async_get(self.hass)
        for platform, kind in ROOM_ENTITY_KINDS:
            entity_id = entities.async_get_entity_id(
                platform, DOMAIN, room_unique_id(self.device_id, room_id, kind)
            )
            if entity_id is not None:
                entities.async_remove(entity_id)
        devices = dr.async_get(self.hass)
        device = devices.async_get_device_by_identifier(
            (DOMAIN, room_device_identifier(self.device_id, room_id)), self.entry.entry_id
        )
        if device is not None:
            devices.async_remove_device(device.id)

    @callback
    def _remove_orphan_devices(self) -> None:
        """Remove room devices whose room no longer exists (e.g. a lost Store)."""
        prefix = room_device_identifier(self.device_id, "")
        known = {room_device_identifier(self.device_id, room.id) for room in self.config.rooms}
        devices = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(devices, self.entry.entry_id):
            for domain, identifier in device.identifiers:
                if domain == DOMAIN and identifier.startswith(prefix) and identifier not in known:
                    self._remove_room_entities(identifier.removeprefix(prefix))
                    break

    # ------------------------------------------------------------------ water heaters (Fjord)

    def _water_heater_entries(self) -> list[ConfigEntry[Any]]:
        """Other loaded entries of this integration that are water heaters without a hub."""
        result: list[ConfigEntry[Any]] = []
        for entry in self.hass.config_entries.async_loaded_entries(DOMAIN):
            if entry.entry_id == self.entry.entry_id:
                continue
            profile = getattr(getattr(entry, "runtime_data", None), "profile", None)
            if profile is None or profile.water_heater is None:
                continue
            if "space_heating" in profile.features:
                continue
            result.append(entry)
        return result

    @callback
    def _resubscribe_water_heaters(self) -> None:
        """Push the status when a water heater's coordinator or smart manager updates."""
        while self._water_unsubs:
            self._water_unsubs.pop()()
        for entry in self._water_heater_entries():
            runtime = entry.runtime_data
            self._water_unsubs.append(runtime.coordinator.async_add_listener(self._notify_status))
            if runtime.smart is not None:
                self._water_unsubs.append(runtime.smart.async_add_listener(self._notify_status))

    @callback
    def _on_config_entry_changed(self, _change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain != DOMAIN or entry.entry_id == self.entry.entry_id or not self._started:
            return
        self._resubscribe_water_heaters()
        self._notify_status()

    def _water_heater_status(self, entry: ConfigEntry[Any]) -> dict[str, Any]:
        """``WaterHeaterStatus`` of a Fjord entry (read only; null where unknown)."""
        runtime = entry.runtime_data
        coordinator = runtime.coordinator
        profile = runtime.profile
        smart = runtime.smart
        values: Mapping[str, Any] = smart.values if smart is not None else {}
        available = coordinator.connected

        def live(key: str) -> Any:
            return coordinator.get_value(key) if available else None

        def num(value: Any) -> float | None:
            return _float(value) if value is not None else None

        def flag(value: Any) -> bool | None:
            return value if isinstance(value, bool) else None

        work_mode = live("work_mode")
        fault = live("fault")
        power_w: Any = None
        if available and profile.energy_total_key:
            power_w = coordinator.interval_power(profile.energy_total_key)
        if power_w is None and available:
            power_w = values.get("measured_power")
        device = dr.async_get(self.hass).async_get_device_by_identifier(
            (DOMAIN, coordinator.device_id), entry.entry_id
        )
        return {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "model": profile.name,
            "device_id": device.id if device is not None else None,
            "available": available,
            "power": flag(live("power")),
            "work_mode": work_mode if work_mode in ("eco", "auto", "boost") else None,
            "water_temp": num(live("water_temperature")),
            "setpoint": num(live("compressor_setpoint")),
            "compressor_running": flag(live("compressor_running")),
            "heater_running": flag(live("heater_running")),
            "defrost": flag(live("defrost")),
            "fault_active": flag(live("fault_active")),
            "fault": fault.upper() if isinstance(fault, str) and fault != "err_none" else None,
            "power_w": num(power_w),
            "energy_today_kwh": num(smart.energy_today_kwh()) if smart is not None else None,
            "cost_today": num(values.get("energy_cost_daily")),
            "cop_last_cycle": num(values.get("hot_water_cop_last_cycle")),
            "cop_7d": num(values.get("hot_water_cop_7d")),
            "schedule": self._dhw_status(entry.entry_id),
            "entities": {
                name: self._water_heater_entity(name, platform, key, coordinator.device_id, smart)
                for name, (platform, key) in WATER_HEATER_ENTITY_KEYS.items()
            },
        }

    def _water_heater_entity(
        self, name: str, platform: str, key: str, device_id: str, smart: Any
    ) -> str | None:
        """Entity id of a water heater status entity (daily energy: the real source, 0.10.0)."""
        if name == "energy_today" and smart is not None:
            return next(
                (
                    entity_id
                    for daily_key in smart.daily_energy_keys()
                    if (entity_id := self._entity_id("sensor", f"{device_id}_{daily_key}"))
                ),
                None,
            )
        return self._entity_id(platform, f"{device_id}_{key}")

    # ---- hot water schedule (0.13.0, :mod:`..core.hub.dhw`)

    def _dhw_device(self, entry: ConfigEntry[Any]) -> DhwDevice | None:
        """Return what a Fjord reports, None when its profile cannot be scheduled."""
        runtime = entry.runtime_data
        coordinator = runtime.coordinator
        profile = runtime.profile
        if profile.find(KEY_HEAT_PUMP) is None or profile.find(KEY_SETPOINT) is None:
            return None

        def present(key: str) -> bool:
            defn = profile.find(key)
            return defn is not None and coordinator.has_dp(defn.dp)

        if not present(KEY_HEAT_PUMP):
            return None
        available = coordinator.connected

        def flag(key: str) -> bool | None:
            value = coordinator.get_value(key) if available else None
            return value if isinstance(value, bool) else None

        def num(key: str) -> float | None:
            return _float(coordinator.get_value(key)) if available else None

        heater = profile.water_heater
        return DhwDevice(
            available=available,
            water_temp=num("water_temperature"),
            heat_pump_enabled=flag(KEY_HEAT_PUMP),
            heater_enabled=flag(KEY_HEATER),
            setpoint=num(KEY_SETPOINT),
            heater_setpoint=num(KEY_HEATER_SETPOINT),
            disinfection_active=available
            and coordinator.get_value("disinfection_state") == "active",
            has_heater=present(KEY_HEATER),
            has_heater_setpoint=present(KEY_HEATER_SETPOINT),
            max_setpoint=float(heater.max_temp) if heater is not None else 63.0,
        )

    def _evaluate_dhw(
        self, now: float, timeline: PriceTimeline, cheap_now: bool, due: list[float]
    ) -> list[tuple[str, dict[str, Any]]]:
        """Plan the hot water schedule of every Fjord; returns the writes per entry."""
        active = self.config.enabled and self.settings.dhw_schedule != "off"
        if active != self._dhw_active:
            _LOGGER.info(
                "%s: hot water schedule %s",
                self.entry.title,
                "on (Fjord heated in cheap periods)"
                if active
                else "off: the Fjord water heaters are left as they are",
            )
            self._dhw_active = active
            self._schedule_save()
        settings = DhwSettings.from_settings(self.settings)
        if not active:
            settings = DhwSettings()  # mode "off": clears the runtime, writes nothing
        writes: list[tuple[str, dict[str, Any]]] = []
        plans: dict[str, DhwPlan] = {}
        for entry in self._water_heater_entries():
            device = self._dhw_device(entry)
            if device is None:
                continue
            rt = self._dhw.setdefault(entry.entry_id, DhwRuntime())
            before = rt.to_dict()
            plan = plan_dhw(
                settings,
                rt,
                device,
                cheap_now=cheap_now,
                timeline=timeline,
                now_ms=now,
                tz=self.time_zone,
            )
            plans[entry.entry_id] = plan
            for line in plan.log:
                _LOGGER.info("%s: hot water schedule: %s", entry.title, line)
            if plan.writes:
                writes.append((entry.entry_id, dict(plan.writes)))
            if plan.due_ms is not None and active:
                due.append(plan.due_ms)
            if rt.to_dict() != before:
                self._schedule_save()
        self._dhw_plans = plans
        return writes

    async def _async_write_dhw(self, entry_id: str, values: dict[str, Any]) -> None:
        """Write a Fjord through its coordinator (same path as its own entities)."""
        entry = self.hass.config_entries.async_get_entry(entry_id)
        rt = self._dhw.get(entry_id)
        if entry is None or rt is None or entry not in self._water_heater_entries():
            return
        title = entry.title
        try:
            async with asyncio.timeout(TRV_WRITE_TIMEOUT):
                await entry.runtime_data.coordinator.async_write_values(values)
        except Exception as err:  # noqa: BLE001 - retried at the next evaluation
            rt.write_failed(_now_ms())
            _LOGGER.warning(
                "%s: hot water schedule: writing %s failed: %s (retrying in a minute)",
                title,
                values,
                err,
            )
            self._schedule_save()
            return
        _LOGGER.info("%s: hot water schedule wrote %s", title, values)
        self._schedule_save()
        self._notify_status()

    def _dhw_status(self, entry_id: str) -> dict[str, Any]:
        """``WaterHeaterStatus.schedule``."""
        plan = self._dhw_plans.get(entry_id)
        rt = self._dhw.get(entry_id)
        mode = self.settings.dhw_schedule if self.config.enabled else "off"
        if plan is None:
            return {
                "mode": mode,
                "state": "off",
                "next_start": None,
                "target": None,
                "user_override": False,
            }
        return {
            "mode": mode,
            "state": plan.state,
            "next_start": iso_from_ms(plan.next_start_ms),
            "target": plan.target,
            "user_override": rt.user_override if rt is not None else False,
        }

    # ------------------------------------------------------------------ areas

    def _area_entities(self) -> list[AreaEntity]:
        """Climate / sensor / binary sensor registry entities with their resolved area."""
        entities = er.async_get(self.hass)
        devices = dr.async_get(self.hass)
        own_devices = {
            device.id for device in dr.async_entries_for_config_entry(devices, self.entry.entry_id)
        }
        conflict_text: str | None = None
        result: list[AreaEntity] = []
        for entry in entities.entities.values():
            if entry.domain not in (CLIMATE_DOMAIN, "sensor", "binary_sensor"):
                continue
            area = entry.area_id
            if area is None and entry.device_id is not None:
                device = devices.async_get(entry.device_id)
                area = device.area_id if device is not None else None
            if area is None:
                continue
            state = self.hass.states.get(entry.entity_id)
            device_class = (
                (state.attributes.get("device_class") if state is not None else None)
                or entry.device_class
                or entry.original_device_class
            )
            conflict = False
            valve_hint = False
            names: tuple[str, ...] = ()
            hvac_modes: tuple[str, ...] = ()
            if entry.domain == CLIMATE_DOMAIN and entry.platform not in CONFLICT_PLATFORMS:
                if conflict_text is None:
                    conflict_text = _conflict_config_text(self.hass)
                conflict = bool(conflict_text) and (
                    re.search(re.escape(entry.entity_id) + r"(?![a-z0-9_])", conflict_text)
                    is not None
                )
                attributes = state.attributes if state is not None else {}
                valve_hint = any(name in attributes for name in VALVE_ATTRIBUTES) or (
                    find_valve_entity(self.hass, entry.entity_id) is not None
                )
                device = devices.async_get(entry.device_id) if entry.device_id else None
                names = tuple(
                    text
                    for text in (
                        entry.name,
                        entry.original_name,
                        device.model if isinstance(device, dr.DeviceEntry) else None,
                        device.name if device is not None else None,
                        device.name_by_user if device is not None else None,
                    )
                    if isinstance(text, str) and text
                )
                modes = attributes.get(ATTR_HVAC_MODES)
                if isinstance(modes, (list, tuple)):
                    hvac_modes = tuple(str(mode) for mode in modes)
            result.append(
                AreaEntity(
                    entity_id=entry.entity_id,
                    area_id=area,
                    platform=entry.platform,
                    device_id=entry.device_id,
                    device_class=device_class if isinstance(device_class, str) else None,
                    disabled=entry.disabled_by is not None,
                    own=entry.platform == DOMAIN or entry.device_id in own_devices,
                    conflict=conflict,
                    valve_hint=valve_hint,
                    names=names,
                    hvac_modes=hvac_modes,
                )
            )
        return result

    @callback
    def _refresh_area_snapshot(self) -> dict[str, AreaDevices]:
        """Rebuild (and cache) the devices of every area, one pass over the registries."""
        areas = {area.id: area.name for area in ar.async_get(self.hass).async_list_areas()}
        self._area_snapshot = area_snapshot(
            self._area_entities(),
            areas,
            CONFLICT_PLATFORMS,
            lambda trv: find_valve_entity(self.hass, trv),
        )
        return self._area_snapshot

    @callback
    def _sync_areas(self) -> AreaSyncResult | None:
        """Refresh the area snapshot and, with ``auto_rooms`` on, sync the rooms with it.

        Applies the result (room entities added / removed, devices renamed) without saving;
        returns None when ``auto_rooms`` is off.
        """
        snapshot = self._refresh_area_snapshot()
        if not self.settings.auto_rooms:
            self._too_many_rooms = False
            return None
        result = sync_rooms(
            self.config.rooms, snapshot, self.config.excluded_areas, lambda: uuid4().hex
        )
        if result.skipped and not self._too_many_rooms:
            _LOGGER.warning(
                "%s: heating hub has %d rooms; no room created for areas %s",
                self.entry.title,
                len(result.rooms),
                ", ".join(snapshot[area_id].name for area_id in result.skipped),
            )
        self._too_many_rooms = bool(result.skipped)
        if not result.changed:
            return result
        before = {room.id: room for room in self.config.rooms}
        self.config.rooms = result.rooms
        for room_id in result.removed:
            _LOGGER.info(
                "%s: heating hub room %s removed (its area is gone or has no radiator valves)",
                self.entry.title,
                before[room_id].name,
            )
            self._drop_room(room_id)
        for room in result.rooms:
            if room.id in result.created:
                _LOGGER.info(
                    "%s: heating hub room %s created from its area (%d radiator valves)",
                    self.entry.title,
                    room.name,
                    len(room.trvs),
                )
                self.runtime(room.id).remember_mode(room.mode)
                self._add_room_entities(room)
            elif room.id in result.updated:
                _LOGGER.info(
                    "%s: heating hub room %s updated from its area", self.entry.title, room.name
                )
                self._update_room_device(room)
        return result

    async def async_sync_areas(self) -> AreaSyncResult | None:
        """Sync the rooms with the areas now (None when ``auto_rooms`` is off)."""
        result = self._sync_areas()
        if result is not None and result.changed:
            await self._async_config_changed()
        else:
            self._notify_status()
        return result

    async def async_set_area_excluded(self, area_id: str, excluded: bool) -> None:
        """Mark an area *Don't manage* (its area-following room is deleted) or manage it again."""
        if excluded:
            if area_id not in self.config.excluded_areas:
                self.config.excluded_areas.append(area_id)
            for room in [r for r in self.config.rooms if r.area_id == area_id]:
                if room.follow_area or room.auto_created:
                    self.config.remove_room(room.id)
                    self._drop_room(room.id)
        else:
            if area_id in self.config.excluded_areas:
                self.config.excluded_areas.remove(area_id)
            self._sync_areas()
        await self._async_config_changed()

    @callback
    def _on_registry_updated(self, event: Event[Any]) -> None:
        self._schedule_area_sync()
        if event.event_type == er.EVENT_ENTITY_REGISTRY_UPDATED and self._started:
            entity_id = event.data.get("entity_id")
            old_entity_id = event.data.get("old_entity_id")
            if (
                any(
                    isinstance(value, str)
                    and (value == self._dispatch_entity_id or value.endswith(DISPATCH_SUFFIX))
                    for value in (entity_id, old_entity_id)
                )
                and self._resolve_dispatch_entity() != self._dispatch_entity_id
            ) or (
                self._dispatch_entity_id is not None
                and any(
                    isinstance(value, str) and value.startswith("binary_sensor.")
                    for value in (entity_id, old_entity_id)
                )
                and self._resolve_charging_entity() != self._charging_entity_id
            ):
                self._resubscribe()
                self._schedule_evaluate(EVALUATE_DELAY)

    @callback
    def _schedule_area_sync(self) -> None:
        """Sync with the areas soon (debounced: an already pending sync is kept)."""
        if self._area_unsub is not None or not self._started:
            return

        async def _run(_now: datetime) -> None:
            self._area_unsub = None
            if self._started:
                await self.async_sync_areas()

        self._area_unsub = async_call_later(self.hass, AREA_SYNC_DELAY, _run)

    def areas_status(self) -> list[dict[str, Any]]:
        """Areas with radiator valves (or a room / exclusion) from the last area snapshot."""
        rooms = {room.area_id: room for room in reversed(self.config.rooms) if room.area_id}
        excluded = set(self.config.excluded_areas)
        result: list[dict[str, Any]] = []
        for area in sorted(
            self._area_snapshot.values(), key=lambda a: (a.name.casefold(), a.area_id)
        ):
            room = rooms.get(area.area_id)
            if not area.trvs and room is None and area.area_id not in excluded:
                continue
            result.append(
                {
                    "area_id": area.area_id,
                    "name": area.name,
                    "trv_count": len(area.trvs),
                    "room_id": room.id if room is not None else None,
                    "excluded": area.area_id in excluded,
                }
            )
        return result

    def suggest_for_area(self, area_id: str) -> dict[str, Any]:
        """TRVs, temperature sensors, window sensors and valve entities of an area."""
        area = self._refresh_area_snapshot().get(area_id)
        return (area or AreaDevices(area_id, area_id)).suggestion()
