from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dependencies import (
    get_build_travel_matrix_use_case,
    get_geocode_address_use_case,
    get_run_geographic_optimization_use_case,
    get_snap_location_use_case,
)
from app.api.geographic_mappers import (
    to_coordinate,
    to_geocode_address_input,
    to_geocode_address_response,
    to_geographic_optimization_input,
    to_geographic_optimization_response,
    to_geographic_travel_matrix_response,
    to_named_coordinates,
    to_snap_location_response,
)
from app.api.schemas.geographic import (
    BuildTravelMatrixRequest,
    GeocodeAddressRequest,
    GeocodeAddressResponse,
    GeographicOptimizationRequest,
    GeographicOptimizationResponse,
    GeographicTravelMatrixResponse,
    SnapLocationRequest,
    SnapLocationResponse,
)
from app.application.use_cases import (
    BuildTravelMatrixUseCase,
    GeocodeAddressUseCase,
    RunGeographicOptimizationUseCase,
    SnapLocationUseCase,
)

router = APIRouter(prefix="/api/v1/geographic", tags=["geographic"])


@router.post(
    "/geocode",
    response_model=GeocodeAddressResponse,
    status_code=status.HTTP_200_OK,
)
def geocode_address(
    request: GeocodeAddressRequest,
    use_case: Annotated[
        GeocodeAddressUseCase,
        Depends(get_geocode_address_use_case),
    ],
) -> GeocodeAddressResponse:
    """Resolve a sanitized address into candidate locations for human confirmation."""
    dto = to_geocode_address_input(request)
    output = use_case.execute(dto)
    return to_geocode_address_response(output)


@router.post(
    "/snap",
    response_model=SnapLocationResponse,
    status_code=status.HTTP_200_OK,
)
def snap_location(
    request: SnapLocationRequest,
    use_case: Annotated[
        SnapLocationUseCase,
        Depends(get_snap_location_use_case),
    ],
) -> SnapLocationResponse:
    """Snap a coordinate to the nearest routable road segment and report warnings."""
    coordinate = to_coordinate(request.coordinate)
    output = use_case.execute(coordinate)
    return to_snap_location_response(output)


@router.post(
    "/matrix",
    response_model=GeographicTravelMatrixResponse,
    status_code=status.HTTP_200_OK,
)
def build_travel_matrix(
    request: BuildTravelMatrixRequest,
    use_case: Annotated[
        BuildTravelMatrixUseCase,
        Depends(get_build_travel_matrix_use_case),
    ],
) -> GeographicTravelMatrixResponse:
    """Build and inspect a directed distance/duration matrix for ordered locations."""
    locations = to_named_coordinates(request)
    output = use_case.execute(locations)
    return to_geographic_travel_matrix_response(output)


@router.post(
    "/optimizations",
    response_model=GeographicOptimizationResponse,
    status_code=status.HTTP_200_OK,
)
def run_geographic_optimization(
    request: GeographicOptimizationRequest,
    use_case: Annotated[
        RunGeographicOptimizationUseCase,
        Depends(get_run_geographic_optimization_use_case),
    ],
) -> GeographicOptimizationResponse:
    """Run geographic HVRP optimization with Gate 3 validation and route enrichment."""
    dto = to_geographic_optimization_input(request)
    output = use_case.execute(dto)
    return to_geographic_optimization_response(output)
