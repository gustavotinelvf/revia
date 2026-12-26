from __future__ import annotations

from decimal import Decimal, localcontext

import pytest

from app.domain.exact_decimal import exact_add, exact_mul
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money
from app.domain.value_objects.result import (
    CostBreakdown,
    OptimizationResult,
    OptimizationStatus,
    Route,
    RouteStop,
    UnservedDelivery,
    ValidationReport,
    ValidationViolation,
)


def _brl(value: str) -> Money:
    return Money(amount=Decimal(value), currency="BRL")


def test_optimization_status_feasibility_classification() -> None:
    assert OptimizationStatus.OPTIMAL.is_feasible_outcome is True
    assert OptimizationStatus.FEASIBLE.is_feasible_outcome is True
    assert OptimizationStatus.INFEASIBLE.is_feasible_outcome is False
    assert OptimizationStatus.NO_SOLUTION.is_feasible_outcome is False
    assert OptimizationStatus.FAILED.is_feasible_outcome is False


def test_cost_breakdown_valid_and_from_components() -> None:
    breakdown = CostBreakdown.from_components(
        fixed_cost=_brl("160.00"),
        variable_cost=_brl("61.50"),
    )

    assert breakdown.fixed_cost == _brl("160.00")
    assert breakdown.variable_cost == _brl("61.50")
    assert breakdown.penalty_cost == Money(amount=Decimal(0), currency="BRL")
    assert breakdown.total_cost == _brl("221.50")
    assert breakdown.currency == "BRL"


def test_cost_breakdown_preserves_exact_arithmetic_beyond_default_decimal_precision() -> (
    None
):
    large_fixed = _brl("1" + "0" * 30)
    small_variable = _brl("0.01")
    expected_total = _brl("1" + "0" * 30 + ".01")

    # Even under a tiny ambient Decimal context (prec=6), exact sum is preserved
    with localcontext() as ctx:
        ctx.prec = 6
        breakdown = CostBreakdown.from_components(
            fixed_cost=large_fixed,
            variable_cost=small_variable,
        )

    assert breakdown.total_cost == expected_total

    # A silently rounded total equal to fixed_cost must be rejected
    with pytest.raises(DomainValidationError, match="total_cost"):
        CostBreakdown(
            fixed_cost=large_fixed,
            variable_cost=small_variable,
            penalty_cost=_brl("0.00"),
            total_cost=large_fixed,
        )


def test_exact_decimal_fails_explicitly_when_precision_limit_exceeded() -> None:
    with pytest.raises(
        DomainValidationError, match="maximum supported exact precision"
    ):
        exact_add(Decimal("1E+1200"), Decimal(1))

    with pytest.raises(
        DomainValidationError, match="maximum supported exact precision"
    ):
        exact_mul(Decimal("9" * 600), Decimal("9" * 600))

    with pytest.raises(
        DomainValidationError, match="maximum supported exact precision"
    ):
        CostBreakdown.from_components(
            fixed_cost=Money(amount=Decimal("1E+1200"), currency="BRL"),
            variable_cost=Money(amount=Decimal(1), currency="BRL"),
        )


def test_cost_breakdown_rejects_inconsistent_total() -> None:
    with pytest.raises(DomainValidationError, match="total_cost"):
        CostBreakdown(
            fixed_cost=_brl("100.00"),
            variable_cost=_brl("42.00"),
            penalty_cost=_brl("0.00"),
            total_cost=_brl("140.00"),
        )


def test_cost_breakdown_rejects_mismatched_currencies() -> None:
    with pytest.raises(DomainValidationError, match="same currency"):
        CostBreakdown(
            fixed_cost=_brl("100.00"),
            variable_cost=Money(amount=Decimal("42.00"), currency="USD"),
            penalty_cost=_brl("0.00"),
            total_cost=_brl("142.00"),
        )


def test_cost_breakdown_is_immutable() -> None:
    breakdown = CostBreakdown.from_components(
        fixed_cost=_brl("100.00"),
        variable_cost=_brl("42.00"),
    )

    with pytest.raises(AttributeError):
        breakdown.total_cost = _brl("200.00")  # pyright: ignore[reportAttributeAccessIssue]


def test_route_stop_valid_and_rejects_invalid_fields() -> None:
    stop = RouteStop(
        sequence_order=1,
        delivery_id=" C1 ",
        demand=Decimal(120),
        cumulative_load=Decimal(120),
        leg_distance=Decimal(4),
    )

    assert stop.delivery_id == "C1"
    assert stop.sequence_order == 1

    with pytest.raises(DomainValidationError):
        RouteStop(
            sequence_order=0,
            delivery_id="C1",
            demand=Decimal(120),
            cumulative_load=Decimal(120),
            leg_distance=Decimal(4),
        )

    with pytest.raises(DomainValidationError):
        RouteStop(
            sequence_order=True,
            delivery_id="C1",
            demand=Decimal(120),
            cumulative_load=Decimal(120),
            leg_distance=Decimal(4),
        )

    with pytest.raises(DomainValidationError):
        RouteStop(
            sequence_order=1,
            delivery_id="C1",
            demand=Decimal(0),
            cumulative_load=Decimal(120),
            leg_distance=Decimal(4),
        )

    with pytest.raises(DomainValidationError):
        RouteStop(
            sequence_order=1,
            delivery_id="C1",
            demand=Decimal(120),
            cumulative_load=Decimal(120),
            leg_distance=Decimal(-1),
        )


def test_route_closed_and_open_location_sequence() -> None:
    stop = RouteStop(
        sequence_order=1,
        delivery_id="C1",
        demand=Decimal(120),
        cumulative_load=Decimal(120),
        leg_distance=Decimal(4),
    )
    cost = CostBreakdown.from_components(
        fixed_cost=_brl("60.00"),
        variable_cost=_brl("12.00"),
    )

    closed = Route(
        vehicle_id="V2",
        origin_depot_id="D",
        destination_depot_id="D",
        stops=(stop,),
        total_distance=Decimal(8),
        total_load=Decimal(120),
        cost_breakdown=cost,
    )
    open_route = Route(
        vehicle_id="V2",
        origin_depot_id="D",
        destination_depot_id=None,
        stops=(stop,),
        total_distance=Decimal(4),
        total_load=Decimal(120),
        cost_breakdown=cost,
    )

    assert closed.delivery_ids == ("C1",)
    assert closed.location_sequence == ("D", "C1", "D")
    assert open_route.location_sequence == ("D", "C1")


def test_unserved_delivery_valid_and_immutable() -> None:
    item = UnservedDelivery(
        delivery_id=" C2 ",
        demand=Decimal(180),
        penalty=_brl("50.00"),
        reason_codes=(" ECONOMIC_OMISSION ",),
    )

    assert item.delivery_id == "C2"
    assert item.penalty == _brl("50.00")
    assert item.reason_codes == ("ECONOMIC_OMISSION",)

    with pytest.raises(AttributeError):
        item.delivery_id = "C3"  # pyright: ignore[reportAttributeAccessIssue]


def test_validation_report_enforces_coherence_and_immutability() -> None:
    violation = ValidationViolation(
        code="VEHICLE_CAPACITY_EXCEEDED",
        message="Load exceeds capacity.",
        context={"vehicle_id": "V2"},
    )

    valid_report = ValidationReport.valid()
    invalid_report = ValidationReport.invalid([violation])

    assert valid_report.is_valid is True
    assert valid_report.violations == ()
    assert invalid_report.is_valid is False
    assert invalid_report.violation_codes == frozenset({"VEHICLE_CAPACITY_EXCEEDED"})

    with pytest.raises(TypeError):
        violation.context["vehicle_id"] = "V1"  # pyright: ignore[reportIndexIssue]

    with pytest.raises(DomainValidationError):
        ValidationReport(is_valid=True, violations=(violation,))

    with pytest.raises(DomainValidationError):
        ValidationReport(is_valid=False, violations=())


def test_optimization_result_rejects_routes_or_costs_on_non_feasible_status() -> None:
    cost = CostBreakdown.from_components(
        fixed_cost=_brl("60.00"),
        variable_cost=_brl("12.00"),
    )

    infeasible = OptimizationResult(status=OptimizationStatus.INFEASIBLE)
    assert infeasible.routes == ()
    assert infeasible.cost_breakdown is None

    with pytest.raises(DomainValidationError, match="Non-feasible"):
        OptimizationResult(
            status=OptimizationStatus.INFEASIBLE,
            cost_breakdown=cost,
        )

    with pytest.raises(DomainValidationError, match="Non-feasible"):
        OptimizationResult(
            status=OptimizationStatus.NO_SOLUTION,
            total_distance=Decimal(10),
        )


def test_optimization_result_with_validation_report_returns_new_instance() -> None:
    result = OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        cost_breakdown=CostBreakdown.from_components(
            fixed_cost=_brl("0.00"),
            variable_cost=_brl("0.00"),
            penalty_cost=_brl("50.00"),
        ),
    )
    report = ValidationReport.valid()
    updated = result.with_validation_report(report)

    assert result.validation_report is None
    assert updated.validation_report == report
    assert updated is not result


def test_result_value_objects_reject_invalid_collection_types_with_domain_error() -> (
    None
):
    cost = CostBreakdown.from_components(
        fixed_cost=_brl("60.00"),
        variable_cost=_brl("12.00"),
    )

    for bad_seq in (None, 123, "C1", {"k": "v"}):
        with pytest.raises(DomainValidationError, match="Route.stops"):
            Route(
                vehicle_id="V2",
                origin_depot_id="D",
                destination_depot_id="D",
                stops=bad_seq,  # pyright: ignore[reportArgumentType]
                total_distance=Decimal(8),
                total_load=Decimal(120),
                cost_breakdown=cost,
            )

        with pytest.raises(DomainValidationError, match="reason_codes"):
            UnservedDelivery(
                delivery_id="C2",
                demand=Decimal(180),
                reason_codes=bad_seq,  # pyright: ignore[reportArgumentType]
            )

        with pytest.raises(DomainValidationError, match="violations"):
            ValidationReport.invalid(bad_seq)  # pyright: ignore[reportArgumentType]

        with pytest.raises(DomainValidationError, match="OptimizationResult.routes"):
            OptimizationResult(
                status=OptimizationStatus.FEASIBLE,
                routes=bad_seq,  # pyright: ignore[reportArgumentType]
            )

        with pytest.raises(
            DomainValidationError, match="OptimizationResult.unserved_deliveries"
        ):
            OptimizationResult(
                status=OptimizationStatus.FEASIBLE,
                unserved_deliveries=bad_seq,  # pyright: ignore[reportArgumentType]
            )

    for bad_mapping in (None, 123, "not-a-mapping", [("k", "v")]):
        with pytest.raises(DomainValidationError, match="mapping"):
            ValidationViolation(
                code="ERR",
                message="Invalid context.",
                context=bad_mapping,  # pyright: ignore[reportArgumentType]
            )