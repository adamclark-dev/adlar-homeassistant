"""Find a Tuya device on the local network by its UDP broadcast, and follow IP changes.

Tuya devices broadcast their address on UDP 6666 / 6667 (and 7000 for 3.5) every few
seconds; ``tinytuya.find_device`` listens for those broadcasts (blocking, ~18 s when the
device is not found). It binds the UDP ports, so only one scan runs at a time in the whole
process (one lock per event loop, held until the blocking scan really ended, also when the
caller stopped waiting).

:class:`DeviceRediscovery` runs a scan when the connection keeps failing with connection
errors (never for key / version errors), at most once per 10 minutes per device, moves the
client to the new address and stores it in the config entry (no reload). When the device
has been unreachable for 30 minutes and the scan does not find it, it raises the
``device_unreachable`` repair issue (removed on reconnect and on unload).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import time
from typing import TYPE_CHECKING, Any
import weakref

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
import tinytuya

from .const import (
    DOMAIN,
    ISSUE_DEVICE_UNREACHABLE,
    LAN_DISCOVERY_TIMEOUT,
    PROTOCOL_AUTO,
    PROTOCOL_VERSIONS,
    REDISCOVERY_FAILURE_THRESHOLD,
    REDISCOVERY_MIN_INTERVAL,
    UNREACHABLE_ISSUE_AFTER,
)
from .tuya_client import TuyaClientError, TuyaErrorKind

if TYPE_CHECKING:
    from . import AdlarConfigEntry
    from .tuya_client import TuyaLocalClient

_LOGGER = logging.getLogger(__name__)

# one scan at a time per event loop (= process wide in Home Assistant)
_SCAN_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)
# monotonic time of the last scan per device id (rate limit across setup retries and runtime)
_LAST_SCAN: dict[str, float] = {}


@dataclass(frozen=True, slots=True)
class LanDevice:
    """Result of the local network broadcast scan."""

    host: str | None
    protocol: str


def protocol_from_version(version: Any) -> str:
    """Map the version from a LAN broadcast (3.3, "3.4", ...) to a protocol option."""
    try:
        text = f"{float(version):.1f}"
    except TypeError, ValueError:
        return PROTOCOL_AUTO
    return text if text in PROTOCOL_VERSIONS else PROTOCOL_AUTO


def find_on_lan(device_id: str) -> LanDevice:
    """Listen for the device's UDP broadcast (blocking: executor only, ~18 s if not found)."""
    found = tinytuya.find_device(dev_id=device_id)
    host = found.get("ip") if isinstance(found, dict) else None
    if not host:
        return LanDevice(None, PROTOCOL_AUTO)
    return LanDevice(str(host), protocol_from_version(found.get("version")))


def _scan_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    if (lock := _SCAN_LOCKS.get(loop)) is None:
        lock = _SCAN_LOCKS[loop] = asyncio.Lock()
    return lock


async def async_find_on_lan(
    hass: HomeAssistant,
    device_id: str,
    *,
    timeout: float = LAN_DISCOVERY_TIMEOUT,  # noqa: ASYNC109 - covers waiting for the lock too
    scan: Callable[[str], LanDevice] = find_on_lan,
) -> LanDevice:
    """Scan for a device (one scan at a time); never raises, an empty host = not found."""
    _LAST_SCAN[device_id] = time.monotonic()
    lock = _scan_lock()
    try:
        async with asyncio.timeout(timeout):
            await lock.acquire()
            try:
                future = hass.async_add_executor_job(scan, device_id)
            except BaseException:
                lock.release()
                raise
            # the scan binds the UDP ports: keep the lock until it really ended
            future.add_done_callback(lambda _future: lock.release())
            return await asyncio.shield(future)
    except TimeoutError:
        _LOGGER.debug("Device %s not found on the local network in time", device_id)
    except Exception:  # discovery is best effort (OSError, scanner errors)
        _LOGGER.debug("Local network scan for %s failed", device_id, exc_info=True)
    return LanDevice(None, PROTOCOL_AUTO)


async def async_find_device_ip(
    hass: HomeAssistant, device_id: str, *, rate_limited: bool = True
) -> tuple[str, str] | None:
    """Return ``(ip, protocol)`` of a device on the local network, or None.

    With ``rate_limited`` (default) at most one scan per device per 10 minutes runs; a
    skipped scan returns None.
    """
    if rate_limited and not scan_allowed(device_id):
        _LOGGER.debug("Skipping network scan for %s (rate limited)", device_id)
        return None
    found = await async_find_on_lan(hass, device_id)
    if found.host is None:
        return None
    return found.host, found.protocol


def scan_allowed(device_id: str) -> bool:
    """Whether the rate limit allows a new scan for this device."""
    last = _LAST_SCAN.get(device_id)
    return last is None or time.monotonic() - last >= REDISCOVERY_MIN_INTERVAL.total_seconds()


def reset_rate_limit() -> None:
    """Forget all scan times (tests)."""
    _LAST_SCAN.clear()


@callback
def async_store_host(hass: HomeAssistant, entry: AdlarConfigEntry, host: str) -> None:
    """Persist a new device address in the entry data (no reload is triggered)."""
    if entry.data.get(CONF_HOST) != host:
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_HOST: host})


class DeviceRediscovery:
    """Follows the device to a new IP address while the connection keeps failing."""

    def __init__(
        self, hass: HomeAssistant, entry: AdlarConfigEntry, client: TuyaLocalClient
    ) -> None:
        """Initialise for one config entry."""
        self.hass = hass
        self.entry = entry
        self.client = client
        self.attempts = 0
        self.ip_changes = 0
        self.last_attempt: datetime | None = None
        self.last_result: str | None = None
        """``found_new_ip``, ``found_same_ip``, ``not_found`` or None (no scan yet)."""
        self.unreachable_since: datetime | None = None
        self._task: asyncio.Task[None] | None = None
        self._issue_raised = False
        self._not_found_this_outage = False
        self._stopped = False

    @property
    def issue_id(self) -> str:
        """Repair issue id of this entry."""
        return f"{ISSUE_DEVICE_UNREACHABLE}_{self.entry.entry_id}"

    @callback
    def async_on_failure(self, error: TuyaClientError) -> None:
        """Handle a failed (re)connect attempt or dropped socket (client hook)."""
        if self._stopped:
            return
        now = dt_util.utcnow()
        if self.unreachable_since is None:
            self.unreachable_since = now
        if error.kind is not TuyaErrorKind.CONNECTION:
            return
        self._check_issue(now)
        if (
            self.client.connection_failures >= REDISCOVERY_FAILURE_THRESHOLD
            and (self._task is None or self._task.done())
            and scan_allowed(self.client.device_id)
        ):
            self._task = self.hass.async_create_background_task(
                self._async_rediscover(), f"{self.entry.title} rediscovery"
            )

    @callback
    def async_on_connected(self) -> None:
        """Clear the unreachable state and the repair issue after a reconnect (client hook)."""
        self.unreachable_since = None
        self._not_found_this_outage = False
        if self._issue_raised:
            self._issue_raised = False
            ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)

    @callback
    def async_stop(self) -> None:
        """Stop reacting to failures and remove the repair issue (entry unload)."""
        self._stopped = True
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None
        ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
        self._issue_raised = False

    def diagnostics(self) -> dict[str, Any]:
        """Counters and last result (no addresses)."""
        return {
            "attempts": self.attempts,
            "ip_changes": self.ip_changes,
            "last_attempt": self.last_attempt.isoformat() if self.last_attempt else None,
            "last_result": self.last_result,
            "unreachable_since": self.unreachable_since.isoformat()
            if self.unreachable_since
            else None,
            "issue_raised": self._issue_raised,
        }

    # ------------------------------------------------------------------ internals

    async def _async_rediscover(self) -> None:
        self.attempts += 1
        self.last_attempt = dt_util.utcnow()
        device_id = self.client.device_id
        _LOGGER.debug(
            "%s: connection keeps failing, looking for it on the network", self.entry.title
        )
        found = await async_find_device_ip(self.hass, device_id)
        if self._stopped:
            return
        if found is None:
            self.last_result = "not_found"
            self._not_found_this_outage = True
            _LOGGER.debug("%s: not found on the local network", self.entry.title)
            self._check_issue(dt_util.utcnow())
            return
        host, _protocol = found
        if host == self.client.host:
            self.last_result = "found_same_ip"
            _LOGGER.debug("%s: found at its configured address", self.entry.title)
            return
        self.last_result = "found_new_ip"
        self.ip_changes += 1
        _LOGGER.info(
            "%s: the heat pump moved from %s to %s on the local network; reconnecting",
            self.entry.title,
            self.client.host,
            host,
        )
        async_store_host(self.hass, self.entry, host)
        await self.client.async_set_host(host, reconnect=True)

    @callback
    def _check_issue(self, now: datetime) -> None:
        if (
            self._issue_raised
            or not self._not_found_this_outage
            or self.unreachable_since is None
            or now - self.unreachable_since < UNREACHABLE_ISSUE_AFTER
        ):
            return
        self._issue_raised = True
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self.issue_id,
            is_fixable=False,
            is_persistent=False,
            config_entry_id=self.entry.entry_id,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_DEVICE_UNREACHABLE,
            translation_placeholders={
                "name": self.entry.title,
                "minutes": str(int(UNREACHABLE_ISSUE_AFTER / timedelta(minutes=1))),
            },
        )
