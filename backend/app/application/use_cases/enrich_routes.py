from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from app.application.geographic_models import (
    EnrichmentStatus,
    RouteEnrichmentResult,
    RouteGeometryFailure,
)
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.result import OptimizationResult
from app.geographic.contracts import Coordinate, RouteGeometry
from app.geographic.exceptions import GeographicErrorCode, RoutingError
from app.geographic.ports import RoutingProvider


def _ensure_routing_provider(value: object) -> RoutingProvider:
    if value is None or not callable(getattr(value, "route_geometry", None)):
        raise DomainValidationError(
            "routing_provider must provide a callable route_geometry(waypoints) method."
        )
    return cast(RoutingProvider, value)


def _validate_coordinates_map(
    coordinates_by_location_id: object,
) -> dict[str, Coordinate]:
    if not isinstance(coordinates_by_location_id, Mapping):
        raise DomainValidationError(
            "coordinates_by_location_id must be a mapping of location_id to Coordinate."
        )
    raw_map = cast(Mapping[object, object], coordinates_by_location_id)
    validated: dict[str, Coordinate] = {}
    for key, value in raw_map.items():
        if not isinstance(key, str) or not key.strip():
            raise DomainValidationError(
                "coordinates_by_location_id keys must be non-empty strings."
            )
        if not isinstance(value, Coordinate):
            raise DomainValidationError(
                f"coordinates_by_location_id[{key!r}] must be a Coordinate instance."
            )
        clean_key = key.strip()
        if clean_key in validated:
            raise DomainValidationError(
                f"Duplicate normalized location_id in coordinates_by_location_id: {clean_key!r}."
            )
        validated[clean_key] = value
    return validated


def _ensure_optimization_result(value: object) -> OptimizationResult:
    if not isinstance(value, OptimizationResult):
        raise DomainValidationError(
            "optimization_result must be an OptimizationResult instance."
        )
    return value


def _parse_route_geometry(value: object) -> RouteGeometry | None:
    if not isinstance(value, RouteGeometry):
        return None
    return value


class EnrichRouteGeometriesUseCase:
    """Fetch cartographic road geometries for already-optimized vehicle routes.

    Geometries are strictly a cartographic enrichment step:
    - Route distances, costs, and Gate 3 validation from the solver are never
      recalculated or altered.
    - Provider failures are isolated per vehicle so partial or total cartographic
      failures preserve the valid optimization result.
    - Missing geometries are never replaced by synthetic straight lines.
    """

    def __init__(self, routing_provider: RoutingProvider) -> None:
        self._routing_provider = _ensure_routing_provider(routing_provider)

    def execute(
        self,
        optimization_result: OptimizationResult,
        coordinates_by_location_id: Mapping[str, Coordinate],
    ) -> RouteEnrichmentResult:
        """Fetch ordered road-network geometries for each route in ``optimization_result``."""
        validated_result = _ensure_optimization_result(optimization_result)
        coords_map = _validate_coordinates_map(coordinates_by_location_id)

        if (
            not validated_result.status.is_feasible_outcome
            or not validated_result.routes
        ):
            return RouteEnrichmentResult(status=EnrichmentStatus.SKIPPED)

        waypoints_by_vehicle: list[tuple[str, tuple[Coordinate, ...]]] = []
        seen_vehicles: set[str] = set()
        for route in validated_result.routes:
            if route.vehicle_id in seen_vehicles:
                raise DomainValidationError(
                    f"Duplicate vehicle_id in optimization_result.routes: {route.vehicle_id!r}."
                )
            seen_vehicles.add(route.vehicle_id)

            sequence = route.location_sequence
            if len(sequence) < 2:
                raise DomainValidationError(
                    f"Route for vehicle {route.vehicle_id!r} must contain at least "
                    "2 locations to resolve route geometry."
                )
            missing_ids = [loc_id for loc_id in sequence if loc_id not in coords_map]
            if missing_ids:
                raise DomainValidationError(
                    f"Missing coordinates for route {route.vehicle_id!r} locations: "
                    f"{missing_ids}."
                )
            waypoints = tuple(coords_map[loc_id] for loc_id in sequence)
            waypoints_by_vehicle.append((route.vehicle_id, waypoints))

        geometries: dict[str, RouteGeometry] = {}
        failures: list[RouteGeometryFailure] = []

        for vehicle_id, waypoints in waypoints_by_vehicle:
            try:
                raw_geometry: object = self._routing_provider.route_geometry(waypoints)
            except RoutingError as exc:
                failures.append(
                    RouteGeometryFailure(
                        vehicle_id=vehicle_id,
                        error_code=exc.error_code,
                        message=str(exc),
                    )
                )
                continue

            geometry = _parse_route_geometry(raw_geometry)
            if geometry is None:
                failures.append(
                    RouteGeometryFailure(
                        vehicle_id=vehicle_id,
                        error_code=GeographicErrorCode.INVALID_RESPONSE,
                        message=(
                            "Routing provider returned an invalid route geometry "
                            f"(expected RouteGeometry, got {type(raw_geometry).__name__})."
                        ),
                    )
                )
                continue

            geometries[vehicle_id] = geometry

        if not failures:
            status = EnrichmentStatus.COMPLETE
        elif geometries:
            status = EnrichmentStatus.PARTIAL
        else:
            status = EnrichmentStatus.FAILED

        return RouteEnrichmentResult(
            status=status,
            route_geometries=geometries,
            failures=tuple(failures),
        )
