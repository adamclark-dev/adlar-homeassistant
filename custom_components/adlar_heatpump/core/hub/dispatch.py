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
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
import math
from typing import Any, Final

MAX_WINDOWS: Final = 48
DISPATCH_SUFFIX: Final = "_intelligent_dispatching"
DISPATCH_PLATFORM: Final = "octopus_energy"
DISPATCH_AUTO: Final = ""  # setting value: find the entity
DISPATCH_NONE: Final = "none"  # setting value: no dispatch entity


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


def parse_planned(value: Any) -> list[tuple[float, float]]:
    """``planned_dispatches`` -> sorted ``(start_ms, end_ms)`` windows (bad items ignored)."""
    if not isinstance(value, (list, tuple)):
        return []
    windows: list[tuple[float, float]] = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        start = parse_time_ms(item.get("start"))
        end = parse_time_ms(item.get("end"))
        if start is None or end is None or end <= start:
            continue
        windows.append((start, end))
        if len(windows) >= MAX_WINDOWS:
            break
    windows.sort()
    return windows


def dispatch_windows(
    *,
    active: bool,
    attributes: Mapping[str, Any],
    now_ms: float,
) -> list[tuple[float, float]]:
    """Cheap windows of a dispatching entity (see the module docstring)."""
    windows: list[tuple[float, float]] = []
    covered = False
    for start, end in parse_planned(attributes.get("planned_dispatches")):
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
