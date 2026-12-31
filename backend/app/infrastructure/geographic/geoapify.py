from __future__ import annotations

import json
import math
import re
from decimal import Decimal
from types import TracebackType
from typing import Self, cast
from urllib.parse import urlparse

import httpx
from pydantic import SecretStr

from app.config.settings import Settings
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import Coordinate, GeocodeResult
from app.geographic.exceptions import GeocodingError

_EMAIL_PATTERN = re.compile(r"\S+@\S+\.\S+")
_WHITESPACE_PATTERN = re.compile(r"\s+")
_MAX_TIMEOUT_SECONDS = 120.0


def _ensure_required_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return _WHITESPACE_PATTERN.sub(" ", value.strip())


def _ensure_optional_address_part(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise DomainValidationError(f"{field_name} must be a string or None.")
    cleaned = _WHITESPACE_PATTERN.sub(" ", value.strip())
    return cleaned if cleaned else None


def _ensure_optional_client(value: object) -> httpx.Client | None:
    if value is None:
        return None
    if not isinstance(value, httpx.Client):
        raise DomainValidationError("client must be an httpx.Client or None.")
    return value


def build_geocoding_address(
    *,
    street: str,
    number: str | None = None,
    neighborhood: str | None = None,
    city: str | None = None,
    state: str | None = None,
    postal_code: str | None = None,
    country: str | None = None,
) -> str:
    """Build a sanitized postal address string containing only geographic fields.

    Intentionally excludes personal or delivery metadata such as recipient name,
    phone number, tax ID, or delivery instructions.
    """
    street_part = _ensure_required_str(street, "street")
    clean_number = _ensure_optional_address_part(number, "number")
    if clean_number is not None:
        street_part = f"{street_part}, {clean_number}"

    parts: list[str] = [street_part]
    for field_name, raw_value in (
        ("neighborhood", neighborhood),
        ("city", city),
        ("state", state),
        ("postal_code", postal_code),
        ("country", country),
    ):
        cleaned = _ensure_optional_address_part(raw_value, field_name)
        if cleaned is not None:
            parts.append(cleaned)

    return ", ".join(parts)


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


def _to_decimal(value: object, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise GeocodingError(f"Geoapify field {field_name!r} cannot be a boolean.")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise GeocodingError(f"Geoapify field {field_name!r} must be finite.")
        return value
    if isinstance(value, int):
        return Decimal(value)
    raise GeocodingError(f"Geoapify field {field_name!r} must be a JSON number.")


def _to_optional_decimal(value: object, field_name: str) -> Decimal | None:
    if value is None:
        return None
    return _to_decimal(value, field_name)


def _to_optional_str(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise GeocodingError(f"Geoapify field {field_name!r} must be a string.")
    stripped = value.strip()
    return stripped if stripped else None


class GeoapifyGeocoder:
    """Geoapify Forward Geocoding adapter implementing the Geocoder port.

    Uses ``GET /v1/geocode/search`` with ``format=json`` and ``limit=1``.
    Credentials are never included in repr output, logs, or raised exceptions.

    Note: Geoapify's asynchronous Batch Geocoding API is not implemented in
    Phase 1; ``_sanitize_address`` and ``_parse_result_item`` are isolated so
    future batch support can reuse the exact same validation and parsing pipeline.
    """

    def __init__(
        self,
        api_key: str | SecretStr,
        *,
        base_url: str = "https://api.geoapify.com",
        timeout_seconds: float = 10.0,
        client: httpx.Client | None = None,
    ) -> None:
        raw_key: object = (
            api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
        )
        validated_key = _ensure_required_str(raw_key, "Geoapify api_key")
        validated_client = _ensure_optional_client(client)

        self._api_key = validated_key
        self._base_url = _validate_base_url(base_url)
        self._timeout_seconds = _validate_timeout(timeout_seconds)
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
        client: httpx.Client | None = None,
    ) -> GeoapifyGeocoder:
        """Instantiate GeoapifyGeocoder from centralized application Settings."""
        if settings.geoapify_api_key is None:
            raise GeocodingError(
                "GEOAPIFY_API_KEY is not configured in application settings."
            )
        return cls(
            api_key=settings.geoapify_api_key,
            base_url=settings.geoapify_base_url,
            timeout_seconds=settings.geoapify_timeout_seconds,
            client=client,
        )

    def __repr__(self) -> str:
        return (
            f"GeoapifyGeocoder(base_url={self._base_url!r}, "
            f"timeout_seconds={self._timeout_seconds!r}, api_key='***')"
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

    @staticmethod
    def _sanitize_address(address: object) -> str:
        if not isinstance(address, str) or not address.strip():
            raise DomainValidationError("address must be a non-empty string.")
        normalized = _WHITESPACE_PATTERN.sub(" ", address.strip())
        if _EMAIL_PATTERN.search(normalized):
            raise DomainValidationError(
                "address must contain only geographic fields, without email addresses."
            )
        return normalized

    @staticmethod
    def _parse_result_item(query: str, raw_item: object) -> GeocodeResult:
        if not isinstance(raw_item, dict):
            raise GeocodingError("Geoapify result item must be a JSON object.")
        item = cast(dict[str, object], raw_item)

        latitude = _to_decimal(item.get("lat"), "lat")
        longitude = _to_decimal(item.get("lon"), "lon")
        formatted = _to_optional_str(item.get("formatted"), "formatted")
        if formatted is None:
            raise GeocodingError(
                "Geoapify result item is missing a non-empty 'formatted' address."
            )

        raw_rank = item.get("rank")
        rank: dict[str, object] = {}
        if raw_rank is not None:
            if not isinstance(raw_rank, dict):
                raise GeocodingError("Geoapify field 'rank' must be a JSON object.")
            rank = cast(dict[str, object], raw_rank)

        confidence = _to_optional_decimal(rank.get("confidence"), "rank.confidence")
        confidence_city = _to_optional_decimal(
            rank.get("confidence_city_level"), "rank.confidence_city_level"
        )
        confidence_street = _to_optional_decimal(
            rank.get("confidence_street_level"), "rank.confidence_street_level"
        )
        confidence_building = _to_optional_decimal(
            rank.get("confidence_building_level"), "rank.confidence_building_level"
        )
        match_type = _to_optional_str(rank.get("match_type"), "rank.match_type")
        result_type = _to_optional_str(item.get("result_type"), "result_type")
        country_code = _to_optional_str(item.get("country_code"), "country_code")
        city = _to_optional_str(item.get("city"), "city")
        postcode = _to_optional_str(item.get("postcode"), "postcode")

        try:
            coordinate = Coordinate(latitude=latitude, longitude=longitude)
            return GeocodeResult(
                query=query,
                coordinate=coordinate,
                formatted_address=formatted,
                confidence=confidence,
                confidence_city_level=confidence_city,
                confidence_street_level=confidence_street,
                confidence_building_level=confidence_building,
                match_type=match_type,
                result_type=result_type,
                country_code=country_code,
                city=city,
                postcode=postcode,
                provider="geoapify",
            )
        except DomainValidationError as exc:
            raise GeocodingError(
                f"Geoapify returned invalid geographic values: {exc}"
            ) from None

    def geocode(self, address: str) -> GeocodeResult | None:
        """Geocode a single postal address string using Geoapify Search API."""
        sanitized = self._sanitize_address(address)
        url = f"{self._base_url}/v1/geocode/search"

        try:
            response = self._client.get(
                url,
                params={
                    "text": sanitized,
                    "format": "json",
                    "limit": "1",
                    "apiKey": self._api_key,
                },
                timeout=self._timeout_seconds,
            )
        except httpx.TimeoutException:
            # Do not chain the raw httpx exception because its request URL holds apiKey.
            raise GeocodingError(
                f"Geoapify geocoding request timed out after {self._timeout_seconds}s."
            ) from None
        except httpx.HTTPError as exc:
            raise GeocodingError(
                f"Geoapify geocoding request failed ({type(exc).__name__})."
            ) from None

        if response.status_code in {401, 403}:
            raise GeocodingError(
                f"Geoapify authentication failed with HTTP {response.status_code}."
            )
        if response.status_code == 429:
            raise GeocodingError("Geoapify rate limit exceeded (HTTP 429).")
        if response.status_code >= 400:
            raise GeocodingError(
                f"Geoapify geocoding request failed with HTTP {response.status_code}."
            )

        try:
            payload: object = json.loads(response.text, parse_float=Decimal)
        except ValueError, TypeError:
            raise GeocodingError(
                "Geoapify returned a non-JSON response payload."
            ) from None

        if not isinstance(payload, dict):
            raise GeocodingError("Geoapify response root must be a JSON object.")
        payload_dict = cast(dict[str, object], payload)

        results = payload_dict.get("results")
        if not isinstance(results, list):
            raise GeocodingError("Geoapify response is missing a valid 'results' list.")
        results_list = cast(list[object], results)
        if not results_list:
            return None

        return self._parse_result_item(sanitized, results_list[0])
