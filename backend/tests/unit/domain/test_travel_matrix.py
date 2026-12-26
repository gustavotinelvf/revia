from __future__ import annotations

from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.travel_matrix import TravelMatrix


def _make_asymmetric_matrix() -> TravelMatrix:
    return TravelMatrix.from_sequences(
        location_ids=["D", "C3", "C4"],
        distances=[
            [Decimal(0), Decimal(9), Decimal(8)],
            [Decimal(9), Decimal(0), Decimal(3)],
            [Decimal(8), Decimal(5), Decimal(0)],
        ],
        distance_unit=" KM ",
    )


def test_travel_matrix_preserves_directed_asymmetry_and_normalizes_units() -> None:
    matrix = _make_asymmetric_matrix()

    assert matrix.distance_unit == "km"
    assert matrix.location_ids == ("D", "C3", "C4")
    assert matrix.distance_between("C3", "C4") == Decimal(3)
    assert matrix.distance_between("C4", "C3") == Decimal(5)
    assert matrix.distance_between("D", "D") == Decimal(0)
    assert matrix.contains_location("C3") is True
    assert matrix.contains_location("C99") is False


def test_travel_matrix_accepts_single_location() -> None:
    matrix = TravelMatrix.from_sequences(
        location_ids=[" D "],
        distances=[[Decimal(0)]],
    )

    assert matrix.location_ids == ("D",)
    assert matrix.distance_between("D", "D") == Decimal(0)


def test_travel_matrix_supports_optional_durations() -> None:
    matrix = TravelMatrix.from_sequences(
        location_ids=["D", "C1"],
        distances=[
            [Decimal(0), Decimal(4)],
            [Decimal(4), Decimal(0)],
        ],
        durations=[
            [Decimal(0), Decimal("12.5")],
            [Decimal("14.0"), Decimal(0)],
        ],
        duration_unit=" MIN ",
    )

    assert matrix.duration_unit == "min"
    assert matrix.duration_between("D", "C1") == Decimal("12.5")
    assert matrix.duration_between("C1", "D") == Decimal("14.0")


def test_travel_matrix_duration_between_fails_without_durations() -> None:
    matrix = _make_asymmetric_matrix()

    with pytest.raises(DomainValidationError, match="does not contain duration data"):
        matrix.duration_between("D", "C3")


def test_travel_matrix_rejects_durations_without_duration_unit() -> None:
    with pytest.raises(DomainValidationError, match="duration_unit must be provided"):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=[[Decimal(0), Decimal(4)], [Decimal(4), Decimal(0)]],
            durations=[[Decimal(0), Decimal(10)], [Decimal(10), Decimal(0)]],
        )


def test_travel_matrix_rejects_duration_unit_without_durations() -> None:
    with pytest.raises(DomainValidationError, match="duration_unit cannot be set"):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=[[Decimal(0), Decimal(4)], [Decimal(4), Decimal(0)]],
            duration_unit="min",
        )


def test_travel_matrix_rejects_empty_locations() -> None:
    with pytest.raises(DomainValidationError, match="at least one location"):
        TravelMatrix(location_ids=(), distances=())


@pytest.mark.parametrize("invalid_id", ["", "   ", 123, None])
def test_travel_matrix_rejects_invalid_location_id(invalid_id: object) -> None:
    bad_ids: tuple[object, ...] = ("D", invalid_id)

    with pytest.raises(DomainValidationError, match="non-empty string"):
        TravelMatrix(
            location_ids=bad_ids,  # pyright: ignore[reportArgumentType]
            distances=(
                (Decimal(0), Decimal(4)),
                (Decimal(4), Decimal(0)),
            ),
        )


def test_travel_matrix_rejects_duplicate_location_ids_after_stripping() -> None:
    with pytest.raises(DomainValidationError, match="Duplicate location_id"):
        TravelMatrix.from_sequences(
            location_ids=["D", " D "],
            distances=[[Decimal(0), Decimal(1)], [Decimal(1), Decimal(0)]],
        )


def test_travel_matrix_rejects_non_square_row_count() -> None:
    with pytest.raises(DomainValidationError, match="row count"):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=[[Decimal(0), Decimal(4)]],
        )


def test_travel_matrix_rejects_non_square_row_length() -> None:
    with pytest.raises(DomainValidationError, match="row 1 length"):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=[[Decimal(0), Decimal(4)], [Decimal(4)]],
        )


def test_travel_matrix_rejects_non_zero_diagonal_in_distances() -> None:
    with pytest.raises(DomainValidationError, match="Diagonal distances"):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=[[Decimal(0), Decimal(4)], [Decimal(4), Decimal(1)]],
        )


def test_travel_matrix_rejects_non_zero_diagonal_in_durations() -> None:
    with pytest.raises(DomainValidationError, match="Diagonal durations"):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=[[Decimal(0), Decimal(4)], [Decimal(4), Decimal(0)]],
            durations=[[Decimal(2), Decimal(10)], [Decimal(10), Decimal(0)]],
            duration_unit="min",
        )


@pytest.mark.parametrize(
    "bad_cell",
    [Decimal(-1), Decimal("NaN"), Decimal("Infinity"), 4, 4.5, None],
)
def test_travel_matrix_rejects_invalid_distance_cell(bad_cell: object) -> None:
    bad_distances: list[list[object]] = [
        [Decimal(0), bad_cell],
        [Decimal(4), Decimal(0)],
    ]

    with pytest.raises(DomainValidationError):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=bad_distances,  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize("invalid_unit", ["", "   ", 123, None])
def test_travel_matrix_rejects_invalid_distance_unit(invalid_unit: object) -> None:
    with pytest.raises(DomainValidationError, match="non-empty string"):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=[[Decimal(0), Decimal(4)], [Decimal(4), Decimal(0)]],
            distance_unit=invalid_unit,  # pyright: ignore[reportArgumentType]
        )


@pytest.mark.parametrize("invalid_unit", ["", "   ", 123])
def test_travel_matrix_rejects_invalid_duration_unit(invalid_unit: object) -> None:
    with pytest.raises(DomainValidationError, match="non-empty string"):
        TravelMatrix.from_sequences(
            location_ids=["D", "C1"],
            distances=[[Decimal(0), Decimal(4)], [Decimal(4), Decimal(0)]],
            durations=[[Decimal(0), Decimal(10)], [Decimal(10), Decimal(0)]],
            duration_unit=invalid_unit,  # pyright: ignore[reportArgumentType]
        )


def test_travel_matrix_rejects_unknown_location_lookup() -> None:
    matrix = TravelMatrix.from_sequences(
        location_ids=["D", "C1"],
        distances=[[Decimal(0), Decimal(4)], [Decimal(4), Decimal(0)]],
        durations=[[Decimal(0), Decimal(10)], [Decimal(10), Decimal(0)]],
        duration_unit="min",
    )

    with pytest.raises(DomainValidationError, match="Unknown location_id"):
        matrix.distance_between("D", "C99")

    with pytest.raises(DomainValidationError, match="Unknown location_id"):
        matrix.duration_between("C99", "D")


def test_travel_matrix_defensively_copies_input_sequences_and_is_immutable() -> None:
    location_ids = ["D", "C1"]
    distances = [[Decimal(0), Decimal(4)], [Decimal(4), Decimal(0)]]
    durations = [[Decimal(0), Decimal(10)], [Decimal(10), Decimal(0)]]

    matrix = TravelMatrix.from_sequences(
        location_ids=location_ids,
        distances=distances,
        durations=durations,
        duration_unit="min",
    )

    location_ids.append("C2")
    distances[0][1] = Decimal(999)
    durations[0][1] = Decimal(999)

    assert matrix.location_ids == ("D", "C1")
    assert matrix.distance_between("D", "C1") == Decimal(4)
    assert matrix.duration_between("D", "C1") == Decimal(10)

    with pytest.raises(FrozenInstanceError):
        matrix.distance_unit = "m"  # pyright: ignore[reportAttributeAccessIssue]