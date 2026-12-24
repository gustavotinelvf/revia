from __future__ import annotations

from dataclasses import dataclass

from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.quantity import Quantity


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
class Delivery:
    """Delivery request with unique identity and strictly positive demand."""

    delivery_id: str
    demand: Quantity
    reference_code: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "delivery_id", _ensure_non_empty_str(self.delivery_id, "delivery_id")
        )
        object.__setattr__(
            self,
            "reference_code",
            _ensure_optional_non_empty_str(self.reference_code, "Delivery reference_code"),
        )