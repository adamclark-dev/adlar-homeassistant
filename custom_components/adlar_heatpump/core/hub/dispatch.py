"""Octopus Intelligent dispatch windows for the heating hub (new in 0.12.0, no TypeScript original).

The Octopus Energy integration (``octopus_energy``) has a
``binary_sensor.*_intelligent_dispatching`` entity per Intelligent tariff: ``on`` while the car charger is given cheap-rate electricity
outside the normal off-peak window (the whole house is billed at the cheap rate then). Its
``planned_dispatches`` attribute lists the upcoming windows (``{start, end, ...}``; the
integration's version decides the extra keys) and ``current_start`` / ``current_end`` describe
the running one. All of it is parsed defensively: bad items are ignored, at most
``MAX_WINDOWS`` windows are kept.

:func:`dispatch_windows` returns the windows the hub lays over the tariff as cheap: future
planned windows always (pre-heat planning); a window containing now only while the entity is
``on`` (the entity state is the truth for now; a stale planned window is ignored), else the
running window from ``current_start`` / ``current_end``. Time is injected as epoch ms.

0.13.0, only when it really is cheap (:func:`evaluate_dispatch`). Octopus bills a dispatch at the
off-peak rate only when the car actually smart-charges; the dispatching entity can be ``on``
while the rate is not applied, and bump / boost charges are billed at the peak rate. A dispatch
covering now therefore counts as cheap only when

* its source (the ``planned_dispatches`` item whose window contains now; the running window from
  ``current_start`` / ``current_end`` has no source) is not a bump / boost charge: any source
  containing ``boost`` or ``bump``, case-insensitive (``bump-charge`` included); a missing or
  unknown source is accepted; and
* the charging entity, when there is one, is ``on`` (unavailable / unknown = not charging).

Future planned windows (pre-heat planning) only come from items that are not bump / boost
charges. The charging entity (setting ``dispatch_charging_entity``: ``""`` = automatic,
``"none"`` = not required, or a ``binary_sensor`` entity id) is found automatically when exactly
one ``binary_sensor`` with device class ``battery_charging`` exists, preferring the
``tesla_wall_connector`` platform; phones (``mobile_app``) are never picked automatically (a
phone charging says nothing about the car). None found = not required.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
import math
from typing import Any, Final

MAX_WINDOWS: Final = 48
DISPATCH_SUFFIX: Final = "_intelligent_dispatching"
DISPATCH_PLATFORM: Final = "octopus_energy"
DISPATCH_AUTO: Final = ""  # setting value: find the entity
DISPATCH_NONE: Final = "none"  # setting value: no dispatch entity
CHARGING_AUTO: Final = ""  # setting value: find the charging entity
CHARGING_NONE: Final = "none"  # setting value: charging is not required
CHARGING_DEVICE_CLASS: Final = "battery_charging"
CHARGING_PREFERRED_PLATFORM: Final = "tesla_wall_connector"
CHARGING_EXCLUDED_PLATFORMS: Final = frozenset({"mobile_app"})
IGNORED_BOOST: Final = "boost"
IGNORED_NOT_CHARGING: Final = "not_charging"
_PEAK_SOURCES: Final = ("boost", "bump")


def parse_time_ms(value: Any) -> float | None:
    """Aware datetime or ISO 8601 text (naive = UTC) -> epoch ms; None when unusable."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    ms = value.timestamp() * 1000
    return ms if math.isfinite(ms) else None


def is_peak_source(source: Any) -> bool:
    """Whether a dispatch source is a bump / boost charge (billed at the peak rate)."""
    if not isinstance(source, str):
        return False
    text = source.lower()
    return any(word in text for word in _PEAK_SOURCES)


def parse_planned_items(value: Any) -> list[tuple[float, float, str | None]]:
    """``planned_dispatches`` -> sorted ``(start_ms, end_ms, source)`` (bad items ignored)."""
    if not isinstance(value, (list, tuple)):
        return []
    items: list[tuple[float, float, str | None]] = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        start = parse_time_ms(item.get("start"))
        end = parse_time_ms(item.get("end"))
        if start is None or end is None or end <= start:
            continue
        source = item.get("source")
        items.append((start, end, source if isinstance(source, str) else None))
        if len(items) >= MAX_WINDOWS:
            break
    items.sort(key=lambda item: (item[0], item[1]))
    return items


def parse_planned(value: Any) -> list[tuple[float, float]]:
    """``planned_dispatches`` -> sorted ``(start_ms, end_ms)`` windows (bad items ignored)."""
    return [(start, end) for start, end, _source in parse_planned_items(value)]


def dispatch_windows(
    *,
    active: bool,
    attributes: Mapping[str, Any],
    now_ms: float,
) -> list[tuple[float, float]]:
    """Cheap windows of a dispatching entity (see the module docstring)."""
    return _windows(active, parse_planned(attributes.get("planned_dispatches")), attributes, now_ms)


def _windows(
    active: bool,
    planned: Iterable[tuple[float, float]],
    attributes: Mapping[str, Any],
    now_ms: float,
) -> list[tuple[float, float]]:
    windows: list[tuple[float, float]] = []
    covered = False
    for start, end in planned:
        if end <= now_ms:
            continue
        if start <= now_ms:
            if not active:
                continue
            covered = True
        windows.append((start, end))
    if active and not covered:
        current_end = parse_time_ms(attributes.get("current_end"))
        if current_end is not None and current_end > now_ms:
            current_start = parse_time_ms(attributes.get("current_start"))
            start = min(current_start, now_ms) if current_start is not None else now_ms
            windows.append((start, current_end))
    windows.sort()
    return windows


@dataclass(slots=True, frozen=True)
class DispatchResult:
    """Cheap dispatch windows, whether a dispatch makes now cheap and why one was ignored."""

    active: bool = False
    windows: list[tuple[float, float]] = field(default_factory=list)
    ignored_reason: str | None = None  # IGNORED_BOOST / IGNORED_NOT_CHARGING


def evaluate_dispatch(
    *,
    state_on: bool,
    attributes: Mapping[str, Any],
    now_ms: float,
    charging: bool | None = None,
) -> DispatchResult:
    """Dispatch windows that really are cheap (see the module docstring).

    ``charging``: state of the charging entity (None = no charging entity, not required).
    """
    items = parse_planned_items(attributes.get("planned_dispatches"))
    covering = next((item for item in items if item[0] <= now_ms < item[1]), None)
    ignored: str | None = None
    active = state_on
    if active and covering is not None and is_peak_source(covering[2]):
        active, ignored = False, IGNORED_BOOST
    elif active and charging is False:
        active, ignored = False, IGNORED_NOT_CHARGING
    planned = [(start, end) for start, end, source in items if not is_peak_source(source)]
    windows = _windows(active, planned, attributes, now_ms)
    return DispatchResult(active=active, windows=windows, ignored_reason=ignored)


def pick_charging_entity(setting: str, candidates: Iterable[tuple[str, str | None]]) -> str | None:
    """Return the charging entity the ``dispatch_charging_entity`` setting names.

    ``candidates`` are ``(entity_id, platform)`` of the ``battery_charging`` binary sensors.
    Automatic: the single ``tesla_wall_connector`` one, else the single one (``mobile_app``
    excluded); None = charging is not required.
    """
    if setting == CHARGING_NONE:
        return None
    if setting != CHARGING_AUTO:
        return setting
    found = sorted(
        {
            (entity_id, platform)
            for entity_id, platform in candidates
            if entity_id.startswith("binary_sensor.")
            and platform not in CHARGING_EXCLUDED_PLATFORMS
        }
    )
    preferred = [
        entity_id for entity_id, platform in found if platform == CHARGING_PREFERRED_PLATFORM
    ]
    if len(preferred) == 1:
        return preferred[0]
    if not preferred and len(found) == 1:
        return found[0][0]
    return None


def is_dispatch_entity(entity_id: str, platform: str | None) -> bool:
    """Return whether the entity is an Octopus Energy intelligent dispatching binary sensor."""
    return (
        platform == DISPATCH_PLATFORM
        and entity_id.startswith("binary_sensor.")
        and entity_id.endswith(DISPATCH_SUFFIX)
    )


def pick_dispatch_entity(setting: str, candidates: Iterable[str]) -> str | None:
    """Return the entity the ``dispatch_entity`` setting names (auto: the single candidate)."""
    if setting == DISPATCH_NONE:
        return None
    if setting != DISPATCH_AUTO:
        return setting
    found = sorted(set(candidates))
    return found[0] if len(found) == 1 else None
