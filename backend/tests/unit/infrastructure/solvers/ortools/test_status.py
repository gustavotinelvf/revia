from __future__ import annotations

from decimal import Decimal, localcontext

import pytest
from ortools.constraint_solver import (  # pyright: ignore[reportMissingTypeStubs]
    routing_enums_pb2,
)

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import OptimizationStatus
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.infrastructure.solvers.ortools.status import (
    ROUTING_FAIL,
    ROUTING_FAIL_TIMEOUT,
    ROUTING_INFEASIBLE,
    ROUTING_INVALID,
    ROUTING_NOT_SOLVED,
    ROUTING_OPTIMAL,
    ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED,
    ROUTING_SUCCESS,
    check_deterministic_infeasibility,
    map_routing_status,
)
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError


def _brl(value: str) -> Money:
    return Money(amount=Decimal(value), currency="BRL")


def _kg(value: str) -> Quantity:
    return Quantity(
        value=Decimal(value),
        unit="kg",
        dimension=CapacityDimension.MASS,
    )


def _vehicle(vehicle_id: str, capacity: str) -> Vehicle:
    return Vehicle(
        vehicle_id=vehicle_id,
        capacity=_kg(capacity),
        cost_profile=VehicleCostProfile(
            fixed_cost=_brl("50.00"),
            variable_cost_per_distance=_brl("1.00"),
            distance_unit="km",
        ),
    )


def _unit_matrix(location_ids: tuple[str, ...]) -> TravelMatrix:
    n = len(location_ids)
    distances = tuple(
        tuple(Decimal(0) if i == j else Decimal(1) for j in range(n)) for i in range(n)
    )
    return TravelMatrix.from_sequences(location_ids=location_ids, distances=distances)


def test_status_constants_match_all_official_ortools_enum_values() -> None:
    official_values = {
        name: int(value)
        for name, value in routing_enums_pb2.RoutingSearchStatus.Value.items()
    }
    module_constants = {
        "ROUTING_NOT_SOLVED": ROUTING_NOT_SOLVED,
        "ROUTING_SUCCESS": ROUTING_SUCCESS,
        "ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED": (
            ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED
        ),
        "ROUTING_FAIL": ROUTING_FAIL,
        "ROUTING_FAIL_TIMEOUT": ROUTING_FAIL_TIMEOUT,
        "ROUTING_INVALID": ROUTING_INVALID,
        "ROUTING_INFEASIBLE": ROUTING_INFEASIBLE,
        "ROUTING_OPTIMAL": ROUTING_OPTIMAL,
    }

    assert module_constants == official_values


def test_map_routing_status_covers_all_eight_official_ortools_codes() -> None:
    assert (
        map_routing_status(ROUTING_OPTIMAL, has_assignment=True)
        is OptimizationStatus.OPTIMAL
    )
    assert (
        map_routing_status(ROUTING_SUCCESS, has_assignment=True)
        is OptimizationStatus.FEASIBLE
    )
    assert (
        map_routing_status(
            ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED,
            has_assignment=True,
        )
        is OptimizationStatus.FEASIBLE
    )
    assert (
        map_routing_status(ROUTING_INFEASIBLE, has_assignment=False)
        is OptimizationStatus.INFEASIBLE
    )
    assert (
        map_routing_status(ROUTING_FAIL, has_assignment=False)
        is OptimizationStatus.NO_SOLUTION
    )
    assert (
        map_routing_status(ROUTING_FAIL_TIMEOUT, has_assignment=False)
        is OptimizationStatus.NO_SOLUTION
    )


@pytest.mark.parametrize(
    ("raw_status", "has_assignment", "expected_match"),
    [
        (ROUTING_NOT_SOLVED, False, "ROUTING_NOT_SOLVED"),
        (ROUTING_INVALID, False, "ROUTING_INVALID"),
        (
            ROUTING_OPTIMAL,
            False,
            "ROUTING_OPTIMAL without a solution assignment",
        ),
        (
            ROUTING_SUCCESS,
            False,
            rf"feasible status \({ROUTING_SUCCESS}\) without a solution assignment",
        ),
        (
            ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED,
            False,
            (
                rf"feasible status \({ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED}\) "
                "without a solution assignment"
            ),
        ),
        (99, False, "unrecognized RoutingSearchStatus code: 99"),
        (-1, False, "unrecognized RoutingSearchStatus code: -1"),
    ],
)
def test_map_routing_status_raises_solver_execution_error_on_invalid_or_missing_assignment(
    raw_status: int,
    has_assignment: bool,
    expected_match: str,
) -> None:
    with pytest.raises(SolverExecutionError, match=expected_match):
        map_routing_status(raw_status, has_assignment=has_assignment)


@pytest.mark.parametrize(
    ("raw_status", "expected_match"),
    [
        (ROUTING_INFEASIBLE, r"ROUTING_INFEASIBLE together with a solution assignment"),
        (ROUTING_FAIL, r"ROUTING_FAIL together with a solution assignment"),
        (
            ROUTING_FAIL_TIMEOUT,
            r"ROUTING_FAIL_TIMEOUT together with a solution assignment",
        ),
    ],
)
def test_map_routing_status_rejects_contradictory_assignment_on_non_solution_statuses(
    raw_status: int,
    expected_match: str,
) -> None:
    with pytest.raises(SolverExecutionError, match=expected_match):
        map_routing_status(raw_status, has_assignment=True)


@pytest.mark.parametrize(
    "invalid_raw_status",
    [True, False, 7.0, "1", None],
)
def test_map_routing_status_rejects_invalid_raw_status_type(
    invalid_raw_status: object,
) -> None:
    with pytest.raises(DomainValidationError, match="raw_status"):
        map_routing_status(
            invalid_raw_status,  # pyright: ignore[reportArgumentType]
            has_assignment=False,
        )


@pytest.mark.parametrize(
    "invalid_has_assignment",
    [1, 0, "yes", None],
)
def test_map_routing_status_rejects_invalid_has_assignment_type(
    invalid_has_assignment: object,
) -> None:
    with pytest.raises(DomainValidationError, match="has_assignment"):
        map_routing_status(
            ROUTING_SUCCESS,
            has_assignment=invalid_has_assignment,  # pyright: ignore[reportArgumentType]
        )


def test_deterministic_infeasibility_detects_empty_fleet_single_item_and_total_demand() -> (
    None
):
    # 1. Empty fleet with mandatory delivery
    empty_fleet_mandatory = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_unit_matrix(("D", "C1")),
    )
    assert check_deterministic_infeasibility(empty_fleet_mandatory) is True

    # 2. Single mandatory delivery exceeds largest vehicle capacity
    single_too_large = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1", "100"), _vehicle("V2", "150")),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("151")),
            Delivery(delivery_id="C2", demand=_kg("50")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2")),
    )
    assert check_deterministic_infeasibility(single_too_large) is True

    # 3. Aggregate mandatory demand exceeds total fleet capacity
    total_exceeded = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1", "100"), _vehicle("V2", "100")),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("80")),
            Delivery(delivery_id="C2", demand=_kg("80")),
            Delivery(delivery_id="C3", demand=_kg("41")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2", "C3"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2", "C3")),
    )
    assert check_deterministic_infeasibility(total_exceeded) is True


def test_deterministic_infeasibility_does_not_flag_feasible_or_bin_packing_cases() -> (
    None
):
    # All deliveries optional with empty fleet -> feasible (trivially optimal)
    empty_fleet_optional = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("100")),),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=_unit_matrix(("D", "C1")),
        penalties={"C1": _brl("25.00")},
    )
    assert check_deterministic_infeasibility(empty_fleet_optional) is False

    # Oversized optional delivery does not make problem infeasible
    oversized_optional = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1", "100"),),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("80")),
            Delivery(delivery_id="C2", demand=_kg("500")),
        ),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2")),
        penalties={"C2": _brl("30.00")},
    )
    assert check_deterministic_infeasibility(oversized_optional) is False

    # Bin-packing infeasible (3 x 60 kg into 2 x 100 kg): sufficient conditions
    # do NOT falsely treat necessary capacity conditions as sufficient
    bin_packing = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1", "100"), _vehicle("V2", "100")),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("60")),
            Delivery(delivery_id="C2", demand=_kg("60")),
            Delivery(delivery_id="C3", demand=_kg("60")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2", "C3"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2", "C3")),
    )
    assert check_deterministic_infeasibility(bin_packing) is False


def test_deterministic_infeasibility_returns_false_on_exact_capacity_boundaries() -> (
    None
):
    # Individual boundary: mandatory demand equals largest vehicle capacity
    exact_individual = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1", "50"), _vehicle("V2", "100")),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("100")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_unit_matrix(("D", "C1")),
    )
    assert check_deterministic_infeasibility(exact_individual) is False

    # Aggregate boundary: total mandatory demand equals total fleet capacity
    exact_aggregate = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1", "100"), _vehicle("V2", "150")),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("100")),
            Delivery(delivery_id="C2", demand=_kg("80")),
            Delivery(delivery_id="C3", demand=_kg("70")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2", "C3"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2", "C3")),
    )
    assert check_deterministic_infeasibility(exact_aggregate) is False


def test_deterministic_infeasibility_ignores_optional_deliveries_in_aggregate_capacity() -> (
    None
):
    # Every delivery fits individually, mandatory + optional > total capacity (260 > 200),
    # but mandatory alone fits (180 <= 200).
    mixed_deliveries = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1", "100"), _vehicle("V2", "100")),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("90")),
            Delivery(delivery_id="C2", demand=_kg("90")),
            Delivery(delivery_id="C3", demand=_kg("80")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2", "C3")),
        penalties={"C3": _brl("40.00")},
    )
    assert check_deterministic_infeasibility(mixed_deliveries) is False


def test_deterministic_infeasibility_preserves_exact_decimal_precision_under_tight_context() -> (
    None
):
    exact_match = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            _vehicle("V1", "100.000000000000000000000000000001"),
            _vehicle("V2", "100.000000000000000000000000000002"),
        ),
        deliveries=(
            Delivery(
                delivery_id="C1",
                demand=_kg("100.000000000000000000000000000001"),
            ),
            Delivery(
                delivery_id="C2",
                demand=_kg("100.000000000000000000000000000002"),
            ),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2")),
    )
    exceeds_by_tiny_fraction = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            _vehicle("V1", "100.000000000000000000000000000001"),
            _vehicle("V2", "100.000000000000000000000000000002"),
        ),
        deliveries=(
            Delivery(
                delivery_id="C1",
                demand=_kg("100.000000000000000000000000000002"),
            ),
            Delivery(
                delivery_id="C2",
                demand=_kg("100.000000000000000000000000000002"),
            ),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2")),
    )

    with localcontext() as ctx:
        ctx.prec = 4
        assert check_deterministic_infeasibility(exact_match) is False
        assert check_deterministic_infeasibility(exceeds_by_tiny_fraction) is True


def test_deterministic_infeasibility_wraps_exact_sum_error_with_cause() -> None:
    extreme_precision_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1", "2E+1000"),),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("1E+1000")),
            Delivery(delivery_id="C2", demand=_kg("1")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2")),
    )

    with pytest.raises(
        SolverExecutionError,
        match="Failed to compute exact capacity pre-check totals",
    ) as exc_info:
        check_deterministic_infeasibility(extreme_precision_problem)

    assert isinstance(exc_info.value.__cause__, DomainValidationError)


@pytest.mark.parametrize(
    "invalid_problem",
    ["not-a-problem", None, 123, {}],
)
def test_deterministic_infeasibility_rejects_invalid_problem_type(
    invalid_problem: object,
) -> None:
    with pytest.raises(DomainValidationError, match="HVRPProblem"):
        check_deterministic_infeasibility(
            invalid_problem  # pyright: ignore[reportArgumentType]
        )
