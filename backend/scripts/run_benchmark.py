from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_BENCHMARK_JSON = _BACKEND_ROOT.parent / "data" / "synthetic" / "hvrp-small-v1.json"

if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.application.use_cases import RunOptimizationUseCase
from app.domain.exceptions import DomainValidationError
from app.domain.services.solution_validator import SolutionValidator
from app.domain.value_objects.money import Money
from app.domain.value_objects.result import OptimizationResult
from app.infrastructure.benchmarks.json_loader import (
    BenchmarkLoadError,
    BenchmarkReference,
    load_benchmark_reference_from_json,
    load_hvrp_problem_from_json,
)
from app.infrastructure.solvers.ortools.solver import OrToolsHVRPSolver
from app.optimization.config import (
    FirstSolutionStrategy,
    LocalSearchStrategy,
    SolverConfig,
)
from app.optimization.exceptions import SolverExecutionError


def _format_money(money: Money) -> str:
    return f"{money.currency} {money.amount:.2f}"


def _format_decimal(value: Decimal) -> str:
    normalized = format(value, "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return normalized


def _collect_reference_mismatches(
    result: OptimizationResult,
    reference: BenchmarkReference,
) -> list[str]:
    mismatches: list[str] = []
    if result.cost_breakdown is None:
        mismatches.append("Missing cost_breakdown in optimization result.")
        return mismatches

    if result.cost_breakdown.total_cost != reference.objective_cost:
        mismatches.append(
            f"total_cost: got {_format_money(result.cost_breakdown.total_cost)}, "
            f"expected {_format_money(reference.objective_cost)}"
        )
    if result.cost_breakdown.fixed_cost != reference.fixed_cost:
        mismatches.append(
            f"fixed_cost: got {_format_money(result.cost_breakdown.fixed_cost)}, "
            f"expected {_format_money(reference.fixed_cost)}"
        )
    if result.cost_breakdown.variable_cost != reference.variable_cost:
        mismatches.append(
            f"variable_cost: got {_format_money(result.cost_breakdown.variable_cost)}, "
            f"expected {_format_money(reference.variable_cost)}"
        )
    if result.total_distance != reference.total_distance:
        mismatches.append(
            f"total_distance: got {_format_decimal(result.total_distance)}, "
            f"expected {_format_decimal(reference.total_distance)}"
        )
    if result.total_load != reference.total_load:
        mismatches.append(
            f"total_load: got {_format_decimal(result.total_load)}, "
            f"expected {_format_decimal(reference.total_load)}"
        )
    if result.unserved_delivery_ids != reference.unserved_deliveries:
        mismatches.append(
            f"unserved_deliveries: got {result.unserved_delivery_ids!r}, "
            f"expected {reference.unserved_deliveries!r}"
        )
    return mismatches


def main() -> int:
    try:
        problem = load_hvrp_problem_from_json(_BENCHMARK_JSON)
        reference = load_benchmark_reference_from_json(_BENCHMARK_JSON)

        solver = OrToolsHVRPSolver()
        validator = SolutionValidator()
        use_case = RunOptimizationUseCase(solver=solver, validator=validator)

        config = SolverConfig(
            time_limit_seconds=1.0,
            first_solution_strategy=FirstSolutionStrategy.PATH_CHEAPEST_ARC,
            local_search_strategy=LocalSearchStrategy.GUIDED_LOCAL_SEARCH,
        )
        result = use_case.execute(problem, config)
    except (BenchmarkLoadError, DomainValidationError, SolverExecutionError) as exc:
        print(f"Benchmark execution failed: {exc}", file=sys.stderr)
        return 1

    distance_unit = problem.travel_matrix.distance_unit
    capacity_unit = problem.deliveries[0].demand.unit

    print(f"ReVia HVRP Benchmark: {reference.benchmark_id} ({reference.name})")
    print(f"Optimization status : {result.status.value}")

    if result.validation_report is None:
        print("Validation status   : NOT_APPLICABLE")
    elif result.validation_report.is_valid:
        print("Validation status   : VALID (0 violations)")
    else:
        print(
            "Validation status   : INVALID "
            f"({len(result.validation_report.violations)} violations)"
        )
        for violation in result.validation_report.violations:
            print(f"  - [{violation.code}] {violation.message}")

    if result.cost_breakdown is not None:
        print(
            f"Total cost          : {_format_money(result.cost_breakdown.total_cost)} "
            f"(fixed={_format_money(result.cost_breakdown.fixed_cost)}, "
            f"variable={_format_money(result.cost_breakdown.variable_cost)}, "
            f"penalty={_format_money(result.cost_breakdown.penalty_cost)})"
        )
    else:
        print("Total cost          : N/A")

    print(
        f"Total distance      : {_format_decimal(result.total_distance)} {distance_unit}"
    )
    print(f"Total load          : {_format_decimal(result.total_load)} {capacity_unit}")

    print("\nRoutes:")
    if not result.routes:
        print("  (none)")
    for route in result.routes:
        sequence = " -> ".join(
            [
                route.origin_depot_id,
                *route.delivery_ids,
                route.destination_depot_id or "?",
            ]
        )
        print(
            f"  - {route.vehicle_id}: {sequence} | "
            f"load={_format_decimal(route.total_load)} {capacity_unit} | "
            f"distance={_format_decimal(route.total_distance)} {distance_unit} | "
            f"cost={_format_money(route.cost_breakdown.total_cost)}"
        )

    unserved_label = (
        ", ".join(result.unserved_delivery_ids)
        if result.unserved_delivery_ids
        else "none"
    )
    print(f"\nUnserved deliveries : {unserved_label}")

    print("\nReference comparison:")
    print(
        f"  Expected cost     : {_format_money(reference.objective_cost)} "
        f"(fixed={_format_money(reference.fixed_cost)}, "
        f"variable={_format_money(reference.variable_cost)})"
    )
    print(
        f"  Expected distance : {_format_decimal(reference.total_distance)} {distance_unit}"
    )
    print(
        f"  Expected load     : {_format_decimal(reference.total_load)} {capacity_unit}"
    )
    ref_unserved = (
        ", ".join(reference.unserved_deliveries)
        if reference.unserved_deliveries
        else "none"
    )
    print(f"  Expected unserved : {ref_unserved}")

    mismatches = _collect_reference_mismatches(result, reference)
    if (
        not result.status.is_feasible_outcome
        or result.validation_report is None
        or not result.validation_report.is_valid
        or mismatches
    ):
        print("\nComparison result   : FAILED", file=sys.stderr)
        for mismatch in mismatches:
            print(f"  - {mismatch}", file=sys.stderr)
        return 1

    print("\nComparison result   : MATCHED REFERENCE OPTIMUM")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
