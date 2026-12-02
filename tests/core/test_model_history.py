"""Port of test/unit/model-history.test.js (G19) incl. the Tuya service checks via the sampler."""

from __future__ import annotations

from collections.abc import Callable
import json
from typing import Any

from custom_components.adlar_heatpump.core.building.model_history import (
    ModelHistory,
    ModelParameters,
)
from custom_components.adlar_heatpump.core.building.sampler import (
    STORE_KEY_MODEL_HISTORY,
    BuildingModelSampler,
    SampleInputs,
)

HOUR = 3600 * 1000
START = 1_793_577_600_000  # Date.UTC(2026, 10, 2)
SETTINGS = {
    "building_model_enabled": True,
    "building_model_forgetting_factor": 0.999,
    "building_profile": "average",
}


def close(a: float, b: float) -> bool:
    return abs(a - b) < 1e-9


def fill_hours(
    history: ModelHistory,
    start: int,
    hours: int,
    model_at: Callable[[int, int], dict[str, float]],
    per_hour: int = 12,
) -> None:
    for h in range(hours):
        for i in range(per_hour):
            history.add_sample(start + h * HOUR + i * 5 * 60 * 1000, model_at(h, i))


def const(model: dict[str, float]) -> Callable[[int, int], dict[str, float]]:
    return lambda _h, _i: model


def test_mean_covers_c_ua_pint() -> None:
    history = ModelHistory()
    fill_hours(
        history,
        START,
        25,
        lambda h, _i: (
            {"C": 12, "UA": 0.2, "pInt": 0.2}
            if 15 <= h < 18
            else {"C": 12, "UA": 0.16, "pInt": 0.3}
        ),
    )
    mean = history.get_mean(START + 24 * HOUR)
    assert mean is not None
    assert close(mean.C, 12)
    assert close(mean.UA, (21 * 0.16 + 3 * 0.2) / 24)
    assert close(mean.p_int, (21 * 0.3 + 3 * 0.2) / 24)


def test_hour_holds_mean_of_samples() -> None:
    history = ModelHistory()
    fill_hours(history, START, 19, lambda _h, i: {"C": 10 + (i % 2) * 2, "UA": 0.2, "pInt": 0.3})
    mean = history.get_mean(START + 18 * HOUR)
    assert mean is not None and close(mean.C, 11)


def test_fewer_than_18_hours_gives_none() -> None:
    history = ModelHistory()
    model = {"C": 12, "UA": 0.16, "pInt": 0.3}
    fill_hours(history, START, 18, const(model))
    assert history.get_mean(START + 17 * HOUR) is None
    history.add_sample(START + 18 * HOUR, model)
    assert history.get_mean(START + 18 * HOUR) is not None


def test_hour_with_few_samples_does_not_count() -> None:
    history = ModelHistory()
    fill_hours(history, START, 30, const({"C": 12, "UA": 0.16, "pInt": 0.3}), 5)
    assert history.get_hour_count() == 0
    assert history.get_mean(START + 30 * HOUR) is None


def test_old_hours_drop_out() -> None:
    history = ModelHistory()
    fill_hours(history, START, 24, const({"C": 20, "UA": 0.5, "pInt": 1}))
    fill_hours(history, START + 24 * HOUR, 26, const({"C": 12, "UA": 0.16, "pInt": 0.3}))
    assert history.get_hour_count() <= 25
    mean = history.get_mean(START + 49 * HOUR)
    assert (
        mean is not None and close(mean.C, 12) and close(mean.UA, 0.16) and close(mean.p_int, 0.3)
    )


def test_gap_gives_no_mean() -> None:
    history = ModelHistory()
    fill_hours(history, START, 25, const({"C": 12, "UA": 0.16, "pInt": 0.3}))
    assert history.get_mean(START + 60 * HOUR) is None


def test_add_sample_reports_completed_hour_and_ignores_invalid() -> None:
    history = ModelHistory()
    model = {"C": 12, "UA": 0.16, "pInt": 0.3}
    for i in range(12):
        assert history.add_sample(START + i * 5 * 60 * 1000, model) is False
    assert history.add_sample(START + HOUR, model) is True
    bad: list[Any] = [
        {"C": 0, "UA": 0.16, "pInt": 0.3},
        {"C": 12, "UA": -1, "pInt": 0.3},
        {"C": 12, "UA": 0.16, "pInt": float("nan")},
        None,
    ]
    for item in bad:
        assert history.add_sample(START + HOUR + 60000, item) is False
    assert history.get_state()["current"]["count"] == 1


def test_accepts_model_objects() -> None:
    history = ModelHistory()
    assert history.add_sample(START, ModelParameters(C=12, UA=0.16, p_int=0.3)) is False
    assert history.get_state()["current"]["count"] == 1


def test_clear() -> None:
    history = ModelHistory()
    fill_hours(history, START, 25, const({"C": 12, "UA": 0.16, "pInt": 0.3}))
    history.clear()
    assert history.get_hour_count() == 0
    assert history.get_state()["current"] is None


def test_round_trip_and_invalid_state() -> None:
    history = ModelHistory()
    fill_hours(history, START, 25, lambda h, _i: {"C": 12 + h / 10, "UA": 0.16, "pInt": 0.3})
    copy = ModelHistory()
    assert copy.restore_state(json.loads(json.dumps(history.get_state()))) is True
    assert copy.get_mean(START + 24 * HOUR) == history.get_mean(START + 24 * HOUR)
    assert copy.get_state() == history.get_state()
    empty = ModelHistory()
    assert empty.restore_state(None) is False
    assert (
        empty.restore_state(
            {
                "hours": [
                    {"hour": "x", "C": 12, "UA": 0.16, "pInt": 0.3},
                    {"hour": 5, "C": 12, "UA": 0, "pInt": 0.3},
                ],
                "current": {"hour": 6, "C": 0, "UA": 0, "pInt": 0, "count": 3},
            }
        )
        is False
    )
    assert empty.get_hour_count() == 0


# --------------------------------------------------------------- sampler (Tuya service) checks
def _inputs() -> SampleInputs:
    return SampleInputs(
        enabled=True,
        indoor_temp=20.1,
        outdoor_temp=5,
        power_w=1200,
        cop=3.5,
        compressor_on=None,
        heating_mode="heating",
        defrost_active=False,
    )


def _run(sampler: BuildingModelSampler, store: dict[str, Any], first: int, last: int) -> None:
    for i in range(first, last + 1):
        result = sampler.collect(_inputs(), START + i * 5 * 60 * 1000, SETTINGS)
        values = sampler.get_store_values()
        for key in result.dirty:
            store[key] = json.loads(json.dumps(values[key]))


def test_pre_heat_model_is_momentary_until_day_fills_then_day_mean() -> None:
    store: dict[str, Any] = {}
    sampler = BuildingModelSampler(SETTINGS)

    def momentary() -> ModelParameters:
        m = sampler.learner.get_model()
        return ModelParameters(C=m.C, UA=m.UA, p_int=m.p_int)

    _run(sampler, store, 0, 12 * 12)
    assert sampler.get_pre_heat_model(START + 12 * 12 * 5 * 60 * 1000) == momentary()

    _run(sampler, store, 12 * 12 + 1, 24 * 12)
    now = START + 24 * 12 * 5 * 60 * 1000
    hours = store[STORE_KEY_MODEL_HISTORY]["hours"]
    assert len(hours) == 24
    model = sampler.get_pre_heat_model(now)
    assert close(model.C, sum(h["C"] for h in hours) / 24)
    assert close(model.UA, sum(h["UA"] for h in hours) / 24)
    conditions = sampler.get_pre_heat_conditions(now, 5)
    assert (
        conditions is not None
        and close(conditions.UA, model.UA)
        and close(conditions.p_int, model.p_int)
    )
    assert abs(conditions.max_heating_power_kw - 4.2) < 1e-9, "1200 W x COP 3.5"

    restarted = BuildingModelSampler(SETTINGS)
    restarted.restore(store, SETTINGS)
    assert restarted.get_pre_heat_model(now) == model


def test_reset_and_profile_change_clear_history() -> None:
    for act in ("reset", "soft_reset"):
        store: dict[str, Any] = {}
        sampler = BuildingModelSampler(SETTINGS)
        _run(sampler, store, 0, 24 * 12)
        assert len(store[STORE_KEY_MODEL_HISTORY]["hours"]) == 24
        dirty = sampler.reset(SETTINGS) if act == "reset" else sampler.soft_reset("heavy")
        assert STORE_KEY_MODEL_HISTORY in dirty
        assert sampler.get_store_values()[STORE_KEY_MODEL_HISTORY] == {"hours": [], "current": None}
        m = sampler.learner.get_model()
        assert sampler.get_pre_heat_model(START + 25 * HOUR) == ModelParameters(
            C=m.C, UA=m.UA, p_int=m.p_int
        )
