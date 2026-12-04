"""Heating hub house presence (new in 0.7.0, no TypeScript original).

The house is *home* while any presence entity is home: ``person`` / ``device_tracker`` state
``home``, ``binary_sensor`` (occupancy) ``on``. Unknown / unavailable entities count as home
(fail safe: never set rooms back because a tracker dropped out). It becomes *away* once every
entity has been away for ``away_delay_min``. Without presence entities the house is always
home. Time is injected (epoch ms).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

HOME_STATES: Final = {"person": "home", "device_tracker": "home", "binary_sensor": "on"}
AWAY_STATES: Final = {"person": "not_home", "device_tracker": "not_home", "binary_sensor": "off"}


def entity_home(entity_id: str, state: str | None) -> bool:
    """Whether one presence entity counts as home (unknown / missing = home)."""
    domain = entity_id.split(".", 1)[0]
    if state is None or state in ("unknown", "unavailable", ""):
        return True
    if state == HOME_STATES.get(domain):
        return True
    if domain == "binary_sensor":
        return state != "off"
    # person / device_tracker: not_home or another zone name (e.g. "work") = away
    return False


def anyone_home(states: Iterable[tuple[str, str | None]]) -> bool:
    """Any (entity id, state) pair home; an empty set counts as home."""
    pairs = list(states)
    return not pairs or any(entity_home(entity_id, state) for entity_id, state in pairs)


@dataclass(slots=True)
class PresenceState:
    """Debounced house presence.

    ``everyone_left_ms`` is when the last entity went away (None while someone is home);
    ``home`` turns False ``away_delay_min`` after it.
    """

    home: bool = True
    everyone_left_ms: float | None = None

    def evaluate(self, any_home: bool, now_ms: float, away_delay_min: float) -> float | None:
        """Update ``home``; return when to evaluate again (epoch ms) or None."""
        if any_home:
            self.everyone_left_ms = None
            self.home = True
            return None
        if self.everyone_left_ms is None:
            self.everyone_left_ms = now_ms
        due = self.everyone_left_ms + away_delay_min * 60_000
        self.home = now_ms < due
        return due if self.home else None

    @property
    def away_since_ms(self) -> float | None:
        """When everyone left, while the house is away (else None)."""
        return None if self.home else self.everyone_left_ms
