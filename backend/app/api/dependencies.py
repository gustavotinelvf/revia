from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.application.use_cases import RunOptimizationUseCase
from app.domain.services.solution_validator import SolutionValidator
from app.infrastructure.solvers.ortools.solver import OrToolsHVRPSolver
from app.optimization.ports import HVRPSolver


def get_hvrp_solver() -> HVRPSolver:
    """Provide a fresh stateless HVRP solver instance per request."""
    return OrToolsHVRPSolver()


def get_solution_validator() -> SolutionValidator:
    """Provide a fresh stateless Gate 3 SolutionValidator per request."""
    return SolutionValidator()


def get_run_optimization_use_case(
    solver: Annotated[HVRPSolver, Depends(get_hvrp_solver)],
    validator: Annotated[SolutionValidator, Depends(get_solution_validator)],
) -> RunOptimizationUseCase:
    """Compose RunOptimizationUseCase at the FastAPI boundary."""
    return RunOptimizationUseCase(solver=solver, validator=validator)
