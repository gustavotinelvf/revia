from __future__ import annotations

from decimal import Decimal

import pytest

from app.application.geographic_models import (
    GeocodeAddressInput,
    GeocodeAddressOutput,
    GeocodeLookupStatus,
    StructuredAddress,
)
from app.application.use_cases import GeocodeAddressUseCase
from app.domain.exceptions import DomainValidationError
from app.geographic.contracts import Coordinate, GeocodeResult
from app.geographic.exceptions import GeocodingError, GeographicErrorCode

_COORD_A = Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117"))
_COORD_B = Coordinate(latitude=Decimal("-11.1852"), longitude=Decimal("-40.5194"))


class _StubGeocoder:
    def __init__(self, candidates: object) -> None:
        self._candidates = candidates
        self.calls: list[tuple[str, int]] = []

    def geocode(self, address: str) -> GeocodeResult | None:
        _ = address
        raise AssertionError("GeocodeAddressUseCase must call geocode_candidates().")

    def geocode_candidates(
        self,
        address: str,
        *,
        limit: int = 5,
    ) -> tuple[GeocodeResult, ...]:
        self.calls.append((address, limit))
        return self._candidates  # type: ignore[return-value]


class _RaisingGeocoder:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def geocode(self, address: str) -> GeocodeResult | None:
        _ = address
        raise self._exc

    def geocode_candidates(
        self,
        address: str,
        *,
        limit: int = 5,
    ) -> tuple[GeocodeResult, ...]:
        _ = (address, limit)
        raise self._exc


def _candidate(
    *,
    formatted: str = "Rua Senador Pedro Lago, 120, Jacobina - BA, Brazil",
    coordinate: Coordinate = _COORD_A,
    confidence: Decimal | None = Decimal("0.94"),
    confidence_street_level: Decimal | None = Decimal("0.94"),
    confidence_building_level: Decimal | None = Decimal("0.88"),
    match_type: str | None = "full_match",
    result_type: str | None = "building",
) -> GeocodeResult:
    return GeocodeResult(
        query="Rua Senador Pedro Lago, 120, Jacobina - BA",
        coordinate=coordinate,
        formatted_address=formatted,
        confidence=confidence,
        confidence_street_level=confidence_street_level,
        confidence_building_level=confidence_building_level,
        match_type=match_type,
        result_type=result_type,
        country_code="br",
        city="Jacobina",
        postcode="44700-000",
        provider="stub",
    )


def test_geocode_address_matches_single_precise_candidate_and_requires_confirmation() -> (
    None
):
    stub = _StubGeocoder((_candidate(),))
    use_case = GeocodeAddressUseCase(geocoder=stub)

    result = use_case.execute(
        GeocodeAddressInput(
            query="  Rua Senador   Pedro Lago, 120\nJacobina - BA  ",
            limit=4,
        )
    )

    assert result.status is GeocodeLookupStatus.MATCHED
    assert result.query == "Rua Senador Pedro Lago, 120 Jacobina - BA"
    assert len(result.candidates) == 1
    assert result.warnings == ()
    assert result.requires_human_confirmation is True
    assert stub.calls == [("Rua Senador Pedro Lago, 120 Jacobina - BA", 4)]


def test_geocode_address_builds_sanitized_query_from_structured_address() -> None:
    stub = _StubGeocoder((_candidate(),))
    use_case = GeocodeAddressUseCase(geocoder=stub)

    result = use_case.execute(
        GeocodeAddressInput(
            structured_address=StructuredAddress(
                street="  Av. Orlando Pires ",
                number=" 45 ",
                neighborhood=" Centro ",
                city=" Jacobina ",
                state=" BA ",
                postal_code=" 44700-000 ",
                country=" Brasil ",
            ),
            limit=3,
        )
    )

    assert result.status is GeocodeLookupStatus.MATCHED
    assert (
        result.query == "Av. Orlando Pires, 45, Centro, Jacobina, BA, 44700-000, Brasil"
    )
    assert stub.calls == [(result.query, 3)]


def test_geocode_address_returns_not_found_when_provider_returns_empty() -> None:
    stub = _StubGeocoder(())
    use_case = GeocodeAddressUseCase(geocoder=stub)

    result = use_case.execute(GeocodeAddressInput(query="Rua Inexistente 9999"))

    assert result.status is GeocodeLookupStatus.NOT_FOUND
    assert result.candidates == ()
    assert result.warnings == ()
    assert result.requires_human_confirmation is True


def test_geocode_address_marks_multiple_candidates_as_ambiguous() -> None:
    first = _candidate(
        formatted="Rua A, Centro, Jacobina - BA",
        coordinate=_COORD_A,
        confidence=Decimal("0.98"),
    )
    second = _candidate(
        formatted="Rua A, Estacao, Jacobina - BA",
        coordinate=_COORD_B,
        confidence=Decimal("0.91"),
    )
    stub = _StubGeocoder((first, second))
    use_case = GeocodeAddressUseCase(geocoder=stub)

    result = use_case.execute(GeocodeAddressInput(query="Rua A, Jacobina - BA"))

    assert result.status is GeocodeLookupStatus.AMBIGUOUS
    assert result.candidates == (first, second)
    assert any(w.code == "MULTIPLE_CANDIDATES" for w in result.warnings)
    assert result.requires_human_confirmation is True


@pytest.mark.parametrize(
    ("candidate", "expected_warning_code"),
    [
        (
            _candidate(
                confidence=Decimal(1),
                result_type="city",
                match_type="full_match",
            ),
            "COARSE_RESULT_TYPE",
        ),
        (
            _candidate(
                confidence=Decimal("0.95"),
                result_type="street",
                match_type="match_by_street",
            ),
            "PARTIAL_ADDRESS_MATCH",
        ),
        (
            _candidate(
                confidence=Decimal("0.99"),
                result_type=None,
                match_type=None,
            ),
            "MISSING_PRECISION_METADATA",
        ),
        (
            _candidate(
                confidence=Decimal("0.92"),
                confidence_building_level=Decimal(0),
                result_type="building",
                match_type="full_match",
            ),
            "UNCONFIRMED_ADDRESS_GRANULARITY",
        ),
    ],
)
def test_geocode_address_never_treats_high_confidence_as_guarantee_when_metadata_is_weak(
    candidate: GeocodeResult,
    expected_warning_code: str,
) -> None:
    stub = _StubGeocoder((candidate,))
    use_case = GeocodeAddressUseCase(geocoder=stub)

    result = use_case.execute(GeocodeAddressInput(query="Jacobina - BA"))

    assert result.status is GeocodeLookupStatus.AMBIGUOUS
    assert any(w.code == expected_warning_code for w in result.warnings)
    assert result.requires_human_confirmation is True


def test_geocode_address_rejects_invalid_inputs_and_pii_without_calling_provider() -> (
    None
):
    stub = _StubGeocoder(())
    use_case = GeocodeAddressUseCase(geocoder=stub)

    with pytest.raises(DomainValidationError, match="geocoder"):
        GeocodeAddressUseCase(geocoder=object())  # pyright: ignore[reportArgumentType]

    with pytest.raises(DomainValidationError, match="GeocodeAddressInput"):
        use_case.execute("Rua A")  # pyright: ignore[reportArgumentType]

    with pytest.raises(DomainValidationError, match="exactly one"):
        GeocodeAddressInput()

    with pytest.raises(DomainValidationError, match="exactly one"):
        GeocodeAddressInput(
            query="Rua A",
            structured_address=StructuredAddress(street="Rua A"),
        )

    with pytest.raises(DomainValidationError, match="limit"):
        GeocodeAddressInput(query="Rua A", limit=0)

    with pytest.raises(DomainValidationError, match="limit"):
        GeocodeAddressInput(query="Rua A", limit=True)

    with pytest.raises(DomainValidationError, match="email"):
        use_case.execute(GeocodeAddressInput(query="Rua A, cliente@exemplo.com"))

    with pytest.raises(DomainValidationError, match="email"):
        use_case.execute(
            GeocodeAddressInput(
                structured_address=StructuredAddress(
                    street="Rua A",
                    neighborhood="pessoal@dominio.com",
                )
            )
        )

    assert stub.calls == []


def test_geocode_address_propagates_provider_error_and_rejects_malformed_return() -> (
    None
):
    raising = _RaisingGeocoder(
        GeocodingError("timed out", error_code=GeographicErrorCode.PROVIDER_TIMEOUT)
    )
    with pytest.raises(GeocodingError) as exc_info:
        GeocodeAddressUseCase(geocoder=raising).execute(
            GeocodeAddressInput(query="Jacobina - BA")
        )
    assert exc_info.value.error_code is GeographicErrorCode.PROVIDER_TIMEOUT

    bad_return = _StubGeocoder("not-a-sequence")
    with pytest.raises(GeocodingError) as bad_exc:
        GeocodeAddressUseCase(geocoder=bad_return).execute(
            GeocodeAddressInput(query="Jacobina - BA")
        )
    assert bad_exc.value.error_code is GeographicErrorCode.INVALID_RESPONSE


def test_geocode_address_output_invariants() -> None:
    with pytest.raises(DomainValidationError, match="NOT_FOUND"):
        GeocodeAddressOutput(
            status=GeocodeLookupStatus.NOT_FOUND,
            query="Rua A",
            candidates=(_candidate(),),
        )
    with pytest.raises(DomainValidationError, match="MATCHED"):
        GeocodeAddressOutput(
            status=GeocodeLookupStatus.MATCHED,
            query="Rua A",
            candidates=(),
        )
    with pytest.raises(DomainValidationError, match="AMBIGUOUS"):
        GeocodeAddressOutput(
            status=GeocodeLookupStatus.AMBIGUOUS,
            query="Rua A",
            candidates=(),
        )
