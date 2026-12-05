"""Energy ledger: heat and electricity per hour incl. standby, defrost and gaps (0.11.0)."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.cop.hourly_cop import migrate_history
from custom_components.adlar_heatpump.core.energy.ledger import (
    HOUR_MS,
    KEEP_DAYS,
    MAX_STEP_MS,
    EnergyLedger,
    LedgerSample,
    LedgerTotals,
    combined_totals,
    heat_power_w,
    local_hour_start,
)

AMS = ZoneInfo("Europe/Amsterdam")
STEP = 30_000
T0 = datetime(2026, 1, 12, 10, 0, tzinfo=UTC).timestamp() * 1000  # 11:00 local


def run(ledger: EnergyLedger, sample: LedgerSample | None, start: float, minutes: float) -> float:
    """Sample every 30 s for ``minutes``; returns the end time (the last sample is held)."""
    steps = int(minutes * 60_000 / STEP)
    for i in range(steps + 1):
        ledger.sample(start + i * STEP, AMS, sample)
    return start + steps * STEP


def test_heat_power_formula() -> None:
    """20 L/min with 5 K spread = 20 / 60 × 4.186 × 5 kW."""
    assert heat_power_w(20, 30, 35) == pytest.approx(20 / 60 * 4.186 * 5 * 1000)
    assert heat_power_w(20, 35, 33) < 0  # defrost: heat taken from the water


def test_running_hour_heat_and_electricity() -> None:
    """One hour at 1 kW electricity and 4 kW heat: 1 kWh / 4 kWh, COP 4."""
    ledger = EnergyLedger()
    run(ledger, LedgerSample(power_w=1000, running=True, heat_w=4000), T0, 60)
    totals = ledger.totals(T0 + 59 * 60_000, AMS, 24)
    assert totals.elec_sh == pytest.approx(1.0)
    assert totals.heat_sh == pytest.approx(4.0)
    assert totals.cop == pytest.approx(4.0)
    assert totals.hours == 1
    assert ledger.heat_produced_kwh == pytest.approx(4.0)


def test_standby_counts_in_cop_but_not_heat() -> None:
    """Idle power is standby electricity: it lowers the COP, no heat is booked while idle."""
    ledger = EnergyLedger()
    end = run(ledger, LedgerSample(power_w=1000, running=True, heat_w=4000), T0, 60)
    # 25 W standby for 4 hours with a (phantom) heat reading that must be ignored
    run(ledger, LedgerSample(power_w=25, running=False, heat_w=1400), end, 240)
    totals = ledger.totals(end + 240 * 60_000, AMS, 24)
    assert totals.elec_idle == pytest.approx(0.1)
    assert totals.heat == pytest.approx(4.0)
    assert totals.cop == pytest.approx(4.0 / 1.1)
    assert totals.attributes()["standby_kwh"] == pytest.approx(0.1)


def test_defrost_negative_heat_is_kept_and_debt_paid() -> None:
    """Defrost heat is negative, kept in the window and paid off in the lifetime counter."""
    ledger = EnergyLedger()
    end = run(ledger, LedgerSample(power_w=1000, running=True, heat_w=4000), T0, 30)
    produced = ledger.heat_produced_kwh
    end = run(ledger, LedgerSample(power_w=1200, running=True, defrost=True, heat_w=-6000), end, 5)
    assert ledger.heat_produced_kwh == pytest.approx(produced)  # never decreases
    assert ledger.heat_debt_kwh == pytest.approx(0.5)
    run(ledger, LedgerSample(power_w=1000, running=True, heat_w=4000), end, 15)
    totals = ledger.totals(end + 15 * 60_000, AMS, 24)
    assert totals.defrost_heat == pytest.approx(-0.5)
    assert totals.heat == pytest.approx(2.0 - 0.5 + 1.0)
    assert totals.electricity == pytest.approx(0.5 + 0.1 + 0.25)
    assert ledger.heat_debt_kwh == 0
    assert ledger.heat_produced_kwh == pytest.approx(2.5)


def test_gaps_and_unknown_power_are_not_credited() -> None:
    """A gap above 2 min, a None sample and an unknown power credit nothing."""
    ledger = EnergyLedger()
    running = LedgerSample(power_w=1000, running=True, heat_w=3000)
    ledger.sample(T0, AMS, running)
    ledger.sample(T0 + MAX_STEP_MS + 1, AMS, running)  # HA was down
    assert ledger.buckets == {}
    ledger.sample(T0 + MAX_STEP_MS + 1 + STEP, AMS, None)  # credited: 30 s
    ledger.sample(T0 + MAX_STEP_MS + 1 + 2 * STEP, AMS, running)  # after None: nothing
    totals = ledger.totals(T0 + 10 * 60_000, AMS, 24)
    assert totals.elec_sh == pytest.approx(1000 * STEP / HOUR_MS / 1000)
    unknown = EnergyLedger()
    run(unknown, LedgerSample(power_w=None, running=True, heat_w=3000), T0, 10)
    run(unknown, LedgerSample(power_w=1000, running=True, heat_w=None), T0 + 13 * 60_000, 10)
    run(unknown, LedgerSample(power_w=0, running=True, heat_w=3000), T0 + 26 * 60_000, 10)
    assert unknown.buckets == {}
    assert unknown.unmeasured_ms == pytest.approx(30 * 60_000)


def test_mode_split_cooling_and_idle_share() -> None:
    """Space heating / hot water split with pro-rata standby; cooling is excluded."""
    ledger = EnergyLedger()
    end = run(ledger, LedgerSample(power_w=1000, running=True, heat_w=4000), T0, 60)
    end = run(
        ledger, LedgerSample(power_w=2000, use="hot_water", running=True, heat_w=5000), end, 30
    )
    end = run(ledger, LedgerSample(power_w=40, running=False), end, 60)
    run(ledger, LedgerSample(power_w=1500, use="cooling", running=True, heat_w=-4000), end, 60)
    totals = ledger.totals(end + 60 * 60_000, AMS, 24)
    assert totals.elec_cool == pytest.approx(1.5)
    assert totals.electricity == pytest.approx(1.0 + 1.0 + 0.04)
    assert totals.heat_sh == pytest.approx(4.0) and totals.heat_dhw == pytest.approx(2.5)
    assert totals.space_heating_electricity == pytest.approx(1.02)
    assert totals.hot_water_electricity == pytest.approx(1.02)
    assert totals.space_heating_cop == pytest.approx(4.0 / 1.02)
    assert totals.hot_water_cop == pytest.approx(2.5 / 1.02)
    assert totals.cop == pytest.approx(6.5 / 2.04)


def test_discrete_bookings_fjord() -> None:
    """Interval electricity and cycle heat (Fjord); a meter sample credits electricity only."""
    ledger = EnergyLedger()
    ledger.add_electricity(T0 + 7.5 * 60_000, AMS, 0.4, "hot_water")
    ledger.add_heat(T0 + 40 * 60_000, AMS, 1.2, "hot_water")
    meter = LedgerSample(power_w=800, use="hot_water", running=True, discrete_heat=True)
    run(ledger, meter, T0 + 60 * 60_000, 30)
    totals = ledger.totals(T0 + 95 * 60_000, AMS, 24)
    assert totals.elec_dhw == pytest.approx(0.4 + 0.4)
    assert totals.heat_dhw == pytest.approx(1.2)
    assert totals.hot_water_cop == pytest.approx(1.2 / 0.8)
    assert ledger.heat_produced_kwh == pytest.approx(1.2)


def test_interval_split_at_hour_and_windows() -> None:
    """An interval across the hour is split; windows are whole local hours."""
    ledger = EnergyLedger()
    start = T0 + 59 * 60_000 + 45_000
    ledger.sample(start, AMS, LedgerSample(power_w=3600, running=False))
    ledger.sample(start + 30_000, AMS, None)
    assert sorted(ledger.buckets) == [int(T0), int(T0 + HOUR_MS)]
    assert ledger.buckets[int(T0)].elec_idle == pytest.approx(0.015)
    assert ledger.buckets[int(T0 + HOUR_MS)].elec_idle == pytest.approx(0.015)
    now = T0 + HOUR_MS + 60_000
    assert ledger.totals(now, AMS, 1).elec_idle == pytest.approx(0.015)
    assert ledger.totals(now, AMS, 2).elec_idle == pytest.approx(0.03)
    assert local_hour_start(T0 + 1234, AMS) == T0


def test_cop_threshold_and_daily() -> None:
    """COP is None below 0.1 kWh; daily rows per local day, today last."""
    ledger = EnergyLedger()
    run(ledger, LedgerSample(power_w=100, running=True, heat_w=400), T0, 30)
    now = T0 + 31 * 60_000
    assert ledger.totals(now, AMS, 24).cop is None  # 0.05 kWh
    days = ledger.daily(now, AMS, 3)
    assert [d["date"] for d in days] == ["2026-01-10", "2026-01-11", "2026-01-12"]
    assert days[-1]["heat_kwh"] == pytest.approx(0.2)
    assert days[-1]["cop"] is None and days[0]["electricity_kwh"] == 0


def test_round_trip_prune_and_combined() -> None:
    """to_dict / from_dict keep buckets and counters; old hours are pruned; systems add up."""
    ledger = EnergyLedger()
    ledger.add_heat(T0 - (KEEP_DAYS + 1) * 24 * HOUR_MS, AMS, 1.0, "space_heating")
    run(ledger, LedgerSample(power_w=1000, running=True, heat_w=3000), T0, 60)
    assert min(ledger.buckets) >= T0 - KEEP_DAYS * 24 * HOUR_MS
    restored = EnergyLedger.from_dict(ledger.to_dict())
    assert restored.buckets == ledger.buckets
    assert restored.heat_produced_kwh == pytest.approx(ledger.heat_produced_kwh)
    assert EnergyLedger.from_dict("garbage").buckets == {}
    other = EnergyLedger()
    other.add_electricity(T0, AMS, 1.0, "hot_water")
    other.add_heat(T0, AMS, 2.0, "hot_water")
    total = combined_totals([ledger, other], T0 + 30 * 60_000, AMS, 24)
    assert total.cop == pytest.approx(5.0 / 2.0)
    assert (LedgerTotals() + total).heat == pytest.approx(5.0)


def test_history_migration_adds_ledger() -> None:
    """History Store v2 -> v3 adds an empty ledger and keeps the rest."""
    migrated = migrate_history(2, {"rolling_cop": {"dataPoints": []}, "scop": {}})
    assert migrated["ledger"]["buckets"] == []
    assert "scop" in migrated and "rolling_cop" in migrated
    assert "ledger" in migrate_history(1, {})


def test_weekly_report_uses_the_ledger() -> None:
    """Week COP / heat and the day COP come from the ledger; split and system when given."""
    from custom_components.adlar_heatpump.core.report.daily_stats import DailyStats
    from custom_components.adlar_heatpump.core.report.weekly import build_weekly_report

    ledger = EnergyLedger()
    end = run(ledger, LedgerSample(power_w=1000, running=True, heat_w=4000), T0, 60)
    run(ledger, LedgerSample(power_w=2000, use="hot_water", running=True, heat_w=5000), end, 30)
    water = EnergyLedger()
    water.add_electricity(T0, AMS, 0.5, "hot_water")
    water.add_heat(T0, AMS, 1.5, "hot_water")
    now = T0 + 2 * HOUR_MS
    report = build_weekly_report(
        DailyStats(),
        now_ms=now,
        tz=AMS,
        ledger=ledger,
        ledger_split=True,
        system_ledgers=[ledger, water],
    )
    current = report["current"]
    assert current["cop_source"] == "ledger"
    assert current["scop"] == pytest.approx(6.5 / 2.0)
    assert current["heat_kwh"] == pytest.approx(6.5)
    assert current["space_heating_cop"] == pytest.approx(4.0)
    assert current["hot_water_cop"] == pytest.approx(2.5)
    assert current["system_cop"] == pytest.approx(8.0 / 2.5)
    assert report["days"][-1]["cop"] == pytest.approx(3.25)
    assert report["previous"]["cop_source"] == "daily_stats"
    assert report["previous"]["scop"] is None
    plain = build_weekly_report(DailyStats(), now_ms=now, tz=AMS, ledger=ledger)
    assert plain["current"]["space_heating_cop"] is None
    assert plain["current"]["system_cop"] is None
