from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.domain.exact_decimal import exact_add, exact_mul
from app.domain.exceptions import DomainValidationError


def _ensure_finite_decimal(value: object, field_name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    return value


def _ensure_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


@dataclass(frozen=True, slots=True)
class Money:
    """Non-negative monetary value represented with exact decimal precision."""

    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        validated_amount = _ensure_finite_decimal(self.amount, "Money amount")
        if validated_amount < Decimal(0):
            raise DomainValidationError("Money amount must be non-negative (>= 0).")
        validated_currency = _ensure_non_empty_str(
            self.currency, "Money currency"
        ).upper()
        object.__setattr__(self, "currency", validated_currency)


@dataclass(frozen=True, slots=True)
class VehicleCostProfile:
    """Vehicle-specific fixed and distance-proportional operational cost structure."""

    fixed_cost: Money
    variable_cost_per_distance: Money
    distance_unit: str = "km"

    def __post_init__(self) -> None:
        if self.fixed_cost.currency != self.variable_cost_per_distance.currency:
            raise DomainValidationError(
                "fixed_cost and variable_cost_per_distance must share the same currency."
            )
        validated_unit = _ensure_non_empty_str(
            self.distance_unit, "distance_unit"
        ).lower()
        object.__setattr__(self, "distance_unit", validated_unit)

    @property
    def currency(self) -> str:
        return self.fixed_cost.currency

    def calculate_route_cost(self, distance: Decimal) -> Money:
        """Compute total vehicle route cost: f_k + c_k * distance."""
        validated_distance = _ensure_finite_decimal(distance, "Route distance")
        if validated_distance < Decimal(0):
            raise DomainValidationError(
                "Route distance must be a finite, non-negative Decimal."
            )
        variable_cost = exact_mul(
            self.variable_cost_per_distance.amount,
            validated_distance,
        )
        total = exact_add(self.fixed_cost.amount, variable_cost)
        return Money(amount=total, currency=self.currency)
