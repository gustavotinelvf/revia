from __future__ import annotations

from collections.abc import Iterable
from decimal import (
    Decimal,
    DecimalException,
    Inexact,
    InvalidOperation,
    Overflow,
    Rounded,
    Underflow,
    localcontext,
)

from app.domain.exceptions import DomainValidationError

MAX_EXACT_PRECISION = 1000


def _ensure_finite_decimal(value: object, field_name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    return value


def _exact_precision_for_add(left: Decimal, right: Decimal) -> int:
    left_tuple = left.as_tuple()
    right_tuple = right.as_tuple()
    left_exp = left_tuple.exponent
    right_exp = right_tuple.exponent
    if not isinstance(left_exp, int) or not isinstance(right_exp, int):
        raise DomainValidationError("Exact Decimal addition requires finite operands.")

    left_digits = len(left_tuple.digits)
    right_digits = len(right_tuple.digits)
    high = max(left_exp + left_digits, right_exp + right_digits)
    low = min(left_exp, right_exp)
    return max(28, high - low + 2)


def _exact_precision_for_mul(left: Decimal, right: Decimal) -> int:
    left_tuple = left.as_tuple()
    right_tuple = right.as_tuple()
    if not isinstance(left_tuple.exponent, int) or not isinstance(
        right_tuple.exponent, int
    ):
        raise DomainValidationError(
            "Exact Decimal multiplication requires finite operands."
        )
    return max(28, len(left_tuple.digits) + len(right_tuple.digits) + 2)


def _run_exact(required_precision: int, operation: str) -> int:
    if required_precision > MAX_EXACT_PRECISION:
        raise DomainValidationError(
            f"Exact Decimal {operation} requires precision {required_precision}, "
            f"exceeding maximum supported exact precision ({MAX_EXACT_PRECISION})."
        )
    return required_precision


def exact_add(left: Decimal, right: Decimal) -> Decimal:
    """Add two finite Decimals exactly, failing instead of silently rounding."""
    validated_left = _ensure_finite_decimal(left, "Decimal operand")
    validated_right = _ensure_finite_decimal(right, "Decimal operand")

    if validated_left == Decimal(0):
        return validated_right
    if validated_right == Decimal(0):
        return validated_left

    precision = _run_exact(
        _exact_precision_for_add(validated_left, validated_right),
        "addition",
    )
    try:
        with localcontext() as ctx:
            ctx.prec = precision
            ctx.traps[Inexact] = True
            ctx.traps[Rounded] = True
            ctx.traps[Overflow] = True
            ctx.traps[Underflow] = True
            ctx.traps[InvalidOperation] = True
            return validated_left + validated_right
    except DecimalException as exc:
        raise DomainValidationError(
            f"Exact Decimal addition could not be represented without rounding: {exc}."
        ) from exc


def exact_mul(left: Decimal, right: Decimal) -> Decimal:
    """Multiply two finite Decimals exactly, failing instead of silently rounding."""
    validated_left = _ensure_finite_decimal(left, "Decimal operand")
    validated_right = _ensure_finite_decimal(right, "Decimal operand")

    if validated_left == Decimal(0) or validated_right == Decimal(0):
        return Decimal(0)

    precision = _run_exact(
        _exact_precision_for_mul(validated_left, validated_right),
        "multiplication",
    )
    try:
        with localcontext() as ctx:
            ctx.prec = precision
            ctx.traps[Inexact] = True
            ctx.traps[Rounded] = True
            ctx.traps[Overflow] = True
            ctx.traps[Underflow] = True
            ctx.traps[InvalidOperation] = True
            return validated_left * validated_right
    except DecimalException as exc:
        raise DomainValidationError(
            "Exact Decimal multiplication could not be represented without rounding: "
            f"{exc}."
        ) from exc


def exact_sum(values: Iterable[Decimal]) -> Decimal:
    """Sum finite Decimals exactly without context-dependent rounding."""
    total = Decimal(0)
    for value in values:
        total = exact_add(total, value)
    return total