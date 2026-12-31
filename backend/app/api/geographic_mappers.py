from __future__ import annotations

from app.api.mappers import to_optimization_response, to_solver_config
from app.api.schemas.geographic import (
    BuildTravelMatrixRequest,
    ConfirmedLocationRequest,
    ConfirmedLocationResponse,
    CoordinateResponse,
    CoordinateSchema,
    GeocodeAddressRequest,
    GeocodeAddressResponse,
    GeocodeCandidateResponse,
    GeographicOptimizationRequest,
    GeographicOptimizationResponse,
    GeographicTravelMatrixResponse,
    GeographicWarningResponse,
    GeoJsonLineStringResponse,
    RouteEnrichmentResponse,
    RouteGeometryFailureResponse,
    RouteGeometryResponse,
    SnapLocationResponse,
    UnreachablePairResponse,
)
from app.api.schemas.optimization import MoneySchema, QuantitySchema
from app.application.geographic_models import (
    BuildTravelMatrixOutput,
    ConfirmedLocation,
    GeocodeAddressInput,
    GeocodeAddressOutput,
    GeographicOptimizationInput,
    GeographicOptimizationOutput,
    GeographicWarning,
    NamedCoordinate,
    RouteEnrichmentResult,
    RouteGeometryFailure,
    SnapLocationOutput,
    StructuredAddress,
    UnreachableLocationPair,
)
from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import Quantity
from app.geographic.contracts import Coordinate, GeocodeResult, RouteGeometry


def _to_money(schema: MoneySchema) -> Money:
    return Money(amount=schema.amount, currency=schema.currency)


def _to_quantity(schema: QuantitySchema) -> Quantity:
    return Quantity(
        value=schema.value,
        unit=schema.unit,
        dimension=schema.dimension,
    )


def to_coordinate(schema: CoordinateSchema) -> Coordinate:
    """Convert an HTTP CoordinateSchema into an immutable geographic Coordinate."""
    return Coordinate(latitude=schema.latitude, longitude=schema.longitude)


def _to_coordinate_response(coord: Coordinate) -> CoordinateResponse:
    return CoordinateResponse(latitude=coord.latitude, longitude=coord.longitude)


def _to_warning_response(warning: GeographicWarning) -> GeographicWarningResponse:
    return GeographicWarningResponse(code=warning.code, message=warning.message)


def _to_confirmed_location(
    location_id: str,
    schema: ConfirmedLocationRequest,
) -> ConfirmedLocation:
    return ConfirmedLocation(
        location_id=location_id,
        original_coordinate=to_coordinate(schema.original_coordinate),
        snapped_coordinate=to_coordinate(schema.snapped_coordinate),
        snap_distance_meters=schema.snap_distance_meters,
        road_name=schema.road_name,
    )


def _to_confirmed_location_response(
    location: ConfirmedLocation,
) -> ConfirmedLocationResponse:
    return ConfirmedLocationResponse(
        location_id=location.location_id,
        original_coordinate=_to_coordinate_response(location.original_coordinate),
        snapped_coordinate=_to_coordinate_response(location.snapped_coordinate),
        snap_distance_meters=location.snap_distance_meters,
        road_name=location.road_name,
    )


def to_geocode_address_input(request: GeocodeAddressRequest) -> GeocodeAddressInput:
    """Convert an HTTP GeocodeAddressRequest into a GeocodeAddressInput DTO."""
    structured = (
        StructuredAddress(
            street=request.structured_address.street,
            number=request.structured_address.number,
            neighborhood=request.structured_address.neighborhood,
            city=request.structured_address.city,
            state=request.structured_address.state,
            postal_code=request.structured_address.postal_code,
            country=request.structured_address.country,
        )
        if request.structured_address is not None
        else None
    )
    return GeocodeAddressInput(
        query=request.query,
        structured_address=structured,
        limit=request.limit,
    )


def _to_geocode_candidate_response(
    candidate: GeocodeResult,
) -> GeocodeCandidateResponse:
    return GeocodeCandidateResponse(
        coordinate=_to_coordinate_response(candidate.coordinate),
        formatted_address=candidate.formatted_address,
        confidence=candidate.confidence,
        confidence_city_level=candidate.confidence_city_level,
        confidence_street_level=candidate.confidence_street_level,
        confidence_building_level=candidate.confidence_building_level,
        match_type=candidate.match_type,
        result_type=candidate.result_type,
        country_code=candidate.country_code,
        city=candidate.city,
        postcode=candidate.postcode,
        provider=candidate.provider,
    )


def to_geocode_address_response(
    output: GeocodeAddressOutput,
) -> GeocodeAddressResponse:
    """Convert a GeocodeAddressOutput DTO into an HTTP response schema."""
    return GeocodeAddressResponse(
        status=output.status,
        query=output.query,
        candidates=[_to_geocode_candidate_response(item) for item in output.candidates],
        warnings=[_to_warning_response(warning) for warning in output.warnings],
        requires_human_confirmation=output.requires_human_confirmation,
    )


def to_snap_location_response(output: SnapLocationOutput) -> SnapLocationResponse:
    """Convert a SnapLocationOutput DTO into an HTTP response schema."""
    return SnapLocationResponse(
        original_coordinate=_to_coordinate_response(output.original_coordinate),
        snapped_coordinate=_to_coordinate_response(output.snapped_coordinate),
        snap_distance_meters=output.snap_distance_meters,
        road_name=output.road_name,
        warnings=[_to_warning_response(warning) for warning in output.warnings],
        has_distance_warning=output.has_distance_warning,
    )


def to_named_coordinates(
    request: BuildTravelMatrixRequest,
) -> tuple[NamedCoordinate, ...]:
    """Convert an HTTP BuildTravelMatrixRequest into ordered NamedCoordinate items."""
    return tuple(
        NamedCoordinate(
            location_id=item.location_id,
            coordinate=to_coordinate(item.coordinate),
        )
        for item in request.locations
    )


def to_unreachable_pair_response(
    pair: UnreachableLocationPair,
) -> UnreachablePairResponse:
    """Convert an UnreachableLocationPair DTO into an HTTP response schema."""
    return UnreachablePairResponse(
        origin_id=pair.origin_id,
        destination_id=pair.destination_id,
        origin_index=pair.origin_index,
        destination_index=pair.destination_index,
    )


def to_geographic_travel_matrix_response(
    output: BuildTravelMatrixOutput,
) -> GeographicTravelMatrixResponse:
    """Convert a BuildTravelMatrixOutput DTO into an HTTP response schema."""
    dm = output.distance_matrix
    snapped_locations = (
        [
            _to_coordinate_response(coord) if coord is not None else None
            for coord in dm.snapped_origins
        ]
        if dm.snapped_origins is not None
        else None
    )
    durations = (
        [list(row) for row in dm.durations] if dm.durations is not None else None
    )

    return GeographicTravelMatrixResponse(
        location_ids=list(output.location_ids),
        distances=[list(row) for row in dm.distances],
        distance_unit=dm.distance_unit,
        durations=durations,
        duration_unit=dm.duration_unit,
        snapped_locations=snapped_locations,
        is_routable=output.is_routable,
        unreachable_pairs=[
            to_unreachable_pair_response(pair) for pair in output.unreachable_pairs
        ],
    )


def to_geographic_optimization_input(
    request: GeographicOptimizationRequest,
) -> GeographicOptimizationInput:
    """Convert an HTTP GeographicOptimizationRequest into a GeographicOptimizationInput DTO."""
    depot = Depot(depot_id=request.depot.depot_id, name=request.depot.name)
    depot_location = _to_confirmed_location(depot.depot_id, request.depot.location)

    vehicles = tuple(
        Vehicle(
            vehicle_id=vehicle.vehicle_id,
            capacity=_to_quantity(vehicle.capacity),
            cost_profile=VehicleCostProfile(
                fixed_cost=_to_money(vehicle.cost_profile.fixed_cost),
                variable_cost_per_distance=_to_money(
                    vehicle.cost_profile.variable_cost_per_distance
                ),
                distance_unit=vehicle.cost_profile.distance_unit,
            ),
            label=vehicle.label,
            license_plate=vehicle.license_plate,
        )
        for vehicle in request.vehicles
    )

    deliveries: list[Delivery] = []
    delivery_locations: list[ConfirmedLocation] = []
    mandatory_ids: set[str] = set()
    for item in request.deliveries:
        delivery = Delivery(
            delivery_id=item.delivery_id,
            demand=_to_quantity(item.demand),
            reference_code=item.reference_code,
        )
        deliveries.append(delivery)
        delivery_locations.append(
            _to_confirmed_location(delivery.delivery_id, item.location)
        )
        if item.is_mandatory:
            mandatory_ids.add(delivery.delivery_id)

    penalties = {
        delivery_id: _to_money(penalty)
        for delivery_id, penalty in request.penalties.items()
    }
    solver_config = to_solver_config(request.solver_config)

    return GeographicOptimizationInput(
        depot=depot,
        depot_location=depot_location,
        vehicles=vehicles,
        deliveries=tuple(deliveries),
        delivery_locations=tuple(delivery_locations),
        mandatory_delivery_ids=frozenset(mandatory_ids),
        solver_config=solver_config,
        penalties=penalties,
        include_route_geometries=request.include_route_geometries,
    )


def _to_route_geometry_response(geometry: RouteGeometry) -> RouteGeometryResponse:
    return RouteGeometryResponse(
        geojson=GeoJsonLineStringResponse(
            type="LineString",
            coordinates=[
                [float(coord.longitude), float(coord.latitude)]
                for coord in geometry.coordinates
            ],
        ),
        distance=geometry.distance,
        distance_unit=geometry.distance_unit,
        duration=geometry.duration,
        duration_unit=geometry.duration_unit,
        profile=geometry.profile,
        snapped_waypoints=[
            _to_coordinate_response(coord) for coord in geometry.snapped_waypoints
        ],
    )


def _to_route_geometry_failure_response(
    failure: RouteGeometryFailure,
) -> RouteGeometryFailureResponse:
    return RouteGeometryFailureResponse(
        vehicle_id=failure.vehicle_id,
        error_code=failure.error_code,
        message=failure.message,
    )


def _to_route_enrichment_response(
    enrichment: RouteEnrichmentResult,
) -> RouteEnrichmentResponse:
    return RouteEnrichmentResponse(
        status=enrichment.status,
        route_geometries={
            vehicle_id: _to_route_geometry_response(geometry)
            for vehicle_id, geometry in enrichment.route_geometries.items()
        },
        failures=[
            _to_route_geometry_failure_response(failure)
            for failure in enrichment.failures
        ],
    )


def to_geographic_optimization_response(
    output: GeographicOptimizationOutput,
) -> GeographicOptimizationResponse:
    """Convert a GeographicOptimizationOutput DTO into an HTTP response schema."""
    return GeographicOptimizationResponse(
        optimization=to_optimization_response(
            output.problem,
            output.optimization_result,
        ),
        travel_matrix=to_geographic_travel_matrix_response(output.matrix_output),
        locations={
            location_id: _to_confirmed_location_response(location)
            for location_id, location in output.locations_by_id.items()
        },
        enrichment=_to_route_enrichment_response(output.enrichment),
    )
