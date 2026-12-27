from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.infrastructure.benchmarks.json_loader import (
    load_benchmark_reference_from_json,
    load_hvrp_problem_from_json,
)
from app.main import create_app
from app.optimization.contracts import HVRPProblem

_BENCHMARK_JSON = (
    Path(__file__).resolve().parents[4] / "data" / "synthetic" / "hvrp-small-v1.json"
)


def _make_live_client() -> TestClient:
    settings = Settings(
        app_name="ReVia API",
        app_description="Intelligent Vehicle Routing and Optimization",
        app_version="0.1.0",
        environment="development",
        debug=False,
    )
    return TestClient(create_app(settings))


def _problem_to_request_payload(
    problem: HVRPProblem,
    *,
    time_limit_seconds: float = 1.0,
    first_solution_strategy: str = "PATH_CHEAPEST_ARC",
    local_search_strategy: str = "GUIDED_LOCAL_SEARCH",
) -> dict[str, Any]:
    """Build an API request payload directly from a loaded HVRPProblem without duplicating data."""
    return {
        "depot": {
            "depot_id": problem.depot.depot_id,
            "name": problem.depot.name,
        },
        "vehicles": [
            {
                "vehicle_id": vehicle.vehicle_id,
                "capacity": {
                    "value": format(vehicle.capacity.value, "f"),
                    "unit": vehicle.capacity.unit,
                    "dimension": vehicle.capacity.dimension.value,
                },
                "cost_profile": {
                    "fixed_cost": {
                        "amount": format(vehicle.cost_profile.fixed_cost.amount, "f"),
                        "currency": vehicle.cost_profile.fixed_cost.currency,
                    },
                    "variable_cost_per_distance": {
                        "amount": format(
                            vehicle.cost_profile.variable_cost_per_distance.amount, "f"
                        ),
                        "currency": (
                            vehicle.cost_profile.variable_cost_per_distance.currency
                        ),
                    },
                    "distance_unit": vehicle.cost_profile.distance_unit,
                },
                "label": vehicle.label,
                "license_plate": vehicle.license_plate,
            }
            for vehicle in problem.vehicles
        ],
        "deliveries": [
            {
                "delivery_id": delivery.delivery_id,
                "demand": {
                    "value": format(delivery.demand.value, "f"),
                    "unit": delivery.demand.unit,
                    "dimension": delivery.demand.dimension.value,
                },
                "is_mandatory": delivery.delivery_id in problem.mandatory_delivery_ids,
                "reference_code": delivery.reference_code,
            }
            for delivery in problem.deliveries
        ],
        "travel_matrix": {
            "location_ids": list(problem.travel_matrix.location_ids),
            "distances": [
                [format(val, "f") for val in row]
                for row in problem.travel_matrix.distances
            ],
            "distance_unit": problem.travel_matrix.distance_unit,
        },
        "penalties": {
            delivery_id: {
                "amount": format(penalty.amount, "f"),
                "currency": penalty.currency,
            }
            for delivery_id, penalty in problem.penalties.items()
        },
        "solver_config": {
            "time_limit_seconds": time_limit_seconds,
            "first_solution_strategy": first_solution_strategy,
            "local_search_strategy": local_search_strategy,
        },
    }


def test_api_serves_openapi_docs_and_health() -> None:
    client = _make_live_client()

    health_response = client.get("/health")
    docs_response = client.get("/docs")

    assert health_response.status_code == 200
    assert health_response.json() == {"status": "healthy"}
    assert docs_response.status_code == 200


def test_api_solves_hvrp_small_v1_benchmark_with_real_ortools_solver() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    reference = load_benchmark_reference_from_json(_BENCHMARK_JSON)
    payload = _problem_to_request_payload(problem)
    client = _make_live_client()

    response = client.post("/api/v1/optimizations", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] in ("OPTIMAL", "FEASIBLE")
    assert body["validation_report"] == {"is_valid": True, "violations": []}
    assert body["unserved_deliveries"] == []
    assert Decimal(body["cost_breakdown"]["total_cost"]["amount"]) == (
        reference.objective_cost.amount
    )
    assert body["cost_breakdown"]["total_cost"]["amount"] == "221.50"
    assert body["cost_breakdown"]["total_cost"]["currency"] == "BRL"
    assert Decimal(body["cost_breakdown"]["fixed_cost"]["amount"]) == (
        reference.fixed_cost.amount
    )
    assert Decimal(body["cost_breakdown"]["variable_cost"]["amount"]) == (
        reference.variable_cost.amount
    )
    assert Decimal(body["total_distance"]) == reference.total_distance
    assert Decimal(body["total_load"]) == reference.total_load

    routes_by_vehicle = {route["vehicle_id"]: route for route in body["routes"]}
    assert set(routes_by_vehicle) == {"V1", "V2"}
    assert routes_by_vehicle["V1"]["sequence"] == ["D", "C3", "C4", "C5", "D"]
    assert routes_by_vehicle["V2"]["sequence"] in (
        ["D", "C1", "C2", "D"],
        ["D", "C2", "C1", "D"],
    )


def test_api_returns_infeasible_status_for_impossible_mandatory_instance() -> None:
    payload = {
        "depot": {"depot_id": "D"},
        "vehicles": [
            {
                "vehicle_id": "V1",
                "capacity": {"value": "50", "unit": "kg", "dimension": "MASS"},
                "cost_profile": {
                    "fixed_cost": {"amount": "10.00", "currency": "BRL"},
                    "variable_cost_per_distance": {
                        "amount": "1.00",
                        "currency": "BRL",
                    },
                    "distance_unit": "km",
                },
            }
        ],
        "deliveries": [
            {
                "delivery_id": "C1",
                "demand": {"value": "60", "unit": "kg", "dimension": "MASS"},
                "is_mandatory": True,
            }
        ],
        "travel_matrix": {
            "location_ids": ["D", "C1"],
            "distances": [[0, 2], [2, 0]],
            "distance_unit": "km",
        },
        "solver_config": {"time_limit_seconds": 0.5},
    }
    client = _make_live_client()

    response = client.post("/api/v1/optimizations", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "INFEASIBLE"
    assert body["validation_report"] is None
    assert body["cost_breakdown"] is None
    assert body["routes"] == []
    assert body["unserved_deliveries"] == []


def test_api_handles_optional_delivery_economic_omission_with_real_solver() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    payload = _problem_to_request_payload(problem)
    for delivery in payload["deliveries"]:
        if delivery["delivery_id"] == "C2":
            delivery["is_mandatory"] = False
    payload["penalties"] = {"C2": {"amount": "50.00", "currency": "BRL"}}

    client = _make_live_client()
    response = client.post("/api/v1/optimizations", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] in ("OPTIMAL", "FEASIBLE")
    assert body["validation_report"] == {"is_valid": True, "violations": []}
    assert body["cost_breakdown"]["total_cost"] == {
        "amount": "196.00",
        "currency": "BRL",
    }
    assert body["cost_breakdown"]["penalty_cost"] == {
        "amount": "50.00",
        "currency": "BRL",
    }
    assert body["unserved_deliveries"] == [
        {
            "delivery_id": "C2",
            "demand": "180",
            "penalty": {"amount": "50.00", "currency": "BRL"},
        }
    ]
