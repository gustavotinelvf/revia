from __future__ import annotations

from dataclasses import FrozenInstanceError
from decimal import Decimal
from types import MappingProxyType

import pytest

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.optimization.contracts import HVRPProblem


def _make_vehicle(
    vehicle_id: str,
    capacity: int,
    *,
    unit: str = "kg",
    dimension: CapacityDimension = CapacityDimension.MASS,
    fixed: str = "100.00",
    per_km: str = "2.00",
    currency: str = "BRL",
    distance_unit: str = "km",
) -> Vehicle:
    return Vehicle(
        vehicle_id=vehicle_id,
        capacity=Quantity(value=Decimal(capacity), unit=unit, dimension=dimension),
        cost_profile=VehicleCostProfile(
            fixed_cost=Money(amount=Decimal(fixed), currency=currency),
            variable_cost_per_distance=Money(amount=Decimal(per_km), currency=currency),
            distance_unit=distance_unit,
        ),
    )


def _make_delivery(
    delivery_id: str,
    demand: int,
    *,
    unit: str = "kg",
    dimension: CapacityDimension = CapacityDimension.MASS,
) -> Delivery:
    return Delivery(
        delivery_id=delivery_id,
        demand=Quantity(value=Decimal(demand), unit=unit, dimension=dimension),
    )


def _make_matrix(
    location_ids: list[str] | None = None,
    *,
    distance_unit: str = "km",
) -> TravelMatrix:
    ids = location_ids if location_ids is not None else ["D", "C1", "C2"]
    size = len(ids)
    distances = [
        [Decimal(0) if i == j else Decimal(i + j + 1) for j in range(size)]
        for i in range(size)
    ]
    return TravelMatrix.from_sequences(
        location_ids=ids,
        distances=distances,
        distance_unit=distance_unit,
    )


def test_hvrp_problem_valid_all_mandatory_and_derived_properties() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            _make_vehicle("V1", 500, fixed="100.00", per_km="2.00"),
            _make_vehicle("V2", 300, fixed="60.00", per_km="1.50"),
        ),
        deliveries=(
            _make_delivery("C1", 120),
            _make_delivery("C2", 180),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=_make_matrix(["D", "C1", "C2"]),
    )

    assert problem.all_deliveries_mandatory is True
    assert problem.optional_delivery_ids == frozenset()
    assert problem.penalties == {}
    assert problem.capacity_dimension is CapacityDimension.MASS
    assert problem.capacity_unit == "kg"
    assert problem.total_demand == Decimal(300)
    assert problem.total_mandatory_demand == Decimal(300)
    assert problem.total_available_capacity == Decimal(800)


def test_hvrp_problem_valid_mixed_mandatory_and_optional_deliveries() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_make_vehicle("V1", 500),),
        deliveries=(
            _make_delivery("C1", 120),
            _make_delivery("C2", 180),
        ),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_make_matrix(["D", "C1", "C2"]),
        penalties={"C2": Money(amount=Decimal("75.50"), currency="BRL")},
    )

    assert problem.all_deliveries_mandatory is False
    assert problem.optional_delivery_ids == frozenset({"C2"})
    assert problem.total_demand == Decimal(300)
    assert problem.total_mandatory_demand == Decimal(120)
    assert problem.penalties["C2"] == Money(amount=Decimal("75.50"), currency="BRL")


def test_hvrp_problem_empty_mandatory_set_requires_explicit_penalties() -> None:
    with pytest.raises(DomainValidationError, match="require explicit penalties"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(_make_delivery("C1", 120), _make_delivery("C2", 180)),
            mandatory_delivery_ids=frozenset(),
            travel_matrix=_make_matrix(["D", "C1", "C2"]),
        )


def test_hvrp_problem_all_optional_with_empty_fleet_checks_penalty_currency() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(_make_delivery("C1", 120), _make_delivery("C2", 180)),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=_make_matrix(["D", "C1", "C2"]),
        penalties={
            "C1": Money(amount=Decimal(0), currency="BRL"),
            "C2": Money(amount=Decimal("50.00"), currency="BRL"),
        },
    )

    assert problem.all_deliveries_mandatory is False
    assert problem.total_mandatory_demand == Decimal(0)
    assert problem.total_available_capacity == Decimal(0)


def test_hvrp_problem_accepts_structurally_valid_infeasible_instances() -> None:
    # Mandatory demand with zero available vehicles
    no_vehicles = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(_make_delivery("C1", 120),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_make_matrix(["D", "C1"]),
    )
    assert no_vehicles.total_available_capacity == Decimal(0)
    assert no_vehicles.total_mandatory_demand == Decimal(120)

    # Mandatory delivery exceeds every available vehicle capacity
    overloaded = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_make_vehicle("V1", 100),),
        deliveries=(_make_delivery("C1", 250),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_make_matrix(["D", "C1"]),
    )
    assert overloaded.total_mandatory_demand > overloaded.total_available_capacity


def test_hvrp_problem_rejects_empty_deliveries() -> None:
    with pytest.raises(DomainValidationError, match="at least one delivery"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(),
            mandatory_delivery_ids=frozenset(),
            travel_matrix=_make_matrix(["D"]),
        )


def test_hvrp_problem_rejects_duplicate_vehicle_ids() -> None:
    with pytest.raises(DomainValidationError, match="Duplicate vehicle_id"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500), _make_vehicle("V1", 300)),
            deliveries=(_make_delivery("C1", 120),),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"]),
        )


def test_hvrp_problem_rejects_duplicate_delivery_ids() -> None:
    with pytest.raises(DomainValidationError, match="Duplicate delivery_id"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(_make_delivery("C1", 120), _make_delivery("C1", 80)),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"]),
        )


def test_hvrp_problem_rejects_delivery_id_colliding_with_depot_id() -> None:
    with pytest.raises(DomainValidationError, match="collide with depot_id"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(_make_delivery("D", 120),),
            mandatory_delivery_ids=frozenset({"D"}),
            travel_matrix=_make_matrix(["D"]),
        )


def test_hvrp_problem_rejects_mismatched_delivery_dimensions_or_units() -> None:
    with pytest.raises(DomainValidationError, match="All deliveries"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(
                _make_delivery("C1", 120, unit="kg", dimension=CapacityDimension.MASS),
                _make_delivery("C2", 10, unit="l", dimension=CapacityDimension.VOLUME),
            ),
            mandatory_delivery_ids=frozenset({"C1", "C2"}),
            travel_matrix=_make_matrix(["D", "C1", "C2"]),
        )

    with pytest.raises(DomainValidationError, match="All deliveries"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(
                _make_delivery("C1", 120, unit="kg"),
                _make_delivery("C2", 1000, unit="g"),
            ),
            mandatory_delivery_ids=frozenset({"C1", "C2"}),
            travel_matrix=_make_matrix(["D", "C1", "C2"]),
        )


def test_hvrp_problem_rejects_mismatched_vehicle_capacity_dimension_or_unit() -> None:
    with pytest.raises(DomainValidationError, match="All vehicles"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(
                _make_vehicle("V1", 500, unit="l", dimension=CapacityDimension.VOLUME),
            ),
            deliveries=(_make_delivery("C1", 120, unit="kg"),),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"]),
        )

    with pytest.raises(DomainValidationError, match="All vehicles"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500, unit="g"),),
            deliveries=(_make_delivery("C1", 120, unit="kg"),),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"]),
        )


def test_hvrp_problem_accepts_case_normalized_units() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_make_vehicle("V1", 500, unit=" KG ", distance_unit=" KM "),),
        deliveries=(_make_delivery("C1", 120, unit="kg"),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_make_matrix(["D", "C1"], distance_unit="km"),
    )

    assert problem.capacity_unit == "kg"


def test_hvrp_problem_rejects_mismatched_distance_unit() -> None:
    with pytest.raises(DomainValidationError, match="distance_unit"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500, distance_unit="m"),),
            deliveries=(_make_delivery("C1", 120),),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"], distance_unit="km"),
        )


def test_hvrp_problem_rejects_mismatched_currencies() -> None:
    with pytest.raises(DomainValidationError, match="same currency"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(
                _make_vehicle("V1", 500, currency="BRL"),
                _make_vehicle("V2", 300, currency="USD"),
            ),
            deliveries=(_make_delivery("C1", 120),),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"]),
        )

    with pytest.raises(DomainValidationError, match="same currency"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500, currency="BRL"),),
            deliveries=(_make_delivery("C1", 120),),
            mandatory_delivery_ids=frozenset(),
            travel_matrix=_make_matrix(["D", "C1"]),
            penalties={"C1": Money(amount=Decimal("50.00"), currency="USD")},
        )

    with pytest.raises(DomainValidationError, match="same currency"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(),
            deliveries=(_make_delivery("C1", 120), _make_delivery("C2", 180)),
            mandatory_delivery_ids=frozenset(),
            travel_matrix=_make_matrix(["D", "C1", "C2"]),
            penalties={
                "C1": Money(amount=Decimal("50.00"), currency="BRL"),
                "C2": Money(amount=Decimal("50.00"), currency="USD"),
            },
        )


def test_hvrp_problem_rejects_unknown_mandatory_id() -> None:
    with pytest.raises(DomainValidationError, match="unknown delivery IDs"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(_make_delivery("C1", 120),),
            mandatory_delivery_ids=frozenset({"C1", "C99"}),
            travel_matrix=_make_matrix(["D", "C1"]),
        )


def test_hvrp_problem_rejects_penalty_for_unknown_or_mandatory_delivery() -> None:
    with pytest.raises(DomainValidationError, match="unknown delivery_id"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(_make_delivery("C1", 120),),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"]),
            penalties={"C99": Money(amount=Decimal("10.00"), currency="BRL")},
        )

    with pytest.raises(DomainValidationError, match="must not define"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(_make_delivery("C1", 120),),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"]),
            penalties={"C1": Money(amount=Decimal("10.00"), currency="BRL")},
        )


def test_hvrp_problem_validates_travel_matrix_coverage_and_allows_superset() -> None:
    with pytest.raises(DomainValidationError, match="missing required"):
        HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(_make_delivery("C1", 120), _make_delivery("C2", 180)),
            mandatory_delivery_ids=frozenset({"C1", "C2"}),
            travel_matrix=_make_matrix(["D", "C1"]),
        )

    with pytest.raises(DomainValidationError, match="missing required"):
        HVRPProblem(
            depot=Depot(depot_id="D_MISSING"),
            vehicles=(_make_vehicle("V1", 500),),
            deliveries=(_make_delivery("C1", 120),),
            mandatory_delivery_ids=frozenset({"C1"}),
            travel_matrix=_make_matrix(["D", "C1"]),
        )

    superset_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_make_vehicle("V1", 500),),
        deliveries=(_make_delivery("C1", 120),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_make_matrix(["D", "C1", "C2", "C3"]),
    )
    assert superset_problem.travel_matrix.contains_location("C3") is True


def test_hvrp_problem_defensively_copies_inputs_and_is_immutable() -> None:
    vehicles_list = [_make_vehicle("V1", 500)]
    deliveries_list = [_make_delivery("C1", 120), _make_delivery("C2", 180)]
    mandatory_set = {"C1"}
    penalties_dict = {"C2": Money(amount=Decimal("75.50"), currency="BRL")}

    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=vehicles_list,  # pyright: ignore[reportArgumentType]
        deliveries=deliveries_list,  # pyright: ignore[reportArgumentType]
        mandatory_delivery_ids=mandatory_set,  # pyright: ignore[reportArgumentType]
        travel_matrix=_make_matrix(["D", "C1", "C2"]),
        penalties=penalties_dict,
    )

    vehicles_list.append(_make_vehicle("V2", 300))
    deliveries_list.append(_make_delivery("C3", 100))
    mandatory_set.add("C2")
    penalties_dict["C2"] = Money(amount=Decimal("999.00"), currency="BRL")

    assert len(problem.vehicles) == 1
    assert len(problem.deliveries) == 2
    assert problem.mandatory_delivery_ids == frozenset({"C1"})
    assert problem.penalties["C2"] == Money(amount=Decimal("75.50"), currency="BRL")
    assert isinstance(problem.penalties, MappingProxyType)

    replacement = Money(amount=Decimal("1.00"), currency="BRL")
    with pytest.raises(TypeError):
        problem.penalties["C2"] = replacement  # pyright: ignore[reportIndexIssue]

    with pytest.raises(FrozenInstanceError):
        problem.depot = Depot(depot_id="D2")  # pyright: ignore[reportAttributeAccessIssue]