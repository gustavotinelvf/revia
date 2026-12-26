from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal

import pytest

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import (
    CostBreakdown,
    OptimizationStatus,
    Route,
    UnservedDelivery,
)
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.infrastructure.solvers.ortools import solver as solver_module
from app.infrastructure.solvers.ortools.parameters import RoutingSearchParametersProto
from app.infrastructure.solvers.ortools.solver import OrToolsHVRPSolver
from app.infrastructure.solvers.ortools.status import (
    ROUTING_FAIL,
    ROUTING_FAIL_TIMEOUT,
    ROUTING_SUCCESS,
)
from app.optimization.config import SolverConfig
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


def _vehicle(vehicle_id: str, capacity: str = "100") -> Vehicle:
    return Vehicle(
        vehicle_id=vehicle_id,
        capacity=_kg(capacity),
        cost_profile=VehicleCostProfile(
            fixed_cost=_brl("20.00"),
            variable_cost_per_distance=_brl("2.00"),
            distance_unit="km",
        ),
    )


def _unit_matrix(location_ids: tuple[str, ...]) -> TravelMatrix:
    n = len(location_ids)
    distances = tuple(
        tuple(Decimal(0) if i == j else Decimal(3) for j in range(n)) for i in range(n)
    )
    return TravelMatrix.from_sequences(location_ids=location_ids, distances=distances)


def _single_vehicle_problem(*, optional: bool = False) -> HVRPProblem:
    if optional:
        return HVRPProblem(
            depot=Depot(depot_id="D"),
            vehicles=(_vehicle("V1"),),
            deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
            mandatory_delivery_ids=frozenset(),
            travel_matrix=_unit_matrix(("D", "C1")),
            penalties={"C1": _brl("50.00")},
        )
    return HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1"),),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=_unit_matrix(("D", "C1")),
    )


def _two_vehicle_problem() -> HVRPProblem:
    return HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(_vehicle("V1"), _vehicle("V2")),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("10")),
            Delivery(delivery_id="C2", demand=_kg("10")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=_unit_matrix(("D", "C1", "C2")),
    )


def _empty_fleet_optional_problem() -> HVRPProblem:
    return HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=_unit_matrix(("D", "C1")),
        penalties={"C1": _brl("25.00")},
    )


class _FakeManager:
    def __init__(
        self,
        *,
        index_to_node: dict[int, int] | None = None,
        node_to_index: dict[int, int] | None = None,
    ) -> None:
        self._index_to_node = index_to_node or {}
        self._node_to_index = node_to_index or {}

    def NodeToIndex(self, node: int) -> int:
        return self._node_to_index.get(node, node)

    def IndexToNode(self, index: int) -> int:
        return self._index_to_node.get(index, index)


class _FakeAssignment:
    def __init__(self, next_by_index: dict[int, int]) -> None:
        self._next_by_index = next_by_index

    def Value(self, var: object) -> int:
        if not isinstance(var, int):
            raise TypeError(f"Expected int var in test double, got {var!r}")
        return self._next_by_index[var]


class _FakeRoutingModel:
    def __init__(
        self,
        *,
        add_dimension_result: bool = True,
        assignment: _FakeAssignment | None = None,
        status_code: int = ROUTING_SUCCESS,
        starts: dict[int, int] | None = None,
        end_indices: set[int] | None = None,
        solve_error: Exception | None = None,
    ) -> None:
        self._add_dimension_result = add_dimension_result
        self._assignment = assignment
        self._status_code = status_code
        self._starts = starts or {0: 100}
        self._end_indices = end_indices or {200}
        self._solve_error = solve_error
        self._next_cb_id = 0

    def RegisterTransitCallback(self, callback: Callable[[int, int], int]) -> int:
        _ = callback
        cb_id = self._next_cb_id
        self._next_cb_id += 1
        return cb_id

    def RegisterUnaryTransitCallback(self, callback: Callable[[int], int]) -> int:
        _ = callback
        cb_id = self._next_cb_id
        self._next_cb_id += 1
        return cb_id

    def SetArcCostEvaluatorOfVehicle(self, evaluator_index: int, vehicle: int) -> None:
        _ = (evaluator_index, vehicle)

    def SetFixedCostOfVehicle(self, cost: int, vehicle: int) -> None:
        _ = (cost, vehicle)

    def AddDimensionWithVehicleCapacity(
        self,
        evaluator_index: int,
        slack_max: int,
        vehicle_capacities: list[int],
        fix_start_cumul_to_zero: bool,
        name: str,
    ) -> bool:
        _ = (
            evaluator_index,
            slack_max,
            vehicle_capacities,
            fix_start_cumul_to_zero,
            name,
        )
        return self._add_dimension_result

    def AddDisjunction(self, indices: list[int], penalty: int) -> int:
        _ = (indices, penalty)
        return 0

    def SolveWithParameters(
        self,
        search_parameters: RoutingSearchParametersProto,
    ) -> _FakeAssignment | None:
        _ = search_parameters
        if self._solve_error is not None:
            raise self._solve_error
        return self._assignment

    def status(self) -> int:
        return self._status_code

    def Start(self, vehicle: int) -> int:
        return self._starts[vehicle]

    def NextVar(self, index: int) -> object:
        return index

    def IsEnd(self, index: int) -> bool:
        return index in self._end_indices


def _patch_ortools_doubles(
    monkeypatch: pytest.MonkeyPatch,
    *,
    manager: _FakeManager,
    routing: _FakeRoutingModel,
) -> None:
    def _make_manager(num_nodes: int, num_vehicles: int, depot: int) -> _FakeManager:
        _ = (num_nodes, num_vehicles, depot)
        return manager

    def _make_routing(mgr: object) -> _FakeRoutingModel:
        _ = mgr
        return routing

    monkeypatch.setattr(solver_module.pywrapcp, "RoutingIndexManager", _make_manager)
    monkeypatch.setattr(solver_module.pywrapcp, "RoutingModel", _make_routing)


def test_solver_raises_when_add_dimension_with_vehicle_capacity_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(),
        routing=_FakeRoutingModel(add_dimension_result=False),
    )

    with pytest.raises(
        SolverExecutionError,
        match="OR-Tools failed to add the heterogeneous Capacity dimension",
    ) as exc_info:
        OrToolsHVRPSolver().solve(_single_vehicle_problem(), SolverConfig())

    assert "OR-Tools RoutingModel execution failed" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_solver_raises_when_optional_disjunction_node_index_is_negative(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(node_to_index={1: -1}),
        routing=_FakeRoutingModel(),
    )

    with pytest.raises(
        SolverExecutionError,
        match=r"invalid index \(-1\) for optional delivery node 1",
    ) as exc_info:
        OrToolsHVRPSolver().solve(
            _single_vehicle_problem(optional=True),
            SolverConfig(),
        )

    assert "OR-Tools RoutingModel execution failed" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_solver_wraps_unexpected_exception_in_execute_ortools_preserving_cause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_error = RuntimeError("native solver crash")
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(),
        routing=_FakeRoutingModel(solve_error=original_error),
    )

    with pytest.raises(
        SolverExecutionError,
        match="OR-Tools RoutingModel execution failed: native solver crash",
    ) as exc_info:
        OrToolsHVRPSolver().solve(_single_vehicle_problem(), SolverConfig())

    assert exc_info.value.__cause__ is original_error


@pytest.mark.parametrize("raw_status", [ROUTING_FAIL, ROUTING_FAIL_TIMEOUT])
def test_solver_returns_no_solution_result_when_ortools_finds_no_solution(
    monkeypatch: pytest.MonkeyPatch,
    raw_status: int,
) -> None:
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(),
        routing=_FakeRoutingModel(assignment=None, status_code=raw_status),
    )

    result = OrToolsHVRPSolver().solve(_single_vehicle_problem(), SolverConfig())

    assert result.status is OptimizationStatus.NO_SOLUTION
    assert result.routes == ()
    assert result.unserved_deliveries == ()
    assert result.cost_breakdown is None
    assert result.total_distance == Decimal(0)
    assert result.total_load == Decimal(0)
    assert result.validation_report is None


@pytest.mark.parametrize(
    "next_by_index",
    [
        # Self-loop: Start(0)=100 -> 1 -> 1
        {100: 1, 1: 1},
        # Multi-node cycle: Start(0)=100 -> 1 -> 2 -> 1
        {100: 1, 1: 2, 2: 1},
    ],
)
def test_reconstruct_result_detects_cycles_deterministically(
    monkeypatch: pytest.MonkeyPatch,
    next_by_index: dict[int, int],
) -> None:
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(index_to_node={1: 1, 2: 2}),
        routing=_FakeRoutingModel(
            assignment=_FakeAssignment(next_by_index),
            starts={0: 100, 1: 101},
            end_indices={200, 201},
        ),
    )

    with pytest.raises(SolverExecutionError, match="Detected a cycle") as exc_info:
        OrToolsHVRPSolver().solve(_two_vehicle_problem(), SolverConfig())

    assert "Failed to reconstruct OptimizationResult" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_reconstruct_result_rejects_intermediate_depot_node(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Start(0)=100 -> index 5 (not End, but maps to depot node 0) -> End=200
    assignment = _FakeAssignment({100: 5, 5: 200})
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(index_to_node={5: 0}),
        routing=_FakeRoutingModel(
            assignment=assignment,
            starts={0: 100},
            end_indices={200},
        ),
    )

    with pytest.raises(
        SolverExecutionError, match="depot node 0 as an intermediate stop"
    ) as exc_info:
        OrToolsHVRPSolver().solve(_single_vehicle_problem(), SolverConfig())

    assert "Failed to reconstruct OptimizationResult" not in str(exc_info.value)


@pytest.mark.parametrize("bad_node_idx", [-1, 2])
def test_reconstruct_result_rejects_out_of_bounds_node_index(
    monkeypatch: pytest.MonkeyPatch,
    bad_node_idx: int,
) -> None:
    # Problem has 2 nodes (0=D, 1=C1), so -1 and 2 are out of bounds.
    assignment = _FakeAssignment({100: 5, 5: 200})
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(index_to_node={5: bad_node_idx}),
        routing=_FakeRoutingModel(
            assignment=assignment,
            starts={0: 100},
            end_indices={200},
        ),
    )

    with pytest.raises(
        SolverExecutionError,
        match=rf"out-of-bounds node index {bad_node_idx}",
    ) as exc_info:
        OrToolsHVRPSolver().solve(_single_vehicle_problem(), SolverConfig())

    assert "Failed to reconstruct OptimizationResult" not in str(exc_info.value)


def test_reconstruct_result_rejects_duplicate_delivery_within_same_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two distinct solver indices both resolve to node 1 ("C1") on V1
    assignment = _FakeAssignment({100: 10, 10: 11, 11: 200})
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(index_to_node={10: 1, 11: 1}),
        routing=_FakeRoutingModel(
            assignment=assignment,
            starts={0: 100},
            end_indices={200},
        ),
    )

    with pytest.raises(
        SolverExecutionError,
        match="served delivery 'C1' more than once",
    ) as exc_info:
        OrToolsHVRPSolver().solve(_single_vehicle_problem(), SolverConfig())

    assert "Failed to reconstruct OptimizationResult" not in str(exc_info.value)


def test_reconstruct_result_rejects_duplicate_delivery_across_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # V1 serves C1 (index 10 -> node 1); V2 also serves C1 (index 11 -> node 1)
    assignment = _FakeAssignment({100: 10, 10: 200, 101: 11, 11: 201})
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(index_to_node={10: 1, 11: 1}),
        routing=_FakeRoutingModel(
            assignment=assignment,
            starts={0: 100, 1: 101},
            end_indices={200, 201},
        ),
    )

    with pytest.raises(
        SolverExecutionError,
        match="served delivery 'C1' more than once",
    ) as exc_info:
        OrToolsHVRPSolver().solve(_two_vehicle_problem(), SolverConfig())

    assert "Failed to reconstruct OptimizationResult" not in str(exc_info.value)


def test_reconstruct_result_rejects_missing_mandatory_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # V1 starts and immediately ends without serving mandatory C1
    assignment = _FakeAssignment({100: 200})
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(),
        routing=_FakeRoutingModel(
            assignment=assignment,
            starts={0: 100},
            end_indices={200},
        ),
    )

    with pytest.raises(
        SolverExecutionError,
        match=r"omitted mandatory deliveries: \['C1'\]",
    ) as exc_info:
        OrToolsHVRPSolver().solve(_single_vehicle_problem(), SolverConfig())

    assert "Failed to reconstruct OptimizationResult" not in str(exc_info.value)


def test_reconstruct_result_wraps_unexpected_cost_calculator_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_error = RuntimeError("cost calculator exploded")

    class _FailingCostCalculator(OperationalCostCalculator):
        def build_route(
            self,
            problem: HVRPProblem,
            vehicle_id: str,
            stop_delivery_ids: Sequence[str],
        ) -> Route:
            _ = (problem, vehicle_id, stop_delivery_ids)
            raise original_error

    assignment = _FakeAssignment({100: 1, 1: 200})
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(index_to_node={1: 1}),
        routing=_FakeRoutingModel(
            assignment=assignment,
            starts={0: 100},
            end_indices={200},
        ),
    )

    solver = OrToolsHVRPSolver(cost_calculator=_FailingCostCalculator())
    with pytest.raises(
        SolverExecutionError,
        match="Failed to reconstruct OptimizationResult from OR-Tools assignment: "
        "cost calculator exploded",
    ) as exc_info:
        solver.solve(_single_vehicle_problem(), SolverConfig())

    assert exc_info.value.__cause__ is original_error


def test_empty_fleet_optimal_result_preserves_solver_execution_error_without_rewrapping() -> (
    None
):
    original_error = SolverExecutionError("upstream solver error")

    class _SolverErrorCostCalculator(OperationalCostCalculator):
        def calculate_plan_cost(
            self,
            problem: HVRPProblem,
            routes: Sequence[Route],
            unserved_deliveries: Sequence[UnservedDelivery],
        ) -> CostBreakdown:
            _ = (problem, routes, unserved_deliveries)
            raise original_error

    solver = OrToolsHVRPSolver(cost_calculator=_SolverErrorCostCalculator())
    with pytest.raises(SolverExecutionError) as exc_info:
        solver.solve(_empty_fleet_optional_problem(), SolverConfig())

    assert exc_info.value is original_error
    assert exc_info.value.__cause__ is None


def test_empty_fleet_optimal_result_wraps_unexpected_exception_preserving_cause() -> (
    None
):
    original_error = RuntimeError("unexpected penalty aggregation error")

    class _RuntimeErrorCostCalculator(OperationalCostCalculator):
        def calculate_plan_cost(
            self,
            problem: HVRPProblem,
            routes: Sequence[Route],
            unserved_deliveries: Sequence[UnservedDelivery],
        ) -> CostBreakdown:
            _ = (problem, routes, unserved_deliveries)
            raise original_error

    solver = OrToolsHVRPSolver(cost_calculator=_RuntimeErrorCostCalculator())
    with pytest.raises(
        SolverExecutionError,
        match="Failed to construct empty-fleet optimal result: "
        "unexpected penalty aggregation error",
    ) as exc_info:
        solver.solve(_empty_fleet_optional_problem(), SolverConfig())

    assert exc_info.value.__cause__ is original_error


def test_solver_uses_injected_operational_cost_calculator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _SpyCostCalculator(OperationalCostCalculator):
        def __init__(self) -> None:
            self.build_route_calls = 0
            self.calculate_plan_cost_calls = 0

        def build_route(
            self,
            problem: HVRPProblem,
            vehicle_id: str,
            stop_delivery_ids: Sequence[str],
        ) -> Route:
            self.build_route_calls += 1
            return super().build_route(problem, vehicle_id, stop_delivery_ids)

        def calculate_plan_cost(
            self,
            problem: HVRPProblem,
            routes: Sequence[Route],
            unserved_deliveries: Sequence[UnservedDelivery],
        ) -> CostBreakdown:
            self.calculate_plan_cost_calls += 1
            return super().calculate_plan_cost(problem, routes, unserved_deliveries)

    spy = _SpyCostCalculator()
    assignment = _FakeAssignment({100: 1, 1: 200})
    _patch_ortools_doubles(
        monkeypatch,
        manager=_FakeManager(index_to_node={1: 1}),
        routing=_FakeRoutingModel(
            assignment=assignment,
            starts={0: 100},
            end_indices={200},
        ),
    )

    result = OrToolsHVRPSolver(cost_calculator=spy).solve(
        _single_vehicle_problem(),
        SolverConfig(),
    )

    assert result.status is OptimizationStatus.FEASIBLE
    assert spy.build_route_calls == 1
    assert spy.calculate_plan_cost_calls == 1
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.total_cost == _brl("32.00")
