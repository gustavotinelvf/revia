from __future__ import annotations

from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.quantity import CapacityDimension, Quantity


@pytest.mark.parametrize(
    ("value", "unit", "dimension"),
    [
        (Decimal(500), "kg", CapacityDimension.MASS),
        (Decimal("12.75"), "L", CapacityDimension.VOLUME),
        (Decimal(10), "unit", CapacityDimension.UNIT_COUNT),
    ],
)
def test_quantity_valid_construction(
    value: Decimal,
    unit: str,
    dimension: CapacityDimension,
) -> None:
    quantity = Quantity(value=value, unit=unit, dimension=dimension)

    assert quantity.value == value
    assert quantity.unit == unit.strip().lower()
    assert quantity.dimension is dimension


def test_quantity_normalizes_unit_case_and_whitespace() -> None:
    q_upper = Quantity(
        value=Decimal(100), unit=" KG ", dimension=CapacityDimension.MASS
    )
    q_mixed = Quantity(value=Decimal(100), unit="Kg", dimension=CapacityDimension.MASS)
    q_lower = Quantity(value=Decimal(100), unit="kg", dimension=CapacityDimension.MASS)

    assert q_upper.unit == "kg"
    assert q_upper == q_mixed == q_lower


@pytest.mark.parametrize(
    "invalid_value",
    [
        Decimal(0),
        Decimal("-0"),
        Decimal("-0.01"),
        Decimal(-100),
    ],
)
def test_quantity_rejects_non_positive_values(invalid_value: Decimal) -> None:
    with pytest.raises(DomainValidationError, match="strictly positive"):
        Quantity(value=invalid_value, unit="kg", dimension=CapacityDimension.MASS)


@pytest.mark.parametrize(
    "non_finite_value",
    [
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_quantity_rejects_non_finite_decimal(non_finite_value: Decimal) -> None:
    with pytest.raises(DomainValidationError, match="finite Decimal"):
        Quantity(value=non_finite_value, unit="kg", dimension=CapacityDimension.MASS)


@pytest.mark.parametrize("invalid_value", [100, 100.5, "100", None, True])
def test_quantity_rejects_non_decimal_runtime_value(invalid_value: object) -> None:
    with pytest.raises(DomainValidationError, match="finite Decimal"):
        Quantity(
            value=invalid_value,  # pyright: ignore[reportArgumentType]
            unit="kg",
            dimension=CapacityDimension.MASS,
        )


@pytest.mark.parametrize("invalid_unit", ["", "   ", 123, None])
def test_quantity_rejects_invalid_unit(invalid_unit: object) -> None:
    with pytest.raises(DomainValidationError, match="non-empty string"):
        Quantity(
            value=Decimal(50),
            unit=invalid_unit,  # pyright: ignore[reportArgumentType]
            dimension=CapacityDimension.MASS,
        )


@pytest.mark.parametrize("invalid_dimension", ["MASS", "mass", 1, None])
def test_quantity_rejects_invalid_runtime_dimension(invalid_dimension: object) -> None:
    with pytest.raises(DomainValidationError, match="CapacityDimension"):
        Quantity(
            value=Decimal(50),
            unit="kg",
            dimension=invalid_dimension,  # pyright: ignore[reportArgumentType]
        )


def test_quantity_is_immutable() -> None:
    quantity = Quantity(value=Decimal(120), unit="kg", dimension=CapacityDimension.MASS)

    with pytest.raises(FrozenInstanceError):
        quantity.value = Decimal(200)  # pyright: ignore[reportAttributeAccessIssue]