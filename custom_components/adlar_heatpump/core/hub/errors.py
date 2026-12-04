"""Heating hub validation error (new in 0.6.0, no TypeScript original)."""

from __future__ import annotations


class HubValidationError(ValueError):
    """Invalid hub configuration input."""

    def __init__(self, field_name: str, message: str) -> None:
        """Store the field and a readable message."""
        super().__init__(f"{field_name}: {message}")
        self.field = field_name
