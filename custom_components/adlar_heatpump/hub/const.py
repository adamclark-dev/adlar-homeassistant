"""Constants of the heating hub."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from ..const import DOMAIN

# 2: schedules, presence, holiday (0.7.0); 3: learning (0.8.0); 4: rooms from areas (0.9.0);
# 5: TRV external sensor, compressor cycles and cycle guard (0.10.0); 6: TRV back-off (0.11.0);
# 7: comfort dip and dispatch entity settings (0.12.0)
HUB_STORE_VERSION: Final = 7
HUB_SAVE_DELAY: Final = 2  # seconds (debounced Store writes)
EVALUATE_DELAY: Final = 1.0  # seconds after a watched entity changed
FIRST_EVALUATE_DELAY: Final = 15.0  # seconds after start (other integrations still loading)
TICK_INTERVAL: Final = timedelta(seconds=60)  # safety re-evaluation
STATUS_THROTTLE: Final = 1.0  # seconds between status pushes to one subscription
TRV_WRITE_TIMEOUT: Final = 30.0  # seconds
SENSOR_STALE_MS: Final = 3 * 3_600_000
AREA_SYNC_DELAY: Final = 10.0  # seconds after an area / device / entity registry change

# integrations that also control TRVs (best-effort conflict detection)
CONFLICT_PLATFORMS: Final = ("better_thermostat", "roommind")
CONFLICT_NAMES: Final = {"better_thermostat": "Better Thermostat", "roommind": "RoomMind"}

# panel
PANEL_URL_PATH: Final = "adlar-heating"
PANEL_COMPONENT: Final = "adlar-heating-panel"
PANEL_TITLE: Final = "Heating"
PANEL_ICON: Final = "mdi:home-thermometer"
STATIC_URL: Final = "/adlar_heatpump_static"
PANEL_FILE: Final = "adlar-heating-panel.js"

# bus event types (``adlar_heatpump_event``)
EVENT_HUB_HEAT_ON: Final = "hub_heat_on"
EVENT_HUB_HEAT_OFF: Final = "hub_heat_off"

# house entity key of the compressor starts sensor (0.10.0)
COMPRESSOR_STARTS_KEY: Final = "hub_compressor_starts"


def hub_store_key(entry_id: str) -> str:
    """Store key of the heating hub configuration and state."""
    return f"{DOMAIN}.{entry_id}.hub"


def room_device_identifier(device_id: str, room_id: str) -> str:
    """Device registry identifier of a room."""
    return f"{device_id}_room_{room_id}"


def room_unique_id(device_id: str, room_id: str, kind: str) -> str:
    """Return the unique id of a room entity (kind: climate / calling / window / valve / rate)."""
    return f"{device_id}_hub_room_{room_id}_{kind}"


# (platform, kind) of the per-room entities
ROOM_ENTITY_KINDS: Final = (
    ("climate", "climate"),
    ("binary_sensor", "calling"),
    ("binary_sensor", "window"),
    ("sensor", "valve"),
    ("sensor", "rate"),
)

# water heater (Fjord) status ``entities`` (0.9.0): name -> (platform, key), unique id =
# <device id>_<key> (the hub writes a water heater only through its hot water schedule, 0.13.0)
WATER_HEATER_ENTITY_KEYS: Final[dict[str, tuple[str, str]]] = {
    "water_heater": ("water_heater", "water_heater"),  # water_heater.WATER_HEATER_KEY
    "water_temp": ("sensor", "water_temperature"),
    "setpoint": ("number", "compressor_setpoint"),  # not an entity on current profiles
    "power": ("sensor", "total_power"),
    "energy": ("sensor", "energy_total"),
    # default only: the hub takes the smart manager's daily_energy_keys() (0.10.0)
    "energy_today": ("sensor", "external_energy_daily"),
    "cost_today": ("sensor", "energy_cost_daily"),
    "cop_7d": ("sensor", "hot_water_cop_7d"),
}

# house entity keys (unique id = <device id>_<key>) added in 0.7.0
HOLIDAY_KEY: Final = "hub_holiday"
SOMEONE_HOME_KEY: Final = "hub_someone_home"

# house status ``entities`` (panel history / statistics): name -> sensor keys (unique id =
# <device id>_<key>), the first existing enabled entity wins
HOUSE_ENTITY_KEYS: Final[dict[str, tuple[str, ...]]] = {
    "demand": ("hub_heat_demand",),
    "flow_adjustment": ("hub_flow_adjustment",),
    "flow_temp": ("outlet_temperature",),
    "return_temp": ("inlet_temperature",),
    "outdoor_temp": ("ambient_temperature",),
    # default only: the hub takes the smart manager's daily_energy_keys() (0.10.0)
    "energy_today": ("energy_today", "external_energy_daily"),
    "cost_today": ("energy_cost_daily",),
}
