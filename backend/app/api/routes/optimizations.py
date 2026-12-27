from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_run_optimization_use_case
from app.api.mappers import (
    to_hvrp_problem,
    to_optimization_response,
    to_solver_config,
)
from app.api.schemas.optimization import OptimizationRequest, OptimizationResponse
from app.application.use_cases import RunOptimizationUseCase

router = APIRouter(prefix="/api/v1/optimizations", tags=["optimizations"])


@router.post(
    "",
    response_model=OptimizationResponse,
    status_code=status.HTTP_200_OK,
)
def run_optimization(
    request: OptimizationRequest,
    use_case: Annotated[
        RunOptimizationUseCase,
        Depends(get_run_optimization_use_case),
    ],
) -> OptimizationResponse:
    """Execute HVRP optimization and independent solution validation."""
    problem = to_hvrp_problem(request)
    config = to_solver_config(request.solver_config)
    result = use_case.execute(problem, config)
    return to_optimization_response(problem, result)
