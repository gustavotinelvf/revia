from __future__ import annotations

from typing import Protocol

from app.domain.value_objects.result import OptimizationResult
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem


class HVRPSolver(Protocol):
    """Port defining the synchronous execution contract for HVRP solvers.

    Implementations receive an immutable, normalized HVRPProblem and an
    explicit SolverConfig, and return a candidate OptimizationResult:
    - OPTIMAL or FEASIBLE when a route plan is produced (validation_report is
      attached independently via SolutionValidator).
    - INFEASIBLE when mathematical infeasibility is established.
    - NO_SOLUTION when no feasible plan is found within execution limits
      without proving infeasibility.

    Contract violations on inputs raise DomainValidationError; technical
    backend failures raise SolverExecutionError.
    """

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult: ...