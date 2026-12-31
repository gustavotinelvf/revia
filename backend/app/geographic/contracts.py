from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import cast

from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.travel_matrix import TravelMatrix

_MIN_LATITUDE = Decimal(-90)
_MAX_LATITUDE = Decimal(90)
_MIN_LONGITUDE = Decimal(-180)
_MAX_LONGITUDE = Decimal(180)
_ZERO = Decimal(0)
_ONE = Decimal(1)


def _ensure_int_index(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainValidationError(f"{field_name} must be an integer.")
    return value


def _ensure_finite_decimal(value: object, field_name: str) -> Decimal:
    if (
        isinstance(value, bool)
        or not isinstance(value, Decimal)
        or not value.is_finite()
    ):
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    return value


def _ensure_non_negative_decimal(value: object, field_name: str) -> Decimal:
    validated = _ensure_finite_decimal(value, field_name)
    if validated < _ZERO:
        raise DomainValidationError(f"{field_name} must be non-negative (>= 0).")
    return validated


def _ensure_optional_unit_interval_decimal(
    value: object,
    field_name: str,
) -> Decimal | None:
    if value is None:
        return None
    validated = _ensure_finite_decimal(value, field_name)
    if validated < _ZERO or validated > _ONE:
        raise DomainValidationError(f"{field_name} must be between 0 and 1 inclusive.")
    return validated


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


def _ensure_coordinate(value: object, field_name: str) -> Coordinate:
    if not isinstance(value, Coordinate):
        raise DomainValidationError(f"{field_name} must be a Coordinate instance.")
    return value


def _ensure_coordinate_tuple(
    values: object,
    field_name: str,
    *,
    min_length: int = 1,
) -> tuple[Coordinate, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise DomainValidationError(
            f"{field_name} must be a sequence of Coordinate instances."
        )
    seq = cast(Sequence[object], values)
    coords = tuple(
        _ensure_coordinate(item, f"{field_name}[{idx}]") for idx, item in enumerate(seq)
    )
    if len(coords) < min_length:
        raise DomainValidationError(
            f"{field_name} must contain at least {min_length} coordinate(s)."
        )
    return coords


def _ensure_optional_snapped_tuple(
    values: object,
    expected_length: int,
    field_name: str,
) -> tuple[Coordinate | None, ...] | None:
    if values is None:
        return None
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise DomainValidationError(
            f"{field_name} must be a sequence of Coordinate or None."
        )
    seq = cast(Sequence[object], values)
    result: list[Coordinate | None] = []
    for idx, item in enumerate(seq):
        if item is None:
            result.append(None)
        else:
            result.append(_ensure_coordinate(item, f"{field_name}[{idx}]"))
    if len(result) != expected_length:
        raise DomainValidationError(
            f"{field_name} length ({len(result)}) must match expected length "
            f"({expected_length})."
        )
    return tuple(result)


def _validate_nullable_matrix(
    raw_matrix: object,
    expected_rows: int,
    expected_cols: int,
    field_name: str,
) -> tuple[tuple[Decimal | None, ...], ...]:
    if isinstance(raw_matrix, (str, bytes)) or not isinstance(raw_matrix, Sequence):
        raise DomainValidationError(f"{field_name} must be a 2D sequence.")
    matrix_seq = cast(Sequence[object], raw_matrix)
    if len(matrix_seq) != expected_rows:
        raise DomainValidationError(
            f"{field_name} row count ({len(matrix_seq)}) must match "
            f"origin count ({expected_rows})."
        )

    rows: list[tuple[Decimal | None, ...]] = []
    for row_idx, raw_row in enumerate(matrix_seq):
        if isinstance(raw_row, (str, bytes)) or not isinstance(raw_row, Sequence):
            raise DomainValidationError(f"{field_name}[{row_idx}] must be a sequence.")
        row_seq = cast(Sequence[object], raw_row)
        if len(row_seq) != expected_cols:
            raise DomainValidationError(
                f"{field_name}[{row_idx}] length ({len(row_seq)}) must match "
                f"destination count ({expected_cols})."
            )
        cells: list[Decimal | None] = []
        for col_idx, cell in enumerate(row_seq):
            if cell is None:
                cells.append(None)
            else:
                cells.append(
                    _ensure_non_negative_decimal(
                        cell, f"{field_name}[{row_idx}][{col_idx}]"
                    )
                )
        rows.append(tuple(cells))
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class Coordinate:
    """Immutable WGS84 geographic coordinate with unambiguous latitude and longitude."""

    latitude: Decimal
    longitude: Decimal

    def __post_init__(self) -> None:
        lat = _ensure_finite_decimal(self.latitude, "latitude")
        lon = _ensure_finite_decimal(self.longitude, "longitude")
        if lat < _MIN_LATITUDE or lat > _MAX_LATITUDE:
            raise DomainValidationError(
                f"latitude must be within [-90, 90], got {lat}."
            )
        if lon < _MIN_LONGITUDE or lon > _MAX_LONGITUDE:
            raise DomainValidationError(
                f"longitude must be within [-180, 180], got {lon}."
            )

    def to_lon_lat(self) -> tuple[Decimal, Decimal]:
        """Return (longitude, latitude) for GeoJSON and routing APIs."""
        return (self.longitude, self.latitude)

    def to_lat_lon(self) -> tuple[Decimal, Decimal]:
        """Return (latitude, longitude)."""
        return (self.latitude, self.longitude)


@dataclass(frozen=True, slots=True)
class GeocodeResult:
    """Provider-independent result of forward address geocoding."""

    query: str
    coordinate: Coordinate
    formatted_address: str
    confidence: Decimal | None = None
    confidence_city_level: Decimal | None = None
    confidence_street_level: Decimal | None = None
    confidence_building_level: Decimal | None = None
    match_type: str | None = None
    result_type: str | None = None
    country_code: str | None = None
    city: str | None = None
    postcode: str | None = None
    provider: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "query", _ensure_non_empty_str(self.query, "query"))
        _ensure_coordinate(self.coordinate, "coordinate")
        object.__setattr__(
            self,
            "formatted_address",
            _ensure_non_empty_str(self.formatted_address, "formatted_address"),
        )
        object.__setattr__(
            self,
            "confidence",
            _ensure_optional_unit_interval_decimal(self.confidence, "confidence"),
        )
        object.__setattr__(
            self,
            "confidence_city_level",
            _ensure_optional_unit_interval_decimal(
                self.confidence_city_level, "confidence_city_level"
            ),
        )
        object.__setattr__(
            self,
            "confidence_street_level",
            _ensure_optional_unit_interval_decimal(
                self.confidence_street_level, "confidence_street_level"
            ),
        )
        object.__setattr__(
            self,
            "confidence_building_level",
            _ensure_optional_unit_interval_decimal(
                self.confidence_building_level, "confidence_building_level"
            ),
        )
        object.__setattr__(
            self, "match_type", _ensure_optional_str(self.match_type, "match_type")
        )
        object.__setattr__(
            self, "result_type", _ensure_optional_str(self.result_type, "result_type")
        )
        country = _ensure_optional_str(self.country_code, "country_code")
        object.__setattr__(
            self, "country_code", country.lower() if country is not None else None
        )
        object.__setattr__(self, "city", _ensure_optional_str(self.city, "city"))
        object.__setattr__(
            self, "postcode", _ensure_optional_str(self.postcode, "postcode")
        )
        object.__setattr__(
            self, "provider", _ensure_optional_str(self.provider, "provider")
        )


@dataclass(frozen=True, slots=True)
class SnapResult:
    """Result of snapping a geographic coordinate onto the routable road network."""

    original_coordinate: Coordinate
    snapped_coordinate: Coordinate
    snap_distance_meters: Decimal
    road_name: str | None = None

    def __post_init__(self) -> None:
        _ensure_coordinate(self.original_coordinate, "original_coordinate")
        _ensure_coordinate(self.snapped_coordinate, "snapped_coordinate")
        _ensure_non_negative_decimal(self.snap_distance_meters, "snap_distance_meters")
        object.__setattr__(
            self, "road_name", _ensure_optional_str(self.road_name, "road_name")
        )


@dataclass(frozen=True, slots=True)
class DistanceMatrix:
    """Directed, provider-independent geographic distance and optional duration matrix.

    Cells may be ``None`` when no routable path exists between an origin and a
    destination. Unreachable pairs are never replaced by straight-line estimates.
    """

    origins: tuple[Coordinate, ...]
    destinations: tuple[Coordinate, ...]
    distances: tuple[tuple[Decimal | None, ...], ...]
    distance_unit: str = "km"
    durations: tuple[tuple[Decimal | None, ...], ...] | None = None
    duration_unit: str | None = None
    snapped_origins: tuple[Coordinate | None, ...] | None = None
    snapped_destinations: tuple[Coordinate | None, ...] | None = None

    def __post_init__(self) -> None:
        validated_origins = _ensure_coordinate_tuple(
            self.origins, "origins", min_length=1
        )
        validated_destinations = _ensure_coordinate_tuple(
            self.destinations, "destinations", min_length=1
        )
        validated_unit = _ensure_non_empty_str(
            self.distance_unit, "distance_unit"
        ).lower()
        validated_distances = _validate_nullable_matrix(
            self.distances,
            len(validated_origins),
            len(validated_destinations),
            "distances",
        )

        validated_durations: tuple[tuple[Decimal | None, ...], ...] | None = None
        validated_duration_unit: str | None = None
        if self.durations is not None:
            if self.duration_unit is None:
                raise DomainValidationError(
                    "duration_unit must be provided when durations are present."
                )
            validated_duration_unit = _ensure_non_empty_str(
                self.duration_unit, "duration_unit"
            ).lower()
            validated_durations = _validate_nullable_matrix(
                self.durations,
                len(validated_origins),
                len(validated_destinations),
                "durations",
            )
        elif self.duration_unit is not None:
            raise DomainValidationError(
                "duration_unit cannot be set when durations are not provided."
            )

        snapped_o = _ensure_optional_snapped_tuple(
            self.snapped_origins, len(validated_origins), "snapped_origins"
        )
        snapped_d = _ensure_optional_snapped_tuple(
            self.snapped_destinations,
            len(validated_destinations),
            "snapped_destinations",
        )

        object.__setattr__(self, "origins", validated_origins)
        object.__setattr__(self, "destinations", validated_destinations)
        object.__setattr__(self, "distances", validated_distances)
        object.__setattr__(self, "distance_unit", validated_unit)
        object.__setattr__(self, "durations", validated_durations)
        object.__setattr__(self, "duration_unit", validated_duration_unit)
        object.__setattr__(self, "snapped_origins", snapped_o)
        object.__setattr__(self, "snapped_destinations", snapped_d)

    @property
    def is_square(self) -> bool:
        return len(self.origins) == len(self.destinations)

    def unreachable_pairs(self) -> tuple[tuple[int, int], ...]:
        """Return all (origin_idx, destination_idx) pairs lacking a routable distance."""
        pairs: list[tuple[int, int]] = []
        for row_idx, row in enumerate(self.distances):
            for col_idx, cell in enumerate(row):
                if cell is None:
                    pairs.append((row_idx, col_idx))
        return tuple(pairs)

    @property
    def has_unreachable_pairs(self) -> bool:
        return len(self.unreachable_pairs()) > 0

    def distance_between(
        self, origin_index: int, destination_index: int
    ) -> Decimal | None:
        """Return directed distance d(origin_index, destination_index), or None if unreachable."""
        o_idx = _ensure_int_index(origin_index, "origin_index")
        d_idx = _ensure_int_index(destination_index, "destination_index")
        if o_idx < 0 or o_idx >= len(self.origins):
            raise DomainValidationError(
                f"origin_index {o_idx} out of range [0, {len(self.origins) - 1}]."
            )
        if d_idx < 0 or d_idx >= len(self.destinations):
            raise DomainValidationError(
                f"destination_index {d_idx} out of range "
                f"[0, {len(self.destinations) - 1}]."
            )
        return self.distances[o_idx][d_idx]

    def duration_between(
        self, origin_index: int, destination_index: int
    ) -> Decimal | None:
        """Return directed travel duration t(origin_index, destination_index), if available."""
        if self.durations is None:
            raise DomainValidationError(
                "DistanceMatrix does not contain duration data."
            )
        o_idx = _ensure_int_index(origin_index, "origin_index")
        d_idx = _ensure_int_index(destination_index, "destination_index")
        if o_idx < 0 or o_idx >= len(self.origins):
            raise DomainValidationError(
                f"origin_index {o_idx} out of range [0, {len(self.origins) - 1}]."
            )
        if d_idx < 0 or d_idx >= len(self.destinations):
            raise DomainValidationError(
                f"destination_index {d_idx} out of range "
                f"[0, {len(self.destinations) - 1}]."
            )
        return self.durations[o_idx][d_idx]

    def to_travel_matrix(self, location_ids: Sequence[str]) -> TravelMatrix:
        """Convert a complete square DistanceMatrix into the HVRP domain TravelMatrix.

        Raises DomainValidationError when the matrix is rectangular, when
        ``location_ids`` length does not match, or when any pair is unreachable.
        Unreachable pairs are never filled with straight-line fallbacks.
        """
        if not self.is_square:
            raise DomainValidationError(
                "Only square DistanceMatrix instances can be converted to TravelMatrix."
            )
        if len(location_ids) != len(self.origins):
            raise DomainValidationError(
                f"location_ids length ({len(location_ids)}) must match matrix "
                f"dimension ({len(self.origins)})."
            )

        unreachable = self.unreachable_pairs()
        if unreachable:
            raise DomainValidationError(
                "Cannot build TravelMatrix from DistanceMatrix with unreachable pairs: "
                f"{list(unreachable)}."
            )

        complete_distances: list[tuple[Decimal, ...]] = []
        for row_idx, row in enumerate(self.distances):
            converted_row: list[Decimal] = []
            for col_idx, cell in enumerate(row):
                if cell is None:
                    raise DomainValidationError(
                        f"Unreachable distance at ({row_idx}, {col_idx})."
                    )
                converted_row.append(cell)
            complete_distances.append(tuple(converted_row))

        complete_durations: tuple[tuple[Decimal, ...], ...] | None = None
        if self.durations is not None:
            dur_rows: list[tuple[Decimal, ...]] = []
            for row_idx, row in enumerate(self.durations):
                converted_dur_row: list[Decimal] = []
                for col_idx, cell in enumerate(row):
                    if cell is None:
                        raise DomainValidationError(
                            "Cannot build TravelMatrix durations with unreachable pair "
                            f"at ({row_idx}, {col_idx})."
                        )
                    converted_dur_row.append(cell)
                dur_rows.append(tuple(converted_dur_row))
            complete_durations = tuple(dur_rows)

        return TravelMatrix(
            location_ids=tuple(location_ids),
            distances=tuple(complete_distances),
            distance_unit=self.distance_unit,
            durations=complete_durations,
            duration_unit=self.duration_unit,
        )


@dataclass(frozen=True, slots=True)
class RouteGeometry:
    """Immutable directed route geometry returned by a routing provider.

    Note: ``profile="driving"`` reflects standard passenger-car routing and does
    not guarantee compliance with heavy-truck weight, height, or axle limits.
    """

    waypoints: tuple[Coordinate, ...]
    snapped_waypoints: tuple[Coordinate, ...]
    coordinates: tuple[Coordinate, ...]
    distance: Decimal
    duration: Decimal
    distance_unit: str = "km"
    duration_unit: str = "s"
    profile: str = "driving"

    def __post_init__(self) -> None:
        validated_waypoints = _ensure_coordinate_tuple(
            self.waypoints, "waypoints", min_length=2
        )
        validated_snapped = _ensure_coordinate_tuple(
            self.snapped_waypoints, "snapped_waypoints", min_length=2
        )
        if len(validated_snapped) != len(validated_waypoints):
            raise DomainValidationError(
                f"snapped_waypoints length ({len(validated_snapped)}) must match "
                f"waypoints length ({len(validated_waypoints)})."
            )
        validated_coords = _ensure_coordinate_tuple(
            self.coordinates, "coordinates", min_length=2
        )
        _ensure_non_negative_decimal(self.distance, "distance")
        _ensure_non_negative_decimal(self.duration, "duration")
        validated_distance_unit = _ensure_non_empty_str(
            self.distance_unit, "distance_unit"
        ).lower()
        validated_duration_unit = _ensure_non_empty_str(
            self.duration_unit, "duration_unit"
        ).lower()
        validated_profile = _ensure_non_empty_str(self.profile, "profile").lower()

        object.__setattr__(self, "waypoints", validated_waypoints)
        object.__setattr__(self, "snapped_waypoints", validated_snapped)
        object.__setattr__(self, "coordinates", validated_coords)
        object.__setattr__(self, "distance_unit", validated_distance_unit)
        object.__setattr__(self, "duration_unit", validated_duration_unit)
        object.__setattr__(self, "profile", validated_profile)

    @property
    def geojson(self) -> dict[str, object]:
        """Return an RFC 7946 LineString GeoJSON dictionary with [lon, lat] positions."""
        return {
            "type": "LineString",
            "coordinates": [
                [float(coord.longitude), float(coord.latitude)]
                for coord in self.coordinates
            ],
        }
