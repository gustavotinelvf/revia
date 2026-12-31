from __future__ import annotations

import ast
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from app.application.geographic_models import (
    ConfirmedLocation,
    EnrichmentStatus,
    GeographicOptimizationInput,
    UnreachableLocationPair,
    UnreachableLocationsError,
)
from app.application.use_cases import (
    BuildTravelMatrixUseCase,
    EnrichRouteGeometriesUseCase,
    RunGeographicOptimizationUseCase,
    RunOptimizationUseCase,
)
from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.services.solution_validator import SolutionValidator
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import (
    OptimizationResult,
    OptimizationStatus,
)
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    RouteGeometry,
    SnapResult,
)
from app.geographic.exceptions import GeographicErrorCode, RoutingError
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem

_BACKEND_ROOT = Path(__file__).resolve().parents[3]

# Distinct original vs snapped coordinates so tests prove routing uses snapped ONLY
_D_ORIG = Coordinate(Decimal("-11.1800"), Decimal("-40.5110"))
_D_SNAP = Coordinate(Decimal("-11.1806"), Decimal("-40.5117"))
_C1_ORIG = Coordinate(Decimal("-11.1840"), Decimal("-40.5180"))
_C1_SNAP = Coordinate(Decimal("-11.1842"), Decimal("-40.5191"))
_C2_ORIG = Coordinate(Decimal("-11.1750"), Decimal("-40.5050"))
_C2_SNAP = Coordinate(Decimal("-11.1755"), Decimal("-40.5060"))


def _brl(value: str) -> Money:
    return Money(amount=Decimal(value), currency="BRL")


def _kg(value: str) -> Quantity:
    return Quantity(Decimal(value), "kg", CapacityDimension.MASS)


def _sample_input(
    *,
    include_route_geometries: bool = True,
    reverse_delivery_locations: bool = False,
) -> GeographicOptimizationInput:
    delivery_locations = (
        ConfirmedLocation(
            location_id="C1",
            original_coordinate=_C1_ORIG,
            snapped_coordinate=_C1_SNAP,
            snap_distance_meters=Decimal("18.5"),
            road_name="Rua C1",
        ),
        ConfirmedLocation(
            location_id="C2",
            original_coordinate=_C2_ORIG,
            snapped_coordinate=_C2_SNAP,
            snap_distance_meters=Decimal("24.0"),
            road_name="Rua C2",
        ),
    )
    if reverse_delivery_locations:
        delivery_locations = (delivery_locations[1], delivery_locations[0])

    return GeographicOptimizationInput(
        depot=Depot(depot_id="D", name="CD Jacobina"),
        depot_location=ConfirmedLocation(
            location_id="D",
            original_coordinate=_D_ORIG,
            snapped_coordinate=_D_SNAP,
            snap_distance_meters=Decimal("12.0"),
            road_name="Av. Principal",
        ),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("50.00"),
                    variable_cost_per_distance=_brl("2.00"),
                    distance_unit="km",
                ),
            ),
            Vehicle(
                vehicle_id="V2",
                capacity=_kg("100"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("40.00"),
                    variable_cost_per_distance=_brl("1.50"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(
            Delivery(delivery_id="C1", demand=_kg("40")),
            Delivery(delivery_id="C2", demand=_kg("50")),
        ),
        delivery_locations=delivery_locations,
        mandatory_delivery_ids=frozenset({"C1", "C2"}),
        solver_config=SolverConfig(time_limit_seconds=5.0),
        include_route_geometries=include_route_geometries,
    )


class _FakeRoutingProvider:
    def __init__(
        self,
        *,
        distances: tuple[tuple[Decimal | None, ...], ...],
        route_results: list[RouteGeometry | Exception] | None = None,
    ) -> None:
        self._distances = distances
        self._route_results = list(route_results) if route_results is not None else None
        self.matrix_calls: list[tuple[Coordinate, ...]] = []
        self.route_calls: list[tuple[Coordinate, ...]] = []

    def snap(self, coordinate: Coordinate) -> SnapResult:
        _ = coordinate
        raise AssertionError(
            "snap() should not be called by RunGeographicOptimizationUseCase."
        )

    def distance_matrix(
        self,
        origins: Sequence[Coordinate],
        destinations: Sequence[Coordinate] | None = None,
    ) -> DistanceMatrix:
        assert destinations is None
        coords = tuple(origins)
        self.matrix_calls.append(coords)
        return DistanceMatrix(
            origins=coords,
            destinations=coords,
            distances=self._distances,
            distance_unit="km",
        )

    def route_geometry(self, waypoints: Sequence[Coordinate]) -> RouteGeometry:
        pts = tuple(waypoints)
        self.route_calls.append(pts)
        if self._route_results is not None:
            outcome = self._route_results.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        return RouteGeometry(
            waypoints=pts,
            snapped_waypoints=pts,
            coordinates=(
                pts[0],
                Coordinate(Decimal("-11.1815"), Decimal("-40.5140")),
                pts[-1],
            ),
            distance=Decimal("8.88"),
            duration=Decimal(420),
            distance_unit="km",
            duration_unit="s",
            profile="driving",
        )


class _DeterministicTwoVehicleSolver:
    def __init__(self) -> None:
        self.calls: list[tuple[HVRPProblem, SolverConfig]] = []

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        self.calls.append((problem, config))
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
            validation_report=None,
        )


class _SpyRunOptimizationUseCase(RunOptimizationUseCase):
    def __init__(self, solver: _DeterministicTwoVehicleSolver) -> None:
        super().__init__(solver=solver, validator=SolutionValidator())
        self.executed_problems: list[HVRPProblem] = []

    def execute(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        self.executed_problems.append(problem)
        return super().execute(problem, config)


def test_run_geographic_optimization_orchestrates_snapped_matrix_solver_and_enrichment() -> (
    None
):
    provider = _FakeRoutingProvider(
        distances=(
            (Decimal(0), Decimal("2.0"), Decimal("3.0")),
            (Decimal("2.5"), Decimal(0), Decimal("4.0")),
            (Decimal("3.5"), Decimal("4.5"), Decimal(0)),
        )
    )
    solver = _DeterministicTwoVehicleSolver()
    run_opt = _SpyRunOptimizationUseCase(solver=solver)
    orchestrator = RunGeographicOptimizationUseCase(
        build_travel_matrix=BuildTravelMatrixUseCase(provider),
        run_optimization=run_opt,
        enrich_routes=EnrichRouteGeometriesUseCase(provider),
    )

    # Pass delivery_locations out of order to prove backend normalizes order
    request = _sample_input(reverse_delivery_locations=True)
    output = orchestrator.execute(request)

    # Exclusively snapped coordinates sent to matrix and route geometry
    assert provider.matrix_calls == [(_D_SNAP, _C1_SNAP, _C2_SNAP)]
    assert provider.route_calls == [
        (_D_SNAP, _C1_SNAP, _D_SNAP),
        (_D_SNAP, _C2_SNAP, _D_SNAP),
    ]
    assert len(run_opt.executed_problems) == 1
    assert output.problem.travel_matrix.location_ids == ("D", "C1", "C2")
    assert output.problem.travel_matrix.distance_between("D", "C1") == Decimal("2.0")
    assert output.problem.travel_matrix.distance_between("C1", "D") == Decimal("2.5")

    assert output.optimization_result.status is OptimizationStatus.FEASIBLE
    assert output.optimization_result.validation_report is not None
    assert output.optimization_result.validation_report.is_valid is True
    assert output.optimization_result.total_distance == Decimal("11.0")
    assert output.enrichment.status is EnrichmentStatus.COMPLETE
    assert set(output.enrichment.route_geometries.keys()) == {"V1", "V2"}
    assert output.locations_by_id["D"].original_coordinate == _D_ORIG
    assert output.locations_by_id["D"].snapped_coordinate == _D_SNAP


def test_run_geographic_optimization_blocks_before_solver_on_unreachable_pairs() -> (
    None
):
    provider = _FakeRoutingProvider(
        distances=(
            (Decimal(0), Decimal("2.0"), Decimal("3.0")),
            (None, Decimal(0), Decimal("4.0")),
            (Decimal("3.5"), Decimal("4.5"), Decimal(0)),
        )
    )
    solver = _DeterministicTwoVehicleSolver()
    run_opt = _SpyRunOptimizationUseCase(solver=solver)
    orchestrator = RunGeographicOptimizationUseCase(
        build_travel_matrix=BuildTravelMatrixUseCase(provider),
        run_optimization=run_opt,
        enrich_routes=EnrichRouteGeometriesUseCase(provider),
    )

    with pytest.raises(UnreachableLocationsError, match="C1 -> D") as exc_info:
        orchestrator.execute(_sample_input())

    assert exc_info.value.unreachable_pairs == (
        UnreachableLocationPair(
            origin_id="C1",
            destination_id="D",
            origin_index=1,
            destination_index=0,
        ),
    )
    assert run_opt.executed_problems == []
    assert solver.calls == []
    assert provider.route_calls == []


def test_run_geographic_optimization_preserves_valid_solution_when_geometry_fails() -> (
    None
):
    provider = _FakeRoutingProvider(
        distances=(
            (Decimal(0), Decimal("2.0"), Decimal("3.0")),
            (Decimal("2.5"), Decimal(0), Decimal("4.0")),
            (Decimal("3.5"), Decimal("4.5"), Decimal(0)),
        ),
        route_results=[
            RoutingError(
                "OSRM timeout", error_code=GeographicErrorCode.PROVIDER_TIMEOUT
            ),
            RoutingError("NoRoute", error_code=GeographicErrorCode.NO_ROUTE),
        ],
    )
    solver = _DeterministicTwoVehicleSolver()
    run_opt = _SpyRunOptimizationUseCase(solver=solver)
    orchestrator = RunGeographicOptimizationUseCase(
        build_travel_matrix=BuildTravelMatrixUseCase(provider),
        run_optimization=run_opt,
        enrich_routes=EnrichRouteGeometriesUseCase(provider),
    )

    output = orchestrator.execute(_sample_input())

    assert output.optimization_result.status is OptimizationStatus.FEASIBLE
    assert output.optimization_result.validation_report is not None
    assert output.optimization_result.validation_report.is_valid is True
    assert output.optimization_result.cost_breakdown is not None
    assert output.optimization_result.total_distance == Decimal("11.0")
    assert output.enrichment.status is EnrichmentStatus.FAILED
    assert len(output.enrichment.route_geometries) == 0
    assert [f.vehicle_id for f in output.enrichment.failures] == ["V1", "V2"]


def test_run_geographic_optimization_skips_geometry_when_disabled() -> None:
    provider = _FakeRoutingProvider(
        distances=(
            (Decimal(0), Decimal("2.0"), Decimal("3.0")),
            (Decimal("2.5"), Decimal(0), Decimal("4.0")),
            (Decimal("3.5"), Decimal("4.5"), Decimal(0)),
        )
    )
    solver = _DeterministicTwoVehicleSolver()
    orchestrator = RunGeographicOptimizationUseCase(
        build_travel_matrix=BuildTravelMatrixUseCase(provider),
        run_optimization=_SpyRunOptimizationUseCase(solver=solver),
        enrich_routes=EnrichRouteGeometriesUseCase(provider),
    )

    output = orchestrator.execute(_sample_input(include_route_geometries=False))

    assert output.enrichment.status is EnrichmentStatus.SKIPPED
    assert provider.route_calls == []


def test_geographic_optimization_input_rejects_inconsistent_locations() -> None:
    base = _sample_input()

    # Wrong depot_location.location_id
    with pytest.raises(DomainValidationError, match="depot_location.location_id"):
        GeographicOptimizationInput(
            depot=base.depot,
            depot_location=ConfirmedLocation("WRONG_DEPOT", _D_ORIG, _D_SNAP),
            vehicles=base.vehicles,
            deliveries=base.deliveries,
            delivery_locations=base.delivery_locations,
            mandatory_delivery_ids=base.mandatory_delivery_ids,
            solver_config=base.solver_config,
        )

    # Missing delivery location (only C1 provided when C2 exists)
    with pytest.raises(DomainValidationError, match="Missing confirmed geographic"):
        GeographicOptimizationInput(
            depot=base.depot,
            depot_location=base.depot_location,
            vehicles=base.vehicles,
            deliveries=base.deliveries,
            delivery_locations=(base.delivery_locations[0],),
            mandatory_delivery_ids=base.mandatory_delivery_ids,
            solver_config=base.solver_config,
        )

    # Extra orphan location (C3 has no delivery)
    with pytest.raises(DomainValidationError, match="Unexpected confirmed geographic"):
        GeographicOptimizationInput(
            depot=base.depot,
            depot_location=base.depot_location,
            vehicles=base.vehicles,
            deliveries=base.deliveries,
            delivery_locations=(
                *base.delivery_locations,
                ConfirmedLocation("C3", _C2_ORIG, _C2_SNAP),
            ),
            mandatory_delivery_ids=base.mandatory_delivery_ids,
            solver_config=base.solver_config,
        )

    # Duplicate delivery location
    with pytest.raises(DomainValidationError, match="Duplicate location_id"):
        GeographicOptimizationInput(
            depot=base.depot,
            depot_location=base.depot_location,
            vehicles=base.vehicles,
            deliveries=base.deliveries,
            delivery_locations=(
                base.delivery_locations[0],
                base.delivery_locations[0],
            ),
            mandatory_delivery_ids=base.mandatory_delivery_ids,
            solver_config=base.solver_config,
        )


def test_application_and_domain_layer_import_boundaries_remain_clean() -> None:
    application_root = _BACKEND_ROOT / "app" / "application"
    forbidden_app_roots = {
        "httpx",
        "fastapi",
        "sqlalchemy",
        "ortools",
        "geoapify",
        "osrm",
    }

    for py_file in sorted(application_root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_app_roots
                    assert not alias.name.startswith("app.infrastructure")
                    assert not alias.name.startswith("app.api")
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                parts = set(node.module.split("."))
                assert parts.isdisjoint(forbidden_app_roots)
                assert not node.module.startswith("app.infrastructure")
                assert not node.module.startswith("app.api")

    domain_root = _BACKEND_ROOT / "app" / "domain"
    for py_file in sorted(domain_root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("app.application")
                    assert not alias.name.startswith("app.geographic")
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith("app.application")
                assert not node.module.startswith("app.geographic")
