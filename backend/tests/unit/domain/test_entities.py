from __future__ import annotations

from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity


def _sample_quantity(value: int = 100) -> Quantity:
    return Quantity(value=Decimal(value), unit="kg", dimension=CapacityDimension.MASS)


def _sample_cost_profile() -> VehicleCostProfile:
    return VehicleCostProfile(
        fixed_cost=Money(amount=Decimal("100.00"), currency="BRL"),
        variable_cost_per_distance=Money(amount=Decimal("2.00"), currency="BRL"),
    )


# --- Depot ---


def test_depot_valid_construction_and_stripping() -> None:
    depot = Depot(depot_id=" D ", name=" Main Depot ")

    assert depot.depot_id == "D"
    assert depot.name == "Main Depot"


def test_depot_allows_none_name() -> None:
    depot = Depot(depot_id="D")

    assert depot.depot_id == "D"
    assert depot.name is None


@pytest.mark.parametrize("invalid_id", ["", "   ", 123, None])
def test_depot_rejects_invalid_depot_id(invalid_id: object) -> None:
    with pytest.raises(DomainValidationError, match="non-empty string"):
        Depot(depot_id=invalid_id)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("invalid_name", ["", "   ", 123])
def test_depot_rejects_invalid_optional_name(invalid_name: object) -> None:
    with pytest.raises(DomainValidationError, match="Depot name"):
        Depot(depot_id="D", name=invalid_name)  # pyright: ignore[reportArgumentType]


def test_depot_is_immutable() -> None:
    depot = Depot(depot_id="D")

    with pytest.raises(FrozenInstanceError):
        depot.depot_id = "D2"  # pyright: ignore[reportAttributeAccessIssue]


# --- Vehicle ---


def test_vehicle_valid_construction_and_stripping() -> None:
    capacity = _sample_quantity(500)
    cost_profile = _sample_cost_profile()

    vehicle = Vehicle(
        vehicle_id=" V1 ",
        capacity=capacity,
        cost_profile=cost_profile,
        label=" Truck A ",
        license_plate=" ABC-1234 ",
    )

    assert vehicle.vehicle_id == "V1"
    assert vehicle.capacity == capacity
    assert vehicle.cost_profile == cost_profile
    assert vehicle.label == "Truck A"
    assert vehicle.license_plate == "ABC-1234"


def test_vehicle_allows_none_optional_fields() -> None:
    vehicle = Vehicle(
        vehicle_id="V1",
        capacity=_sample_quantity(500),
        cost_profile=_sample_cost_profile(),
    )

    assert vehicle.label is None
    assert vehicle.license_plate is None


@pytest.mark.parametrize("invalid_id", ["", "   ", 123, None])
def test_vehicle_rejects_invalid_vehicle_id(invalid_id: object) -> None:
    with pytest.raises(DomainValidationError, match="non-empty string"):
        Vehicle(
            vehicle_id=invalid_id,  # pyright: ignore[reportArgumentType]
            capacity=_sample_quantity(500),
            cost_profile=_sample_cost_profile(),
        )


@pytest.mark.parametrize("invalid_label", ["", "   ", 123])
def test_vehicle_rejects_invalid_optional_label(invalid_label: object) -> None:
    with pytest.raises(DomainValidationError, match="Vehicle label"):
        Vehicle(
            vehicle_id="V1",
            capacity=_sample_quantity(500),
            cost_profile=_sample_cost_profile(),
            label=invalid_label,  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize("invalid_plate", ["", "   ", 123])
def test_vehicle_rejects_invalid_optional_license_plate(invalid_plate: object) -> None:
    with pytest.raises(DomainValidationError, match="Vehicle license_plate"):
        Vehicle(
            vehicle_id="V1",
            capacity=_sample_quantity(500),
            cost_profile=_sample_cost_profile(),
            license_plate=invalid_plate,  # pyright: ignore[reportArgumentType]
        )


def test_vehicle_is_immutable() -> None:
    vehicle = Vehicle(
        vehicle_id="V1",
        capacity=_sample_quantity(500),
        cost_profile=_sample_cost_profile(),
    )

    with pytest.raises(FrozenInstanceError):
        vehicle.vehicle_id = "V2"  # pyright: ignore[reportAttributeAccessIssue]


# --- Delivery ---


def test_delivery_valid_construction_and_stripping() -> None:
    demand = _sample_quantity(120)

    delivery = Delivery(
        delivery_id=" C1 ",
        demand=demand,
        reference_code=" ORDER-001 ",
    )

    assert delivery.delivery_id == "C1"
    assert delivery.demand == demand
    assert delivery.reference_code == "ORDER-001"


def test_delivery_allows_none_reference_code() -> None:
    delivery = Delivery(delivery_id="C1", demand=_sample_quantity(120))

    assert delivery.reference_code is None


@pytest.mark.parametrize("invalid_id", ["", "   ", 123, None])
def test_delivery_rejects_invalid_delivery_id(invalid_id: object) -> None:
    with pytest.raises(DomainValidationError, match="non-empty string"):
        Delivery(
            delivery_id=invalid_id,  # pyright: ignore[reportArgumentType]
            demand=_sample_quantity(120),
        )


@pytest.mark.parametrize("invalid_ref", ["", "   ", 123])
def test_delivery_rejects_invalid_optional_reference_code(invalid_ref: object) -> None:
    with pytest.raises(DomainValidationError, match="Delivery reference_code"):
        Delivery(
            delivery_id="C1",
            demand=_sample_quantity(120),
            reference_code=invalid_ref,  # pyright: ignore[reportArgumentType]
        )


def test_delivery_is_immutable() -> None:
    delivery = Delivery(delivery_id="C1", demand=_sample_quantity(120))

    with pytest.raises(FrozenInstanceError):
        delivery.delivery_id = "C2"  # pyright: ignore[reportAttributeAccessIssue]