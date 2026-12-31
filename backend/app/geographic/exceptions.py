from __future__ import annotations

from enum import StrEnum


class GeographicErrorCode(StrEnum):
    """Structured technical classification for geographic provider failures."""

    PROVIDER_UNCONFIGURED = "geographic_provider_unconfigured"
    PROVIDER_TIMEOUT = "geographic_provider_timeout"
    PROVIDER_AUTH_FAILED = "geographic_provider_auth_failed"
    PROVIDER_RATE_LIMITED = "geographic_provider_rate_limited"
    PROVIDER_UNAVAILABLE = "geographic_provider_unavailable"
    INVALID_RESPONSE = "geographic_provider_invalid_response"
    NO_ROUTABLE_SEGMENT = "no_routable_segment"
    NO_ROUTE = "no_route"
    PROVIDER_ERROR = "geographic_provider_error"


class GeographicProviderError(RuntimeError):
    """Base technical error raised when an external geographic provider fails."""

    def __init__(
        self,
        message: str,
        *,
        error_code: GeographicErrorCode = GeographicErrorCode.PROVIDER_ERROR,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code


class GeocodingError(GeographicProviderError):
    """Raised when a geocoding provider fails due to HTTP, timeout, or invalid payload."""


class RoutingError(GeographicProviderError):
    """Raised when a routing provider fails or reports an unroutable error response."""
