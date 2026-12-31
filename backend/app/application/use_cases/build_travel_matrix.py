from __future__ import annotations

from collections.abc import Sequence
from typing import cast

from app.application.geographic_models import (
    BuildTravelMatrixOutput,
    NamedCoordinate,
    UnreachableLocationPair,
)
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import DistanceMatrix
from app.geographic.exceptions import GeographicErrorCode, RoutingError
from app.geographic.ports import RoutingProvider


def _ensure_routing_provider(value: object) -> RoutingProvider:
    if value is None or not callable(getattr(value, "distance_matrix", None)):
        raise DomainValidationError(
            "routing_provider must provide a callable distance_matrix(...) method."
        )
    return cast(RoutingProvider, value)


def _validate_locations(
    locations: object,
) -> tuple[NamedCoordinate, ...]:
    if not isinstance(locations, Sequence) or isinstance(
        locations, (str, bytes, bytearray)
    ):
        raise DomainValidationError(
            "locations must be a sequence of NamedCoordinate instances."
        )
    seq = cast(Sequence[object], locations)
    validated: list[NamedCoordinate] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(seq):
        if not isinstance(item, NamedCoordinate):
            raise DomainValidationError(
                f"locations[{idx}] must be a NamedCoordinate instance."
            )
        if item.location_id in seen_ids:
            raise DomainValidationError(
                f"Duplicate location_id in locations: {item.location_id!r}."
            )
        seen_ids.add(item.location_id)
        validated.append(item)

    if len(validated) < 2:
        raise DomainValidationError(
            "locations must contain at least 2 distinct NamedCoordinate items."
        )
    return tuple(validated)


def _collect_unreachable_pairs(
    distance_matrix: DistanceMatrix,
    location_ids: tuple[str, ...],
) -> tuple[UnreachableLocationPair, ...]:
    pairs: list[UnreachableLocationPair] = []
    seen: set[tuple[int, int]] = set()

    for row_idx, col_idx in distance_matrix.unreachable_pairs():
        seen.add((row_idx, col_idx))
        pairs.append(
            UnreachableLocationPair(
                origin_id=location_ids[row_idx],
                destination_id=location_ids[col_idx],
                origin_index=row_idx,
                destination_index=col_idx,
            )
        )

    if distance_matrix.durations is not None:
        for row_idx, row in enumerate(distance_matrix.durations):
            for col_idx, cell in enumerate(row):
                if cell is None and (row_idx, col_idx) not in seen:
                    seen.add((row_idx, col_idx))
                    pairs.append(
                        UnreachableLocationPair(
                            origin_id=location_ids[row_idx],
                            destination_id=location_ids[col_idx],
                            origin_index=row_idx,
                            destination_index=col_idx,
                        )
                    )

    pairs.sort(key=lambda pair: (pair.origin_index, pair.destination_index))
    return tuple(pairs)


def _ensure_distance_matrix(value: object) -> DistanceMatrix:
    if not isinstance(value, DistanceMatrix):
        raise RoutingError(
            "Routing provider returned an invalid distance matrix "
            f"(expected DistanceMatrix, got {type(value).__name__}).",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    return value


class BuildTravelMatrixUseCase:
    """Build a directed travel matrix for ordered named coordinates.

    Preserves exact location ordering, directed asymmetry, and ``None`` cells
    for unreachable pairs (translated into human location IDs). Produces a
    domain ``TravelMatrix`` exclusively when every pair is routable.
    """

    def __init__(self, routing_provider: RoutingProvider) -> None:
        self._routing_provider = _ensure_routing_provider(routing_provider)

    def execute(
        self,
        locations: Sequence[NamedCoordinate],
    ) -> BuildTravelMatrixOutput:
        """Compute the directed distance/duration matrix for ``locations``."""
        validated = _validate_locations(locations)
        location_ids = tuple(item.location_id for item in validated)
        coordinates = tuple(item.coordinate for item in validated)

        distance_matrix = _ensure_distance_matrix(
            self._routing_provider.distance_matrix(coordinates)
        )
        if not distance_matrix.is_square or len(distance_matrix.origins) != len(
            coordinates
        ):
            raise RoutingError(
                "Routing provider returned a DistanceMatrix with unexpected dimensions "
                f"({len(distance_matrix.origins)}x{len(distance_matrix.destinations)}, "
                f"expected {len(coordinates)}x{len(coordinates)}).",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )

        unreachable_pairs = _collect_unreachable_pairs(distance_matrix, location_ids)
        if unreachable_pairs:
            return BuildTravelMatrixOutput(
                location_ids=location_ids,
                distance_matrix=distance_matrix,
                unreachable_pairs=unreachable_pairs,
                travel_matrix=None,
            )

        travel_matrix = distance_matrix.to_travel_matrix(location_ids)
        return BuildTravelMatrixOutput(
            location_ids=location_ids,
            distance_matrix=distance_matrix,
            unreachable_pairs=(),
            travel_matrix=travel_matrix,
        )
