from __future__ import annotations

from app.application.geographic_models import (
    ConfirmedLocation,
    EnrichmentStatus,
    GeographicOptimizationInput,
    GeographicOptimizationOutput,
    RouteEnrichmentResult,
    UnreachableLocationsError,
)
from app.application.use_cases.build_travel_matrix import BuildTravelMatrixUseCase
from app.application.use_cases.enrich_routes import EnrichRouteGeometriesUseCase
from app.application.use_cases.run_optimization import RunOptimizationUseCase
from app.domain.exceptions import DomainValidationError
from app.optimization.contracts import HVRPProblem


def _ensure_build_travel_matrix(value: object) -> BuildTravelMatrixUseCase:
    if not isinstance(value, BuildTravelMatrixUseCase):
        raise DomainValidationError(
            "build_travel_matrix must be a BuildTravelMatrixUseCase instance."
        )
    return value


def _ensure_run_optimization(value: object) -> RunOptimizationUseCase:
    if not isinstance(value, RunOptimizationUseCase):
        raise DomainValidationError(
            "run_optimization must be a RunOptimizationUseCase instance."
        )
    return value


def _ensure_enrich_routes(value: object) -> EnrichRouteGeometriesUseCase:
    if not isinstance(value, EnrichRouteGeometriesUseCase):
        raise DomainValidationError(
            "enrich_routes must be an EnrichRouteGeometriesUseCase instance."
        )
    return value


def _ensure_request(value: object) -> GeographicOptimizationInput:
    if not isinstance(value, GeographicOptimizationInput):
        raise DomainValidationError(
            "request must be a GeographicOptimizationInput instance."
        )
    return value


class RunGeographicOptimizationUseCase:
    """Orchestrate geographic matrix construction, HVRP optimization, and enrichment.

    Flow:
    1. Validate 1:1 correspondence between depot/deliveries and confirmed
       snapped locations (never blindly trusting client-supplied ordering or state).
    2. Build the directed travel matrix exclusively from ``snapped_coordinate``
       values via ``BuildTravelMatrixUseCase``.
    3. Block execution with ``UnreachableLocationsError`` if any pair is unreachable.
    4. Construct ``HVRPProblem`` and delegate solving + Gate 3 validation to
       ``RunOptimizationUseCase`` (zero duplication of solver, cost, or validation logic).
    5. Optionally enrich resulting routes with road geometries via
       ``EnrichRouteGeometriesUseCase``, preserving valid solutions if enrichment fails.
    """

    def __init__(
        self,
        build_travel_matrix: BuildTravelMatrixUseCase,
        run_optimization: RunOptimizationUseCase,
        enrich_routes: EnrichRouteGeometriesUseCase,
    ) -> None:
        self._build_travel_matrix = _ensure_build_travel_matrix(build_travel_matrix)
        self._run_optimization = _ensure_run_optimization(run_optimization)
        self._enrich_routes = _ensure_enrich_routes(enrich_routes)

    def execute(
        self,
        request: GeographicOptimizationInput,
    ) -> GeographicOptimizationOutput:
        """Run end-to-end geographic HVRP optimization and cartographic enrichment."""
        validated_request = _ensure_request(request)

        delivery_locations_by_id: dict[str, ConfirmedLocation] = {
            location.location_id: location
            for location in validated_request.delivery_locations
        }

        ordered_locations_by_id: dict[str, ConfirmedLocation] = {
            validated_request.depot.depot_id: validated_request.depot_location
        }
        named_snapped_points = [
            validated_request.depot_location.to_named_snapped_coordinate()
        ]

        for delivery in validated_request.deliveries:
            location = delivery_locations_by_id.get(delivery.delivery_id)
            if location is None:
                raise DomainValidationError(
                    f"Missing confirmed geographic location for delivery "
                    f"{delivery.delivery_id!r}."
                )
            ordered_locations_by_id[delivery.delivery_id] = location
            named_snapped_points.append(location.to_named_snapped_coordinate())

        matrix_output = self._build_travel_matrix.execute(tuple(named_snapped_points))
        if not matrix_output.is_routable or matrix_output.travel_matrix is None:
            raise UnreachableLocationsError(matrix_output.unreachable_pairs)

        problem = HVRPProblem(
            depot=validated_request.depot,
            vehicles=validated_request.vehicles,
            deliveries=validated_request.deliveries,
            mandatory_delivery_ids=validated_request.mandatory_delivery_ids,
            travel_matrix=matrix_output.travel_matrix,
            penalties=validated_request.penalties,
        )

        optimization_result = self._run_optimization.execute(
            problem,
            validated_request.solver_config,
        )

        if validated_request.include_route_geometries:
            snapped_coords_by_id = {
                location_id: location.snapped_coordinate
                for location_id, location in ordered_locations_by_id.items()
            }
            enrichment = self._enrich_routes.execute(
                optimization_result,
                snapped_coords_by_id,
            )
        else:
            enrichment = RouteEnrichmentResult(status=EnrichmentStatus.SKIPPED)

        return GeographicOptimizationOutput(
            problem=problem,
            optimization_result=optimization_result,
            matrix_output=matrix_output,
            enrichment=enrichment,
            locations_by_id=ordered_locations_by_id,
        )
