from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Protocol, cast

from ortools.constraint_solver import (  # pyright: ignore[reportMissingTypeStubs]
    pywrapcp,
)

from app.domain.exact_decimal import exact_sum
from app.domain.exceptions import DomainValidationError
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.value_objects.result import (
    OptimizationResult,
    OptimizationStatus,
    Route,
    UnservedDelivery,
)
from app.infrastructure.solvers.ortools.parameters import (
    RoutingSearchParametersProto,
    build_routing_search_parameters,
)
from app.infrastructure.solvers.ortools.scaling import (
    ScaledHVRPData,
    scale_hvrp_problem,
)
from app.infrastructure.solvers.ortools.status import (
    check_deterministic_infeasibility,
    map_routing_status,
)
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError


class _RoutingIndexManagerProto(Protocol):
    def NodeToIndex(self, node: int) -> int: ...

    def IndexToNode(self, index: int) -> int: ...


class _RoutingAssignmentProto(Protocol):
    def Value(self, var: object) -> int: ...


class _RoutingModelProto(Protocol):
    def RegisterTransitCallback(self, callback: Callable[[int, int], int]) -> int: ...

    def RegisterUnaryTransitCallback(self, callback: Callable[[int], int]) -> int: ...

    def SetArcCostEvaluatorOfVehicle(
        self, evaluator_index: int, vehicle: int
    ) -> None: ...

    def SetFixedCostOfVehicle(self, cost: int, vehicle: int) -> None: ...

    def AddDimensionWithVehicleCapacity(
        self,
        evaluator_index: int,
        slack_max: int,
        vehicle_capacities: list[int],
        fix_start_cumul_to_zero: bool,
        name: str,
    ) -> bool: ...

    def AddDisjunction(self, indices: list[int], penalty: int) -> int: ...

    def SolveWithParameters(
        self,
        search_parameters: RoutingSearchParametersProto,
    ) -> _RoutingAssignmentProto | None: ...

    def status(self) -> int: ...

    def Start(self, vehicle: int) -> int: ...

    def NextVar(self, index: int) -> object: ...

    def IsEnd(self, index: int) -> bool: ...


def _ensure_problem(value: object) -> HVRPProblem:
    if not isinstance(value, HVRPProblem):
        raise DomainValidationError("problem must be an HVRPProblem instance.")
    return value


def _ensure_config(value: object) -> SolverConfig:
    if not isinstance(value, SolverConfig):
        raise DomainValidationError("config must be a SolverConfig instance.")
    return value


def _ensure_optional_cost_calculator(
    value: object,
) -> OperationalCostCalculator | None:
    if value is None:
        return None
    if not isinstance(value, OperationalCostCalculator):
        raise DomainValidationError(
            "cost_calculator, when provided, must be an OperationalCostCalculator "
            "instance."
        )
    return value


def _make_arc_cost_callback(
    manager: _RoutingIndexManagerProto,
    arc_cost_matrix: tuple[tuple[int, ...], ...],
) -> Callable[[int, int], int]:
    def _callback(from_index: int, to_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        return arc_cost_matrix[from_node][to_node]

    return _callback


def _make_demand_callback(
    manager: _RoutingIndexManagerProto,
    demands: tuple[int, ...],
) -> Callable[[int], int]:
    def _callback(from_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        return demands[from_node]

    return _callback


class OrToolsHVRPSolver:
    """OR-Tools RoutingModel adapter implementing the HVRPSolver protocol."""

    def __init__(
        self,
        cost_calculator: OperationalCostCalculator | None = None,
    ) -> None:
        validated_calculator = _ensure_optional_cost_calculator(cost_calculator)
        self._cost_calculator = (
            OperationalCostCalculator()
            if validated_calculator is None
            else validated_calculator
        )

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        """Solve an HVRPProblem using OR-Tools RoutingModel.

        Returns an unvalidated OptimizationResult (validation_report=None) whose
        monetary costs and distances are independently recalculated via
        OperationalCostCalculator rather than taken from OR-Tools' internal
        integer objective.
        """
        validated_problem = _ensure_problem(problem)
        validated_config = _ensure_config(config)

        if check_deterministic_infeasibility(validated_problem):
            return OptimizationResult(status=OptimizationStatus.INFEASIBLE)

        if not validated_problem.vehicles:
            return self._build_empty_fleet_optimal_result(validated_problem)

        scaled = scale_hvrp_problem(validated_problem)
        search_parameters = build_routing_search_parameters(validated_config)

        # Keep strong references to every registered Python callback throughout
        # RoutingModel lifetime and SolveWithParameters execution.
        registered_callbacks: list[object] = []

        manager, routing, assignment, raw_status = self._execute_ortools(
            scaled=scaled,
            num_vehicles=len(validated_problem.vehicles),
            search_parameters=search_parameters,
            registered_callbacks=registered_callbacks,
        )

        status = map_routing_status(raw_status, has_assignment=assignment is not None)
        if not status.is_feasible_outcome:
            return OptimizationResult(status=status)

        if assignment is None:
            raise SolverExecutionError(
                "OR-Tools returned a feasible status without a solution assignment."
            )

        return self._reconstruct_result(
            problem=validated_problem,
            scaled=scaled,
            manager=manager,
            routing=routing,
            assignment=assignment,
            status=status,
        )

    def _build_empty_fleet_optimal_result(
        self,
        problem: HVRPProblem,
    ) -> OptimizationResult:
        try:
            unserved = tuple(
                UnservedDelivery(
                    delivery_id=delivery.delivery_id,
                    demand=delivery.demand.value,
                    penalty=problem.penalties[delivery.delivery_id],
                )
                for delivery in problem.deliveries
            )
            plan_cost = self._cost_calculator.calculate_plan_cost(
                problem,
                routes=(),
                unserved_deliveries=unserved,
            )
            return OptimizationResult(
                status=OptimizationStatus.OPTIMAL,
                routes=(),
                unserved_deliveries=unserved,
                cost_breakdown=plan_cost,
                total_distance=Decimal(0),
                total_load=Decimal(0),
                validation_report=None,
            )
        except SolverExecutionError:
            raise
        except Exception as exc:
            raise SolverExecutionError(
                f"Failed to construct empty-fleet optimal result: {exc}"
            ) from exc

    def _execute_ortools(
        self,
        *,
        scaled: ScaledHVRPData,
        num_vehicles: int,
        search_parameters: RoutingSearchParametersProto,
        registered_callbacks: list[object],
    ) -> tuple[
        _RoutingIndexManagerProto,
        _RoutingModelProto,
        _RoutingAssignmentProto | None,
        int,
    ]:
        try:
            manager = cast(
                _RoutingIndexManagerProto,
                pywrapcp.RoutingIndexManager(  # pyright: ignore[reportUnknownMemberType]
                    len(scaled.node_ids),
                    num_vehicles,
                    0,
                ),
            )
            routing = cast(
                _RoutingModelProto,
                pywrapcp.RoutingModel(manager),  # pyright: ignore[reportUnknownMemberType]
            )

            for v_idx in range(num_vehicles):
                arc_cb = _make_arc_cost_callback(manager, scaled.arc_costs[v_idx])
                registered_callbacks.append(arc_cb)
                transit_cb_idx = routing.RegisterTransitCallback(arc_cb)
                routing.SetArcCostEvaluatorOfVehicle(transit_cb_idx, v_idx)
                routing.SetFixedCostOfVehicle(scaled.fixed_costs[v_idx], v_idx)

            demand_cb = _make_demand_callback(manager, scaled.demands)
            registered_callbacks.append(demand_cb)
            demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_cb)

            added = routing.AddDimensionWithVehicleCapacity(
                demand_cb_idx,
                0,
                list(scaled.vehicle_capacities),
                True,
                "Capacity",
            )
            if not added:
                raise SolverExecutionError(
                    "OR-Tools failed to add the heterogeneous Capacity dimension."
                )

            for node_idx, penalty in scaled.optional_penalties:
                node_index = manager.NodeToIndex(node_idx)
                if node_index < 0:
                    raise SolverExecutionError(
                        "OR-Tools RoutingIndexManager returned an invalid index "
                        f"({node_index}) for optional delivery node {node_idx}."
                    )
                routing.AddDisjunction([node_index], penalty)

            assignment = routing.SolveWithParameters(search_parameters)
            raw_status = int(routing.status())
            return (manager, routing, assignment, raw_status)
        except SolverExecutionError:
            raise
        except Exception as exc:
            raise SolverExecutionError(
                f"OR-Tools RoutingModel execution failed: {exc}"
            ) from exc

    def _reconstruct_result(
        self,
        *,
        problem: HVRPProblem,
        scaled: ScaledHVRPData,
        manager: _RoutingIndexManagerProto,
        routing: _RoutingModelProto,
        assignment: _RoutingAssignmentProto,
        status: OptimizationStatus,
    ) -> OptimizationResult:
        try:
            routes: list[Route] = []
            served_ids: set[str] = set()
            num_nodes = len(scaled.node_ids)

            for v_idx, vehicle in enumerate(problem.vehicles):
                stop_delivery_ids: list[str] = []
                visited_indices: set[int] = set()
                index = assignment.Value(routing.NextVar(routing.Start(v_idx)))
                while not routing.IsEnd(index):
                    if index in visited_indices or len(visited_indices) >= num_nodes:
                        raise SolverExecutionError(
                            "Detected a cycle while reconstructing OR-Tools route "
                            f"for vehicle {vehicle.vehicle_id!r}."
                        )
                    visited_indices.add(index)

                    node_idx = manager.IndexToNode(index)
                    if node_idx < 0 or node_idx >= num_nodes:
                        raise SolverExecutionError(
                            "OR-Tools assignment referenced out-of-bounds node "
                            f"index {node_idx} for vehicle {vehicle.vehicle_id!r} "
                            f"(valid range: 0..{num_nodes - 1})."
                        )
                    if node_idx == 0:
                        raise SolverExecutionError(
                            "OR-Tools assignment placed depot node 0 as an "
                            f"intermediate stop in route for vehicle "
                            f"{vehicle.vehicle_id!r}."
                        )

                    delivery_id = scaled.node_ids[node_idx]
                    if delivery_id in served_ids:
                        raise SolverExecutionError(
                            "OR-Tools assignment served delivery "
                            f"{delivery_id!r} more than once."
                        )

                    stop_delivery_ids.append(delivery_id)
                    served_ids.add(delivery_id)
                    index = assignment.Value(routing.NextVar(index))

                if stop_delivery_ids:
                    routes.append(
                        self._cost_calculator.build_route(
                            problem,
                            vehicle.vehicle_id,
                            stop_delivery_ids,
                        )
                    )

            missing_mandatory = [
                delivery.delivery_id
                for delivery in problem.deliveries
                if (
                    delivery.delivery_id in problem.mandatory_delivery_ids
                    and delivery.delivery_id not in served_ids
                )
            ]
            if missing_mandatory:
                raise SolverExecutionError(
                    "OR-Tools assignment omitted mandatory deliveries: "
                    f"{missing_mandatory!r}."
                )

            unserved_deliveries = tuple(
                UnservedDelivery(
                    delivery_id=delivery.delivery_id,
                    demand=delivery.demand.value,
                    penalty=problem.penalties[delivery.delivery_id],
                )
                for delivery in problem.deliveries
                if delivery.delivery_id not in served_ids
            )

            routes_tuple = tuple(routes)
            plan_cost = self._cost_calculator.calculate_plan_cost(
                problem,
                routes=routes_tuple,
                unserved_deliveries=unserved_deliveries,
            )
            total_distance = exact_sum(route.total_distance for route in routes_tuple)
            total_load = exact_sum(route.total_load for route in routes_tuple)

            return OptimizationResult(
                status=status,
                routes=routes_tuple,
                unserved_deliveries=unserved_deliveries,
                cost_breakdown=plan_cost,
                total_distance=total_distance,
                total_load=total_load,
                validation_report=None,
            )
        except SolverExecutionError:
            raise
        except Exception as exc:
            raise SolverExecutionError(
                f"Failed to reconstruct OptimizationResult from OR-Tools assignment: "
                f"{exc}"
            ) from exc
