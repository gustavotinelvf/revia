from __future__ import annotations

import re

from app.domain.exceptions import DomainValidationError

_EMAIL_PATTERN = re.compile(r"\S+@\S+\.\S+")
_WHITESPACE_PATTERN = re.compile(r"\s+")


def _ensure_required_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return _WHITESPACE_PATTERN.sub(" ", value.strip())


def _ensure_optional_address_part(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise DomainValidationError(f"{field_name} must be a string or None.")
    cleaned = _WHITESPACE_PATTERN.sub(" ", value.strip())
    return cleaned if cleaned else None


def sanitize_geocoding_address(address: object) -> str:
    """Validate and normalize a free-text postal address without PII."""
    if not isinstance(address, str) or not address.strip():
        raise DomainValidationError("address must be a non-empty string.")
    normalized = _WHITESPACE_PATTERN.sub(" ", address.strip())
    if _EMAIL_PATTERN.search(normalized):
        raise DomainValidationError(
            "address must contain only geographic fields, without email addresses."
        )
    return normalized


def build_geocoding_address(
    *,
    street: str,
    number: str | None = None,
    neighborhood: str | None = None,
    city: str | None = None,
    state: str | None = None,
    postal_code: str | None = None,
    country: str | None = None,
) -> str:
    """Build a sanitized postal address string containing only geographic fields.

    Intentionally excludes personal or delivery metadata such as recipient name,
    phone number, tax ID, or delivery instructions.
    """
    street_part = _ensure_required_str(street, "street")
    clean_number = _ensure_optional_address_part(number, "number")
    if clean_number is not None:
        street_part = f"{street_part}, {clean_number}"

    parts: list[str] = [street_part]
    for field_name, raw_value in (
        ("neighborhood", neighborhood),
        ("city", city),
        ("state", state),
        ("postal_code", postal_code),
        ("country", country),
    ):
        cleaned = _ensure_optional_address_part(raw_value, field_name)
        if cleaned is not None:
            parts.append(cleaned)

    return sanitize_geocoding_address(", ".join(parts))
