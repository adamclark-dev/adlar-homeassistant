"""Websocket API of the heating hub (``adlar_heatpump/hub/...``), used by the Heating panel.

Every command except ``entries`` takes ``entry_id`` (an Aurora config entry with a hub).
Writes need an admin user. Errors: ``not_found`` (entry / hub / room), ``invalid_format``
(validation, message ``<field>: <reason>``). ``subscribe`` sends ``{"status": HubStatus}`` at
once and on every change, at most once per second. When the hub stops (entry unloaded or
reloaded, Home Assistant stopping) the subscription is closed: an event
``{"closed": true, "reason": "hub_stopped"}`` followed by an error result (code
``hub_stopped``); the panel subscribes again and re-fetches the configuration.

0.8.0: ``room/insights`` (``{learning, accuracy}`` of a room) and ``learning/reset`` (admin;
one room or, without ``room_id``, every room).

0.9.0: ``areas/sync`` (admin; sync the rooms with the Home Assistant areas now, error
``auto_rooms_disabled`` while *auto rooms* is off) and ``areas/exclude`` (admin; mark an area
*Don't manage*, deleting its area-following room, or manage it again). ``room/save`` accepts
``follow_area`` (the room's devices then come from its area).

0.10.0: ``report`` (read only, no admin needed; ``weeks_back`` 0..7) returns the weekly report
(:mod:`.report`); error ``not_supported`` without smart features.

0.11.0: ``cop`` (read only; ``days`` 1..35, default 30) returns the energy-based COP of the
ledger: ``windows`` (24h / 7d / 30d of this heat pump), ``system`` (the same over every heat
pump with a heat measurement plus the extra power sensors, with the device titles), ``split``
(space heating / hot water figures apply) and ``days`` (per local day: heat, electricity,
COP). Error ``not_supported`` without smart features.
"""

from __future__ import annotations

from collections.abc import Callable
import json
from typing import TYPE_CHECKING, Any

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util
import probatio

from ..const import DOMAIN
from ..core.energy.ledger import KEEP_DAYS, WINDOW_HOURS
from ..core.hub.errors import HubValidationError
from ..core.hub.model import (
    OVERRIDE_DURATIONS,
    OVERRIDE_MODES,
    ROOM_MODES,
    ROOM_TEMP_MAX,
    ROOM_TEMP_MIN,
)
from ..core.report.weekly import MAX_WEEKS_BACK
from .const import STATUS_THROTTLE
from .report import build_report

if TYPE_CHECKING:
    from .manager import HubManager

PREFIX = "adlar_heatpump/hub"

type Handler = Callable[[HomeAssistant, websocket_api.ActiveConnection, dict[str, Any]], Any]


def _hub(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> HubManager | None:
    """Return the hub of ``msg["entry_id"]``, or None after sending ``not_found``."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    hub = None
    if entry is not None and entry.domain == DOMAIN and entry.state is ConfigEntryState.LOADED:
        hub = getattr(entry.runtime_data, "hub", None)
    if hub is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "No heating hub for this entry"
        )
    return hub


def _room_not_found(connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Room not found")


def _invalid(
    connection: websocket_api.ActiveConnection, msg: dict[str, Any], err: HubValidationError
) -> None:
    connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))


@websocket_api.websocket_command({probatio.Required("type"): f"{PREFIX}/entries"})
@callback
def ws_entries(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Aurora entries with a heating hub."""
    entries = [
        {"entry_id": entry.entry_id, "title": entry.title}
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        if getattr(entry.runtime_data, "hub", None) is not None
    ]
    connection.send_result(msg["id"], {"entries": entries})


@websocket_api.websocket_command(
    {probatio.Required("type"): f"{PREFIX}/config/get", probatio.Required("entry_id"): str}
)
@callback
def ws_config_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the hub configuration."""
    if (hub := _hub(hass, connection, msg)) is not None:
        connection.send_result(msg["id"], {"config": hub.config.to_dict()})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/settings/save",
        probatio.Required("entry_id"): str,
        probatio.Required("settings"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_settings_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save (partial) settings."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        await hub.async_save_settings(msg["settings"])
    except HubValidationError as err:
        _invalid(connection, msg, err)
        return
    connection.send_result(msg["id"], {"config": hub.config.to_dict()})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/enabled/set",
        probatio.Required("entry_id"): str,
        probatio.Required("enabled"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_enabled_set(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Master switch."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    await hub.async_set_enabled(msg["enabled"])
    connection.send_result(msg["id"], {"config": hub.config.to_dict()})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/room/save",
        probatio.Required("entry_id"): str,
        probatio.Required("room"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_room_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Create (no id) or update a room."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        room = await hub.async_save_room(msg["room"])
    except KeyError:
        _room_not_found(connection, msg)
        return
    except HubValidationError as err:
        _invalid(connection, msg, err)
        return
    connection.send_result(msg["id"], {"room": room.to_dict()})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/room/delete",
        probatio.Required("entry_id"): str,
        probatio.Required("room_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_room_delete(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete a room (its entities and device too)."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        await hub.async_delete_room(msg["room_id"])
    except KeyError:
        _room_not_found(connection, msg)
        return
    connection.send_result(msg["id"], {"room_id": msg["room_id"]})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/room/boost",
        probatio.Required("entry_id"): str,
        probatio.Required("room_id"): str,
        probatio.Optional("minutes"): probatio.All(int, probatio.Range(min=0, max=1440)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_room_boost(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Boost a room (no minutes = the setting, 0 = cancel)."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        await hub.async_set_boost(msg["room_id"], msg.get("minutes"))
    except KeyError:
        _room_not_found(connection, msg)
        return
    connection.send_result(msg["id"], {})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/room/mode",
        probatio.Required("entry_id"): str,
        probatio.Required("room_id"): str,
        probatio.Required("mode"): probatio.In(ROOM_MODES),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_room_mode(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set a room's manual mode."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        room = await hub.async_set_mode(msg["room_id"], msg["mode"])
    except KeyError:
        _room_not_found(connection, msg)
        return
    connection.send_result(msg["id"], {"room": room.to_dict()})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/room/override",
        probatio.Required("entry_id"): str,
        probatio.Required("room_id"): str,
        probatio.Optional("target"): probatio.All(
            probatio.Coerce(float), probatio.Range(min=ROOM_TEMP_MIN, max=ROOM_TEMP_MAX)
        ),
        probatio.Optional("mode"): probatio.In(OVERRIDE_MODES),
        probatio.Optional("duration"): probatio.In(OVERRIDE_DURATIONS),
        probatio.Optional("clear"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_room_override(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Override a room's target / mode (duration default: the setting); ``clear`` removes it."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        if msg.get("clear"):
            room = await hub.async_clear_override(msg["room_id"])
        else:
            room = await hub.async_set_override(
                msg["room_id"],
                target=msg.get("target"),
                mode=msg.get("mode"),
                duration=msg.get("duration"),
            )
    except KeyError:
        _room_not_found(connection, msg)
        return
    except HubValidationError as err:
        _invalid(connection, msg, err)
        return
    connection.send_result(msg["id"], {"room": room.to_dict()})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/holiday/set",
        probatio.Required("entry_id"): str,
        probatio.Required("enabled"): bool,
        probatio.Optional("until"): probatio.Any(None, str),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_holiday_set(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Holiday mode on (until an ISO date-time; none = indefinite) or off."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        await hub.async_set_holiday(msg["enabled"], msg.get("until"))
    except HubValidationError as err:
        _invalid(connection, msg, err)
        return
    connection.send_result(msg["id"], {"config": hub.config.to_dict()})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/room/insights",
        probatio.Required("entry_id"): str,
        probatio.Required("room_id"): str,
    }
)
@callback
def ws_room_insights(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Learned heat-up rate (with its points) and the full pre-heat accuracy log of a room."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        insights = hub.room_insights(msg["room_id"])
    except KeyError:
        _room_not_found(connection, msg)
        return
    connection.send_result(msg["id"], insights)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/learning/reset",
        probatio.Required("entry_id"): str,
        probatio.Optional("room_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_learning_reset(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Forget the learned heat-up rate of a room (no room_id: every room)."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    try:
        await hub.async_reset_learning(msg.get("room_id"))
    except KeyError:
        _room_not_found(connection, msg)
        return
    connection.send_result(msg["id"], {})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/area/suggest",
        probatio.Required("entry_id"): str,
        probatio.Required("area_id"): str,
    }
)
@callback
def ws_area_suggest(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """TRVs, temperature sensors, window sensors and valve entities of an area."""
    if (hub := _hub(hass, connection, msg)) is not None:
        connection.send_result(msg["id"], hub.suggest_for_area(msg["area_id"]))


@websocket_api.websocket_command(
    {probatio.Required("type"): f"{PREFIX}/areas/sync", probatio.Required("entry_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_areas_sync(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Create / update / remove the area rooms now."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    if not hub.settings.auto_rooms:
        connection.send_error(
            msg["id"], "auto_rooms_disabled", "Creating rooms from areas is switched off"
        )
        return
    result = await hub.async_sync_areas()
    connection.send_result(
        msg["id"],
        {
            "config": hub.config.to_dict(),
            "created": list(result.created) if result is not None else [],
            "removed": list(result.removed) if result is not None else [],
        },
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/areas/exclude",
        probatio.Required("entry_id"): str,
        probatio.Required("area_id"): probatio.All(str, probatio.Length(min=1)),
        probatio.Required("excluded"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_areas_exclude(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Mark an area *Don't manage* (``excluded`` true) or manage it again."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    await hub.async_set_area_excluded(msg["area_id"], msg["excluded"])
    connection.send_result(msg["id"], {"config": hub.config.to_dict()})


@websocket_api.websocket_command(
    {probatio.Required("type"): f"{PREFIX}/subscribe", probatio.Required("entry_id"): str}
)
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Live ``HubStatus`` (throttled to one message per second, unchanged ones skipped)."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    msg_id = msg["id"]
    last_sent: dict[str, Any] = {"json": None, "at": 0.0}
    pending: list[CALLBACK_TYPE] = []

    @callback
    def send() -> None:
        status = hub.status()
        encoded = json.dumps(status, sort_keys=True, default=str)
        last_sent["at"] = hass.loop.time()
        if encoded == last_sent["json"]:
            return
        last_sent["json"] = encoded
        connection.send_message(websocket_api.event_message(msg_id, {"status": status}))

    @callback
    def delayed(_now: Any) -> None:
        pending.clear()
        send()

    @callback
    def on_change() -> None:
        if pending:
            return
        wait = last_sent["at"] + STATUS_THROTTLE - hass.loop.time()
        if wait <= 0:
            send()
        else:
            pending.append(async_call_later(hass, wait, delayed))

    remove = hub.async_add_status_listener(on_change)
    remove_closer: list[CALLBACK_TYPE] = []

    @callback
    def unsubscribe() -> None:
        remove()
        while remove_closer:
            remove_closer.pop()()
        while pending:
            pending.pop()()

    @callback
    def close() -> None:
        """Tell the panel the hub stopped, then end the subscription."""
        if connection.subscriptions.pop(msg_id, None) is None:
            return
        remove_closer.clear()  # the hub is already dropping its closers
        unsubscribe()
        connection.send_message(
            websocket_api.event_message(msg_id, {"closed": True, "reason": "hub_stopped"})
        )
        connection.send_message(
            websocket_api.error_message(msg_id, "hub_stopped", "The heating hub stopped")
        )

    remove_closer.append(hub.async_add_closer(close))
    connection.subscriptions[msg_id] = unsubscribe
    connection.send_result(msg_id)
    send()


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/report",
        probatio.Required("entry_id"): str,
        probatio.Optional("weeks_back", default=0): probatio.All(
            int, probatio.Range(min=0, max=MAX_WEEKS_BACK)
        ),
    }
)
@callback
def ws_report(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Weekly report (this week or ``weeks_back`` weeks ago, compared with the week before)."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    if hub.smart is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_SUPPORTED, "No smart features for this heat pump"
        )
        return
    connection.send_result(msg["id"], build_report(hub, msg["weeks_back"]))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{PREFIX}/cop",
        probatio.Required("entry_id"): str,
        probatio.Optional("days", default=30): probatio.All(
            int, probatio.Range(min=1, max=KEEP_DAYS)
        ),
    }
)
@callback
def ws_cop(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Energy-based COP of the ledger: windows, system and per day."""
    if (hub := _hub(hass, connection, msg)) is None:
        return
    smart = hub.smart
    if smart is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_SUPPORTED, "No smart features for this heat pump"
        )
        return
    now_ms = dt_util.utcnow().timestamp() * 1000
    included, excluded = smart.system_ledgers()
    connection.send_result(
        msg["id"],
        {
            "split": "ledger_split" in smart.groups,
            "windows": {
                name: smart.ledger.totals(now_ms, smart.tz, hours).summary()
                for name, hours in WINDOW_HOURS.items()
            },
            "system": {
                "devices": [title for title, _ledger in included if title],
                "extra_power": any(not title for title, _ledger in included),
                "not_included": excluded,
                "windows": {
                    name: smart.system_totals(now_ms, hours).summary()
                    for name, hours in WINDOW_HOURS.items()
                },
            },
            "days": smart.ledger.daily(now_ms, smart.tz, msg["days"]),
        },
    )


HANDLERS: tuple[Handler, ...] = (
    ws_entries,
    ws_config_get,
    ws_settings_save,
    ws_enabled_set,
    ws_room_save,
    ws_room_delete,
    ws_room_boost,
    ws_room_mode,
    ws_room_override,
    ws_holiday_set,
    ws_room_insights,
    ws_learning_reset,
    ws_area_suggest,
    ws_areas_sync,
    ws_areas_exclude,
    ws_subscribe,
    ws_report,
    ws_cop,
)


@callback
def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register the hub commands (integration-wide, in ``async_setup``)."""
    for handler in HANDLERS:
        websocket_api.async_register_command(hass, handler)
