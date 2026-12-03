"""Smart Life / Tuya Smart QR sign-in, used only by the config flow.

The cloud is used once, during setup or reconfigure, to read the device ID and local key
of the user's devices; runtime communication stays local. Access tokens live only on the
config flow instance and are never stored in a config entry or logged (nor are local keys).

All functions here are blocking (``requests`` / UDP sockets): call them through
``hass.async_add_executor_job``.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

import tinytuya
from tuya_sharing import LoginControl, Manager, SharingTokenListener

from .const import MODEL_AURORA, MODEL_FJORD, MODEL_FJORD_PRO, PROTOCOL_AUTO, PROTOCOL_VERSIONS

_LOGGER = logging.getLogger(__name__)

# The SDK logs whole decrypted API responses (access tokens, local keys) at debug level and
# adds its own stream handler; silence it like Home Assistant core's Tuya integration does.
# Deliberately not listed under "loggers" in the manifest, so enabling debug logging for this
# integration does not turn it back on.
logging.getLogger("tuya_sharing").setLevel(logging.CRITICAL)

# Client id and schema of Home Assistant core's Tuya integration
# (homeassistant/components/tuya/const.py): the only app registration Tuya accepts for the
# "Home Assistant" QR login in Smart Life / Tuya Smart.
TUYA_CLIENT_ID = "HA_3y9q4ak7g4ephrvke"
TUYA_SCHEMA = "haauthorize"
QR_PREFIX = "tuyaSmart--qrLogin?token="

# Tuya categories of gateways / hubs: they have no heat pump data points.
_HUB_CATEGORIES = frozenset({"wg", "wg2", "wfcon"})


class CloudError(Exception):
    """A Smart Life / Tuya Smart cloud request failed."""

    def __init__(self, message: str, code: str = "") -> None:
        """Initialise with the message and code returned by the cloud."""
        super().__init__(message)
        self.message = message
        self.code = code

    @property
    def white_label(self) -> bool:
        """Whether the account belongs to a white-label (branded) Tuya app."""
        return "designated app" in self.message.lower()


@dataclass(frozen=True, slots=True)
class CloudDevice:
    """A device from the user's Smart Life / Tuya Smart account."""

    id: str
    name: str
    local_key: str
    product_name: str
    product_id: str
    category: str
    online: bool


@dataclass(frozen=True, slots=True)
class LanDevice:
    """Result of the local network broadcast scan."""

    host: str | None
    protocol: str


class _NoopTokenListener(SharingTokenListener):  # type: ignore[misc]
    """Token refreshes are not persisted: the tokens live only for the flow."""

    def update_token(self, token_info: dict[str, Any]) -> None:
        """Ignore refreshed tokens."""


def _error_from(response: Any) -> CloudError:
    if not isinstance(response, dict):
        return CloudError("Unknown error")
    return CloudError(str(response.get("msg") or "Unknown error"), str(response.get("code", "")))


class CloudLogin:
    """QR login session (one per config flow)."""

    def __init__(self) -> None:
        """Create the HTTP session."""
        self._login = LoginControl()

    def request_qr_token(self, user_code: str) -> str:
        """Request a QR login token for a user code (raises CloudError)."""
        try:
            response = self._login.qr_code(TUYA_CLIENT_ID, TUYA_SCHEMA, user_code)
        except Exception as err:  # requests / JSON errors
            raise CloudError(str(err)) from err
        if not isinstance(response, dict) or not response.get("success"):
            raise _error_from(response)
        return str(response["result"]["qrcode"])

    def login(self, token: str, user_code: str) -> dict[str, Any]:
        """Return the login info once the QR code was scanned and confirmed (raises CloudError).

        The result contains access tokens: keep it on the flow only, never store or log it.
        """
        try:
            success, info = self._login.login_result(token, TUYA_CLIENT_ID, user_code)
        except Exception as err:  # requests / JSON errors
            raise CloudError(str(err)) from err
        if not success or not isinstance(info, dict):
            raise _error_from(info)
        return info


def list_devices(login_info: dict[str, Any], user_code: str) -> list[CloudDevice]:
    """List the account's devices that can be reached locally (raises CloudError).

    Devices without a local key and hub / sub-devices are left out.
    """
    try:
        manager = Manager(
            TUYA_CLIENT_ID,
            user_code,
            login_info["terminal_id"],
            login_info["endpoint"],
            {
                "t": login_info["t"],
                "uid": login_info["uid"],
                "expire_time": login_info["expire_time"],
                "access_token": login_info["access_token"],
                "refresh_token": login_info["refresh_token"],
            },
            _NoopTokenListener(),
        )
        manager.update_device_cache()
        raw_devices = list(manager.device_map.values())
    except Exception as err:  # SDK raises bare exceptions and TypeErrors
        message = getattr(err, "error_message", None) or str(err) or type(err).__name__
        raise CloudError(str(message), str(getattr(err, "error_code", ""))) from err

    devices: list[CloudDevice] = []
    for raw in raw_devices:
        local_key = str(getattr(raw, "local_key", "") or "")
        category = str(getattr(raw, "category", "") or "")
        if not local_key or getattr(raw, "sub", False) or category in _HUB_CATEGORIES:
            continue
        devices.append(
            CloudDevice(
                id=str(raw.id),
                name=str(getattr(raw, "name", "") or raw.id),
                local_key=local_key,
                product_name=str(getattr(raw, "product_name", "") or ""),
                product_id=str(getattr(raw, "product_id", "") or ""),
                category=category,
                online=bool(getattr(raw, "online", False)),
            )
        )
    _LOGGER.debug("Cloud account lists devices %s", [device.id for device in devices])
    return devices


def protocol_from_version(version: Any) -> str:
    """Map the version from a LAN broadcast (3.3, "3.4", ...) to a protocol option."""
    try:
        text = f"{float(version):.1f}"
    except TypeError, ValueError:
        return PROTOCOL_AUTO
    return text if text in PROTOCOL_VERSIONS else PROTOCOL_AUTO


def find_on_lan(device_id: str) -> LanDevice:
    """Listen for the device's UDP broadcast (tinytuya scan, ~18 s when not found)."""
    found = tinytuya.find_device(dev_id=device_id)
    host = found.get("ip") if isinstance(found, dict) else None
    if not host:
        return LanDevice(None, PROTOCOL_AUTO)
    return LanDevice(str(host), protocol_from_version(found.get("version")))


def guess_model(device: CloudDevice) -> str | None:
    """Preselect a model only when the product clearly names it."""
    product = device.product_name.lower()
    if device.product_id == "f18e1s" or "fjord pro" in product:
        return MODEL_FJORD_PRO
    if "fjord" in product:
        return MODEL_FJORD
    if "aurora" in product:
        return MODEL_AURORA
    return None
