"""Shared fixtures for the Adlar Heat Pump integration tests.

tinytuya is replaced at the library boundary by ``FakeTuyaDevice``: the integration code
(client loop, lock, executor calls, error handling) runs for real against a fake device
that answers ``status()`` with DPS dicts, queues pushed messages for ``receive()`` and
records writes.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Generator
import queue
import threading
import time
from typing import Any
from unittest.mock import MagicMock, patch

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adlar_heatpump.const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    DOMAIN,
)
from custom_components.adlar_heatpump.discovery import reset_rate_limit

DEVICE_ID = "bf1234567890abcdefgh"
LOCAL_KEY = "0123456789abcdef"
HOST = "192.168.1.50"

AURORA_STATUS: dict[str, Any] = {
    "1": True,
    "2": "heating_and_hot_water",
    "4": 35,
    "5": "ECO",
    "10": 0,
    "11": "H2",
    "13": "H5",
    "14": 433,
    "15": 0,
    "16": 120,
    "18": 1234,
    "20": 45,
    "21": 30,
    "22": 34,
    "23": 2,
    "24": 60,
    "25": 0,
    "26": 5,
    "27": True,
    "31": False,
    "33": False,
    "35": 38,
    "36": -2,
    "37": 30,
    "38": 48,
    "39": 18,
    "40": 600,
    "41": 3,
    "101": 50,
    "102": 4520,
    "103": 2305,
    "104": 10450,
    "105": 123456,
    "106": 1,
    "107": 10,
    "108": 20,
    "109": 0,
    "110": 0,
    "111": 0,
    "112": 0,
}

FJORD_STATUS: dict[str, Any] = {
    "1": True,
    "4": 55,
    "5": "Eco",
    "105": 47,
    "107": -1000,
    "111": True,
    "112": False,
    "113": False,
    "114": "active",
    "115": "disabled",
    "116": 52,
    "117": 5,
    "118": 60,
    "119": 5,
    "124": False,
    "126": False,
    "128": "disabled",
    "129": False,
    "155": "ERR_NONE",
    "158": 7,
    "159": 0,
    "160": 110,
    "161": False,
    "165": "active",
}


class FakeTuya:
    """State shared by all fake tinytuya devices of one test (thread safe)."""

    def __init__(self, status: dict[str, Any]) -> None:
        self.status_dps = dict(status)
        self.accepted_versions: set[float] = {3.3, 3.4, 3.5}
        self.status_error: dict[str, Any] | None = None
        # when set, only devices created for this address answer (others get "905 offline")
        self.reachable_host: str | None = None
        self.receive_error: dict[str, Any] | None = None
        self.pushes: queue.Queue[dict[str, Any]] = queue.Queue()
        self.writes: list[tuple[str, Any]] = []
        self.created_versions: list[float] = []
        self.status_calls = 0
        self.heartbeats = 0
        self.lock = threading.Lock()
        self.active_calls = 0
        self.max_concurrent_calls = 0

    def push(self, dps: dict[int | str, Any]) -> None:
        """Queue a pushed DPS message for receive()."""
        self.pushes.put({"dps": {str(k): v for k, v in dps.items()}})

    # concurrency tracking: the integration must never run two calls at once
    def enter(self) -> None:
        with self.lock:
            self.active_calls += 1
            self.max_concurrent_calls = max(self.max_concurrent_calls, self.active_calls)

    def leave(self) -> None:
        with self.lock:
            self.active_calls -= 1


def _error(code: str) -> dict[str, Any]:
    return {"Error": f"fake error {code}", "Err": code, "Payload": None}


class FakeTuyaDevice:
    """Minimal stand-in for tinytuya.Device."""

    def __init__(
        self, fake: FakeTuya, dev_id: str, address: str, local_key: str, version: float, **_: Any
    ) -> None:
        self.fake = fake
        self.id = dev_id
        self.address = address
        self.local_key = local_key
        self.version = float(version)
        self.socket_timeout = 5.0
        fake.created_versions.append(self.version)

    def set_socketTimeout(self, s: float) -> None:  # noqa: N802 - tinytuya API
        self.socket_timeout = s

    def set_socketRetryLimit(self, limit: int) -> None:  # noqa: N802 - tinytuya API
        pass

    def close(self) -> None:
        pass

    def _key_ok(self) -> bool:
        return self.version in self.fake.accepted_versions

    def _unreachable(self) -> bool:
        host = self.fake.reachable_host
        return host is not None and self.address != host

    def status(self, nowait: bool = False) -> dict[str, Any] | None:
        self.fake.enter()
        try:
            self.fake.status_calls += 1
            if self._unreachable():
                return _error("905")
            if self.fake.status_error is not None:
                return dict(self.fake.status_error)
            if not self._key_ok():
                return _error("914")
            return {"dps": dict(self.fake.status_dps)}
        finally:
            self.fake.leave()

    def receive(self) -> dict[str, Any] | None:
        self.fake.enter()
        try:
            if self._unreachable():
                time.sleep(0.01)
                return _error("905")
            if self.fake.receive_error is not None:
                time.sleep(0.01)
                return dict(self.fake.receive_error)
            try:
                return self.fake.pushes.get(timeout=0.02)
            except queue.Empty:
                return None
        finally:
            self.fake.leave()

    def heartbeat(self, nowait: bool = True) -> None:
        self.fake.heartbeats += 1

    def set_value(self, index: str, value: Any, nowait: bool = False) -> None:
        self.fake.enter()
        try:
            self.fake.writes.append((str(index), value))
            self.fake.status_dps[str(index)] = value
        finally:
            self.fake.leave()

    def set_multiple_values(self, data: dict[str, Any], nowait: bool = False) -> None:
        self.fake.enter()
        try:
            for index, value in data.items():
                self.fake.writes.append((str(index), value))
                self.fake.status_dps[str(index)] = value
        finally:
            self.fake.leave()


NOT_FOUND: dict[str, Any] = {"ip": None, "version": None, "id": None, "data": {}}


@pytest.fixture(autouse=True)
def find_device() -> Generator[MagicMock]:
    """Never listen for real UDP broadcasts: the LAN scan finds nothing unless a test says so."""
    reset_rate_limit()
    mock = MagicMock(return_value=dict(NOT_FOUND))
    with patch("custom_components.adlar_heatpump.discovery.tinytuya.find_device", mock):
        yield mock
    reset_rate_limit()


@pytest.fixture
def aurora_fake() -> Generator[FakeTuya]:
    """Patch tinytuya with a fake Aurora II."""
    fake = FakeTuya(AURORA_STATUS)
    with _patch_tinytuya(fake):
        yield fake


@pytest.fixture
def fjord_fake() -> Generator[FakeTuya]:
    """Patch tinytuya with a fake Fjord Pro (protocol 3.5 only)."""
    fake = FakeTuya(FJORD_STATUS)
    fake.accepted_versions = {3.5}
    with _patch_tinytuya(fake):
        yield fake


def _patch_tinytuya(fake: FakeTuya) -> Any:
    def _factory(
        dev_id: str,
        address: str | None = None,
        local_key: str = "",
        version: float = 3.3,
        **kwargs: Any,
    ) -> FakeTuyaDevice:
        return FakeTuyaDevice(fake, dev_id, address or "", local_key, version, **kwargs)

    return patch(
        "custom_components.adlar_heatpump.tuya_client.tinytuya.Device",
        side_effect=_factory,
    )


def make_entry(model: str = "aurora", version: str = "3.3") -> MockConfigEntry:
    """Create a config entry for a model."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Adlar Aurora II" if model == "aurora" else "Adlar Fjord Pro",
        unique_id=DEVICE_ID,
        data={
            CONF_HOST: HOST,
            CONF_DEVICE_ID: DEVICE_ID,
            CONF_LOCAL_KEY: LOCAL_KEY,
            CONF_MODEL: model,
            CONF_PROTOCOL_VERSION: version,
        },
    )


@pytest.fixture
def aurora_entry() -> MockConfigEntry:
    """Aurora II config entry."""
    return make_entry("aurora", "3.3")


@pytest.fixture
def fjord_entry() -> MockConfigEntry:
    """Fjord Pro config entry."""
    return make_entry("fjord_pro", "3.5")


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add and set up a config entry."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def entity_id(hass: HomeAssistant, platform: str, key: str) -> str:
    """Return the entity id of an integration entity by its unique-id key."""
    result = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{DEVICE_ID}_{key}")
    assert result is not None, f"{platform} entity {key} not found"
    return result


async def wait_for(condition: Callable[[], bool], timeout: float = 3.0) -> None:  # noqa: ASYNC109
    """Wait until a condition holds (the receive loop runs as a background task)."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not condition():
        if loop.time() > deadline:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.02)
