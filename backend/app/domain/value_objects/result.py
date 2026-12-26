from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import cast

from app.domain.exact_decimal import exact_sum
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money


def _empty_context() -> Mapping[str, str]:
    return MappingProxyType({})


def _ensure_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _ensure_str(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise DomainValidationError(f"{field_name} must be a string.")
    return value


def _ensure_optional_non_empty_str(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(
            f"{field_name}, when provided, must be a non-empty string."
        )
    return value.strip()


def _ensure_sequence_not_str(value: object, field_name: str) -> Sequence[object]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise DomainValidationError(
            f"{field_name} must be a sequence (str and bytes are not allowed)."
        )
    return cast(Sequence[object], value)


def _ensure_mapping(value: object, field_name: str) -> Mapping[object, object]:
    if not isinstance(value, Mapping):
        raise DomainValidationError(f"{field_name} must be a mapping.")
    return cast(Mapping[object, object], value)


def _ensure_finite_decimal(value: object, field_name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    return value


def _ensure_non_negative_decimal(value: object, field_name: str) -> Decimal:
    validated = _ensure_finite_decimal(value, field_name)
    if validated < Decimal(0):
        raise DomainValidationError(f"{field_name} must be non-negative (>= 0).")
    return validated


def _ensure_positive_decimal(value: object, field_name: str) -> Decimal:
    validated = _ensure_finite_decimal(value, field_name)
    if validated <= Decimal(0):
        raise DomainValidationError(f"{field_name} must be strictly positive (> 0).")
    return validated


def _ensure_positive_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise DomainValidationError(f"{field_name} must be a positive integer (>= 1).")
    return value


def _ensure_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise DomainValidationError(f"{field_name} must be a boolean.")
    return value


def _ensure_money(value: object, field_name: str) -> Money:
    if not isinstance(value, Money):
        raise DomainValidationError(f"{field_name} must be a Money instance.")
    return value


def _ensure_optimization_status(value: object) -> OptimizationStatus:
    if not isinstance(value, OptimizationStatus):
        raise DomainValidationError(
            "OptimizationResult.status must be a valid OptimizationStatus."
        )
    return value


def _ensure_cost_breakdown(value: object, field_name: str) -> CostBreakdown:
    if not isinstance(value, CostBreakdown):
        raise DomainValidationError(f"{field_name} must be a CostBreakdown instance.")
    return value


def _ensure_validation_report(value: object, field_name: str) -> ValidationReport:
    if not isinstance(value, ValidationReport):
        raise DomainValidationError(
            f"{field_name} must be a ValidationReport instance."
        )
    return value


def _ensure_route_stop(value: object, index: int) -> RouteStop:
    if not isinstance(value, RouteStop):
        raise DomainValidationError(
            f"Route.stops[{index}] must be a RouteStop instance."
        )
    return value


def _ensure_route(value: object, index: int) -> Route:
    if not isinstance(value, Route):
        raise DomainValidationError(
            f"OptimizationResult.routes[{index}] must be a Route instance."
        )
    return value


def _ensure_unserved_delivery(value: object, index: int) -> UnservedDelivery:
    if not isinstance(value, UnservedDelivery):
        raise DomainValidationError(
            f"OptimizationResult.unserved_deliveries[{index}] must be an "
            "UnservedDelivery instance."
        )
    return value


def _ensure_validation_violation(value: object, index: int) -> ValidationViolation:
    if not isinstance(value, ValidationViolation):
        raise DomainValidationError(
            f"ValidationReport.violations[{index}] must be a "
            "ValidationViolation instance."
        )
    return value


class OptimizationStatus(StrEnum):
    """Outcome classification of an optimization execution."""

    OPTIMAL = "OPTIMAL"
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    NO_SOLUTION = "NO_SOLUTION"
    FAILED = "FAILED"

    @property
    def is_feasible_outcome(self) -> bool:
        return self in (OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE)


@dataclass(frozen=True, slots=True)
class CostBreakdown:
    """Exact monetary decomposition of route or plan operational cost."""

    fixed_cost: Money
    variable_cost: Money
    penalty_cost: Money
    total_cost: Money

    def __post_init__(self) -> None:
        fixed = _ensure_money(self.fixed_cost, "CostBreakdown.fixed_cost")
        variable = _ensure_money(self.variable_cost, "CostBreakdown.variable_cost")
        penalty = _ensure_money(self.penalty_cost, "CostBreakdown.penalty_cost")
        total = _ensure_money(self.total_cost, "CostBreakdown.total_cost")

        currencies = {
            fixed.currency,
            variable.currency,
            penalty.currency,
            total.currency,
        }
        if len(currencies) != 1:
            raise DomainValidationError(
                "All Money components in CostBreakdown must share the same currency."
            )

        expected_total = exact_sum((fixed.amount, variable.amount, penalty.amount))
        if total.amount != expected_total:
            raise DomainValidationError(
                "CostBreakdown.total_cost must equal "
                "fixed_cost + variable_cost + penalty_cost "
                f"(expected {expected_total}, got {total.amount})."
            )

    @property
    def currency(self) -> str:
        return self.total_cost.currency

    @classmethod
    def from_components(
        cls,
        *,
        fixed_cost: Money,
        variable_cost: Money,
        penalty_cost: Money | None = None,
    ) -> CostBreakdown:
        """Build a CostBreakdown with exact Decimal sum of its components."""
        fixed = _ensure_money(fixed_cost, "CostBreakdown.fixed_cost")
        variable = _ensure_money(variable_cost, "CostBreakdown.variable_cost")
        resolved_penalty = (
            Money(amount=Decimal(0), currency=fixed.currency)
            if penalty_cost is None
            else _ensure_money(penalty_cost, "CostBreakdown.penalty_cost")
        )
        total = Money(
            amount=exact_sum((fixed.amount, variable.amount, resolved_penalty.amount)),
            currency=fixed.currency,
        )
        return cls(
            fixed_cost=fixed,
            variable_cost=variable,
            penalty_cost=resolved_penalty,
            total_cost=total,
        )


@dataclass(frozen=True, slots=True)
class RouteStop:
    """Ordered delivery visit along a vehicle route."""

    sequence_order: int
    delivery_id: str
    demand: Decimal
    cumulative_load: Decimal
    leg_distance: Decimal

    def __post_init__(self) -> None:
        _ensure_positive_int(self.sequence_order, "RouteStop.sequence_order")
        clean_delivery_id = _ensure_non_empty_str(
            self.delivery_id, "RouteStop.delivery_id"
        )
        _ensure_positive_decimal(self.demand, "RouteStop.demand")
        _ensure_positive_decimal(self.cumulative_load, "RouteStop.cumulative_load")
        _ensure_non_negative_decimal(self.leg_distance, "RouteStop.leg_distance")
        object.__setattr__(self, "delivery_id", clean_delivery_id)


@dataclass(frozen=True, slots=True)
class Route:
    """Candidate or validated vehicle route."""

    vehicle_id: str
    origin_depot_id: str
    destination_depot_id: str | None
    stops: tuple[RouteStop, ...]
    total_distance: Decimal
    total_load: Decimal
    cost_breakdown: CostBreakdown

    def __post_init__(self) -> None:
        clean_vehicle_id = _ensure_non_empty_str(self.vehicle_id, "Route.vehicle_id")
        clean_origin = _ensure_non_empty_str(
            self.origin_depot_id, "Route.origin_depot_id"
        )
        clean_destination = _ensure_optional_non_empty_str(
            self.destination_depot_id, "Route.destination_depot_id"
        )
        validated_stops_seq = _ensure_sequence_not_str(self.stops, "Route.stops")
        stops_tuple = tuple(
            _ensure_route_stop(stop, idx)
            for idx, stop in enumerate(validated_stops_seq)
        )
        _ensure_non_negative_decimal(self.total_distance, "Route.total_distance")
        _ensure_non_negative_decimal(self.total_load, "Route.total_load")
        _ensure_cost_breakdown(self.cost_breakdown, "Route.cost_breakdown")

        object.__setattr__(self, "vehicle_id", clean_vehicle_id)
        object.__setattr__(self, "origin_depot_id", clean_origin)
        object.__setattr__(self, "destination_depot_id", clean_destination)
        object.__setattr__(self, "stops", stops_tuple)

    @property
    def delivery_ids(self) -> tuple[str, ...]:
        return tuple(stop.delivery_id for stop in self.stops)

    @property
    def location_sequence(self) -> tuple[str, ...]:
        if self.destination_depot_id is None:
            return (self.origin_depot_id, *self.delivery_ids)
        return (self.origin_depot_id, *self.delivery_ids, self.destination_depot_id)


@dataclass(frozen=True, slots=True)
class UnservedDelivery:
    """Explicit record of a delivery omitted from planned routes."""

    delivery_id: str
    demand: Decimal
    penalty: Money | None = None
    reason_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        clean_delivery_id = _ensure_non_empty_str(
            self.delivery_id, "UnservedDelivery.delivery_id"
        )
        _ensure_positive_decimal(self.demand, "UnservedDelivery.demand")
        if self.penalty is not None:
            _ensure_money(self.penalty, "UnservedDelivery.penalty")
        validated_codes_seq = _ensure_sequence_not_str(
            self.reason_codes, "UnservedDelivery.reason_codes"
        )
        normalized_codes = tuple(
            _ensure_non_empty_str(code, f"UnservedDelivery.reason_codes[{idx}]")
            for idx, code in enumerate(validated_codes_seq)
        )

        object.__setattr__(self, "delivery_id", clean_delivery_id)
        object.__setattr__(self, "reason_codes", normalized_codes)


@dataclass(frozen=True, slots=True)
class ValidationViolation:
    """Structured violation produced by independent solution validation."""

    code: str
    message: str
    context: Mapping[str, str] = field(default_factory=_empty_context)

    def __post_init__(self) -> None:
        clean_code = _ensure_non_empty_str(self.code, "ValidationViolation.code")
        clean_message = _ensure_non_empty_str(
            self.message, "ValidationViolation.message"
        )
        validated_context = _ensure_mapping(self.context, "ValidationViolation.context")

        normalized_context: dict[str, str] = {}
        for key, value in validated_context.items():
            clean_key = _ensure_non_empty_str(key, "ValidationViolation.context key")
            normalized_context[clean_key] = _ensure_str(
                value, f"ValidationViolation.context[{clean_key!r}]"
            )

        object.__setattr__(self, "code", clean_code)
        object.__setattr__(self, "message", clean_message)
        object.__setattr__(self, "context", MappingProxyType(normalized_context))


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """Immutable output of independent Gate 3 solution validation."""

    is_valid: bool
    violations: tuple[ValidationViolation, ...] = ()

    def __post_init__(self) -> None:
        validated_flag = _ensure_bool(self.is_valid, "ValidationReport.is_valid")
        validated_violations_seq = _ensure_sequence_not_str(
            self.violations, "ValidationReport.violations"
        )
        violations_tuple = tuple(
            _ensure_validation_violation(violation, idx)
            for idx, violation in enumerate(validated_violations_seq)
        )

        if validated_flag and violations_tuple:
            raise DomainValidationError(
                "ValidationReport cannot be valid while containing violations."
            )
        if not validated_flag and not violations_tuple:
            raise DomainValidationError(
                "Invalid ValidationReport must contain at least one violation."
            )

        object.__setattr__(self, "violations", violations_tuple)

    @property
    def violation_codes(self) -> frozenset[str]:
        return frozenset(violation.code for violation in self.violations)

    @classmethod
    def valid(cls) -> ValidationReport:
        return cls(is_valid=True, violations=())

    @classmethod
    def invalid(cls, violations: Sequence[ValidationViolation]) -> ValidationReport:
        validated_seq = _ensure_sequence_not_str(
            violations, "ValidationReport.violations"
        )
        violations_tuple = tuple(
            _ensure_validation_violation(violation, idx)
            for idx, violation in enumerate(validated_seq)
        )
        return cls(is_valid=False, violations=violations_tuple)


@dataclass(frozen=True, slots=True)
class OptimizationResult:
    """Immutable candidate or validated outcome of an HVRP optimization run."""

    status: OptimizationStatus
    routes: tuple[Route, ...] = ()
    unserved_deliveries: tuple[UnservedDelivery, ...] = ()
    cost_breakdown: CostBreakdown | None = None
    total_distance: Decimal = Decimal(0)
    total_load: Decimal = Decimal(0)
    validation_report: ValidationReport | None = None

    def __post_init__(self) -> None:
        validated_status = _ensure_optimization_status(self.status)
        validated_routes_seq = _ensure_sequence_not_str(
            self.routes, "OptimizationResult.routes"
        )
        routes_tuple = tuple(
            _ensure_route(route, idx) for idx, route in enumerate(validated_routes_seq)
        )
        validated_unserved_seq = _ensure_sequence_not_str(
            self.unserved_deliveries, "OptimizationResult.unserved_deliveries"
        )
        unserved_tuple = tuple(
            _ensure_unserved_delivery(item, idx)
            for idx, item in enumerate(validated_unserved_seq)
        )
        if self.cost_breakdown is not None:
            _ensure_cost_breakdown(
                self.cost_breakdown, "OptimizationResult.cost_breakdown"
            )
        validated_distance = _ensure_non_negative_decimal(
            self.total_distance, "OptimizationResult.total_distance"
        )
        validated_load = _ensure_non_negative_decimal(
            self.total_load, "OptimizationResult.total_load"
        )
        if self.validation_report is not None:
            _ensure_validation_report(
                self.validation_report, "OptimizationResult.validation_report"
            )

        if not validated_status.is_feasible_outcome and (
            routes_tuple
            or self.cost_breakdown is not None
            or validated_distance != Decimal(0)
            or validated_load != Decimal(0)
        ):
            raise DomainValidationError(
                f"Non-feasible OptimizationResult ({validated_status.value}) "
                "must not contain routes, costs, distance, or load."
            )

        object.__setattr__(self, "routes", routes_tuple)
        object.__setattr__(self, "unserved_deliveries", unserved_tuple)

    @property
    def used_vehicle_ids(self) -> tuple[str, ...]:
        return tuple(route.vehicle_id for route in self.routes)

    @property
    def served_delivery_ids(self) -> tuple[str, ...]:
        return tuple(stop.delivery_id for route in self.routes for stop in route.stops)

    @property
    def unserved_delivery_ids(self) -> tuple[str, ...]:
        return tuple(item.delivery_id for item in self.unserved_deliveries)

    def with_validation_report(self, report: ValidationReport) -> OptimizationResult:
        """Return a new OptimizationResult with the attached ValidationReport."""
        validated_report = _ensure_validation_report(
            report, "OptimizationResult.validation_report"
        )
        return OptimizationResult(
            status=self.status,
            routes=self.routes,
            unserved_deliveries=self.unserved_deliveries,
            cost_breakdown=self.cost_breakdown,
            total_distance=self.total_distance,
            total_load=self.total_load,
            validation_report=validated_report,
        )