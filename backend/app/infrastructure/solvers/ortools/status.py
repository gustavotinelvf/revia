from __future__ import annotations

from typing import Final

from ortools.constraint_solver import (  # pyright: ignore[reportMissingTypeStubs]
    routing_enums_pb2,
)

from app.domain.exact_decimal import exact_sum
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.result import OptimizationStatus
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError

ROUTING_NOT_SOLVED: Final[int] = int(
    routing_enums_pb2.RoutingSearchStatus.ROUTING_NOT_SOLVED
)
ROUTING_SUCCESS: Final[int] = int(routing_enums_pb2.RoutingSearchStatus.ROUTING_SUCCESS)
ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED: Final[int] = int(
    routing_enums_pb2.RoutingSearchStatus.ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED
)
ROUTING_FAIL: Final[int] = int(routing_enums_pb2.RoutingSearchStatus.ROUTING_FAIL)
ROUTING_FAIL_TIMEOUT: Final[int] = int(
    routing_enums_pb2.RoutingSearchStatus.ROUTING_FAIL_TIMEOUT
)
ROUTING_INVALID: Final[int] = int(routing_enums_pb2.RoutingSearchStatus.ROUTING_INVALID)
ROUTING_INFEASIBLE: Final[int] = int(
    routing_enums_pb2.RoutingSearchStatus.ROUTING_INFEASIBLE
)
ROUTING_OPTIMAL: Final[int] = int(routing_enums_pb2.RoutingSearchStatus.ROUTING_OPTIMAL)


def _ensure_problem(value: object) -> HVRPProblem:
    if not isinstance(value, HVRPProblem):
        raise DomainValidationError("problem must be an HVRPProblem instance.")
    return value


def _ensure_raw_status(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainValidationError("raw_status must be an integer.")
    return value


def _ensure_has_assignment(value: object) -> bool:
    if not isinstance(value, bool):
        raise DomainValidationError("has_assignment must be a boolean.")
    return value


def check_deterministic_infeasibility(problem: HVRPProblem) -> bool:
    """Return True only when mathematical infeasibility is deterministically proven.

    Checks sufficient conditions for infeasibility:
    1. Mandatory deliveries exist while no vehicles are available (|K| == 0, M != empty).
    2. At least one mandatory delivery exceeds the largest available vehicle capacity.
    3. Total mandatory demand exceeds total available fleet capacity.

    Returning False does NOT guarantee feasibility (e.g., bin-packing infeasibility).
    """
    validated_problem = _ensure_problem(problem)

    if not validated_problem.mandatory_delivery_ids:
        return False

    if not validated_problem.vehicles:
        return True

    max_vehicle_capacity = max(
        vehicle.capacity.value for vehicle in validated_problem.vehicles
    )
    for delivery in validated_problem.deliveries:
        if (
            delivery.delivery_id in validated_problem.mandatory_delivery_ids
            and delivery.demand.value > max_vehicle_capacity
        ):
            return True

    try:
        total_mandatory_demand = exact_sum(
            delivery.demand.value
            for delivery in validated_problem.deliveries
            if delivery.delivery_id in validated_problem.mandatory_delivery_ids
        )
        total_available_capacity = exact_sum(
            vehicle.capacity.value for vehicle in validated_problem.vehicles
        )
    except DomainValidationError as exc:
        raise SolverExecutionError(
            "Failed to compute exact capacity pre-check totals for OR-Tools solver."
        ) from exc

    return total_mandatory_demand > total_available_capacity


def map_routing_status(
    raw_status: int,
    *,
    has_assignment: bool,
) -> OptimizationStatus:
    """Map an OR-Tools RoutingSearchStatus code to OptimizationStatus."""
    validated_status = _ensure_raw_status(raw_status)
    validated_has_assignment = _ensure_has_assignment(has_assignment)

    if validated_status == ROUTING_OPTIMAL:
        if not validated_has_assignment:
            raise SolverExecutionError(
                "OR-Tools reported ROUTING_OPTIMAL without a solution assignment."
            )
        return OptimizationStatus.OPTIMAL

    if validated_status in (
        ROUTING_SUCCESS,
        ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED,
    ):
        if not validated_has_assignment:
            raise SolverExecutionError(
                f"OR-Tools reported feasible status ({validated_status}) without a "
                "solution assignment."
            )
        return OptimizationStatus.FEASIBLE

    if validated_status == ROUTING_INFEASIBLE:
        if validated_has_assignment:
            raise SolverExecutionError(
                "OR-Tools reported ROUTING_INFEASIBLE together with a solution "
                "assignment."
            )
        return OptimizationStatus.INFEASIBLE

    if validated_status == ROUTING_FAIL:
        if validated_has_assignment:
            raise SolverExecutionError(
                "OR-Tools reported ROUTING_FAIL together with a solution assignment."
            )
        return OptimizationStatus.NO_SOLUTION

    if validated_status == ROUTING_FAIL_TIMEOUT:
        if validated_has_assignment:
            raise SolverExecutionError(
                "OR-Tools reported ROUTING_FAIL_TIMEOUT together with a solution "
                "assignment."
            )
        return OptimizationStatus.NO_SOLUTION

    if validated_status == ROUTING_NOT_SOLVED:
        raise SolverExecutionError(
            "OR-Tools returned ROUTING_NOT_SOLVED after SolveWithParameters."
        )

    if validated_status == ROUTING_INVALID:
        raise SolverExecutionError(
            "OR-Tools rejected the routing model or search parameters "
            "(ROUTING_INVALID)."
        )

    raise SolverExecutionError(
        "OR-Tools returned an unrecognized RoutingSearchStatus code: "
        f"{validated_status!r}."
    )
