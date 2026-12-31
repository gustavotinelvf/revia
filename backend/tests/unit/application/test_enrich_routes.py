from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

import pytest

from app.application.geographic_models import EnrichmentStatus
from app.application.use_cases import EnrichRouteGeometriesUseCase
from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import (
    OptimizationResult,
    OptimizationStatus,
    ValidationReport,
)
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    RouteGeometry,
    SnapResult,
)
from app.geographic.exceptions import GeographicErrorCode, RoutingError
from app.optimization.contracts import HVRPProblem

_D_COORD = Coordinate(latitude=Decimal("-11.1806"), longitude=Decimal("-40.5117"))
_C1_COORD = Coordinate(latitude=Decimal("-11.1842"), longitude=Decimal("-40.5191"))
_C2_COORD = Coordinate(latitude=Decimal("-11.1755"), longitude=Decimal("-40.5060"))
_COORDS = {"D": _D_COORD, "C1": _C1_COORD, "C2": _C2_COORD}


def _two_route_result() -> OptimizationResult:
    problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=Quantity(Decimal(100), "kg", CapacityDimension.MASS),
                cost_profile=VehicleCostProfile(
                    fixed_cost=Money(Decimal("50.00"), "BRL"),
                    variable_cost_per_distance=Money(Decimal("2.00"), "BRL"),
                    distance_unit="km",
                ),
            ),
            Vehicle(
                vehicle_id="V2",
                capacity=Quantity(Decimal(100), "kg", CapacityDimension.MASS),
                cost_profile=VehicleCostProfile(
                    fixed_cost=Money(Decimal("40.00"), "BRL"),
                    variable_cost_per_distance=Money(Decimal("1.50"), "BRL"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery("C1", Quantity(Decimal(30), "kg", CapacityDimension.MASS)),
            Delivery("C2", Quantity(Decimal(40), "kg", CapacityDimension.MASS)),
        ),
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1", "C2"),
            distances=(
                (Decimal(0), Decimal("2.0"), Decimal("3.0")),
                (Decimal("2.5"), Decimal(0), Decimal("4.0")),
                (Decimal("3.5"), Decimal("4.5"), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    calc = OperationalCostCalculator()
    r1 = calc.build_route(problem, "V1", ("C1",))
    r2 = calc.build_route(problem, "V2", ("C2",))
    plan_cost = calc.calculate_plan_cost(problem, (r1, r2), ())
    return OptimizationResult(
        status=OptimizationStatus.FEASIBLE,
        routes=(r1, r2),
        unserved_deliveries=(),
        cost_breakdown=plan_cost,
        total_distance=r1.total_distance + r2.total_distance,
        total_load=r1.total_load + r2.total_load,
        validation_report=ValidationReport.valid(),
    )


def _geometry_for(
    waypoints: Sequence[Coordinate],
    *,
    distance_km: Decimal = Decimal("9.99"),
) -> RouteGeometry:
    pts = tuple(waypoints)
    return RouteGeometry(
        waypoints=pts,
        snapped_waypoints=pts,
        coordinates=(
            pts[0],
            Coordinate(Decimal("-11.1810"), Decimal("-40.5150")),
            pts[-1],
        ),
        distance=distance_km,
        duration=Decimal(310),
        distance_unit="km",
        duration_unit="s",
        profile="driving",
    )


class _RoutingGeometryStub:
    def __init__(self, responses: list[RouteGeometry | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[Coordinate, ...]] = []

    def snap(self, coordinate: Coordinate) -> SnapResult:
        _ = coordinate
        raise AssertionError("Not expected in EnrichRouteGeometriesUseCase tests.")

    def distance_matrix(
        self,
        origins: Sequence[Coordinate],
        destinations: Sequence[Coordinate] | None = None,
    ) -> DistanceMatrix:
        _ = (origins, destinations)
        raise AssertionError("Not expected in EnrichRouteGeometriesUseCase tests.")

    def route_geometry(self, waypoints: Sequence[Coordinate]) -> RouteGeometry:
        self.calls.append(tuple(waypoints))
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_enrich_routes_complete_preserves_sequence_and_does_not_alter_solver_totals() -> (
    None
):
    opt = _two_route_result()
    original_distance = opt.total_distance
    original_cost = opt.cost_breakdown

    stub = _RoutingGeometryStub(
        [
            _geometry_for((_D_COORD, _C1_COORD, _D_COORD), distance_km=Decimal("4.62")),
            _geometry_for((_D_COORD, _C2_COORD, _D_COORD), distance_km=Decimal("6.71")),
        ]
    )
    use_case = EnrichRouteGeometriesUseCase(routing_provider=stub)

    enrichment = use_case.execute(opt, _COORDS)

    assert enrichment.status is EnrichmentStatus.COMPLETE
    assert enrichment.failures == ()
    assert set(enrichment.route_geometries.keys()) == {"V1", "V2"}
    assert stub.calls == [
        (_D_COORD, _C1_COORD, _D_COORD),
        (_D_COORD, _C2_COORD, _D_COORD),
    ]
    # Official distances and costs remain untouched
    assert opt.total_distance == original_distance
    assert opt.cost_breakdown == original_cost


def test_enrich_routes_partial_failure_preserves_available_geometry_and_never_fabricates() -> (
    None
):
    opt = _two_route_result()
    v1_geom = _geometry_for((_D_COORD, _C1_COORD, _D_COORD))
    stub = _RoutingGeometryStub(
        [
            v1_geom,
            RoutingError("NoRoute for V2", error_code=GeographicErrorCode.NO_ROUTE),
        ]
    )
    use_case = EnrichRouteGeometriesUseCase(routing_provider=stub)

    enrichment = use_case.execute(opt, _COORDS)

    assert enrichment.status is EnrichmentStatus.PARTIAL
    assert dict(enrichment.route_geometries) == {"V1": v1_geom}
    assert "V2" not in enrichment.route_geometries
    assert len(enrichment.failures) == 1
    assert enrichment.failures[0].vehicle_id == "V2"
    assert enrichment.failures[0].error_code is GeographicErrorCode.NO_ROUTE


def test_enrich_routes_total_failure_returns_failed_without_raising() -> None:
    opt = _two_route_result()
    stub = _RoutingGeometryStub(
        [
            RoutingError("timeout V1", error_code=GeographicErrorCode.PROVIDER_TIMEOUT),
            RoutingError("timeout V2", error_code=GeographicErrorCode.PROVIDER_TIMEOUT),
        ]
    )
    use_case = EnrichRouteGeometriesUseCase(routing_provider=stub)

    enrichment = use_case.execute(opt, _COORDS)

    assert enrichment.status is EnrichmentStatus.FAILED
    assert len(enrichment.route_geometries) == 0
    assert [failure.vehicle_id for failure in enrichment.failures] == ["V1", "V2"]
    assert opt.validation_report is not None and opt.validation_report.is_valid is True


@pytest.mark.parametrize(
    "non_enrichable",
    [
        OptimizationResult(status=OptimizationStatus.INFEASIBLE),
        OptimizationResult(status=OptimizationStatus.NO_SOLUTION),
        OptimizationResult(
            status=OptimizationStatus.OPTIMAL,
            routes=(),
            unserved_deliveries=(),
        ),
    ],
)
def test_enrich_routes_skips_when_no_feasible_routes(
    non_enrichable: OptimizationResult,
) -> None:
    stub = _RoutingGeometryStub([])
    use_case = EnrichRouteGeometriesUseCase(routing_provider=stub)

    enrichment = use_case.execute(non_enrichable, _COORDS)

    assert enrichment.status is EnrichmentStatus.SKIPPED
    assert len(enrichment.route_geometries) == 0
    assert enrichment.failures == ()
    assert stub.calls == []


def test_enrich_routes_rejects_missing_coordinates_and_invalid_inputs() -> None:
    with pytest.raises(DomainValidationError, match="routing_provider"):
        EnrichRouteGeometriesUseCase(routing_provider=object())  # pyright: ignore[reportArgumentType]

    opt = _two_route_result()
    stub = _RoutingGeometryStub([])
    use_case = EnrichRouteGeometriesUseCase(routing_provider=stub)

    with pytest.raises(DomainValidationError, match="Missing coordinates"):
        use_case.execute(opt, {"D": _D_COORD, "C1": _C1_COORD})

    with pytest.raises(DomainValidationError, match="OptimizationResult"):
        use_case.execute("not-a-result", _COORDS)  # pyright: ignore[reportArgumentType]

    assert stub.calls == []
