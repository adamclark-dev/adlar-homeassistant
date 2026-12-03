"""Tests for the config, reconfigure and options flows."""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adlar_heatpump.const import (
    CONF_DEVICE_ID,
    CONF_HEARTBEAT_INTERVAL,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    DOMAIN,
    SECTION_ADVANCED,
    SECTION_CONNECTION,
)

from .conftest import DEVICE_ID, HOST, LOCAL_KEY, FakeTuya, make_entry


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """Do not set up the entry after the flow."""
    with patch("custom_components.adlar_heatpump.async_setup_entry", return_value=True) as mock:
        yield mock


def _user_input(model: str = "aurora", protocol: str = "auto") -> dict:
    return {
        CONF_HOST: HOST,
        CONF_DEVICE_ID: DEVICE_ID,
        CONF_LOCAL_KEY: LOCAL_KEY,
        CONF_MODEL: model,
        SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: protocol},
    }


async def _start(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "user"
    assert result["menu_options"] == ["cloud", "manual"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    return result["flow_id"]


async def _start_reconfigure(hass: HomeAssistant, entry: MockConfigEntry) -> dict:
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "reconfigure_manual"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure_manual"
    return result


async def test_user_flow_aurora_auto(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Auto protocol detection stores the first working version (3.3 for Aurora)."""
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, _user_input())
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Adlar Aurora II"
    assert result["data"] == {
        CONF_HOST: HOST,
        CONF_DEVICE_ID: DEVICE_ID,
        CONF_LOCAL_KEY: LOCAL_KEY,
        CONF_MODEL: "aurora",
        CONF_PROTOCOL_VERSION: "3.3",
    }
    assert result["result"].unique_id == DEVICE_ID


async def test_user_flow_fjord_prefers_35(hass: HomeAssistant, fjord_fake: FakeTuya) -> None:
    """Fjord profiles try protocol 3.5 first when auto-detecting."""
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, _user_input("fjord_pro"))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PROTOCOL_VERSION] == "3.5"
    assert fjord_fake.created_versions[0] == 3.5


async def test_user_flow_fixed_protocol(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """A fixed protocol version is used as-is."""
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, _user_input(protocol="3.4"))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PROTOCOL_VERSION] == "3.4"
    assert aurora_fake.created_versions == [3.4]


@pytest.mark.parametrize(
    ("status_error", "accepted", "error"),
    [
        ({"Err": "901", "Error": "Network Error"}, {3.3, 3.4, 3.5}, "cannot_connect"),
        ({"Err": "905", "Error": "Offline"}, {3.3, 3.4, 3.5}, "cannot_connect"),
        (None, set(), "invalid_key"),
        ({"Err": "904", "Error": "Unexpected Payload"}, {3.3}, "invalid_key"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    status_error: dict | None,
    accepted: set[float],
    error: str,
) -> None:
    """Connection test failures map to form errors and the flow can recover."""
    aurora_fake.status_error = status_error
    aurora_fake.accepted_versions = accepted
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, _user_input())
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    aurora_fake.status_error = None
    aurora_fake.accepted_versions = {3.3, 3.4, 3.5}
    result = await hass.config_entries.flow.async_configure(flow_id, _user_input())
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_model_mismatch(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Selecting a Fjord profile for an Aurora status is rejected."""
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, _user_input("fjord_pro"))
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "model_mismatch"}


async def test_user_flow_unknown_error(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Unexpected exceptions map to the unknown error."""
    flow_id = await _start(hass)
    with patch(
        "custom_components.adlar_heatpump.config_flow.async_probe",
        side_effect=RuntimeError("boom"),
    ):
        result = await hass.config_entries.flow.async_configure(flow_id, _user_input())
    assert result["errors"] == {"base": "unknown"}


async def test_user_flow_already_configured(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """The same device id cannot be added twice."""
    make_entry().add_to_hass(hass)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, _user_input())
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Reconfigure updates host and protocol after a connection test."""
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await _start_reconfigure(hass, entry)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "192.168.1.60",
            CONF_LOCAL_KEY: LOCAL_KEY,
            CONF_MODEL: "aurora",
            SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: "3.4"},
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "192.168.1.60"
    assert entry.data[CONF_PROTOCOL_VERSION] == "3.4"
    assert entry.data[CONF_DEVICE_ID] == DEVICE_ID


async def test_reconfigure_error(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Reconfigure shows errors when the connection test fails."""
    entry = make_entry()
    entry.add_to_hass(hass)
    aurora_fake.accepted_versions = set()
    result = await _start_reconfigure(hass, entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: HOST,
            CONF_LOCAL_KEY: "wrongkey12345678",
            CONF_MODEL: "aurora",
            SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: "auto"},
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_key"}


async def test_options_flow(hass: HomeAssistant) -> None:
    """The options flow stores the connection section."""
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {SECTION_CONNECTION: {CONF_HEARTBEAT_INTERVAL: 20}}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[SECTION_CONNECTION][CONF_HEARTBEAT_INTERVAL] == 20
