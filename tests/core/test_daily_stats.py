"""Tests of the daily statistics and the weekly report (core/report/, 0.10.0)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.hub.errors import HubValidationError
from custom_components.adlar_heatpump.core.report.daily_stats import (
    HOUSE,
    DailyStats,
    RoomSample,
    StatsSample,
    split_by_day,
)
from custom_components.adlar_heatpump.core.report.weekly import (
    ReportContext,
    WaterHeaterInput,
    build_weekly_report,
    parse_report_setting,
    recommend,
    report_due,
    summary_text,
)

AMS = ZoneInfo("Europe/Amsterdam")
MIN = 60_000


def ms(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> float:
    return datetime(year, month, day, hour, minute, tzinfo=AMS).timestamp() * 1000


def run(stats: DailyStats, start: float, minutes: int, **sample: object) -> float:
    """Sample once a minute for ``minutes``; ``energy_kwh`` grows by ``kwh_per_min``."""
    energy = float(sample.pop("energy_start", 0.0))  # type: ignore[arg-type]
    per_min = float(sample.pop("kwh_per_min", 0.0))  # type: ignore[arg-type]
    now = start
    for _ in range(minutes + 1):
        stats.sample(now, AMS, StatsSample(energy_kwh=energy, **sample))  # type: ignore[arg-type]
        energy += per_min
        now += MIN
    return energy


def test_energy_heat_cost_and_price_levels() -> None:
    stats = DailyStats()
    run(
        stats,
        ms(2026, 1, 10, 10),
        60,
        kwh_per_min=0.02,
        cop=4.0,
        price=0.25,
        price_level="cheap",
        outdoor=5.0,
        flow=35.0,
        return_temp=30.0,
        running=True,
        integral=0.8,
    )
    day = stats.days["2026-01-10"]
    assert day.minutes == pytest.approx(60)
    assert day.electricity_kwh == pytest.approx(1.2)
    assert day.heat_kwh == pytest.approx(4.8)
    assert day.cop == pytest.approx(4.0)
    assert day.cost == pytest.approx(0.3)
    assert day.price_kwh["cheap"] == pytest.approx(1.2)
    assert day.mean_outdoor == pytest.approx(5.0)
    assert day.mean_flow == pytest.approx(35.0)
    assert day.mean_return == pytest.approx(30.0)
    assert day.mean_integral == pytest.approx(0.8)


def test_no_price_counts_as_unknown_level_and_counter_reset_rebases() -> None:
    stats = DailyStats()
    start = ms(2026, 1, 10, 10)
    stats.sample(start, AMS, StatsSample(energy_kwh=100.0, price_level="cheap"))
    stats.sample(start + MIN, AMS, StatsSample(energy_kwh=100.5, price_level="cheap"))
    stats.sample(start + 2 * MIN, AMS, StatsSample(energy_kwh=0.2))  # reset: 0.2 since then
    stats.sample(start + 3 * MIN, AMS, StatsSample(energy_kwh=0.4))
    day = stats.days["2026-01-10"]
    assert day.electricity_kwh == pytest.approx(0.9)
    assert day.price_kwh == {"unknown": pytest.approx(0.9)}


def test_energy_source_change_rebases() -> None:
    stats = DailyStats()
    start = ms(2026, 1, 10, 10)
    stats.sample(start, AMS, StatsSample(energy_kwh=4.0, energy_source="device_daily"))
    stats.sample(start + MIN, AMS, StatsSample(energy_kwh=4.1, energy_source="device_daily"))
    stats.sample(start + 2 * MIN, AMS, StatsSample(energy_kwh=1234.0, energy_source="measured"))
    stats.sample(start + 3 * MIN, AMS, StatsSample(energy_kwh=1234.2, energy_source="measured"))
    assert stats.days["2026-01-10"].electricity_kwh == pytest.approx(0.3)
    assert DailyStats.from_dict(stats.to_dict()).last_energy_source == "measured"


def test_interval_across_midnight_is_split() -> None:
    stats = DailyStats()
    start = ms(2026, 1, 10, 23, 59)
    stats.sample(start - 30_000, AMS, StatsSample(energy_kwh=0.0, outdoor=2.0))
    stats.sample(start + 90_000, AMS, StatsSample(energy_kwh=1.0, outdoor=2.0))  # 00:00:30
    assert stats.days["2026-01-10"].electricity_kwh == pytest.approx(0.75)
    assert stats.days["2026-01-11"].electricity_kwh == pytest.approx(0.25)
    assert stats.days["2026-01-11"].minutes == pytest.approx(0.5)


def test_dst_days_have_23_and_25_hours() -> None:
    stats = DailyStats()
    run(stats, ms(2026, 3, 28, 23, 0), 26 * 60, outdoor=3.0)
    assert stats.days["2026-03-29"].minutes == pytest.approx(23 * 60)
    stats = DailyStats()
    run(stats, ms(2026, 10, 24, 23, 0), 27 * 60, outdoor=3.0)
    assert stats.days["2026-10-25"].minutes == pytest.approx(25 * 60)
    parts = split_by_day(ms(2026, 10, 24, 23), ms(2026, 10, 26, 1), AMS)
    assert [p[0] for p in parts] == [date(2026, 10, 24), date(2026, 10, 25), date(2026, 10, 26)]
    assert parts[1][1] == pytest.approx(25 / 27)


def test_long_gap_counts_energy_but_no_time() -> None:
    stats = DailyStats()
    start = ms(2026, 1, 10, 10)
    stats.sample(start, AMS, StatsSample(energy_kwh=1.0, outdoor=5.0))
    stats.sample(start + 60 * MIN, AMS, StatsSample(energy_kwh=3.0, outdoor=5.0))
    day = stats.days["2026-01-10"]
    assert day.minutes == 0
    assert day.electricity_kwh == pytest.approx(2.0)


def test_room_comfort_minutes() -> None:
    stats = DailyStats()
    rooms = (
        RoomSample("a", "Kitchen", 19.0, 20.0),  # cold
        RoomSample("b", "Study", 21.5, 20.0),  # warm
        RoomSample("c", "Hall", 18.0, None),  # not heated
        RoomSample(HOUSE, "House", 19.8, 20.0),
    )
    run(stats, ms(2026, 1, 10, 10), 90, rooms=rooms)
    day = stats.days["2026-01-10"]
    assert day.rooms["a"].cold_minutes == pytest.approx(90)
    assert day.rooms["b"].warm_minutes == pytest.approx(90)
    assert "c" not in day.rooms
    assert day.max_cold_minutes() == pytest.approx(90)  # rooms win over the house


def test_compressor_fallback_and_hub_cycles() -> None:
    stats = DailyStats()
    t = ms(2026, 1, 10, 10)
    stats.compressor(t, AMS, False)
    stats.compressor(t + 5 * MIN, AMS, True)
    stats.compressor(t + 25 * MIN, AMS, False)
    stats.compressor(t + 40 * MIN, AMS, True)
    stats.compressor(t + 50 * MIN, AMS, False)
    day = stats.days["2026-01-10"]
    assert day.starts == 2
    assert day.runs == [20, 10]
    assert day.median_run == 15
    stats.set_cycles(date(2026, 1, 10), 5, [(t, t + 30 * MIN)])
    stats.compressor(t + 60 * MIN, AMS, True)  # observed starts no longer count
    assert day.starts == 5
    assert day.runs == [30]


def test_round_trip_and_retention() -> None:
    stats = DailyStats()
    run(stats, ms(2026, 1, 1, 10), 5, rooms=(RoomSample("a", "Kitchen", 19.0, 20.0),))
    stats.add_defrost(ms(2026, 1, 1, 11), AMS, 4.5)
    stats.add_hot_water_cycle(ms(2026, 1, 1, 12), AMS, 3.0, 1.0)
    copy = DailyStats.from_dict(stats.to_dict())
    assert copy.to_dict() == stats.to_dict()
    run(stats, ms(2026, 3, 15, 10), 2)
    assert "2026-01-01" not in stats.days  # older than 60 days
    assert DailyStats.from_dict({"days": [{"date": "bad"}, "x"]}).days == {}


# ------------------------------------------------------------------ weekly report


def _week(stats: DailyStats, first: date, *, cop: float, kwh_per_min: float, starts: int) -> None:
    energy = 0.0
    for offset in range(7):
        d = first + timedelta(days=offset)
        start = ms(d.year, d.month, d.day, 8)
        energy = run(
            stats,
            start,
            120,
            energy_start=energy,
            kwh_per_min=kwh_per_min,
            cop=cop,
            price=0.3,
            price_level="cheap" if offset % 2 else "expensive",
            outdoor=4.0,
            flow=34.0,
            return_temp=30.0,
            running=True,
            integral=1.5,
            rooms=(RoomSample("a", "Kitchen", 20.0, 20.0),),
        )
        stats.set_cycles(d, starts, [(start, start + 20 * MIN)] * starts)
        stats.last_sample_ms = None  # the next day starts a fresh interval


def test_week_comparison() -> None:
    stats = DailyStats()
    _week(stats, date(2026, 1, 5), cop=3.0, kwh_per_min=0.01, starts=40)
    _week(stats, date(2026, 1, 12), cop=4.0, kwh_per_min=0.01, starts=20)
    now = ms(2026, 1, 18, 20)
    report = build_weekly_report(stats, now_ms=now, tz=AMS, context=ReportContext(price_aware=True))
    assert report["period"]["start"] == "2026-01-12"
    assert report["period"]["end"] == "2026-01-18"
    assert report["current"]["scop"] == pytest.approx(4.0)
    assert report["previous"]["scop"] == pytest.approx(3.0)
    assert report["current"]["electricity_kwh"] == pytest.approx(8.4)
    assert report["current"]["starts_per_day"] == 20
    assert report["previous"]["starts_per_day"] == 40
    assert report["current"]["median_run_min"] == 20
    assert report["current"]["cost_per_kwh_heat"] == pytest.approx(0.075)
    assert len(report["days"]) == 7
    assert report["rooms"][0]["name"] == "Kitchen"
    assert report["rooms"][0]["cold_pct"] == 0
    back = build_weekly_report(stats, now_ms=now, tz=AMS, weeks_back=1)
    assert back["current"]["scop"] == pytest.approx(3.0)
    assert back["period"]["partial"] is False
    assert back["recommendation"]["key"] == "short_cycling"
    assert "Kitchen" not in summary_text(report, "Aurora")
    assert "SCOP 4" in summary_text(report, "Aurora")


def _metrics(**values: object) -> dict[str, object]:
    return {"starts_per_day": 10, "cheap_share_pct": 50, "mean_integral": 0.2, **values}


def _room(name: str, cold: float) -> dict[str, object]:
    return {"name": name, "cold_pct": cold, "hours": 100}


def test_recommendation_rules_in_order() -> None:
    ctx = ReportContext(
        price_aware=False, autotune_enabled=False, positional=True, cycle_guard=False
    )
    heater = [{"title": "Fjord", "current": {"heater_share_pct": 25}}]
    everything = recommend(
        _metrics(starts_per_day=40, cheap_share_pct=10, mean_integral=2.0),
        [_room("Kitchen", 5), _room("Study", 22)],
        heater,
        ctx,
    )
    assert everything["key"] == "room_cold"
    assert everything["room"] == "Study"
    assert "lockshield" in everything["text"]
    rest = recommend(_metrics(starts_per_day=40), [], heater, ctx)
    assert rest["key"] == "short_cycling"
    assert "cycle guard" in rest["text"]
    with_guard = recommend(
        _metrics(starts_per_day=40), [], [], ReportContext(cycle_guard=True, min_run_min=30)
    )
    assert "minimum run time (now 30 min)" in with_guard["text"]
    assert recommend(_metrics(cheap_share_pct=10), [], heater, ctx)["key"] == "price_aware"
    assert recommend(_metrics(mean_integral=-1.5), [], heater, ctx)["key"] == "curve_autotune"
    assert recommend(_metrics(), [], heater, ctx)["key"] == "water_heater_heater"
    assert recommend(_metrics(), [], [], ctx)["key"] == "all_good"
    # settings already on: those rules do not fire
    on = ReportContext(price_aware=True, autotune_enabled=True, positional=True)
    assert recommend(_metrics(cheap_share_pct=10, mean_integral=2), [], [], on)["key"] == "all_good"


def test_water_heater_in_report() -> None:
    heater = DailyStats()
    run(
        heater,
        ms(2026, 1, 15, 10),
        60,
        kwh_per_min=0.02,
        heater_kwh=0.0,
    )
    heater.add_hot_water_cycle(ms(2026, 1, 15, 11), AMS, 3.6, 1.2)
    report = build_weekly_report(
        DailyStats(),
        now_ms=ms(2026, 1, 18, 20),
        tz=AMS,
        water_heaters=[WaterHeaterInput("Fjord", heater)],
    )
    entry = report["water_heaters"][0]
    assert entry["current"]["hot_water_cop"] == pytest.approx(3.0)
    assert entry["current"]["electricity_kwh"] == pytest.approx(1.2)
    assert report["has_data"] is False


def test_report_settings_validation() -> None:
    assert (
        parse_report_setting("report_notify", "notify.mobile_app_phone")
        == "notify.mobile_app_phone"
    )
    assert parse_report_setting("report_notify", "persistent") == "persistent"
    assert parse_report_setting("report_day", "mon") == "mon"
    assert parse_report_setting("report_time", "07:05") == "07:05"
    for key, value in (
        ("report_notify", "light.kitchen"),
        ("report_day", "monday"),
        ("report_time", "24:00"),
        ("report_time", 18),
    ):
        with pytest.raises(HubValidationError):
            parse_report_setting(key, value)


def test_report_due_schedule() -> None:
    sunday_1800 = ms(2026, 1, 18, 18)
    assert report_due(sunday_1800 - MIN, AMS, "sun", "18:00", None) is None
    assert report_due(sunday_1800, AMS, "sun", "18:00", None) == sunday_1800
    assert report_due(sunday_1800 + 5 * MIN, AMS, "sun", "18:00", sunday_1800) is None  # sent
    assert report_due(sunday_1800 + 11 * 3_600_000, AMS, "sun", "18:00", None) == sunday_1800
    assert report_due(sunday_1800 + 13 * 3_600_000, AMS, "sun", "18:00", None) is None
    # the week after, the previous delivery does not block
    assert report_due(sunday_1800 + 7 * 86_400_000, AMS, "sun", "18:00", sunday_1800) is not None
    # across the DST change (Sunday 29 March 2026): still 18:00 local
    dst = ms(2026, 3, 29, 18)
    assert report_due(dst, AMS, "sun", "18:00", sunday_1800) == dst
    assert report_due(ms(2026, 1, 19, 7, 30), AMS, "mon", "07:30", None) == ms(2026, 1, 19, 7, 30)


def test_report_due_never_twice_in_a_week() -> None:
    """Moving the delivery day / time after this week's report does not send a second one."""
    sunday_1800 = ms(2026, 1, 18, 18)
    # sent Sunday 18:00, then the time moved to 20:00 the same evening
    assert report_due(ms(2026, 1, 18, 20), AMS, "sun", "20:00", sunday_1800) is None
    # sent Sunday, then the day moved to Monday
    assert report_due(ms(2026, 1, 19, 18), AMS, "mon", "18:00", sunday_1800) is None
    # a delivery sent 12 h late does not block the next regular one
    late = sunday_1800 + 12 * 3_600_000
    assert report_due(sunday_1800 + 7 * 86_400_000, AMS, "sun", "18:00", late) is not None
