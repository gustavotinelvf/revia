from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.exceptions import DomainValidationError
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.services.solution_validator import SolutionValidator
from app.domain.value_objects.result import OptimizationResult, OptimizationStatus
from app.infrastructure.benchmarks.json_loader import load_hvrp_problem_from_json
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError
from app.optimization.ports import HVRPSolver

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_BENCHMARK_JSON = (
    Path(__file__).resolve().parents[4] / "data" / "synthetic" / "hvrp-small-v1.json"
)


class _ReferenceBenchmarkStubSolver:
    """Minimal structural HVRPSolver implementation without inheritance."""

    def __init__(self, calculator: OperationalCostCalculator | None = None) -> None:
        self._calculator = (
            OperationalCostCalculator() if calculator is None else calculator
        )

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        _ = config
        route_v1 = self._calculator.build_route(problem, "V1", ("C3", "C4", "C5"))
        route_v2 = self._calculator.build_route(problem, "V2", ("C1", "C2"))
        plan_cost = self._calculator.calculate_plan_cost(
            problem,
            routes=(route_v1, route_v2),
            unserved_deliveries=(),
        )
        return OptimizationResult(
            status=OptimizationStatus.FEASIBLE,
            routes=(route_v1, route_v2),
            unserved_deliveries=(),
            cost_breakdown=plan_cost,
            total_distance=route_v1.total_distance + route_v2.total_distance,
            total_load=route_v1.total_load + route_v2.total_load,
        )


class _OutcomeStubSolver:
    """Stub solver returning a fixed non-feasible OptimizationStatus."""

    def __init__(self, status: OptimizationStatus) -> None:
        self._status = status

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        _ = (problem, config)
        return OptimizationResult(status=self._status)


class _FailingStubSolver:
    """Stub solver simulating an unexpected backend failure."""

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        _ = (problem, config)
        try:
            raise OverflowError("simulated integer scaling overflow")
        except OverflowError as exc:
            raise SolverExecutionError(
                "Backend failed while scaling objective coefficients."
            ) from exc


def _execute_and_validate(
    solver: HVRPSolver,
    problem: HVRPProblem,
    config: SolverConfig,
    validator: SolutionValidator,
) -> OptimizationResult:
    candidate = solver.solve(problem, config)
    if not candidate.status.is_feasible_outcome:
        return candidate
    report = validator.validate(problem, candidate)
    return candidate.with_validation_report(report)


def test_structural_solver_satisfies_hvrp_solver_protocol_and_validates() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    solver = _ReferenceBenchmarkStubSolver()
    config = SolverConfig(time_limit_seconds=5.0)
    validator = SolutionValidator()

    result = _execute_and_validate(solver, problem, config, validator)

    assert result.status is OptimizationStatus.FEASIBLE
    assert result.validation_report is not None
    assert result.validation_report.is_valid is True
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.total_cost.amount == Decimal("221.50")


@pytest.mark.parametrize(
    "status",
    [OptimizationStatus.INFEASIBLE, OptimizationStatus.NO_SOLUTION],
)
def test_solver_protocol_supports_infeasible_and_no_solution_outcomes(
    status: OptimizationStatus,
) -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    solver = _OutcomeStubSolver(status=status)
    config = SolverConfig()
    validator = SolutionValidator()

    result = _execute_and_validate(solver, problem, config, validator)

    assert result.status is status
    assert result.routes == ()
    assert result.cost_breakdown is None
    assert result.validation_report is None


def test_solver_execution_error_preserves_cause_and_is_distinct_from_domain_error() -> (
    None
):
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    solver = _FailingStubSolver()
    config = SolverConfig()
    validator = SolutionValidator()

    with pytest.raises(SolverExecutionError, match="scaling") as exc_info:
        _execute_and_validate(solver, problem, config, validator)

    assert isinstance(exc_info.value, RuntimeError)
    assert not isinstance(exc_info.value, DomainValidationError)
    assert isinstance(exc_info.value.__cause__, OverflowError)


def test_public_optimization_modules_have_no_infrastructure_or_ortools_imports() -> (
    None
):
    forbidden_roots = {"ortools", "fastapi", "sqlalchemy"}
    public_modules = (
        _BACKEND_ROOT / "app" / "optimization" / "contracts.py",
        _BACKEND_ROOT / "app" / "optimization" / "config.py",
        _BACKEND_ROOT / "app" / "optimization" / "ports.py",
        _BACKEND_ROOT / "app" / "optimization" / "exceptions.py",
    )

    for module_path in public_modules:
        tree = ast.parse(
            module_path.read_text(encoding="utf-8"), filename=str(module_path)
        )
        imported_roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_roots.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                imported_roots.add(node.module.split(".")[0])

        assert imported_roots.isdisjoint(forbidden_roots), (
            f"{module_path.name} imports forbidden modules: "
            f"{sorted(imported_roots & forbidden_roots)}"
        )