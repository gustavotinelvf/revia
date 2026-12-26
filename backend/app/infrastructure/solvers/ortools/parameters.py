from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Protocol, cast

from ortools.constraint_solver import (  # pyright: ignore[reportMissingTypeStubs]
    pywrapcp,
    routing_enums_pb2,
)

from app.domain.exceptions import DomainValidationError
from app.optimization.config import (
    FirstSolutionStrategy,
    LocalSearchStrategy,
    SolverConfig,
)
from app.optimization.exceptions import SolverExecutionError


class RoutingDurationProto(Protocol):
    """Typed boundary view of google.protobuf.Duration on RoutingSearchParameters."""

    seconds: int
    nanos: int


class RoutingSearchParametersProto(Protocol):
    """Typed boundary view of OR-Tools RoutingSearchParameters."""

    first_solution_strategy: int
    local_search_metaheuristic: int
    solution_limit: int
    log_search: bool

    @property
    def time_limit(self) -> RoutingDurationProto: ...

    def HasField(self, field_name: str) -> bool: ...


_FIRST_SOLUTION_STRATEGY_MAP: Final[Mapping[FirstSolutionStrategy, int]] = (
    MappingProxyType(
        {
            FirstSolutionStrategy.AUTOMATIC: int(
                routing_enums_pb2.FirstSolutionStrategy.AUTOMATIC
            ),
            FirstSolutionStrategy.PATH_CHEAPEST_ARC: int(
                routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
            ),
            FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION: int(
                routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
            ),
            FirstSolutionStrategy.LOCAL_CHEAPEST_INSERTION: int(
                routing_enums_pb2.FirstSolutionStrategy.LOCAL_CHEAPEST_INSERTION
            ),
            FirstSolutionStrategy.SAVINGS: int(
                routing_enums_pb2.FirstSolutionStrategy.SAVINGS
            ),
        }
    )
)

_LOCAL_SEARCH_STRATEGY_MAP: Final[Mapping[LocalSearchStrategy, int]] = MappingProxyType(
    {
        LocalSearchStrategy.AUTOMATIC: int(
            routing_enums_pb2.LocalSearchMetaheuristic.AUTOMATIC
        ),
        LocalSearchStrategy.GREEDY_DESCENT: int(
            routing_enums_pb2.LocalSearchMetaheuristic.GREEDY_DESCENT
        ),
        LocalSearchStrategy.GUIDED_LOCAL_SEARCH: int(
            routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        ),
        LocalSearchStrategy.TABU_SEARCH: int(
            routing_enums_pb2.LocalSearchMetaheuristic.TABU_SEARCH
        ),
        LocalSearchStrategy.SIMULATED_ANNEALING: int(
            routing_enums_pb2.LocalSearchMetaheuristic.SIMULATED_ANNEALING
        ),
    }
)


def _ensure_solver_config(value: object) -> SolverConfig:
    if not isinstance(value, SolverConfig):
        raise DomainValidationError("config must be a SolverConfig instance.")
    return value


def build_routing_search_parameters(
    config: SolverConfig,
) -> RoutingSearchParametersProto:
    """Translate a solver-neutral SolverConfig into OR-Tools RoutingSearchParameters."""
    validated_config = _ensure_solver_config(config)

    try:
        first_solution = _FIRST_SOLUTION_STRATEGY_MAP[
            validated_config.first_solution_strategy
        ]
    except KeyError as exc:
        raise SolverExecutionError(
            "Unsupported first_solution_strategy for OR-Tools adapter: "
            f"{validated_config.first_solution_strategy!r}."
        ) from exc

    try:
        local_search = _LOCAL_SEARCH_STRATEGY_MAP[
            validated_config.local_search_strategy
        ]
    except KeyError as exc:
        raise SolverExecutionError(
            "Unsupported local_search_strategy for OR-Tools adapter: "
            f"{validated_config.local_search_strategy!r}."
        ) from exc

    total_ms = validated_config.time_limit_milliseconds
    seconds, remainder_ms = divmod(total_ms, 1000)
    nanos = remainder_ms * 1_000_000
    solution_limit = validated_config.solution_limit

    try:
        search_parameters = cast(
            RoutingSearchParametersProto,
            pywrapcp.DefaultRoutingSearchParameters(),  # pyright: ignore[reportUnknownMemberType]
        )
        search_parameters.first_solution_strategy = first_solution
        search_parameters.local_search_metaheuristic = local_search
        search_parameters.time_limit.seconds = seconds
        search_parameters.time_limit.nanos = nanos

        if solution_limit is not None:
            search_parameters.solution_limit = solution_limit

        search_parameters.log_search = False

        validation_error = cast(
            str,
            pywrapcp.FindErrorInRoutingSearchParameters(  # pyright: ignore[reportUnknownMemberType]
                search_parameters
            ),
        )
        if validation_error:
            raise SolverExecutionError(
                f"Invalid OR-Tools RoutingSearchParameters: {validation_error}"
            )
        return search_parameters
    except SolverExecutionError:
        raise
    except Exception as exc:
        raise SolverExecutionError(
            f"Failed to build OR-Tools RoutingSearchParameters: {exc}"
        ) from exc
