"""Port of lib/shared/adaptive/defrost-learner.ts (learned defrost COP penalty per 2 degC bucket)."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any, TypedDict

from ..util.jscompat import js_max, js_min, js_round

_LOGGER = logging.getLogger(__name__)

# DeviceConstants.FORECAST_DEFROST (lib/tuya/constants.ts)
TEMP_LOW = -7.0
TEMP_HIGH = 7.0
HUMIDITY_THRESHOLD = 80
FALLBACK_MAX_PENALTY = 0.15
BUCKET_SIZE = 2
MIN_EVENTS_PER_BUCKET = 3
MAX_HISTORY_SIZE = 500


class DefrostEvent(TypedDict):
    """One completed defrost cycle."""

    timestamp: float
    outdoorTemp: float
    humidity: float | None
    durationSec: float


class DefrostBucket(TypedDict):
    """Learned defrost statistics for one temperature/humidity bucket."""

    tempBucket: float
    eventCount: int
    avgDurationSec: float
    avgIntervalMin: float
    defrostMinPerHour: float
    copPenaltyFactor: float


def _bucket(temp: float) -> float:
    return js_round(temp / BUCKET_SIZE) * BUCKET_SIZE


class DefrostLearner:
    """Learns defrost frequency/duration per outdoor bucket and predicts a COP penalty factor."""

    def __init__(self) -> None:
        """Create an empty learner."""
        self._history: list[DefrostEvent] = []
        self._bucket_map: dict[float, DefrostBucket] = {}

    def get_defrost_penalty(self, outdoor_temp: float, humidity: float | None = None) -> float:
        """Multiplicative COP factor 0.8-1.0 (1.0 = no penalty)."""
        query_bucket = _bucket(outdoor_temp)
        if outdoor_temp < TEMP_LOW or outdoor_temp > TEMP_HIGH:
            return 1.0
        learned = self._lookup_learned_penalty(query_bucket, outdoor_temp)
        if learned is not None:
            return learned
        return self._static_humidity_model(outdoor_temp, humidity)

    def _lookup_learned_penalty(self, query_bucket: float, outdoor_temp: float) -> float | None:
        qualified = sorted(
            (
                (k, b)
                for k, b in self._bucket_map.items()
                if b["eventCount"] >= MIN_EVENTS_PER_BUCKET
            ),
            key=lambda item: item[0],
        )
        if not qualified:
            return None
        for temp, bucket in qualified:
            if temp == query_bucket:
                return bucket["copPenaltyFactor"]
        if len(qualified) < 2:
            return qualified[0][1]["copPenaltyFactor"]

        lower: tuple[float, DefrostBucket] | None = None
        upper: tuple[float, DefrostBucket] | None = None
        for entry in qualified:
            if entry[0] <= query_bucket:
                lower = entry
            if entry[0] >= query_bucket and upper is None:
                upper = entry
        if lower is not None and upper is not None and lower[0] != upper[0]:
            fraction = (outdoor_temp - lower[0]) / (upper[0] - lower[0])
            lo = lower[1]["copPenaltyFactor"]
            return lo + fraction * (upper[1]["copPenaltyFactor"] - lo)

        if outdoor_temp < qualified[0][0]:
            (t1, b1), (t2, b2) = qualified[0], qualified[1]
            slope = (b2["copPenaltyFactor"] - b1["copPenaltyFactor"]) / (t2 - t1)
            return js_max(0.80, js_min(1.0, b1["copPenaltyFactor"] + slope * (outdoor_temp - t1)))
        (ta, ba), (tb, bb) = qualified[-2], qualified[-1]
        slope = (bb["copPenaltyFactor"] - ba["copPenaltyFactor"]) / (tb - ta)
        return js_max(0.80, js_min(1.0, bb["copPenaltyFactor"] + slope * (outdoor_temp - tb)))

    @staticmethod
    def _static_humidity_model(temperature: float, humidity: float | None) -> float:
        temp_factor = js_max(0, 1.0 - abs(temperature) / TEMP_HIGH)
        if humidity is None:
            return 1.0 - (FALLBACK_MAX_PENALTY * 0.5 * temp_factor)
        if humidity <= HUMIDITY_THRESHOLD:
            return 1.0
        humidity_factor = (humidity - HUMIDITY_THRESHOLD) / (100.0 - HUMIDITY_THRESHOLD)
        return 1.0 - FALLBACK_MAX_PENALTY * temp_factor * humidity_factor

    def _rebuild_buckets(self) -> None:
        grouped: dict[float, list[DefrostEvent]] = {}
        for event in self._history:
            grouped.setdefault(_bucket(event["outdoorTemp"]), []).append(event)

        self._bucket_map = {}
        for bucket, events in grouped.items():
            total_duration: float = 0
            for e in events:
                total_duration += e["durationSec"]
            avg_duration = total_duration / len(events)

            avg_interval_min: float = 60
            if len(events) >= 2:
                ordered = sorted(events, key=lambda e: e["timestamp"])
                total_interval: float = 0
                count = 0
                for i in range(1, len(ordered)):
                    interval_ms = ordered[i]["timestamp"] - ordered[i - 1]["timestamp"]
                    if interval_ms < 4 * 60 * 60 * 1000:
                        total_interval += interval_ms
                        count += 1
                if count > 0:
                    avg_interval_min = (total_interval / count) / (60 * 1000)

            defrost_min_per_hour = js_min(15, avg_duration / avg_interval_min)
            cop_penalty = js_max(0.80, 1.0 - (defrost_min_per_hour / 60))
            self._bucket_map[bucket] = {
                "tempBucket": bucket,
                "eventCount": len(events),
                "avgDurationSec": avg_duration,
                "avgIntervalMin": avg_interval_min,
                "defrostMinPerHour": defrost_min_per_hour,
                "copPenaltyFactor": cop_penalty,
            }

    def record_event(
        self,
        outdoor_temp: float,
        duration_sec: float,
        humidity: float | None = None,
        *,
        now_ms: float,
    ) -> None:
        """Record a complete defrost event (10-1200 s, otherwise skipped)."""
        if duration_sec < 10 or duration_sec > 1200:
            _LOGGER.debug("DefrostLearner: duration %ss outside 10-1200 s, skipped", duration_sec)
            return
        self._history.append(
            {
                "timestamp": now_ms,
                "outdoorTemp": outdoor_temp,
                "humidity": humidity,
                "durationSec": duration_sec,
            }
        )
        if len(self._history) > MAX_HISTORY_SIZE:
            self._history.pop(0)
        self._rebuild_buckets()

    def get_event_count(self) -> int:
        """Return the number of recorded defrost events."""
        return len(self._history)

    def get_qualified_bucket_count(self) -> int:
        """Return the number of buckets with enough events to be used."""
        return sum(1 for b in self._bucket_map.values() if b["eventCount"] >= MIN_EVENTS_PER_BUCKET)

    def get_state(self) -> dict[str, Any]:
        """Return persistable state: history and buckets as [bucket, stats] pairs."""
        return {
            "history": self._history,
            "bucketMap": [[k, v] for k, v in self._bucket_map.items()],
        }

    def restore_state(self, state: Mapping[str, Any] | None) -> None:
        """Restore events and buckets from persisted state."""
        if not state or not isinstance(state.get("history"), list):
            return
        self._history = list(state["history"])
        self._bucket_map = dict(state.get("bucketMap") or [])
        if self._history:
            self._rebuild_buckets()

    def to_dict(self) -> dict[str, Any]:
        """Return the persisted form."""
        return self.get_state()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> DefrostLearner:
        """Create a learner from persisted state."""
        learner = cls()
        learner.restore_state(data)
        return learner

    def destroy(self) -> None:
        """Release resources (kept for parity with the TypeScript API)."""
        self._history = []
        self._bucket_map = {}
