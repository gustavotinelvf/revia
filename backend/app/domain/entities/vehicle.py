from __future__ import annotations

from dataclasses import dataclass

from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import VehicleCostProfile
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
class Vehicle:
    """Heterogeneous fleet resource with individual capacity and cost profile."""

    vehicle_id: str
    capacity: Quantity
    cost_profile: VehicleCostProfile
    label: str | None = None
    license_plate: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "vehicle_id", _ensure_non_empty_str(self.vehicle_id, "vehicle_id")
        )
        object.__setattr__(
            self, "label", _ensure_optional_non_empty_str(self.label, "Vehicle label")
        )
        object.__setattr__(
            self,
            "license_plate",
            _ensure_optional_non_empty_str(self.license_plate, "Vehicle license_plate"),
        )