from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    GeocodeResult,
    RouteGeometry,
    SnapResult,
)


class Geocoder(Protocol):
    """Port defining the provider-independent forward geocoding contract.

    Implementations convert a sanitized postal address string (containing only
    geographic fields, without recipient names or phone numbers) into a
    ``GeocodeResult``, or return ``None`` when the provider succeeds with no
    matching location.

    Invalid inputs raise ``DomainValidationError``. Provider/HTTP/timeout/payload
    failures raise ``GeocodingError``.

    Note: Asynchronous batch geocoding (e.g. Geoapify Batch API) is intentionally
    out of scope for Phase 1 and will be modeled as a separate contract when
    job polling and persistence are introduced.
    """

    def geocode(self, address: str) -> GeocodeResult | None: ...

    def geocode_candidates(
        self,
        address: str,
        *,
        limit: int = 5,
    ) -> tuple[GeocodeResult, ...]: ...


class RoutingProvider(Protocol):
    """Port defining provider-independent road network snapping, matrix, and geometry.

    Implementations must:
    - Preserve exact input coordinate ordering.
    - Preserve directed asymmetry in distance and duration matrices.
    - Keep unreachable pairs as ``None`` (never substituting straight-line distances).
    - Convert provider-native units cleanly to domain units (``km`` and ``s``).

    Invalid inputs raise ``DomainValidationError``. Provider/HTTP/timeout/payload
    failures raise ``RoutingError``.
    """

    def snap(self, coordinate: Coordinate) -> SnapResult: ...

    def distance_matrix(
        self,
        origins: Sequence[Coordinate],
        destinations: Sequence[Coordinate] | None = None,
    ) -> DistanceMatrix: ...

    def route_geometry(
        self,
        waypoints: Sequence[Coordinate],
    ) -> RouteGeometry: ...
