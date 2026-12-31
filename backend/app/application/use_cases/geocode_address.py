from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Final, cast

from app.application.geographic_models import (
    GeocodeAddressInput,
    GeocodeAddressOutput,
    GeocodeLookupStatus,
    GeographicWarning,
)
from app.domain.exceptions import DomainValidationError
from app.geographic.address import sanitize_geocoding_address
from app.geographic.contracts import GeocodeResult
from app.geographic.exceptions import GeocodingError, GeographicErrorCode
from app.geographic.ports import Geocoder

_COARSE_RESULT_TYPES: Final[frozenset[str]] = frozenset(
    {
        "country",
        "state",
        "county",
        "city",
        "postcode",
        "suburb",
        "district",
        "locality",
    }
)
_PRECISE_MATCH_TYPES: Final[frozenset[str]] = frozenset(
    {
        "full_match",
        "match_by_building",
    }
)
_ZERO: Final[Decimal] = Decimal(0)


def _ensure_geocoder(value: object) -> Geocoder:
    if value is None or not callable(getattr(value, "geocode_candidates", None)):
        raise DomainValidationError(
            "geocoder must provide a callable geocode_candidates(address, *, limit=...) method."
        )
    return cast(Geocoder, value)


def _ensure_candidates(value: object) -> tuple[GeocodeResult, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise GeocodingError(
            "Geocoder returned an invalid candidates container "
            f"(got {type(value).__name__}).",
            error_code=GeographicErrorCode.INVALID_RESPONSE,
        )
    seq = cast(Sequence[object], value)
    parsed: list[GeocodeResult] = []
    for idx, item in enumerate(seq):
        if not isinstance(item, GeocodeResult):
            raise GeocodingError(
                f"Geocoder candidate[{idx}] must be a GeocodeResult instance "
                f"(got {type(item).__name__}).",
                error_code=GeographicErrorCode.INVALID_RESPONSE,
            )
        parsed.append(item)
    return tuple(parsed)


def _inspect_single_candidate_metadata(
    candidate: GeocodeResult,
) -> tuple[GeographicWarning, ...]:
    """Evaluate provider match metadata without treating confidence as a guarantee."""
    warnings: list[GeographicWarning] = []

    if (
        candidate.result_type is not None
        and candidate.result_type.lower() in _COARSE_RESULT_TYPES
    ):
        warnings.append(
            GeographicWarning(
                code="COARSE_RESULT_TYPE",
                message=(
                    f"Provider matched a broad geographic area ({candidate.result_type!r}) "
                    "rather than a specific street address or building."
                ),
            )
        )

    if (
        candidate.match_type is not None
        and candidate.match_type.lower() not in _PRECISE_MATCH_TYPES
    ):
        warnings.append(
            GeographicWarning(
                code="PARTIAL_ADDRESS_MATCH",
                message=(
                    f"Provider reported a partial address match ({candidate.match_type!r}); "
                    "human verification of the pin location is required."
                ),
            )
        )

    if candidate.match_type is None and candidate.result_type is None:
        warnings.append(
            GeographicWarning(
                code="MISSING_PRECISION_METADATA",
                message=(
                    "Provider did not return match_type or result_type metadata; "
                    "human verification of the pin location is required."
                ),
            )
        )

    if (
        candidate.confidence_street_level == _ZERO
        or candidate.confidence_building_level == _ZERO
    ):
        warnings.append(
            GeographicWarning(
                code="UNCONFIRMED_ADDRESS_GRANULARITY",
                message=(
                    "Provider reported zero street or building-level match confidence; "
                    "verify or adjust the pin manually."
                ),
            )
        )

    return tuple(warnings)


def _ensure_request(value: object) -> GeocodeAddressInput:
    if not isinstance(value, GeocodeAddressInput):
        raise DomainValidationError("request must be a GeocodeAddressInput instance.")
    return value


class GeocodeAddressUseCase:
    """Resolve postal addresses into candidate coordinates for human confirmation.

    A single candidate with precise provider metadata is classified as ``MATCHED``,
    while multiple candidates or coarse/partial matches are classified as
    ``AMBIGUOUS``. In every case ``requires_human_confirmation`` remains ``True``:
    provider confidence scores are never treated as a guarantee of accuracy.
    """

    def __init__(self, geocoder: Geocoder) -> None:
        self._geocoder = _ensure_geocoder(geocoder)

    def execute(self, request: GeocodeAddressInput) -> GeocodeAddressOutput:
        """Sanitize an address query, fetch candidates, and classify ambiguity."""
        validated_request = _ensure_request(request)

        if validated_request.structured_address is not None:
            sanitized_query = validated_request.structured_address.to_query()
        else:
            sanitized_query = sanitize_geocoding_address(validated_request.query)

        candidates = _ensure_candidates(
            self._geocoder.geocode_candidates(
                sanitized_query,
                limit=validated_request.limit,
            )
        )

        if len(candidates) == 0:
            return GeocodeAddressOutput(
                status=GeocodeLookupStatus.NOT_FOUND,
                query=sanitized_query,
                candidates=(),
                warnings=(),
                requires_human_confirmation=True,
            )

        if len(candidates) == 1:
            single_candidate = candidates[0]
            metadata_warnings = _inspect_single_candidate_metadata(single_candidate)
            if metadata_warnings:
                return GeocodeAddressOutput(
                    status=GeocodeLookupStatus.AMBIGUOUS,
                    query=sanitized_query,
                    candidates=candidates,
                    warnings=metadata_warnings,
                    requires_human_confirmation=True,
                )

            return GeocodeAddressOutput(
                status=GeocodeLookupStatus.MATCHED,
                query=sanitized_query,
                candidates=candidates,
                warnings=(),
                requires_human_confirmation=True,
            )

        return GeocodeAddressOutput(
            status=GeocodeLookupStatus.AMBIGUOUS,
            query=sanitized_query,
            candidates=candidates,
            warnings=(
                GeographicWarning(
                    code="MULTIPLE_CANDIDATES",
                    message=(
                        f"Provider returned {len(candidates)} candidate matches; "
                        "human selection and confirmation are required."
                    ),
                ),
            ),
            requires_human_confirmation=True,
        )
