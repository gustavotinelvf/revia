from __future__ import annotations

from dataclasses import FrozenInstanceError
from decimal import Decimal, localcontext

import pytest

from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money, VehicleCostProfile


@pytest.mark.parametrize(
    ("amount", "raw_currency", "expected_currency"),
    [
        (Decimal(0), "brl", "BRL"),
        (Decimal("100.00"), " brl ", "BRL"),
        (Decimal("19.50"), "Usd", "USD"),
    ],
)
def test_money_valid_construction_and_currency_normalization(
    amount: Decimal,
    raw_currency: str,
    expected_currency: str,
) -> None:
    money = Money(amount=amount, currency=raw_currency)

    assert money.amount == amount
    assert money.currency == expected_currency


@pytest.mark.parametrize("invalid_amount", [Decimal("-0.01"), Decimal(-10)])
def test_money_rejects_negative_amount(invalid_amount: Decimal) -> None:
    with pytest.raises(DomainValidationError, match="non-negative"):
        Money(amount=invalid_amount, currency="BRL")


@pytest.mark.parametrize(
    "non_finite_amount",
    [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")],
)
def test_money_rejects_non_finite_amount(non_finite_amount: Decimal) -> None:
    with pytest.raises(DomainValidationError, match="finite Decimal"):
        Money(amount=non_finite_amount, currency="BRL")


@pytest.mark.parametrize("invalid_amount", [100, 100.5, "100.00", None, False])
def test_money_rejects_non_decimal_runtime_amount(invalid_amount: object) -> None:
    with pytest.raises(DomainValidationError, match="finite Decimal"):
        Money(
            amount=invalid_amount,  # pyright: ignore[reportArgumentType]
            currency="BRL",
        )


@pytest.mark.parametrize("invalid_currency", ["", "   ", 123, None])
def test_money_rejects_invalid_currency(invalid_currency: object) -> None:
    with pytest.raises(DomainValidationError, match="non-empty string"):
        Money(
            amount=Decimal(10),
            currency=invalid_currency,  # pyright: ignore[reportArgumentType]
        )


def test_money_is_immutable() -> None:
    money = Money(amount=Decimal("60.00"), currency="BRL")

    with pytest.raises(FrozenInstanceError):
        money.amount = Decimal("80.00")  # pyright: ignore[reportAttributeAccessIssue]


def test_vehicle_cost_profile_valid_construction_and_unit_normalization() -> None:
    profile = VehicleCostProfile(
        fixed_cost=Money(amount=Decimal("100.00"), currency="brl"),
        variable_cost_per_distance=Money(amount=Decimal("2.00"), currency="BRL"),
        distance_unit=" KM ",
    )

    assert profile.currency == "BRL"
    assert profile.distance_unit == "km"


def test_vehicle_cost_profile_rejects_mismatched_currencies() -> None:
    with pytest.raises(DomainValidationError, match="same currency"):
        VehicleCostProfile(
            fixed_cost=Money(amount=Decimal("100.00"), currency="BRL"),
            variable_cost_per_distance=Money(amount=Decimal("2.00"), currency="USD"),
        )


@pytest.mark.parametrize("invalid_unit", ["", "   ", 10, None])
def test_vehicle_cost_profile_rejects_invalid_distance_unit(
    invalid_unit: object,
) -> None:
    with pytest.raises(DomainValidationError, match="non-empty string"):
        VehicleCostProfile(
            fixed_cost=Money(amount=Decimal("100.00"), currency="BRL"),
            variable_cost_per_distance=Money(amount=Decimal("2.00"), currency="BRL"),
            distance_unit=invalid_unit,  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize(
    ("fixed", "per_km", "distance", "expected"),
    [
        (Decimal("100.00"), Decimal("2.00"), Decimal(21), Decimal("142.00")),
        (Decimal("60.00"), Decimal("1.50"), Decimal(13), Decimal("79.50")),
        (Decimal("60.00"), Decimal("1.50"), Decimal(0), Decimal("60.00")),
        (Decimal("0.00"), Decimal("1.25"), Decimal("3.2"), Decimal("4.000")),
    ],
)
def test_vehicle_cost_profile_calculates_exact_route_cost(
    fixed: Decimal,
    per_km: Decimal,
    distance: Decimal,
    expected: Decimal,
) -> None:
    profile = VehicleCostProfile(
        fixed_cost=Money(amount=fixed, currency="BRL"),
        variable_cost_per_distance=Money(amount=per_km, currency="BRL"),
    )

    result = profile.calculate_route_cost(distance)

    assert result == Money(amount=expected, currency="BRL")


@pytest.mark.parametrize(
    "invalid_distance",
    [Decimal(-1), Decimal("NaN"), Decimal("Infinity"), 10, 10.5, None],
)
def test_vehicle_cost_profile_rejects_invalid_route_distance(
    invalid_distance: object,
) -> None:
    profile = VehicleCostProfile(
        fixed_cost=Money(amount=Decimal("100.00"), currency="BRL"),
        variable_cost_per_distance=Money(amount=Decimal("2.00"), currency="BRL"),
    )

    with pytest.raises(DomainValidationError):
        profile.calculate_route_cost(
            invalid_distance  # pyright: ignore[reportArgumentType]
        )


def test_vehicle_cost_profile_is_immutable() -> None:
    profile = VehicleCostProfile(
        fixed_cost=Money(amount=Decimal("100.00"), currency="BRL"),
        variable_cost_per_distance=Money(amount=Decimal("2.00"), currency="BRL"),
    )

    with pytest.raises(FrozenInstanceError):
        profile.distance_unit = "m"  # pyright: ignore[reportAttributeAccessIssue]

def test_vehicle_cost_profile_preserves_exact_cost_beyond_28_digits() -> None:
    # Exact product has 42 significant digits (> default 28-digit Decimal prec):
    # 12345678901234567890 * 98765432109876543210.25 + 0.05
    # = 1219326311370217952240550220836572168872.55
    profile = VehicleCostProfile(
        fixed_cost=Money(amount=Decimal("0.05"), currency="BRL"),
        variable_cost_per_distance=Money(
            amount=Decimal(12345678901234567890),
            currency="BRL",
        ),
    )
    distance = Decimal("98765432109876543210.25")
    expected = Money(
        amount=Decimal("1219326311370217952240550220836572168872.55"),
        currency="BRL",
    )

    assert profile.calculate_route_cost(distance) == expected

    with localcontext() as ctx:
        ctx.prec = 6
        assert profile.calculate_route_cost(distance) == expected


def test_vehicle_cost_profile_fails_explicitly_when_exact_precision_exceeded() -> None:
    profile_add_limit = VehicleCostProfile(
        fixed_cost=Money(amount=Decimal("1E+1200"), currency="BRL"),
        variable_cost_per_distance=Money(amount=Decimal("1.00"), currency="BRL"),
    )
    with pytest.raises(
        DomainValidationError,
        match="maximum supported exact precision",
    ):
        profile_add_limit.calculate_route_cost(Decimal(1))

    profile_mul_limit = VehicleCostProfile(
        fixed_cost=Money(amount=Decimal("0.00"), currency="BRL"),
        variable_cost_per_distance=Money(amount=Decimal("9" * 600), currency="BRL"),
    )
    with pytest.raises(
        DomainValidationError,
        match="maximum supported exact precision",
    ):
        profile_mul_limit.calculate_route_cost(Decimal("9" * 600))