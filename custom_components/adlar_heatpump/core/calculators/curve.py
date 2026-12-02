"""Port of lib/shared/curve-calculator.ts (curve strings such as ``< 0 : 55, default : 35``).

Errors are raised as ``ValueError`` with the TypeScript messages.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

from ..util.jscompat import js_number_str, js_parse_float

MAX_CURVE_ENTRIES = 50
SUPPORTED_OPERATORS = (">", ">=", "<", "<=", "==", "!=")
_ENTRY_PATTERN = re.compile(r"^([><=!]+)?\s*(-?[0-9.]+)\Z", re.ASCII)
_SPLIT = re.compile(r"[\n,]+")


@dataclass(frozen=True, slots=True)
class CurveEntry:
    """One parsed curve line."""

    operator: str
    output_value: float
    threshold: float | None = None
    line_number: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict (threshold omitted for ``default``)."""
        out: dict[str, Any] = {"operator": self.operator}
        if self.threshold is not None:
            out["threshold"] = self.threshold
        out["outputValue"] = self.output_value
        if self.line_number is not None:
            out["lineNumber"] = self.line_number
        return out


@dataclass(frozen=True, slots=True)
class CurveValidationResult:
    """Result of :func:`validate_curve`."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    parsed_entries: list[CurveEntry] | None = None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        out: dict[str, Any] = {"valid": self.valid, "errors": list(self.errors)}
        if self.parsed_entries is not None:
            out["parsedEntries"] = [e.to_dict() for e in self.parsed_entries]
        return out


def parse_curve(curve_string: object) -> list[CurveEntry]:
    """Parse a curve string (comma or newline separated); raises ``ValueError`` on bad syntax."""
    if not curve_string or not isinstance(curve_string, str):
        raise ValueError("Curve definition must be a non-empty string")
    trimmed = curve_string.strip()
    if trimmed == "":
        raise ValueError("Curve definition cannot be empty")

    lines = _SPLIT.split(trimmed)
    entries: list[CurveEntry] = []
    for i, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            continue
        line_number = i + 1
        parts = line.split(":")
        if len(parts) != 2:
            raise ValueError(
                f"Invalid curve syntax at line {line_number}: '{line}'\n"
                "Expected format: '[operator] threshold : value' or 'default : value'"
            )
        condition = parts[0].strip()
        value_part = parts[1].strip()
        output_value = js_parse_float(value_part)
        if math.isnan(output_value):
            raise ValueError(
                f"Invalid output value at line {line_number}: '{value_part}'\nOutput value must be a valid number"
            )
        if condition.lower() == "default" or condition == "*":
            entries.append(
                CurveEntry(operator="default", output_value=output_value, line_number=line_number)
            )
            continue
        match = _ENTRY_PATTERN.match(condition)
        if not match:
            raise ValueError(
                f"Invalid condition syntax at line {line_number}: '{condition}'\n"
                "Expected format: '[operator] number' (e.g., '> 10', '<= 5', '15')"
            )
        operator = match.group(1) or ">="
        threshold = js_parse_float(match.group(2))
        if math.isnan(threshold):
            raise ValueError(f"Invalid threshold value at line {line_number}: '{match.group(2)}'")
        if operator != ">=" and operator not in SUPPORTED_OPERATORS:
            raise ValueError(
                f"Unsupported operator at line {line_number}: '{operator}'\n"
                f"Supported operators: {', '.join(SUPPORTED_OPERATORS)}"
            )
        entries.append(
            CurveEntry(
                operator=operator,
                threshold=threshold,
                output_value=output_value,
                line_number=line_number,
            )
        )

    if not entries:
        raise ValueError("Curve definition must contain at least one valid entry")
    if len(entries) > MAX_CURVE_ENTRIES:
        raise ValueError(
            f"Curve definition exceeds maximum allowed entries ({MAX_CURVE_ENTRIES}).\n"
            f"Current: {len(entries)} entries. Please simplify your curve."
        )
    return entries


def validate_curve(curve_string: object) -> CurveValidationResult:
    """Validate without raising."""
    try:
        return CurveValidationResult(
            valid=True, errors=[], parsed_entries=parse_curve(curve_string)
        )
    except ValueError as err:
        return CurveValidationResult(valid=False, errors=[str(err)])


def evaluate(input_value: object, curve_string: object) -> float:
    """First matching entry's output (top to bottom); raises ``ValueError`` when none matches."""
    if (
        not isinstance(input_value, int | float)
        or isinstance(input_value, bool)
        or math.isnan(input_value)
    ):
        raise ValueError("Input value must be a valid number")
    entries = parse_curve(curve_string)
    for entry in entries:
        if entry.operator == "default":
            return entry.output_value
        threshold = entry.threshold
        assert threshold is not None
        op = entry.operator
        if op == ">":
            matches = input_value > threshold
        elif op == ">=":
            matches = input_value >= threshold
        elif op == "<":
            matches = input_value < threshold
        elif op == "<=":
            matches = input_value <= threshold
        elif op == "==":
            matches = input_value == threshold
        elif op == "!=":
            matches = input_value != threshold
        else:
            matches = input_value >= threshold
        if matches:
            return entry.output_value
    raise ValueError(
        f"No matching curve condition found for input value: {js_number_str(input_value)}\n"
        "Suggestion: Add 'default : <value>' as last line to provide a fallback"
    )


def evaluate_with_fallback(
    input_value: object, curve_string: object, fallback_value: float
) -> float:
    """:func:`evaluate` that returns ``fallback_value`` on any error."""
    try:
        return evaluate(input_value, curve_string)
    except ValueError:
        return fallback_value
