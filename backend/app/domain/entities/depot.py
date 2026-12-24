from __future__ import annotations

from dataclasses import dataclass

from app.domain.exceptions import DomainValidationError


def _ensure_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _ensure_optional_non_empty_str(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(
            f"{field_name}, when provided, must be a non-empty string."
        )
    return value.strip()


@dataclass(frozen=True, slots=True)
class Depot:
    """Single depot serving as route origin and return point in the HVRP model."""

    depot_id: str
    name: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "depot_id", _ensure_non_empty_str(self.depot_id, "depot_id")
        )
        object.__setattr__(
            self, "name", _ensure_optional_non_empty_str(self.name, "Depot name")
        )