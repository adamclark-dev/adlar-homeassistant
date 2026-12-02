"""Parity: lib/shared/utils/time-format.ts -> core/util/time_format.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.util import time_format as tf

from ._bhelpers import assert_matches, cases, iso, js_iso

CASES = cases("time_format")


def _run(fn: str, args: list[Any]) -> Any:
    if fn == "formatHourMinute":
        return tf.format_hour_minute(iso(args[0]), args[1])
    if fn == "formatDayMonthTime":
        return tf.format_day_month_time(iso(args[0]), args[1])
    if fn == "formatDateTimeMinutes":
        return tf.format_date_time_minutes(iso(args[0]), args[1])
    if fn == "getZonedMinuteOfDay":
        return tf.get_zoned_minute_of_day(iso(args[0]), args[1])
    if fn == "getZonedDate":
        return tf.get_zoned_date(iso(args[0]), args[1])
    if fn == "startOfLocalDay":
        return js_iso(tf.start_of_local_day(iso(args[0]), args[1]))
    if fn == "nextLocalMidnight":
        return js_iso(tf.next_local_midnight(iso(args[0]), args[1]))
    if fn == "getZonedHour":
        return tf.get_zoned_hour(iso(args[0]), args[1])
    if fn == "nextLocalTime":
        return js_iso(tf.next_local_time(args[0], args[1], args[2], iso(args[3])))
    if fn == "getSolarHour":
        return tf.get_solar_hour(iso(args[0]), args[1])
    if fn == "zonedTimeToUtc":
        return js_iso(tf.zoned_time_to_utc(*args))
    raise AssertionError(fn)


@pytest.mark.parametrize(
    "case",
    [c for c in CASES if c["input"]["fn"] != "resolveHomeyTimezone"],
    ids=lambda c: c["name"],
)
def test_time_format(case: dict[str, Any]) -> None:
    assert_matches(_run(case["input"]["fn"], case["input"]["args"]), case["output"])


@pytest.mark.parametrize(
    "case",
    [c for c in CASES if c["input"]["fn"] == "resolveHomeyTimezone"],
    ids=lambda c: c["name"],
)
def test_resolve_timezone(case: dict[str, Any]) -> None:
    """The Homey clock object is gone: an empty or missing name falls back to UTC."""
    attempt = case["input"]["args"][0]
    if not attempt["ok"]:
        pytest.skip("Homey getTimezone() throwing has no Python equivalent")
    assert tf.resolve_timezone(attempt.get("value")) == case["output"]
