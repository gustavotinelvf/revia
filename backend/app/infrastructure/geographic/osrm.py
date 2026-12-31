from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from decimal import Decimal
from types import TracebackType
from typing import Self, cast
from urllib.parse import urlparse

import httpx

from app.config.settings import Settings
from app.domain.exact_decimal import exact_mul
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    RouteGeometry,
    SnapResult,
)
from app.geographic.exceptions import GeographicErrorCode, RoutingError

_METERS_TO_KM = Decimal("0.001")
_MAX_TIMEOUT_SECONDS = 300.0
_PROFILE_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
_ZERO = Decimal(0)


def _classify_osrm_error_code(
    osrm_code: object,
    status_code: int,
) -> GeographicErrorCode:
    if osrm_code == "NoSegment":
        return GeographicErrorCode.NO_ROUTABLE_SEGMENT
    if osrm_code == "NoRoute":
        return GeographicErrorCode.NO_ROUTE
    if status_code >= 500:
        return GeographicErrorCode.PROVIDER_UNAVAILABLE
    return GeographicErrorCode.PROVIDER_ERROR


def _validate_base_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError("base_url must be a non-empty HTTP(S) URL string.")
    cleaned = value.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DomainValidationError("base_url must be a valid http:// or https:// URL.")
    if parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise DomainValidationError(
            "base_url must not contain credentials, query parameters, or fragments."
        )
    return cleaned


def _validate_timeout(value: object) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) <= 0
        or float(value) > _MAX_TIMEOUT_SECONDS
    ):
        raise DomainValidationError(
            f"timeout_seconds must be a finite number in (0, {_MAX_TIMEOUT_SECONDS}]."
        )
    return float(value)


def _validate_profile(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError("profile must be a non-empty string.")
    cleaned = value.strip()
    if not _PROFILE_PATTERN.match(cleaned):
        raise DomainValidationError(
            f"profile contains unsupported characters: {cleaned!r}."
        )
    return cleaned


def _ensure_coordinate(value: object, field_name: str) -> Coordinate:
    if not isinstance(value, Coordinate):
        raise DomainValidationError(f"{field_name} must be a Coordinate instance.")
    return value


def _ensure_optional_client(value: object) -> httpx.Client | None:
    if value is None:
        return None
    if not isinstance(value, httpx.Client):
        raise DomainValidationError("client must be an httpx.Client or None.")
    return value


def _ensure_coordinates(
    values: object,
    field_name: str,
    *,
    min_length: int,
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


def _format_lon_lat(coordinate: Coordinate) -> str:
    """Format a coordinate strictly in OSRM's ``longitude,latitude`` order."""
    return f"{coordinate.longitude:f},{coordinate.latitude:f}"


def _format_coordinates_path(coordinates: Sequence[Coordinate]) -> str:
    return ";".join(_format_lon_lat(coord) for coord in coordinates)


def _to_non_negative_decimal(value: object, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise RoutingError(
            f"OSRM field {field_name!r} cannot be a boolean.",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    if isinstance(value, Decimal):
        if not value.is_finite() or value < _ZERO:
            raise RoutingError(
                f"OSRM field {field_name!r} must be a finite non-negative number.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        return value
    if isinstance(value, int):
        dec = Decimal(value)
        if dec < _ZERO:
            raise RoutingError(
                f"OSRM field {field_name!r} must be non-negative.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        return dec
    raise RoutingError(
        f"OSRM field {field_name!r} must be a JSON number.",
        error_code=GeographicErrorCode.INVALID_RESPONSE,
    )


def _meters_to_km(meters: Decimal) -> Decimal:
    """Convert OSRM meters to kilometers using exact Decimal arithmetic."""
    try:
        return exact_mul(meters, _METERS_TO_KM)
    except DomainValidationError as exc:
        raise RoutingError(
            f"Unable to convert OSRM distance from meters to km exactly: {exc}",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        ) from exc


def _parse_lon_lat_pair(raw_pair: object, field_name: str) -> Coordinate:
    if not isinstance(raw_pair, list):
        raise RoutingError(
            f"OSRM field {field_name!r} must be a [longitude, latitude] array.",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    pair = cast(list[object], raw_pair)
    if len(pair) < 2:
        raise RoutingError(
            f"OSRM field {field_name!r} must be a [longitude, latitude] array.",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    raw_lon = pair[0]
    raw_lat = pair[1]
    if isinstance(raw_lon, bool) or isinstance(raw_lat, bool):
        raise RoutingError(
            f"OSRM coordinate in {field_name!r} cannot contain booleans.",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    if not isinstance(raw_lon, (Decimal, int)) or not isinstance(
        raw_lat, (Decimal, int)
    ):
        raise RoutingError(
            f"OSRM coordinate in {field_name!r} must contain numeric [lon, lat] values.",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    lon = raw_lon if isinstance(raw_lon, Decimal) else Decimal(raw_lon)
    lat = raw_lat if isinstance(raw_lat, Decimal) else Decimal(raw_lat)
    try:
        return Coordinate(latitude=lat, longitude=lon)
    except DomainValidationError as exc:
        raise RoutingError(
            f"OSRM returned invalid coordinate in {field_name!r}: {exc}",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        ) from exc


def _parse_optional_waypoint_locations(
    raw_waypoints: object,
    expected_length: int,
    field_name: str,
) -> tuple[Coordinate | None, ...] | None:
    if raw_waypoints is None:
        return None
    if not isinstance(raw_waypoints, list):
        raise RoutingError(
            f"OSRM field {field_name!r} must be a list.",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    waypoints_list = cast(list[object], raw_waypoints)
    if len(waypoints_list) != expected_length:
        raise RoutingError(
            f"OSRM field {field_name!r} length ({len(waypoints_list)}) does not match "
            f"expected count ({expected_length}).",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    parsed: list[Coordinate | None] = []
    for idx, item in enumerate(waypoints_list):
        if item is None:
            parsed.append(None)
            continue
        if not isinstance(item, dict):
            raise RoutingError(
                f"OSRM field '{field_name}[{idx}]' must be a JSON object or null.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        wp = cast(dict[str, object], item)
        location = wp.get("location")
        if location is None:
            parsed.append(None)
        else:
            parsed.append(
                _parse_lon_lat_pair(location, f"{field_name}[{idx}].location")
            )
    return tuple(parsed)


class OsrmRoutingProvider:
    """Self-hosted OSRM HTTP adapter implementing the RoutingProvider port.

    Supports:
    - ``/nearest/v1/{profile}/{lon},{lat}`` for road-network snapping.
    - ``/table/v1/{profile}/{coordinates}?annotations=distance,duration`` for
      directed, asymmetric distance and duration matrices.
    - ``/route/v1/{profile}/{coordinates}?overview=full&geometries=geojson`` for
      ordered GeoJSON route geometries.

    Important operational caveats:
    - The default ``driving`` profile models standard passenger-car routing and
      does NOT enforce heavy-truck restrictions (weight, height, axle, hazmat).
    - ``fallback_speed`` is intentionally never sent to ``/table`` so unreachable
      pairs remain ``None`` rather than being approximated by straight-line math.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:5000",
        *,
        timeout_seconds: float = 15.0,
        profile: str = "driving",
        client: httpx.Client | None = None,
    ) -> None:
        validated_client = _ensure_optional_client(client)

        self._base_url = _validate_base_url(base_url)
        self._timeout_seconds = _validate_timeout(timeout_seconds)
        self._profile = _validate_profile(profile)
        self._owns_client = validated_client is None
        self._client = (
            validated_client
            if validated_client is not None
            else httpx.Client(timeout=self._timeout_seconds)
        )

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        profile: str = "driving",
        client: httpx.Client | None = None,
    ) -> OsrmRoutingProvider:
        """Instantiate OsrmRoutingProvider from centralized application Settings."""
        return cls(
            base_url=settings.osrm_base_url,
            timeout_seconds=settings.osrm_timeout_seconds,
            profile=profile,
            client=client,
        )

    def __repr__(self) -> str:
        return (
            f"OsrmRoutingProvider(base_url={self._base_url!r}, "
            f"profile={self._profile!r}, timeout_seconds={self._timeout_seconds!r})"
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the internally owned HTTP client, if any."""
        if self._owns_client:
            self._client.close()

    def _get_json(
        self,
        path: str,
        *,
        params: dict[str, str],
        operation: str,
    ) -> dict[str, object]:
        url = f"{self._base_url}{path}"
        try:
            response = self._client.get(
                url,
                params=params,
                timeout=self._timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise RoutingError(
                f"OSRM {operation} request timed out after {self._timeout_seconds}s.",
                error_code=GeographicErrorCode.PROVIDER_TIMEOUT,
            ) from exc
        except httpx.HTTPError as exc:
            raise RoutingError(
                f"OSRM {operation} request failed ({type(exc).__name__}).",
                error_code=GeographicErrorCode.PROVIDER_UNAVAILABLE,
            ) from exc

        payload: object | None = None
        if response.text.strip():
            try:
                payload = json.loads(response.text, parse_float=Decimal)
            except ValueError, TypeError:
                if response.status_code >= 500:
                    raise RoutingError(
                        f"OSRM {operation} failed with HTTP {response.status_code}.",
                        error_code=GeographicErrorCode.PROVIDER_UNAVAILABLE,
                    ) from None
                if response.status_code >= 400:
                    raise RoutingError(
                        f"OSRM {operation} failed with HTTP {response.status_code}.",
                        error_code=GeographicErrorCode.PROVIDER_ERROR,
                    ) from None
                raise RoutingError(
                    f"OSRM {operation} returned a non-JSON response payload.",
                    error_code=GeographicErrorCode.INVALID_RESPONSE,
                ) from None

        if isinstance(payload, dict):
            payload_dict = cast(dict[str, object], payload)
            osrm_code = payload_dict.get("code")
            osrm_message = payload_dict.get("message")
            if response.status_code >= 400:
                detail = (
                    f"code={osrm_code!r}, message={osrm_message!r}"
                    if osrm_code is not None
                    else f"HTTP {response.status_code}"
                )
                raise RoutingError(
                    f"OSRM {operation} failed (HTTP {response.status_code}: {detail}).",
                    error_code=_classify_osrm_error_code(
                        osrm_code, response.status_code
                    ),
                )
            if osrm_code != "Ok":
                raise RoutingError(
                    f"OSRM {operation} returned non-Ok code={osrm_code!r} "
                    f"(message={osrm_message!r}).",
                    error_code=_classify_osrm_error_code(
                        osrm_code, response.status_code
                    ),
                )
            return payload_dict

        if response.status_code >= 500:
            raise RoutingError(
                f"OSRM {operation} failed with HTTP {response.status_code}.",
                error_code=GeographicErrorCode.PROVIDER_UNAVAILABLE,
            )
        if response.status_code >= 400:
            raise RoutingError(
                f"OSRM {operation} failed with HTTP {response.status_code}.",
                error_code=GeographicErrorCode.PROVIDER_ERROR,
            )
        raise RoutingError(
            f"OSRM {operation} response root must be a JSON object.",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )

    def snap(self, coordinate: Coordinate) -> SnapResult:
        """Snap a single coordinate onto the nearest routable road segment."""
        validated = _ensure_coordinate(coordinate, "coordinate")
        path = f"/nearest/v1/{self._profile}/{_format_lon_lat(validated)}"
        payload = self._get_json(path, params={"number": "1"}, operation="nearest")

        raw_waypoints = payload.get("waypoints")
        if not isinstance(raw_waypoints, list) or not raw_waypoints:
            raise RoutingError(
                "OSRM nearest response is missing 'waypoints'.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        first_raw = cast(list[object], raw_waypoints)[0]
        if not isinstance(first_raw, dict):
            raise RoutingError(
                "OSRM nearest waypoint must be a JSON object.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        first = cast(dict[str, object], first_raw)

        snapped_coord = _parse_lon_lat_pair(
            first.get("location"), "waypoints[0].location"
        )
        distance_meters = _to_non_negative_decimal(
            first.get("distance"), "waypoints[0].distance"
        )
        raw_name = first.get("name")
        if raw_name is not None and not isinstance(raw_name, str):
            raise RoutingError(
                "OSRM field 'waypoints[0].name' must be a string.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        road_name = (
            raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else None
        )

        return SnapResult(
            original_coordinate=validated,
            snapped_coordinate=snapped_coord,
            snap_distance_meters=distance_meters,
            road_name=road_name,
        )

    def distance_matrix(
        self,
        origins: Sequence[Coordinate],
        destinations: Sequence[Coordinate] | None = None,
    ) -> DistanceMatrix:
        """Compute a directed distance (km) and duration (s) matrix via OSRM /table.

        When ``destinations`` is omitted, computes the square matrix over
        ``origins × origins``. Preserves exact point ordering, directed asymmetry,
        and ``None`` for unreachable pairs.
        """
        validated_origins = _ensure_coordinates(origins, "origins", min_length=1)
        params: dict[str, str] = {"annotations": "distance,duration"}

        if destinations is None:
            validated_destinations = validated_origins
            coords_path = _format_coordinates_path(validated_origins)
        else:
            validated_destinations = _ensure_coordinates(
                destinations, "destinations", min_length=1
            )
            combined = validated_origins + validated_destinations
            coords_path = _format_coordinates_path(combined)
            origin_count = len(validated_origins)
            dest_count = len(validated_destinations)
            params["sources"] = ";".join(str(i) for i in range(origin_count))
            params["destinations"] = ";".join(
                str(origin_count + j) for j in range(dest_count)
            )

        path = f"/table/v1/{self._profile}/{coords_path}"
        payload = self._get_json(path, params=params, operation="table")

        expected_rows = len(validated_origins)
        expected_cols = len(validated_destinations)

        raw_distances = payload.get("distances")
        distances_km = self._parse_matrix(
            raw_distances,
            expected_rows=expected_rows,
            expected_cols=expected_cols,
            field_name="distances",
            convert_meters_to_km=True,
        )

        raw_durations = payload.get("durations")
        durations_seconds: tuple[tuple[Decimal | None, ...], ...] | None = None
        duration_unit: str | None = None
        if raw_durations is not None:
            durations_seconds = self._parse_matrix(
                raw_durations,
                expected_rows=expected_rows,
                expected_cols=expected_cols,
                field_name="durations",
                convert_meters_to_km=False,
            )
            duration_unit = "s"

        snapped_origins = _parse_optional_waypoint_locations(
            payload.get("sources"), expected_rows, "sources"
        )
        snapped_destinations = _parse_optional_waypoint_locations(
            payload.get("destinations"), expected_cols, "destinations"
        )

        return DistanceMatrix(
            origins=validated_origins,
            destinations=validated_destinations,
            distances=distances_km,
            distance_unit="km",
            durations=durations_seconds,
            duration_unit=duration_unit,
            snapped_origins=snapped_origins,
            snapped_destinations=snapped_destinations,
        )

    @staticmethod
    def _parse_matrix(
        raw_matrix: object,
        *,
        expected_rows: int,
        expected_cols: int,
        field_name: str,
        convert_meters_to_km: bool,
    ) -> tuple[tuple[Decimal | None, ...], ...]:
        if not isinstance(raw_matrix, list):
            raise RoutingError(
                f"OSRM table response is missing a valid {field_name!r} matrix.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        matrix_list = cast(list[object], raw_matrix)
        if len(matrix_list) != expected_rows:
            raise RoutingError(
                f"OSRM {field_name} row count ({len(matrix_list)}) does not match "
                f"origin count ({expected_rows}).",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )

        parsed_rows: list[tuple[Decimal | None, ...]] = []
        for row_idx, raw_row in enumerate(matrix_list):
            if not isinstance(raw_row, list):
                raise RoutingError(
                    f"OSRM {field_name}[{row_idx}] must be a list.",
                    error_code=GeographicErrorCode.INVALID_RESPONSE,
                )
            row_list = cast(list[object], raw_row)
            if len(row_list) != expected_cols:
                raise RoutingError(
                    f"OSRM {field_name}[{row_idx}] length ({len(row_list)}) does not match "
                    f"destination count ({expected_cols}).",
                    error_code=GeographicErrorCode.INVALID_RESPONSE,
                )
            parsed_cells: list[Decimal | None] = []
            for col_idx, cell in enumerate(row_list):
                if cell is None:
                    parsed_cells.append(None)
                else:
                    value = _to_non_negative_decimal(
                        cell, f"{field_name}[{row_idx}][{col_idx}]"
                    )
                    parsed_cells.append(
                        _meters_to_km(value) if convert_meters_to_km else value
                    )
            parsed_rows.append(tuple(parsed_cells))
        return tuple(parsed_rows)

    def route_geometry(
        self,
        waypoints: Sequence[Coordinate],
    ) -> RouteGeometry:
        """Compute full GeoJSON road-network route geometry via OSRM /route."""
        validated_waypoints = _ensure_coordinates(waypoints, "waypoints", min_length=2)
        coords_path = _format_coordinates_path(validated_waypoints)
        path = f"/route/v1/{self._profile}/{coords_path}"
        payload = self._get_json(
            path,
            params={"overview": "full", "geometries": "geojson"},
            operation="route",
        )

        raw_routes = payload.get("routes")
        if not isinstance(raw_routes, list) or not raw_routes:
            raise RoutingError(
                "OSRM route response contains no routes.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        first_route_raw = cast(list[object], raw_routes)[0]
        if not isinstance(first_route_raw, dict):
            raise RoutingError(
                "OSRM route entry must be a JSON object.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        first_route = cast(dict[str, object], first_route_raw)

        distance_meters = _to_non_negative_decimal(
            first_route.get("distance"), "routes[0].distance"
        )
        duration_seconds = _to_non_negative_decimal(
            first_route.get("duration"), "routes[0].duration"
        )
        distance_km = _meters_to_km(distance_meters)

        raw_geometry = first_route.get("geometry")
        if not isinstance(raw_geometry, dict):
            raise RoutingError(
                "OSRM route entry is missing a GeoJSON 'geometry' object.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        geometry = cast(dict[str, object], raw_geometry)
        if geometry.get("type") != "LineString":
            raise RoutingError(
                f"OSRM route geometry must have type 'LineString', got {geometry.get('type')!r}.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        raw_coords = geometry.get("coordinates")
        if not isinstance(raw_coords, list):
            raise RoutingError(
                "OSRM route geometry must contain at least 2 coordinate positions.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        coords_list = cast(list[object], raw_coords)
        if len(coords_list) < 2:
            raise RoutingError(
                "OSRM route geometry must contain at least 2 coordinate positions.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        route_coordinates = tuple(
            _parse_lon_lat_pair(pos, f"routes[0].geometry.coordinates[{idx}]")
            for idx, pos in enumerate(coords_list)
        )

        snapped_optional = _parse_optional_waypoint_locations(
            payload.get("waypoints"), len(validated_waypoints), "waypoints"
        )
        if snapped_optional is None or any(item is None for item in snapped_optional):
            raise RoutingError(
                "OSRM route response is missing valid snapped 'waypoints' matching inputs.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        snapped_waypoints = tuple(item for item in snapped_optional if item is not None)

        return RouteGeometry(
            waypoints=validated_waypoints,
            snapped_waypoints=snapped_waypoints,
            coordinates=route_coordinates,
            distance=distance_km,
            duration=duration_seconds,
            distance_unit="km",
            duration_unit="s",
            profile=self._profile,
        )
