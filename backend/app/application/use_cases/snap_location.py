from __future__ import annotations

from decimal import Decimal
from typing import Final, cast

from app.application.geographic_models import GeographicWarning, SnapLocationOutput
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import Coordinate, SnapResult
from app.geographic.exceptions import GeographicErrorCode, RoutingError
from app.geographic.ports import RoutingProvider

DEFAULT_SNAP_WARNING_THRESHOLD_METERS: Final[Decimal] = Decimal(500)
_ZERO: Final[Decimal] = Decimal(0)


def _ensure_routing_provider(value: object) -> RoutingProvider:
    if value is None or not callable(getattr(value, "snap", None)):
        raise DomainValidationError(
            "routing_provider must provide a callable snap(coordinate) method."
        )
    return cast(RoutingProvider, value)


def _ensure_positive_threshold(value: object) -> Decimal:
    if (
        isinstance(value, bool)
        or not isinstance(value, Decimal)
        or not value.is_finite()
        or value <= _ZERO
    ):
        raise DomainValidationError(
            "warning_threshold_meters must be a finite strictly positive Decimal."
        )
    return value


def _ensure_coordinate(value: object) -> Coordinate:
    if not isinstance(value, Coordinate):
        raise DomainValidationError("coordinate must be a Coordinate instance.")
    return value


def _ensure_snap_result(value: object) -> SnapResult:
    if not isinstance(value, SnapResult):
        raise RoutingError(
            "Routing provider returned an invalid snap result "
            f"(expected SnapResult, got {type(value).__name__}).",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    return value


class SnapLocationUseCase:
    """Snap a geographic coordinate onto the routable road network.

    Preserves ``original_coordinate`` and ``snapped_coordinate`` separately and
    emits an advisory warning (without automatic rejection) when the snap
    displacement exceeds ``warning_threshold_meters`` (default 500 m).
    """

    def __init__(
        self,
        routing_provider: RoutingProvider,
        *,
        warning_threshold_meters: Decimal = DEFAULT_SNAP_WARNING_THRESHOLD_METERS,
    ) -> None:
        self._routing_provider = _ensure_routing_provider(routing_provider)
        self._warning_threshold_meters = _ensure_positive_threshold(
            warning_threshold_meters
        )

    @property
    def warning_threshold_meters(self) -> Decimal:
        return self._warning_threshold_meters

    def execute(self, coordinate: Coordinate) -> SnapLocationOutput:
        """Snap ``coordinate`` to the road graph while preserving the original point."""
        validated_coordinate = _ensure_coordinate(coordinate)

        snap_result = _ensure_snap_result(
            self._routing_provider.snap(validated_coordinate)
        )
        if snap_result.original_coordinate != validated_coordinate:
            raise RoutingError(
                "Routing provider altered the original_coordinate during snapping.",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )

        warnings: tuple[GeographicWarning, ...] = ()
        if snap_result.snap_distance_meters > self._warning_threshold_meters:
            warnings = (
                GeographicWarning(
                    code="SNAP_DISTANCE_EXCEEDED",
                    message=(
                        f"Snapped coordinate moved {snap_result.snap_distance_meters} m "
                        f"from the original point, exceeding the "
                        f"{self._warning_threshold_meters} m advisory threshold."
                    ),
                ),
            )

        return SnapLocationOutput.from_snap_result(snap_result, warnings=warnings)
