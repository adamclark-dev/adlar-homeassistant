"""Helpers for the adaptive-control parity tests (fixture loading and comparison)."""

from __future__ import annotations

from collections.abc import Mapping
import copy
from datetime import UTC, datetime
import json
import math
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
_SPECIAL = {"NaN": math.nan, "Infinity": math.inf, "-Infinity": -math.inf}


def decode(value: Any) -> Any:
    """Decode the fixture encoding of non-JSON numbers ("NaN", "Infinity", "-Infinity")."""
    if isinstance(value, str) and value in _SPECIAL:
        return _SPECIAL[value]
    if isinstance(value, list):
        return [decode(v) for v in value]
    if isinstance(value, dict):
        return {k: decode(v) for k, v in value.items()}
    return value


def load_fixture(name: str) -> dict[str, Any]:
    """Load a fixture with non-JSON numbers decoded."""
    with (FIXTURES / f"{name}.json").open(encoding="utf-8") as handle:
        return decode(json.load(handle))  # type: ignore[no-any-return]


def iso_ms(ms: float) -> str:
    """``new Date(ms).toISOString()``."""
    moment = datetime.fromtimestamp(ms / 1000, tz=UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{int(ms) % 1000:03d}Z"


def assert_matches(actual: Any, expected: Any, path: str = "$") -> None:
    """Recursive comparison: numbers rel/abs 1e-9, NaN == NaN, tuples as lists.

    A key missing from ``expected`` (JS ``undefined`` is dropped by the generator) must be
    ``None`` or absent in ``actual``.
    """
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        assert actual == expected, f"{path}: {actual!r} != {expected!r}"
        return
    if isinstance(expected, int | float):
        assert isinstance(actual, int | float) and not isinstance(actual, bool), (
            f"{path}: {actual!r} is not a number (expected {expected!r})"
        )
        if math.isnan(expected):
            assert math.isnan(actual), f"{path}: {actual!r} is not NaN"
            return
        assert actual == pytest.approx(expected, rel=1e-9, abs=1e-9), (
            f"{path}: {actual!r} != {expected!r}"
        )
        return
    if isinstance(expected, list):
        assert isinstance(actual, list | tuple), f"{path}: {actual!r} is not a list"
        assert len(actual) == len(expected), f"{path}: length {len(actual)} != {len(expected)}"
        for i, (a, e) in enumerate(zip(actual, expected, strict=True)):
            assert_matches(a, e, f"{path}[{i}]")
        return
    if isinstance(expected, dict):
        assert isinstance(actual, Mapping), f"{path}: {actual!r} is not a mapping"
        for key, value in expected.items():
            assert key in actual, f"{path}: missing key {key!r}"
            assert_matches(actual[key], value, f"{path}.{key}")
        for key in actual:
            if key not in expected:
                assert actual[key] is None, f"{path}: unexpected key {key!r} = {actual[key]!r}"
        return
    raise AssertionError(f"{path}: unsupported expected value {expected!r}")


def run_steps(obj: Any, steps: list[dict[str, Any]], call: Any) -> list[dict[str, Any]]:
    """Run a fixture method-call sequence; ``call(obj, name, args, now)`` performs one step."""
    out: list[dict[str, Any]] = []
    for step in steps:
        try:
            result = call(obj, step["call"], step.get("args", []), step.get("now"))
            # snapshot like the generator's sanitize(): later mutations must not leak in
            out.append({"call": step["call"], "result": copy.deepcopy(result)})
        except (ValueError, TypeError) as err:
            out.append({"call": step["call"], "error": str(err)})
    return out
