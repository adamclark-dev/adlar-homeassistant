"""Port of lib/shared/utils/cop-method-display.ts (display text for the COP method sensor)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final

Translate = Callable[[str], str | None]
"""Returns the translation of a key, or the key itself / None when missing (Homey ``__``)."""

CONFIDENCE_INDICATOR: Final = {"high": "🟢", "medium": "🟡", "low": "🔴"}


def _tr(translate: Translate, key: str, fallback: str) -> str:
    translated = translate(key)
    return translated if translated and translated != key else fallback


def format_cop_method_display(
    *,
    cop: float,
    method: str,
    confidence: str,
    is_outlier: bool,
    diagnostic_info: dict[str, Any] | None,
    translate: Translate,
) -> str:
    """Format a COP result for display, e.g. ``"Direct Thermisch 🟢"``."""
    if method == "idle_mode":
        return _tr(translate, "cop_method.idle_mode", "Compressor off")

    method_text = _tr(translate, f"cop_method.{method}", method)

    if is_outlier:
        return f"{method_text} ⚠ {_tr(translate, 'cop_method.outlier', 'Outlier')}"

    issue_key = (diagnostic_info or {}).get("primaryIssue")
    if issue_key:
        issue = _tr(translate, f"cop_diagnostics.{issue_key}", str(issue_key))
        return f"{method_text} {issue} {CONFIDENCE_INDICATOR['low']}"

    level = confidence if cop > 0 else "low"
    return f"{method_text} {CONFIDENCE_INDICATOR.get(level, CONFIDENCE_INDICATOR['low'])}"


def format_cop_method_disabled(translate: Translate) -> str:
    """Display text when COP calculation is switched off."""
    return _tr(translate, "cop_method.disabled", "Disabled")
