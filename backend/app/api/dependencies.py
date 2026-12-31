from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from app.application.use_cases import (
    BuildTravelMatrixUseCase,
    EnrichRouteGeometriesUseCase,
    GeocodeAddressUseCase,
    RunGeographicOptimizationUseCase,
    RunOptimizationUseCase,
    SnapLocationUseCase,
)
from app.config.settings import Settings, get_settings
from app.domain.services.solution_validator import SolutionValidator
from app.geographic.ports import Geocoder, RoutingProvider
from app.infrastructure.geographic.geoapify import GeoapifyGeocoder
from app.infrastructure.geographic.osrm import OsrmRoutingProvider
from app.infrastructure.solvers.ortools.solver import OrToolsHVRPSolver
from app.optimization.ports import HVRPSolver


def get_app_settings(request: Request) -> Settings:
    """Resolve the Settings instance attached to the active FastAPI application."""
    state_settings: object = getattr(request.app.state, "settings", None)
    if isinstance(state_settings, Settings):
        return state_settings
    return get_settings()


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


def get_geocoder(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Iterator[Geocoder]:
    """Provide a request-scoped Geocoder adapter and close its HTTP client on exit."""
    with GeoapifyGeocoder.from_settings(settings) as geocoder:
        yield geocoder


def get_routing_provider(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Iterator[RoutingProvider]:
    """Provide a request-scoped RoutingProvider adapter and close its HTTP client on exit."""
    with OsrmRoutingProvider.from_settings(settings) as provider:
        yield provider


def get_geocode_address_use_case(
    geocoder: Annotated[Geocoder, Depends(get_geocoder)],
) -> GeocodeAddressUseCase:
    """Compose GeocodeAddressUseCase against the Geocoder port."""
    return GeocodeAddressUseCase(geocoder=geocoder)


def get_snap_location_use_case(
    routing_provider: Annotated[RoutingProvider, Depends(get_routing_provider)],
) -> SnapLocationUseCase:
    """Compose SnapLocationUseCase against the RoutingProvider port."""
    return SnapLocationUseCase(routing_provider=routing_provider)


def get_build_travel_matrix_use_case(
    routing_provider: Annotated[RoutingProvider, Depends(get_routing_provider)],
) -> BuildTravelMatrixUseCase:
    """Compose BuildTravelMatrixUseCase against the RoutingProvider port."""
    return BuildTravelMatrixUseCase(routing_provider=routing_provider)


def get_enrich_route_geometries_use_case(
    routing_provider: Annotated[RoutingProvider, Depends(get_routing_provider)],
) -> EnrichRouteGeometriesUseCase:
    """Compose EnrichRouteGeometriesUseCase against the RoutingProvider port."""
    return EnrichRouteGeometriesUseCase(routing_provider=routing_provider)


def get_run_geographic_optimization_use_case(
    build_travel_matrix: Annotated[
        BuildTravelMatrixUseCase,
        Depends(get_build_travel_matrix_use_case),
    ],
    run_optimization: Annotated[
        RunOptimizationUseCase,
        Depends(get_run_optimization_use_case),
    ],
    enrich_routes: Annotated[
        EnrichRouteGeometriesUseCase,
        Depends(get_enrich_route_geometries_use_case),
    ],
) -> RunGeographicOptimizationUseCase:
    """Compose RunGeographicOptimizationUseCase from application-layer use cases."""
    return RunGeographicOptimizationUseCase(
        build_travel_matrix=build_travel_matrix,
        run_optimization=run_optimization,
        enrich_routes=enrich_routes,
    )
