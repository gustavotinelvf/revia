from __future__ import annotations


class GeographicProviderError(RuntimeError):
    """Base technical error raised when an external geographic provider fails."""


class GeocodingError(GeographicProviderError):
    """Raised when a geocoding provider fails due to HTTP, timeout, or invalid payload."""


class RoutingError(GeographicProviderError):
    """Raised when a routing provider fails or reports an unroutable error response."""
