from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

import pytest

from app.application.geographic_models import (
    NamedCoordinate,
    UnreachableLocationPair,
)
from app.application.use_cases import BuildTravelMatrixUseCase
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    RouteGeometry,
    SnapResult,
)
from app.geographic.exceptions import GeographicErrorCode, RoutingError

_D = NamedCoordinate(
    location_id="D",
    coordinate=Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117")),
)
_C1 = NamedCoordinate(
    location_id="C1",
    coordinate=Coordinate(latitude=Decimal("-11.1842"), longitude=Decimal("-40.5191")),
)
_C2 = NamedCoordinate(
    location_id="C2",
    coordinate=Coordinate(latitude=Decimal("-11.1755"), longitude=Decimal("-40.5060")),
)


class _StubMatrixProvider:
    def __init__(self, result: object) -> None:
        self._result = result
        self.calls: list[tuple[Coordinate, ...]] = []

    def snap(self, coordinate: Coordinate) -> SnapResult:
        _ = coordinate
        raise AssertionError("Not expected in BuildTravelMatrixUseCase tests.")

    def distance_matrix(
        self,
        origins: Sequence[Coordinate],
        destinations: Sequence[Coordinate] | None = None,
    ) -> DistanceMatrix:
        assert destinations is None
        self.calls.append(tuple(origins))
        if isinstance(self._result, Exception):
            raise self._result
        return self._result  # type: ignore[return-value]

    def route_geometry(self, waypoints: Sequence[Coordinate]) -> RouteGeometry:
        _ = waypoints
        raise AssertionError("Not expected in BuildTravelMatrixUseCase tests.")


def test_build_travel_matrix_preserves_order_directed_asymmetry_and_durations() -> None:
    coords = (_D.coordinate, _C1.coordinate, _C2.coordinate)
    provider = _StubMatrixProvider(
        DistanceMatrix(
            origins=coords,
            destinations=coords,
            distances=(
                (Decimal(0), Decimal("1.25"), Decimal("3.40")),
                (Decimal("1.80"), Decimal(0), Decimal("2.10")),
                (Decimal("3.95"), Decimal("2.50"), Decimal(0)),
            ),
            distance_unit="km",
            durations=(
                (Decimal(0), Decimal(120), Decimal(300)),
                (Decimal(165), Decimal(0), Decimal(200)),
                (Decimal(340), Decimal(230), Decimal(0)),
            ),
            duration_unit="s",
        )
    )
    use_case = BuildTravelMatrixUseCase(routing_provider=provider)

    output = use_case.execute((_D, _C1, _C2))

    assert provider.calls == [coords]
    assert output.location_ids == ("D", "C1", "C2")
    assert output.is_routable is True
    assert output.unreachable_pairs == ()
    assert output.travel_matrix is not None
    assert output.travel_matrix.location_ids == ("D", "C1", "C2")
    assert output.travel_matrix.distance_between("D", "C1") == Decimal("1.25")
    assert output.travel_matrix.distance_between("C1", "D") == Decimal("1.80")
    assert output.travel_matrix.duration_between("C1", "D") == Decimal(165)


def test_build_travel_matrix_translates_unreachable_pairs_and_withholds_travel_matrix() -> (
    None
):
    coords = (_D.coordinate, _C1.coordinate, _C2.coordinate)
    provider = _StubMatrixProvider(
        DistanceMatrix(
            origins=coords,
            destinations=coords,
            distances=(
                (Decimal(0), Decimal("1.25"), None),
                (Decimal("1.80"), Decimal(0), Decimal("2.10")),
                (None, Decimal("2.50"), Decimal(0)),
            ),
            distance_unit="km",
            durations=(
                (Decimal(0), Decimal(120), None),
                (Decimal(165), Decimal(0), None),
                (None, Decimal(230), Decimal(0)),
            ),
            duration_unit="s",
        )
    )
    use_case = BuildTravelMatrixUseCase(routing_provider=provider)

    output = use_case.execute((_D, _C1, _C2))

    assert output.is_routable is False
    assert output.travel_matrix is None
    assert output.distance_matrix.distance_between(0, 2) is None
    assert output.distance_matrix.distance_between(2, 0) is None
    assert output.unreachable_pairs == (
        UnreachableLocationPair(
            origin_id="D",
            destination_id="C2",
            origin_index=0,
            destination_index=2,
        ),
        UnreachableLocationPair(
            origin_id="C1",
            destination_id="C2",
            origin_index=1,
            destination_index=2,
        ),
        UnreachableLocationPair(
            origin_id="C2",
            destination_id="D",
            origin_index=2,
            destination_index=0,
        ),
    )


def test_build_travel_matrix_rejects_invalid_inputs_and_dimension_mismatch() -> None:
    with pytest.raises(DomainValidationError, match="routing_provider"):
        BuildTravelMatrixUseCase(routing_provider=object())  # pyright: ignore[reportArgumentType]

    coords = (_D.coordinate, _C1.coordinate)
    stub = _StubMatrixProvider(
        DistanceMatrix(
            origins=coords,
            destinations=coords,
            distances=((Decimal(0), Decimal(1)), (Decimal(1), Decimal(0))),
        )
    )
    use_case = BuildTravelMatrixUseCase(routing_provider=stub)

    with pytest.raises(DomainValidationError, match="at least 2"):
        use_case.execute((_D,))

    with pytest.raises(DomainValidationError, match="Duplicate"):
        use_case.execute((_D, NamedCoordinate("D", _C1.coordinate)))

    with pytest.raises(DomainValidationError, match="NamedCoordinate"):
        use_case.execute("DC1")  # pyright: ignore[reportArgumentType]

    assert stub.calls == []

    # Provider returns mismatched dimension (2x2 for 3 inputs)
    with pytest.raises(RoutingError, match="dimensions") as exc_info:
        use_case.execute((_D, _C1, _C2))
    assert exc_info.value.error_code is GeographicErrorCode.INVALID_RESPONSE
