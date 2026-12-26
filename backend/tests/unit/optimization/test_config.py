from __future__ import annotations

import math
from dataclasses import FrozenInstanceError
from decimal import Decimal
from enum import StrEnum

import pytest

from app.domain.exceptions import DomainValidationError
from app.optimization.config import (
    MAX_SOLUTION_LIMIT,
    MAX_TIME_LIMIT_MILLISECONDS,
    MAX_TIME_LIMIT_SECONDS,
    MIN_TIME_LIMIT_MILLISECONDS,
    MIN_TIME_LIMIT_SECONDS,
    FirstSolutionStrategy,
    LocalSearchStrategy,
    SolverConfig,
)


class _ForeignStrategy(StrEnum):
    AUTOMATIC = "AUTOMATIC"


def test_solver_config_defaults() -> None:
    config = SolverConfig()

    assert config.time_limit_seconds == 30.0
    assert isinstance(config.time_limit_seconds, float)
    assert config.time_limit_milliseconds == 30_000
    assert config.first_solution_strategy is FirstSolutionStrategy.AUTOMATIC
    assert config.local_search_strategy is LocalSearchStrategy.AUTOMATIC
    assert config.solution_limit is None


def test_solver_config_accepts_custom_valid_values_and_normalizes_int_time() -> None:
    config = SolverConfig(
        time_limit_seconds=15,
        first_solution_strategy=FirstSolutionStrategy.PATH_CHEAPEST_ARC,
        local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
        solution_limit=25,
    )

    assert config.time_limit_seconds == 15.0
    assert isinstance(config.time_limit_seconds, float)
    assert config.time_limit_milliseconds == 15_000
    assert config.first_solution_strategy is FirstSolutionStrategy.PATH_CHEAPEST_ARC
    assert config.local_search_strategy is LocalSearchStrategy.GUIDED_LOCAL_SEARCH
    assert config.solution_limit == 25


def test_solver_config_accepts_time_limit_and_solution_limit_boundaries() -> None:
    min_config = SolverConfig(
        time_limit_seconds=MIN_TIME_LIMIT_SECONDS,
        solution_limit=1,
    )
    assert min_config.time_limit_milliseconds == MIN_TIME_LIMIT_MILLISECONDS
    assert min_config.solution_limit == 1

    max_config = SolverConfig(
        time_limit_seconds=MAX_TIME_LIMIT_SECONDS,
        solution_limit=MAX_SOLUTION_LIMIT,
    )
    assert max_config.time_limit_milliseconds == MAX_TIME_LIMIT_MILLISECONDS
    assert max_config.solution_limit == MAX_SOLUTION_LIMIT


@pytest.mark.parametrize("first_strategy", list(FirstSolutionStrategy))
@pytest.mark.parametrize("local_strategy", list(LocalSearchStrategy))
def test_solver_config_accepts_all_defined_strategy_combinations(
    first_strategy: FirstSolutionStrategy,
    local_strategy: LocalSearchStrategy,
) -> None:
    config = SolverConfig(
        first_solution_strategy=first_strategy,
        local_search_strategy=local_strategy,
    )

    assert config.first_solution_strategy is first_strategy
    assert config.local_search_strategy is local_strategy


@pytest.mark.parametrize(
    "invalid_time_limit",
    [
        0,
        0.0,
        -1,
        -0.5,
        0.0009,
        math.nextafter(MIN_TIME_LIMIT_SECONDS, 0.0),
        1e-9,
        math.nextafter(MAX_TIME_LIMIT_SECONDS, math.inf),
        MAX_TIME_LIMIT_SECONDS + 0.001,
        1e20,
        1e308,
        10**400,
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        False,
        "30",
        Decimal("30.0"),
        None,
    ],
)
def test_solver_config_rejects_invalid_or_unrepresentable_time_limit(
    invalid_time_limit: object,
) -> None:
    with pytest.raises(DomainValidationError, match="time_limit_seconds"):
        SolverConfig(
            time_limit_seconds=invalid_time_limit,  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize(
    "invalid_strategy",
    [
        "AUTOMATIC",
        "PATH_CHEAPEST_ARC",
        LocalSearchStrategy.AUTOMATIC,
        _ForeignStrategy.AUTOMATIC,
        0,
        None,
    ],
)
def test_solver_config_rejects_invalid_first_solution_strategy(
    invalid_strategy: object,
) -> None:
    with pytest.raises(DomainValidationError, match="first_solution_strategy"):
        SolverConfig(
            first_solution_strategy=invalid_strategy,  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize(
    "invalid_strategy",
    [
        "AUTOMATIC",
        "GUIDED_LOCAL_SEARCH",
        FirstSolutionStrategy.AUTOMATIC,
        _ForeignStrategy.AUTOMATIC,
        0,
        None,
    ],
)
def test_solver_config_rejects_invalid_local_search_strategy(
    invalid_strategy: object,
) -> None:
    with pytest.raises(DomainValidationError, match="local_search_strategy"):
        SolverConfig(
            local_search_strategy=invalid_strategy,  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize(
    "invalid_solution_limit",
    [
        0,
        -1,
        -100,
        MAX_SOLUTION_LIMIT + 1,
        1.5,
        1.0,
        True,
        False,
        "10",
        Decimal(10),
    ],
)
def test_solver_config_rejects_invalid_solution_limit(
    invalid_solution_limit: object,
) -> None:
    with pytest.raises(DomainValidationError, match="solution_limit"):
        SolverConfig(
            solution_limit=invalid_solution_limit,  # pyright: ignore[reportArgumentType]
        )


def test_solver_config_is_immutable() -> None:
    config = SolverConfig()

    with pytest.raises(FrozenInstanceError):
        config.time_limit_seconds = 60.0  # pyright: ignore[reportAttributeAccessIssue]

    with pytest.raises(FrozenInstanceError):
        config.solution_limit = 5  # pyright: ignore[reportAttributeAccessIssue]