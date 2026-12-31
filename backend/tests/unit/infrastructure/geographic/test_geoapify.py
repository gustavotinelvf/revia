from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from app.config.settings import Settings
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import Coordinate
from app.geographic.exceptions import GeocodingError
from app.infrastructure.geographic.geoapify import (
    GeoapifyGeocoder,
    build_geocoding_address,
)

_SECRET_KEY = "super-secret-geoapify-key-98765"


def test_build_geocoding_address_excludes_personal_data_and_normalizes_whitespace() -> (
    None
):
    address = build_geocoding_address(
        street="  Rua   Senador Pedro Lago ",
        number=" 120 ",
        neighborhood=" Centro ",
        city=" Jacobina ",
        state=" BA ",
        postal_code=" 44700-000 ",
        country=" Brasil ",
    )

    assert (
        address
        == "Rua Senador Pedro Lago, 120, Centro, Jacobina, BA, 44700-000, Brasil"
    )


def test_geoapify_geocode_success_parses_coordinates_and_confidence() -> None:
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "lat": -11.180612,
                        "lon": -40.511734,
                        "formatted": "Rua Senador Pedro Lago, 120, Jacobina - BA, 44700-000, Brazil",
                        "result_type": "building",
                        "country_code": "BR",
                        "city": "Jacobina",
                        "postcode": "44700-000",
                        "rank": {
                            "confidence": 0.94,
                            "confidence_city_level": 1,
                            "confidence_street_level": 0.94,
                            "confidence_building_level": 0.85,
                            "match_type": "full_match",
                        },
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(
        api_key=_SECRET_KEY,
        base_url="https://api.geoapify.com/",
        timeout_seconds=8.0,
        client=client,
    )

    result = geocoder.geocode("  Rua Senador Pedro Lago, 120\nJacobina - BA  ")

    assert result is not None
    assert result.query == "Rua Senador Pedro Lago, 120 Jacobina - BA"
    assert result.coordinate == Coordinate(
        latitude=Decimal("-11.180612"),
        longitude=Decimal("-40.511734"),
    )
    assert result.formatted_address == (
        "Rua Senador Pedro Lago, 120, Jacobina - BA, 44700-000, Brazil"
    )
    assert result.confidence == Decimal("0.94")
    assert result.confidence_city_level == Decimal(1)
    assert result.confidence_street_level == Decimal("0.94")
    assert result.confidence_building_level == Decimal("0.85")
    assert result.match_type == "full_match"
    assert result.result_type == "building"
    assert result.country_code == "br"
    assert result.city == "Jacobina"
    assert result.postcode == "44700-000"
    assert result.provider == "geoapify"

    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert req.url.path == "/v1/geocode/search"
    assert req.url.params["text"] == "Rua Senador Pedro Lago, 120 Jacobina - BA"
    assert req.url.params["format"] == "json"
    assert req.url.params["limit"] == "1"
    assert req.url.params["apiKey"] == _SECRET_KEY


def test_geoapify_geocode_returns_none_when_no_match_found() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, client=client)

    assert geocoder.geocode("Endereco Inexistente 99999, Jacobina - BA") is None


@pytest.mark.parametrize(
    ("status_code", "expected_fragment"),
    [
        (401, "authentication failed"),
        (403, "authentication failed"),
        (429, "rate limit"),
        (500, "HTTP 500"),
        (503, "HTTP 503"),
    ],
)
def test_geoapify_http_errors_raise_geocoding_error_without_leaking_key(
    status_code: int,
    expected_fragment: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=f"error with {_SECRET_KEY}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, client=client)

    with pytest.raises(GeocodingError, match=expected_fragment) as exc_info:
        geocoder.geocode("Jacobina - BA")

    assert _SECRET_KEY not in str(exc_info.value)
    assert _SECRET_KEY not in repr(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_geoapify_timeout_raises_geocoding_error_without_leaking_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"timeout on {request.url}", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, timeout_seconds=3.5, client=client)

    with pytest.raises(GeocodingError, match="timed out") as exc_info:
        geocoder.geocode("Jacobina - BA")

    assert _SECRET_KEY not in str(exc_info.value)
    assert _SECRET_KEY not in repr(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_geoapify_network_error_raises_geocoding_error_without_leaking_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"connect failed for {request.url}", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, client=client)

    with pytest.raises(GeocodingError, match="ConnectError") as exc_info:
        geocoder.geocode("Jacobina - BA")

    assert _SECRET_KEY not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


@pytest.mark.parametrize(
    "payload_text",
    [
        "not-json-at-all",
        "[]",
        '{"unexpected": []}',
        '{"results": "not-a-list"}',
        '{"results": ["not-an-object"]}',
        '{"results": [{"lat": -11.18, "lon": -40.51}]}',
        '{"results": [{"lat": 99.0, "lon": -40.51, "formatted": "Bad lat"}]}',
        '{"results": [{"lat": true, "lon": -40.51, "formatted": "Bool lat"}]}',
        '{"results": [{"lat": -11.18, "lon": -40.51, "formatted": "Ok", "rank": {"confidence": 1.5}}]}',
    ],
)
def test_geoapify_rejects_malformed_provider_payloads(payload_text: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=payload_text)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, client=client)

    with pytest.raises(GeocodingError):
        geocoder.geocode("Jacobina - BA")


def test_geoapify_rejects_invalid_address_inputs_and_masks_repr() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"results": []})
        )
    )
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, client=client)

    assert _SECRET_KEY not in repr(geocoder)

    with pytest.raises(DomainValidationError):
        geocoder.geocode("   ")
    with pytest.raises(DomainValidationError):
        geocoder.geocode("Rua A, cliente@exemplo.com, Jacobina - BA")


def test_geoapify_from_settings_requires_configured_api_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)

    missing_key_settings = Settings()
    with pytest.raises(GeocodingError, match="GEOAPIFY_API_KEY"):
        GeoapifyGeocoder.from_settings(missing_key_settings)

    configured_settings = Settings(
        geoapify_api_key=_SECRET_KEY,  # type: ignore[arg-type]
        geoapify_base_url="https://api.geoapify.com",
        geoapify_timeout_seconds=7.5,
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"results": []})
        )
    )
    geocoder = GeoapifyGeocoder.from_settings(configured_settings, client=client)
    assert geocoder.geocode("Jacobina - BA") is None
    assert _SECRET_KEY not in repr(geocoder)


def test_geoapify_geocode_candidates_returns_multiple_ordered_results() -> None:
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "lat": -11.180612,
                        "lon": -40.511734,
                        "formatted": "Rua Senador Pedro Lago, 120, Centro, Jacobina - BA, Brazil",
                        "result_type": "building",
                        "country_code": "BR",
                        "city": "Jacobina",
                        "postcode": "44700-000",
                        "rank": {
                            "confidence": 0.94,
                            "match_type": "full_match",
                        },
                    },
                    {
                        "lat": -11.185001,
                        "lon": -40.518220,
                        "formatted": "Rua Senador Pedro Lago, Estacao, Jacobina - BA, Brazil",
                        "result_type": "street",
                        "country_code": "BR",
                        "city": "Jacobina",
                        "rank": {
                            "confidence": 0.78,
                            "match_type": "match_by_street",
                        },
                    },
                    {
                        "lat": -11.200000,
                        "lon": -40.530000,
                        "formatted": "Extra candidate beyond requested limit",
                        "rank": {"confidence": 0.50},
                    },
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, client=client)

    candidates = geocoder.geocode_candidates(
        "  Rua Senador Pedro Lago, Jacobina - BA  ",
        limit=2,
    )

    assert len(candidates) == 2
    assert candidates[0].formatted_address == (
        "Rua Senador Pedro Lago, 120, Centro, Jacobina - BA, Brazil"
    )
    assert candidates[0].confidence == Decimal("0.94")
    assert candidates[1].formatted_address == (
        "Rua Senador Pedro Lago, Estacao, Jacobina - BA, Brazil"
    )
    assert candidates[1].confidence == Decimal("0.78")
    assert candidates[1].result_type == "street"

    assert len(captured_requests) == 1
    assert captured_requests[0].url.params["limit"] == "2"
    assert captured_requests[0].url.params["format"] == "json"


def test_geoapify_geocode_candidates_returns_empty_tuple_when_no_match() -> None:
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(200, json={"results": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, client=client)

    assert geocoder.geocode_candidates("Endereco Inexistente, Jacobina - BA") == ()
    assert captured_requests[0].url.params["limit"] == "5"


@pytest.mark.parametrize("bad_limit", [0, -1, 11, True, False, "5", 2.5])
def test_geoapify_geocode_candidates_rejects_invalid_limit_before_http_call(
    bad_limit: object,
) -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"results": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geocoder = GeoapifyGeocoder(api_key=_SECRET_KEY, client=client)

    with pytest.raises(DomainValidationError, match="limit"):
        geocoder.geocode_candidates("Jacobina - BA", limit=bad_limit)  # type: ignore[arg-type]

    assert called is False


def test_geoapify_classifies_structured_error_codes_without_leaking_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from app.geographic.exceptions import GeographicErrorCode

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    with pytest.raises(GeocodingError) as unconfigured:
        GeoapifyGeocoder.from_settings(Settings())
    assert unconfigured.value.error_code is GeographicErrorCode.PROVIDER_UNCONFIGURED

    cases: list[tuple[httpx.MockTransport, GeographicErrorCode]] = [
        (
            httpx.MockTransport(
                lambda req: (_ for _ in ()).throw(
                    httpx.ReadTimeout(f"timeout {req.url}", request=req)
                )
            ),
            GeographicErrorCode.PROVIDER_TIMEOUT,
        ),
        (
            httpx.MockTransport(
                lambda req: (_ for _ in ()).throw(
                    httpx.ConnectError(f"offline {req.url}", request=req)
                )
            ),
            GeographicErrorCode.PROVIDER_UNAVAILABLE,
        ),
        (
            httpx.MockTransport(lambda req: httpx.Response(401, text=_SECRET_KEY)),
            GeographicErrorCode.PROVIDER_AUTH_FAILED,
        ),
        (
            httpx.MockTransport(lambda req: httpx.Response(403, text=_SECRET_KEY)),
            GeographicErrorCode.PROVIDER_AUTH_FAILED,
        ),
        (
            httpx.MockTransport(lambda req: httpx.Response(429, text="quota")),
            GeographicErrorCode.PROVIDER_RATE_LIMITED,
        ),
        (
            httpx.MockTransport(lambda req: httpx.Response(503, text="unavailable")),
            GeographicErrorCode.PROVIDER_UNAVAILABLE,
        ),
        (
            httpx.MockTransport(lambda req: httpx.Response(400, text="bad query")),
            GeographicErrorCode.PROVIDER_ERROR,
        ),
        (
            httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={
                        "results": [
                            {"lat": -11.18, "lon": -40.51, "formatted": "Valid"},
                            {"lat": -11.19, "lon": -40.52},
                        ]
                    },
                )
            ),
            GeographicErrorCode.INVALID_RESPONSE,
        ),
    ]

    for transport, expected_code in cases:
        geocoder = GeoapifyGeocoder(
            api_key=_SECRET_KEY,
            client=httpx.Client(transport=transport),
        )
        with pytest.raises(GeocodingError) as exc_info:
            geocoder.geocode_candidates("Jacobina - BA", limit=3)
        assert exc_info.value.error_code is expected_code
        assert _SECRET_KEY not in str(exc_info.value)
        assert exc_info.value.__cause__ is None
