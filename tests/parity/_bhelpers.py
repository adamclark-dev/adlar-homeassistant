"""Helpers for the building-model / calculator parity tests (fixture loading and comparison)."""

from __future__ import annotations

from collections.abc import Mapping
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
    """Load a fixture file with non-JSON numbers decoded."""
    with (FIXTURES / f"{name}.json").open(encoding="utf-8") as handle:
        return decode(json.load(handle))  # type: ignore[no-any-return]


def cases(name: str) -> list[dict[str, Any]]:
    """The cases of a fixture."""
    return load_fixture(name)["cases"]  # type: ignore[no-any-return]


def iso(text: str) -> datetime:
    """Parse an ISO-8601 UTC string (``Z`` suffix allowed)."""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def to_plain(value: Any) -> Any:
    """Convert port results (dataclasses with ``to_dict``, tuples, ...) into JSON-like data."""
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return to_plain(value.to_dict())
    if isinstance(value, Mapping):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [to_plain(v) for v in value]
    return value


def assert_matches(actual: Any, expected: Any, path: str = "$") -> None:
    """Recursive comparison: numbers with rel/abs 1e-9, NaN == NaN.

    Keys missing from ``expected`` (JS ``undefined`` is dropped from fixtures) must be ``None``
    in ``actual``.
    """
    actual = to_plain(actual)
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        assert actual == expected, f"{path}: {actual!r} != {expected!r}"
        return
    if isinstance(expected, int | float):
        assert isinstance(actual, int | float) and not isinstance(actual, bool), (
            f"{path}: {actual!r} not a number"
        )
        if math.isnan(expected):
            assert math.isnan(actual), f"{path}: {actual!r} is not NaN"
            return
        assert actual == pytest.approx(expected, rel=1e-9, abs=1e-9), (
            f"{path}: {actual!r} != {expected!r}"
        )
        return
    if isinstance(expected, list):
        assert isinstance(actual, list), f"{path}: {actual!r} is not a list"
        assert len(actual) == len(expected), f"{path}: length {len(actual)} != {len(expected)}"
        for i, (a, e) in enumerate(zip(actual, expected, strict=True)):
            assert_matches(a, e, f"{path}[{i}]")
        return
    if isinstance(expected, dict):
        assert isinstance(actual, Mapping), f"{path}: {actual!r} is not a mapping"
        for key, exp in expected.items():
            assert key in actual, f"{path}.{key} missing"
            assert_matches(actual[key], exp, f"{path}.{key}")
        for key in actual:
            if key not in expected:
                assert actual[key] is None, f"{path}.{key}: unexpected value {actual[key]!r}"
        return
    raise AssertionError(f"{path}: unsupported expected type {type(expected)}")


def js_iso(value: datetime) -> str:
    """``Date.toISOString()`` of an aware datetime."""
    return (
        value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"
    )
