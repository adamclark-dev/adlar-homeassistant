"""Port of lib/shared/adaptive/building-model-blocking.ts (transient blocking reasons, v3.4.3)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

TRANSIENT_BLOCKING_KEYS: frozenset[str] = frozenset(
    {
        "building_model.blocked_no_cop",
        "building_model.blocked_defrost",
        "building_model.blocked_dhw_active",
        "building_model.blocked_dhw_mode",
        "building_model.blocked_aux_heating",
    }
)

# Consecutive blocked cycles (5 min each) before a transient reason is shown: 30 min
TRANSIENT_BLOCK_CYCLES = 6


def is_transient_blocking_key(key: str | None) -> bool:
    """Return True when the blocking reason is part of normal operation."""
    return key is not None and key in TRANSIENT_BLOCKING_KEYS


def should_show_blocked(diagnostics: Mapping[str, Any]) -> bool:
    """Whether insights show the blocked status instead of an insight.

    ``diagnostics`` holds ``blockingReason``, ``blockingReasonKey``, ``blockingStreak`` and
    ``sampleCount`` (TS ``BlockingDiagnostics``).
    """
    reason = diagnostics.get("blockingReason")
    if not reason:
        return False
    if reason == f"Collecting initial samples ({diagnostics.get('sampleCount')}/10)":
        return False
    if not is_transient_blocking_key(diagnostics.get("blockingReasonKey")):
        return True
    return bool((diagnostics.get("blockingStreak") or 0) >= TRANSIENT_BLOCK_CYCLES)
