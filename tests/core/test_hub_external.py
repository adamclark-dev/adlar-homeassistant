"""Unit tests of the TRV external room sensor logic (core/hub/external)."""

from __future__ import annotations

import pytest

from custom_components.adlar_heatpump.core.hub.errors import HubValidationError
from custom_components.adlar_heatpump.core.hub.external import (
    EXTERNAL_MIN_WRITE_INTERVAL_MS,
    EXTERNAL_REFRESH_MS,
    ExternalEntities,
    ExternalInfo,
    ExternalPlan,
    ExternalRuntime,
    external_entity_role,
    external_value,
    mode_from_state,
    pick_external_entities,
    plan_external,
    select_option,
)
from custom_components.adlar_heatpump.core.hub.model import HubSettings, Room, migrate_stored

T0 = 1_750_000_000_000.0
ZHA = ExternalEntities(
    value="number.trv_study_external_temperature_sensor_value",
    enable="switch.trv_study_external_temperature_sensor",
)
Z2M = ExternalEntities(
    value="number.trv_study_external_temperature_input",
    select="select.trv_study_temperature_sensor_select",
)
NUMBER_ONLY = ExternalEntities(value="number.trv_external_temperature")


def test_roles_zha_names() -> None:
    # Sonoff TRVZB quirk (ZHA): switch external_temperature_sensor, number ..._value
    assert external_entity_role(
        "switch",
        (
            "trv_study_external_temperature_sensor",
            "a4:c1:38:00:00:00:00:01-1-64529-external_temperature_sensor_enable",
            "External temperature sensor",
            "external_temperature_sensor",
        ),
    ) == ("enable", 0)
    assert external_entity_role(
        "number",
        (
            "trv_study_external_temperature_sensor_value",
            "a4:c1:38:00:00:00:00:01-1-64529-external_temperature_sensor_value",
            "External temperature sensor value",
            "external_temperature_sensor_value",
        ),
    ) == ("value", 0)


def test_roles_z2m_names() -> None:
    assert external_entity_role(
        "number",
        ("trv_study_external_temperature_input", "0x1234_external_temperature_input_zigbee2mqtt"),
    ) == ("value", 1)
    assert external_entity_role(
        "select",
        ("trv_study_temperature_sensor_select", "0x1234_temperature_sensor_select_zigbee2mqtt"),
    ) == ("select", 0)


@pytest.mark.parametrize(
    ("domain", "names"),
    [
        ("number", ("trv_local_temperature_calibration",)),
        ("number", ("trv_external_temperature_offset",)),
        ("number", ("trv_valve_opening_degree",)),
        ("switch", ("trv_child_lock",)),
        ("switch", ("trv_external_temperature_sensor_value",)),  # a value is not a switch
        ("sensor", ("trv_external_temperature_sensor_value",)),
        ("select", ("trv_preset",)),
    ],
)
def test_roles_ignore_other_entities(domain: str, names: tuple[str, ...]) -> None:
    assert external_entity_role(domain, names) is None


def test_pick_entities() -> None:
    zha = pick_external_entities(
        [
            ("switch.trv_child_lock", "switch", ("trv_child_lock", "", "Child lock", "child_lock")),
            (ZHA.enable or "", "switch", ("trv_study_external_temperature_sensor",)),
            (ZHA.value, "number", ("trv_study_external_temperature_sensor_value",)),
            ("number.trv_calibration", "number", ("trv_local_temperature_calibration",)),
        ]
    )
    assert zha == ZHA
    z2m = pick_external_entities(
        [
            (Z2M.value, "number", ("trv_study_external_temperature_input",)),
            (Z2M.select or "", "select", ("trv_study_temperature_sensor_select",)),
        ]
    )
    assert z2m == Z2M
    assert (
        pick_external_entities([(ZHA.enable or "", "switch", ("external_temperature_sensor",))])
        is None
    )
    assert pick_external_entities([]) is None


def test_mode_from_state() -> None:
    assert mode_from_state(ZHA, "on") is True
    assert mode_from_state(ZHA, "off") is False
    assert mode_from_state(ZHA, None) is None
    assert mode_from_state(ZHA, "weird") is None
    options = ("local_temperature", "remote_temperature", "remote_source_offline")
    assert mode_from_state(Z2M, "remote_temperature", options) is True
    assert mode_from_state(Z2M, "external", ("internal", "external")) is True
    assert mode_from_state(Z2M, "local_temperature", options) is False
    assert mode_from_state(Z2M, "remote_source_offline", options) is False  # fell back
    assert mode_from_state(NUMBER_ONLY, "on") is None
    assert select_option(options, True) == "remote_temperature"
    assert select_option(options, False) == "local_temperature"
    assert select_option(("internal", "external"), True) == "external"
    assert select_option(("a", "b"), False) is None


def test_external_value_rounds_and_clamps() -> None:
    info = ExternalInfo(ZHA, available=True)
    assert external_value(20.04, info) == 20.0
    assert external_value(20.05, info) == 20.1
    assert external_value(-3.0, info) == 0.0
    assert external_value(150.0, info) == 99.9
    assert external_value(20.26, ExternalInfo(ZHA, available=True, step=0.5)) == 20.5


def _plan(
    info: ExternalInfo | None,
    rt: ExternalRuntime,
    *,
    use: bool = True,
    temp: float | None = 20.0,
    hold: bool = False,
    now: float = T0,
) -> ExternalPlan:
    return plan_external(info, rt, use=use, room_temperature=temp, hold=hold, now_ms=now)


def test_activation_writes_value_then_mode() -> None:
    rt = ExternalRuntime()
    info = ExternalInfo(ZHA, available=True, mode=False)
    plan = _plan(info, rt)
    assert plan == ExternalPlan(value=20.0, mode=True, active=False)
    # unknown number state (ZHA before the first write) is fine
    assert _plan(ExternalInfo(ZHA, available=True, mode=None), rt).value == 20.0


def test_active_only_after_write_and_mode_confirmed() -> None:
    rt = ExternalRuntime(managed=True, value_c=20.0, written_ms=T0, value_attempt_ms=T0)
    off = ExternalInfo(ZHA, available=True, mode=False)
    on = ExternalInfo(ZHA, available=True, mode=True)
    now = T0 + EXTERNAL_MIN_WRITE_INTERVAL_MS
    assert not _plan(off, rt, now=now).active
    assert _plan(off, rt, now=now).mode is True  # the TRV fell back: switch it again
    assert _plan(on, rt, now=now).active
    # a number-only TRV is active once written
    assert _plan(ExternalInfo(NUMBER_ONLY, available=True), rt, now=now).active


def test_write_threshold_and_refresh() -> None:
    rt = ExternalRuntime(managed=True, value_c=20.0, written_ms=T0, value_attempt_ms=T0)
    info = ExternalInfo(ZHA, available=True, mode=True)
    later = T0 + 5 * 60_000
    # < 0.2 °C change: nothing, evaluate again at the refresh
    plan = _plan(info, rt, temp=20.14, now=later)
    assert plan.value is None and plan.mode is None
    assert plan.retry_at_ms == T0 + EXTERNAL_REFRESH_MS
    # >= 0.2 °C change: written
    assert _plan(info, rt, temp=20.2, now=later).value == 20.2
    assert _plan(info, rt, temp=19.8, now=later).value == 19.8
    # unchanged but the refresh is due
    assert _plan(info, rt, temp=20.0, now=T0 + EXTERNAL_REFRESH_MS).value == 20.0


def test_rate_limit() -> None:
    rt = ExternalRuntime(managed=True, value_c=20.0, written_ms=T0, value_attempt_ms=T0)
    info = ExternalInfo(ZHA, available=True, mode=True)
    plan = _plan(info, rt, temp=21.0, now=T0 + 10_000)
    assert plan.value is None
    assert plan.retry_at_ms == T0 + EXTERNAL_MIN_WRITE_INTERVAL_MS
    rt.mode_attempt_ms = T0
    plan = _plan(ExternalInfo(ZHA, available=True, mode=False), rt, now=T0 + 10_000)
    assert plan.mode is None
    assert plan.retry_at_ms == T0 + EXTERNAL_MIN_WRITE_INTERVAL_MS


def test_hold_skips_value_writes() -> None:
    rt = ExternalRuntime(managed=True, value_c=20.0, written_ms=T0, value_attempt_ms=T0)
    info = ExternalInfo(ZHA, available=True, mode=True)
    plan = _plan(info, rt, temp=22.0, hold=True, now=T0 + EXTERNAL_REFRESH_MS)
    assert plan.value is None and plan.active


def test_fallback_switches_managed_trv_back() -> None:
    info_on = ExternalInfo(ZHA, available=True, mode=True)
    managed = ExternalRuntime(managed=True, value_c=20.0, written_ms=T0)
    assert _plan(info_on, managed, use=False) == ExternalPlan(mode=False)
    # not managed by the hub (the user's own automation): left alone
    assert _plan(info_on, ExternalRuntime(), use=False) == ExternalPlan()
    # already internal / unavailable / no mode entity: nothing to do
    assert (
        _plan(ExternalInfo(ZHA, available=True, mode=False), managed, use=False) == ExternalPlan()
    )
    assert _plan(ExternalInfo(ZHA, available=False), managed, use=False) == ExternalPlan()
    assert _plan(ExternalInfo(NUMBER_ONLY, available=True), managed, use=False) == ExternalPlan()
    assert _plan(info_on, managed, use=True, temp=None) == ExternalPlan()
    assert _plan(None, managed, use=False) == ExternalPlan()


def test_room_setting_and_store_migration() -> None:
    room = Room.parse({"name": "Study"}, "r1")
    assert room.trv_external_sensor == "auto"
    assert (
        Room.parse({"name": "Study", "trv_external_sensor": "off"}, "r1").trv_external_sensor
        == "off"
    )
    with pytest.raises(HubValidationError):
        Room.parse({"name": "Study", "trv_external_sensor": "on"}, "r1")
    migrated = migrate_stored(4, {"config": {"rooms": [{"id": "r1", "name": "Study"}]}})
    assert migrated["config"]["rooms"][0]["trv_external_sensor"] == "auto"
    kept = migrate_stored(4, {"config": {"rooms": [{"id": "r1", "trv_external_sensor": "off"}]}})
    assert kept["config"]["rooms"][0]["trv_external_sensor"] == "off"


def test_cycle_guard_settings() -> None:
    settings = HubSettings()
    assert settings.cycle_guard is True
    assert settings.cycle_guard_max_off_min == 60
    merged = settings.merged({"cycle_guard": False, "cycle_guard_max_off_min": 90})
    assert (merged.cycle_guard, merged.cycle_guard_max_off_min) == (False, 90)
    for bad in ({"cycle_guard": "yes"}, {"cycle_guard_max_off_min": 5}):
        with pytest.raises(HubValidationError):
            settings.merged(bad)
