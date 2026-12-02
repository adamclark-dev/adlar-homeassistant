"""Port of lib/tuya/services/building-insights-service.ts (actionable building-model insights).

Four categories (insulation, pre-heating, thermal storage, profile mismatch), each always
showing a status text. Lifecycle new → active (dismissed is kept for stored states), history of
50, 12-hour advice fatigue, confidence gating and a ΔT-based pre-heat recommendation.

Differences from the Homey service (no behavioural change intended):
- No timers, settings, capabilities or flow cards. :meth:`BuildingInsights.evaluate` takes the
  current inputs as an :class:`InsightContext` plus ``now_ms`` and returns the events that the
  Homey service fired as flow triggers, as ``{"type": <trigger id>, **tokens}`` dicts.
  Capability texts come from :meth:`BuildingInsights.get_category_texts`.
- ``homey.__(key)`` for blocked reasons is the injectable ``translate`` callable (identity by
  default, as in the parity fixtures).
- PORT_SPEC FIX #8 ('medium' → 'average' profile default): the insights service already
  defaults to 'average' everywhere and never uses 'medium' as a profile, so nothing changes here.
- Faithfully kept TS quirk: an insight is stored in ``active_insights`` *before* the fatigue
  check, so the 10 % confidence-drift bypass compares an insight with itself and never fires.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
import logging
import math
from typing import Any, Literal, Protocol

from ..util.jscompat import js_number_str, js_round, js_round_to, js_to_fixed
from .blocking import should_show_blocked
from .model_learner import BUILDING_PROFILES
from .preheat import PreHeatConditions, estimate_pre_heat_duration, get_pre_heat_category

_LOGGER = logging.getLogger(__name__)

InsightCategory = Literal[
    "insulation_performance", "pre_heating", "thermal_storage", "profile_mismatch"
]
InsightStatus = Literal["new", "active", "dismissed"]

CATEGORY_CAPABILITY_MAP: dict[str, str] = {
    "insulation_performance": "building_insight_insulation",
    "pre_heating": "building_insight_preheating",
    "thermal_storage": "building_insight_thermal_storage",
    "profile_mismatch": "building_insight_profile",
}

HISTORY_LIMIT = 50
FATIGUE_PERIOD_MS = 12 * 60 * 60 * 1000
PREHEAT_DELTA_THRESHOLD = 1.5
PREHEAT_FATIGUE_HOURS = 4
EVALUATION_INTERVAL_MS = 50 * 60 * 1000

_PREHEAT_TEXTS: dict[str, dict[str, str]] = {
    "very_fast_response": {
        "nl": "Zeer snel (~2 uur voor 2°C)",
        "en": "Very fast (~2 hours for 2°C)",
    },
    "fast_response": {"nl": "Snel (~4 uur voor 2°C)", "en": "Fast (~4 hours for 2°C)"},
    "medium_response": {"nl": "Normaal (~8 uur voor 2°C)", "en": "Normal (~8 hours for 2°C)"},
    "slow_response": {"nl": "Langzaam (~16 uur voor 2°C)", "en": "Slow (~16 hours for 2°C)"},
    "very_slow_response": {
        "nl": "Zeer langzaam (~24 uur voor 2°C)",
        "en": "Very slow (~24 hours for 2°C)",
    },
    "extremely_slow_response": {
        "nl": "Extreem langzaam (~32 uur voor 2°C)",
        "en": "Extremely slow (~32 hours for 2°C)",
    },
}
_BUFFER_TEXTS = {
    "small": {"nl": "Kleine buffer", "en": "Small buffer"},
    "medium": {"nl": "Gem. buffer", "en": "Med. buffer"},
    "large": {"nl": "Grote buffer", "en": "Large buffer"},
}
_LOSS_TEXTS = {
    "high": {"nl": "Veel verlies", "en": "High loss"},
    "medium": {"nl": "Gem. verlies", "en": "Med. loss"},
    "low": {"nl": "Weinig verlies", "en": "Low loss"},
}


class ModelLike(Protocol):
    """Anything with ``C`` and ``UA`` (``BuildingModel``, ``ModelParameters``)."""

    @property
    def C(self) -> float: ...  # noqa: D102, N802

    @property
    def UA(self) -> float: ...  # noqa: D102, N802


@dataclass(slots=True)
class Insight:
    """One insight (TS ``Insight``); timestamps in epoch ms."""

    id: str
    category: str
    priority: float
    confidence: float
    detected_at: float
    insight: str
    recommendation: str
    status: str = "new"
    dismissed_until: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        out: dict[str, Any] = {
            "id": self.id,
            "category": self.category,
            "priority": self.priority,
            "confidence": self.confidence,
            "detectedAt": self.detected_at,
            "insight": self.insight,
            "recommendation": self.recommendation,
            "status": self.status,
        }
        if self.dismissed_until is not None:
            out["dismissedUntil"] = self.dismissed_until
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Insight:
        """Build from a TS-shaped dict."""
        return cls(
            id=str(data.get("id", "")),
            category=str(data.get("category", "")),
            priority=data.get("priority", 0),
            confidence=data.get("confidence", 0),
            detected_at=data.get("detectedAt", 0),
            insight=str(data.get("insight", "")),
            recommendation=str(data.get("recommendation", "")),
            status=str(data.get("status", "new")),
            dismissed_until=data.get("dismissedUntil"),
        )


@dataclass(slots=True)
class InsightContext:
    """Inputs the Homey service read from the device and the other services.

    ``diagnostics`` is the building-model diagnostic status (TS ``getDiagnosticStatus()``
    shape: ``confidence``, ``blockingReason``, ``blockingReasonKey``, ``blockingStreak``,
    ``sampleCount``). ``model`` is the learner's current model, ``pre_heat_model`` the day mean
    (G19; defaults to ``model``).
    """

    diagnostics: Mapping[str, Any]
    model: ModelLike
    pre_heat_model: ModelLike | None = None
    pre_heat_conditions: PreHeatConditions | None = None
    building_profile: str | None = "average"
    language: str = "en"
    has_dynamic_pricing: bool = False
    indoor_temp: float | None = None
    target_indoor_temp: float | None = None


@dataclass(slots=True)
class ForceInsightAnalysisResult:
    """Result of :meth:`BuildingInsights.force_insight_analysis`."""

    insights_detected: int
    confidence: float
    events: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Flow-token shaped dict (without events)."""
        return {"insights_detected": self.insights_detected, "confidence": self.confidence}


def _finite(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _div(a: float, b: float) -> float:
    if b == 0:
        if a == 0 or math.isnan(a):
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)
    return a / b


def find_closest_profile(model: ModelLike) -> str:
    """Return building profile whose τ is closest to the learned τ (``average`` on invalid input)."""
    c, ua = model.C, model.UA
    if not _finite(c) or c <= 0 or not _finite(ua) or ua <= 0:
        return "average"
    learned_tau = c / ua
    if not math.isfinite(learned_tau) or learned_tau <= 0:
        return "average"
    closest = "average"
    min_deviation = math.inf
    for name, params in BUILDING_PROFILES.items():
        if params.UA <= 0:
            continue
        profile_tau = params.C / params.UA
        if not math.isfinite(profile_tau) or profile_tau <= 0:
            continue
        deviation = abs(learned_tau - profile_tau)
        if deviation < min_deviation:
            min_deviation = deviation
            closest = name
    return closest


class BuildingInsights:
    """Insight engine with persisted state (``to_dict`` / ``from_dict``)."""

    def __init__(
        self,
        enabled: bool = True,
        min_confidence: float = 70,
        translate: Callable[[str], str] | None = None,
    ) -> None:
        """Create the engine with the ``building_insights_enabled``/``insights_min_confidence`` settings."""
        self.enabled = enabled
        self.min_confidence = min_confidence
        self._translate: Callable[[str], str] = translate or (lambda key: key)
        self.active_insights: dict[str, Insight] = {}
        self.insight_history: list[Insight] = []
        self.last_evaluation_time: float = 0

    # ------------------------------------------------------------------ settings
    def apply_settings(self, settings: Mapping[str, Any]) -> bool:
        """Apply changed settings; True when the caller should re-evaluate (TS ``onSettingsChanged``)."""
        changed = False
        value = settings.get("building_insights_enabled")
        if isinstance(value, bool):
            self.enabled = value
            changed = True
        conf = settings.get("insights_min_confidence")
        if isinstance(conf, int | float) and not isinstance(conf, bool):
            self.min_confidence = conf
            changed = True
        return changed and self.enabled

    # ------------------------------------------------------------------ detection
    def _short_blocked_reason(self, key: str | None) -> str:
        return self._translate(key) if key else self._translate("building_model.blocked_prefix")

    def _status_insight(
        self, prefix: str, category: str, ctx: InsightContext, now_ms: float, text: str
    ) -> Insight:
        return Insight(
            id=f"{prefix}_{js_number_str(now_ms)}",
            category=category,
            priority=10,
            confidence=ctx.diagnostics["confidence"],
            detected_at=now_ms,
            insight=text,
            recommendation="",
            status="new",
        )

    def _blocked_or_learning(
        self, prefix: str, category: str, ctx: InsightContext, now_ms: float
    ) -> Insight | None:
        diag = ctx.diagnostics
        if should_show_blocked(diag):
            text = f"🚫 {self._short_blocked_reason(diag.get('blockingReasonKey'))}"
            return self._status_insight(f"{prefix}_blocked", category, ctx, now_ms, text)
        if diag["confidence"] < self.min_confidence:
            pct = js_to_fixed(diag["confidence"], 1)
            text = f"⏳ Aan het leren ({pct}%)" if ctx.language == "nl" else f"⏳ Learning ({pct}%)"
            return self._status_insight(f"{prefix}_learning", category, ctx, now_ms, text)
        return None

    @staticmethod
    def _result(
        id_prefix: str,
        category: str,
        priority: float,
        ctx: InsightContext,
        now_ms: float,
        text: str,
    ) -> Insight:
        return Insight(
            id=f"{id_prefix}_{js_number_str(now_ms)}",
            category=category,
            priority=priority,
            confidence=ctx.diagnostics["confidence"],
            detected_at=now_ms,
            insight=text,
            recommendation=text,
            status="new",
        )

    def detect_insulation_insights(self, ctx: InsightContext, now_ms: float) -> Insight | None:
        """Insulation performance (learned UA vs the profile's UA)."""
        status = self._blocked_or_learning("insulation", "insulation_performance", ctx, now_ms)
        if status:
            return status
        ua = ctx.model.UA
        if not _finite(ua) or ua <= 0 or ua > 2.0:
            return None
        profile = ctx.building_profile or "average"
        if profile not in BUILDING_PROFILES:
            return None
        expected = BUILDING_PROFILES[profile].UA
        nl = ctx.language == "nl"
        if ua > expected * 1.5 or ua > 0.5:
            text = (
                "🔴 Hoog verlies • Dak/muren/ramen" if nl else "🔴 High loss • Roof/walls/windows"
            )
            return self._result("insulation_poor", "insulation_performance", 85, ctx, now_ms, text)
        if ua < expected * 0.7:
            text = "✅ Goed geïsoleerd" if nl else "✅ Well insulated"
            return self._result("insulation_good", "insulation_performance", 30, ctx, now_ms, text)
        text = "✅ Binnen verwachting" if nl else "✅ Within expectations"
        return self._result("insulation_average", "insulation_performance", 30, ctx, now_ms, text)

    def detect_pre_heating_insights(self, ctx: InsightContext, now_ms: float) -> Insight | None:
        """Thermal response speed (τ class), with the time for 2 °C at the current weather."""
        status = self._blocked_or_learning("pre_heating", "pre_heating", ctx, now_ms)
        if status:
            return status
        model = ctx.pre_heat_model or ctx.model
        c, ua = model.C, model.UA
        if not _finite(c) or c <= 0 or c > 100:
            return None
        if not _finite(ua) or ua <= 0:
            return None
        tau = c / ua
        if not math.isfinite(tau) or tau < 0.5 or tau > 250:
            return None
        cat = get_pre_heat_category(tau)
        nl = ctx.language == "nl"
        texts = _PREHEAT_TEXTS.get(cat.category)
        hours_txt = js_number_str(cat.hours_for_2_deg_c)
        if nl:
            recommendation = texts["nl"] if texts else f"~{hours_txt} uur voor 2°C"
        else:
            recommendation = texts["en"] if texts else f"~{hours_txt} hours for 2°C"
        conditions = ctx.pre_heat_conditions
        target = ctx.target_indoor_temp
        if (
            conditions is not None
            and isinstance(target, int | float)
            and not isinstance(target, bool)
        ):
            hours_now = estimate_pre_heat_duration(tau, target - 2, target, conditions)
            if hours_now < 48:
                hours = js_number_str(max(1, js_round(hours_now)))
                outdoor = js_number_str(js_round(conditions.outdoor_temp))
                recommendation += (
                    f" · bij {outdoor}°C buiten nu ~{hours} uur"
                    if nl
                    else f" · at {outdoor}°C outside now ~{hours} hours"
                )
        return self._result(
            f"pre_heating_{cat.category}", "pre_heating", cat.priority, ctx, now_ms, recommendation
        )

    def detect_thermal_storage_insights(self, ctx: InsightContext, now_ms: float) -> Insight | None:
        """Suitability for load shifting: buffer size (C) × loss rate (τ)."""
        status = self._blocked_or_learning("thermal_storage", "thermal_storage", ctx, now_ms)
        if status:
            return status
        c, ua = ctx.model.C, ctx.model.UA
        if not _finite(c) or c <= 0 or c > 100:
            return None
        if not _finite(ua) or ua <= 0:
            return None
        tau = c / ua
        if not math.isfinite(tau) or tau < 0:
            return None
        buffer_cat = "small" if c < 10 else "medium" if c <= 18 else "large"
        loss_cat = "high" if tau < 12 else "medium" if tau <= 40 else "low"
        suitable = False
        if buffer_cat == "small" and loss_cat == "high":
            emoji, priority = "🔴", 20
        elif buffer_cat == "small":
            emoji, priority = "🟡", 40
        elif loss_cat == "high":
            emoji, priority = "🟠", 50
        else:
            emoji, priority = "🟢", 75
            suitable = True
        lang_key = "nl" if ctx.language == "nl" else "en"
        recommendation = (
            f"{emoji} {_BUFFER_TEXTS[buffer_cat][lang_key]} • {_LOSS_TEXTS[loss_cat][lang_key]}"
        )
        if suitable and ctx.has_dynamic_pricing:
            priority = 90
        elif suitable:
            recommendation += (
                " • Voeg dynamische prijzen toe" if lang_key == "nl" else " • Add dynamic pricing"
            )
        return self._result(
            f"thermal_storage_{buffer_cat}_{loss_cat}",
            "thermal_storage",
            priority,
            ctx,
            now_ms,
            recommendation,
        )

    def detect_profile_mismatch(self, ctx: InsightContext, now_ms: float) -> Insight | None:
        """Learned τ vs the configured profile's τ (50 % confidence threshold)."""
        diag = ctx.diagnostics
        nl = ctx.language == "nl"
        if should_show_blocked(diag):
            text = f"🚫 {self._short_blocked_reason(diag.get('blockingReasonKey'))}"
            return self._status_insight("profile_blocked", "profile_mismatch", ctx, now_ms, text)
        if diag["confidence"] < 50:
            active = ctx.building_profile or "average"
            pct = js_to_fixed(diag["confidence"], 1)
            text = (
                f"🔄 Profiel '{active}' actief — wordt geverifieerd ({pct}%)"
                if nl
                else f"🔄 Profile '{active}' active — verifying ({pct}%)"
            )
            return self._status_insight("profile_learning", "profile_mismatch", ctx, now_ms, text)
        c, ua = ctx.model.C, ctx.model.UA
        if not _finite(c) or c <= 0 or not _finite(ua) or ua <= 0:
            return None
        current = ctx.building_profile or "average"
        if current not in BUILDING_PROFILES:
            return None
        params = BUILDING_PROFILES[current]
        learned_tau = c / ua
        profile_tau = params.C / params.UA
        if not math.isfinite(learned_tau) or not math.isfinite(profile_tau) or profile_tau <= 0:
            return None
        deviation = abs(learned_tau - profile_tau) / profile_tau
        if deviation > 0.3:
            suggested = find_closest_profile(ctx.model)
            if suggested == current:
                pct = js_number_str(js_round(deviation * 100))
                text = (
                    f"✅ Profiel '{current}' is passend (τ wijkt {pct}% af)"
                    if nl
                    else f"✅ Profile '{current}' is appropriate (τ deviates {pct}%)"
                )
                return self._result("profile_matches", "profile_mismatch", 30, ctx, now_ms, text)
            text = (
                f"🔄 Wijzig naar '{suggested}' profiel"
                if nl
                else f"🔄 Change to '{suggested}' profile"
            )
            return self._result("profile_mismatch", "profile_mismatch", 40, ctx, now_ms, text)
        text = f"✅ Profiel '{current}' past goed" if nl else f"✅ Profile '{current}' matches well"
        return self._result("profile_matches", "profile_mismatch", 30, ctx, now_ms, text)

    # ------------------------------------------------------------------ evaluation
    def _should_trigger(self, insight: Insight, now_ms: float) -> bool:
        existing = self.active_insights.get(insight.category)
        if existing is not None and existing.dismissed_until and now_ms < existing.dismissed_until:
            return False
        if existing is not None:
            drift = abs(insight.confidence - existing.confidence) / 100
            if drift >= 0.10:
                return True
        return not any(
            h.category == insight.category and now_ms - h.detected_at < FATIGUE_PERIOD_MS
            for h in self.insight_history
        )

    def _insight_event(self, insight: Insight, ctx: InsightContext) -> dict[str, Any] | None:
        if insight.category == "profile_mismatch":
            current = ctx.building_profile or "average"
            params = BUILDING_PROFILES.get(current)
            if params is None:
                # The TS threw a TypeError here (caught and logged): no trigger
                _LOGGER.debug("BuildingInsights: unknown profile %s, no mismatch event", current)
                return None
            learned_tau = _div(ctx.model.C, ctx.model.UA)
            profile_tau = params.C / params.UA
            deviation = abs(learned_tau - profile_tau) / profile_tau
            return {
                "type": "building_profile_mismatch",
                "current_profile": current,
                "suggested_profile": find_closest_profile(ctx.model),
                "tau_learned": learned_tau,
                "tau_profile": profile_tau,
                "deviation_percent": js_round(deviation * 100),
                "confidence": insight.confidence,
            }
        return {
            "type": "building_insight_detected",
            "category": insight.category,
            "insight": insight.insight,
            "recommendation": insight.recommendation,
            "priority": insight.priority,
            "confidence": insight.confidence,
            "estimated_savings_eur_month": 0,
        }

    def evaluate(self, ctx: InsightContext, now_ms: float) -> list[dict[str, Any]]:
        """Detect all categories, update the lifecycle and return the events to fire.

        Persist :meth:`to_dict` afterwards (the TS persisted on every evaluation).
        """
        if not self.enabled:
            return []
        if not isinstance(ctx.diagnostics, Mapping) or not _finite(
            ctx.diagnostics.get("confidence")
        ):
            return []

        detected = [
            i
            for i in (
                self.detect_insulation_insights(ctx, now_ms),
                self.detect_pre_heating_insights(ctx, now_ms),
                self.detect_thermal_storage_insights(ctx, now_ms),
                self.detect_profile_mismatch(ctx, now_ms),
            )
            if i is not None
        ]
        detected.sort(key=lambda i: -i.priority)

        events: list[dict[str, Any]] = []
        for insight in detected:
            self.active_insights[insight.category] = insight
            if self._should_trigger(insight, now_ms):
                insight.status = "active"
                insight.dismissed_until = None
                event = self._insight_event(insight, ctx)
                if event is not None:
                    events.append(event)
                self.insight_history.append(insight)

        if len(self.insight_history) > HISTORY_LIMIT:
            self.insight_history = self.insight_history[-HISTORY_LIMIT:]

        pre_heat = self.check_pre_heat_threshold(ctx, now_ms)
        if pre_heat is not None:
            events.append(pre_heat)
        self.last_evaluation_time = now_ms
        return events

    def check_pre_heat_threshold(self, ctx: InsightContext, now_ms: float) -> dict[str, Any] | None:
        """``pre_heat_recommendation`` event when ΔT > 1.5 °C (4-hour fatigue), else ``None``."""
        if not self.enabled or ctx.diagnostics["confidence"] < self.min_confidence:
            return None
        indoor, target = ctx.indoor_temp, ctx.target_indoor_temp
        if indoor is None or target is None:
            return None
        delta = target - indoor
        if delta <= PREHEAT_DELTA_THRESHOLD:
            return None
        if any(
            h.category == "pre_heating"
            and now_ms - h.detected_at < PREHEAT_FATIGUE_HOURS * 60 * 60 * 1000
            for h in self.insight_history
        ):
            return None
        return self._pre_heat_recommendation(ctx)

    def _pre_heat_recommendation(self, ctx: InsightContext) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        model = ctx.pre_heat_model or ctx.model
        confidence = ctx.diagnostics["confidence"]
        if confidence < self.min_confidence:
            return None
        c, ua = model.C, model.UA
        if not _finite(c) or c <= 0 or not _finite(ua) or ua <= 0:
            return None
        tau = c / ua
        if not math.isfinite(tau) or tau < 0.5 or tau > 100:
            return None
        indoor, target = ctx.indoor_temp, ctx.target_indoor_temp
        if indoor is None or target is None:
            return None
        delta = target - indoor
        if delta <= 0.5:
            return None
        hours = estimate_pre_heat_duration(tau, indoor, target, ctx.pre_heat_conditions)
        if not math.isfinite(hours) or hours < 0.25:
            return None
        return {
            "type": "pre_heat_recommendation",
            "duration_hours": js_round_to(hours, 1),
            "temp_rise": js_round_to(delta, 1),
            "current_temp": js_round_to(indoor, 1),
            "target_temp": js_round_to(target, 1),
            "confidence": confidence,
        }

    def force_insight_analysis(
        self, ctx: InsightContext, now_ms: float
    ) -> ForceInsightAnalysisResult:
        """Evaluate now; returns the number of active (triggered) insights and the events."""
        events = self.evaluate(ctx, now_ms)
        count = sum(1 for i in self.active_insights.values() if i.status == "active")
        return ForceInsightAnalysisResult(
            insights_detected=count, confidence=ctx.diagnostics["confidence"], events=events
        )

    # ------------------------------------------------------------------ queries
    def get_category_texts(self) -> dict[str, str]:
        """Text per category (empty when none), for the four insight sensors."""
        return {
            category: (
                self.active_insights[category].insight if category in self.active_insights else ""
            )
            for category in CATEGORY_CAPABILITY_MAP
        }

    def is_insight_active(self, category: str, now_ms: float) -> bool:
        """Active (triggered) and not dismissed."""
        insight = self.active_insights.get(category)
        if insight is None or insight.status != "active":
            return False
        return not (insight.dismissed_until and now_ms < insight.dismissed_until)

    def get_diagnostics(self) -> dict[str, Any]:
        """Return the ``building_insights_diagnostics`` JSON content."""
        last = (
            datetime.fromtimestamp(self.last_evaluation_time / 1000, tz=UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
            if self.last_evaluation_time
            else None
        )
        return {
            "active_insights": [
                i.to_dict() for i in self.active_insights.values() if i.status == "active"
            ],
            "insight_history": [i.to_dict() for i in self.insight_history[-10:]],
            "settings": {"enabled": self.enabled, "min_confidence": self.min_confidence},
            "last_evaluation": last,
        }

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> dict[str, Any]:
        """Return persistable state (TS ``InsightState`` layout)."""
        return {
            "activeInsights": [i.to_dict() for i in self.active_insights.values()],
            "history": [i.to_dict() for i in self.insight_history[-HISTORY_LIMIT:]],
            "lastEvaluation": self.last_evaluation_time,
        }

    def restore(self, state: object) -> bool:
        """Restore a persisted state; False when nothing was restored."""
        if not isinstance(state, Mapping) or not state:
            return False
        active = state.get("activeInsights") or []
        self.active_insights = {}
        for raw in active:
            if isinstance(raw, Mapping):
                insight = Insight.from_dict(raw)
                self.active_insights[insight.category] = insight
        history = state.get("history") or []
        self.insight_history = [Insight.from_dict(h) for h in history if isinstance(h, Mapping)]
        self.last_evaluation_time = state.get("lastEvaluation") or 0
        return True

    @classmethod
    def from_dict(
        cls,
        state: object,
        enabled: bool = True,
        min_confidence: float = 70,
        translate: Callable[[str], str] | None = None,
    ) -> BuildingInsights:
        """Create an engine from a persisted state."""
        engine = cls(enabled=enabled, min_confidence=min_confidence, translate=translate)
        engine.restore(state)
        return engine
