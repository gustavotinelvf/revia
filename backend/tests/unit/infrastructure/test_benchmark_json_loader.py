from __future__ import annotations

import copy
import json
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money
from app.domain.value_objects.quantity import CapacityDimension
from app.infrastructure.benchmarks.json_loader import (
    BenchmarkLoadError,
    load_benchmark_reference_from_json,
    load_hvrp_problem_from_json,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
BENCHMARK_JSON_PATH = REPO_ROOT / "data" / "synthetic" / "hvrp-small-v1.json"


def _load_valid_payload() -> dict[str, object]:
    with BENCHMARK_JSON_PATH.open("r", encoding="utf-8") as handle:
        return cast(dict[str, object], json.load(handle))


def _write_json(tmp_path: Path, payload: object, name: str = "bench.json") -> Path:
    file_path = tmp_path / name
    file_path.write_text(json.dumps(payload), encoding="utf-8")
    return file_path


def test_load_real_hvrp_small_v1_problem() -> None:
    problem = load_hvrp_problem_from_json(BENCHMARK_JSON_PATH)

    assert problem.depot.depot_id == "D"
    assert len(problem.vehicles) == 2
    assert len(problem.deliveries) == 5
    assert problem.all_deliveries_mandatory is True
    assert problem.mandatory_delivery_ids == frozenset({"C1", "C2", "C3", "C4", "C5"})
    assert problem.optional_delivery_ids == frozenset()
    assert problem.penalties == {}
    assert problem.capacity_dimension is CapacityDimension.MASS
    assert problem.capacity_unit == "kg"
    assert problem.total_demand == Decimal(640)
    assert problem.total_mandatory_demand == Decimal(640)
    assert problem.total_available_capacity == Decimal(800)

    v1, v2 = problem.vehicles
    assert v1.cost_profile.fixed_cost == Money(Decimal("100.00"), "BRL")
    assert v1.cost_profile.variable_cost_per_distance == Money(Decimal("2.00"), "BRL")
    assert v2.cost_profile.fixed_cost == Money(Decimal("60.00"), "BRL")
    assert v2.cost_profile.variable_cost_per_distance == Money(Decimal("1.50"), "BRL")

    # Preserves directed asymmetry and synthetic triangle-inequality violation
    assert problem.travel_matrix.distance_between("C3", "C4") == Decimal(3)
    assert problem.travel_matrix.distance_between("C4", "C3") == Decimal(5)
    assert problem.travel_matrix.distance_between("C2", "C4") == Decimal(8)

    # HVRPProblem must not embed reference_solution
    assert not hasattr(problem, "reference_solution")


def test_load_real_hvrp_small_v1_reference_separately() -> None:
    ref = load_benchmark_reference_from_json(BENCHMARK_JSON_PATH)

    assert ref.benchmark_id == "hvrp-small-v1"
    assert ref.version == "1.0.0"
    assert ref.problem_type == "HVRP"
    assert ref.synthetic is True
    assert ref.all_deliveries_mandatory is True
    assert ref.reference_optimality_status == "OPTIMAL"
    assert ref.verification_method == "exhaustive_enumeration"
    assert ref.unique_route_sequence is False
    assert ref.objective_cost == Money(Decimal("221.50"), "BRL")
    assert ref.fixed_cost == Money(Decimal("160.00"), "BRL")
    assert ref.variable_cost == Money(Decimal("61.50"), "BRL")
    assert ref.total_cost == Money(Decimal("221.50"), "BRL")
    assert ref.total_load == Decimal(640)
    assert ref.total_distance == Decimal(34)
    assert ref.unserved_deliveries == ()

    assert len(ref.routes) == 2
    assert ref.routes[0].vehicle_id == "V1"
    assert ref.routes[0].sequence == ("D", "C3", "C4", "C5", "D")
    assert ref.routes[0].total_cost == Money(Decimal("142.00"), "BRL")
    assert ref.routes[1].vehicle_id == "V2"
    assert ref.routes[1].sequence == ("D", "C1", "C2", "D")
    assert ref.routes[1].total_cost == Money(Decimal("79.50"), "BRL")

    assert len(ref.equivalent_optimal_alternatives) == 1
    alt = ref.equivalent_optimal_alternatives[0]
    assert alt.vehicle_id == "V2"
    assert alt.origin_depot_id == "D"
    assert alt.destination_depot_id == "D"
    assert alt.sequence == ("D", "C2", "C1", "D")
    assert alt.note is not None

    assert ref.known_limitations.is_synthetic is True
    assert ref.known_limitations.realistic_road_network is False
    assert len(ref.known_limitations.triangle_inequality_violations) == 1
    violation = ref.known_limitations.triangle_inequality_violations[0]
    assert violation.origin == "C2"
    assert violation.destination == "C4"
    assert violation.direct_distance == Decimal(8)
    assert violation.indirect_distance == Decimal(7)
    assert violation.via == ("C3",)

    with pytest.raises(FrozenInstanceError):
        ref.benchmark_id = "other"  # pyright: ignore[reportAttributeAccessIssue]


def test_missing_file_raises_benchmark_load_error_with_chained_cause(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "does-not-exist.json"

    with pytest.raises(BenchmarkLoadError, match="Failed to read") as exc_info:
        load_hvrp_problem_from_json(missing)

    assert isinstance(exc_info.value.__cause__, FileNotFoundError)


def test_malformed_json_raises_benchmark_load_error_with_chained_cause(
    tmp_path: Path,
) -> None:
    bad_file = tmp_path / "broken.json"
    bad_file.write_text("{ invalid json", encoding="utf-8")

    with pytest.raises(BenchmarkLoadError, match="Malformed JSON") as exc_info:
        load_hvrp_problem_from_json(bad_file)

    assert isinstance(exc_info.value.__cause__, json.JSONDecodeError)


def test_non_object_json_root_raises_benchmark_load_error(tmp_path: Path) -> None:
    file_path = _write_json(tmp_path, [1, 2, 3])

    with pytest.raises(BenchmarkLoadError, match="JSON root must be a JSON object"):
        load_hvrp_problem_from_json(file_path)


@pytest.mark.parametrize(
    "missing_section",
    [
        "metadata",
        "units",
        "depot",
        "vehicles",
        "deliveries",
        "summary",
        "travel_matrix",
    ],
)
def test_missing_required_section_raises_benchmark_load_error(
    tmp_path: Path,
    missing_section: str,
) -> None:
    payload = _load_valid_payload()
    del payload[missing_section]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="Missing required top-level section"):
        load_hvrp_problem_from_json(file_path)


def test_fractional_json_numbers_preserve_exact_decimal_precision(
    tmp_path: Path,
) -> None:
    raw_text = BENCHMARK_JSON_PATH.read_text(encoding="utf-8")
    modified = raw_text.replace('"demand": 120', '"demand": 120.3').replace(
        '"total_demand": 640', '"total_demand": 640.3'
    )
    file_path = tmp_path / "decimal_precision.json"
    file_path.write_text(modified, encoding="utf-8")

    problem = load_hvrp_problem_from_json(file_path)

    assert problem.deliveries[0].demand.value == Decimal("120.3")
    assert problem.total_demand == Decimal("640.3")


@pytest.mark.parametrize(
    ("section", "field_name"),
    [
        ("vehicles", "capacity"),
        ("deliveries", "demand"),
    ],
)
def test_boolean_in_numeric_field_is_rejected(
    tmp_path: Path,
    section: str,
    field_name: str,
) -> None:
    payload = _load_valid_payload()
    items = cast(list[dict[str, object]], payload[section])
    items[0][field_name] = True
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="not a boolean"):
        load_hvrp_problem_from_json(file_path)


def test_boolean_in_summary_integer_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    summary = cast(dict[str, object], payload["summary"])
    summary["total_deliveries"] = True
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="must be an integer"):
        load_hvrp_problem_from_json(file_path)


def test_non_string_monetary_field_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    vehicles = cast(list[dict[str, object]], payload["vehicles"])
    vehicles[0]["fixed_cost"] = 100.0
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="must be a decimal string"):
        load_hvrp_problem_from_json(file_path)


def test_invalid_decimal_string_monetary_field_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    vehicles = cast(list[dict[str, object]], payload["vehicles"])
    vehicles[0]["variable_cost_per_km"] = "not-a-number"
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="not a valid decimal string"):
        load_hvrp_problem_from_json(file_path)


def test_mismatched_distance_units_are_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    matrix = cast(dict[str, object], payload["travel_matrix"])
    matrix["distance_unit"] = "m"
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="does not match units.distance_unit"):
        load_hvrp_problem_from_json(file_path)


def test_non_km_distance_unit_rejected_for_variable_cost_per_km(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    units = cast(dict[str, object], payload["units"])
    matrix = cast(dict[str, object], payload["travel_matrix"])
    units["distance_unit"] = "m"
    matrix["distance_unit"] = "m"
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="must be 'km'"):
        load_hvrp_problem_from_json(file_path)


def test_undirected_travel_matrix_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    matrix = cast(dict[str, object], payload["travel_matrix"])
    matrix["directed"] = False
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="travel_matrix.directed must be true"):
        load_hvrp_problem_from_json(file_path)


def test_asymmetric_flag_mismatch_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    matrix = cast(dict[str, object], payload["travel_matrix"])
    matrix["asymmetric"] = False
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="effective matrix asymmetry"):
        load_hvrp_problem_from_json(file_path)


def test_asymmetric_pairs_value_mismatch_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    matrix = cast(dict[str, object], payload["travel_matrix"])
    pairs = cast(list[dict[str, object]], matrix["asymmetric_pairs"])
    pairs[0]["reverse_distance"] = 99
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="do not match matrix values"):
        load_hvrp_problem_from_json(file_path)


def test_asymmetric_pairs_missing_effective_pair_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    matrix = cast(dict[str, object], payload["travel_matrix"])
    matrix["asymmetric_pairs"] = []
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="actual asymmetric pairs"):
        load_hvrp_problem_from_json(file_path)


def test_symmetric_matrix_with_matching_flags_loads_successfully(
    tmp_path: Path,
) -> None:
    payload = copy.deepcopy(_load_valid_payload())
    matrix = cast(dict[str, object], payload["travel_matrix"])
    distances = cast(list[list[int]], matrix["distances"])
    distances[4][3] = 3
    matrix["asymmetric"] = False
    matrix["asymmetric_pairs"] = []
    file_path = _write_json(tmp_path, payload)

    problem = load_hvrp_problem_from_json(file_path)

    assert problem.travel_matrix.distance_between("C3", "C4") == Decimal(3)
    assert problem.travel_matrix.distance_between("C4", "C3") == Decimal(3)


def test_all_deliveries_mandatory_metadata_mismatch_is_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    deliveries = cast(list[dict[str, object]], payload["deliveries"])
    deliveries[1]["is_mandatory"] = False
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="all_deliveries_mandatory"):
        load_hvrp_problem_from_json(file_path)


def test_optional_delivery_without_penalty_encapsulates_domain_error(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    metadata = cast(dict[str, object], payload["metadata"])
    deliveries = cast(list[dict[str, object]], payload["deliveries"])
    metadata["all_deliveries_mandatory"] = False
    deliveries[1]["is_mandatory"] = False
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="Domain validation") as exc_info:
        load_hvrp_problem_from_json(file_path)

    assert isinstance(exc_info.value.__cause__, DomainValidationError)


@pytest.mark.parametrize(
    ("summary_field", "wrong_value"),
    [
        ("total_deliveries", 99),
        ("total_demand", 999),
        ("total_vehicles", 99),
        ("total_available_capacity", 999),
    ],
)
def test_summary_mismatch_raises_benchmark_load_error(
    tmp_path: Path,
    summary_field: str,
    wrong_value: int,
) -> None:
    payload = _load_valid_payload()
    summary = cast(dict[str, object], payload["summary"])
    summary[summary_field] = wrong_value
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match=f"summary\\.{summary_field}"):
        load_hvrp_problem_from_json(file_path)


def test_domain_invariant_violation_is_encapsulated_with_cause(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    deliveries = cast(list[dict[str, object]], payload["deliveries"])
    deliveries[0]["demand"] = 0
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="Domain validation") as exc_info:
        load_hvrp_problem_from_json(file_path)

    assert isinstance(exc_info.value.__cause__, DomainValidationError)


# --- Negative tests for load_benchmark_reference_from_json ---


def test_reference_missing_file_raises_benchmark_load_error_with_cause(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing-ref.json"

    with pytest.raises(BenchmarkLoadError, match="Failed to read") as exc_info:
        load_benchmark_reference_from_json(missing)

    assert isinstance(exc_info.value.__cause__, FileNotFoundError)


def test_reference_malformed_json_raises_benchmark_load_error_with_cause(
    tmp_path: Path,
) -> None:
    bad_file = tmp_path / "broken-ref.json"
    bad_file.write_text("{ broken", encoding="utf-8")

    with pytest.raises(BenchmarkLoadError, match="Malformed JSON") as exc_info:
        load_benchmark_reference_from_json(bad_file)

    assert isinstance(exc_info.value.__cause__, json.JSONDecodeError)


@pytest.mark.parametrize(
    "missing_section",
    ["metadata", "units", "reference_solution", "known_limitations"],
)
def test_reference_missing_top_level_section_is_rejected(
    tmp_path: Path,
    missing_section: str,
) -> None:
    payload = _load_valid_payload()
    del payload[missing_section]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="Missing required top-level section"):
        load_benchmark_reference_from_json(file_path)


@pytest.mark.parametrize(
    "missing_field",
    [
        "objective_cost",
        "cost_breakdown",
        "routes",
        "equivalent_optimal_alternatives",
        "unserved_deliveries",
        "total_load",
        "total_distance",
        "reference_optimality_status",
        "verification_method",
        "unique_route_sequence",
    ],
)
def test_reference_missing_required_solution_field_is_rejected(
    tmp_path: Path,
    missing_field: str,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    del ref_solution[missing_field]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="Missing required field"):
        load_benchmark_reference_from_json(file_path)


def test_reference_missing_explicit_depot_in_primary_route_is_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    routes = cast(list[dict[str, object]], ref_solution["routes"])
    del routes[0]["origin_depot_id"]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="origin_depot_id"):
        load_benchmark_reference_from_json(file_path)


def test_reference_missing_known_limitations_fields_is_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    limits = cast(dict[str, object], payload["known_limitations"])
    del limits["notes"]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="known_limitations.notes"):
        load_benchmark_reference_from_json(file_path)


def test_reference_objective_cost_mismatch_with_breakdown_total_is_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    ref_solution["objective_cost"] = "220.00"
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="objective_cost"):
        load_benchmark_reference_from_json(file_path)


def test_reference_cost_breakdown_arithmetic_mismatch_is_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    breakdown = cast(dict[str, object], ref_solution["cost_breakdown"])
    breakdown["total_cost"] = "225.00"
    ref_solution["objective_cost"] = "225.00"
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="cost_breakdown"):
        load_benchmark_reference_from_json(file_path)


@pytest.mark.parametrize(
    "route_list_key",
    ["routes", "equivalent_optimal_alternatives"],
)
def test_reference_route_cost_arithmetic_mismatch_is_rejected(
    tmp_path: Path,
    route_list_key: str,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    routes = cast(list[dict[str, object]], ref_solution[route_list_key])
    routes[0]["total_cost"] = "999.00"
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="does not equal total_cost"):
        load_benchmark_reference_from_json(file_path)


def test_reference_route_empty_stops_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    routes = cast(list[dict[str, object]], ref_solution["routes"])
    routes[0]["stops"] = []
    routes[0]["sequence"] = ["D", "D"]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="at least one delivery"):
        load_benchmark_reference_from_json(file_path)


def test_reference_route_short_sequence_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    routes = cast(list[dict[str, object]], ref_solution["routes"])
    routes[0]["sequence"] = ["D"]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="at least origin and destination"):
        load_benchmark_reference_from_json(file_path)


def test_reference_route_mismatched_origin_and_destination_depot_is_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    routes = cast(list[dict[str, object]], ref_solution["routes"])
    routes[0]["destination_depot_id"] = "D2"
    routes[0]["sequence"] = ["D", "C3", "C4", "C5", "D2"]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="origin_depot_id"):
        load_benchmark_reference_from_json(file_path)


def test_reference_alternative_route_open_sequence_is_rejected(tmp_path: Path) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    alts = cast(
        list[dict[str, object]], ref_solution["equivalent_optimal_alternatives"]
    )
    alts[0]["sequence"] = ["D", "C2", "C1", "D2"]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="origin_depot_id"):
        load_benchmark_reference_from_json(file_path)


@pytest.mark.parametrize(
    "route_list_key",
    ["routes", "equivalent_optimal_alternatives"],
)
def test_reference_route_sequence_inconsistent_with_stops_is_rejected(
    tmp_path: Path,
    route_list_key: str,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    routes = cast(list[dict[str, object]], ref_solution[route_list_key])
    routes[0]["stops"] = ["C1"]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="expected route structure"):
        load_benchmark_reference_from_json(file_path)


def test_reference_route_sequence_inconsistent_with_depot_ids_is_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    routes = cast(list[dict[str, object]], ref_solution["routes"])
    routes[0]["sequence"] = ["X", "C3", "C4", "C5", "X"]
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="expected route structure"):
        load_benchmark_reference_from_json(file_path)


@pytest.mark.parametrize(
    ("meta_synthetic", "limits_synthetic"),
    [(True, False), (False, True)],
)
def test_reference_synthetic_flag_mismatch_is_rejected(
    tmp_path: Path,
    meta_synthetic: bool,
    limits_synthetic: bool,
) -> None:
    payload = _load_valid_payload()
    metadata = cast(dict[str, object], payload["metadata"])
    limits = cast(dict[str, object], payload["known_limitations"])
    metadata["synthetic"] = meta_synthetic
    limits["is_synthetic"] = limits_synthetic
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="metadata.synthetic"):
        load_benchmark_reference_from_json(file_path)


@pytest.mark.parametrize("bad_value", [True, -1])
def test_reference_invalid_total_load_and_distance_are_rejected(
    tmp_path: Path,
    bad_value: object,
) -> None:
    for field_name in ("total_load", "total_distance"):
        payload = _load_valid_payload()
        ref_solution = cast(dict[str, object], payload["reference_solution"])
        ref_solution[field_name] = bad_value
        file_path = _write_json(tmp_path, payload, name=f"{field_name}.json")

        with pytest.raises(BenchmarkLoadError):
            load_benchmark_reference_from_json(file_path)


@pytest.mark.parametrize("bad_value", [False, -5])
def test_reference_invalid_route_load_and_distance_are_rejected(
    tmp_path: Path,
    bad_value: object,
) -> None:
    for field_name in ("load", "distance"):
        payload = _load_valid_payload()
        ref_solution = cast(dict[str, object], payload["reference_solution"])
        routes = cast(list[dict[str, object]], ref_solution["routes"])
        routes[0][field_name] = bad_value
        file_path = _write_json(tmp_path, payload, name=f"route_{field_name}.json")

        with pytest.raises(BenchmarkLoadError):
            load_benchmark_reference_from_json(file_path)


@pytest.mark.parametrize("bad_money", [221.5, "abc", "NaN", "Infinity", ""])
def test_reference_invalid_monetary_values_are_rejected(
    tmp_path: Path,
    bad_money: object,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    ref_solution["objective_cost"] = bad_money
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError):
        load_benchmark_reference_from_json(file_path)


def test_reference_negative_monetary_value_encapsulates_domain_error(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    ref_solution["objective_cost"] = "-10.00"
    file_path = _write_json(tmp_path, payload)

    with pytest.raises(BenchmarkLoadError, match="Invalid reference monetary") as info:
        load_benchmark_reference_from_json(file_path)

    assert isinstance(info.value.__cause__, DomainValidationError)


def test_reference_invalid_unserved_and_boolean_types_are_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    ref_solution = cast(dict[str, object], payload["reference_solution"])
    ref_solution["unserved_deliveries"] = [123]
    file_path = _write_json(tmp_path, payload, name="bad_unserved.json")

    with pytest.raises(BenchmarkLoadError, match="non-empty string"):
        load_benchmark_reference_from_json(file_path)

    payload2 = _load_valid_payload()
    ref_solution2 = cast(dict[str, object], payload2["reference_solution"])
    ref_solution2["unique_route_sequence"] = "false"
    file_path2 = _write_json(tmp_path, payload2, name="bad_bool.json")

    with pytest.raises(BenchmarkLoadError, match="must be a boolean"):
        load_benchmark_reference_from_json(file_path2)


def test_reference_empty_via_and_negative_violation_distance_are_rejected(
    tmp_path: Path,
) -> None:
    payload = _load_valid_payload()
    limits = cast(dict[str, object], payload["known_limitations"])
    violations = cast(
        list[dict[str, object]], limits["triangle_inequality_violations"]
    )
    violations[0]["via"] = []
    file_path = _write_json(tmp_path, payload, name="empty_via.json")

    with pytest.raises(BenchmarkLoadError, match="at least one intermediate location"):
        load_benchmark_reference_from_json(file_path)

    payload2 = _load_valid_payload()
    limits2 = cast(dict[str, object], payload2["known_limitations"])
    violations2 = cast(
        list[dict[str, object]], limits2["triangle_inequality_violations"]
    )
    violations2[0]["direct_distance"] = -1
    file_path2 = _write_json(tmp_path, payload2, name="neg_direct.json")

    with pytest.raises(BenchmarkLoadError, match="non-negative"):
        load_benchmark_reference_from_json(file_path2)