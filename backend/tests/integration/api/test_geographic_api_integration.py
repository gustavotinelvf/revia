from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from app.api.dependencies import get_routing_provider
from app.config.settings import Settings
from app.geographic.contracts import (
    Coordinate,
    DistanceMatrix,
    RouteGeometry,
    SnapResult,
)
from app.geographic.exceptions import GeographicErrorCode, RoutingError
from app.main import create_app

_D_ORIG = Coordinate(Decimal("-11.1800"), Decimal("-40.5110"))
_D_SNAP = Coordinate(Decimal("-11.1806"), Decimal("-40.5117"))
_C1_ORIG = Coordinate(Decimal("-11.1840"), Decimal("-40.5180"))
_C1_SNAP = Coordinate(Decimal("-11.1842"), Decimal("-40.5191"))
_C2_ORIG = Coordinate(Decimal("-11.1750"), Decimal("-40.5050"))
_C2_SNAP = Coordinate(Decimal("-11.1755"), Decimal("-40.5060"))


class _OfflineDirectedRoutingProvider:
    """Offline RoutingProvider fake wired against real OR-Tools + Gate 3 validator."""

    def __init__(
        self,
        *,
        fail_route_indices: set[int] | None = None,
    ) -> None:
        self._fail_route_indices = fail_route_indices or set()
        self.matrix_calls: list[tuple[Coordinate, ...]] = []
        self.route_calls: list[tuple[Coordinate, ...]] = []

    def snap(self, coordinate: Coordinate) -> SnapResult:
        return SnapResult(
            original_coordinate=coordinate,
            snapped_coordinate=coordinate,
            snap_distance_meters=Decimal(0),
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
            distances=(
                (Decimal(0), Decimal("2.0"), Decimal("3.0")),
                (Decimal("2.5"), Decimal(0), Decimal("6.0")),
                (Decimal("3.5"), Decimal("6.5"), Decimal(0)),
            ),
            distance_unit="km",
            durations=(
                (Decimal(0), Decimal(180), Decimal(260)),
                (Decimal(210), Decimal(0), Decimal(510)),
                (Decimal(290), Decimal(540), Decimal(0)),
            ),
            duration_unit="s",
            snapped_origins=coords,
            snapped_destinations=coords,
        )

    def route_geometry(self, waypoints: Sequence[Coordinate]) -> RouteGeometry:
        call_index = len(self.route_calls)
        pts = tuple(waypoints)
        self.route_calls.append(pts)
        if call_index in self._fail_route_indices:
            raise RoutingError(
                f"Simulated OSRM /route timeout on call {call_index}",
                error_code=GeographicErrorCode.PROVIDER_TIMEOUT,
            )
        return RouteGeometry(
            waypoints=pts,
            snapped_waypoints=pts,
            coordinates=(
                pts[0],
                Coordinate(Decimal("-11.1815"), Decimal("-40.5145")),
                pts[-1],
            ),
            distance=Decimal("4.55"),
            duration=Decimal(390),
            distance_unit="km",
            duration_unit="s",
            profile="driving",
        )


def _two_vehicle_geo_payload() -> dict[str, Any]:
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
                "snap_distance_meters": "12.0",
                "road_name": "Av. Orlando Pires",
            },
        },
        "vehicles": [
            {
                "vehicle_id": "V1",
                "capacity": {"value": "50", "unit": "kg", "dimension": "MASS"},
                "cost_profile": {
                    "fixed_cost": {"amount": "40.00", "currency": "BRL"},
                    "variable_cost_per_distance": {"amount": "2.00", "currency": "BRL"},
                    "distance_unit": "km",
                },
            },
            {
                "vehicle_id": "V2",
                "capacity": {"value": "60", "unit": "kg", "dimension": "MASS"},
                "cost_profile": {
                    "fixed_cost": {"amount": "50.00", "currency": "BRL"},
                    "variable_cost_per_distance": {"amount": "1.50", "currency": "BRL"},
                    "distance_unit": "km",
                },
            },
        ],
        "deliveries": [
            {
                "delivery_id": "C1",
                "demand": {"value": "45", "unit": "kg", "dimension": "MASS"},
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
                    "road_name": "Rua C1",
                },
            },
            {
                "delivery_id": "C2",
                "demand": {"value": "55", "unit": "kg", "dimension": "MASS"},
                "is_mandatory": True,
                "location": {
                    "original_coordinate": {
                        "latitude": "-11.1750",
                        "longitude": "-40.5050",
                    },
                    "snapped_coordinate": {
                        "latitude": "-11.1755",
                        "longitude": "-40.5060",
                    },
                    "snap_distance_meters": "22.0",
                    "road_name": "Rua C2",
                },
            },
        ],
        "penalties": {},
        "solver_config": {
            "time_limit_seconds": 2.0,
            "first_solution_strategy": "PATH_CHEAPEST_ARC",
            "local_search_strategy": "GUIDED_LOCAL_SEARCH",
        },
        "include_route_geometries": True,
    }


def _make_integration_client(
    provider: _OfflineDirectedRoutingProvider,
) -> TestClient:
    settings = Settings(
        app_name="ReVia Integration API",
        app_description="Integration test instance",
        app_version="0.1.0",
        environment="development",
        debug=False,
        geoapify_api_key=None,
    )
    application = create_app(settings)
    application.dependency_overrides[get_routing_provider] = lambda: provider
    return TestClient(application)


def test_geographic_optimization_end_to_end_with_real_ortools_and_gate3() -> None:
    provider = _OfflineDirectedRoutingProvider()
    client = _make_integration_client(provider)

    response = client.post(
        "/api/v1/geographic/optimizations",
        json=_two_vehicle_geo_payload(),
    )

    assert response.status_code == 200
    body = response.json()

    # Exclusively snapped coordinates sent to matrix and route geometry
    assert provider.matrix_calls == [(_D_SNAP, _C1_SNAP, _C2_SNAP)]
    assert len(provider.route_calls) == 2

    opt = body["optimization"]
    assert opt["status"] in {"OPTIMAL", "FEASIBLE"}
    assert opt["validation_report"] == {"is_valid": True, "violations": []}
    # V1 serves C1 (2.0 + 2.5 = 4.5 km -> 40 + 9.00 = 49.00)
    # V2 serves C2 (3.0 + 3.5 = 6.5 km -> 50 + 9.75 = 59.75)
    assert opt["total_distance"] == "11.0"
    assert opt["total_load"] == "100"
    assert opt["cost_breakdown"]["total_cost"]["currency"] == "BRL"
    assert Decimal(opt["cost_breakdown"]["total_cost"]["amount"]) == Decimal("108.75")
    assert opt["cost_breakdown"]["total_cost"]["amount"] == "108.750"

    assert body["travel_matrix"]["is_routable"] is True
    assert body["travel_matrix"]["location_ids"] == ["D", "C1", "C2"]
    assert body["locations"]["D"]["original_coordinate"] == {
        "latitude": "-11.1800",
        "longitude": "-40.5110",
    }
    assert body["locations"]["D"]["snapped_coordinate"] == {
        "latitude": "-11.1806",
        "longitude": "-40.5117",
    }

    enrichment = body["enrichment"]
    assert enrichment["status"] == "COMPLETE"
    assert enrichment["failures"] == []
    assert set(enrichment["route_geometries"].keys()) == {"V1", "V2"}
    assert enrichment["route_geometries"]["V1"]["geojson"]["type"] == "LineString"
    assert len(enrichment["route_geometries"]["V1"]["geojson"]["coordinates"]) == 3


def test_geographic_optimization_partial_and_total_enrichment_failures_preserve_valid_solution() -> (
    None
):
    # Partial failure: second route geometry times out
    partial_provider = _OfflineDirectedRoutingProvider(fail_route_indices={1})
    partial_resp = _make_integration_client(partial_provider).post(
        "/api/v1/geographic/optimizations",
        json=_two_vehicle_geo_payload(),
    )
    assert partial_resp.status_code == 200
    partial_body = partial_resp.json()
    assert partial_body["optimization"]["validation_report"]["is_valid"] is True
    assert Decimal(
        partial_body["optimization"]["cost_breakdown"]["total_cost"]["amount"]
    ) == Decimal("108.75")
    assert partial_body["enrichment"]["status"] == "PARTIAL"
    assert len(partial_body["enrichment"]["route_geometries"]) == 1
    assert len(partial_body["enrichment"]["failures"]) == 1
    assert (
        partial_body["enrichment"]["failures"][0]["error_code"]
        == "geographic_provider_timeout"
    )

    # Total failure: both route geometries fail
    failed_provider = _OfflineDirectedRoutingProvider(fail_route_indices={0, 1})
    failed_resp = _make_integration_client(failed_provider).post(
        "/api/v1/geographic/optimizations",
        json=_two_vehicle_geo_payload(),
    )
    assert failed_resp.status_code == 200
    failed_body = failed_resp.json()
    assert failed_body["optimization"]["validation_report"]["is_valid"] is True
    assert Decimal(
        failed_body["optimization"]["cost_breakdown"]["total_cost"]["amount"]
    ) == Decimal("108.75")
    assert failed_body["enrichment"]["status"] == "FAILED"
    assert failed_body["enrichment"]["route_geometries"] == {}
    assert len(failed_body["enrichment"]["failures"]) == 2


def test_existing_health_and_synthetic_optimization_endpoints_remain_intact() -> None:
    client = _make_integration_client(_OfflineDirectedRoutingProvider())

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "healthy"}

    synthetic_resp = client.post(
        "/api/v1/optimizations",
        json={
            "depot": {"depot_id": "D", "name": "Synthetic Depot"},
            "vehicles": [
                {
                    "vehicle_id": "V1",
                    "capacity": {"value": "100", "unit": "kg", "dimension": "MASS"},
                    "cost_profile": {
                        "fixed_cost": {"amount": "20.00", "currency": "BRL"},
                        "variable_cost_per_distance": {
                            "amount": "2.00",
                            "currency": "BRL",
                        },
                        "distance_unit": "km",
                    },
                }
            ],
            "deliveries": [
                {
                    "delivery_id": "C1",
                    "demand": {"value": "40", "unit": "kg", "dimension": "MASS"},
                    "is_mandatory": True,
                }
            ],
            "travel_matrix": {
                "location_ids": ["D", "C1"],
                "distances": [["0", "5"], ["6", "0"]],
                "distance_unit": "km",
            },
            "penalties": {},
            "solver_config": {"time_limit_seconds": 2.0},
        },
    )
    assert synthetic_resp.status_code == 200
    synthetic_body = synthetic_resp.json()
    assert synthetic_body["validation_report"] == {"is_valid": True, "violations": []}
    assert synthetic_body["total_distance"] == "11"
    assert synthetic_body["cost_breakdown"]["total_cost"] == {
        "amount": "42.00",
        "currency": "BRL",
    }
