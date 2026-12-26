from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import CostBreakdown, Route, UnservedDelivery
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.infrastructure.benchmarks.json_loader import load_hvrp_problem_from_json
from app.optimization.contracts import HVRPProblem

_BENCHMARK_JSON = (
    Path(__file__).resolve().parents[4] / "data" / "synthetic" / "hvrp-small-v1.json"
)


def _brl(value: str) -> Money:
    return Money(amount=Decimal(value), currency="BRL")


def _kg(value: str) -> Quantity:
    return Quantity(
        value=Decimal(value),
        unit="kg",
        dimension=CapacityDimension.MASS,
    )


def _reference_problem_with_optional_c2(penalty_c2: str) -> HVRPProblem:
    base = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    return HVRPProblem(
        depot=base.depot,
        vehicles=base.vehicles,
        deliveries=base.deliveries,
        mandatory_delivery_ids=frozenset({"C1", "C3", "C4", "C5"}),
        travel_matrix=base.travel_matrix,
        penalties={"C2": _brl(penalty_c2)},
    )


def test_calculate_route_distances_respects_directed_asymmetric_matrix() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    calculator = OperationalCostCalculator()

    forward_legs, forward_return, forward_total = calculator.calculate_route_distances(
        problem,
        ("C3", "C4", "C5"),
    )
    reverse_legs, reverse_return, reverse_total = calculator.calculate_route_distances(
        problem,
        ("C5", "C4", "C3"),
    )

    assert forward_legs == (Decimal(9), Decimal(3), Decimal(4))
    assert forward_return == Decimal(5)
    assert forward_total == Decimal(21)

    assert reverse_legs == (Decimal(5), Decimal(4), Decimal(5))
    assert reverse_return == Decimal(9)
    assert reverse_total == Decimal(23)


def test_calculate_route_cost_combines_fixed_and_variable_costs_exactly() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    calculator = OperationalCostCalculator()

    v1_cost = calculator.calculate_route_cost(problem, "V1", ("C3", "C4", "C5"))
    v2_cost = calculator.calculate_route_cost(problem, "V2", ("C1", "C2"))
    unused_cost = calculator.calculate_route_cost(problem, "V2", ())

    assert v1_cost == CostBreakdown(
        fixed_cost=_brl("100.00"),
        variable_cost=_brl("42.00"),
        penalty_cost=_brl("0.00"),
        total_cost=_brl("142.00"),
    )
    assert v2_cost == CostBreakdown(
        fixed_cost=_brl("60.00"),
        variable_cost=_brl("19.50"),
        penalty_cost=_brl("0.00"),
        total_cost=_brl("79.50"),
    )
    assert unused_cost.total_cost == Money(amount=Decimal(0), currency="BRL")


def test_calculate_route_cost_preserves_exact_decimal_precision() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100.5"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.005"),
                    variable_cost_per_distance=_brl("1.75"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("25.25")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), Decimal("12.345")),
                (Decimal("7.655"), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    calculator = OperationalCostCalculator()

    # Exact total distance: 12.345 + 7.655 = 20.000 km; variable: 20.000 * 1.75 = 35.000
    cost = calculator.calculate_route_cost(problem, "V1", ("C1",))
    assert cost.fixed_cost.amount == Decimal("10.005")
    assert cost.variable_cost.amount == Decimal("35.00000")
    assert cost.total_cost.amount == Decimal("45.00500")

    # Non-terminating-in-float product: 3.125 km * 1.33 = 4.15625
    problem_fractional = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("0.00"),
                    variable_cost_per_distance=_brl("1.33"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), Decimal("1.125")),
                (Decimal("2.000"), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    fractional_cost = calculator.calculate_route_cost(problem_fractional, "V1", ("C1",))
    assert fractional_cost.variable_cost.amount == Decimal("4.15625")
    assert fractional_cost.total_cost.amount == Decimal("4.15625")


def test_calculator_preserves_exact_values_beyond_28_significant_digits() -> None:
    # Distances, demands, variable multiplication, fixed cost, and penalties all
    # exceed Python's default 28-digit Decimal precision.
    large_int = "1" + "0" * 30
    rate = Decimal(12345678901234567890)
    leg_out = Decimal(98765432109876543210)
    leg_back = Decimal("0.25")
    # Exact distance = 98765432109876543210.25 (22 digits)
    # Exact variable = rate * distance (42 significant digits > 28)
    expected_distance = Decimal("98765432109876543210.25")
    expected_variable = Decimal("1219326311370217952240550220836572168872.50")
    fixed_cost = Decimal("0.05")
    expected_route_total = Decimal("1219326311370217952240550220836572168872.55")

    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("2" + "0" * 30),
                cost_profile=VehicleCostProfile(
                    fixed_cost=Money(amount=fixed_cost, currency="BRL"),
                    variable_cost_per_distance=Money(amount=rate, currency="BRL"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg(large_int)),
            Delivery(delivery_id="C2", demand=_kg("0.25")),
            Delivery(delivery_id="C3", demand=_kg("1")),
            Delivery(delivery_id="C4", demand=_kg("1")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2", "C3", "C4"),
            distances=(
                (Decimal(0), leg_out, Decimal(1), Decimal(1), Decimal(1)),
                (Decimal(1), Decimal(0), Decimal(0), Decimal(1), Decimal(1)),
                (leg_back, Decimal(1), Decimal(0), Decimal(1), Decimal(1)),
                (Decimal(1), Decimal(1), Decimal(1), Decimal(0), Decimal(1)),
                (Decimal(1), Decimal(1), Decimal(1), Decimal(1), Decimal(0)),
            ),
            distance_unit="km",
        ),
        penalties={
            "C3": _brl(large_int),
            "C4": _brl("0.01"),
        },
    )
    calculator = OperationalCostCalculator()

    route = calculator.build_route(problem, "V1", ("C1", "C2"))
    assert route.total_distance == expected_distance
    assert route.total_load == Decimal(large_int + ".25")
    assert route.stops[1].cumulative_load == Decimal(large_int + ".25")
    assert route.cost_breakdown.variable_cost.amount == expected_variable
    assert route.cost_breakdown.total_cost.amount == expected_route_total

    penalty_total = calculator.calculate_unserved_penalty_cost(problem, ("C3", "C4"))
    assert penalty_total.amount == Decimal(large_int + ".01")

    plan_cost = calculator.calculate_plan_cost(
        problem,
        routes=(route,),
        unserved_deliveries=(
            UnservedDelivery(
                delivery_id="C3", demand=Decimal(1), penalty=_brl(large_int)
            ),
            UnservedDelivery(delivery_id="C4", demand=Decimal(1), penalty=_brl("0.01")),
        ),
    )
    assert plan_cost.penalty_cost.amount == Decimal(large_int + ".01")
    assert plan_cost.total_cost.amount == Decimal(
        "1219326312370217952240550220836572168872.56"
    )


def test_calculator_fails_explicitly_when_exact_precision_cannot_be_guaranteed() -> (
    None
):
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.00"),
                    variable_cost_per_distance=_brl("1.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), Decimal("1E+1200")),
                (Decimal(1), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    calculator = OperationalCostCalculator()

    with pytest.raises(
        DomainValidationError, match="maximum supported exact precision"
    ):
        calculator.calculate_route_distances(problem, ("C1",))


def test_build_route_recalculates_cumulative_load_and_costs() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    calculator = OperationalCostCalculator()

    route = calculator.build_route(problem, "V1", ("C3", "C4", "C5"))

    assert route.vehicle_id == "V1"
    assert route.origin_depot_id == "D"
    assert route.destination_depot_id == "D"
    assert route.total_load == Decimal(340)
    assert route.total_distance == Decimal(21)
    assert route.cost_breakdown.total_cost == _brl("142.00")
    assert [
        (s.sequence_order, s.delivery_id, s.cumulative_load, s.leg_distance)
        for s in route.stops
    ] == [
        (1, "C3", Decimal(100), Decimal(9)),
        (2, "C4", Decimal(250), Decimal(3)),
        (3, "C5", Decimal(340), Decimal(4)),
    ]


def test_calculate_plan_cost_includes_optional_penalties_and_ignores_declared_costs() -> (
    None
):
    problem = _reference_problem_with_optional_c2("50.00")
    calculator = OperationalCostCalculator()

    true_route = calculator.build_route(problem, "V1", ("C1", "C3", "C4", "C5"))
    tampered_route = Route(
        vehicle_id=true_route.vehicle_id,
        origin_depot_id=true_route.origin_depot_id,
        destination_depot_id=true_route.destination_depot_id,
        stops=true_route.stops,
        total_distance=Decimal(999),
        total_load=true_route.total_load,
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("1.00"),
            variable_cost=_brl("1.00"),
        ),
    )
    tampered_unserved = UnservedDelivery(
        delivery_id="C2",
        demand=Decimal(180),
        penalty=_brl("0.00"),
    )

    recalculated = calculator.calculate_plan_cost(
        problem,
        routes=(tampered_route,),
        unserved_deliveries=(tampered_unserved,),
    )

    assert recalculated == CostBreakdown(
        fixed_cost=_brl("100.00"),
        variable_cost=_brl("46.00"),
        penalty_cost=_brl("50.00"),
        total_cost=_brl("196.00"),
    )


def test_calculate_unserved_penalty_cost_rejects_mandatory_or_duplicate_deliveries() -> (
    None
):
    problem = _reference_problem_with_optional_c2("50.00")
    calculator = OperationalCostCalculator()

    assert calculator.calculate_unserved_penalty_cost(problem, ("C2",)) == _brl("50.00")

    with pytest.raises(DomainValidationError, match="Mandatory delivery"):
        calculator.calculate_unserved_penalty_cost(problem, ("C1",))

    with pytest.raises(DomainValidationError, match="Duplicate"):
        calculator.calculate_unserved_penalty_cost(problem, ("C2", "C2"))

    with pytest.raises(DomainValidationError, match="Unknown"):
        calculator.calculate_unserved_penalty_cost(problem, ("C99",))


def test_calculate_plan_cost_supports_zero_vehicles_when_all_deliveries_optional() -> (
    None
):
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("50")),),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(5)), (Decimal(5), Decimal(0))),
        ),
        penalties={"C1": _brl("30.00")},
    )
    calculator = OperationalCostCalculator()

    cost = calculator.calculate_plan_cost(
        problem,
        routes=(),
        unserved_deliveries=(
            UnservedDelivery(
                delivery_id="C1",
                demand=Decimal(50),
                penalty=_brl("30.00"),
            ),
        ),
    )

    assert cost == CostBreakdown(
        fixed_cost=_brl("0.00"),
        variable_cost=_brl("0.00"),
        penalty_cost=_brl("30.00"),
        total_cost=_brl("30.00"),
    )


def test_calculator_rejects_invalid_boundary_types_with_domain_error() -> None:
    problem = _reference_problem_with_optional_c2("50.00")
    calculator = OperationalCostCalculator()

    with pytest.raises(DomainValidationError, match="HVRPProblem"):
        calculator.resolve_problem_currency("not-a-problem")  # pyright: ignore[reportArgumentType]

    for bad_seq in (None, 123, "C1", {"C1": 1}):
        with pytest.raises(DomainValidationError, match="stop_delivery_ids"):
            calculator.calculate_route_distances(problem, bad_seq)  # pyright: ignore[reportArgumentType]

        with pytest.raises(DomainValidationError, match="unserved_delivery_ids"):
            calculator.calculate_unserved_penalty_cost(problem, bad_seq)  # pyright: ignore[reportArgumentType]

        with pytest.raises(DomainValidationError, match="routes"):
            calculator.calculate_plan_cost(problem, bad_seq, ())  # pyright: ignore[reportArgumentType]

        with pytest.raises(DomainValidationError, match="unserved_deliveries"):
            calculator.calculate_plan_cost(problem, (), bad_seq)  # pyright: ignore[reportArgumentType]

    # Unhashable element inside sequence must raise DomainValidationError, not TypeError
    with pytest.raises(DomainValidationError, match="stop_delivery_ids"):
        calculator.calculate_route_distances(problem, [["C1"]])  # pyright: ignore[reportArgumentType]

    with pytest.raises(DomainValidationError, match="Route instance"):
        calculator.calculate_plan_cost(problem, ("not-a-route",), ())  # pyright: ignore[reportArgumentType]

def test_calculate_plan_cost_rejects_open_route() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    calculator = OperationalCostCalculator()
    closed_route = calculator.build_route(problem, "V1", ("C3", "C4", "C5"))
    open_route = Route(
        vehicle_id=closed_route.vehicle_id,
        origin_depot_id=closed_route.origin_depot_id,
        destination_depot_id=None,
        stops=closed_route.stops,
        total_distance=closed_route.total_distance,
        total_load=closed_route.total_load,
        cost_breakdown=closed_route.cost_breakdown,
    )

    with pytest.raises(DomainValidationError, match="Open route"):
        calculator.calculate_plan_cost(
            problem,
            routes=(open_route,),
            unserved_deliveries=(),
        )


def test_calculate_plan_cost_rejects_mismatched_origin_or_destination_depot() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    calculator = OperationalCostCalculator()
    valid_route = calculator.build_route(problem, "V1", ("C3", "C4", "C5"))

    wrong_origin = Route(
        vehicle_id=valid_route.vehicle_id,
        origin_depot_id="D_OTHER",
        destination_depot_id=valid_route.destination_depot_id,
        stops=valid_route.stops,
        total_distance=valid_route.total_distance,
        total_load=valid_route.total_load,
        cost_breakdown=valid_route.cost_breakdown,
    )
    wrong_destination = Route(
        vehicle_id=valid_route.vehicle_id,
        origin_depot_id=valid_route.origin_depot_id,
        destination_depot_id="D_OTHER",
        stops=valid_route.stops,
        total_distance=valid_route.total_distance,
        total_load=valid_route.total_load,
        cost_breakdown=valid_route.cost_breakdown,
    )

    with pytest.raises(DomainValidationError, match="starts at"):
        calculator.calculate_plan_cost(
            problem,
            routes=(wrong_origin,),
            unserved_deliveries=(),
        )

    with pytest.raises(DomainValidationError, match="ends at"):
        calculator.calculate_plan_cost(
            problem,
            routes=(wrong_destination,),
            unserved_deliveries=(),
        )


def test_calculate_plan_cost_rejects_duplicate_vehicle_routes() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    calculator = OperationalCostCalculator()
    route_a = calculator.build_route(problem, "V1", ("C3", "C4", "C5"))
    route_b = calculator.build_route(problem, "V1", ("C1", "C2"))

    with pytest.raises(DomainValidationError, match="more than one route"):
        calculator.calculate_plan_cost(
            problem,
            routes=(route_a, route_b),
            unserved_deliveries=(),
        )
