from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

import pytest

from app.application.use_cases import SnapLocationUseCase
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    RouteGeometry,
    SnapResult,
)
from app.geographic.exceptions import GeographicErrorCode, RoutingError

_ORIGINAL = Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117"))
_SNAPPED = Coordinate(latitude=Decimal("-11.1809"), longitude=Decimal("-40.5121"))
_OTHER = Coordinate(latitude=Decimal("-11.1900"), longitude=Decimal("-40.5200"))


class _StubRoutingProvider:
    def __init__(self, snap_result: object) -> None:
        self._snap_result = snap_result
        self.calls: list[Coordinate] = []

    def snap(self, coordinate: Coordinate) -> SnapResult:
        self.calls.append(coordinate)
        if isinstance(self._snap_result, Exception):
            raise self._snap_result
        return self._snap_result  # type: ignore[return-value]

    def distance_matrix(
        self,
        origins: Sequence[Coordinate],
        destinations: Sequence[Coordinate] | None = None,
    ) -> DistanceMatrix:
        _ = (origins, destinations)
        raise AssertionError("Not expected in SnapLocationUseCase tests.")

    def route_geometry(self, waypoints: Sequence[Coordinate]) -> RouteGeometry:
        _ = waypoints
        raise AssertionError("Not expected in SnapLocationUseCase tests.")


@pytest.mark.parametrize(
    "distance_meters",
    [Decimal(0), Decimal("14.8"), Decimal("499.99"), Decimal(500)],
)
def test_snap_location_within_limit_preserves_original_and_snapped_without_warning(
    distance_meters: Decimal,
) -> None:
    provider = _StubRoutingProvider(
        SnapResult(
            original_coordinate=_ORIGINAL,
            snapped_coordinate=_SNAPPED,
            snap_distance_meters=distance_meters,
            road_name="Av. Orlando Oliveira Pires",
        )
    )
    use_case = SnapLocationUseCase(routing_provider=provider)

    output = use_case.execute(_ORIGINAL)

    assert provider.calls == [_ORIGINAL]
    assert output.original_coordinate == _ORIGINAL
    assert output.snapped_coordinate == _SNAPPED
    assert output.original_coordinate != output.snapped_coordinate
    assert output.snap_distance_meters == distance_meters
    assert output.road_name == "Av. Orlando Oliveira Pires"
    assert output.warnings == ()
    assert output.has_distance_warning is False


@pytest.mark.parametrize(
    "distance_meters",
    [Decimal("500.01"), Decimal("742.5")],
)
def test_snap_location_above_500m_emits_warning_without_rejecting(
    distance_meters: Decimal,
) -> None:
    provider = _StubRoutingProvider(
        SnapResult(
            original_coordinate=_ORIGINAL,
            snapped_coordinate=_SNAPPED,
            snap_distance_meters=distance_meters,
            road_name="BR-324",
        )
    )
    use_case = SnapLocationUseCase(routing_provider=provider)

    output = use_case.execute(_ORIGINAL)

    assert output.original_coordinate == _ORIGINAL
    assert output.snapped_coordinate == _SNAPPED
    assert output.snap_distance_meters == distance_meters
    assert output.has_distance_warning is True
    assert len(output.warnings) == 1
    assert output.warnings[0].code == "SNAP_DISTANCE_EXCEEDED"
    assert str(distance_meters) in output.warnings[0].message


def test_snap_location_propagates_no_routable_segment_and_timeout_errors() -> None:
    no_segment = _StubRoutingProvider(
        RoutingError(
            "No matching segment",
            error_code=GeographicErrorCode.NO_ROUTABLE_SEGMENT,
        )
    )
    with pytest.raises(RoutingError) as seg_exc:
        SnapLocationUseCase(routing_provider=no_segment).execute(_ORIGINAL)
    assert seg_exc.value.error_code is GeographicErrorCode.NO_ROUTABLE_SEGMENT

    timeout = _StubRoutingProvider(
        RoutingError(
            "OSRM timed out",
            error_code=GeographicErrorCode.PROVIDER_TIMEOUT,
        )
    )
    with pytest.raises(RoutingError) as timeout_exc:
        SnapLocationUseCase(routing_provider=timeout).execute(_ORIGINAL)
    assert timeout_exc.value.error_code is GeographicErrorCode.PROVIDER_TIMEOUT


def test_snap_location_rejects_mutated_original_coordinate_from_provider() -> None:
    mutating_provider = _StubRoutingProvider(
        SnapResult(
            original_coordinate=_OTHER,
            snapped_coordinate=_SNAPPED,
            snap_distance_meters=Decimal(10),
        )
    )
    use_case = SnapLocationUseCase(routing_provider=mutating_provider)

    with pytest.raises(RoutingError, match="original_coordinate") as exc_info:
        use_case.execute(_ORIGINAL)
    assert exc_info.value.error_code is GeographicErrorCode.INVALID_RESPONSE


def test_snap_location_validates_constructor_and_execute_inputs() -> None:
    with pytest.raises(DomainValidationError, match="routing_provider"):
        SnapLocationUseCase(routing_provider=object())  # pyright: ignore[reportArgumentType]

    valid_provider = _StubRoutingProvider(
        SnapResult(
            original_coordinate=_ORIGINAL,
            snapped_coordinate=_SNAPPED,
            snap_distance_meters=Decimal(5),
        )
    )
    with pytest.raises(DomainValidationError, match="warning_threshold_meters"):
        SnapLocationUseCase(
            routing_provider=valid_provider,
            warning_threshold_meters=Decimal(0),
        )
    with pytest.raises(DomainValidationError, match="warning_threshold_meters"):
        SnapLocationUseCase(
            routing_provider=valid_provider,
            warning_threshold_meters=True,  # pyright: ignore[reportArgumentType]
        )

    use_case = SnapLocationUseCase(routing_provider=valid_provider)
    with pytest.raises(DomainValidationError, match="Coordinate"):
        use_case.execute((-11.18, -40.51))  # pyright: ignore[reportArgumentType]

    assert valid_provider.calls == []
