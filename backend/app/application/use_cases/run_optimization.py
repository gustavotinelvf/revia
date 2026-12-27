from __future__ import annotations

from typing import cast

from app.domain.exceptions import DomainValidationError
from app.domain.services.solution_validator import SolutionValidator
from app.domain.value_objects.result import OptimizationResult
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError
from app.optimization.ports import HVRPSolver


def _ensure_solver(value: object) -> HVRPSolver:
    if value is None or not callable(getattr(value, "solve", None)):
        raise DomainValidationError(
            "solver must provide a callable solve(problem, config) method."
        )
    return cast(HVRPSolver, value)


def _ensure_optional_validator(value: object) -> SolutionValidator | None:
    if value is None:
        return None
    if not isinstance(value, SolutionValidator):
        raise DomainValidationError(
            "validator, when provided, must be a SolutionValidator instance."
        )
    return value


def _ensure_problem(value: object) -> HVRPProblem:
    if not isinstance(value, HVRPProblem):
        raise DomainValidationError("problem must be an HVRPProblem instance.")
    return value


def _ensure_config(value: object) -> SolverConfig:
    if not isinstance(value, SolverConfig):
        raise DomainValidationError("config must be a SolverConfig instance.")
    return value


def _ensure_solver_result(value: object) -> OptimizationResult:
    if not isinstance(value, OptimizationResult):
        raise SolverExecutionError(
            "Solver returned an invalid result object "
            f"(expected OptimizationResult, got {type(value).__name__})."
        )
    return value


class RunOptimizationUseCase:
    """Orchestrate HVRP optimization execution and independent Gate 3 validation."""

    def __init__(
        self,
        solver: HVRPSolver,
        validator: SolutionValidator | None = None,
    ) -> None:
        self._solver = _ensure_solver(solver)
        validated_validator = _ensure_optional_validator(validator)
        self._validator = (
            SolutionValidator() if validated_validator is None else validated_validator
        )

    def execute(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        """Solve an HVRPProblem and independently validate feasible outcomes.

        Non-feasible outcomes (INFEASIBLE, NO_SOLUTION, FAILED) are returned
        directly with validation_report=None. Feasible outcomes (OPTIMAL,
        FEASIBLE) are validated with SolutionValidator and returned with the
        resulting ValidationReport attached, even when report.is_valid is False.
        """
        validated_problem = _ensure_problem(problem)
        validated_config = _ensure_config(config)

        candidate = _ensure_solver_result(
            self._solver.solve(validated_problem, validated_config)
        )
        if not candidate.status.is_feasible_outcome:
            return candidate

        report = self._validator.validate(validated_problem, candidate)
        return candidate.with_validation_report(report)
