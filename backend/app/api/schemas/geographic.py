from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.api.schemas.optimization import (
    ExactDecimal,
    InputDecimal,
    MoneySchema,
    OptimizationResponse,
    QuantitySchema,
    SolverConfigRequest,
    VehicleRequest,
)
from app.application.geographic_models import EnrichmentStatus, GeocodeLookupStatus
from app.geographic.exceptions import GeographicErrorCode


def _reject_bool_for_int(value: object) -> object:
    if isinstance(value, bool):
        raise PydanticCustomError(
            "int_type",
            "Boolean values are not allowed for integer fields.",
        )
    return value


StrictGeocodeLimit = Annotated[
    int,
    BeforeValidator(_reject_bool_for_int),
    Field(ge=1, le=10),
]


class CoordinateSchema(BaseModel):
    """HTTP WGS84 geographic coordinate input preserving exact decimal precision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    latitude: InputDecimal
    longitude: InputDecimal


class CoordinateResponse(BaseModel):
    """HTTP WGS84 geographic coordinate output serialized as exact decimal strings."""

    model_config = ConfigDict(frozen=True)

    latitude: ExactDecimal
    longitude: ExactDecimal


class GeographicWarningResponse(BaseModel):
    """Structured advisory warning returned by geographic endpoints."""

    model_config = ConfigDict(frozen=True)

    code: str
    message: str


class StructuredAddressRequest(BaseModel):
    """Geographic-only structured postal address input (excluding personal data)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    street: str
    number: str | None = None
    neighborhood: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str | None = None


class GeocodeAddressRequest(BaseModel):
    """HTTP request payload for POST /api/v1/geographic/geocode."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str | None = None
    structured_address: StructuredAddressRequest | None = None
    limit: StrictGeocodeLimit = 5

    @model_validator(mode="after")
    def validate_single_address_source(self) -> Self:
        has_query = self.query is not None
        has_structured = self.structured_address is not None
        if has_query == has_structured:
            raise ValueError("Provide exactly one of 'query' or 'structured_address'.")
        return self


class GeocodeCandidateResponse(BaseModel):
    """Single provider-independent geocoding candidate returned for human review."""

    model_config = ConfigDict(frozen=True)

    coordinate: CoordinateResponse
    formatted_address: str
    confidence: ExactDecimal | None = None
    confidence_city_level: ExactDecimal | None = None
    confidence_street_level: ExactDecimal | None = None
    confidence_building_level: ExactDecimal | None = None
    match_type: str | None = None
    result_type: str | None = None
    country_code: str | None = None
    city: str | None = None
    postcode: str | None = None
    provider: str | None = None


class GeocodeAddressResponse(BaseModel):
    """HTTP response payload returned by POST /api/v1/geographic/geocode."""

    model_config = ConfigDict(frozen=True)

    status: GeocodeLookupStatus
    query: str
    candidates: list[GeocodeCandidateResponse]
    warnings: list[GeographicWarningResponse]
    requires_human_confirmation: bool


class SnapLocationRequest(BaseModel):
    """HTTP request payload for POST /api/v1/geographic/snap."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    coordinate: CoordinateSchema


class SnapLocationResponse(BaseModel):
    """HTTP response payload returned by POST /api/v1/geographic/snap."""

    model_config = ConfigDict(frozen=True)

    original_coordinate: CoordinateResponse
    snapped_coordinate: CoordinateResponse
    snap_distance_meters: ExactDecimal
    road_name: str | None = None
    warnings: list[GeographicWarningResponse]
    has_distance_warning: bool


class NamedCoordinateRequest(BaseModel):
    """Location identifier paired with a geographic coordinate for matrix preview."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    location_id: str
    coordinate: CoordinateSchema


class BuildTravelMatrixRequest(BaseModel):
    """HTTP request payload for POST /api/v1/geographic/matrix."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    locations: list[NamedCoordinateRequest]


class UnreachablePairResponse(BaseModel):
    """Directed origin-destination pair lacking a routable path in the road network."""

    model_config = ConfigDict(frozen=True)

    origin_id: str
    destination_id: str
    origin_index: int
    destination_index: int


class GeographicTravelMatrixResponse(BaseModel):
    """Directed distance/duration matrix response preserving unreachable pairs."""

    model_config = ConfigDict(frozen=True)

    location_ids: list[str]
    distances: list[list[ExactDecimal | None]]
    distance_unit: str
    durations: list[list[ExactDecimal | None]] | None = None
    duration_unit: str | None = None
    snapped_locations: list[CoordinateResponse | None] | None = None
    is_routable: bool
    unreachable_pairs: list[UnreachablePairResponse]


class ConfirmedLocationRequest(BaseModel):
    """Confirmed location separating original and road-snapped coordinates."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    original_coordinate: CoordinateSchema
    snapped_coordinate: CoordinateSchema
    snap_distance_meters: InputDecimal | None = None
    road_name: str | None = None


class ConfirmedLocationResponse(BaseModel):
    """Confirmed location echoed in geographic optimization responses."""

    model_config = ConfigDict(frozen=True)

    location_id: str
    original_coordinate: CoordinateResponse
    snapped_coordinate: CoordinateResponse
    snap_distance_meters: ExactDecimal | None = None
    road_name: str | None = None


class GeographicDepotRequest(BaseModel):
    """Single-depot input specification paired with its confirmed location."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    depot_id: str
    name: str | None = None
    location: ConfirmedLocationRequest


class GeographicDeliveryRequest(BaseModel):
    """Delivery input specification paired with its confirmed location."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    delivery_id: str
    demand: QuantitySchema
    is_mandatory: bool = True
    reference_code: str | None = None
    location: ConfirmedLocationRequest


class GeographicOptimizationRequest(BaseModel):
    """HTTP request payload for POST /api/v1/geographic/optimizations."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    depot: GeographicDepotRequest
    vehicles: list[VehicleRequest]
    deliveries: list[GeographicDeliveryRequest]
    penalties: dict[str, MoneySchema] = Field(default_factory=dict)
    solver_config: SolverConfigRequest = Field(default_factory=SolverConfigRequest)
    include_route_geometries: bool = True


class GeoJsonLineStringResponse(BaseModel):
    """RFC 7946 GeoJSON LineString geometry ([longitude, latitude] positions)."""

    model_config = ConfigDict(frozen=True)

    type: Literal["LineString"] = "LineString"
    coordinates: list[list[float]]


class RouteGeometryResponse(BaseModel):
    """Cartographic road-network geometry for an active vehicle route."""

    model_config = ConfigDict(frozen=True)

    geojson: GeoJsonLineStringResponse
    distance: ExactDecimal
    distance_unit: str
    duration: ExactDecimal
    duration_unit: str
    profile: str
    snapped_waypoints: list[CoordinateResponse]


class RouteGeometryFailureResponse(BaseModel):
    """Explicit failure record when cartographic enrichment fails for a vehicle."""

    model_config = ConfigDict(frozen=True)

    vehicle_id: str
    error_code: GeographicErrorCode
    message: str


class RouteEnrichmentResponse(BaseModel):
    """Cartographic enrichment state, strictly decoupled from solver validity."""

    model_config = ConfigDict(frozen=True)

    status: EnrichmentStatus
    route_geometries: dict[str, RouteGeometryResponse]
    failures: list[RouteGeometryFailureResponse]


class GeographicOptimizationResponse(BaseModel):
    """HTTP response payload returned by POST /api/v1/geographic/optimizations."""

    model_config = ConfigDict(frozen=True)

    optimization: OptimizationResponse
    travel_matrix: GeographicTravelMatrixResponse
    locations: dict[str, ConfirmedLocationResponse]
    enrichment: RouteEnrichmentResponse


class StructuredErrorResponse(BaseModel):
    """Standard structured HTTP error payload returned by exception handlers."""

    model_config = ConfigDict(frozen=True)

    error: str
    detail: str


class UnreachableMatrixErrorResponse(StructuredErrorResponse):
    """Structured HTTP 422 payload when unreachable pairs block optimization."""

    model_config = ConfigDict(frozen=True)

    unreachable_pairs: list[UnreachablePairResponse]
