from __future__ import annotations

from decimal import Decimal, localcontext
from pathlib import Path

import httpx
import pytest

from app.config.settings import Settings
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import Coordinate
from app.geographic.exceptions import RoutingError
from app.infrastructure.geographic.osrm import OsrmRoutingProvider

_P0 = Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117"))
_P1 = Coordinate(latitude=Decimal("-11.1842"), longitude=Decimal("-40.5191"))
_P2 = Coordinate(latitude=Decimal("-11.1755"), longitude=Decimal("-40.5060"))


def test_osrm_snap_sends_lon_lat_order_and_parses_result() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "waypoints": [
                    {
                        "location": [-40.51185, -11.18055],
                        "distance": 16.4,
                        "name": "Avenida Orlando Oliveira Pires",
                    }
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutingProvider(
        base_url="http://localhost:5000/",
        timeout_seconds=12.0,
        client=client,
    )

    result = provider.snap(_P0)

    assert len(captured) == 1
    assert captured[0].url.path == "/nearest/v1/driving/-40.5117,-11.1806"
    assert captured[0].url.params["number"] == "1"
    assert result.original_coordinate == _P0
    assert result.snapped_coordinate == Coordinate(
        latitude=Decimal("-11.18055"),
        longitude=Decimal("-40.51185"),
    )
    assert result.snap_distance_meters == Decimal("16.4")
    assert result.road_name == "Avenida Orlando Oliveira Pires"


def test_osrm_distance_matrix_directed_asymmetric_and_exact_unit_conversion() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "distances": [
                    [0.0, 1234.5, 2890.0],
                    [1750.25, 0.0, 980.0],
                    [3100.0, 1120.5, 0.0],
                ],
                "durations": [
                    [0.0, 145.2, 310.0],
                    [190.5, 0.0, 112.0],
                    [340.0, 130.5, 0.0],
                ],
                "sources": [
                    {"location": [-40.5117, -11.1806]},
                    {"location": [-40.5191, -11.1842]},
                    {"location": [-40.5060, -11.1755]},
                ],
                "destinations": [
                    {"location": [-40.5117, -11.1806]},
                    {"location": [-40.5191, -11.1842]},
                    {"location": [-40.5060, -11.1755]},
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutingProvider(base_url="http://localhost:5000", client=client)

    # Verify exact meters -> km conversion is independent of low global Decimal precision
    with localcontext() as ctx:
        ctx.prec = 3
        matrix = provider.distance_matrix([_P0, _P1, _P2])

    assert len(captured) == 1
    req = captured[0]
    assert req.url.path == (
        "/table/v1/driving/-40.5117,-11.1806;-40.5191,-11.1842;-40.5060,-11.1755"
    )
    assert req.url.params["annotations"] == "distance,duration"
    assert "fallback_speed" not in req.url.params

    assert matrix.origins == (_P0, _P1, _P2)
    assert matrix.destinations == (_P0, _P1, _P2)
    assert matrix.distance_unit == "km"
    assert matrix.duration_unit == "s"
    assert matrix.distance_between(0, 1) == Decimal("1.2345")
    assert matrix.distance_between(1, 0) == Decimal("1.75025")
    assert matrix.distance_between(0, 1) != matrix.distance_between(1, 0)
    assert matrix.duration_between(0, 1) == Decimal("145.2")
    assert matrix.snapped_origins == (_P0, _P1, _P2)

    travel_matrix = matrix.to_travel_matrix(["D", "C1", "C2"])
    assert travel_matrix.distance_between("D", "C1") == Decimal("1.2345")
    assert travel_matrix.distance_between("C1", "D") == Decimal("1.75025")


def test_osrm_distance_matrix_rectangular_preserves_sources_and_destinations_order() -> (
    None
):
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "distances": [[1400.0, 2600.0]],
                "durations": [[150.0, 280.0]],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutingProvider(base_url="http://localhost:5000", client=client)

    matrix = provider.distance_matrix(origins=[_P0], destinations=[_P1, _P2])

    assert captured[0].url.params["sources"] == "0"
    assert captured[0].url.params["destinations"] == "1;2"
    assert matrix.is_square is False
    assert matrix.distance_between(0, 0) == Decimal("1.400")
    assert matrix.distance_between(0, 1) == Decimal("2.600")


def test_osrm_distance_matrix_preserves_null_unreachable_cells_without_fallback() -> (
    None
):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "distances": [
                    [0.0, 950.0],
                    [None, 0.0],
                ],
                "durations": [
                    [0.0, 95.0],
                    [None, 0.0],
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutingProvider(base_url="http://localhost:5000", client=client)

    matrix = provider.distance_matrix([_P0, _P1])

    assert matrix.has_unreachable_pairs is True
    assert matrix.unreachable_pairs() == ((1, 0),)
    assert matrix.distance_between(0, 1) == Decimal("0.950")
    assert matrix.distance_between(1, 0) is None
    assert matrix.duration_between(1, 0) is None

    with pytest.raises(DomainValidationError, match="unreachable"):
        matrix.to_travel_matrix(["D", "C1"])


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"code": "Ok", "distances": [[0.0, 100.0]]},
        {"code": "Ok", "distances": [[0.0], [100.0, 0.0]]},
        {"code": "Ok", "distances": [[0.0, -50.0], [50.0, 0.0]]},
        {"code": "Ok", "distances": [[0.0, True], [50.0, 0.0]]},
        {"code": "Ok"},
    ],
)
def test_osrm_distance_matrix_rejects_invalid_dimensions_or_values(
    bad_payload: dict[str, object],
) -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=bad_payload))
    )
    provider = OsrmRoutingProvider(base_url="http://localhost:5000", client=client)

    with pytest.raises(RoutingError):
        provider.distance_matrix([_P0, _P1])


def test_osrm_route_geometry_returns_geojson_linestring_and_km_distance() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "distance": 3425.5,
                        "duration": 418.2,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [-40.5117, -11.1806],
                                [-40.5150, -11.1820],
                                [-40.5191, -11.1842],
                                [-40.5060, -11.1755],
                            ],
                        },
                    }
                ],
                "waypoints": [
                    {"location": [-40.5117, -11.1806]},
                    {"location": [-40.5191, -11.1842]},
                    {"location": [-40.5060, -11.1755]},
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OsrmRoutingProvider(base_url="http://localhost:5000", client=client)

    route = provider.route_geometry([_P0, _P1, _P2])

    assert captured[0].url.path == (
        "/route/v1/driving/-40.5117,-11.1806;-40.5191,-11.1842;-40.5060,-11.1755"
    )
    assert captured[0].url.params["overview"] == "full"
    assert captured[0].url.params["geometries"] == "geojson"

    assert route.waypoints == (_P0, _P1, _P2)
    assert route.snapped_waypoints == (_P0, _P1, _P2)
    assert route.distance == Decimal("3.4255")
    assert route.distance_unit == "km"
    assert route.duration == Decimal("418.2")
    assert route.duration_unit == "s"
    assert route.profile == "driving"
    assert len(route.coordinates) == 4
    assert route.geojson == {
        "type": "LineString",
        "coordinates": [
            [-40.5117, -11.1806],
            [-40.515, -11.182],
            [-40.5191, -11.1842],
            [-40.506, -11.1755],
        ],
    }


def test_osrm_route_geometry_handles_no_route_and_invalid_geometry() -> None:
    no_route_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                400,
                json={"code": "NoRoute", "message": "Impossible route between points"},
            )
        )
    )
    provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=no_route_client,
    )

    with pytest.raises(RoutingError, match="NoRoute"):
        provider.route_geometry([_P0, _P1])

    bad_geom_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "routes": [
                        {
                            "distance": 100.0,
                            "duration": 10.0,
                            "geometry": {
                                "type": "Point",
                                "coordinates": [-40.5, -11.1],
                            },
                        }
                    ],
                    "waypoints": [
                        {"location": [-40.5117, -11.1806]},
                        {"location": [-40.5191, -11.1842]},
                    ],
                },
            )
        )
    )
    provider_bad = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=bad_geom_client,
    )
    with pytest.raises(RoutingError, match="LineString"):
        provider_bad.route_geometry([_P0, _P1])


def test_osrm_timeout_and_http_error_raise_routing_error() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    timeout_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        timeout_seconds=2.5,
        client=httpx.Client(transport=httpx.MockTransport(timeout_handler)),
    )
    with pytest.raises(RoutingError, match="timed out"):
        timeout_provider.snap(_P0)

    error_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(502, text="Bad Gateway")
            )
        ),
    )
    with pytest.raises(RoutingError, match="HTTP 502"):
        error_provider.distance_matrix([_P0, _P1])


def test_osrm_validates_inputs_and_builds_from_settings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        osrm_base_url="http://osrm.internal:5000/",
        osrm_timeout_seconds=20.0,
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "waypoints": [{"location": [-40.5117, -11.1806], "distance": 0.0}],
                },
            )
        )
    )
    provider = OsrmRoutingProvider.from_settings(settings, client=client)
    assert "http://osrm.internal:5000" in repr(provider)
    assert provider.snap(_P0).snap_distance_meters == Decimal("0.0")

    with pytest.raises(DomainValidationError):
        provider.route_geometry([_P0])
    with pytest.raises(DomainValidationError):
        provider.distance_matrix([])


def test_osrm_classifies_structured_error_codes() -> None:
    from app.geographic.exceptions import GeographicErrorCode

    # Timeout -> PROVIDER_TIMEOUT
    timeout_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: (_ for _ in ()).throw(
                    httpx.ReadTimeout("timeout", request=req)
                )
            )
        ),
    )
    with pytest.raises(RoutingError) as timeout_exc:
        timeout_provider.snap(_P0)
    assert timeout_exc.value.error_code is GeographicErrorCode.PROVIDER_TIMEOUT
    assert isinstance(timeout_exc.value.__cause__, httpx.ReadTimeout)

    # ConnectError -> PROVIDER_UNAVAILABLE
    offline_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: (_ for _ in ()).throw(
                    httpx.ConnectError("connection refused", request=req)
                )
            )
        ),
    )
    with pytest.raises(RoutingError) as offline_exc:
        offline_provider.distance_matrix([_P0, _P1])
    assert offline_exc.value.error_code is GeographicErrorCode.PROVIDER_UNAVAILABLE
    assert isinstance(offline_exc.value.__cause__, httpx.ConnectError)

    # NoSegment -> NO_ROUTABLE_SEGMENT
    no_segment_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    400,
                    json={
                        "code": "NoSegment",
                        "message": "Could not find a matching segment for any coordinate",
                    },
                )
            )
        ),
    )
    with pytest.raises(RoutingError) as no_segment_exc:
        no_segment_provider.snap(_P0)
    assert no_segment_exc.value.error_code is GeographicErrorCode.NO_ROUTABLE_SEGMENT

    # NoRoute -> NO_ROUTE
    no_route_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    400,
                    json={
                        "code": "NoRoute",
                        "message": "Impossible route between points",
                    },
                )
            )
        ),
    )
    with pytest.raises(RoutingError) as no_route_exc:
        no_route_provider.route_geometry([_P0, _P1])
    assert no_route_exc.value.error_code is GeographicErrorCode.NO_ROUTE

    # HTTP 502 non-JSON -> PROVIDER_UNAVAILABLE
    bad_gateway_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(502, text="Bad Gateway")
            )
        ),
    )
    with pytest.raises(RoutingError) as gateway_exc:
        bad_gateway_provider.snap(_P0)
    assert gateway_exc.value.error_code is GeographicErrorCode.PROVIDER_UNAVAILABLE

    # HTTP 400 generic OSRM code -> PROVIDER_ERROR
    invalid_query_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    400,
                    json={"code": "InvalidQuery", "message": "Query string malformed"},
                )
            )
        ),
    )
    with pytest.raises(RoutingError) as query_exc:
        invalid_query_provider.distance_matrix([_P0, _P1])
    assert query_exc.value.error_code is GeographicErrorCode.PROVIDER_ERROR

    # HTTP 200 malformed payload -> INVALID_RESPONSE
    malformed_provider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, text="<html>not json</html>")
            )
        ),
    )
    with pytest.raises(RoutingError) as malformed_exc:
        malformed_provider.snap(_P0)
    assert malformed_exc.value.error_code is GeographicErrorCode.INVALID_RESPONSE
