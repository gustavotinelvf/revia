from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import pytest

from app.application.use_cases import RunOptimizationUseCase
from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.services.solution_validator import SolutionValidator
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import (
    OptimizationResult,
    OptimizationStatus,
    ValidationReport,
)
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError

_BACKEND_ROOT = Path(__file__).resolve().parents[3]


def _brl(value: str) -> Money:
    return Money(amount=Decimal(value), currency="BRL")


def _kg(value: str) -> Quantity:
    return Quantity(
        value=Decimal(value),
        unit="kg",
        dimension=CapacityDimension.MASS,
    )


def _sample_problem(*, vehicle_capacity: str = "100") -> HVRPProblem:
    return HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg(vehicle_capacity),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("20.00"),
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


def _build_candidate(
    problem: HVRPProblem,
    status: OptimizationStatus,
) -> OptimizationResult:
    calculator = OperationalCostCalculator()
    route = calculator.build_route(problem, "V1", ("C1",))
    plan_cost = calculator.calculate_plan_cost(
        problem,
        routes=(route,),
        unserved_deliveries=(),
    )
    return OptimizationResult(
        status=status,
        routes=(route,),
        unserved_deliveries=(),
        cost_breakdown=plan_cost,
        total_distance=route.total_distance,
        total_load=route.total_load,
        validation_report=None,
    )


class _StubSolver:
    def __init__(self, result: object) -> None:
        self._result = result
        self.calls: list[tuple[HVRPProblem, SolverConfig]] = []

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        self.calls.append((problem, config))
        return self._result  # type: ignore[return-value]


class _RaisingSolver:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        _ = (problem, config)
        raise self._error


class _SpySolutionValidator(SolutionValidator):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[HVRPProblem, OptimizationResult]] = []

    def validate(
        self,
        problem: HVRPProblem,
        result: OptimizationResult,
    ) -> ValidationReport:
        self.calls.append((problem, result))
        return super().validate(problem, result)


@pytest.mark.parametrize(
    "status",
    [OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE],
)
def test_run_optimization_validates_and_attaches_valid_report_for_feasible_outcomes(
    status: OptimizationStatus,
) -> None:
    problem = _sample_problem()
    config = SolverConfig(time_limit_seconds=5.0)
    candidate = _build_candidate(problem, status)
    solver = _StubSolver(candidate)
    validator = _SpySolutionValidator()

    use_case = RunOptimizationUseCase(solver=solver, validator=validator)
    result = use_case.execute(problem, config)

    assert solver.calls == [(problem, config)]
    assert validator.calls == [(problem, candidate)]
    assert result.status is status
    assert result.validation_report is not None
    assert result.validation_report.is_valid is True
    assert result.validation_report.violations == ()
    assert result.cost_breakdown == candidate.cost_breakdown
    assert result.total_distance == Decimal(10)
    assert result.total_load == Decimal(40)


def test_run_optimization_attaches_invalid_report_without_raising() -> None:
    # Vehicle capacity is 30 kg while C1 demands 40 kg -> VEHICLE_CAPACITY_EXCEEDED
    problem = _sample_problem(vehicle_capacity="30")
    config = SolverConfig()
    invalid_candidate = _build_candidate(problem, OptimizationStatus.FEASIBLE)
    solver = _StubSolver(invalid_candidate)
    validator = _SpySolutionValidator()

    use_case = RunOptimizationUseCase(solver=solver, validator=validator)
    result = use_case.execute(problem, config)

    assert len(validator.calls) == 1
    assert result.status is OptimizationStatus.FEASIBLE
    assert result.validation_report is not None
    assert result.validation_report.is_valid is False
    assert "VEHICLE_CAPACITY_EXCEEDED" in result.validation_report.violation_codes


@pytest.mark.parametrize(
    "status",
    [
        OptimizationStatus.INFEASIBLE,
        OptimizationStatus.NO_SOLUTION,
        OptimizationStatus.FAILED,
    ],
)
def test_run_optimization_skips_validation_for_non_feasible_outcomes(
    status: OptimizationStatus,
) -> None:
    problem = _sample_problem()
    config = SolverConfig()
    candidate = OptimizationResult(status=status)
    solver = _StubSolver(candidate)
    validator = _SpySolutionValidator()

    use_case = RunOptimizationUseCase(solver=solver, validator=validator)
    result = use_case.execute(problem, config)

    assert solver.calls == [(problem, config)]
    assert validator.calls == []
    assert result is candidate
    assert result.status is status
    assert result.validation_report is None


def test_run_optimization_propagates_solver_execution_error_with_cause() -> None:
    root_cause = RuntimeError("backend overflow")
    try:
        raise root_cause
    except RuntimeError as exc:
        original_error = SolverExecutionError("solver failed")
        original_error.__cause__ = exc

    use_case = RunOptimizationUseCase(solver=_RaisingSolver(original_error))

    with pytest.raises(SolverExecutionError) as exc_info:
        use_case.execute(_sample_problem(), SolverConfig())

    assert exc_info.value is original_error
    assert exc_info.value.__cause__ is root_cause


def test_run_optimization_propagates_domain_validation_error_with_cause() -> None:
    root_cause = ValueError("invalid domain assumption")
    original_error = DomainValidationError("invalid problem state")
    original_error.__cause__ = root_cause

    use_case = RunOptimizationUseCase(solver=_RaisingSolver(original_error))

    with pytest.raises(DomainValidationError) as exc_info:
        use_case.execute(_sample_problem(), SolverConfig())

    assert exc_info.value is original_error
    assert exc_info.value.__cause__ is root_cause


@pytest.mark.parametrize(
    "bad_return",
    [None, "not-a-result", {"status": "FEASIBLE"}, 123],
)
def test_run_optimization_raises_solver_execution_error_for_invalid_solver_return(
    bad_return: object,
) -> None:
    validator = _SpySolutionValidator()
    use_case = RunOptimizationUseCase(
        solver=_StubSolver(bad_return),
        validator=validator,
    )

    with pytest.raises(SolverExecutionError, match="OptimizationResult"):
        use_case.execute(_sample_problem(), SolverConfig())

    assert validator.calls == []


class _ObjectWithNonCallableSolve:
    solve = 42


@pytest.mark.parametrize(
    "invalid_solver",
    [None, "not-a-solver", 123, object(), _ObjectWithNonCallableSolve()],
)
def test_run_optimization_rejects_invalid_solver_in_constructor(
    invalid_solver: object,
) -> None:
    with pytest.raises(DomainValidationError, match="solver"):
        RunOptimizationUseCase(
            solver=invalid_solver  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize(
    "invalid_validator",
    ["not-a-validator", 123, {}],
)
def test_run_optimization_rejects_invalid_validator_in_constructor(
    invalid_validator: object,
) -> None:
    problem = _sample_problem()
    solver = _StubSolver(_build_candidate(problem, OptimizationStatus.FEASIBLE))

    with pytest.raises(DomainValidationError, match="validator"):
        RunOptimizationUseCase(
            solver=solver,
            validator=invalid_validator,  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize(
    "invalid_problem",
    [None, "not-a-problem", 123, {}],
)
def test_run_optimization_rejects_invalid_problem_type(
    invalid_problem: object,
) -> None:
    problem = _sample_problem()
    solver = _StubSolver(_build_candidate(problem, OptimizationStatus.FEASIBLE))
    use_case = RunOptimizationUseCase(solver=solver)

    with pytest.raises(DomainValidationError, match="HVRPProblem"):
        use_case.execute(
            invalid_problem,  # pyright: ignore[reportArgumentType]
            SolverConfig(),
        )

    assert solver.calls == []


@pytest.mark.parametrize(
    "invalid_config",
    [None, "not-a-config", 123, {}],
)
def test_run_optimization_rejects_invalid_config_type(
    invalid_config: object,
) -> None:
    problem = _sample_problem()
    solver = _StubSolver(_build_candidate(problem, OptimizationStatus.FEASIBLE))
    use_case = RunOptimizationUseCase(solver=solver)

    with pytest.raises(DomainValidationError, match="SolverConfig"):
        use_case.execute(
            problem,
            invalid_config,  # pyright: ignore[reportArgumentType]
        )

    assert solver.calls == []


def test_run_optimization_creates_default_validator_when_omitted() -> None:
    problem = _sample_problem()
    candidate = _build_candidate(problem, OptimizationStatus.FEASIBLE)
    use_case = RunOptimizationUseCase(solver=_StubSolver(candidate))

    result = use_case.execute(problem, SolverConfig())

    assert result.validation_report is not None
    assert result.validation_report.is_valid is True


def test_application_layer_does_not_import_infrastructure_or_frameworks() -> None:
    application_root = _BACKEND_ROOT / "app" / "application"
    forbidden_roots = {"ortools", "fastapi", "sqlalchemy"}

    for py_file in sorted(application_root.rglob("*.py")):
        tree = ast.parse(
            py_file.read_text(encoding="utf-8"),
            filename=str(py_file),
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_roots
                    assert not alias.name.startswith("app.infrastructure")
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert node.module.split(".")[0] not in forbidden_roots
                assert not node.module.startswith("app.infrastructure")
