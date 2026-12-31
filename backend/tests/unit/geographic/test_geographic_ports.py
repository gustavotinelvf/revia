from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import httpx

from app.geographic.contracts import Coordinate
from app.geographic.ports import Geocoder, RoutingProvider
from app.infrastructure.geographic.geoapify import GeoapifyGeocoder
from app.infrastructure.geographic.osrm import OsrmRoutingProvider

_FORBIDDEN_PROVIDER_MODULES = {
    "httpx",
    "fastapi",
    "sqlalchemy",
    "ortools",
    "geoapify",
    "osrm",
}


def _invoke_geocoder(geocoder: Geocoder, address: str) -> Coordinate | None:
    result = geocoder.geocode(address)
    return result.coordinate if result is not None else None


def _invoke_routing_provider(
    provider: RoutingProvider,
    first: Coordinate,
    second: Coordinate,
) -> tuple[Decimal, Decimal | None, str]:
    snap = provider.snap(first)
    matrix = provider.distance_matrix([first, second])
    route = provider.route_geometry([first, second])
    return (
        snap.snap_distance_meters,
        matrix.distance_between(0, 1),
        str(route.geojson["type"]),
    )


def test_geoapify_adapter_conforms_to_geocoder_port() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "lat": -11.1806,
                        "lon": -40.5117,
                        "formatted": "Jacobina - BA, Brazil",
                        "rank": {"confidence": 0.9, "match_type": "full_match"},
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter: Geocoder = GeoapifyGeocoder(api_key="test-key", client=client)

    coord = _invoke_geocoder(adapter, "Jacobina - BA")
    assert coord == Coordinate(
        latitude=Decimal("-11.1806"),
        longitude=Decimal("-40.5117"),
    )


def test_osrm_adapter_conforms_to_routing_provider_port() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/nearest/"):
            return httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "waypoints": [
                        {
                            "location": [-40.5117, -11.1806],
                            "distance": 4.5,
                            "name": "Rua Exemplo",
                        }
                    ],
                },
            )
        if request.url.path.startswith("/table/"):
            return httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "distances": [[0.0, 1500.0], [1800.0, 0.0]],
                    "durations": [[0.0, 120.0], [140.0, 0.0]],
                },
            )
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1500.0,
                        "duration": 120.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[-40.5117, -11.1806], [-40.5191, -11.1842]],
                        },
                    }
                ],
                "waypoints": [
                    {"location": [-40.5117, -11.1806]},
                    {"location": [-40.5191, -11.1842]},
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter: RoutingProvider = OsrmRoutingProvider(
        base_url="http://localhost:5000",
        client=client,
    )

    first = Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117"))
    second = Coordinate(latitude=Decimal("-11.1842"), longitude=Decimal("-40.5191"))
    snap_dist, leg_km, geom_type = _invoke_routing_provider(adapter, first, second)

    assert snap_dist == Decimal("4.5")
    assert leg_km == Decimal("1.500")
    assert geom_type == "LineString"


def test_geographic_contracts_package_has_no_provider_or_framework_imports() -> None:
    package_dir = Path(__file__).resolve().parents[3] / "app" / "geographic"
    py_files = sorted(package_dir.glob("*.py"))
    assert py_files

    for file_path in py_files:
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_level = alias.name.split(".")[0]
                    assert top_level not in _FORBIDDEN_PROVIDER_MODULES
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                parts = set(node.module.split("."))
                assert parts.isdisjoint(_FORBIDDEN_PROVIDER_MODULES)
                assert not node.module.startswith("app.infrastructure")


def _invoke_geocoder_candidates(
    geocoder: Geocoder,
    address: str,
    limit: int = 3,
) -> tuple[Coordinate, ...]:
    return tuple(
        item.coordinate for item in geocoder.geocode_candidates(address, limit=limit)
    )


def test_geoapify_adapter_conforms_to_geocoder_candidates_port() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["limit"] == "3"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "lat": -11.1806,
                        "lon": -40.5117,
                        "formatted": "Rua A, Centro, Jacobina - BA, Brazil",
                        "rank": {"confidence": 0.9, "match_type": "full_match"},
                    },
                    {
                        "lat": -11.1901,
                        "lon": -40.5202,
                        "formatted": "Rua A, Estacao, Jacobina - BA, Brazil",
                        "rank": {"confidence": 0.72, "match_type": "match_by_street"},
                    },
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter: Geocoder = GeoapifyGeocoder(api_key="test-key", client=client)

    coords = _invoke_geocoder_candidates(adapter, "Rua A, Jacobina - BA", limit=3)
    assert coords == (
        Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117")),
        Coordinate(latitude=Decimal("-11.1901"), longitude=Decimal("-40.5202")),
    )


def test_geographic_exceptions_default_and_explicit_error_codes() -> None:
    from app.geographic.exceptions import (
        GeocodingError,
        GeographicErrorCode,
        GeographicProviderError,
        RoutingError,
    )

    default_geo = GeocodingError("generic geocoding failure")
    assert isinstance(default_geo, GeographicProviderError)
    assert str(default_geo) == "generic geocoding failure"
    assert default_geo.error_code is GeographicErrorCode.PROVIDER_ERROR

    explicit_route = RoutingError(
        "no road nearby",
        error_code=GeographicErrorCode.NO_ROUTABLE_SEGMENT,
    )
    assert isinstance(explicit_route, GeographicProviderError)
    assert explicit_route.error_code is GeographicErrorCode.NO_ROUTABLE_SEGMENT


def test_geographic_address_helpers_are_provider_independent_and_reject_pii() -> None:
    import pytest

    from app.domain.exceptions import DomainValidationError
    from app.geographic import build_geocoding_address, sanitize_geocoding_address
    from app.infrastructure.geographic.geoapify import (
        build_geocoding_address as infra_build_geocoding_address,
    )

    assert build_geocoding_address is infra_build_geocoding_address
    assert (
        sanitize_geocoding_address("  Av.  Orlando  Pires,\t100  ")
        == "Av. Orlando Pires, 100"
    )
    assert (
        build_geocoding_address(
            street="Av. Orlando Pires",
            number="100",
            city="Jacobina",
            state="BA",
        )
        == "Av. Orlando Pires, 100, Jacobina, BA"
    )

    with pytest.raises(DomainValidationError, match="email"):
        build_geocoding_address(
            street="Av. Orlando Pires",
            neighborhood="contato@empresa.com.br",
        )
