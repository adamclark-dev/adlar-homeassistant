"""Heating hub learned heat-up rate per room (new in 0.8.0, no TypeScript original).

An *episode* starts when a room starts calling for heat (a transition from not calling) with a
known temperature and target. It ends when the room reaches its target, stops calling or has run
for 6 h; a change of the target (mode change, window, boost, override, schedule) discards it, so
only heat-ups towards one unchanged target are learned. An ended episode is a valid sample when
it lasted at least 20 min, the room warmed at least 0.3 °C and the room temperature was never
unknown (and the hub never stopped observing) for more than 15 min.

A sample is the rate (°C/h) and the indoor - outdoor difference at the start (None when the
outdoor temperature was unknown). The model is a least-squares line ``rate = a - b·ΔT`` over the
last 30 samples with ``b >= 0`` (a negative fitted slope, too few samples with a ΔT or too little
ΔT spread fall back to the mean rate), clamped to 0.2–6 °C/h. Fewer than 3 samples give the
default 1.0 °C/h with confidence ``low``; 3–9 ``medium``; 10 or more ``high``. An unknown
current ΔT uses the samples' mean ΔT.

Time is injected as epoch milliseconds.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import math
from typing import Any, Final

from ..util.jscompat import js_round_to

HOUR_MS: Final = 3_600_000
MINUTE_MS: Final = 60_000
EPISODE_MAX_MS: Final = 6 * HOUR_MS
EPISODE_MIN_MS: Final = 20 * MINUTE_MS
EPISODE_MIN_RISE: Final = 0.3
EPISODE_MAX_GAP_MS: Final = 15 * MINUTE_MS
MAX_SAMPLES: Final = 30
DEFAULT_RATE: Final = 1.0
RATE_MIN: Final = 0.2
RATE_MAX: Final = 6.0
MEDIUM_SAMPLES: Final = 3
HIGH_SAMPLES: Final = 10
# minimum ΔT variance (°C²) before a slope is fitted
MIN_DELTA_T_VARIANCE: Final = 0.25


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


@dataclass(slots=True, frozen=True)
class Sample:
    """One learned heat-up: when it ended, its rate and the ΔT at its start."""

    at_ms: float
    rate: float
    delta_t: float | None

    def to_dict(self) -> dict[str, Any]:
        """Return the persisted form."""
        return {"at_ms": self.at_ms, "rate": self.rate, "delta_t": self.delta_t}

    @classmethod
    def from_dict(cls, data: Any) -> Sample | None:
        """Lenient restore (None when unusable)."""
        if not isinstance(data, Mapping):
            return None
        at_ms = _finite(data.get("at_ms"))
        rate = _finite(data.get("rate"))
        if at_ms is None or rate is None or rate <= 0:
            return None
        return cls(at_ms, rate, _finite(data.get("delta_t")))


@dataclass(slots=True)
class Episode:
    """A heat-up in progress (not persisted)."""

    start_ms: float
    start_temp: float
    target: float
    delta_t: float | None
    last_ms: float
    last_temp: float
    gap: bool = False

    def sample(self) -> Sample | None:
        """Return the sample of the ended episode (None when it is not valid)."""
        duration = self.last_ms - self.start_ms
        rise = self.last_temp - self.start_temp
        if self.gap or duration < EPISODE_MIN_MS or rise < EPISODE_MIN_RISE:
            return None
        rate = js_round_to(rise / (duration / HOUR_MS), 3)
        return Sample(self.last_ms, rate, self.delta_t)


@dataclass(slots=True, frozen=True)
class RateEstimate:
    """Predicted heat-up rate of a room."""

    rate_c_per_h: float
    samples: int
    confidence: str

    def to_dict(self) -> dict[str, Any]:
        """``{rate_c_per_h, samples, confidence}`` (status / websocket)."""
        return {
            "rate_c_per_h": self.rate_c_per_h,
            "samples": self.samples,
            "confidence": self.confidence,
        }


def confidence(samples: int) -> str:
    """``low`` (< 3 samples), ``medium`` (3–9) or ``high`` (10 or more)."""
    if samples >= HIGH_SAMPLES:
        return "high"
    if samples >= MEDIUM_SAMPLES:
        return "medium"
    return "low"


def fit(samples: Sequence[Sample]) -> tuple[float, float, float | None]:
    """Least-squares ``rate = a - b·ΔT`` with ``b >= 0``; returns (a, b, mean ΔT).

    Without enough samples with a ΔT (3), too little ΔT spread or a fitted slope that would
    make the rate rise with ΔT, ``b`` is 0 and ``a`` the mean rate of all samples.
    """
    points = [(s.delta_t, s.rate) for s in samples if s.delta_t is not None]
    mean_rate = sum(s.rate for s in samples) / len(samples) if samples else DEFAULT_RATE
    if not points:
        return mean_rate, 0.0, None
    n = len(points)
    mean_dt = sum(dt for dt, _ in points) / n
    mean_pr = sum(rate for _, rate in points) / n
    var = sum((dt - mean_dt) ** 2 for dt, _ in points) / n
    if n < MEDIUM_SAMPLES or var < MIN_DELTA_T_VARIANCE:
        return mean_rate, 0.0, mean_dt
    cov = sum((dt - mean_dt) * (rate - mean_pr) for dt, rate in points) / n
    b = -cov / var
    if b <= 0:
        return mean_rate, 0.0, mean_dt
    return mean_pr + b * mean_dt, b, mean_dt


@dataclass(slots=True)
class RoomLearning:
    """Learned samples of one room and the episode in progress."""

    samples: list[Sample] = field(default_factory=list)
    episode: Episode | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the persisted form (the episode in progress is not kept)."""
        return {"samples": [sample.to_dict() for sample in self.samples]}

    @classmethod
    def from_dict(cls, data: Any) -> RoomLearning:
        """Lenient restore."""
        learning = cls()
        if isinstance(data, Mapping) and isinstance(raw := data.get("samples"), list):
            learning.samples = [s for item in raw if (s := Sample.from_dict(item)) is not None]
            del learning.samples[:-MAX_SAMPLES]
        return learning

    def reset(self) -> None:
        """Forget every sample and the episode in progress."""
        self.samples.clear()
        self.episode = None

    def observe(
        self,
        now_ms: float,
        *,
        temperature: float | None,
        target: float | None,
        calling: bool,
        was_calling: bool,
        outdoor: float | None,
    ) -> Sample | None:
        """Track the episode; return the sample when a valid episode ended.

        ``target`` is the room's target without price adjustments, ``calling`` / ``was_calling``
        the calling state after / before this evaluation.
        """
        episode = self.episode
        if episode is not None:
            if target is None or target != episode.target:
                self.episode = None  # target changed: not a clean heat-up
                return None
            if now_ms - episode.last_ms > EPISODE_MAX_GAP_MS:
                episode.gap = True
            if temperature is not None:
                episode.last_ms = now_ms
                episode.last_temp = temperature
            if (
                (temperature is not None and temperature >= target)
                or not calling
                or now_ms - episode.start_ms >= EPISODE_MAX_MS
            ):
                self.episode = None
                sample = episode.sample()
                if sample is not None:
                    self.samples.append(sample)
                    del self.samples[:-MAX_SAMPLES]
                return sample
            return None
        if calling and not was_calling and temperature is not None and target is not None:
            self.episode = Episode(
                start_ms=now_ms,
                start_temp=temperature,
                target=target,
                delta_t=js_round_to(temperature - outdoor, 2) if outdoor is not None else None,
                last_ms=now_ms,
                last_temp=temperature,
            )
        return None

    def estimate(self, delta_t: float | None) -> RateEstimate:
        """Predicted rate for an indoor - outdoor difference (None = the samples' mean ΔT)."""
        count = len(self.samples)
        if count < MEDIUM_SAMPLES:
            return RateEstimate(DEFAULT_RATE, count, confidence(count))
        a, b, mean_dt = fit(self.samples)
        dt = delta_t if delta_t is not None else mean_dt
        rate = a - b * dt if dt is not None else a
        rate = min(RATE_MAX, max(RATE_MIN, rate))
        return RateEstimate(js_round_to(rate, 2), count, confidence(count))
