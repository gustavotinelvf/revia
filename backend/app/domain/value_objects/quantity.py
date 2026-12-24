from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from app.domain.exceptions import DomainValidationError


class CapacityDimension(StrEnum):
    """Supported physical capacity dimensions for a planning scenario."""

    MASS = "MASS"
    VOLUME = "VOLUME"
    UNIT_COUNT = "UNIT_COUNT"


def _ensure_finite_decimal(value: object, field_name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    return value


def _ensure_capacity_dimension(value: object) -> CapacityDimension:
    if not isinstance(value, CapacityDimension):
        raise DomainValidationError(
            "Quantity dimension must be a valid CapacityDimension."
        )
    return value


def _ensure_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


@dataclass(frozen=True, slots=True)
class Quantity:
    """Strictly positive capacity or demand measure tied to a physical dimension."""

    value: Decimal
    unit: str
    dimension: CapacityDimension

    def __post_init__(self) -> None:
        validated_value = _ensure_finite_decimal(self.value, "Quantity value")
        if validated_value <= Decimal(0):
            raise DomainValidationError("Quantity value must be strictly positive (> 0).")
        validated_unit = _ensure_non_empty_str(self.unit, "Quantity unit").lower()
        _ensure_capacity_dimension(self.dimension)
        object.__setattr__(self, "unit", validated_unit)