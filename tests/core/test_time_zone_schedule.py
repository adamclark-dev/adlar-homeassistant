"""Port of the pure parts of test/unit/time-zone-schedule.test.js (Europe/Amsterdam, DST 2026)."""

from __future__ import annotations

from custom_components.adlar_heatpump.core.building.preheat import calculate_pre_heat_duration
from custom_components.adlar_heatpump.core.util.time_format import (
    format_day_month_time,
    next_local_midnight,
    next_local_time,
    start_of_local_day,
    zoned_time_to_utc,
)

from ._util import iso_dt, js_iso

TZ = "Europe/Amsterdam"


def test_zoned_time_to_utc_winter_and_summer() -> None:
    assert js_iso(zoned_time_to_utc(2026, 1, 15, 7, 0, TZ)) == "2026-01-15T06:00:00.000Z"
    assert js_iso(zoned_time_to_utc(2026, 7, 15, 7, 0, TZ)) == "2026-07-15T05:00:00.000Z"


def test_zoned_time_to_utc_day_overflow() -> None:
    assert js_iso(zoned_time_to_utc(2026, 12, 32, 0, 0, TZ)) == "2026-12-31T23:00:00.000Z"


def test_zoned_time_to_utc_spring_forward_gap() -> None:
    assert js_iso(zoned_time_to_utc(2026, 3, 29, 2, 30, TZ)) == "2026-03-29T01:30:00.000Z"


def test_start_of_local_day() -> None:
    assert (
        js_iso(start_of_local_day(iso_dt("2026-10-24T23:30:00Z"), TZ)) == "2026-10-24T22:00:00.000Z"
    )
    assert (
        js_iso(start_of_local_day(iso_dt("2026-10-24T21:30:00Z"), TZ)) == "2026-10-23T22:00:00.000Z"
    )


def test_next_local_midnight() -> None:
    assert (
        js_iso(next_local_midnight(iso_dt("2026-07-15T12:00:00Z"), TZ))
        == "2026-07-15T22:00:00.000Z"
    )
    assert (
        js_iso(next_local_midnight(iso_dt("2026-01-15T12:00:00Z"), TZ))
        == "2026-01-15T23:00:00.000Z"
    )
    assert (
        js_iso(next_local_midnight(iso_dt("2026-10-24T22:00:00Z"), TZ))
        == "2026-10-25T23:00:00.000Z"
    )
    assert (
        js_iso(next_local_midnight(iso_dt("2026-03-28T23:00:00Z"), TZ))
        == "2026-03-29T22:00:00.000Z"
    )
    assert (
        js_iso(next_local_midnight(iso_dt("2026-07-15T22:00:00Z"), TZ))
        == "2026-07-16T22:00:00.000Z"
    )


def test_next_local_time() -> None:
    now = iso_dt("2026-07-15T12:00:00Z")  # 14:00 CEST
    assert js_iso(next_local_time(18, 30, TZ, now)) == "2026-07-15T16:30:00.000Z"
    assert js_iso(next_local_time(7, 0, TZ, now)) == "2026-07-16T05:00:00.000Z"
    assert js_iso(next_local_time(14, 0, TZ, now)) == "2026-07-16T12:00:00.000Z"
    assert (
        js_iso(next_local_time(7, 0, TZ, iso_dt("2026-10-24T22:30:00Z")))
        == "2026-10-25T06:00:00.000Z"
    )


def test_format_day_month_time() -> None:
    assert format_day_month_time(iso_dt("2026-10-31T21:38:00Z"), TZ) == "31-Oct 22:38"
    assert format_day_month_time(iso_dt("2026-10-31T23:30:00Z"), TZ) == "1-Nov 00:30"
    assert format_day_month_time(iso_dt("2026-07-01T05:07:00Z"), TZ) == "1-Jul 07:07"


def test_preheat_classes_used_by_the_card() -> None:
    assert calculate_pre_heat_duration(15, 1) == 4
