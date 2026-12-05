"""Constants for the Adlar Heat Pump integration."""

from datetime import timedelta
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "adlar_heatpump"
MANUFACTURER: Final = "Adlar"

# Config entry data keys
CONF_DEVICE_ID: Final = "device_id"
CONF_LOCAL_KEY: Final = "local_key"
CONF_PROTOCOL_VERSION: Final = "protocol_version"
CONF_MODEL: Final = "model"

# Config flow sections / options
SECTION_ADVANCED: Final = "advanced"
SECTION_CONNECTION: Final = "connection"
CONF_HEARTBEAT_INTERVAL: Final = "heartbeat_interval"
# Installation (profiles with space heating and hot water, see profiles.dhw_enabled)
SECTION_INSTALLATION: Final = "installation"
CONF_HOT_WATER_TANK: Final = "hot_water_tank"
# Smart Life / Tuya Smart sign-in (config flow only, never stored in an entry)
CONF_USER_CODE: Final = "user_code"
CONF_CLOUD_DEVICE: Final = "device"

PROTOCOL_AUTO: Final = "auto"
PROTOCOL_VERSIONS: Final = ("3.3", "3.4", "3.5")
PROTOCOL_CHOICES: Final = (PROTOCOL_AUTO, *PROTOCOL_VERSIONS)

MODEL_AURORA: Final = "aurora"
MODEL_FJORD_PRO: Final = "fjord_pro"
MODEL_FJORD: Final = "fjord"

# Connection behaviour (ported from lib/tuya/constants.ts, minus tuyapi workarounds)
DEFAULT_HEARTBEAT_INTERVAL: Final = 10  # seconds
MIN_HEARTBEAT_INTERVAL: Final = 5
MAX_HEARTBEAT_INTERVAL: Final = 60
FULL_REFRESH_INTERVAL: Final = timedelta(minutes=15)  # DPS_REFRESH_INTERVAL_MS
STALE_DATA_THRESHOLD: Final = timedelta(minutes=15)  # STALE_CONNECTION_THRESHOLD_MS
WATCHDOG_INTERVAL: Final = timedelta(minutes=1)
RECONNECT_FIRST_DELAY: Final = 1.0  # seconds, quick retry before marking unavailable
RECONNECT_BASE_DELAY: Final = 5.0  # seconds
RECONNECT_MAX_DELAY: Final = 300.0  # seconds
COMMAND_TIMEOUT: Final = 5.0  # socket timeout for status/set/heartbeat
RECEIVE_TIMEOUT: Final = 2.0  # socket timeout for a single receive() poll
PROBE_TIMEOUT: Final = 20.0  # overall timeout for one config-flow probe
LAN_DISCOVERY_TIMEOUT: Final = 25.0  # tinytuya broadcast scan (SCANTIME 18 s) plus margin
KEY_ERROR_ISSUE_THRESHOLD: Final = 3  # consecutive decrypt/version failures -> repair issue
# Following the device to a new IP address (UDP broadcast scan, see discovery.py)
REDISCOVERY_FAILURE_THRESHOLD: Final = 3  # consecutive connection failures before a scan
REDISCOVERY_MIN_INTERVAL: Final = timedelta(minutes=10)  # per device
UNREACHABLE_ISSUE_AFTER: Final = timedelta(minutes=30)

ISSUE_INVALID_KEY: Final = "invalid_key_or_version"
ISSUE_ELECTRIC_ONLY: Final = "electric_only_heating"
ISSUE_COMPRESSOR_PROTECTION: Final = "compressor_protection"
ISSUE_DEVICE_FAULT: Final = "device_fault"
ISSUE_DEVICE_UNREACHABLE: Final = "device_unreachable"
ISSUE_HEATING_CURVE: Final = "heating_curve_overrides_setpoint"

# Bus event of the integration (type = Homey trigger id, e.g. "fault_detected")
EVENT_ADLAR: Final = "adlar_heatpump_event"

STORAGE_VERSION: Final = 1

PLATFORMS: Final[list[Platform]] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.WATER_HEATER,
]
