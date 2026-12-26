from __future__ import annotations

import ast
from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.services.solution_validator import SolutionValidator
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import OptimizationResult, OptimizationStatus
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.infrastructure.benchmarks.json_loader import (
    load_benchmark_reference_from_json,
    load_hvrp_problem_from_json,
)
from app.infrastructure.solvers.ortools.scaling import SAFE_INT64_MAX
from app.infrastructure.solvers.ortools.solver import OrToolsHVRPSolver
from app.optimization.config import (
    FirstSolutionStrategy,
    LocalSearchStrategy,
    SolverConfig,
)
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError
from app.optimization.ports import HVRPSolver

_BACKEND_ROOT = Path(__file__).resolve().parents[4]
_BENCHMARK_JSON = (
    Path(__file__).resolve().parents[5] / "data" / "synthetic" / "hvrp-small-v1.json"
)


def _brl(value: str) -> Money:
    return Money(amount=Decimal(value), currency="BRL")


def _kg(value: str) -> Quantity:
    return Quantity(
        value=Decimal(value),
        unit="kg",
        dimension=CapacityDimension.MASS,
    )


def _solve_via_protocol(
    solver: HVRPSolver,
    problem: HVRPProblem,
    config: SolverConfig,
) -> OptimizationResult:
    return solver.solve(problem, config)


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


def test_ortools_solver_solves_hvrp_small_v1_to_reference_optimum() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    reference = load_benchmark_reference_from_json(_BENCHMARK_JSON)
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    config = SolverConfig(
        time_limit_seconds=1.0,
        first_solution_strategy=FirstSolutionStrategy.PATH_CHEAPEST_ARC,
        local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
    )
    result = _solve_via_protocol(solver, problem, config)

    assert result.status.is_feasible_outcome
    assert result.validation_report is None
    assert result.unserved_deliveries == ()
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.total_cost == reference.objective_cost
    assert result.cost_breakdown.fixed_cost == reference.fixed_cost
    assert result.cost_breakdown.variable_cost == reference.variable_cost
    assert result.total_distance == reference.total_distance
    assert result.total_load == reference.total_load

    report = validator.validate(problem, result)
    assert report.is_valid is True
    assert report.violations == ()

    # V2 has two symmetric optimal orderings (C1->C2 or C2->C1); accept either.
    routes_by_vehicle = {route.vehicle_id: route for route in result.routes}
    assert set(routes_by_vehicle) == {"V1", "V2"}
    assert routes_by_vehicle["V1"].delivery_ids == ("C3", "C4", "C5")
    assert routes_by_vehicle["V2"].delivery_ids in (("C1", "C2"), ("C2", "C1"))


def test_ortools_solver_produces_valid_solution_with_default_config() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    result = _solve_via_protocol(solver, problem, SolverConfig())

    assert result.status.is_feasible_outcome
    assert result.validation_report is None
    report = validator.validate(problem, result)
    assert report.is_valid is True


def test_ortools_solver_respects_directed_asymmetric_matrix() -> None:
    # Forward cycle D -> C1 -> C2 -> D has distance 1 + 1 + 1 = 3 km (cost 10 + 6 = 16).
    # Reverse cycle D -> C2 -> C1 -> D has distance 10 + 10 + 10 = 30 km (cost 10 + 60 = 70).
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.00"),
                    variable_cost_per_distance=_brl("2.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("20")),
            Delivery(delivery_id="C2", demand=_kg("30")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2"),
            distances=(
                (Decimal(0), Decimal(1), Decimal(10)),
                (Decimal(10), Decimal(0), Decimal(1)),
                (Decimal(1), Decimal(10), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    result = solver.solve(
        problem,
        SolverConfig(
            time_limit_seconds=0.5,
            local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
        ),
    )

    assert result.status.is_feasible_outcome
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.total_cost == _brl("16.00")
    assert result.total_distance == Decimal(3)
    assert len(result.routes) == 1
    assert result.routes[0].delivery_ids == ("C1", "C2")
    assert validator.validate(problem, result).is_valid is True


def test_ortools_solver_optimizes_heterogeneous_fixed_and_variable_costs() -> None:
    # V_EXPENSIVE has lower variable rate (1/km) but huge fixed cost (500):
    #   cost = 500 + 10*1 = 510.
    # V_CHEAP has higher variable rate (2/km) but low fixed cost (50):
    #   cost = 50 + 10*2 = 70.
    # Unused vehicle must not appear as an empty route and must incur zero fixed cost.
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V_EXPENSIVE",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("500.00"),
                    variable_cost_per_distance=_brl("1.00"),
                    distance_unit="km",
                ),
            ),
            Vehicle(
                vehicle_id="V_CHEAP",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("50.00"),
                    variable_cost_per_distance=_brl("2.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("40")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), Decimal(5)),
                (Decimal(5), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    result = solver.solve(
        problem,
        SolverConfig(
            time_limit_seconds=0.5,
            local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
        ),
    )

    assert result.status.is_feasible_outcome
    assert result.used_vehicle_ids == ("V_CHEAP",)
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.total_cost == _brl("70.00")
    assert result.cost_breakdown.fixed_cost == _brl("50.00")
    assert result.cost_breakdown.variable_cost == _brl("20.00")
    assert validator.validate(problem, result).is_valid is True


def test_ortools_solver_handles_optional_delivery_penalty_sensitivity() -> None:
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()
    config = SolverConfig(
        time_limit_seconds=1.0,
        first_solution_strategy=FirstSolutionStrategy.PATH_CHEAPEST_ARC,
        local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
    )

    # Penalty 50.00 < marginal cost 75.50 -> C2 economically omitted (total 196.00)
    low_penalty_problem = _reference_problem_with_optional_c2("50.00")
    low_result = solver.solve(low_penalty_problem, config)

    assert low_result.status.is_feasible_outcome
    assert low_result.unserved_delivery_ids == ("C2",)
    assert low_result.unserved_deliveries[0].penalty == _brl("50.00")
    assert low_result.cost_breakdown is not None
    assert low_result.cost_breakdown.total_cost == _brl("196.00")
    assert validator.validate(low_penalty_problem, low_result).is_valid is True

    # Penalty 100.00 > marginal cost 75.50 -> C2 served (total 221.50)
    high_penalty_problem = _reference_problem_with_optional_c2("100.00")
    high_result = solver.solve(high_penalty_problem, config)

    assert high_result.status.is_feasible_outcome
    assert high_result.unserved_deliveries == ()
    assert high_result.cost_breakdown is not None
    assert high_result.cost_breakdown.total_cost == _brl("221.50")
    assert validator.validate(high_penalty_problem, high_result).is_valid is True


def test_ortools_solver_handles_zero_penalty_and_preserves_unserved_order() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("100.00"),
                    variable_cost_per_distance=_brl("10.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C3", demand=_kg("10")),
            Delivery(delivery_id="C1", demand=_kg("10")),
            Delivery(delivery_id="C2", demand=_kg("10")),
        ),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C3", "C1", "C2"),
            distances=(
                (Decimal(0), Decimal(5), Decimal(5), Decimal(5)),
                (Decimal(5), Decimal(0), Decimal(5), Decimal(5)),
                (Decimal(5), Decimal(5), Decimal(0), Decimal(5)),
                (Decimal(5), Decimal(5), Decimal(5), Decimal(0)),
            ),
        ),
        penalties={
            "C3": _brl("0.00"),
            "C1": _brl("1.00"),
            "C2": _brl("0.00"),
        },
    )
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    result = solver.solve(
        problem,
        SolverConfig(
            time_limit_seconds=0.5,
            local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
        ),
    )

    assert result.status.is_feasible_outcome
    assert result.routes == ()
    # Original problem.deliveries order preserved: C3, C1, C2
    assert result.unserved_delivery_ids == ("C3", "C1", "C2")
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.penalty_cost == _brl("1.00")
    assert result.cost_breakdown.total_cost == _brl("1.00")
    assert validator.validate(problem, result).is_valid is True


def test_ortools_solver_handles_empty_fleet_for_optional_and_mandatory_problems() -> (
    None
):
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    # Empty fleet + all optional -> OPTIMAL with all deliveries unserved in order
    optional_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(
            Delivery(delivery_id="C2", demand=_kg("20")),
            Delivery(delivery_id="C1", demand=_kg("30")),
        ),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C2", "C1"),
            distances=(
                (Decimal(0), Decimal(4), Decimal(6)),
                (Decimal(4), Decimal(0), Decimal(3)),
                (Decimal(6), Decimal(3), Decimal(0)),
            ),
        ),
        penalties={"C2": _brl("12.50"), "C1": _brl("7.50")},
    )
    optional_result = solver.solve(optional_problem, SolverConfig())

    assert optional_result.status is OptimizationStatus.OPTIMAL
    assert optional_result.routes == ()
    assert optional_result.unserved_delivery_ids == ("C2", "C1")
    assert optional_result.cost_breakdown is not None
    assert optional_result.cost_breakdown.total_cost == _brl("20.00")
    assert optional_result.validation_report is None
    assert validator.validate(optional_problem, optional_result).is_valid is True

    # Empty fleet + mandatory delivery -> INFEASIBLE
    mandatory_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(4)), (Decimal(4), Decimal(0))),
        ),
    )
    mandatory_result = solver.solve(mandatory_problem, SolverConfig())
    assert mandatory_result.status is OptimizationStatus.INFEASIBLE
    assert mandatory_result.routes == ()


def test_ortools_solver_handles_infeasible_instances_honestly() -> None:
    solver = OrToolsHVRPSolver()

    # 1. Single mandatory item exceeds largest vehicle capacity -> deterministic INFEASIBLE
    oversized = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("50"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.00"),
                    variable_cost_per_distance=_brl("1.00"),
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("60")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=((Decimal(0), Decimal(2)), (Decimal(2), Decimal(0))),
        ),
    )
    assert solver.solve(oversized, SolverConfig()).status is (
        OptimizationStatus.INFEASIBLE
    )

    # 2. Bin-packing infeasible (3 x 60 kg into 2 x 100 kg): must never be feasible
    bin_packing = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.00"),
                    variable_cost_per_distance=_brl("1.00"),
                ),
            ),
            Vehicle(
                vehicle_id="V2",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.00"),
                    variable_cost_per_distance=_brl("1.00"),
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("60")),
            Delivery(delivery_id="C2", demand=_kg("60")),
            Delivery(delivery_id="C3", demand=_kg("60")),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2", "C3"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2", "C3"),
            distances=(
                (Decimal(0), Decimal(2), Decimal(2), Decimal(2)),
                (Decimal(2), Decimal(0), Decimal(2), Decimal(2)),
                (Decimal(2), Decimal(2), Decimal(0), Decimal(2)),
                (Decimal(2), Decimal(2), Decimal(2), Decimal(0)),
            ),
        ),
    )
    bin_result = solver.solve(bin_packing, SolverConfig(time_limit_seconds=0.5))
    assert bin_result.status in (
        OptimizationStatus.INFEASIBLE,
        OptimizationStatus.NO_SOLUTION,
    )
    assert bin_result.routes == ()


def test_ortools_solver_preserves_exact_fractional_decimal_costs_and_capacities() -> (
    None
):
    # Distance = 1.125 + 2.000 = 3.125 km; variable = 3.125 * 1.33 = 4.15625
    # Fixed = 10.005; exact total = 14.16125
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("10.375"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.005"),
                    variable_cost_per_distance=_brl("1.33"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("10.375")),),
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
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    with localcontext() as ctx:
        ctx.prec = 4
        result = solver.solve(problem, SolverConfig(time_limit_seconds=0.5))

    assert result.status.is_feasible_outcome
    assert result.total_distance == Decimal("3.125")
    assert result.total_load == Decimal("10.375")
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.fixed_cost == _brl("10.005")
    assert result.cost_breakdown.variable_cost == _brl("4.15625")
    assert result.cost_breakdown.total_cost == _brl("14.16125")
    assert validator.validate(problem, result).is_valid is True


def test_ortools_solver_raises_appropriate_errors_for_invalid_inputs_and_overflow() -> (
    None
):
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    solver = OrToolsHVRPSolver()

    with pytest.raises(DomainValidationError, match="OperationalCostCalculator"):
        OrToolsHVRPSolver(cost_calculator="bad")  # pyright: ignore[reportArgumentType]

    with pytest.raises(DomainValidationError, match="HVRPProblem"):
        solver.solve("bad-problem", SolverConfig())  # pyright: ignore[reportArgumentType]

    with pytest.raises(DomainValidationError, match="SolverConfig"):
        solver.solve(problem, "bad-config")  # pyright: ignore[reportArgumentType]

    overflow_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl(str(SAFE_INT64_MAX + 1)),
                    variable_cost_per_distance=_brl("1.00"),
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
        solver.solve(overflow_problem, SolverConfig())


def test_ortools_solver_leaves_all_oversized_optional_deliveries_unserved() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("50"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("10.00"),
                    variable_cost_per_distance=_brl("1.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("100")),
            Delivery(delivery_id="C2", demand=_kg("200")),
        ),
        mandatory_delivery_ids=frozenset(),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2"),
            distances=(
                (Decimal(0), Decimal(2), Decimal(3)),
                (Decimal(2), Decimal(0), Decimal(4)),
                (Decimal(3), Decimal(4), Decimal(0)),
            ),
            distance_unit="km",
        ),
        penalties={"C1": _brl("50.00"), "C2": _brl("60.00")},
    )
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    result = solver.solve(problem, SolverConfig(time_limit_seconds=0.5))

    assert result.status.is_feasible_outcome
    assert result.routes == ()
    assert result.unserved_delivery_ids == ("C1", "C2")
    assert result.total_distance == Decimal(0)
    assert result.total_load == Decimal(0)
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.fixed_cost == _brl("0.00")
    assert result.cost_breakdown.variable_cost == _brl("0.00")
    assert result.cost_breakdown.penalty_cost == _brl("110.00")
    assert result.cost_breakdown.total_cost == _brl("110.00")
    assert validator.validate(problem, result).is_valid is True


def test_ortools_solver_optimizes_fixed_costs_when_variable_rates_are_zero() -> None:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V_EXPENSIVE",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("100.00"),
                    variable_cost_per_distance=_brl("0.00"),
                    distance_unit="km",
                ),
            ),
            Vehicle(
                vehicle_id="V_CHEAP",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("20.00"),
                    variable_cost_per_distance=_brl("0.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("40")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), Decimal(5)),
                (Decimal(5), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    result = solver.solve(
        problem,
        SolverConfig(
            time_limit_seconds=0.5,
            local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
        ),
    )

    assert result.status.is_feasible_outcome
    assert result.used_vehicle_ids == ("V_CHEAP",)
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.fixed_cost == _brl("20.00")
    assert result.cost_breakdown.variable_cost == _brl("0.00")
    assert result.cost_breakdown.total_cost == _brl("20.00")
    assert validator.validate(problem, result).is_valid is True


def test_ortools_solver_instance_can_be_reused_across_consecutive_problems() -> None:
    solver = OrToolsHVRPSolver()
    validator = SolutionValidator()

    first_problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    first_reference = load_benchmark_reference_from_json(_BENCHMARK_JSON)
    second_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V_SOLO",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("15.00"),
                    variable_cost_per_distance=_brl("3.00"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="X1", demand=_kg("25")),
            Delivery(delivery_id="X2", demand=_kg("35")),
        ),
        mandatory_delivery_ids=frozenset({"X1", "X2"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "X1", "X2"),
            distances=(
                (Decimal(0), Decimal(1), Decimal(10)),
                (Decimal(10), Decimal(0), Decimal(2)),
                (Decimal(1), Decimal(10), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )

    config = SolverConfig(
        time_limit_seconds=0.5,
        first_solution_strategy=FirstSolutionStrategy.PATH_CHEAPEST_ARC,
        local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
    )
    first_result = solver.solve(first_problem, config)
    second_result = solver.solve(second_problem, config)

    assert first_result.status.is_feasible_outcome
    assert first_result.cost_breakdown is not None
    assert first_result.cost_breakdown.total_cost == first_reference.objective_cost
    assert validator.validate(first_problem, first_result).is_valid is True

    assert second_result.status.is_feasible_outcome
    assert second_result.used_vehicle_ids == ("V_SOLO",)
    assert second_result.routes[0].delivery_ids == ("X1", "X2")
    assert second_result.total_distance == Decimal(4)
    assert second_result.cost_breakdown is not None
    assert second_result.cost_breakdown.total_cost == _brl("27.00")
    assert validator.validate(second_problem, second_result).is_valid is True


def test_domain_and_optimization_layers_do_not_import_ortools() -> None:
    protected_roots = (
        _BACKEND_ROOT / "app" / "domain",
        _BACKEND_ROOT / "app" / "optimization",
    )

    for directory in protected_roots:
        for py_file in sorted(directory.rglob("*.py")):
            tree = ast.parse(
                py_file.read_text(encoding="utf-8"),
                filename=str(py_file),
            )
            imported_roots: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported_roots.add(alias.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom) and node.module is not None:
                    imported_roots.add(node.module.split(".")[0])

            assert "ortools" not in imported_roots, (
                f"{py_file.relative_to(_BACKEND_ROOT)} must not import ortools"
            )
