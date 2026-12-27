from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from app.application.use_cases import RunOptimizationUseCase
from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.services.solution_validator import SolutionValidator
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.result import OptimizationStatus
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.infrastructure.benchmarks.json_loader import (
    load_benchmark_reference_from_json,
    load_hvrp_problem_from_json,
)
from app.infrastructure.solvers.ortools.solver import OrToolsHVRPSolver
from app.optimization.config import (
    FirstSolutionStrategy,
    LocalSearchStrategy,
    SolverConfig,
)
from app.optimization.contracts import HVRPProblem

_BENCHMARK_JSON = (
    Path(__file__).resolve().parents[4] / "data" / "synthetic" / "hvrp-small-v1.json"
)


def _brl(value: str) -> Money:
    return Money(amount=Decimal(value), currency="BRL")


def _kg(value: str) -> Quantity:
    return Quantity(
        value=Decimal(value),
        unit="kg",
        dimension=CapacityDimension.MASS,
    )


def test_run_optimization_solves_and_validates_hvrp_small_v1_benchmark() -> None:
    problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    reference = load_benchmark_reference_from_json(_BENCHMARK_JSON)
    use_case = RunOptimizationUseCase(
        solver=OrToolsHVRPSolver(),
        validator=SolutionValidator(),
    )
    config = SolverConfig(
        time_limit_seconds=1.0,
        first_solution_strategy=FirstSolutionStrategy.PATH_CHEAPEST_ARC,
        local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
    )

    result = use_case.execute(problem, config)

    assert result.status.is_feasible_outcome
    assert result.validation_report is not None
    assert result.validation_report.is_valid is True
    assert result.validation_report.violations == ()
    assert result.unserved_deliveries == ()
    assert result.unserved_delivery_ids == reference.unserved_deliveries
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.total_cost == _brl("221.50")
    assert result.cost_breakdown.total_cost == reference.objective_cost
    assert result.cost_breakdown.fixed_cost == reference.fixed_cost
    assert result.cost_breakdown.variable_cost == reference.variable_cost
    assert result.total_distance == Decimal(34)
    assert result.total_distance == reference.total_distance
    assert result.total_load == Decimal(640)
    assert result.total_load == reference.total_load


def test_run_optimization_returns_infeasible_without_validation_report() -> None:
    infeasible_problem = HVRPProblem(
        depot=Depot(depot_id="D"),
        vehicles=(
            Vehicle(
                vehicle_id="V1",
                capacity=_kg("50"),
                cost_profile=VehicleCostProfile(
                    fixed_cost=_brl("20.00"),
                    variable_cost_per_distance=_brl("1.50"),
                    distance_unit="km",
                ),
            ),
        ),
        deliveries=(Delivery(delivery_id="C1", demand=_kg("60")),),
        mandatory_delivery_ids=frozenset({"C1"}),
        travel_matrix=TravelMatrix.from_sequences(
            location_ids=("D", "C1"),
            distances=(
                (Decimal(0), Decimal(4)),
                (Decimal(4), Decimal(0)),
            ),
            distance_unit="km",
        ),
    )
    use_case = RunOptimizationUseCase(
        solver=OrToolsHVRPSolver(),
        validator=SolutionValidator(),
    )

    result = use_case.execute(infeasible_problem, SolverConfig(time_limit_seconds=0.5))

    assert result.status is OptimizationStatus.INFEASIBLE
    assert result.routes == ()
    assert result.unserved_deliveries == ()
    assert result.cost_breakdown is None
    assert result.total_distance == Decimal(0)
    assert result.total_load == Decimal(0)
    assert result.validation_report is None


def test_run_optimization_validates_economic_omission_of_optional_delivery() -> None:
    base = load_hvrp_problem_from_json(_BENCHMARK_JSON)
    optional_c2_problem = HVRPProblem(
        depot=base.depot,
        vehicles=base.vehicles,
        deliveries=base.deliveries,
        mandatory_delivery_ids=frozenset({"C1", "C3", "C4", "C5"}),
        travel_matrix=base.travel_matrix,
        penalties={"C2": _brl("50.00")},
    )
    use_case = RunOptimizationUseCase(
        solver=OrToolsHVRPSolver(),
        validator=SolutionValidator(),
    )
    config = SolverConfig(
        time_limit_seconds=1.0,
        first_solution_strategy=FirstSolutionStrategy.PATH_CHEAPEST_ARC,
        local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
    )

    result = use_case.execute(optional_c2_problem, config)

    assert result.status.is_feasible_outcome
    assert result.validation_report is not None
    assert result.validation_report.is_valid is True
    assert result.validation_report.violations == ()
    assert result.unserved_delivery_ids == ("C2",)
    assert result.unserved_deliveries[0].penalty == _brl("50.00")
    assert result.cost_breakdown is not None
    assert result.cost_breakdown.penalty_cost == _brl("50.00")
    assert result.cost_breakdown.total_cost == _brl("196.00")
