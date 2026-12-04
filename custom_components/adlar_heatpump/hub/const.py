"""Constants of the heating hub."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from ..const import DOMAIN

HUB_STORE_VERSION: Final = 3  # 2: schedules, presence, holiday (0.7.0); 3: learning (0.8.0)
HUB_SAVE_DELAY: Final = 2  # seconds (debounced Store writes)
EVALUATE_DELAY: Final = 1.0  # seconds after a watched entity changed
FIRST_EVALUATE_DELAY: Final = 15.0  # seconds after start (other integrations still loading)
TICK_INTERVAL: Final = timedelta(seconds=60)  # safety re-evaluation
STATUS_THROTTLE: Final = 1.0  # seconds between status pushes to one subscription
TRV_WRITE_TIMEOUT: Final = 30.0  # seconds
SENSOR_STALE_MS: Final = 3 * 3_600_000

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
    "energy_today": ("external_energy_daily", "energy_today"),
    "cost_today": ("energy_cost_daily",),
}
