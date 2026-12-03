"""Local Tuya connection for one heat pump, built on tinytuya.

Behaviour ported from lib/tuya/services/tuya-connection-service.ts (device safeguards
only, the tuyapi bug workarounds are dropped):

* one persistent socket per device, opened by a full ``status()`` query;
* a single receive loop reads pushed DPS updates (``receive()`` with a short socket
  timeout so writes are never blocked for long);
* heartbeat every ~10 s, full ``status()`` refresh every 15 min;
* stale-data watchdog: force a reconnect when no DPS arrived for 15 min (zombie socket);
* reconnect with exponential backoff (5 s doubling, max 300 s); the first retry after a
  drop is immediate and does not mark the device unavailable;
* every tinytuya call runs in the executor while holding one asyncio lock, so there are
  never two concurrent calls on the (non thread-safe) tinytuya device object;
* failure hooks (``set_failure_callbacks``) let :mod:`.discovery` follow the device to a new
  IP address (``async_set_host``) after repeated connection errors.

tinytuya is synchronous; it is only ever called through ``hass.async_add_executor_job``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
import logging
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.util import dt as dt_util
import tinytuya

from .const import (
    COMMAND_TIMEOUT,
    DEFAULT_HEARTBEAT_INTERVAL,
    FULL_REFRESH_INTERVAL,
    PROBE_TIMEOUT,
    PROTOCOL_AUTO,
    PROTOCOL_VERSIONS,
    RECEIVE_TIMEOUT,
    RECONNECT_BASE_DELAY,
    RECONNECT_FIRST_DELAY,
    RECONNECT_MAX_DELAY,
    STALE_DATA_THRESHOLD,
    WATCHDOG_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

# tinytuya error codes (tinytuya/core/error_helper.py)
ERR_JSON = "900"
ERR_CONNECT = "901"
ERR_TIMEOUT = "902"
ERR_PAYLOAD = "904"
ERR_OFFLINE = "905"
ERR_KEY_OR_VER = "914"

_KEY_ERRORS = frozenset({ERR_KEY_OR_VER, ERR_PAYLOAD})


class TuyaErrorKind(StrEnum):
    """Classification of a failed tinytuya call."""

    CONNECTION = "connection"
    KEY_OR_VERSION = "key_or_version"
    PROTOCOL = "protocol"
    STALE = "stale"


class TuyaClientError(Exception):
    """A tinytuya call failed."""

    def __init__(self, kind: TuyaErrorKind, message: str, code: str | None = None) -> None:
        """Initialise with a classification, a message and the tinytuya error code."""
        super().__init__(message)
        self.kind = kind
        self.code = code


class CannotConnect(TuyaClientError):
    """The device could not be reached."""

    def __init__(self, message: str, code: str | None = None) -> None:
        """Initialise a connection error."""
        super().__init__(TuyaErrorKind.CONNECTION, message, code)


class InvalidKey(TuyaClientError):
    """The device answered but the payload could not be decrypted (key or version)."""

    def __init__(self, message: str, code: str | None = None) -> None:
        """Initialise a key/version error."""
        super().__init__(TuyaErrorKind.KEY_OR_VERSION, message, code)


def error_from_result(result: Mapping[str, Any]) -> TuyaClientError:
    """Translate a tinytuya error dict ({"Err": "901", "Error": ...}) to an exception."""
    code = str(result.get("Err"))
    message = str(result.get("Error") or "Unknown error")
    if code in _KEY_ERRORS:
        return InvalidKey(message, code)
    if code == ERR_JSON:
        return TuyaClientError(TuyaErrorKind.PROTOCOL, message, code)
    return CannotConnect(message, code)


def extract_dps(result: Mapping[str, Any]) -> dict[int, Any] | None:
    """Return the DPS of a tinytuya reply with integer keys (None if there are none)."""
    dps = result.get("dps")
    if not isinstance(dps, Mapping):
        return None
    out: dict[int, Any] = {}
    for key, value in dps.items():
        try:
            out[int(key)] = value
        except TypeError, ValueError:
            continue
    return out


def status_to_dps(result: Any) -> dict[int, Any]:
    """Validate a status() reply and return its DPS, raising TuyaClientError."""
    if result is None:
        raise CannotConnect("No response from device")
    if not isinstance(result, Mapping):
        raise TuyaClientError(TuyaErrorKind.PROTOCOL, f"Unexpected reply {result!r}")
    if "Err" in result:
        raise error_from_result(result)
    dps = extract_dps(result)
    if dps is None:
        raise TuyaClientError(TuyaErrorKind.PROTOCOL, "Reply contains no DPS")
    return dps


def create_device(
    host: str, device_id: str, local_key: str, version: str, *, persist: bool
) -> tinytuya.Device:
    """Create a tinytuya device (no I/O happens when address and key are given)."""
    device = tinytuya.Device(
        device_id,
        address=host,
        local_key=local_key,
        version=float(version),
        connection_timeout=COMMAND_TIMEOUT,
        persist=persist,
        connection_retry_limit=1,
        connection_retry_delay=0,
        send_retry_limit=1,
    )
    # we handle retries ourselves (with backoff)
    device.set_socketRetryLimit(1)
    return device


def _call_blocking(device: tinytuya.Device, timeout: float, method: str, *args: Any) -> Any:
    """Run one tinytuya method with the given socket timeout (executor only)."""
    device.set_socketTimeout(timeout)
    return getattr(device, method)(*args)


def _probe_blocking(host: str, device_id: str, local_key: str, version: str) -> Any:
    """Open a one-shot connection and read the status (executor only)."""
    device = create_device(host, device_id, local_key, version, persist=False)
    try:
        return device.status()
    finally:
        device.close()


@dataclass(slots=True, frozen=True)
class ProbeResult:
    """Outcome of a successful connection test."""

    version: str
    dps: dict[int, Any]


def probe_versions(protocol: str, preferred: str | None = None) -> tuple[str, ...]:
    """Versions to try: "auto" -> 3.3, 3.4, 3.5 (the model's preferred version first)."""
    if protocol != PROTOCOL_AUTO:
        return (protocol,)
    if preferred in PROTOCOL_VERSIONS:
        return (preferred, *(v for v in PROTOCOL_VERSIONS if v != preferred))
    return PROTOCOL_VERSIONS


async def async_probe(
    hass: HomeAssistant,
    host: str,
    device_id: str,
    local_key: str,
    versions: Sequence[str],
) -> ProbeResult:
    """Test the connection, trying each protocol version in order.

    Raises CannotConnect when the device is unreachable for every version and InvalidKey
    when it answered but no version could decrypt the reply.
    """
    errors: list[TuyaClientError] = []
    for version in versions:
        try:
            async with asyncio.timeout(PROBE_TIMEOUT):
                result = await hass.async_add_executor_job(
                    _probe_blocking, host, device_id, local_key, version
                )
            return ProbeResult(version, status_to_dps(result))
        except TimeoutError:
            errors.append(CannotConnect("Timed out"))
        except TuyaClientError as err:
            _LOGGER.debug("Probe of %s with protocol %s failed: %s", host, version, err)
            errors.append(err)
        except OSError as err:
            errors.append(CannotConnect(str(err)))
    if any(err.kind is TuyaErrorKind.KEY_OR_VERSION for err in errors):
        raise InvalidKey("Device answered but the reply could not be decrypted")
    raise CannotConnect(str(errors[-1]) if errors else "No protocol version tried")


type DpsCallback = Callable[[dict[int, Any], bool], None]
type ConnectionCallback = Callable[[bool, TuyaClientError | None], None]
type FailureCallback = Callable[[TuyaClientError], None]
type ConnectedCallback = Callable[[], None]


class TuyaLocalClient:
    """Persistent, push-based local connection to one Tuya device."""

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        host: str,
        device_id: str,
        local_key: str,
        version: str,
        name: str,
        heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL,
    ) -> None:
        """Initialise the client; nothing is opened until async_fetch_status/start."""
        self.hass = hass
        self.host = host
        self.device_id = device_id
        self._local_key = local_key
        self.version = version
        self.name = name
        self._heartbeat_interval = timedelta(seconds=heartbeat_interval)
        self._device: tinytuya.Device | None = None
        self._lock = asyncio.Lock()
        self._on_dps: DpsCallback | None = None
        self._on_connection: ConnectionCallback | None = None
        self._on_failure: FailureCallback | None = None
        self._on_connected: ConnectedCallback | None = None
        self._running = False
        self._connected = False
        self._receive_task: asyncio.Task[None] | None = None
        self._unsub_timers: list[CALLBACK_TYPE] = []
        self._unsub_reconnect: CALLBACK_TYPE | None = None
        self.failures = 0
        self.key_failures = 0
        self.connection_failures = 0
        """Consecutive failures with a connection error (reset by any other outcome)."""
        self.reconnects = 0
        self.last_error: TuyaClientError | None = None
        self.last_data: datetime | None = None
        self.last_message: datetime | None = None
        self.connected_since: datetime | None = None

    # ------------------------------------------------------------------ public API

    @property
    def connected(self) -> bool:
        """Return True while the persistent socket is believed to work."""
        return self._connected

    @callback
    def set_callbacks(self, on_dps: DpsCallback, on_connection: ConnectionCallback) -> None:
        """Register the (event loop) callbacks for DPS data and connection changes."""
        self._on_dps = on_dps
        self._on_connection = on_connection

    @callback
    def set_failure_callbacks(
        self, on_failure: FailureCallback, on_connected: ConnectedCallback
    ) -> None:
        """Register (event loop) hooks: every failed attempt while running, and reconnects."""
        self._on_failure = on_failure
        self._on_connected = on_connected

    async def async_set_host(self, host: str, *, reconnect: bool = False) -> None:
        """Use a new device address from the next connection attempt on.

        While disconnected the device object is dropped (it is bound to the old address)
        and, with ``reconnect``, a reconnect is attempted at once.
        """
        self.host = host
        if self._connected:
            return
        async with self._lock:
            if self._device is not None:
                device, self._device = self._device, None
                await self.hass.async_add_executor_job(device.close)
        if reconnect and self._running and not self._connected:
            self._schedule_reconnect(0)

    async def async_fetch_status(self) -> dict[int, Any]:
        """Run a full status() query (opens the socket if needed) and return the DPS."""
        try:
            result = await self._call(COMMAND_TIMEOUT, "status")
            dps = status_to_dps(result)
        except TuyaClientError as err:
            if self._running:
                await self._async_handle_failure(err)
            else:
                self._record_error(err)
            raise
        self._mark_alive(data=True)
        self._mark_connected()
        if self._running:
            self._start_receive_loop()
        return dps

    async def async_start(self) -> None:
        """Start the receive loop and the heartbeat / refresh / watchdog timers."""
        if self._running:
            return
        self._running = True
        self._unsub_timers = [
            async_track_time_interval(
                self.hass,
                self._async_heartbeat,
                self._heartbeat_interval,
                name=f"{self.name} heartbeat",
                cancel_on_shutdown=True,
            ),
            async_track_time_interval(
                self.hass,
                self._async_full_refresh,
                FULL_REFRESH_INTERVAL,
                name=f"{self.name} refresh",
                cancel_on_shutdown=True,
            ),
            async_track_time_interval(
                self.hass,
                self._async_watchdog,
                WATCHDOG_INTERVAL,
                name=f"{self.name} watchdog",
                cancel_on_shutdown=True,
            ),
        ]
        if self._connected:
            self._start_receive_loop()
        else:
            self._schedule_reconnect(0)

    async def async_stop(self) -> None:
        """Stop all activity and close the socket."""
        self._running = False
        self._connected = False
        for unsub in self._unsub_timers:
            unsub()
        self._unsub_timers.clear()
        if self._unsub_reconnect is not None:
            self._unsub_reconnect()
            self._unsub_reconnect = None
        if (task := self._receive_task) is not None:
            self._receive_task = None
            # A running receive() finishes within RECEIVE_TIMEOUT; let it end rather
            # than cancelling (an executor call cannot be interrupted anyway).
            done, _ = await asyncio.wait({task}, timeout=RECEIVE_TIMEOUT + 3)
            if not done:
                task.cancel()
        async with self._lock:
            if self._device is not None:
                device, self._device = self._device, None
                await self.hass.async_add_executor_job(device.close)

    async def async_set_dps(self, values: Mapping[int, Any]) -> None:
        """Send DPS values to the device (fire and forget; the device push confirms)."""
        if not values:
            return
        if not self._connected:
            raise CannotConnect("Device is not connected")
        payload = {str(dp): value for dp, value in values.items()}
        try:
            if len(payload) == 1:
                ((dp, value),) = payload.items()
                result = await self._call(COMMAND_TIMEOUT, "set_value", dp, value, True)
            else:
                result = await self._call(COMMAND_TIMEOUT, "set_multiple_values", payload, True)
        except TuyaClientError as err:
            await self._async_handle_failure(err)
            raise
        if isinstance(result, Mapping) and "Err" in result:
            error = error_from_result(result)
            await self._async_handle_failure(error)
            raise error

    # ------------------------------------------------------------------ internals

    async def _call(self, timeout: float, method: str, *args: Any) -> Any:  # noqa: ASYNC109 - tinytuya socket timeout
        """Serialise one tinytuya call through the lock and the executor."""
        async with self._lock:
            if self._device is None:
                self._device = create_device(
                    self.host, self.device_id, self._local_key, self.version, persist=True
                )
            try:
                return await self.hass.async_add_executor_job(
                    _call_blocking, self._device, timeout, method, *args
                )
            except OSError as err:  # tinytuya normally returns error dicts
                raise CannotConnect(str(err)) from err

    @callback
    def _mark_alive(self, *, data: bool) -> None:
        now = dt_util.utcnow()
        self.last_message = now
        if data:
            self.last_data = now
            self.key_failures = 0

    @callback
    def _mark_connected(self) -> None:
        was_connected = self._connected
        self._connected = True
        self.failures = 0
        self.connection_failures = 0
        self.last_error = None
        if not was_connected:
            self.connected_since = dt_util.utcnow()
            if self._on_connection is not None:
                self._on_connection(True, None)
            if self._on_connected is not None:
                self._on_connected()

    @callback
    def _record_error(self, err: TuyaClientError) -> None:
        self.last_error = err
        if err.kind is TuyaErrorKind.KEY_OR_VERSION:
            self.key_failures += 1
        if err.kind is TuyaErrorKind.CONNECTION:
            self.connection_failures += 1
        else:
            self.connection_failures = 0

    @callback
    def _deliver(self, dps: dict[int, Any], full: bool) -> None:
        if dps and self._on_dps is not None:
            self._on_dps(dps, full)

    @callback
    def _start_receive_loop(self) -> None:
        if self._receive_task is None or self._receive_task.done():
            self._receive_task = self.hass.async_create_background_task(
                self._async_receive_loop(), f"{self.name} receive loop"
            )

    async def _async_receive_loop(self) -> None:
        """Read pushed messages until the connection fails or the client stops."""
        while self._running and self._connected:
            try:
                result = await self._call(RECEIVE_TIMEOUT, "receive")
            except TuyaClientError as err:
                await self._async_handle_failure(err)
                return
            if not self._running:
                return
            if result is None:
                continue  # receive timeout: nothing pushed
            if not isinstance(result, Mapping):
                continue
            if "Err" in result:
                if str(result.get("Err")) == ERR_PAYLOAD:
                    # 3.4+ devices answer "no data" with 904; not an error here
                    continue
                await self._async_handle_failure(error_from_result(result))
                return
            dps = extract_dps(result)
            self._mark_alive(data=bool(dps))
            if dps:
                self._deliver(dps, False)

    async def _async_handle_failure(
        self, err: TuyaClientError, *, reconnecting: bool = False
    ) -> None:
        """Drop the socket and schedule a reconnect with backoff.

        Failures reported by the receive loop, timers or writes are ignored when the
        connection is already known to be down (another path handles the reconnect).
        """
        if not self._running:
            return
        if not reconnecting and not self._connected:
            self.last_error = err
            return
        self._record_error(err)
        was_connected = self._connected
        self._connected = False
        self.failures += 1
        async with self._lock:
            # never reuse a device object after a failure: a fresh one is created on
            # the next call (ADR-003 F0-4)
            if self._device is not None:
                device, self._device = self._device, None
                await self.hass.async_add_executor_job(device.close)
        if self.failures == 1:
            _LOGGER.debug("%s: connection lost (%s), retrying", self.name, err)
            delay = RECONNECT_FIRST_DELAY
        else:
            delay = min(RECONNECT_BASE_DELAY * 2 ** (self.failures - 2), RECONNECT_MAX_DELAY)
            if self._on_connection is not None and (was_connected or self.failures == 2):
                self._on_connection(False, err)
            _LOGGER.debug(
                "%s: reconnect attempt %s failed (%s), next in %.0f s",
                self.name,
                self.failures,
                err,
                delay,
            )
        self._schedule_reconnect(delay)
        if self._on_failure is not None:
            self._on_failure(err)

    @callback
    def _schedule_reconnect(self, delay: float) -> None:
        if not self._running:
            return
        if self._unsub_reconnect is not None:
            self._unsub_reconnect()
        self._unsub_reconnect = async_call_later(self.hass, delay, self._async_reconnect_job)

    async def _async_reconnect_job(self, _now: datetime) -> None:
        self._unsub_reconnect = None
        if not self._running or self._connected:
            return
        self.reconnects += 1
        try:
            result = await self._call(COMMAND_TIMEOUT, "status")
            dps = status_to_dps(result)
        except TuyaClientError as err:
            await self._async_handle_failure(err, reconnecting=True)
            return
        if not self._running:
            return
        self._mark_alive(data=True)
        self._mark_connected()
        _LOGGER.debug("%s: reconnected", self.name)
        self._deliver(dps, True)
        self._start_receive_loop()

    async def _async_heartbeat(self, _now: datetime) -> None:
        if not self._connected:
            return
        try:
            result = await self._call(COMMAND_TIMEOUT, "heartbeat", True)
        except TuyaClientError as err:
            await self._async_handle_failure(err)
            return
        if isinstance(result, Mapping) and "Err" in result:
            await self._async_handle_failure(error_from_result(result))

    async def _async_full_refresh(self, _now: datetime) -> None:
        if not self._connected:
            return
        try:
            dps = status_to_dps(await self._call(COMMAND_TIMEOUT, "status"))
        except TuyaClientError as err:
            await self._async_handle_failure(err)
            return
        self._mark_alive(data=True)
        self._deliver(dps, True)

    async def _async_watchdog(self, now: datetime) -> None:
        if not self._connected or self.last_data is None:
            return
        if now - self.last_data > STALE_DATA_THRESHOLD:
            _LOGGER.warning(
                "%s: no data received since %s, forcing reconnect",
                self.name,
                self.last_data.isoformat(),
            )
            await self._async_handle_failure(
                TuyaClientError(TuyaErrorKind.STALE, "No data received for 15 minutes")
            )
