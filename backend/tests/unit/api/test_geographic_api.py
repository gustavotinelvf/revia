from __future__ import annotations

import ast
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies import (
    get_geocoder,
    get_hvrp_solver,
    get_routing_provider,
)
from app.api.geographic_mappers import (
    to_coordinate,
    to_geocode_address_input,
    to_geographic_optimization_input,
    to_named_coordinates,
)
from app.api.schemas.geographic import (
    BuildTravelMatrixRequest,
    CoordinateSchema,
    GeocodeAddressRequest,
    GeographicOptimizationRequest,
)
from app.config.settings import Settings
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.value_objects.result import OptimizationResult, OptimizationStatus
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    GeocodeResult,
    RouteGeometry,
    SnapResult,
)
from app.geographic.exceptions import (
    GeocodingError,
    GeographicErrorCode,
    RoutingError,
)
from app.geographic.ports import Geocoder, RoutingProvider
from app.infrastructure.geographic.geoapify import GeoapifyGeocoder
from app.infrastructure.geographic.osrm import OsrmRoutingProvider
from app.main import create_app
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError
from app.optimization.ports import HVRPSolver

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_SECRET_API_KEY = "super-secret-geoapify-key-12345"

_D_ORIG = Coordinate(Decimal("-11.1800"), Decimal("-40.5110"))
_D_SNAP = Coordinate(Decimal("-11.1806"), Decimal("-40.5117"))
_C1_ORIG = Coordinate(Decimal("-11.1840"), Decimal("-40.5180"))
_C1_SNAP = Coordinate(Decimal("-11.1842"), Decimal("-40.5191"))


class _StubGeocoder:
    def __init__(self, outcome: tuple[GeocodeResult, ...] | Exception) -> None:
        self._outcome = outcome
        self.calls: list[tuple[str, int]] = []

    def geocode(self, address: str) -> GeocodeResult | None:
        results = self.geocode_candidates(address, limit=1)
        return results[0] if results else None

    def geocode_candidates(
        self,
        address: str,
        *,
        limit: int = 5,
    ) -> tuple[GeocodeResult, ...]:
        self.calls.append((address, limit))
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


class _StubRoutingProvider:
    def __init__(
        self,
        *,
        snap_outcome: SnapResult | Exception | None = None,
        matrix_outcome: DistanceMatrix | Exception | None = None,
        route_outcomes: list[RouteGeometry | Exception] | None = None,
    ) -> None:
        self._snap_outcome = snap_outcome
        self._matrix_outcome = matrix_outcome
        self._route_outcomes = (
            list(route_outcomes) if route_outcomes is not None else []
        )
        self.matrix_calls: list[tuple[Coordinate, ...]] = []
        self.route_calls: list[tuple[Coordinate, ...]] = []

    def snap(self, coordinate: Coordinate) -> SnapResult:
        if isinstance(self._snap_outcome, Exception):
            raise self._snap_outcome
        assert self._snap_outcome is not None
        return self._snap_outcome

    def distance_matrix(
        self,
        origins: Sequence[Coordinate],
        destinations: Sequence[Coordinate] | None = None,
    ) -> DistanceMatrix:
        _ = destinations
        self.matrix_calls.append(tuple(origins))
        if isinstance(self._matrix_outcome, Exception):
            raise self._matrix_outcome
        assert self._matrix_outcome is not None
        return self._matrix_outcome

    def route_geometry(self, waypoints: Sequence[Coordinate]) -> RouteGeometry:
        pts = tuple(waypoints)
        self.route_calls.append(pts)
        if self._route_outcomes:
            outcome = self._route_outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        return RouteGeometry(
            waypoints=pts,
            snapped_waypoints=pts,
            coordinates=(
                pts[0],
                Coordinate(Decimal("-11.1820"), Decimal("-40.5150")),
                pts[-1],
            ),
            distance=Decimal("2.50"),
            duration=Decimal(180),
        )


class _StubSolver:
    def __init__(self, *, fail: bool = False) -> None:
        self._fail = fail
        self.calls: list[HVRPProblem] = []

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        _ = config
        self.calls.append(problem)
        if self._fail:
            raise SolverExecutionError("internal /opt/ortools secret failure")
        calc = OperationalCostCalculator()
        route = calc.build_route(problem, "V1", ("C1",))
        plan_cost = calc.calculate_plan_cost(problem, (route,), ())
        return OptimizationResult(
            status=OptimizationStatus.FEASIBLE,
            routes=(route,),
            unserved_deliveries=(),
            cost_breakdown=plan_cost,
            total_distance=route.total_distance,
            total_load=route.total_load,
        )


def _make_client(
    *,
    settings: Settings | None = None,
    geocoder: Geocoder | None = None,
    routing_provider: RoutingProvider | None = None,
    solver: HVRPSolver | None = None,
) -> TestClient:
    app_settings = settings or Settings(
        app_name="ReVia Geo Test API",
        app_description="Test",
        app_version="0.1.0",
        environment="development",
        debug=False,
        geoapify_api_key=None,
    )
    application = create_app(app_settings)
    if geocoder is not None:
        application.dependency_overrides[get_geocoder] = lambda: geocoder
    if routing_provider is not None:
        application.dependency_overrides[get_routing_provider] = lambda: (
            routing_provider
        )
    if solver is not None:
        application.dependency_overrides[get_hvrp_solver] = lambda: solver
    return TestClient(application)


def _sample_geo_optimization_payload(
    *,
    include_route_geometries: bool = True,
) -> dict[str, Any]:
    return {
        "depot": {
            "depot_id": "D",
            "name": "CD Jacobina",
            "location": {
                "original_coordinate": {
                    "latitude": "-11.1800",
                    "longitude": "-40.5110",
                },
                "snapped_coordinate": {
                    "latitude": "-11.1806",
                    "longitude": "-40.5117",
                },
                "snap_distance_meters": "12.5",
                "road_name": "Av. Orlando Pires",
            },
        },
        "vehicles": [
            {
                "vehicle_id": "V1",
                "capacity": {"value": "100", "unit": "kg", "dimension": "MASS"},
                "cost_profile": {
                    "fixed_cost": {"amount": "40.00", "currency": "BRL"},
                    "variable_cost_per_distance": {"amount": "2.00", "currency": "BRL"},
                    "distance_unit": "km",
                },
            }
        ],
        "deliveries": [
            {
                "delivery_id": "C1",
                "demand": {"value": "35", "unit": "kg", "dimension": "MASS"},
                "is_mandatory": True,
                "location": {
                    "original_coordinate": {
                        "latitude": "-11.1840",
                        "longitude": "-40.5180",
                    },
                    "snapped_coordinate": {
                        "latitude": "-11.1842",
                        "longitude": "-40.5191",
                    },
                    "snap_distance_meters": "18.0",
                    "road_name": "Rua Senador Pedro Lago",
                },
            }
        ],
        "penalties": {},
        "solver_config": {
            "time_limit_seconds": 5.0,
            "first_solution_strategy": "PATH_CHEAPEST_ARC",
            "local_search_strategy": "GUIDED_LOCAL_SEARCH",
        },
        "include_route_geometries": include_route_geometries,
    }


def _candidate(
    *,
    formatted: str = "Rua Senador Pedro Lago, 120, Jacobina - BA, Brazil",
    confidence: Decimal = Decimal("0.94"),
    match_type: str = "full_match",
    result_type: str = "building",
) -> GeocodeResult:
    return GeocodeResult(
        query="Rua Senador Pedro Lago, 120, Jacobina - BA",
        coordinate=_C1_ORIG,
        formatted_address=formatted,
        confidence=confidence,
        confidence_street_level=confidence,
        confidence_building_level=Decimal("0.90"),
        match_type=match_type,
        result_type=result_type,
        country_code="br",
        city="Jacobina",
        postcode="44700-000",
        provider="geoapify",
    )


def test_geographic_schemas_validate_strict_boundaries_and_mappers() -> None:
    with pytest.raises(ValidationError):
        GeocodeAddressRequest()

    with pytest.raises(ValidationError):
        GeocodeAddressRequest.model_validate(
            {
                "query": "Rua A",
                "structured_address": {"street": "Rua A"},
            }
        )

    with pytest.raises(ValidationError):
        GeocodeAddressRequest.model_validate({"query": "Rua A", "limit": True})

    with pytest.raises(ValidationError):
        GeocodeAddressRequest.model_validate({"query": "Rua A", "limit": 11})

    with pytest.raises(ValidationError):
        CoordinateSchema.model_validate({"latitude": True, "longitude": "-40.51"})

    with pytest.raises(ValidationError):
        CoordinateSchema.model_validate(
            {"latitude": "-11.18", "longitude": "-40.51", "extra_field": 1}
        )

    geocode_req = GeocodeAddressRequest.model_validate(
        {
            "structured_address": {
                "street": "Rua A",
                "number": "10",
                "city": "Jacobina",
            },
            "limit": 3,
        }
    )
    geocode_dto = to_geocode_address_input(geocode_req)
    assert geocode_dto.limit == 3
    assert geocode_dto.structured_address is not None
    assert geocode_dto.structured_address.to_query() == "Rua A, 10, Jacobina"

    coord = to_coordinate(
        CoordinateSchema.model_validate(
            {"latitude": "-11.1806", "longitude": "-40.5117"}
        )
    )
    assert coord == _D_SNAP

    matrix_req = BuildTravelMatrixRequest.model_validate(
        {
            "locations": [
                {
                    "location_id": "D",
                    "coordinate": {"latitude": "-11.1806", "longitude": "-40.5117"},
                },
                {
                    "location_id": "C1",
                    "coordinate": {"latitude": "-11.1842", "longitude": "-40.5191"},
                },
            ]
        }
    )
    named = to_named_coordinates(matrix_req)
    assert [item.location_id for item in named] == ["D", "C1"]

    opt_req = GeographicOptimizationRequest.model_validate(
        _sample_geo_optimization_payload()
    )
    opt_dto = to_geographic_optimization_input(opt_req)
    assert opt_dto.depot.depot_id == "D"
    assert opt_dto.depot_location.original_coordinate == _D_ORIG
    assert opt_dto.depot_location.snapped_coordinate == _D_SNAP
    assert opt_dto.delivery_locations[0].location_id == "C1"


def test_di_uses_app_settings_and_unconfigured_geoapify_does_not_break_health(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)

    settings = Settings(
        environment="development",
        debug=False,
        geoapify_api_key=None,
        osrm_base_url="http://osrm.local:5000",
    )
    client = _make_client(settings=settings)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "healthy"}

    geocode_resp = client.post(
        "/api/v1/geographic/geocode",
        json={"query": "Jacobina - BA"},
    )
    assert geocode_resp.status_code == 503
    assert geocode_resp.json() == {
        "error": "geographic_provider_unconfigured",
        "detail": "The requested geographic provider is not configured on the server.",
    }

    # Verify real provider generators instantiate and close cleanly
    configured = Settings(
        environment="development",
        debug=False,
        geoapify_api_key=_SECRET_API_KEY,  # type: ignore[arg-type]
        osrm_base_url="http://osrm.local:5000",
    )
    geo_gen = get_geocoder(configured)
    geo_instance = next(geo_gen)
    assert isinstance(geo_instance, GeoapifyGeocoder)
    with pytest.raises(StopIteration):
        next(geo_gen)

    route_gen = get_routing_provider(configured)
    route_instance = next(route_gen)
    assert isinstance(route_instance, OsrmRoutingProvider)
    with pytest.raises(StopIteration):
        next(route_gen)


def test_post_geocode_returns_matched_not_found_and_ambiguous_as_http_200() -> None:
    # MATCHED
    matched_client = _make_client(geocoder=_StubGeocoder((_candidate(),)))
    resp = matched_client.post(
        "/api/v1/geographic/geocode",
        json={"query": "Rua Senador Pedro Lago, 120, Jacobina - BA", "limit": 4},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "MATCHED"
    assert body["requires_human_confirmation"] is True
    assert len(body["candidates"]) == 1
    assert body["candidates"][0]["coordinate"] == {
        "latitude": "-11.1840",
        "longitude": "-40.5180",
    }
    assert body["warnings"] == []

    # NOT_FOUND -> business outcome (200), not an HTTP error
    not_found_client = _make_client(geocoder=_StubGeocoder(()))
    nf_resp = not_found_client.post(
        "/api/v1/geographic/geocode",
        json={"query": "Endereco Inexistente 9999"},
    )
    assert nf_resp.status_code == 200
    assert nf_resp.json()["status"] == "NOT_FOUND"
    assert nf_resp.json()["candidates"] == []

    # AMBIGUOUS -> business outcome (200), not an HTTP error
    ambiguous_client = _make_client(
        geocoder=_StubGeocoder(
            (
                _candidate(formatted="Rua A, Centro, Jacobina - BA"),
                _candidate(formatted="Rua A, Estacao, Jacobina - BA"),
            )
        )
    )
    amb_resp = ambiguous_client.post(
        "/api/v1/geographic/geocode",
        json={"query": "Rua A, Jacobina - BA"},
    )
    assert amb_resp.status_code == 200
    amb_body = amb_resp.json()
    assert amb_body["status"] == "AMBIGUOUS"
    assert len(amb_body["candidates"]) == 2
    assert amb_body["warnings"][0]["code"] == "MULTIPLE_CANDIDATES"
    assert amb_body["requires_human_confirmation"] is True


def test_post_geocode_rejects_pii_and_maps_provider_errors_safely() -> None:
    stub = _StubGeocoder(())
    pii_resp = _make_client(geocoder=stub).post(
        "/api/v1/geographic/geocode",
        json={"query": "Rua A, cliente@exemplo.com, Jacobina - BA"},
    )
    assert pii_resp.status_code == 422
    assert pii_resp.json()["error"] == "domain_validation_error"
    assert stub.calls == []

    error_cases = [
        (GeographicErrorCode.PROVIDER_TIMEOUT, 504),
        (GeographicErrorCode.PROVIDER_RATE_LIMITED, 429),
        (GeographicErrorCode.PROVIDER_AUTH_FAILED, 502),
        (GeographicErrorCode.PROVIDER_UNAVAILABLE, 503),
        (GeographicErrorCode.INVALID_RESPONSE, 502),
    ]
    for error_code, expected_status in error_cases:
        failing_client = _make_client(
            geocoder=_StubGeocoder(
                GeocodingError(
                    f"provider failed with {_SECRET_API_KEY}",
                    error_code=error_code,
                )
            )
        )
        response = failing_client.post(
            "/api/v1/geographic/geocode",
            json={"query": "Jacobina - BA"},
        )
        assert response.status_code == expected_status
        assert response.json()["error"] == error_code.value
        assert _SECRET_API_KEY not in response.text
        assert "Traceback" not in response.text


def test_post_snap_returns_coordinates_distance_warning_and_no_segment_422() -> None:
    ok_provider = _StubRoutingProvider(
        snap_outcome=SnapResult(
            original_coordinate=_D_ORIG,
            snapped_coordinate=_D_SNAP,
            snap_distance_meters=Decimal("640.5"),
            road_name="BR-324",
        )
    )
    resp = _make_client(routing_provider=ok_provider).post(
        "/api/v1/geographic/snap",
        json={"coordinate": {"latitude": "-11.1800", "longitude": "-40.5110"}},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["original_coordinate"] == {
        "latitude": "-11.1800",
        "longitude": "-40.5110",
    }
    assert body["snapped_coordinate"] == {
        "latitude": "-11.1806",
        "longitude": "-40.5117",
    }
    assert body["snap_distance_meters"] == "640.5"
    assert body["has_distance_warning"] is True
    assert body["warnings"][0]["code"] == "SNAP_DISTANCE_EXCEEDED"

    no_seg_provider = _StubRoutingProvider(
        snap_outcome=RoutingError(
            "OSRM nearest NoSegment",
            error_code=GeographicErrorCode.NO_ROUTABLE_SEGMENT,
        )
    )
    seg_resp = _make_client(routing_provider=no_seg_provider).post(
        "/api/v1/geographic/snap",
        json={"coordinate": {"latitude": "0", "longitude": "0"}},
    )
    assert seg_resp.status_code == 422
    assert seg_resp.json()["error"] == "no_routable_segment"


def test_post_matrix_exposes_directed_distances_and_unreachable_pairs() -> None:
    coords = (_D_SNAP, _C1_SNAP)
    incomplete_provider = _StubRoutingProvider(
        matrix_outcome=DistanceMatrix(
            origins=coords,
            destinations=coords,
            distances=((Decimal(0), Decimal("2.45")), (None, Decimal(0))),
            distance_unit="km",
            durations=((Decimal(0), Decimal(210)), (None, Decimal(0))),
            duration_unit="s",
            snapped_origins=coords,
            snapped_destinations=coords,
        )
    )
    resp = _make_client(routing_provider=incomplete_provider).post(
        "/api/v1/geographic/matrix",
        json={
            "locations": [
                {
                    "location_id": "D",
                    "coordinate": {"latitude": "-11.1806", "longitude": "-40.5117"},
                },
                {
                    "location_id": "C1",
                    "coordinate": {"latitude": "-11.1842", "longitude": "-40.5191"},
                },
            ]
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["location_ids"] == ["D", "C1"]
    assert body["distances"] == [["0", "2.45"], [None, "0"]]
    assert body["durations"] == [["0", "210"], [None, "0"]]
    assert body["is_routable"] is False
    assert body["unreachable_pairs"] == [
        {
            "origin_id": "C1",
            "destination_id": "D",
            "origin_index": 1,
            "destination_index": 0,
        }
    ]


def test_post_geographic_optimizations_blocks_unreachable_pairs_with_422_and_handles_solver_500() -> (
    None
):
    coords = (_D_SNAP, _C1_SNAP)
    unreachable_provider = _StubRoutingProvider(
        matrix_outcome=DistanceMatrix(
            origins=coords,
            destinations=coords,
            distances=((Decimal(0), Decimal("2.45")), (None, Decimal(0))),
            distance_unit="km",
        )
    )
    solver = _StubSolver()
    resp = _make_client(
        routing_provider=unreachable_provider,
        solver=solver,
    ).post(
        "/api/v1/geographic/optimizations",
        json=_sample_geo_optimization_payload(),
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"] == "unreachable_matrix_pairs"
    assert body["unreachable_pairs"] == [
        {
            "origin_id": "C1",
            "destination_id": "D",
            "origin_index": 1,
            "destination_index": 0,
        }
    ]
    assert solver.calls == []
    assert unreachable_provider.route_calls == []

    # Complete matrix + failing solver -> safe HTTP 500
    routable_provider = _StubRoutingProvider(
        matrix_outcome=DistanceMatrix(
            origins=coords,
            destinations=coords,
            distances=((Decimal(0), Decimal("2.45")), (Decimal("3.10"), Decimal(0))),
            distance_unit="km",
        )
    )
    fail_resp = _make_client(
        routing_provider=routable_provider,
        solver=_StubSolver(fail=True),
    ).post(
        "/api/v1/geographic/optimizations",
        json=_sample_geo_optimization_payload(),
    )
    assert fail_resp.status_code == 500
    assert fail_resp.json() == {
        "error": "solver_execution_error",
        "detail": "An internal error occurred while executing the optimization solver.",
    }
    assert "/opt/" not in fail_resp.text


def test_api_layer_outside_dependencies_does_not_import_infrastructure_or_providers() -> (
    None
):
    protected_paths = (
        _BACKEND_ROOT / "app" / "api" / "routes",
        _BACKEND_ROOT / "app" / "api" / "schemas",
        _BACKEND_ROOT / "app" / "api" / "mappers.py",
        _BACKEND_ROOT / "app" / "api" / "geographic_mappers.py",
        _BACKEND_ROOT / "app" / "api" / "error_handlers.py",
    )
    forbidden_roots = {"httpx", "ortools", "sqlalchemy", "geoapify", "osrm"}

    py_files: list[Path] = []
    for target in protected_paths:
        if target.is_dir():
            py_files.extend(sorted(target.rglob("*.py")))
        else:
            py_files.append(target)

    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_roots
                    assert not alias.name.startswith("app.infrastructure")
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                parts = set(node.module.split("."))
                assert parts.isdisjoint(forbidden_roots)
                assert not node.module.startswith("app.infrastructure")
