from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType

from app.domain.exceptions import DomainValidationError


def _ensure_finite_decimal(value: object, field_name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    return value


def _ensure_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


@dataclass(frozen=True, slots=True)
class TravelMatrix:
    """Immutable, provider-independent directed distance and optional duration matrix."""

    location_ids: tuple[str, ...]
    distances: tuple[tuple[Decimal, ...], ...]
    distance_unit: str = "km"
    durations: tuple[tuple[Decimal, ...], ...] | None = None
    duration_unit: str | None = None
    _index_by_location: Mapping[str, int] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        validated_distance_unit = _ensure_non_empty_str(
            self.distance_unit, "distance_unit"
        ).lower()
        object.__setattr__(self, "distance_unit", validated_distance_unit)

        if not self.location_ids:
            raise DomainValidationError("TravelMatrix must contain at least one location.")

        normalized_ids: list[str] = []
        seen: set[str] = set()
        for loc_id in self.location_ids:
            clean_id = _ensure_non_empty_str(loc_id, "Every location_id in TravelMatrix")
            if clean_id in seen:
                raise DomainValidationError(
                    f"Duplicate location_id in TravelMatrix: {clean_id!r}."
                )
            seen.add(clean_id)
            normalized_ids.append(clean_id)

        ids_tuple = tuple(normalized_ids)
        distances_tuple = tuple(tuple(row) for row in self.distances)
        object.__setattr__(self, "location_ids", ids_tuple)
        object.__setattr__(self, "distances", distances_tuple)

        size = len(ids_tuple)
        self._validate_square_matrix(distances_tuple, size, "distances", ids_tuple)

        if self.durations is not None:
            if self.duration_unit is None:
                raise DomainValidationError(
                    "duration_unit must be provided when durations are present."
                )
            validated_duration_unit = _ensure_non_empty_str(
                self.duration_unit, "duration_unit"
            ).lower()
            durations_tuple = tuple(tuple(row) for row in self.durations)
            object.__setattr__(self, "duration_unit", validated_duration_unit)
            object.__setattr__(self, "durations", durations_tuple)
            self._validate_square_matrix(durations_tuple, size, "durations", ids_tuple)
        elif self.duration_unit is not None:
            raise DomainValidationError(
                "duration_unit cannot be set when durations are not provided."
            )

        index_map = {loc_id: i for i, loc_id in enumerate(ids_tuple)}
        object.__setattr__(self, "_index_by_location", MappingProxyType(index_map))

    @staticmethod
    def _validate_square_matrix(
        matrix: tuple[tuple[Decimal, ...], ...],
        expected_size: int,
        field_name: str,
        location_ids: tuple[str, ...],
    ) -> None:
        if len(matrix) != expected_size:
            raise DomainValidationError(
                f"TravelMatrix.{field_name} row count ({len(matrix)}) must match "
                f"location count ({expected_size})."
            )
        for row_idx, row in enumerate(matrix):
            if len(row) != expected_size:
                raise DomainValidationError(
                    f"TravelMatrix.{field_name} row {row_idx} length ({len(row)}) "
                    f"must match location count ({expected_size})."
                )
            for col_idx, val in enumerate(row):
                validated_val = _ensure_finite_decimal(
                    val, f"TravelMatrix.{field_name}[{row_idx}][{col_idx}]"
                )
                if validated_val < Decimal(0):
                    raise DomainValidationError(
                        f"TravelMatrix.{field_name}[{row_idx}][{col_idx}] "
                        "must be non-negative (>= 0)."
                    )
            if row[row_idx] != Decimal(0):
                raise DomainValidationError(
                    f"Diagonal {field_name} entry for location "
                    f"{location_ids[row_idx]!r} must be 0."
                )

    @classmethod
    def from_sequences(
        cls,
        location_ids: Sequence[str],
        distances: Sequence[Sequence[Decimal]],
        distance_unit: str = "km",
        durations: Sequence[Sequence[Decimal]] | None = None,
        duration_unit: str | None = None,
    ) -> TravelMatrix:
        """Build an immutable TravelMatrix from generic Python sequences."""
        return cls(
            location_ids=tuple(location_ids),
            distances=tuple(tuple(row) for row in distances),
            distance_unit=distance_unit,
            durations=(
                tuple(tuple(row) for row in durations) if durations is not None else None
            ),
            duration_unit=duration_unit,
        )

    def distance_between(self, origin_id: str, destination_id: str) -> Decimal:
        """Return directed distance d(origin_id, destination_id)."""
        try:
            i = self._index_by_location[origin_id]
            j = self._index_by_location[destination_id]
        except KeyError as exc:
            raise DomainValidationError(
                f"Unknown location_id in TravelMatrix: {exc.args[0]!r}."
            ) from exc
        return self.distances[i][j]

    def duration_between(self, origin_id: str, destination_id: str) -> Decimal:
        """Return directed travel duration t(origin_id, destination_id), if available."""
        if self.durations is None:
            raise DomainValidationError("TravelMatrix does not contain duration data.")
        try:
            i = self._index_by_location[origin_id]
            j = self._index_by_location[destination_id]
        except KeyError as exc:
            raise DomainValidationError(
                f"Unknown location_id in TravelMatrix: {exc.args[0]!r}."
            ) from exc
        return self.durations[i][j]

    def contains_location(self, location_id: str) -> bool:
        return location_id in self._index_by_location