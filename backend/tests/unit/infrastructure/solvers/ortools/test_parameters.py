from __future__ import annotations

from types import MappingProxyType
from typing import cast

import pytest
from ortools.constraint_solver import (  # pyright: ignore[reportMissingTypeStubs]
    pywrapcp,
    routing_enums_pb2,
)

from app.domain.exceptions import DomainValidationError
from app.infrastructure.solvers.ortools import parameters as parameters_module
from app.infrastructure.solvers.ortools.parameters import (
    RoutingSearchParametersProto,
    build_routing_search_parameters,
)
from app.optimization.config import (
    MAX_SOLUTION_LIMIT,
    MAX_TIME_LIMIT_SECONDS,
    MIN_TIME_LIMIT_SECONDS,
    FirstSolutionStrategy,
    LocalSearchStrategy,
    SolverConfig,
)
from app.optimization.exceptions import SolverExecutionError


def _native_validation_error(params: RoutingSearchParametersProto) -> str:
    return cast(
        str,
        pywrapcp.FindErrorInRoutingSearchParameters(  # pyright: ignore[reportUnknownMemberType]
            params
        ),
    )


def test_strategy_maps_cover_all_enum_members_exhaustively() -> None:
    assert set(parameters_module._FIRST_SOLUTION_STRATEGY_MAP) == set(  # pyright: ignore[reportPrivateUsage]
        FirstSolutionStrategy
    )
    assert set(parameters_module._LOCAL_SEARCH_STRATEGY_MAP) == set(  # pyright: ignore[reportPrivateUsage]
        LocalSearchStrategy
    )


def test_strategy_maps_are_immutable() -> None:
    first_map = parameters_module._FIRST_SOLUTION_STRATEGY_MAP  # pyright: ignore[reportPrivateUsage]
    local_map = parameters_module._LOCAL_SEARCH_STRATEGY_MAP  # pyright: ignore[reportPrivateUsage]

    assert isinstance(first_map, MappingProxyType)
    assert isinstance(local_map, MappingProxyType)

    with pytest.raises(TypeError):
        cast(dict[FirstSolutionStrategy, int], first_map)[
            FirstSolutionStrategy.AUTOMATIC
        ] = 0

    with pytest.raises(TypeError):
        cast(dict[LocalSearchStrategy, int], local_map)[
            LocalSearchStrategy.AUTOMATIC
        ] = 0


@pytest.mark.parametrize(
    ("strategy", "expected_enum"),
    [
        (
            FirstSolutionStrategy.AUTOMATIC,
            int(routing_enums_pb2.FirstSolutionStrategy.AUTOMATIC),
        ),
        (
            FirstSolutionStrategy.PATH_CHEAPEST_ARC,
            int(routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC),
        ),
        (
            FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION,
            int(routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION),
        ),
        (
            FirstSolutionStrategy.LOCAL_CHEAPEST_INSERTION,
            int(routing_enums_pb2.FirstSolutionStrategy.LOCAL_CHEAPEST_INSERTION),
        ),
        (
            FirstSolutionStrategy.SAVINGS,
            int(routing_enums_pb2.FirstSolutionStrategy.SAVINGS),
        ),
    ],
)
def test_build_routing_search_parameters_maps_all_first_solution_strategies(
    strategy: FirstSolutionStrategy,
    expected_enum: int,
) -> None:
    params = build_routing_search_parameters(
        SolverConfig(first_solution_strategy=strategy)
    )

    assert params.first_solution_strategy == expected_enum
    assert params.log_search is False
    assert _native_validation_error(params) == ""


@pytest.mark.parametrize(
    ("strategy", "expected_enum"),
    [
        (
            LocalSearchStrategy.AUTOMATIC,
            int(routing_enums_pb2.LocalSearchMetaheuristic.AUTOMATIC),
        ),
        (
            LocalSearchStrategy.GREEDY_DESCENT,
            int(routing_enums_pb2.LocalSearchMetaheuristic.GREEDY_DESCENT),
        ),
        (
            LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
            int(routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH),
        ),
        (
            LocalSearchStrategy.TABU_SEARCH,
            int(routing_enums_pb2.LocalSearchMetaheuristic.TABU_SEARCH),
        ),
        (
            LocalSearchStrategy.SIMULATED_ANNEALING,
            int(routing_enums_pb2.LocalSearchMetaheuristic.SIMULATED_ANNEALING),
        ),
    ],
)
def test_build_routing_search_parameters_maps_all_local_search_strategies(
    strategy: LocalSearchStrategy,
    expected_enum: int,
) -> None:
    params = build_routing_search_parameters(
        SolverConfig(local_search_strategy=strategy)
    )

    assert params.local_search_metaheuristic == expected_enum
    assert params.log_search is False
    assert _native_validation_error(params) == ""


@pytest.mark.parametrize(
    ("time_limit_seconds", "expected_seconds", "expected_nanos"),
    [
        (MIN_TIME_LIMIT_SECONDS, 0, 1_000_000),
        (0.25, 0, 250_000_000),
        (1.5, 1, 500_000_000),
        (30.0, 30, 0),
        (MAX_TIME_LIMIT_SECONDS, 2_147_483, 647_000_000),
    ],
)
def test_build_routing_search_parameters_preserves_exact_milliseconds_via_seconds_and_nanos(
    time_limit_seconds: float,
    expected_seconds: int,
    expected_nanos: int,
) -> None:
    config = SolverConfig(time_limit_seconds=time_limit_seconds)
    params = build_routing_search_parameters(config)

    assert params.HasField("time_limit") is True
    assert params.time_limit.seconds == expected_seconds
    assert params.time_limit.nanos == expected_nanos
    assert (
        params.time_limit.seconds * 1000 + params.time_limit.nanos // 1_000_000
        == config.time_limit_milliseconds
    )
    assert _native_validation_error(params) == ""


def test_build_routing_search_parameters_handles_optional_solution_limit() -> None:
    default_ortools = cast(
        RoutingSearchParametersProto,
        pywrapcp.DefaultRoutingSearchParameters(),  # pyright: ignore[reportUnknownMemberType]
    )
    default_params = build_routing_search_parameters(SolverConfig())
    limited_params = build_routing_search_parameters(SolverConfig(solution_limit=7))

    assert default_params.solution_limit == default_ortools.solution_limit
    assert limited_params.solution_limit == 7
    assert default_params.log_search is False
    assert limited_params.log_search is False
    assert _native_validation_error(default_params) == ""
    assert _native_validation_error(limited_params) == ""


@pytest.mark.parametrize(
    "solution_limit",
    [1, MAX_SOLUTION_LIMIT],
)
def test_build_routing_search_parameters_applies_explicit_solution_limit_boundaries(
    solution_limit: int,
) -> None:
    params = build_routing_search_parameters(
        SolverConfig(solution_limit=solution_limit)
    )

    assert params.solution_limit == solution_limit
    assert params.HasField("time_limit") is True
    assert _native_validation_error(params) == ""


def test_build_routing_search_parameters_forces_log_search_false_even_if_default_is_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeded_params = cast(
        RoutingSearchParametersProto,
        pywrapcp.DefaultRoutingSearchParameters(),  # pyright: ignore[reportUnknownMemberType]
    )
    seeded_params.log_search = True

    def _return_seeded() -> RoutingSearchParametersProto:
        return seeded_params

    monkeypatch.setattr(
        parameters_module.pywrapcp,
        "DefaultRoutingSearchParameters",
        _return_seeded,
    )

    params = build_routing_search_parameters(SolverConfig())

    assert params is seeded_params
    assert params.log_search is False
    assert _native_validation_error(params) == ""


def test_build_routing_search_parameters_returns_independent_instances() -> None:
    first = build_routing_search_parameters(SolverConfig())
    second = build_routing_search_parameters(SolverConfig())

    assert first is not second

    first.log_search = True
    first.solution_limit = 1

    assert second.log_search is False
    assert second.solution_limit != 1


@pytest.mark.parametrize(
    "invalid_config",
    ["not-a-config", None, 123, {}],
)
def test_build_routing_search_parameters_rejects_invalid_config_type(
    invalid_config: object,
) -> None:
    with pytest.raises(DomainValidationError, match="SolverConfig"):
        build_routing_search_parameters(
            invalid_config  # pyright: ignore[reportArgumentType]
        )


def test_build_routing_search_parameters_raises_for_unmapped_first_solution_strategy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_map: MappingProxyType[FirstSolutionStrategy, int] = MappingProxyType({})
    monkeypatch.setattr(
        parameters_module,
        "_FIRST_SOLUTION_STRATEGY_MAP",
        empty_map,
    )

    with pytest.raises(
        SolverExecutionError, match="Unsupported first_solution_strategy"
    ) as exc_info:
        build_routing_search_parameters(SolverConfig())

    assert isinstance(exc_info.value.__cause__, KeyError)


def test_build_routing_search_parameters_raises_for_unmapped_local_search_strategy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_map: MappingProxyType[LocalSearchStrategy, int] = MappingProxyType({})
    monkeypatch.setattr(
        parameters_module,
        "_LOCAL_SEARCH_STRATEGY_MAP",
        empty_map,
    )

    with pytest.raises(
        SolverExecutionError, match="Unsupported local_search_strategy"
    ) as exc_info:
        build_routing_search_parameters(SolverConfig())

    assert isinstance(exc_info.value.__cause__, KeyError)


def test_build_routing_search_parameters_wraps_default_parameters_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_error = RuntimeError("default parameters unavailable")

    def _raise_error() -> object:
        raise original_error

    monkeypatch.setattr(
        parameters_module.pywrapcp,
        "DefaultRoutingSearchParameters",
        _raise_error,
    )

    with pytest.raises(
        SolverExecutionError, match="Failed to build OR-Tools RoutingSearchParameters"
    ) as exc_info:
        build_routing_search_parameters(SolverConfig())

    assert exc_info.value.__cause__ is original_error


def test_build_routing_search_parameters_raises_when_native_validation_reports_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _return_validation_error(_params: object) -> str:
        return "Invalid time_limit: synthetic validation error"

    monkeypatch.setattr(
        parameters_module.pywrapcp,
        "FindErrorInRoutingSearchParameters",
        _return_validation_error,
    )

    with pytest.raises(
        SolverExecutionError,
        match="Invalid OR-Tools RoutingSearchParameters: Invalid time_limit: synthetic validation error",
    ) as exc_info:
        build_routing_search_parameters(SolverConfig())

    assert "Failed to build OR-Tools RoutingSearchParameters" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_build_routing_search_parameters_wraps_unexpected_native_validation_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_error = RuntimeError("native validator crashed")

    def _raise_validation_exception(_params: object) -> str:
        raise original_error

    monkeypatch.setattr(
        parameters_module.pywrapcp,
        "FindErrorInRoutingSearchParameters",
        _raise_validation_exception,
    )

    with pytest.raises(
        SolverExecutionError, match="Failed to build OR-Tools RoutingSearchParameters"
    ) as exc_info:
        build_routing_search_parameters(SolverConfig())

    assert exc_info.value.__cause__ is original_error
