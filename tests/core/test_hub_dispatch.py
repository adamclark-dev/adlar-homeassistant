"""Unit tests of the safe Octopus dispatch rules (core/hub/dispatch.py, 0.13.0)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from custom_components.adlar_heatpump.core.hub.dispatch import (
    IGNORED_BOOST,
    IGNORED_NOT_CHARGING,
    evaluate_dispatch,
    is_peak_source,
    parse_planned_items,
    pick_charging_entity,
)
from custom_components.adlar_heatpump.core.hub.model import HubSettings, HubValidationError

MIN = 60_000
NOW = datetime(2026, 12, 2, 10, 30, tzinfo=UTC).timestamp() * 1000


def _attrs(source: str | None) -> dict[str, object]:
    current: dict[str, object] = {
        "start": "2026-12-02T10:00:00+00:00",
        "end": "2026-12-02T11:00:00+00:00",
    }
    if source is not None:
        current["source"] = source
    return {
        "planned_dispatches": [
            current,
            {
                "start": "2026-12-02T13:00:00+00:00",
                "end": "2026-12-02T14:00:00+00:00",
                "source": "smart-charge",
            },
            {
                "start": "2026-12-02T15:00:00+00:00",
                "end": "2026-12-02T16:00:00+00:00",
                "source": "bump-charge",
            },
        ],
        "current_start": "2026-12-02T10:00:00+00:00",
        "current_end": "2026-12-02T11:00:00+00:00",
    }


def _hours(windows: list[tuple[float, float]]) -> list[int]:
    return [datetime.fromtimestamp(start / 1000, tz=UTC).hour for start, _ in windows]


def test_peak_sources() -> None:
    for source in ("boost", "BOOST", "bump", "bump-charge", "Bump-Charge"):
        assert is_peak_source(source)
    for source in ("smart-charge", "", None, 3):
        assert not is_peak_source(source)
    items = parse_planned_items(_attrs("boost")["planned_dispatches"])
    assert [item[2] for item in items] == ["boost", "smart-charge", "bump-charge"]


def test_boost_dispatch_ignored() -> None:
    """A boost / bump charge is billed at peak: not cheap; future bump windows dropped too."""
    result = evaluate_dispatch(state_on=True, attributes=_attrs("boost"), now_ms=NOW)
    assert not result.active and result.ignored_reason == IGNORED_BOOST
    assert _hours(result.windows) == [13]
    result = evaluate_dispatch(state_on=True, attributes=_attrs("bump"), now_ms=NOW)
    assert not result.active and result.ignored_reason == IGNORED_BOOST


def test_smart_charge_and_unknown_source_accepted() -> None:
    for source in ("smart-charge", None):
        result = evaluate_dispatch(state_on=True, attributes=_attrs(source), now_ms=NOW)
        assert result.active and result.ignored_reason is None
        assert _hours(result.windows) == [10, 13]


def test_not_charging_ignored() -> None:
    result = evaluate_dispatch(
        state_on=True, attributes=_attrs("smart-charge"), now_ms=NOW, charging=False
    )
    assert not result.active and result.ignored_reason == IGNORED_NOT_CHARGING
    # future planned windows still count for planning
    assert _hours(result.windows) == [13]


def test_charging_accepted() -> None:
    result = evaluate_dispatch(
        state_on=True, attributes=_attrs("smart-charge"), now_ms=NOW, charging=True
    )
    assert result.active and result.ignored_reason is None
    assert _hours(result.windows) == [10, 13]


def test_off_is_not_ignored_just_inactive() -> None:
    result = evaluate_dispatch(
        state_on=False, attributes=_attrs("smart-charge"), now_ms=NOW, charging=False
    )
    assert not result.active and result.ignored_reason is None
    assert _hours(result.windows) == [13]


def test_running_window_without_planned_item() -> None:
    """current_start / current_end have no source: accepted (unless not charging)."""
    attributes = {
        "current_start": "2026-12-02T10:00:00+00:00",
        "current_end": "2026-12-02T11:00:00+00:00",
    }
    result = evaluate_dispatch(state_on=True, attributes=attributes, now_ms=NOW)
    assert result.active and result.windows == [(NOW - 30 * MIN, NOW + 30 * MIN)]
    result = evaluate_dispatch(state_on=True, attributes=attributes, now_ms=NOW, charging=False)
    assert not result.active and result.windows == []


def test_pick_charging_entity() -> None:
    wall = (
        "binary_sensor.infrastructure_tesla_wall_connector_contactor_closed",
        "tesla_wall_connector",
    )
    car = ("binary_sensor.model_y_charging", "teslemetry")
    phone = ("binary_sensor.pixel_is_charging", "mobile_app")
    # auto: the wall connector is preferred over other chargers
    assert pick_charging_entity("", [wall, car, phone]) == wall[0]
    # auto: a single other charger; phones are never picked
    assert pick_charging_entity("", [car, phone]) == car[0]
    assert pick_charging_entity("", [phone]) is None
    # auto: ambiguous or nothing -> not required
    assert pick_charging_entity("", [car, ("binary_sensor.other", "x")]) is None
    assert pick_charging_entity("", []) is None
    # none / explicit
    assert pick_charging_entity("none", [wall]) is None
    assert pick_charging_entity("binary_sensor.mine", []) == "binary_sensor.mine"


def test_charging_entity_setting() -> None:
    settings = HubSettings()
    assert settings.dispatch_charging_entity == ""
    assert settings.merged({"dispatch_charging_entity": "none"}).dispatch_charging_entity == "none"
    entity = "binary_sensor.wall_charging"
    assert settings.merged({"dispatch_charging_entity": entity}).dispatch_charging_entity == entity
    for bad in ("sensor.x", 3, "nonsense"):
        with pytest.raises(HubValidationError):
            settings.merged({"dispatch_charging_entity": bad})
