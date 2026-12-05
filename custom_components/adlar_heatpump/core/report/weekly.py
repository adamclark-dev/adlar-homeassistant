"""Weekly heating report (new in 0.10.0, no TypeScript original).

:func:`build_weekly_report` compares the last 7 local days (``weeks_back = 0``: the 7 days
ending today, today still running; ``weeks_back = n``: shifted back ``n`` weeks) with the 7 days
before, from the :class:`~.daily_stats.DailyStats` of the heat pump and of the water heaters:

* SCOP of the week (energy-weighted: Σheat / Σelectricity with a known COP), electricity, heat,
  cost, cost per kWh of heat, share of the electricity used in cheap hours (of the electricity
  with a price level), mean flow / return temperature while running and mean outdoor
  temperature, compressor starts per day and median run, defrost minutes, mean integral;
* comfort per room (mean temperature, % of the heated time more than 0.5 °C below / more than
  1 °C above target), heating-curve changes of the self-tuning curve in the week, water heaters
  (electricity, heat of accepted hot water cycles, hot water COP, heater electricity);
* **one** recommendation (:func:`recommend`), the first rule that matches, comfort first.

0.11.0: with an energy ledger (:mod:`..energy.ledger`) the week's ``scop`` and ``heat_kwh`` (and
the per-day ``cop``) are Σheat ÷ Σelectricity of the ledger, standby and defrost included
(``cop_source`` ``ledger``), as soon as the week has at least 0.5 kWh of ledger electricity;
older weeks keep the daily statistics' figure (electricity × instantaneous COP while running,
``cop_source`` ``daily_stats``). Added: ``space_heating_cop`` / ``hot_water_cop`` (only with
the split), ``standby_kwh``, ``defrost_heat_kwh`` and the house-level ``system_cop`` (every
ledger passed in ``system_ledgers``); water heaters get ``ledger_cop`` from their own ledger.
The electricity and cost stay those of the daily statistics (the energy meter).

Also here: validation of the delivery settings (``report_notify`` / ``report_day`` /
``report_time``, used by the hub settings), the delivery schedule (:func:`report_due`) and
the short text summary (:func:`summary_text`). Time is injected (epoch ms + ``tzinfo``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
import re
from statistics import median
from typing import Any, Final

from ..energy.ledger import EnergyLedger, LedgerTotals
from ..hub.errors import HubValidationError
from ..util.jscompat import js_round_to
from .daily_stats import HOUSE, DailyStats, Day, day_start_ms, local_date

WEEK_DAYS: Final = 7
MAX_WEEKS_BACK: Final = 7
REPORT_DAYS: Final = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
REPORT_SETTINGS: Final = ("report_notify", "report_day", "report_time")
REPORT_DEFAULTS: Final[dict[str, str]] = {
    "report_notify": "",
    "report_day": "sun",
    "report_time": "18:00",
}
DUE_WINDOW_MS: Final = 12 * 3_600_000  # a missed delivery (HA was down) is sent this late
# never two reports within this time (also when the day / time setting is changed in a week)
MIN_REPORT_INTERVAL_MS: Final = 6 * 86_400_000
PANEL_REPORT_PATH: Final = "/adlar-heating/report"

# recommendation thresholds
ROOM_COLD_PCT: Final = 10.0
STARTS_PER_DAY_MAX: Final = 30.0
CHEAP_SHARE_MIN_PCT: Final = 30.0
INTEGRAL_HIGH_C: Final = 1.0
HEATER_SHARE_MAX_PCT: Final = 10.0
MIN_ROOM_MINUTES: Final = 60.0  # a room needs an hour of heated data to be judged
MIN_LEDGER_WEEK_KWH: Final = 0.5  # ledger electricity a week needs to replace the old SCOP

_NOTIFY = re.compile(r"^notify\.[a-z0-9_]+$")
_TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


# ---------------------------------------------------------------------------- settings
def parse_report_setting(key: str, value: Any) -> str:
    """Validate one delivery setting; raises :class:`HubValidationError`."""
    if not isinstance(value, str):
        raise HubValidationError(key, "must be text")
    text: str = value.strip()
    if key == "report_notify":
        if text not in ("", "persistent") and not _NOTIFY.match(text):
            raise HubValidationError(key, "must be empty, 'persistent' or a notify.<name> action")
        return text
    if key == "report_day":
        if text not in REPORT_DAYS:
            raise HubValidationError(key, f"must be one of {', '.join(REPORT_DAYS)}")
        return text
    if key == "report_time":
        if not _TIME.match(text):
            raise HubValidationError(key, "must be a time HH:MM")
        return text
    raise HubValidationError(key, "unknown setting")


def report_due(
    now_ms: float, tz: tzinfo, day: str, time: str, last_sent_ms: float | None
) -> float | None:
    """Epoch ms of the scheduled delivery that is due now, or None.

    The latest scheduled local ``day`` + ``time`` at or before now is due when it was not sent
    yet and lies at most :data:`DUE_WINDOW_MS` back. Within :data:`MIN_REPORT_INTERVAL_MS` of the
    last delivery nothing is due (a changed day / time does not send a second report that week).
    """
    if day not in REPORT_DAYS or not (match := _TIME.match(time)):
        return None
    now = datetime.fromtimestamp(now_ms / 1000, tz=tz)
    target = REPORT_DAYS.index(day)
    occurrence_date = now.date() - timedelta(days=(now.weekday() - target) % 7)
    hour, minute = int(match.group(1)), int(match.group(2))

    def at(d: date) -> float:
        return datetime(d.year, d.month, d.day, hour, minute, tzinfo=tz).timestamp() * 1000

    occurrence = at(occurrence_date)
    if occurrence > now_ms:
        occurrence = at(occurrence_date - timedelta(days=7))
    if last_sent_ms is not None and (
        last_sent_ms >= occurrence or now_ms - last_sent_ms < MIN_REPORT_INTERVAL_MS
    ):
        return None
    if now_ms - occurrence > DUE_WINDOW_MS:
        return None
    return occurrence


# ---------------------------------------------------------------------------- report
@dataclass(frozen=True, slots=True)
class ReportContext:
    """Settings the recommendation rules look at."""

    price_aware: bool = False
    autotune_enabled: bool = False
    positional: bool = False
    cycle_guard: bool | None = None  # None: not available
    min_run_min: float | None = None


@dataclass(frozen=True, slots=True)
class WaterHeaterInput:
    """Daily statistics of one water heater entry."""

    title: str
    stats: DailyStats
    ledger: EnergyLedger | None = None


@dataclass(slots=True)
class _Totals:
    days: int = 0
    electricity: float = 0.0
    heat: float = 0.0
    cop_kwh: float = 0.0
    cost: float = 0.0
    priced_kwh: float = 0.0
    cheap_kwh: float = 0.0
    outdoor_sum: float = 0.0
    outdoor_min: float = 0.0
    running_min: float = 0.0
    flow_sum: float = 0.0
    return_sum: float = 0.0
    integral_sum: float = 0.0
    integral_min: float = 0.0
    starts: int = 0
    runs: list[float] = field(default_factory=list)
    defrost: float = 0.0


def _r(value: float | None, digits: int = 2) -> float | None:
    return js_round_to(value, digits) if value is not None else None


def week_bounds(now_ms: float, tz: tzinfo, weeks_back: int) -> tuple[date, date]:
    """(first, last) local date of the week ``weeks_back`` weeks before the current one."""
    last = local_date(now_ms, tz) - timedelta(days=WEEK_DAYS * weeks_back)
    return last - timedelta(days=WEEK_DAYS - 1), last


def week_metrics(
    days: Sequence[Day],
    ledger: LedgerTotals | None = None,
    *,
    split: bool = False,
    system: LedgerTotals | None = None,
) -> dict[str, Any]:
    """Totals and means of a week (see the module docstring)."""
    t = _Totals()
    for d in days:
        if d.minutes > 0 or d.electricity_kwh > 0:
            t.days += 1
        t.electricity += d.electricity_kwh
        t.heat += d.heat_kwh
        t.cop_kwh += d.cop_kwh
        t.cost += d.cost
        t.priced_kwh += sum(v for k, v in d.price_kwh.items() if k != "unknown")
        t.cheap_kwh += d.price_kwh.get("cheap", 0.0)
        t.outdoor_sum += d.outdoor_sum
        t.outdoor_min += d.outdoor_minutes
        t.running_min += d.running_minutes
        t.flow_sum += d.flow_sum
        t.return_sum += d.return_sum
        t.integral_sum += d.integral_sum
        t.integral_min += d.integral_minutes
        t.starts += d.starts
        t.runs.extend(d.runs)
        t.defrost += d.defrost_minutes
    scop = t.heat / t.cop_kwh if t.cop_kwh >= 0.5 else None
    use_ledger = ledger is not None and ledger.electricity >= MIN_LEDGER_WEEK_KWH
    if ledger is not None and use_ledger:
        scop = ledger.cop
        t.heat = ledger.heat
    return {
        "days": t.days,
        "electricity_kwh": _r(t.electricity, 2),
        "heat_kwh": _r(t.heat, 2),
        "scop": _r(scop),
        "cop_source": "ledger" if use_ledger else "daily_stats",
        "space_heating_cop": _r(ledger.space_heating_cop)
        if ledger and use_ledger and split
        else None,
        "hot_water_cop": _r(ledger.hot_water_cop) if ledger and use_ledger and split else None,
        "standby_kwh": _r(ledger.elec_idle, 2) if ledger and use_ledger else None,
        "defrost_heat_kwh": _r(ledger.defrost_heat, 2) if ledger and use_ledger else None,
        "system_cop": _r(system.cop) if system is not None else None,
        "cost": _r(t.cost, 2) if t.priced_kwh > 0 else None,
        "cost_per_kwh_heat": _r(t.cost / t.heat, 3) if t.heat >= 1 and t.priced_kwh > 0 else None,
        "cheap_share_pct": _r(100 * t.cheap_kwh / t.priced_kwh, 1) if t.priced_kwh >= 0.5 else None,
        "outdoor": _r(t.outdoor_sum / t.outdoor_min, 1) if t.outdoor_min else None,
        "flow": _r(t.flow_sum / t.running_min, 1) if t.running_min else None,
        "return": _r(t.return_sum / t.running_min, 1) if t.running_min else None,
        "starts_per_day": _r(t.starts / t.days, 1) if t.days else None,
        "median_run_min": _r(float(median(t.runs)), 1) if t.runs else None,
        "defrost_min": _r(t.defrost, 1),
        "mean_integral": _r(t.integral_sum / t.integral_min) if t.integral_min else None,
    }


def room_table(days: Sequence[Day]) -> list[dict[str, Any]]:
    """Comfort per room over the days (the house indoor only when there are no rooms)."""
    totals: dict[str, dict[str, Any]] = {}
    for d in days:
        for key, room in d.rooms.items():
            entry = totals.setdefault(
                key, {"name": room.name, "minutes": 0.0, "temp": 0.0, "cold": 0.0, "warm": 0.0}
            )
            entry["name"] = room.name or entry["name"]
            entry["minutes"] += room.minutes
            entry["temp"] += room.temp_sum
            entry["cold"] += room.cold_minutes
            entry["warm"] += room.warm_minutes
    if any(key != HOUSE for key in totals):
        totals.pop(HOUSE, None)
    rows = []
    for key, e in totals.items():
        minutes = e["minutes"]
        rows.append(
            {
                "id": key,
                "name": e["name"] or key,
                "hours": _r(minutes / 60, 1),
                "mean_temp": _r(e["temp"] / minutes, 1) if minutes else None,
                "cold_pct": _r(100 * e["cold"] / minutes, 1) if minutes else None,
                "warm_pct": _r(100 * e["warm"] / minutes, 1) if minutes else None,
                "cold_hours": _r(e["cold"] / 60, 1),
            }
        )
    return sorted(rows, key=lambda row: str(row["name"]).lower())


def water_heater_metrics(days: Sequence[Day], ledger: LedgerTotals | None = None) -> dict[str, Any]:
    """Electricity, hot water heat / COP and heater electricity of a water heater week."""
    electricity = sum(d.electricity_kwh for d in days)
    heater = sum(d.heater_kwh for d in days)
    heat = sum(d.hw_heat_kwh for d in days)
    cycle_kwh = sum(d.hw_electricity_kwh for d in days)
    return {
        "electricity_kwh": _r(electricity, 2),
        "heat_kwh": _r(heat, 2),
        "hot_water_cop": _r(heat / cycle_kwh) if cycle_kwh >= 0.1 else None,
        "cycles": sum(d.hw_cycles for d in days),
        "heater_kwh": _r(heater, 2),
        "heater_share_pct": _r(100 * heater / electricity, 1) if electricity >= 0.5 else None,
        "cost": _r(sum(d.cost for d in days), 2),
        "ledger_cop": _r(ledger.cop) if ledger is not None else None,
    }


def recommend(
    metrics: Mapping[str, Any],
    rooms: Sequence[Mapping[str, Any]],
    water_heaters: Sequence[Mapping[str, Any]],
    context: ReportContext,
) -> dict[str, Any]:
    """Return the single most important recommendation (comfort first)."""
    cold = [
        r
        for r in rooms
        if r["cold_pct"] is not None
        and (r["hours"] or 0) * 60 >= MIN_ROOM_MINUTES
        and r["cold_pct"] > ROOM_COLD_PCT
    ]
    if cold:
        worst = max(cold, key=lambda r: r["cold_pct"])
        return {
            "key": "room_cold",
            "room": worst["name"],
            "value": worst["cold_pct"],
            "text": (
                f"{worst['name']} was more than 0.5 °C below its target "
                f"{worst['cold_pct']:g} % of the heated time: check its radiator, the TRV and "
                "the lockshield valve (is it open far enough?)."
            ),
        }
    starts = metrics.get("starts_per_day")
    if starts is not None and starts > STARTS_PER_DAY_MAX:
        if context.cycle_guard is False:
            advice = "switch on the cycle guard in the hub settings"
        else:
            run = f" (now {context.min_run_min:g} min)" if context.min_run_min is not None else ""
            advice = f"raise the minimum run time{run}"
        return {
            "key": "short_cycling",
            "value": starts,
            "text": (
                f"The compressor started {starts:g} times per day: {advice} to get fewer, "
                "longer runs."
            ),
        }
    cheap = metrics.get("cheap_share_pct")
    if cheap is not None and cheap < CHEAP_SHARE_MIN_PCT and not context.price_aware:
        return {
            "key": "price_aware",
            "value": cheap,
            "text": (
                f"Only {cheap:g} % of the electricity was used in cheap hours: switch on "
                "price-aware heating in the hub settings."
            ),
        }
    integral = metrics.get("mean_integral")
    if (
        integral is not None
        and context.positional
        and not context.autotune_enabled
        and abs(integral) >= INTEGRAL_HIGH_C
    ):
        direction = "higher" if integral > 0 else "lower"
        return {
            "key": "curve_autotune",
            "value": integral,
            "text": (
                f"Adaptive control corrected the heating curve by {integral:+g} °C on average: "
                f"the curve should be {direction}. Switch on the self-tuning heating curve in "
                "the adaptive control options."
            ),
        }
    for heater in water_heaters:
        share = heater["current"].get("heater_share_pct")
        if share is not None and share > HEATER_SHARE_MAX_PCT:
            return {
                "key": "water_heater_heater",
                "value": share,
                "text": (
                    f"{heater['title']}: the electric heater used {share:g} % of the electricity. "
                    "Check the hot water setpoint and the heater (backup / legionella) settings."
                ),
            }
    return {"key": "all_good", "text": "All good: nothing to improve this week."}


def _curve_changes(
    log: Sequence[Mapping[str, Any]], first: date, last: date, tz: tzinfo
) -> list[dict[str, Any]]:
    result = []
    for entry in log:
        at = entry.get("at")
        if not isinstance(at, str):
            continue
        try:
            when = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(tz).date()
        except ValueError:
            continue
        if first <= when <= last:
            result.append(dict(entry))
    return result


def build_weekly_report(
    stats: DailyStats,
    *,
    now_ms: float,
    tz: tzinfo,
    weeks_back: int = 0,
    context: ReportContext | None = None,
    curve_log: Sequence[Mapping[str, Any]] = (),
    water_heaters: Sequence[WaterHeaterInput] = (),
    ledger: EnergyLedger | None = None,
    ledger_split: bool = False,
    system_ledgers: Sequence[EnergyLedger] = (),
) -> dict[str, Any]:
    """Build the report JSON (see the module docstring)."""
    context = context or ReportContext()
    weeks_back = max(0, min(MAX_WEEKS_BACK, int(weeks_back)))
    first, last = week_bounds(now_ms, tz, weeks_back)
    prev_first, prev_last = week_bounds(now_ms, tz, weeks_back + 1)
    days = stats.days_between(first, last)
    prev_days = stats.days_between(prev_first, prev_last)

    def span(a: date, b: date) -> tuple[float, float]:
        return day_start_ms(a, tz), day_start_ms(b + timedelta(days=1), tz)

    def ledger_totals(source: EnergyLedger | None, a: date, b: date) -> LedgerTotals | None:
        return source.totals_between(*span(a, b)) if source is not None else None

    def system_totals(a: date, b: date) -> LedgerTotals | None:
        if not system_ledgers:
            return None
        totals = LedgerTotals()
        for source in system_ledgers:
            totals = totals + source.totals_between(*span(a, b))
        return totals

    current = week_metrics(
        days,
        ledger_totals(ledger, first, last),
        split=ledger_split,
        system=system_totals(first, last),
    )
    previous = week_metrics(
        prev_days,
        ledger_totals(ledger, prev_first, prev_last),
        split=ledger_split,
        system=system_totals(prev_first, prev_last),
    )
    rooms = room_table(days)
    prev_rooms = {row["id"]: row for row in room_table(prev_days)}
    for row in rooms:
        before = prev_rooms.get(row["id"])
        row["previous_cold_pct"] = before["cold_pct"] if before else None
        row["previous_mean_temp"] = before["mean_temp"] if before else None
    by_date = {d.date: d for d in days}
    daily = []
    for offset in range(WEEK_DAYS):
        day_date = first + timedelta(days=offset)
        key = day_date.isoformat()
        day = by_date.get(key)
        row = day.summary() if day is not None else {"date": key}
        day_ledger = ledger_totals(ledger, day_date, day_date)
        if day_ledger is not None and (cop := day_ledger.cop) is not None:
            row["cop"] = _r(cop)
            row["heat_kwh"] = _r(day_ledger.heat, 3)
        daily.append(row)
    heaters = [
        {
            "title": heater.title,
            "current": water_heater_metrics(
                heater.stats.days_between(first, last),
                ledger_totals(heater.ledger, first, last),
            ),
            "previous": water_heater_metrics(
                heater.stats.days_between(prev_first, prev_last),
                ledger_totals(heater.ledger, prev_first, prev_last),
            ),
            "days": [
                d.summary()
                if (d := heater.stats.get(first + timedelta(days=i)))
                else {"date": (first + timedelta(days=i)).isoformat()}
                for i in range(WEEK_DAYS)
            ],
        }
        for heater in water_heaters
    ]
    return {
        "weeks_back": weeks_back,
        "period": {
            "start": first.isoformat(),
            "end": last.isoformat(),
            "previous_start": prev_first.isoformat(),
            "previous_end": prev_last.isoformat(),
            "partial": weeks_back == 0,
        },
        "has_data": current["days"] > 0,
        "current": current,
        "previous": previous,
        "days": daily,
        "rooms": rooms,
        "curve_changes": _curve_changes(curve_log, first, last, tz),
        "water_heaters": heaters,
        "recommendation": recommend(current, rooms, heaters, context),
        "context": {
            "price_aware": context.price_aware,
            "autotune_enabled": context.autotune_enabled,
            "positional": context.positional,
            "cycle_guard": context.cycle_guard,
        },
    }


def _fmt(value: Any, unit: str = "", digits: int = 1) -> str:
    if value is None:
        return "–"
    return f"{js_round_to(value, digits):g}{unit}"


def summary_text(report: Mapping[str, Any], title: str) -> str:
    """Short plain-text summary for a notification (English, like the panel)."""
    cur, prev = report["current"], report["previous"]
    period = report["period"]
    lines = [f"{title}: week {period['start']} – {period['end']}"]
    if not report["has_data"]:
        lines.append("No data recorded for this week yet.")
    else:
        lines.append(
            f"COP {_fmt(cur['scop'], digits=2)} (previous week {_fmt(prev['scop'], digits=2)}), "
            f"electricity {_fmt(cur['electricity_kwh'], ' kWh')}, heat {_fmt(cur['heat_kwh'], ' kWh')}"
        )
        if cur.get("system_cop") is not None:
            lines.append(
                f"System COP (all heat pumps) {_fmt(cur['system_cop'], digits=2)} "
                f"(previous week {_fmt(prev.get('system_cop'), digits=2)})"
            )
        if cur["cost"] is not None:
            lines.append(
                f"Cost {_fmt(cur['cost'], digits=2)} (previous week {_fmt(prev['cost'], digits=2)}), "
                f"{_fmt(cur['cheap_share_pct'], ' %')} in cheap hours"
            )
        lines.append(
            f"Compressor starts per day {_fmt(cur['starts_per_day'])}, "
            f"mean flow {_fmt(cur['flow'], ' °C')} at {_fmt(cur['outdoor'], ' °C')} outdoor"
        )
    lines.append(f"Recommendation: {report['recommendation']['text']}")
    return "\n".join(lines)
