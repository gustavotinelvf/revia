from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import cast

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money
from app.domain.value_objects.result import OptimizationResult
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.geographic.address import build_geocoding_address
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    GeocodeResult,
    RouteGeometry,
    SnapResult,
)
from app.geographic.exceptions import GeographicErrorCode
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem

_MAX_GEOCODE_LIMIT = 10
_ZERO = Decimal(0)


def _empty_penalties() -> Mapping[str, Money]:
    return MappingProxyType({})


def _empty_route_geometries() -> Mapping[str, RouteGeometry]:
    return MappingProxyType({})


def _ensure_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _ensure_optional_str(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise DomainValidationError(f"{field_name} must be a string or None.")
    stripped = value.strip()
    return stripped if stripped else None


def _ensure_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise DomainValidationError(f"{field_name} must be a boolean.")
    return value


def _ensure_non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise DomainValidationError(
            f"{field_name} must be a non-negative integer (>= 0)."
        )
    return value


def _ensure_optional_non_negative_decimal(
    value: object,
    field_name: str,
) -> Decimal | None:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, Decimal)
        or not value.is_finite()
        or value < _ZERO
    ):
        raise DomainValidationError(
            f"{field_name} must be a finite non-negative Decimal or None."
        )
    return value


def _ensure_non_negative_decimal(value: object, field_name: str) -> Decimal:
    if (
        isinstance(value, bool)
        or not isinstance(value, Decimal)
        or not value.is_finite()
        or value < _ZERO
    ):
        raise DomainValidationError(
            f"{field_name} must be a finite non-negative Decimal."
        )
    return value


def _ensure_instance[T](
    value: object,
    expected_type: type[T],
    field_name: str,
) -> T:
    if not isinstance(value, expected_type):
        raise DomainValidationError(
            f"{field_name} must be a {expected_type.__name__} instance."
        )
    return value


def _ensure_optional_instance[T](
    value: object,
    expected_type: type[T],
    field_name: str,
) -> T | None:
    if value is None:
        return None
    if not isinstance(value, expected_type):
        raise DomainValidationError(
            f"{field_name} must be a {expected_type.__name__} instance or None."
        )
    return value


def _ensure_limit(value: object, field_name: str) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < 1
        or value > _MAX_GEOCODE_LIMIT
    ):
        raise DomainValidationError(
            f"{field_name} must be an integer between 1 and {_MAX_GEOCODE_LIMIT} inclusive."
        )
    return value


def _ensure_coordinate(value: object, field_name: str) -> Coordinate:
    return _ensure_instance(value, Coordinate, field_name)


def _ensure_sequence_not_str(value: object, field_name: str) -> Sequence[object]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise DomainValidationError(
            f"{field_name} must be a sequence (str and bytes are not allowed)."
        )
    return cast(Sequence[object], value)


def _ensure_mapping(value: object, field_name: str) -> Mapping[object, object]:
    if not isinstance(value, Mapping):
        raise DomainValidationError(f"{field_name} must be a mapping.")
    return cast(Mapping[object, object], value)


class GeocodeLookupStatus(StrEnum):
    """Classification of a forward geocoding lookup for human review."""

    NOT_FOUND = "NOT_FOUND"
    MATCHED = "MATCHED"
    AMBIGUOUS = "AMBIGUOUS"


class EnrichmentStatus(StrEnum):
    """Cartographic route geometry enrichment outcome, independent of solver status."""

    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


@dataclass(frozen=True, slots=True)
class GeographicWarning:
    """Structured advisory warning produced by geographic application use cases."""

    code: str
    message: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "code", _ensure_non_empty_str(self.code, "GeographicWarning.code")
        )
        object.__setattr__(
            self,
            "message",
            _ensure_non_empty_str(self.message, "GeographicWarning.message"),
        )


def _ensure_warnings(value: object, field_name: str) -> tuple[GeographicWarning, ...]:
    seq = _ensure_sequence_not_str(value, field_name)
    items: list[GeographicWarning] = []
    for idx, item in enumerate(seq):
        if not isinstance(item, GeographicWarning):
            raise DomainValidationError(
                f"{field_name}[{idx}] must be a GeographicWarning instance."
            )
        items.append(item)
    return tuple(items)


@dataclass(frozen=True, slots=True)
class StructuredAddress:
    """Structured geographic-only postal address input (excluding PII)."""

    street: str
    number: str | None = None
    neighborhood: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "street",
            _ensure_non_empty_str(self.street, "StructuredAddress.street"),
        )
        object.__setattr__(
            self,
            "number",
            _ensure_optional_str(self.number, "StructuredAddress.number"),
        )
        object.__setattr__(
            self,
            "neighborhood",
            _ensure_optional_str(self.neighborhood, "StructuredAddress.neighborhood"),
        )
        object.__setattr__(
            self,
            "city",
            _ensure_optional_str(self.city, "StructuredAddress.city"),
        )
        object.__setattr__(
            self,
            "state",
            _ensure_optional_str(self.state, "StructuredAddress.state"),
        )
        object.__setattr__(
            self,
            "postal_code",
            _ensure_optional_str(self.postal_code, "StructuredAddress.postal_code"),
        )
        object.__setattr__(
            self,
            "country",
            _ensure_optional_str(self.country, "StructuredAddress.country"),
        )

    def to_query(self) -> str:
        """Build a sanitized single-line address string using geographic helpers."""
        return build_geocoding_address(
            street=self.street,
            number=self.number,
            neighborhood=self.neighborhood,
            city=self.city,
            state=self.state,
            postal_code=self.postal_code,
            country=self.country,
        )


@dataclass(frozen=True, slots=True)
class GeocodeAddressInput:
    """Input contract for GeocodeAddressUseCase (free-text OR structured address)."""

    query: str | None = None
    structured_address: StructuredAddress | None = None
    limit: int = 5

    def __post_init__(self) -> None:
        has_query = self.query is not None
        has_structured = self.structured_address is not None
        if has_query == has_structured:
            raise DomainValidationError(
                "Provide exactly one of 'query' or 'structured_address'."
            )
        if self.query is not None:
            object.__setattr__(
                self,
                "query",
                _ensure_non_empty_str(self.query, "GeocodeAddressInput.query"),
            )
        _ensure_optional_instance(
            self.structured_address,
            StructuredAddress,
            "GeocodeAddressInput.structured_address",
        )
        _ensure_limit(self.limit, "GeocodeAddressInput.limit")


@dataclass(frozen=True, slots=True)
class GeocodeAddressOutput:
    """Output of GeocodeAddressUseCase; human confirmation remains mandatory."""

    status: GeocodeLookupStatus
    query: str
    candidates: tuple[GeocodeResult, ...] = ()
    warnings: tuple[GeographicWarning, ...] = ()
    requires_human_confirmation: bool = True

    def __post_init__(self) -> None:
        _ensure_instance(
            self.status, GeocodeLookupStatus, "GeocodeAddressOutput.status"
        )
        object.__setattr__(
            self,
            "query",
            _ensure_non_empty_str(self.query, "GeocodeAddressOutput.query"),
        )
        seq = _ensure_sequence_not_str(
            self.candidates, "GeocodeAddressOutput.candidates"
        )
        validated_candidates: list[GeocodeResult] = []
        for idx, item in enumerate(seq):
            if not isinstance(item, GeocodeResult):
                raise DomainValidationError(
                    f"GeocodeAddressOutput.candidates[{idx}] must be a GeocodeResult instance."
                )
            validated_candidates.append(item)
        candidates_tuple = tuple(validated_candidates)
        validated_warnings = _ensure_warnings(
            self.warnings, "GeocodeAddressOutput.warnings"
        )
        _ensure_bool(
            self.requires_human_confirmation,
            "GeocodeAddressOutput.requires_human_confirmation",
        )

        if self.status is GeocodeLookupStatus.NOT_FOUND and candidates_tuple:
            raise DomainValidationError(
                "NOT_FOUND geocoding output must not contain candidates."
            )
        if self.status is GeocodeLookupStatus.MATCHED and len(candidates_tuple) != 1:
            raise DomainValidationError(
                "MATCHED geocoding output must contain exactly one candidate."
            )
        if self.status is GeocodeLookupStatus.AMBIGUOUS and not candidates_tuple:
            raise DomainValidationError(
                "AMBIGUOUS geocoding output must contain at least one candidate."
            )

        object.__setattr__(self, "candidates", candidates_tuple)
        object.__setattr__(self, "warnings", validated_warnings)


@dataclass(frozen=True, slots=True)
class SnapLocationOutput:
    """Output of SnapLocationUseCase preserving original and snapped coordinates."""

    original_coordinate: Coordinate
    snapped_coordinate: Coordinate
    snap_distance_meters: Decimal
    road_name: str | None = None
    warnings: tuple[GeographicWarning, ...] = ()

    def __post_init__(self) -> None:
        _ensure_coordinate(
            self.original_coordinate, "SnapLocationOutput.original_coordinate"
        )
        _ensure_coordinate(
            self.snapped_coordinate, "SnapLocationOutput.snapped_coordinate"
        )
        _ensure_non_negative_decimal(
            self.snap_distance_meters, "SnapLocationOutput.snap_distance_meters"
        )
        object.__setattr__(
            self,
            "road_name",
            _ensure_optional_str(self.road_name, "SnapLocationOutput.road_name"),
        )
        object.__setattr__(
            self,
            "warnings",
            _ensure_warnings(self.warnings, "SnapLocationOutput.warnings"),
        )

    @property
    def has_distance_warning(self) -> bool:
        return any(
            warning.code == "SNAP_DISTANCE_EXCEEDED" for warning in self.warnings
        )

    @classmethod
    def from_snap_result(
        cls,
        snap_result: SnapResult,
        *,
        warnings: Sequence[GeographicWarning] = (),
    ) -> SnapLocationOutput:
        validated = _ensure_instance(snap_result, SnapResult, "snap_result")
        return cls(
            original_coordinate=validated.original_coordinate,
            snapped_coordinate=validated.snapped_coordinate,
            snap_distance_meters=validated.snap_distance_meters,
            road_name=validated.road_name,
            warnings=tuple(warnings),
        )


@dataclass(frozen=True, slots=True)
class NamedCoordinate:
    """Location identifier paired with a single geographic coordinate."""

    location_id: str
    coordinate: Coordinate

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "location_id",
            _ensure_non_empty_str(self.location_id, "NamedCoordinate.location_id"),
        )
        _ensure_coordinate(self.coordinate, "NamedCoordinate.coordinate")


@dataclass(frozen=True, slots=True)
class ConfirmedLocation:
    """Human-confirmed location separating original and road-snapped coordinates.

    Matrices and optimization always use ``snapped_coordinate`` exclusively while
    retaining ``original_coordinate`` for traceability and UI visualization.
    """

    location_id: str
    original_coordinate: Coordinate
    snapped_coordinate: Coordinate
    snap_distance_meters: Decimal | None = None
    road_name: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "location_id",
            _ensure_non_empty_str(self.location_id, "ConfirmedLocation.location_id"),
        )
        _ensure_coordinate(
            self.original_coordinate, "ConfirmedLocation.original_coordinate"
        )
        _ensure_coordinate(
            self.snapped_coordinate, "ConfirmedLocation.snapped_coordinate"
        )
        _ensure_optional_non_negative_decimal(
            self.snap_distance_meters, "ConfirmedLocation.snap_distance_meters"
        )
        object.__setattr__(
            self,
            "road_name",
            _ensure_optional_str(self.road_name, "ConfirmedLocation.road_name"),
        )

    def to_named_snapped_coordinate(self) -> NamedCoordinate:
        """Return the location mapped to its snapped coordinate for routing."""
        return NamedCoordinate(
            location_id=self.location_id,
            coordinate=self.snapped_coordinate,
        )


@dataclass(frozen=True, slots=True)
class UnreachableLocationPair:
    """Directed origin-destination pair lacking a routable path in the road graph."""

    origin_id: str
    destination_id: str
    origin_index: int
    destination_index: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "origin_id",
            _ensure_non_empty_str(self.origin_id, "UnreachableLocationPair.origin_id"),
        )
        object.__setattr__(
            self,
            "destination_id",
            _ensure_non_empty_str(
                self.destination_id, "UnreachableLocationPair.destination_id"
            ),
        )
        _ensure_non_negative_int(
            self.origin_index, "UnreachableLocationPair.origin_index"
        )
        _ensure_non_negative_int(
            self.destination_index, "UnreachableLocationPair.destination_index"
        )


class UnreachableLocationsError(Exception):
    """Application error raised when unreachable pairs block geographic optimization."""

    def __init__(
        self,
        unreachable_pairs: Sequence[UnreachableLocationPair],
    ) -> None:
        seq = _ensure_sequence_not_str(unreachable_pairs, "unreachable_pairs")
        validated: list[UnreachableLocationPair] = []
        for idx, item in enumerate(seq):
            if not isinstance(item, UnreachableLocationPair):
                raise DomainValidationError(
                    f"unreachable_pairs[{idx}] must be an UnreachableLocationPair instance."
                )
            validated.append(item)
        if not validated:
            raise DomainValidationError(
                "UnreachableLocationsError requires at least one unreachable pair."
            )
        self.unreachable_pairs: tuple[UnreachableLocationPair, ...] = tuple(validated)
        formatted = ", ".join(
            f"{pair.origin_id} -> {pair.destination_id}"
            for pair in self.unreachable_pairs
        )
        super().__init__(
            "Cannot optimize geographic scenario because the directed travel matrix "
            f"contains unreachable pairs: {formatted}."
        )


@dataclass(frozen=True, slots=True)
class BuildTravelMatrixOutput:
    """Output of BuildTravelMatrixUseCase preserving order and unreachable pairs."""

    location_ids: tuple[str, ...]
    distance_matrix: DistanceMatrix
    unreachable_pairs: tuple[UnreachableLocationPair, ...] = ()
    travel_matrix: TravelMatrix | None = None

    def __post_init__(self) -> None:
        ids_seq = _ensure_sequence_not_str(
            self.location_ids, "BuildTravelMatrixOutput.location_ids"
        )
        normalized_ids: list[str] = []
        seen_ids: set[str] = set()
        for idx, item in enumerate(ids_seq):
            clean = _ensure_non_empty_str(
                item, f"BuildTravelMatrixOutput.location_ids[{idx}]"
            )
            if clean in seen_ids:
                raise DomainValidationError(
                    f"Duplicate location_id in BuildTravelMatrixOutput: {clean!r}."
                )
            seen_ids.add(clean)
            normalized_ids.append(clean)
        if not normalized_ids:
            raise DomainValidationError(
                "BuildTravelMatrixOutput.location_ids must not be empty."
            )
        ids_tuple = tuple(normalized_ids)

        _ensure_instance(
            self.distance_matrix,
            DistanceMatrix,
            "BuildTravelMatrixOutput.distance_matrix",
        )
        if not self.distance_matrix.is_square:
            raise DomainValidationError(
                "BuildTravelMatrixOutput.distance_matrix must be square."
            )
        if len(self.distance_matrix.origins) != len(ids_tuple):
            raise DomainValidationError(
                "BuildTravelMatrixOutput.location_ids length must match "
                "distance_matrix dimension."
            )

        pairs_seq = _ensure_sequence_not_str(
            self.unreachable_pairs, "BuildTravelMatrixOutput.unreachable_pairs"
        )
        validated_pairs: list[UnreachableLocationPair] = []
        for idx, pair in enumerate(pairs_seq):
            if not isinstance(pair, UnreachableLocationPair):
                raise DomainValidationError(
                    f"BuildTravelMatrixOutput.unreachable_pairs[{idx}] must be an "
                    "UnreachableLocationPair instance."
                )
            validated_pairs.append(pair)
        pairs_tuple = tuple(validated_pairs)

        _ensure_optional_instance(
            self.travel_matrix,
            TravelMatrix,
            "BuildTravelMatrixOutput.travel_matrix",
        )

        if pairs_tuple and self.travel_matrix is not None:
            raise DomainValidationError(
                "travel_matrix must be None when unreachable_pairs are present."
            )
        if not pairs_tuple and self.travel_matrix is None:
            raise DomainValidationError(
                "travel_matrix must be provided when there are no unreachable pairs."
            )
        if (
            self.travel_matrix is not None
            and self.travel_matrix.location_ids != ids_tuple
        ):
            raise DomainValidationError(
                "travel_matrix.location_ids must match BuildTravelMatrixOutput.location_ids."
            )

        object.__setattr__(self, "location_ids", ids_tuple)
        object.__setattr__(self, "unreachable_pairs", pairs_tuple)

    @property
    def is_routable(self) -> bool:
        return len(self.unreachable_pairs) == 0 and self.travel_matrix is not None


@dataclass(frozen=True, slots=True)
class RouteGeometryFailure:
    """Explicit failure record when cartographic enrichment fails for a vehicle route."""

    vehicle_id: str
    error_code: GeographicErrorCode
    message: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "vehicle_id",
            _ensure_non_empty_str(self.vehicle_id, "RouteGeometryFailure.vehicle_id"),
        )
        _ensure_instance(
            self.error_code, GeographicErrorCode, "RouteGeometryFailure.error_code"
        )
        object.__setattr__(
            self,
            "message",
            _ensure_non_empty_str(self.message, "RouteGeometryFailure.message"),
        )


@dataclass(frozen=True, slots=True)
class RouteEnrichmentResult:
    """Immutable outcome of cartographic route geometry enrichment."""

    status: EnrichmentStatus
    route_geometries: Mapping[str, RouteGeometry] = field(
        default_factory=_empty_route_geometries
    )
    failures: tuple[RouteGeometryFailure, ...] = ()

    def __post_init__(self) -> None:
        _ensure_instance(self.status, EnrichmentStatus, "RouteEnrichmentResult.status")
        raw_map = _ensure_mapping(
            self.route_geometries, "RouteEnrichmentResult.route_geometries"
        )
        geometries: dict[str, RouteGeometry] = {}
        for key, value in raw_map.items():
            clean_key = _ensure_non_empty_str(
                key, "RouteEnrichmentResult.route_geometries key"
            )
            if not isinstance(value, RouteGeometry):
                raise DomainValidationError(
                    f"RouteEnrichmentResult.route_geometries[{clean_key!r}] must be a "
                    "RouteGeometry instance."
                )
            geometries[clean_key] = value

        failures_seq = _ensure_sequence_not_str(
            self.failures, "RouteEnrichmentResult.failures"
        )
        validated_failures: list[RouteGeometryFailure] = []
        seen_failed_vehicles: set[str] = set()
        for idx, item in enumerate(failures_seq):
            if not isinstance(item, RouteGeometryFailure):
                raise DomainValidationError(
                    f"RouteEnrichmentResult.failures[{idx}] must be a "
                    "RouteGeometryFailure instance."
                )
            if item.vehicle_id in seen_failed_vehicles:
                raise DomainValidationError(
                    f"Duplicate failure vehicle_id in RouteEnrichmentResult: {item.vehicle_id!r}."
                )
            if item.vehicle_id in geometries:
                raise DomainValidationError(
                    f"Vehicle {item.vehicle_id!r} cannot appear in both "
                    "route_geometries and failures."
                )
            seen_failed_vehicles.add(item.vehicle_id)
            validated_failures.append(item)
        failures_tuple = tuple(validated_failures)

        if self.status is EnrichmentStatus.SKIPPED and (geometries or failures_tuple):
            raise DomainValidationError(
                "SKIPPED enrichment must not contain route geometries or failures."
            )
        if self.status is EnrichmentStatus.COMPLETE and (
            not geometries or failures_tuple
        ):
            raise DomainValidationError(
                "COMPLETE enrichment must contain at least one geometry and no failures."
            )
        if self.status is EnrichmentStatus.PARTIAL and (
            not geometries or not failures_tuple
        ):
            raise DomainValidationError(
                "PARTIAL enrichment must contain both geometries and failures."
            )
        if self.status is EnrichmentStatus.FAILED and (
            geometries or not failures_tuple
        ):
            raise DomainValidationError(
                "FAILED enrichment must contain at least one failure and no geometries."
            )

        object.__setattr__(self, "route_geometries", MappingProxyType(geometries))
        object.__setattr__(self, "failures", failures_tuple)


@dataclass(frozen=True, slots=True)
class GeographicOptimizationInput:
    """Validated input contract for RunGeographicOptimizationUseCase."""

    depot: Depot
    depot_location: ConfirmedLocation
    vehicles: tuple[Vehicle, ...]
    deliveries: tuple[Delivery, ...]
    delivery_locations: tuple[ConfirmedLocation, ...]
    mandatory_delivery_ids: frozenset[str]
    solver_config: SolverConfig
    penalties: Mapping[str, Money] = field(default_factory=_empty_penalties)
    include_route_geometries: bool = True

    def __post_init__(self) -> None:
        _ensure_instance(self.depot, Depot, "GeographicOptimizationInput.depot")
        _ensure_instance(
            self.depot_location,
            ConfirmedLocation,
            "GeographicOptimizationInput.depot_location",
        )
        if self.depot_location.location_id != self.depot.depot_id:
            raise DomainValidationError(
                f"depot_location.location_id ({self.depot_location.location_id!r}) "
                f"must match depot.depot_id ({self.depot.depot_id!r})."
            )

        vehicles_seq = _ensure_sequence_not_str(
            self.vehicles, "GeographicOptimizationInput.vehicles"
        )
        validated_vehicles: list[Vehicle] = []
        for idx, vehicle in enumerate(vehicles_seq):
            if not isinstance(vehicle, Vehicle):
                raise DomainValidationError(
                    f"GeographicOptimizationInput.vehicles[{idx}] must be a Vehicle instance."
                )
            validated_vehicles.append(vehicle)

        deliveries_seq = _ensure_sequence_not_str(
            self.deliveries, "GeographicOptimizationInput.deliveries"
        )
        validated_deliveries: list[Delivery] = []
        seen_delivery_ids: set[str] = set()
        for idx, delivery in enumerate(deliveries_seq):
            if not isinstance(delivery, Delivery):
                raise DomainValidationError(
                    f"GeographicOptimizationInput.deliveries[{idx}] must be a Delivery instance."
                )
            if delivery.delivery_id == self.depot.depot_id:
                raise DomainValidationError(
                    f"Delivery ID {delivery.delivery_id!r} cannot collide with depot_id."
                )
            if delivery.delivery_id in seen_delivery_ids:
                raise DomainValidationError(
                    f"Duplicate delivery_id in GeographicOptimizationInput: "
                    f"{delivery.delivery_id!r}."
                )
            seen_delivery_ids.add(delivery.delivery_id)
            validated_deliveries.append(delivery)
        if not validated_deliveries:
            raise DomainValidationError(
                "GeographicOptimizationInput must contain at least one delivery."
            )

        locations_seq = _ensure_sequence_not_str(
            self.delivery_locations, "GeographicOptimizationInput.delivery_locations"
        )
        validated_locations: list[ConfirmedLocation] = []
        seen_location_ids: set[str] = set()
        for idx, location in enumerate(locations_seq):
            if not isinstance(location, ConfirmedLocation):
                raise DomainValidationError(
                    f"GeographicOptimizationInput.delivery_locations[{idx}] must be a "
                    "ConfirmedLocation instance."
                )
            if location.location_id == self.depot.depot_id:
                raise DomainValidationError(
                    "delivery_locations must not contain the depot_id "
                    f"({self.depot.depot_id!r})."
                )
            if location.location_id in seen_location_ids:
                raise DomainValidationError(
                    f"Duplicate location_id in delivery_locations: {location.location_id!r}."
                )
            seen_location_ids.add(location.location_id)
            validated_locations.append(location)

        missing_locations = sorted(seen_delivery_ids - seen_location_ids)
        extra_locations = sorted(seen_location_ids - seen_delivery_ids)
        if missing_locations:
            raise DomainValidationError(
                "Missing confirmed geographic locations for deliveries: "
                f"{missing_locations}."
            )
        if extra_locations:
            raise DomainValidationError(
                "Unexpected confirmed geographic locations with no matching delivery: "
                f"{extra_locations}."
            )

        if isinstance(self.mandatory_delivery_ids, (str, bytes, bytearray)):
            raise DomainValidationError(
                "mandatory_delivery_ids must be a collection of delivery IDs."
            )
        mandatory_ids: set[str] = set()
        for raw_id in self.mandatory_delivery_ids:
            mandatory_ids.add(_ensure_non_empty_str(raw_id, "mandatory_delivery_ids"))

        _ensure_instance(
            self.solver_config,
            SolverConfig,
            "GeographicOptimizationInput.solver_config",
        )

        raw_penalties = _ensure_mapping(
            self.penalties, "GeographicOptimizationInput.penalties"
        )
        validated_penalties: dict[str, Money] = {}
        for key, value in raw_penalties.items():
            clean_key = _ensure_non_empty_str(
                key, "GeographicOptimizationInput.penalties key"
            )
            if not isinstance(value, Money):
                raise DomainValidationError(
                    f"GeographicOptimizationInput.penalties[{clean_key!r}] must be a "
                    "Money instance."
                )
            validated_penalties[clean_key] = value

        _ensure_bool(
            self.include_route_geometries,
            "GeographicOptimizationInput.include_route_geometries",
        )

        object.__setattr__(self, "vehicles", tuple(validated_vehicles))
        object.__setattr__(self, "deliveries", tuple(validated_deliveries))
        object.__setattr__(self, "delivery_locations", tuple(validated_locations))
        object.__setattr__(self, "mandatory_delivery_ids", frozenset(mandatory_ids))
        object.__setattr__(self, "penalties", MappingProxyType(validated_penalties))


@dataclass(frozen=True, slots=True)
class GeographicOptimizationOutput:
    """Complete outcome separating mathematical optimization from cartographic enrichment."""

    problem: HVRPProblem
    optimization_result: OptimizationResult
    matrix_output: BuildTravelMatrixOutput
    enrichment: RouteEnrichmentResult
    locations_by_id: Mapping[str, ConfirmedLocation]

    def __post_init__(self) -> None:
        _ensure_instance(
            self.problem, HVRPProblem, "GeographicOptimizationOutput.problem"
        )
        _ensure_instance(
            self.optimization_result,
            OptimizationResult,
            "GeographicOptimizationOutput.optimization_result",
        )
        _ensure_instance(
            self.matrix_output,
            BuildTravelMatrixOutput,
            "GeographicOptimizationOutput.matrix_output",
        )
        _ensure_instance(
            self.enrichment,
            RouteEnrichmentResult,
            "GeographicOptimizationOutput.enrichment",
        )
        raw_locations = _ensure_mapping(
            self.locations_by_id, "GeographicOptimizationOutput.locations_by_id"
        )
        normalized_locations: dict[str, ConfirmedLocation] = {}
        for key, value in raw_locations.items():
            clean_key = _ensure_non_empty_str(
                key, "GeographicOptimizationOutput.locations_by_id key"
            )
            if not isinstance(value, ConfirmedLocation):
                raise DomainValidationError(
                    f"GeographicOptimizationOutput.locations_by_id[{clean_key!r}] "
                    "must be a ConfirmedLocation instance."
                )
            if value.location_id != clean_key:
                raise DomainValidationError(
                    f"Location key {clean_key!r} does not match "
                    f"ConfirmedLocation.location_id {value.location_id!r}."
                )
            normalized_locations[clean_key] = value
        object.__setattr__(
            self, "locations_by_id", MappingProxyType(normalized_locations)
        )
