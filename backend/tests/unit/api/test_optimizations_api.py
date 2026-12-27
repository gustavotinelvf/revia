from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_hvrp_solver
from app.config.settings import Settings
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.value_objects.result import (
    OptimizationResult,
    OptimizationStatus,
    UnservedDelivery,
)
from app.main import create_app
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError
from app.optimization.ports import HVRPSolver

_BACKEND_ROOT = Path(__file__).resolve().parents[3]


def _make_test_client(solver: HVRPSolver | None = None) -> TestClient:
    settings = Settings(
        app_name="ReVia Test API",
        app_description="Test instance",
        app_version="0.1.0",
        environment="development",
        debug=False,
    )
    application = create_app(settings)
    if solver is not None:
        application.dependency_overrides[get_hvrp_solver] = lambda: solver
    return TestClient(application)


def _sample_payload(*, include_optional_c2: bool = False) -> dict[str, Any]:
    deliveries: list[dict[str, Any]] = [
        {
            "delivery_id": "C1",
            "demand": {"value": "40", "unit": "kg", "dimension": "MASS"},
            "is_mandatory": True,
        }
    ]
    location_ids = ["D", "C1"]
    distances: list[list[str | int]] = [
        [0, 5],
        [5, 0],
    ]
    penalties: dict[str, dict[str, str]] = {}

    if include_optional_c2:
        deliveries.append(
            {
                "delivery_id": "C2",
                "demand": {"value": "30", "unit": "kg", "dimension": "MASS"},
                "is_mandatory": False,
            }
        )
        location_ids = ["D", "C1", "C2"]
        distances = [
            [0, 5, 10],
            [5, 0, 8],
            [10, 8, 0],
        ]
        penalties = {"C2": {"amount": "15.50", "currency": "BRL"}}

    return {
        "depot": {"depot_id": "D", "name": "Central Depot"},
        "vehicles": [
            {
                "vehicle_id": "V1",
                "capacity": {"value": "100", "unit": "kg", "dimension": "MASS"},
                "cost_profile": {
                    "fixed_cost": {"amount": "20.00", "currency": "BRL"},
                    "variable_cost_per_distance": {"amount": "2.00", "currency": "BRL"},
                    "distance_unit": "km",
                },
            }
        ],
        "deliveries": deliveries,
        "travel_matrix": {
            "location_ids": location_ids,
            "distances": distances,
            "distance_unit": "km",
        },
        "penalties": penalties,
        "solver_config": {
            "time_limit_seconds": 5.0,
            "first_solution_strategy": "PATH_CHEAPEST_ARC",
            "local_search_strategy": "GUIDED_LOCAL_SEARCH",
        },
    }


class _ServingStubSolver:
    """Stub solver serving configured stops on V1 and leaving remaining optional deliveries unserved."""

    def __init__(
        self,
        *,
        served_ids: tuple[str, ...],
        status: OptimizationStatus = OptimizationStatus.OPTIMAL,
    ) -> None:
        self._served_ids = served_ids
        self._status = status

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        _ = config
        calculator = OperationalCostCalculator()
        route = calculator.build_route(problem, "V1", self._served_ids)
        served_set = set(self._served_ids)
        unserved = tuple(
            UnservedDelivery(
                delivery_id=delivery.delivery_id,
                demand=delivery.demand.value,
                penalty=problem.penalties[delivery.delivery_id],
            )
            for delivery in problem.deliveries
            if delivery.delivery_id not in served_set
        )
        plan_cost = calculator.calculate_plan_cost(
            problem,
            routes=(route,),
            unserved_deliveries=unserved,
        )
        return OptimizationResult(
            status=self._status,
            routes=(route,),
            unserved_deliveries=unserved,
            cost_breakdown=plan_cost,
            total_distance=route.total_distance,
            total_load=route.total_load,
            validation_report=None,
        )


class _StatusOnlyStubSolver:
    def __init__(self, status: OptimizationStatus) -> None:
        self._status = status

    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        _ = (problem, config)
        return OptimizationResult(status=self._status)


class _FailingStubSolver:
    def solve(
        self,
        problem: HVRPProblem,
        config: SolverConfig,
    ) -> OptimizationResult:
        _ = (problem, config)
        raise SolverExecutionError(
            "Internal OR-Tools crash at /opt/internal/ortools/secret_stack.cc"
        )


def test_health_endpoint_returns_healthy() -> None:
    client = _make_test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_post_optimizations_returns_validated_routes_and_unserved_deliveries() -> None:
    client = _make_test_client(solver=_ServingStubSolver(served_ids=("C1",)))

    response = client.post(
        "/api/v1/optimizations",
        json=_sample_payload(include_optional_c2=True),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "OPTIMAL"
    assert body["validation_report"] == {"is_valid": True, "violations": []}
    assert body["distance_unit"] == "km"
    assert body["capacity_unit"] == "kg"
    assert body["total_distance"] == "10"
    assert body["total_load"] == "40"
    assert body["cost_breakdown"] == {
        "fixed_cost": {"amount": "20.00", "currency": "BRL"},
        "variable_cost": {"amount": "20.00", "currency": "BRL"},
        "penalty_cost": {"amount": "15.50", "currency": "BRL"},
        "total_cost": {"amount": "55.50", "currency": "BRL"},
    }
    assert body["routes"] == [
        {
            "vehicle_id": "V1",
            "origin_depot_id": "D",
            "destination_depot_id": "D",
            "sequence": ["D", "C1", "D"],
            "stops": [
                {
                    "sequence_order": 1,
                    "delivery_id": "C1",
                    "demand": "40",
                    "cumulative_load": "40",
                    "leg_distance": "5",
                }
            ],
            "total_distance": "10",
            "total_load": "40",
            "cost_breakdown": {
                "fixed_cost": {"amount": "20.00", "currency": "BRL"},
                "variable_cost": {"amount": "20.00", "currency": "BRL"},
                "penalty_cost": {"amount": "0", "currency": "BRL"},
                "total_cost": {"amount": "40.00", "currency": "BRL"},
            },
        }
    ]
    assert body["unserved_deliveries"] == [
        {
            "delivery_id": "C2",
            "demand": "30",
            "penalty": {"amount": "15.50", "currency": "BRL"},
        }
    ]


def test_post_optimizations_exposes_invalid_validation_report_violations() -> None:
    payload = _sample_payload()
    # Set vehicle capacity to 30 kg while C1 demands 40 kg so stub route fails Gate 3
    payload["vehicles"][0]["capacity"]["value"] = "30"
    client = _make_test_client(
        solver=_ServingStubSolver(
            served_ids=("C1",),
            status=OptimizationStatus.FEASIBLE,
        )
    )

    response = client.post("/api/v1/optimizations", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "FEASIBLE"
    assert body["validation_report"]["is_valid"] is False
    codes = {v["code"] for v in body["validation_report"]["violations"]}
    assert "VEHICLE_CAPACITY_EXCEEDED" in codes


@pytest.mark.parametrize(
    "status",
    [OptimizationStatus.INFEASIBLE, OptimizationStatus.NO_SOLUTION],
)
def test_post_optimizations_represents_infeasible_and_no_solution_as_http_200(
    status: OptimizationStatus,
) -> None:
    client = _make_test_client(solver=_StatusOnlyStubSolver(status=status))

    response = client.post("/api/v1/optimizations", json=_sample_payload())

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "status": status.value,
        "validation_report": None,
        "cost_breakdown": None,
        "total_distance": "0",
        "total_load": "0",
        "distance_unit": "km",
        "capacity_unit": "kg",
        "routes": [],
        "unserved_deliveries": [],
    }


def test_post_optimizations_preserves_exact_decimal_monetary_precision_in_json() -> (
    None
):
    payload = {
        "depot": {"depot_id": "D"},
        "vehicles": [
            {
                "vehicle_id": "V1",
                "capacity": {"value": "10.375", "unit": "kg", "dimension": "MASS"},
                "cost_profile": {
                    "fixed_cost": {"amount": "10.005", "currency": "BRL"},
                    "variable_cost_per_distance": {
                        "amount": "1.33",
                        "currency": "BRL",
                    },
                    "distance_unit": "km",
                },
            }
        ],
        "deliveries": [
            {
                "delivery_id": "C1",
                "demand": {"value": "10.375", "unit": "kg", "dimension": "MASS"},
                "is_mandatory": True,
            }
        ],
        "travel_matrix": {
            "location_ids": ["D", "C1"],
            "distances": [
                ["0", "1.125"],
                ["2.000", "0"],
            ],
            "distance_unit": "km",
        },
    }
    client = _make_test_client(solver=_ServingStubSolver(served_ids=("C1",)))

    response = client.post("/api/v1/optimizations", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["cost_breakdown"]["fixed_cost"]["amount"], str)
    assert isinstance(body["cost_breakdown"]["variable_cost"]["amount"], str)
    assert isinstance(body["cost_breakdown"]["total_cost"]["amount"], str)
    assert body["cost_breakdown"]["fixed_cost"]["amount"] == "10.005"
    assert body["cost_breakdown"]["variable_cost"]["amount"] == "4.15625"
    assert body["cost_breakdown"]["total_cost"]["amount"] == "14.16125"
    assert body["total_distance"] == "3.125"
    assert body["total_load"] == "10.375"


@pytest.mark.parametrize(
    "invalid_payload",
    [
        # Missing required sections
        {},
        # Unknown top-level field (extra="forbid")
        {**_sample_payload(), "unexpected_field": True},
        # Invalid solver strategy enum
        {
            **_sample_payload(),
            "solver_config": {"first_solution_strategy": "NOT_A_STRATEGY"},
        },
        # Boolean rejected for Decimal field
        {
            **_sample_payload(),
            "deliveries": [
                {
                    "delivery_id": "C1",
                    "demand": {"value": True, "unit": "kg", "dimension": "MASS"},
                    "is_mandatory": True,
                }
            ],
        },
    ],
)
def test_post_optimizations_returns_422_for_invalid_request_schema(
    invalid_payload: dict[str, Any],
) -> None:
    client = _make_test_client(solver=_ServingStubSolver(served_ids=("C1",)))

    response = client.post("/api/v1/optimizations", json=invalid_payload)

    assert response.status_code == 422


def test_post_optimizations_maps_domain_validation_error_safely_without_stack_trace() -> (
    None
):
    # Optional delivery without explicit penalty triggers HVRPProblem DomainValidationError
    payload = _sample_payload()
    payload["deliveries"][0]["is_mandatory"] = False
    payload["penalties"] = {}
    client = _make_test_client(solver=_ServingStubSolver(served_ids=("C1",)))

    response = client.post("/api/v1/optimizations", json=payload)

    assert response.status_code == 422
    body = response.json()
    assert body["error"] == "domain_validation_error"
    assert "penalty" in body["detail"].lower() or "penalties" in body["detail"].lower()
    assert "Traceback" not in response.text


def test_post_optimizations_maps_solver_execution_error_to_safe_http_500() -> None:
    client = _make_test_client(solver=_FailingStubSolver())

    response = client.post("/api/v1/optimizations", json=_sample_payload())

    assert response.status_code == 500
    body = response.json()
    assert body == {
        "error": "solver_execution_error",
        "detail": "An internal error occurred while executing the optimization solver.",
    }
    assert "secret" not in response.text
    assert "/opt/" not in response.text
    assert "Traceback" not in response.text


def test_api_routes_schemas_and_mappers_do_not_import_ortools() -> None:
    protected_paths = (
        _BACKEND_ROOT / "app" / "api" / "routes",
        _BACKEND_ROOT / "app" / "api" / "schemas",
        _BACKEND_ROOT / "app" / "api" / "mappers.py",
    )

    py_files: list[Path] = []
    for target in protected_paths:
        if target.is_dir():
            py_files.extend(sorted(target.rglob("*.py")))
        else:
            py_files.append(target)

    for py_file in py_files:
        tree = ast.parse(
            py_file.read_text(encoding="utf-8"),
            filename=str(py_file),
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] != "ortools"
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert node.module.split(".")[0] != "ortools"
