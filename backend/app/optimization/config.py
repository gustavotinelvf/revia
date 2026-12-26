from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from app.domain.exceptions import DomainValidationError

MIN_TIME_LIMIT_MILLISECONDS = 1
MAX_TIME_LIMIT_MILLISECONDS = 2**31 - 1
MIN_TIME_LIMIT_SECONDS = MIN_TIME_LIMIT_MILLISECONDS / 1000.0
MAX_TIME_LIMIT_SECONDS = MAX_TIME_LIMIT_MILLISECONDS / 1000.0
MAX_SOLUTION_LIMIT = 2**63 - 1


def _ensure_valid_time_limit_seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DomainValidationError(
            "SolverConfig.time_limit_seconds must be a finite number."
        )
    try:
        seconds = float(value)
    except OverflowError as exc:
        raise DomainValidationError(
            "SolverConfig.time_limit_seconds exceeds the maximum representable "
            f"limit ({MAX_TIME_LIMIT_SECONDS} seconds / "
            f"{MAX_TIME_LIMIT_MILLISECONDS} ms)."
        ) from exc

    if not math.isfinite(seconds):
        raise DomainValidationError(
            "SolverConfig.time_limit_seconds must be a finite number."
        )
    if seconds < MIN_TIME_LIMIT_SECONDS:
        raise DomainValidationError(
            "SolverConfig.time_limit_seconds must be at least "
            f"{MIN_TIME_LIMIT_SECONDS} seconds ({MIN_TIME_LIMIT_MILLISECONDS} ms) "
            "to be representable as a positive integer number of milliseconds."
        )
    if seconds > MAX_TIME_LIMIT_SECONDS:
        raise DomainValidationError(
            "SolverConfig.time_limit_seconds must not exceed "
            f"{MAX_TIME_LIMIT_SECONDS} seconds ({MAX_TIME_LIMIT_MILLISECONDS} ms)."
        )

    milliseconds = round(seconds * 1000)
    if not (MIN_TIME_LIMIT_MILLISECONDS <= milliseconds <= MAX_TIME_LIMIT_MILLISECONDS):
        raise DomainValidationError(
            "SolverConfig.time_limit_seconds cannot be represented as a valid "
            f"millisecond integer in [{MIN_TIME_LIMIT_MILLISECONDS}, "
            f"{MAX_TIME_LIMIT_MILLISECONDS}]."
        )
    return seconds


def _ensure_first_solution_strategy(value: object) -> FirstSolutionStrategy:
    if not isinstance(value, FirstSolutionStrategy):
        raise DomainValidationError(
            "SolverConfig.first_solution_strategy must be a valid "
            "FirstSolutionStrategy."
        )
    return value


def _ensure_local_search_strategy(value: object) -> LocalSearchStrategy:
    if not isinstance(value, LocalSearchStrategy):
        raise DomainValidationError(
            "SolverConfig.local_search_strategy must be a valid LocalSearchStrategy."
        )
    return value


def _ensure_optional_solution_limit(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainValidationError(
            "SolverConfig.solution_limit, when provided, must be an integer."
        )
    if value < 1:
        raise DomainValidationError(
            "SolverConfig.solution_limit, when provided, must be >= 1."
        )
    if value > MAX_SOLUTION_LIMIT:
        raise DomainValidationError(
            "SolverConfig.solution_limit, when provided, must not exceed "
            f"{MAX_SOLUTION_LIMIT}."
        )
    return value


class FirstSolutionStrategy(StrEnum):
    """Solver-neutral constructive heuristics for initial route generation."""

    AUTOMATIC = "AUTOMATIC"
    PATH_CHEAPEST_ARC = "PATH_CHEAPEST_ARC"
    PARALLEL_CHEAPEST_INSERTION = "PARALLEL_CHEAPEST_INSERTION"
    LOCAL_CHEAPEST_INSERTION = "LOCAL_CHEAPEST_INSERTION"
    SAVINGS = "SAVINGS"


class LocalSearchStrategy(StrEnum):
    """Solver-neutral local search and metaheuristic improvement strategies."""

    AUTOMATIC = "AUTOMATIC"
    GREEDY_DESCENT = "GREEDY_DESCENT"
    GUIDED_LOCAL_SEARCH = "GUIDED_LOCAL_SEARCH"
    TABU_SEARCH = "TABU_SEARCH"
    SIMULATED_ANNEALING = "SIMULATED_ANNEALING"


@dataclass(frozen=True, slots=True)
class SolverConfig:
    """Immutable, solver-neutral technical configuration for HVRP execution.

    Attributes:
        time_limit_seconds: Maximum wall-clock time budget in seconds. Must be
            representable as a positive 32-bit signed integer number of
            milliseconds in [1, 2**31 - 1] ([0.001, 2_147_483.647] seconds).
        first_solution_strategy: Constructive heuristic used to build an
            initial route plan.
        local_search_strategy: Local search or metaheuristic strategy applied
            to improve routes.
        solution_limit: Optional upper bound on the number of solutions
            explored or accepted before stopping. Exact counting semantics
            follow the configured solver backend and do not by themselves
            guarantee deterministic execution or initial-solution-only search.
    """

    time_limit_seconds: float = 30.0
    first_solution_strategy: FirstSolutionStrategy = FirstSolutionStrategy.AUTOMATIC
    local_search_strategy: LocalSearchStrategy = LocalSearchStrategy.AUTOMATIC
    solution_limit: int | None = None

    def __post_init__(self) -> None:
        validated_seconds = _ensure_valid_time_limit_seconds(self.time_limit_seconds)
        _ensure_first_solution_strategy(self.first_solution_strategy)
        _ensure_local_search_strategy(self.local_search_strategy)
        _ensure_optional_solution_limit(self.solution_limit)
        object.__setattr__(self, "time_limit_seconds", validated_seconds)

    @property
    def time_limit_milliseconds(self) -> int:
        """Return the validated time limit converted to integer milliseconds."""
        return round(self.time_limit_seconds * 1000)