from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.services.solution_validator import SolutionValidator
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import (
    CostBreakdown,
    OptimizationResult,
    OptimizationStatus,
    Route,
    RouteStop,
    UnservedDelivery,
)
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.infrastructure.benchmarks.json_loader import (
    load_benchmark_reference_from_json,
    load_hvrp_problem_from_json,
)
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


def _reference_route_v1() -> Route:
    # Independently constructed from hvrp-small-v1.json & hvrp-model.md §14.1:
    # V1: D -> C3 (9) -> C4 (3) -> C5 (4) -> D (5) = 21 km
    # Load: 100 + 150 + 90 = 340 kg; Cost: 100.00 + 21 * 2.00 = 142.00
    return Route(
        vehicle_id="V1",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C3", Decimal(100), Decimal(100), Decimal(9)),
            RouteStop(2, "C4", Decimal(150), Decimal(250), Decimal(3)),
            RouteStop(3, "C5", Decimal(90), Decimal(340), Decimal(4)),
        ),
        total_distance=Decimal(21),
        total_load=Decimal(340),
        cost_breakdown=CostBreakdown(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("42.00"),
            penalty_cost=_brl("0.00"),
            total_cost=_brl("142.00"),
        ),
    )


def _reference_route_v2_forward() -> Route:
    # V2 Optimum A: D -> C1 (4) -> C2 (3) -> D (6) = 13 km
    # Load: 120 + 180 = 300 kg; Cost: 60.00 + 13 * 1.50 = 79.50
    return Route(
        vehicle_id="V2",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C1", Decimal(120), Decimal(120), Decimal(4)),
            RouteStop(2, "C2", Decimal(180), Decimal(300), Decimal(3)),
        ),
        total_distance=Decimal(13),
        total_load=Decimal(300),
        cost_breakdown=CostBreakdown(
            fixed_cost=_brl("60.00"),
            variable_cost=_brl("19.50"),
            penalty_cost=_brl("0.00"),
            total_cost=_brl("79.50"),
        ),
    )


def _reference_route_v2_reversed() -> Route:
    # V2 Optimum B: D -> C2 (6) -> C1 (3) -> D (4) = 13 km
    # Load: 180 + 120 = 300 kg; Cost: 60.00 + 13 * 1.50 = 79.50
    return Route(
        vehicle_id="V2",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C2", Decimal(180), Decimal(180), Decimal(6)),
            RouteStop(2, "C1", Decimal(120), Decimal(300), Decimal(3)),
        ),
        total_distance=Decimal(13),
        total_load=Decimal(300),
        cost_breakdown=CostBreakdown(
            fixed_cost=_brl("60.00"),
            variable_cost=_brl("19.50"),
            penalty_cost=_brl("0.00"),
            total_cost=_brl("79.50"),
        ),
    )


def _reference_route_v1_without_c2() -> Route:
    # Independently derived from hvrp-model.md §15.2:
    # V1: D -> C1 (4) -> C3 (7) -> C4 (3) -> C5 (4) -> D (5) = 23 km
    # Load: 120 + 100 + 150 + 90 = 460 kg; Cost: 100.00 + 23 * 2.00 = 146.00
    return Route(
        vehicle_id="V1",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C1", Decimal(120), Decimal(120), Decimal(4)),
            RouteStop(2, "C3", Decimal(100), Decimal(220), Decimal(7)),
            RouteStop(3, "C4", Decimal(150), Decimal(370), Decimal(3)),
            RouteStop(4, "C5", Decimal(90), Decimal(460), Decimal(4)),
        ),
        total_distance=Decimal(23),
        total_load=Decimal(460),
        cost_breakdown=CostBreakdown(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("46.00"),
            penalty_cost=_brl("0.00"),
            total_cost=_brl("146.00"),
        ),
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


def test_validator_accepts_independently_constructed_benchmark_optima() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    reference = load_benchmark_reference_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    optimum_a = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(_reference_route_v1(), _reference_route_v2_forward()),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown(
            fixed_cost=reference.fixed_cost,
            variable_cost=reference.variable_cost,
            penalty_cost=_brl("0.00"),
            total_cost=reference.objective_cost,
        ),
        total_distance=reference.total_distance,
        total_load=reference.total_load,
    )
    optimum_b = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(_reference_route_v1(), _reference_route_v2_reversed()),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown(
            fixed_cost=reference.fixed_cost,
            variable_cost=reference.variable_cost,
            penalty_cost=_brl("0.00"),
            total_cost=reference.objective_cost,
        ),
        total_distance=reference.total_distance,
        total_load=reference.total_load,
    )

    report_a = validator.validate(problem, optimum_a)
    report_b = validator.validate(problem, optimum_b)

    assert report_a.is_valid is True
    assert report_a.violations == ()
    assert report_b.is_valid is True
    assert report_b.violations == ()


def test_validator_detects_exceeded_vehicle_capacity() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    # V1: D -> C4 (8) -> C5 (4) -> D (5) = 17 km, load 240 kg, cost 100 + 34 = 134.00
    route_v1 = Route(
        vehicle_id="V1",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C4", Decimal(150), Decimal(150), Decimal(8)),
            RouteStop(2, "C5", Decimal(90), Decimal(240), Decimal(4)),
        ),
        total_distance=Decimal(17),
        total_load=Decimal(240),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("34.00"),
        ),
    )
    # V2 capacity is 300 kg; D -> C1 (4) -> C2 (3) -> C3 (4) -> D (9) = 20 km, load 400 kg
    route_v2 = Route(
        vehicle_id="V2",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C1", Decimal(120), Decimal(120), Decimal(4)),
            RouteStop(2, "C2", Decimal(180), Decimal(300), Decimal(3)),
            RouteStop(3, "C3", Decimal(100), Decimal(400), Decimal(4)),
        ),
        total_distance=Decimal(20),
        total_load=Decimal(400),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("60.00"),
            variable_cost=_brl("30.00"),
        ),
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1, route_v2),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("64.00"),
        ),
        total_distance=Decimal(37),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert report.violation_codes == frozenset({"VEHICLE_CAPACITY_EXCEEDED"})


def test_validator_detects_mandatory_delivery_left_unserved() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    route_v1 = _reference_route_v1_without_c2()
    unserved_c2 = UnservedDelivery(delivery_id="C2", demand=Decimal(180))
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1,),
        unserved_deliveries=(unserved_c2,),
        cost_breakdown=route_v1.cost_breakdown,
        total_distance=route_v1.total_distance,
        total_load=route_v1.total_load,
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "MANDATORY_DELIVERY_UNSERVED" in report.violation_codes


def test_validator_detects_silently_missing_mandatory_delivery() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    route_v1 = _reference_route_v1_without_c2()
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1,),
        unserved_deliveries=(),
        cost_breakdown=route_v1.cost_breakdown,
        total_distance=route_v1.total_distance,
        total_load=route_v1.total_load,
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "MANDATORY_DELIVERY_MISSING" in report.violation_codes


def test_validator_detects_duplicate_delivery_across_routes() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    # C3 served by both V1 and V2:
    # V2: D -> C1 (4) -> C3 (7) -> D (9) = 20 km, load 220 kg, cost 60 + 30 = 90.00
    route_v1 = _reference_route_v1()
    route_v2 = Route(
        vehicle_id="V2",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C1", Decimal(120), Decimal(120), Decimal(4)),
            RouteStop(2, "C3", Decimal(100), Decimal(220), Decimal(7)),
        ),
        total_distance=Decimal(20),
        total_load=Decimal(220),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("60.00"),
            variable_cost=_brl("30.00"),
        ),
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1, route_v2),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("72.00"),
        ),
        total_distance=Decimal(41),
        total_load=Decimal(560),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "DUPLICATE_SERVED_DELIVERY" in report.violation_codes


def test_validator_detects_delivery_both_served_and_unserved() -> None:
    problem = _reference_problem_with_optional_c2("50.00")
    validator = SolutionValidator()

    route_v1 = _reference_route_v1()
    route_v2 = _reference_route_v2_forward()
    unserved_c2 = UnservedDelivery(
        delivery_id="C2",
        demand=Decimal(180),
        penalty=_brl("50.00"),
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1, route_v2),
        unserved_deliveries=(unserved_c2,),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("61.50"),
            penalty_cost=_brl("50.00"),
        ),
        total_distance=Decimal(34),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "DELIVERY_BOTH_SERVED_AND_UNSERVED" in report.violation_codes


def test_validator_detects_route_without_depot_return() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    route_v1 = _reference_route_v1()
    route_v2_closed = _reference_route_v2_forward()
    route_v2_open = Route(
        vehicle_id=route_v2_closed.vehicle_id,
        origin_depot_id=route_v2_closed.origin_depot_id,
        destination_depot_id=None,
        stops=route_v2_closed.stops,
        total_distance=Decimal(7),
        total_load=route_v2_closed.total_load,
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("60.00"),
            variable_cost=_brl("10.50"),
        ),
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1, route_v2_open),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("52.50"),
        ),
        total_distance=Decimal(28),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "ROUTE_MISSING_DEPOT_RETURN" in report.violation_codes


def test_validator_detects_wrong_destination_depot() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    route_v1 = _reference_route_v1()
    route_v2 = _reference_route_v2_forward()
    wrong_end_v2 = Route(
        vehicle_id=route_v2.vehicle_id,
        origin_depot_id="D",
        destination_depot_id="D_OTHER",
        stops=route_v2.stops,
        total_distance=route_v2.total_distance,
        total_load=route_v2.total_load,
        cost_breakdown=route_v2.cost_breakdown,
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1, wrong_end_v2),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("61.50"),
        ),
        total_distance=Decimal(34),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "INVALID_DESTINATION_DEPOT" in report.violation_codes


def test_validator_enforces_directed_asymmetric_matrix() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    # Reversing V1 to D -> C5 (5) -> C4 (4) -> C3 (5) -> D (9) = 23 km, cost 146.00
    valid_reversed_v1 = Route(
        vehicle_id="V1",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C5", Decimal(90), Decimal(90), Decimal(5)),
            RouteStop(2, "C4", Decimal(150), Decimal(240), Decimal(4)),
            RouteStop(3, "C3", Decimal(100), Decimal(340), Decimal(5)),
        ),
        total_distance=Decimal(23),
        total_load=Decimal(340),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("46.00"),
        ),
    )
    route_v2 = _reference_route_v2_forward()
    valid_reversed_result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(valid_reversed_v1, route_v2),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("65.50"),
        ),
        total_distance=Decimal(36),
        total_load=Decimal(640),
    )
    assert validator.validate(problem, valid_reversed_result).is_valid is True

    # Falsely using symmetric distance d(C3, C4)=3 instead of d(C4, C3)=5 must fail
    wrong_leg_stops = (
        RouteStop(1, "C5", Decimal(90), Decimal(90), Decimal(5)),
        RouteStop(2, "C4", Decimal(150), Decimal(240), Decimal(4)),
        RouteStop(3, "C3", Decimal(100), Decimal(340), Decimal(3)),
    )
    wrong_v1 = Route(
        vehicle_id="V1",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=wrong_leg_stops,
        total_distance=Decimal(21),
        total_load=Decimal(340),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("42.00"),
        ),
    )
    wrong_result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(wrong_v1, route_v2),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("61.50"),
        ),
        total_distance=Decimal(34),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, wrong_result)

    assert report.is_valid is False
    assert {
        "LEG_DISTANCE_MISMATCH",
        "ROUTE_DISTANCE_MISMATCH",
        "ROUTE_COST_MISMATCH",
        "PLAN_DISTANCE_MISMATCH",
        "PLAN_COST_MISMATCH",
    }.issubset(report.violation_codes)


def test_validator_accepts_optional_unserved_delivery_with_exact_penalty() -> None:
    problem = _reference_problem_with_optional_c2("50.00")
    validator = SolutionValidator()

    route_v1 = _reference_route_v1_without_c2()
    unserved_c2 = UnservedDelivery(
        delivery_id="C2",
        demand=Decimal(180),
        penalty=_brl("50.00"),
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1,),
        unserved_deliveries=(unserved_c2,),
        cost_breakdown=CostBreakdown(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("46.00"),
            penalty_cost=_brl("50.00"),
            total_cost=_brl("196.00"),
        ),
        total_distance=Decimal(23),
        total_load=Decimal(460),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is True
    assert report.violations == ()


def test_validator_detects_wrong_optional_delivery_penalty() -> None:
    problem = _reference_problem_with_optional_c2("50.00")
    validator = SolutionValidator()

    route_v1 = _reference_route_v1_without_c2()
    wrong_unserved = UnservedDelivery(
        delivery_id="C2",
        demand=Decimal(180),
        penalty=_brl("25.00"),
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1,),
        unserved_deliveries=(wrong_unserved,),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("46.00"),
            penalty_cost=_brl("25.00"),
        ),
        total_distance=Decimal(23),
        total_load=Decimal(460),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "UNSERVED_PENALTY_MISMATCH" in report.violation_codes
    assert "PLAN_COST_MISMATCH" in report.violation_codes


def test_validator_detects_fixed_and_variable_route_cost_divergence() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    route_v1 = _reference_route_v1()
    route_v2 = _reference_route_v2_forward()

    tampered_v1 = Route(
        vehicle_id=route_v1.vehicle_id,
        origin_depot_id=route_v1.origin_depot_id,
        destination_depot_id=route_v1.destination_depot_id,
        stops=route_v1.stops,
        total_distance=route_v1.total_distance,
        total_load=route_v1.total_load,
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("0.00"),
            variable_cost=_brl("40.00"),
        ),
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(tampered_v1, route_v2),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("60.00"),
            variable_cost=_brl("59.50"),
        ),
        total_distance=Decimal(34),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "ROUTE_COST_MISMATCH" in report.violation_codes
    assert "PLAN_COST_MISMATCH" in report.violation_codes


def test_validator_detects_plan_cost_divergence_even_when_routes_are_valid() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    tampered = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(_reference_route_v1(), _reference_route_v2_forward()),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("60.00"),
        ),
        total_distance=Decimal(34),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, tampered)

    assert report.is_valid is False
    assert report.violation_codes == frozenset({"PLAN_COST_MISMATCH"})


def test_validator_detects_cumulative_load_and_sequence_errors() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    route_v1 = _reference_route_v1()
    route_v2 = _reference_route_v2_forward()

    # Simulate copying an inflated MTZ potential L_ik (200, 350, 500) instead of physical load
    bad_stops = (
        RouteStop(1, "C3", Decimal(100), Decimal(200), Decimal(9)),
        RouteStop(3, "C4", Decimal(150), Decimal(350), Decimal(3)),
        RouteStop(3, "C5", Decimal(90), Decimal(500), Decimal(4)),
    )
    tampered_v1 = Route(
        vehicle_id=route_v1.vehicle_id,
        origin_depot_id=route_v1.origin_depot_id,
        destination_depot_id=route_v1.destination_depot_id,
        stops=bad_stops,
        total_distance=route_v1.total_distance,
        total_load=route_v1.total_load,
        cost_breakdown=route_v1.cost_breakdown,
    )
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(tampered_v1, route_v2),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("160.00"),
            variable_cost=_brl("61.50"),
        ),
        total_distance=Decimal(34),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert "CUMULATIVE_LOAD_MISMATCH" in report.violation_codes
    assert "INVALID_STOP_SEQUENCE" in report.violation_codes


def test_validator_catches_silent_rounding_beyond_28_significant_digits() -> None:
    large = "1" + "0" * 30
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("2" + "0" * 30),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("0.00"),
                    variable_cost_per_distance=_brl("1.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg(large)),
            Delivery(delivery_id="C2", demand=_kg("0.25")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2"),
            distances=(
                (Decimal(0), Decimal(large), Decimal(1)),
                (Decimal(1), Decimal(0), Decimal("0.01")),
                (Decimal("0.02"), Decimal(1), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    validator = SolutionValidator()

    exact_distance = Decimal(large + ".03")
    exact_load = Decimal(large + ".25")
    exact_route = Route(
        vehicle_id="V1",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C1", Decimal(large), Decimal(large), Decimal(large)),
            RouteStop(2, "C2", Decimal("0.25"), exact_load, Decimal("0.01")),
        ),
        total_distance=exact_distance,
        total_load=exact_load,
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("0.00"),
            variable_cost=Money(amount=exact_distance, currency="BRL"),
        ),
    )
    exact_result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(exact_route,),
        unserved_deliveries=(),
        cost_breakdown=exact_route.cost_breakdown,
        total_distance=exact_distance,
        total_load=exact_load,
    )
    assert validator.validate(problem, exact_result).is_valid is True

    # Rounded totals (as if computed under default 28-digit Decimal context) must fail
    rounded_value = Decimal(large)
    rounded_route = Route(
        vehicle_id="V1",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C1", Decimal(large), Decimal(large), Decimal(large)),
            RouteStop(2, "C2", Decimal("0.25"), rounded_value, Decimal("0.01")),
        ),
        total_distance=rounded_value,
        total_load=rounded_value,
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("0.00"),
            variable_cost=Money(amount=rounded_value, currency="BRL"),
        ),
    )
    rounded_result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(rounded_route,),
        unserved_deliveries=(),
        cost_breakdown=rounded_route.cost_breakdown,
        total_distance=rounded_value,
        total_load=rounded_value,
    )
    report = validator.validate(problem, rounded_result)

    assert report.is_valid is False
    assert {
        "CUMULATIVE_LOAD_MISMATCH",
        "ROUTE_LOAD_MISMATCH",
        "ROUTE_DISTANCE_MISMATCH",
        "ROUTE_COST_MISMATCH",
        "PLAN_DISTANCE_MISMATCH",
        "PLAN_LOAD_MISMATCH",
        "PLAN_COST_MISMATCH",
    }.issubset(report.violation_codes)


def test_validator_rejects_non_feasible_status_and_handles_zero_vehicle_all_optional() -> (
    None
):
    problem_mandatory = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    infeasible_report = validator.validate(
        problem_mandatory,
        OptimizationResult(status=OptimizationStatus.INFEASIBLE),
    )
    assert infeasible_report.is_valid is False
    assert infeasible_report.violation_codes == frozenset({"NON_FEASIBLE_STATUS"})

    problem_zero_vehicles = HVRPProblem(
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
    all_unserved = OptimizationResult(
        status=OptimizationStatus.OPTIMAL,
        routes=(),
        unserved_deliveries=(
            UnservedDelivery(
                delivery_id="C1",
                demand=Decimal(50),
                penalty=_brl("30.00"),
            ),
        ),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("0.00"),
            variable_cost=_brl("0.00"),
            penalty_cost=_brl("30.00"),
        ),
        total_distance=Decimal(0),
        total_load=Decimal(0),
    )

    report = validator.validate(problem_zero_vehicles, all_unserved)
    assert report.is_valid is True


def test_validator_rejects_invalid_boundary_types_with_domain_error() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()
    result = OptimizationResult(status=OptimizationStatus.INFEASIBLE)

    with pytest.raises(DomainValidationError, match="OperationalCostCalculator"):
        SolutionValidator(cost_calculator="bad")  # pyright: ignore[reportArgumentType]

    with pytest.raises(DomainValidationError, match="HVRPProblem"):
        validator.validate("bad-problem", result)  # pyright: ignore[reportArgumentType]

    with pytest.raises(DomainValidationError, match="OptimizationResult"):
        validator.validate(problem, "bad-result")  # pyright: ignore[reportArgumentType]

def test_validator_detects_duplicate_vehicle_route_without_secondary_plan_mismatches() -> (
    None
):
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    # V1 is assigned two distinct closed routes covering all five deliveries:
    # Route 1: D -> C3 -> C4 -> C5 -> D = 21 km, 340 kg, cost 100.00 + 42.00 = 142.00
    # Route 2: D -> C1 -> C2 -> D = 13 km, 300 kg, cost 100.00 + 26.00 = 126.00
    route_v1_a = _reference_route_v1()
    route_v1_b = Route(
        vehicle_id="V1",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C1", Decimal(120), Decimal(120), Decimal(4)),
            RouteStop(2, "C2", Decimal(180), Decimal(300), Decimal(3)),
        ),
        total_distance=Decimal(13),
        total_load=Decimal(300),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("26.00"),
        ),
    )
    # Declare plan aggregates that would conflict if duplicated routes were summed
    # (e.g., charging V1 fixed cost only once and reporting different plan totals).
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v1_a, route_v1_b),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("68.00"),
        ),
        total_distance=Decimal(999),
        total_load=Decimal(999),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert report.violation_codes == frozenset({"DUPLICATE_VEHICLE_ROUTE"})


def test_validator_preserves_primary_violations_when_vehicle_route_is_duplicated() -> (
    None
):
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    validator = SolutionValidator()

    # V2 (capacity 300 kg) is duplicated across two routes; the first route also
    # exceeds capacity (340 kg > 300 kg) and declares an incorrect route cost.
    route_v2_overloaded = Route(
        vehicle_id="V2",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(
            RouteStop(1, "C3", Decimal(100), Decimal(100), Decimal(9)),
            RouteStop(2, "C4", Decimal(150), Decimal(250), Decimal(3)),
            RouteStop(3, "C5", Decimal(90), Decimal(340), Decimal(4)),
        ),
        total_distance=Decimal(21),
        total_load=Decimal(340),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("60.00"),
            variable_cost=_brl("10.00"),
        ),
    )
    route_v2_valid = _reference_route_v2_forward()
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(route_v2_overloaded, route_v2_valid),
        unserved_deliveries=(),
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("60.00"),
            variable_cost=_brl("29.50"),
        ),
        total_distance=Decimal(34),
        total_load=Decimal(640),
    )

    report = validator.validate(problem, result)

    assert report.is_valid is False
    assert report.violation_codes == frozenset(
        {
            "DUPLICATE_VEHICLE_ROUTE",
            "VEHICLE_CAPACITY_EXCEEDED",
            "ROUTE_COST_MISMATCH",
        }
    )
