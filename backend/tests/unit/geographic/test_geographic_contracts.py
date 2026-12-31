from __future__ import annotations

from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    GeocodeResult,
    RouteGeometry,
    SnapResult,
)


def _jacobina_coords() -> tuple[Coordinate, Coordinate, Coordinate]:
    return (
        Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117")),
        Coordinate(latitude=Decimal("-11.1842"), longitude=Decimal("-40.5191")),
        Coordinate(latitude=Decimal("-11.1755"), longitude=Decimal("-40.5060")),
    )


def test_coordinate_valid_and_unambiguous_ordering() -> None:
    coord = Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117"))

    assert coord.latitude == Decimal("-11.1806")
    assert coord.longitude == Decimal("-40.5117")
    assert coord.to_lon_lat() == (Decimal("-40.5117"), Decimal("-11.1806"))
    assert coord.to_lat_lon() == (Decimal("-11.1806"), Decimal("-40.5117"))


@pytest.mark.parametrize(
    ("lat", "lon"),
    [
        (Decimal(-90), Decimal(-180)),
        (Decimal(90), Decimal(180)),
        (Decimal(0), Decimal(0)),
    ],
)
def test_coordinate_accepts_exact_bounds(lat: Decimal, lon: Decimal) -> None:
    coord = Coordinate(latitude=lat, longitude=lon)
    assert coord.latitude == lat
    assert coord.longitude == lon


@pytest.mark.parametrize(
    ("lat", "lon"),
    [
        (Decimal("-90.0001"), Decimal(0)),
        (Decimal("90.0001"), Decimal(0)),
        (Decimal(0), Decimal("-180.0001")),
        (Decimal(0), Decimal("180.0001")),
        (Decimal("NaN"), Decimal(0)),
        (Decimal("Infinity"), Decimal(0)),
        (Decimal(0), Decimal("-Infinity")),
    ],
)
def test_coordinate_rejects_out_of_range_or_non_finite(
    lat: Decimal,
    lon: Decimal,
) -> None:
    with pytest.raises(DomainValidationError):
        Coordinate(latitude=lat, longitude=lon)


def test_coordinate_rejects_non_decimal_and_bool_types() -> None:
    with pytest.raises(DomainValidationError):
        Coordinate(
            latitude=-11.18,  # type: ignore[arg-type]
            longitude=Decimal("-40.51"),
        )
    with pytest.raises(DomainValidationError):
        Coordinate(
            latitude=True,  # type: ignore[arg-type]
            longitude=Decimal(0),
        )


def test_coordinate_is_immutable() -> None:
    coord = Coordinate(latitude=Decimal("-11.18"), longitude=Decimal("-40.51"))
    with pytest.raises(FrozenInstanceError):
        coord.latitude = Decimal(0)  # pyright: ignore[reportAttributeAccessIssue]


def test_geocode_result_valid_and_normalizes_fields() -> None:
    coord = Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117"))
    result = GeocodeResult(
        query="  Rua Senador Pedro Lago, Jacobina - BA  ",
        coordinate=coord,
        formatted_address="  Rua Senador Pedro Lago, Jacobina - BA, Brazil  ",
        confidence=Decimal("0.95"),
        confidence_city_level=Decimal(1),
        confidence_street_level=Decimal("0.95"),
        confidence_building_level=Decimal("0.80"),
        match_type=" full_match ",
        result_type=" building ",
        country_code=" BR ",
        city=" Jacobina ",
        postcode=" 44700-000 ",
        provider=" geoapify ",
    )

    assert result.query == "Rua Senador Pedro Lago, Jacobina - BA"
    assert result.formatted_address == "Rua Senador Pedro Lago, Jacobina - BA, Brazil"
    assert result.country_code == "br"
    assert result.city == "Jacobina"
    assert result.provider == "geoapify"


@pytest.mark.parametrize(
    "bad_confidence", [Decimal("-0.01"), Decimal("1.01"), Decimal("NaN")]
)
def test_geocode_result_rejects_confidence_outside_unit_interval(
    bad_confidence: Decimal,
) -> None:
    coord = Coordinate(latitude=Decimal("-11.18"), longitude=Decimal("-40.51"))
    with pytest.raises(DomainValidationError):
        GeocodeResult(
            query="Jacobina",
            coordinate=coord,
            formatted_address="Jacobina, BA",
            confidence=bad_confidence,
        )


def test_snap_result_valid_and_rejects_negative_distance() -> None:
    orig = Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117"))
    snapped = Coordinate(latitude=Decimal("-11.1807"), longitude=Decimal("-40.5118"))

    snap = SnapResult(
        original_coordinate=orig,
        snapped_coordinate=snapped,
        snap_distance_meters=Decimal("12.4"),
        road_name="  Rua Coronel Teixeira  ",
    )
    assert snap.road_name == "Rua Coronel Teixeira"
    assert snap.snap_distance_meters == Decimal("12.4")

    with pytest.raises(DomainValidationError):
        SnapResult(
            original_coordinate=orig,
            snapped_coordinate=snapped,
            snap_distance_meters=Decimal("-0.1"),
        )


def test_distance_matrix_preserves_asymmetry_and_converts_to_travel_matrix() -> None:
    c0, c1, c2 = _jacobina_coords()
    matrix = DistanceMatrix(
        origins=(c0, c1, c2),
        destinations=(c0, c1, c2),
        distances=(
            (Decimal(0), Decimal("1.25"), Decimal("2.40")),
            (Decimal("1.80"), Decimal(0), Decimal("0.95")),
            (Decimal("2.10"), Decimal("1.10"), Decimal(0)),
        ),
        distance_unit="KM",
        durations=(
            (Decimal(0), Decimal(180), Decimal(320)),
            (Decimal(210), Decimal(0), Decimal(140)),
            (Decimal(295), Decimal(165), Decimal(0)),
        ),
        duration_unit="S",
    )

    assert matrix.is_square is True
    assert matrix.has_unreachable_pairs is False
    assert matrix.distance_unit == "km"
    assert matrix.duration_unit == "s"
    assert matrix.distance_between(0, 1) == Decimal("1.25")
    assert matrix.distance_between(1, 0) == Decimal("1.80")
    assert matrix.duration_between(0, 1) == Decimal(180)

    travel_matrix = matrix.to_travel_matrix(["D", "C1", "C2"])
    assert travel_matrix.location_ids == ("D", "C1", "C2")
    assert travel_matrix.distance_unit == "km"
    assert travel_matrix.duration_unit == "s"
    assert travel_matrix.distance_between("D", "C1") == Decimal("1.25")
    assert travel_matrix.distance_between("C1", "D") == Decimal("1.80")
    assert travel_matrix.duration_between("D", "C1") == Decimal(180)


def test_distance_matrix_tracks_unreachable_pairs_and_blocks_travel_matrix() -> None:
    c0, c1, _ = _jacobina_coords()
    matrix = DistanceMatrix(
        origins=(c0, c1),
        destinations=(c0, c1),
        distances=(
            (Decimal(0), Decimal("1.5")),
            (None, Decimal(0)),
        ),
    )

    assert matrix.has_unreachable_pairs is True
    assert matrix.unreachable_pairs() == ((1, 0),)
    assert matrix.distance_between(1, 0) is None

    with pytest.raises(DomainValidationError, match="unreachable"):
        matrix.to_travel_matrix(["D", "C1"])


def test_distance_matrix_supports_rectangular_shape_and_rejects_conversion() -> None:
    c0, c1, c2 = _jacobina_coords()
    matrix = DistanceMatrix(
        origins=(c0,),
        destinations=(c1, c2),
        distances=((Decimal("1.2"), Decimal("2.4")),),
    )

    assert matrix.is_square is False
    assert matrix.distance_between(0, 1) == Decimal("2.4")

    with pytest.raises(DomainValidationError, match="square"):
        matrix.to_travel_matrix(["D"])


def test_route_geometry_produces_defensive_rfc7946_geojson() -> None:
    c0, c1, c2 = _jacobina_coords()
    geom = RouteGeometry(
        waypoints=(c0, c1),
        snapped_waypoints=(c0, c1),
        coordinates=(c0, c2, c1),
        distance=Decimal("2.345"),
        duration=Decimal("245.5"),
    )

    geojson = geom.geojson
    assert geojson["type"] == "LineString"
    assert geojson["coordinates"] == [
        [float(c0.longitude), float(c0.latitude)],
        [float(c2.longitude), float(c2.latitude)],
        [float(c1.longitude), float(c1.latitude)],
    ]

    # Mutating returned dict does not mutate RouteGeometry
    geojson["type"] = "Mutated"
    assert geom.geojson["type"] == "LineString"


def test_route_geometry_validates_minimum_waypoints_and_snapped_length() -> None:
    c0, c1, _ = _jacobina_coords()
    with pytest.raises(DomainValidationError):
        RouteGeometry(
            waypoints=(c0,),
            snapped_waypoints=(c0,),
            coordinates=(c0, c1),
            distance=Decimal(1),
            duration=Decimal(60),
        )
    with pytest.raises(DomainValidationError):
        RouteGeometry(
            waypoints=(c0, c1),
            snapped_waypoints=(c0, c1, c0),
            coordinates=(c0, c1),
            distance=Decimal(1),
            duration=Decimal(60),
        )
