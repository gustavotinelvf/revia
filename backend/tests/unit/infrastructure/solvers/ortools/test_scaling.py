from __future__ import annotations

from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.infrastructure.benchmarks.json_loader import load_hvrp_problem_from_json
from app.infrastructure.solvers.ortools.scaling import (
    SAFE_INT64_MAX,
    scale_hvrp_problem,
)
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError

_BENCHMARK_JSON = (
    Path(__file__).resolve().parents[6] / "data" / "synthetic" / "hvrp-small-v1.json"
)


def _brl(value: str) -> Money:
    return Money(amount=Decimal(value), currency="BRL")


def _kg(value: str) -> Quantity:
    return Quantity(
        value=Decimal(value),
        unit="kg",
        dimension=CapacityDimension.MASS,
    )


def test_scale_hvrp_problem_matches_reference_benchmark_exactly() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)

    scaled = scale_hvrp_problem(problem)

    assert scaled.node_ids == ("D", "C1", "C2", "C3", "C4", "C5")
    assert scaled.capacity_scale == 0
    assert scaled.cost_scale == 1
    assert scaled.demands == (0, 120, 180, 100, 150, 90)
    assert scaled.vehicle_capacities == (500, 300)
    assert scaled.total_scaled_demand == 640
    assert scaled.fixed_costs == (1000, 600)
    assert scaled.optional_penalties == ()

    # Directed asymmetry preserved: d(C3, C4)=3 vs d(C4, C3)=5
    # V1 rate=2.00 -> scaled (x10): 3*20=60 vs 5*20=100
    # V2 rate=1.50 -> scaled (x10): 3*15=45 vs 5*15=75
    assert scaled.arc_costs[0][3][4] == 60
    assert scaled.arc_costs[0][4][3] == 100
    assert scaled.arc_costs[1][3][4] == 45
    assert scaled.arc_costs[1][4][3] == 75
    assert scaled.objective_upper_bound <= SAFE_INT64_MAX


def test_scale_hvrp_problem_is_independent_of_ambient_decimal_context() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("1234567.500"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("1234567.0050"),
                    variable_cost_per_distance=_brl("1.3300"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("123456.2500")),
            Delivery(delivery_id="C2", demand=_kg("0.125")),
        ),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2"),
            distances=(
                (Decimal(0), Decimal("1.125"), Decimal("2.000")),
                (Decimal("2.500"), Decimal(0), Decimal("0.500")),
                (Decimal("3.000"), Decimal("4.000"), Decimal(0)),
            ),
            distance_unit="km",
        ),
        penalties={"C2": _brl("0.00")},
    )

    with localcontext() as ctx:
        ctx.prec = 2
        scaled = scale_hvrp_problem(problem)

    # Capacities have up to 3 effective decimal places (.125)
    assert scaled.capacity_scale == 3
    assert scaled.demands == (0, 123_456_250, 125)
    assert scaled.vehicle_capacities == (1_234_567_500,)
    assert scaled.total_scaled_demand == 123_456_375

    # Variable arc D -> C1: 1.33 * 1.125 = 1.49625 (5 effective decimal places)
    assert scaled.cost_scale == 5
    assert scaled.fixed_costs == (123_456_700_500,)
    assert scaled.arc_costs[0][0][1] == 149_625
    assert scaled.arc_costs[0][1][0] == 332_500
    assert scaled.optional_penalties == ((2, 0),)


def test_scale_hvrp_problem_handles_trailing_zeros_and_negative_zero_penalties() -> (
    None
):
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100.000"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.0000"),
                    variable_cost_per_distance=_brl("2.500"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("20.00")),),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), Decimal("4.00")),
                (Decimal("6.00"), Decimal(0)),
            ),
        ),
        penalties={"C1": Money(amount=Decimal("-0.00"), currency="BRL")},
    )

    scaled = scale_hvrp_problem(problem)

    assert scaled.capacity_scale == 0
    assert scaled.cost_scale == 0
    assert scaled.demands == (0, 20)
    assert scaled.vehicle_capacities == (100,)
    assert scaled.fixed_costs == (10,)
    assert scaled.arc_costs[0][0][1] == 10
    assert scaled.arc_costs[0][1][0] == 15
    assert scaled.optional_penalties == ((1, 0),)


def test_scale_hvrp_problem_accepts_exact_safe_int64_max_and_rejects_above() -> None:
    # Exact boundary: total_scaled_demand == SAFE_INT64_MAX and objective_upper_bound == SAFE_INT64_MAX
    exact_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg(str(SAFE_INT64_MAX)),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl(str(SAFE_INT64_MAX - 2)),
                    variable_cost_per_distance=_brl("1"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg(str(SAFE_INT64_MAX))),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(1)), (Decimal(1), Decimal(0))),
        ),
    )

    scaled = scale_hvrp_problem(exact_problem)
    assert scaled.total_scaled_demand == SAFE_INT64_MAX
    assert scaled.objective_upper_bound == SAFE_INT64_MAX

    # Exceeding objective_upper_bound by 1 must raise SolverExecutionError
    over_objective = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl(str(SAFE_INT64_MAX - 1)),
                    variable_cost_per_distance=_brl("1"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(1)), (Decimal(1), Decimal(0))),
        ),
    )
    with pytest.raises(SolverExecutionError, match="SAFE_INT64_MAX"):
        scale_hvrp_problem(over_objective)


def test_scale_hvrp_problem_rejects_capacity_sum_and_huge_exponent_overflow() -> None:
    over_capacity_sum = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg(str(SAFE_INT64_MAX)),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10"),
                    variable_cost_per_distance=_brl("1"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg(str(SAFE_INT64_MAX // 2 + 1))),
            Delivery(delivery_id="C2", demand=_kg(str(SAFE_INT64_MAX // 2 + 1))),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2"),
            distances=(
                (Decimal(0), Decimal(1), Decimal(1)),
                (Decimal(1), Decimal(0), Decimal(1)),
                (Decimal(1), Decimal(1), Decimal(0)),
            ),
        ),
    )
    with pytest.raises(SolverExecutionError, match="SAFE_INT64_MAX"):
        scale_hvrp_problem(over_capacity_sum)

    huge_exponent_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("1E+1000000"),
                    variable_cost_per_distance=_brl("1"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(1)), (Decimal(1), Decimal(0))),
        ),
    )
    with pytest.raises(SolverExecutionError, match="SAFE_INT64_MAX"):
        scale_hvrp_problem(huge_exponent_problem)


def test_scale_hvrp_problem_rejects_excessive_significant_digits() -> None:
    many_digits_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("1." + "2" * 20),
                    variable_cost_per_distance=_brl("1"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(1)), (Decimal(1), Decimal(0))),
        ),
    )

    with pytest.raises(SolverExecutionError, match="SAFE_INT64_MAX"):
        scale_hvrp_problem(many_digits_problem)


@pytest.mark.parametrize("invalid_problem", ["not-a-problem", None, 123, {}])
def test_scale_hvrp_problem_rejects_invalid_problem_type(
    invalid_problem: object,
) -> None:
    with pytest.raises(DomainValidationError, match="HVRPProblem"):
        scale_hvrp_problem(invalid_problem)  # pyright: ignore[reportArgumentType]


def test_scale_hvrp_problem_skips_distance_conversion_when_fleet_is_empty() -> None:
    long_distance = Decimal("1." + "3" * 70)
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("10")),
            Delivery(delivery_id="C2", demand=_kg("20")),
        ),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2"),
            distances=(
                (Decimal(0), long_distance, Decimal(2)),
                (Decimal(3), Decimal(0), long_distance),
                (Decimal(4), Decimal(5), Decimal(0)),
            ),
        ),
        penalties={"C1": _brl("12.50"), "C2": _brl("7.50")},
    )

    scaled = scale_hvrp_problem(problem)

    assert scaled.node_ids == ("D", "C1", "C2")
    assert scaled.capacity_scale == 0
    assert scaled.cost_scale == 1
    assert scaled.demands == (0, 10, 20)
    assert scaled.vehicle_capacities == ()
    assert scaled.fixed_costs == ()
    assert scaled.arc_costs == ()
    assert scaled.optional_penalties == ((1, 125), (2, 75))
    assert scaled.total_scaled_demand == 30
    assert scaled.objective_upper_bound == 200


def test_scale_hvrp_problem_skips_distance_conversion_when_variable_rates_are_zero() -> (
    None
):
    long_distance = Decimal("1." + "7" * 70)
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("100.00"),
                    variable_cost_per_distance=_brl("0.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("25")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), long_distance),
                (long_distance, Decimal(0)),
            ),
        ),
    )

    scaled = scale_hvrp_problem(problem)

    assert scaled.cost_scale == 0
    assert scaled.fixed_costs == (100,)
    assert scaled.arc_costs == (((0, 0), (0, 0)),)
    assert scaled.objective_upper_bound == 100


def test_scale_hvrp_problem_preserves_scaling_for_mixed_zero_and_positive_rates() -> (
    None
):
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V_ZERO",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("50.00"),
                    variable_cost_per_distance=_brl("0.00"),
                    distance_unit="km",
                ),
            ),
            Vehicle(
                vehicle_id="V_POS",
                capacity=_kg("80"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("20.00"),
                    variable_cost_per_distance=_brl("1.25"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("30")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), Decimal("3.2")),
                (Decimal("4.4"), Decimal(0)),
            ),
        ),
    )

    scaled = scale_hvrp_problem(problem)

    # V_POS: 3.2 * 1.25 = 4.0, 4.4 * 1.25 = 5.5 -> cost_scale = 1 (x10)
    assert scaled.cost_scale == 1
    assert scaled.fixed_costs == (500, 200)
    assert scaled.arc_costs[0] == ((0, 0), (0, 0))
    assert scaled.arc_costs[1] == ((0, 40), (55, 0))
    assert scaled.objective_upper_bound == 500 + 200 + 40 + 55


def test_scale_hvrp_problem_rejects_overflow_induced_by_common_scale_amplification() -> (
    None
):
    # fixed_cost = 10**13 <= SAFE_INT64_MAX individually, but penalty 0.001 forces
    # cost_scale = 3, amplifying fixed_cost to 10**16 > SAFE_INT64_MAX.
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10000000000000"),
                    variable_cost_per_distance=_brl("1"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(1)), (Decimal(1), Decimal(0))),
        ),
        penalties={"C1": _brl("0.001")},
    )

    with pytest.raises(SolverExecutionError, match="SAFE_INT64_MAX"):
        scale_hvrp_problem(problem)


def test_scale_hvrp_problem_rejects_vehicle_capacity_above_safe_int64_max() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg(str(SAFE_INT64_MAX + 1)),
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
            distances=((Decimal(0), Decimal(1)), (Decimal(1), Decimal(0))),
        ),
    )

    with pytest.raises(SolverExecutionError, match="SAFE_INT64_MAX"):
        scale_hvrp_problem(problem)


def test_scale_hvrp_problem_rejects_five_times_ten_to_fifteen() -> None:
    # Decimal("5E+15") has coeff=5 and power=15 (same decimal order as 10**15)
    # and must still be rejected as > SAFE_INT64_MAX.
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=Money(amount=Decimal("5E+15"), currency="BRL"),
                    variable_cost_per_distance=_brl("1.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(1)), (Decimal(1), Decimal(0))),
        ),
    )

    with pytest.raises(SolverExecutionError, match="SAFE_INT64_MAX"):
        scale_hvrp_problem(problem)


def test_scale_hvrp_problem_computes_exact_objective_upper_bound_for_heterogeneous_asymmetric_optional() -> (
    None
):
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("200"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("100.00"),
                    variable_cost_per_distance=_brl("2.00"),
                    distance_unit="km",
                ),
            ),
            Vehicle(
                vehicle_id="V2",
                capacity=_kg("150"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("60.00"),
                    variable_cost_per_distance=_brl("1.50"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("50")),
            Delivery(delivery_id="C2", demand=_kg("40")),
        ),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2"),
            distances=(
                (Decimal(0), Decimal(4), Decimal(9)),
                (Decimal(7), Decimal(0), Decimal(3)),
                (Decimal(5), Decimal(8), Decimal(0)),
            ),
            distance_unit="km",
        ),
        penalties={"C2": _brl("25.50")},
    )

    scaled = scale_hvrp_problem(problem)

    # cost_scale = 1 (x10):
    # - fixed costs: 1000 + 600 = 1600
    # - penalties: C2 -> 255
    # - depot departures:
    #     V1 (rate 20): max(4*20, 9*20) = 180
    #     V2 (rate 15): max(4*15, 9*15) = 135
    # - delivery outgoing arcs (including returns to depot):
    #     C1: max(7*20, 3*20, 7*15, 3*15) = 140
    #     C2: max(5*20, 8*20, 5*15, 8*15) = 160
    # Exact upper bound = 1600 + 255 + 180 + 135 + 140 + 160 = 2470
    assert scaled.cost_scale == 1
    assert scaled.objective_upper_bound == 2470
