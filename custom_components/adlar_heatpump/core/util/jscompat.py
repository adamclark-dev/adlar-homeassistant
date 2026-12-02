"""JavaScript-compatible helpers so the ports reproduce the original TypeScript results exactly.

The TypeScript sources rely on JS semantics that differ from Python: ``Math.round`` rounds halves
towards +infinity (Python's ``round`` is banker's rounding), ``Math.min``/``Math.max`` propagate
NaN, ``Number#toFixed`` rounds half away from zero on the exact binary value, ``String(number)``
uses the shortest round-trip digits without a trailing ``.0``, and ``parseInt``/``parseFloat``
accept a numeric prefix. Keeping them in one module lets the ports stay line-by-line faithful.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
import math
import re
from typing import Any

# ---------------------------------------------------------------------------
# Math
# ---------------------------------------------------------------------------


def js_round(value: float) -> float:
    """Round like JavaScript ``Math.round``: halves go towards +infinity."""
    if not math.isfinite(value):
        return value
    return float(math.floor(value + 0.5))


def js_round_to(value: float, decimals: int) -> float:
    """Equivalent of ``Math.round(value * 10**decimals) / 10**decimals``."""
    factor: float = 10**decimals
    return js_round(value * factor) / factor


def js_min(*values: float) -> float:
    """``Math.min``: NaN when any argument is NaN."""
    if any(math.isnan(v) for v in values):
        return math.nan
    return min(values)


def js_max(*values: float) -> float:
    """``Math.max``: NaN when any argument is NaN."""
    if any(math.isnan(v) for v in values):
        return math.nan
    return max(values)


def js_clamp(value: float, limit: float) -> float:
    """``Math.max(-limit, Math.min(limit, value))`` with JS NaN propagation."""
    return js_max(-limit, js_min(limit, value))


def js_or_zero(value: float | None) -> float:
    """``value || 0``: None, 0 and NaN become 0."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 0
    return value if value else 0


def is_js_number(value: object) -> bool:
    """``typeof value === 'number'`` (booleans excluded)."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def js_truthy(value: Any) -> bool:
    """JavaScript truthiness for the value types used by the ported code."""
    if value is None:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    return bool(value)


# ---------------------------------------------------------------------------
# Number formatting
# ---------------------------------------------------------------------------


def js_to_fixed(value: float, digits: int = 0) -> str:
    """Equivalent of ``value.toFixed(digits)``.

    JS rounds the exact binary value of the double half away from zero
    (``(2.5).toFixed(0) == "3"``, ``(1.005).toFixed(2) == "1.00"`` because 1.005 is stored as
    1.00499999...). Negative values format as ``"-" + toFixed(abs)`` (so ``(-0.001).toFixed(2)``
    is ``"-0.00"``), while ``-0`` has no sign. Python's ``format`` rounds half to even.
    """
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if abs(value) >= 1e21:
        return js_number_str(value)
    sign = "-" if value < 0 else ""
    with localcontext() as ctx:
        ctx.prec = 400  # exact: a double has at most ~770 significant digits, 1e21 caps ints
        quantum = Decimal(1).scaleb(-digits)
        rounded = Decimal(abs(float(value))).quantize(quantum, rounding=ROUND_HALF_UP)
    return sign + format(rounded, "f")


def js_fixed_number(value: float, digits: int) -> float:
    """``Number(value.toFixed(digits))``."""
    text = js_to_fixed(value, digits)
    if text == "NaN":
        return math.nan
    result = float(text)
    return 0.0 if result == 0 else result


def js_number_str(value: float) -> str:
    """Equivalent of ``String(value)`` for a JS number (ECMAScript ``Number::toString``)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    value = float(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    digits, n = _shortest_digits(abs(value))
    # value = 0.d1d2...dk × 10^n
    k = len(digits)
    if k <= n <= 21:
        return sign + digits + "0" * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * (-n) + digits
    e = n - 1
    exp_text = f"e+{e}" if e >= 0 else f"e-{-e}"
    if k == 1:
        return sign + digits + exp_text
    return sign + digits[0] + "." + digits[1:] + exp_text


def _shortest_digits(value: float) -> tuple[str, int]:
    """Shortest round-trip digits of a positive float and n such that value = 0.digits × 10^n."""
    _, digit_tuple, exponent = Decimal(repr(value)).as_tuple()
    assert isinstance(exponent, int)
    digits = "".join(str(d) for d in digit_tuple)
    stripped = digits.rstrip("0")
    exponent += len(digits) - len(stripped)
    digits = stripped.lstrip("0") or "0"
    return digits, exponent + len(digits)


def js_template_value(value: Any) -> str:
    """Format a value as a JS template literal would (numbers via ``String(number)``)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return js_number_str(float(value))
    return str(value)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_PARSE_INT_RE = re.compile(r"^\s*([+-]?\d+)")
_FLOAT_PREFIX = re.compile(r"[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)")


def js_parse_int(text: str) -> float:
    """``parseInt(text, 10)``: leading integer digits or NaN."""
    match = _PARSE_INT_RE.match(text)
    if match is None:
        return math.nan
    return int(match.group(1))


def js_parse_float(text: object) -> float:
    """``parseFloat``: longest numeric prefix after leading whitespace, else NaN."""
    match = _FLOAT_PREFIX.match(str(text).lstrip())
    if not match:
        return math.nan
    token = match.group(0)
    if token.endswith("Infinity"):
        return -math.inf if token.startswith("-") else math.inf
    return float(token)


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------


def iso_from_ms(ms: float) -> str:
    """Return ``new Date(ms).toISOString()``."""
    whole = math.trunc(ms)  # Date's TimeClip truncates fractional milliseconds
    moment = datetime.fromtimestamp(whole // 1000, tz=UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{whole % 1000:03d}Z"


def hour_floor_ms(ms: float) -> float:
    """``d.setMinutes(0, 0, 0)`` in a UTC process: start of the (UTC) hour in epoch ms."""
    return ms - (ms % 3_600_000)
