from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import cast

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import CapacityDimension, Quantity
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.optimization.contracts import HVRPProblem

_REQUIRED_PROBLEM_SECTIONS = (
    "metadata",
    "units",
    "depot",
    "vehicles",
    "deliveries",
    "summary",
    "travel_matrix",
)


class BenchmarkLoadError(ValueError):
    """Raised when a benchmark JSON file cannot be read, parsed, or validated."""


@dataclass(frozen=True, slots=True)
class ReferenceRoute:
    """Immutable reference route recorded in a benchmark file."""

    vehicle_id: str
    origin_depot_id: str
    destination_depot_id: str
    stops: tuple[str, ...]
    sequence: tuple[str, ...]
    load: Decimal
    distance: Decimal
    fixed_cost: Money
    variable_cost: Money
    total_cost: Money
    note: str | None = None


@dataclass(frozen=True, slots=True)
class TriangleInequalityViolation:
    """Documented triangle-inequality violation in a synthetic benchmark matrix."""

    origin: str
    destination: str
    direct_distance: Decimal
    via: tuple[str, ...]
    indirect_distance: Decimal


@dataclass(frozen=True, slots=True)
class BenchmarkLimitations:
    """Known mathematical and structural limitations of a benchmark instance."""

    is_synthetic: bool
    realistic_road_network: bool
    triangle_inequality_violations: tuple[TriangleInequalityViolation, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BenchmarkReference:
    """Immutable benchmark metadata, reference solution, and known limitations.

    Kept strictly separate from HVRPProblem so solver inputs never embed
    expected benchmark answers.
    """

    benchmark_id: str
    version: str
    name: str
    description: str
    problem_type: str
    synthetic: bool
    all_deliveries_mandatory: bool
    reference_optimality_status: str
    verification_method: str
    unique_route_sequence: bool
    objective_cost: Money
    fixed_cost: Money
    variable_cost: Money
    total_cost: Money
    total_load: Decimal
    total_distance: Decimal
    unserved_deliveries: tuple[str, ...]
    routes: tuple[ReferenceRoute, ...]
    equivalent_optimal_alternatives: tuple[ReferenceRoute, ...]
    known_limitations: BenchmarkLimitations


def load_hvrp_problem_from_json(file_path: Path | str) -> HVRPProblem:
    """Load and validate a benchmark JSON file into an immutable HVRPProblem."""
    root = _read_json_root(file_path)
    for section in _REQUIRED_PROBLEM_SECTIONS:
        if section not in root:
            raise BenchmarkLoadError(
                f"Missing required top-level section: {section!r}."
            )

    metadata = _require_mapping(root["metadata"], "metadata")
    units = _require_mapping(root["units"], "units")
    depot_data = _require_mapping(root["depot"], "depot")
    vehicles_data = _require_list(root["vehicles"], "vehicles")
    deliveries_data = _require_list(root["deliveries"], "deliveries")
    summary_data = _require_mapping(root["summary"], "summary")
    matrix_data = _require_mapping(root["travel_matrix"], "travel_matrix")

    problem_type = _require_non_empty_str(metadata, "problem_type", "metadata")
    if problem_type != "HVRP":
        raise BenchmarkLoadError(
            f"Unsupported metadata.problem_type: {problem_type!r} (expected 'HVRP')."
        )
    all_mandatory_flag = _require_bool(
        metadata, "all_deliveries_mandatory", "metadata"
    )

    capacity_dimension = _parse_capacity_dimension(units)
    capacity_unit = _require_non_empty_str(units, "capacity_unit", "units").lower()
    distance_unit = _require_non_empty_str(units, "distance_unit", "units").lower()
    currency = _require_non_empty_str(units, "currency", "units").upper()

    if distance_unit != "km":
        raise BenchmarkLoadError(
            "units.distance_unit must be 'km' to match vehicle field "
            f"'variable_cost_per_km' (got {distance_unit!r})."
        )

    try:
        depot = Depot(depot_id=_require_non_empty_str(depot_data, "id", "depot"))
        vehicles = _build_vehicles(
            vehicles_data,
            capacity_dimension=capacity_dimension,
            capacity_unit=capacity_unit,
            distance_unit=distance_unit,
            currency=currency,
        )
        deliveries, mandatory_ids = _build_deliveries(
            deliveries_data,
            capacity_dimension=capacity_dimension,
            capacity_unit=capacity_unit,
            all_mandatory_flag=all_mandatory_flag,
        )
        travel_matrix = _build_and_validate_travel_matrix(
            matrix_data, expected_distance_unit=distance_unit
        )
        problem = HVRPProblem(
            depot=depot,
            vehicles=vehicles,
            deliveries=deliveries,
            mandatory_delivery_ids=mandatory_ids,
            travel_matrix=travel_matrix,
        )
    except DomainValidationError as exc:
        raise BenchmarkLoadError(f"Domain validation failed: {exc}") from exc

    _validate_summary(summary_data, problem)
    return problem


def load_benchmark_reference_from_json(file_path: Path | str) -> BenchmarkReference:
    """Load benchmark metadata, reference solution, and known limitations separately."""
    root = _read_json_root(file_path)
    for section in ("metadata", "units", "reference_solution", "known_limitations"):
        if section not in root:
            raise BenchmarkLoadError(
                f"Missing required top-level section: {section!r}."
            )

    metadata = _require_mapping(root["metadata"], "metadata")
    units = _require_mapping(root["units"], "units")
    ref_data = _require_mapping(root["reference_solution"], "reference_solution")
    limits_data = _require_mapping(root["known_limitations"], "known_limitations")

    currency = _require_non_empty_str(units, "currency", "units").upper()
    synthetic = _require_bool(metadata, "synthetic", "metadata")

    cost_breakdown = _require_mapping(
        _require_field(ref_data, "cost_breakdown", "reference_solution"),
        "reference_solution.cost_breakdown",
    )
    unserved_raw = _require_list(
        _require_field(ref_data, "unserved_deliveries", "reference_solution"),
        "reference_solution.unserved_deliveries",
    )
    unserved = tuple(
        _require_str_value(item, f"reference_solution.unserved_deliveries[{idx}]")
        for idx, item in enumerate(unserved_raw)
    )

    routes_raw = _require_list(
        _require_field(ref_data, "routes", "reference_solution"),
        "reference_solution.routes",
    )
    alternatives_raw = _require_list(
        _require_field(
            ref_data, "equivalent_optimal_alternatives", "reference_solution"
        ),
        "reference_solution.equivalent_optimal_alternatives",
    )

    try:
        objective_cost = Money(
            amount=_require_decimal_str(
                ref_data, "objective_cost", "reference_solution"
            ),
            currency=currency,
        )
        fixed_cost = Money(
            amount=_require_decimal_str(
                cost_breakdown, "fixed_cost", "reference_solution.cost_breakdown"
            ),
            currency=currency,
        )
        variable_cost = Money(
            amount=_require_decimal_str(
                cost_breakdown, "variable_cost", "reference_solution.cost_breakdown"
            ),
            currency=currency,
        )
        total_cost = Money(
            amount=_require_decimal_str(
                cost_breakdown, "total_cost", "reference_solution.cost_breakdown"
            ),
            currency=currency,
        )
        routes = tuple(
            _build_reference_route(
                item,
                currency=currency,
                context=f"reference_solution.routes[{idx}]",
                require_explicit_depots=True,
            )
            for idx, item in enumerate(routes_raw)
        )
        alternatives = tuple(
            _build_reference_route(
                item,
                currency=currency,
                context=f"reference_solution.equivalent_optimal_alternatives[{idx}]",
                require_explicit_depots=False,
            )
            for idx, item in enumerate(alternatives_raw)
        )
    except DomainValidationError as exc:
        raise BenchmarkLoadError(f"Invalid reference monetary data: {exc}") from exc

    if fixed_cost.amount + variable_cost.amount != total_cost.amount:
        raise BenchmarkLoadError(
            "reference_solution.cost_breakdown fixed_cost "
            f"({fixed_cost.amount}) + variable_cost ({variable_cost.amount}) "
            f"does not equal total_cost ({total_cost.amount})."
        )
    if objective_cost.amount != total_cost.amount:
        raise BenchmarkLoadError(
            f"reference_solution.objective_cost ({objective_cost.amount}) does not "
            f"equal cost_breakdown.total_cost ({total_cost.amount})."
        )

    total_load = _require_non_negative_decimal(
        ref_data, "total_load", "reference_solution"
    )
    total_distance = _require_non_negative_decimal(
        ref_data, "total_distance", "reference_solution"
    )

    limitations = _build_known_limitations(limits_data)
    if synthetic != limitations.is_synthetic:
        raise BenchmarkLoadError(
            f"metadata.synthetic ({synthetic}) does not match "
            f"known_limitations.is_synthetic ({limitations.is_synthetic})."
        )

    return BenchmarkReference(
        benchmark_id=_require_non_empty_str(metadata, "benchmark_id", "metadata"),
        version=_require_non_empty_str(metadata, "version", "metadata"),
        name=_require_non_empty_str(metadata, "name", "metadata"),
        description=_require_non_empty_str(metadata, "description", "metadata"),
        problem_type=_require_non_empty_str(metadata, "problem_type", "metadata"),
        synthetic=synthetic,
        all_deliveries_mandatory=_require_bool(
            metadata, "all_deliveries_mandatory", "metadata"
        ),
        reference_optimality_status=_require_non_empty_str(
            ref_data, "reference_optimality_status", "reference_solution"
        ),
        verification_method=_require_non_empty_str(
            ref_data, "verification_method", "reference_solution"
        ),
        unique_route_sequence=_require_bool(
            ref_data, "unique_route_sequence", "reference_solution"
        ),
        objective_cost=objective_cost,
        fixed_cost=fixed_cost,
        variable_cost=variable_cost,
        total_cost=total_cost,
        total_load=total_load,
        total_distance=total_distance,
        unserved_deliveries=unserved,
        routes=routes,
        equivalent_optimal_alternatives=alternatives,
        known_limitations=limitations,
    )


def _read_json_root(file_path: Path | str) -> Mapping[str, object]:
    path = Path(file_path)
    try:
        with path.open("r", encoding="utf-8") as handle:
            raw: object = json.load(handle, parse_float=Decimal)
    except OSError as exc:
        raise BenchmarkLoadError(
            f"Failed to read benchmark file {path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise BenchmarkLoadError(
            f"Malformed JSON in benchmark file {path}: {exc}"
        ) from exc
    return _require_mapping(raw, "JSON root")


def _parse_capacity_dimension(units: Mapping[str, object]) -> CapacityDimension:
    raw_dim = _require_non_empty_str(units, "capacity_dimension", "units").upper()
    try:
        return CapacityDimension(raw_dim)
    except ValueError as exc:
        raise BenchmarkLoadError(
            f"Unsupported units.capacity_dimension: {raw_dim!r}."
        ) from exc


def _build_vehicles(
    vehicles_data: list[object],
    *,
    capacity_dimension: CapacityDimension,
    capacity_unit: str,
    distance_unit: str,
    currency: str,
) -> tuple[Vehicle, ...]:
    vehicles: list[Vehicle] = []
    for idx, item in enumerate(vehicles_data):
        ctx = f"vehicles[{idx}]"
        entry = _require_mapping(item, ctx)
        vehicle_id = _require_non_empty_str(entry, "id", ctx)
        capacity_val = _require_numeric_decimal(entry, "capacity", ctx)
        fixed_cost_val = _require_decimal_str(entry, "fixed_cost", ctx)
        variable_cost_val = _require_decimal_str(entry, "variable_cost_per_km", ctx)

        vehicles.append(
            Vehicle(
                vehicle_id=vehicle_id,
                capacity=Quantity(
                    value=capacity_val,
                    unit=capacity_unit,
                    dimension=capacity_dimension,
                ),
                cost_profile=VehicleCostProfile(
                    fixed_cost=Money(amount=fixed_cost_val, currency=currency),
                    variable_cost_per_distance=Money(
                        amount=variable_cost_val, currency=currency
                    ),
                    distance_unit=distance_unit,
                ),
            )
        )
    return tuple(vehicles)


def _build_deliveries(
    deliveries_data: list[object],
    *,
    capacity_dimension: CapacityDimension,
    capacity_unit: str,
    all_mandatory_flag: bool,
) -> tuple[tuple[Delivery, ...], frozenset[str]]:
    deliveries: list[Delivery] = []
    mandatory_ids: set[str] = set()

    for idx, item in enumerate(deliveries_data):
        ctx = f"deliveries[{idx}]"
        entry = _require_mapping(item, ctx)
        delivery_id = _require_non_empty_str(entry, "id", ctx)
        demand_val = _require_numeric_decimal(entry, "demand", ctx)
        is_mandatory = _require_bool(entry, "is_mandatory", ctx)

        delivery = Delivery(
            delivery_id=delivery_id,
            demand=Quantity(
                value=demand_val,
                unit=capacity_unit,
                dimension=capacity_dimension,
            ),
        )
        deliveries.append(delivery)
        if is_mandatory:
            mandatory_ids.add(delivery.delivery_id)

    actual_all_mandatory = bool(deliveries) and len(mandatory_ids) == len(deliveries)
    if deliveries and all_mandatory_flag != actual_all_mandatory:
        raise BenchmarkLoadError(
            "metadata.all_deliveries_mandatory does not match "
            "deliveries[*].is_mandatory."
        )

    return tuple(deliveries), frozenset(mandatory_ids)


def _build_and_validate_travel_matrix(
    matrix_data: Mapping[str, object],
    *,
    expected_distance_unit: str,
) -> TravelMatrix:
    directed = _require_bool(matrix_data, "directed", "travel_matrix")
    if not directed:
        raise BenchmarkLoadError("travel_matrix.directed must be true.")

    declared_asymmetric = _require_bool(matrix_data, "asymmetric", "travel_matrix")
    matrix_unit = _require_non_empty_str(
        matrix_data, "distance_unit", "travel_matrix"
    ).lower()
    if matrix_unit != expected_distance_unit:
        raise BenchmarkLoadError(
            f"travel_matrix.distance_unit ({matrix_unit!r}) does not match "
            f"units.distance_unit ({expected_distance_unit!r})."
        )

    location_order_raw = _require_list(
        _require_field(matrix_data, "location_order", "travel_matrix"),
        "travel_matrix.location_order",
    )
    location_ids = [
        _require_str_value(loc, f"travel_matrix.location_order[{idx}]")
        for idx, loc in enumerate(location_order_raw)
    ]

    distances_raw = _require_list(
        _require_field(matrix_data, "distances", "travel_matrix"),
        "travel_matrix.distances",
    )
    distances: list[list[Decimal]] = []
    for row_idx, row_obj in enumerate(distances_raw):
        row_list = _require_list(row_obj, f"travel_matrix.distances[{row_idx}]")
        row_decimals = [
            _parse_numeric_decimal_value(
                cell, f"travel_matrix.distances[{row_idx}][{col_idx}]"
            )
            for col_idx, cell in enumerate(row_list)
        ]
        distances.append(row_decimals)

    matrix = TravelMatrix.from_sequences(
        location_ids=location_ids,
        distances=distances,
        distance_unit=matrix_unit,
    )

    _validate_asymmetry(matrix_data, matrix, declared_asymmetric=declared_asymmetric)
    return matrix


def _validate_asymmetry(
    matrix_data: Mapping[str, object],
    matrix: TravelMatrix,
    *,
    declared_asymmetric: bool,
) -> None:
    actual_asymmetric_pairs: set[frozenset[str]] = set()
    ids = matrix.location_ids
    for i, origin in enumerate(ids):
        for j in range(i + 1, len(ids)):
            destination = ids[j]
            if matrix.distance_between(origin, destination) != matrix.distance_between(
                destination, origin
            ):
                actual_asymmetric_pairs.add(frozenset({origin, destination}))

    actual_is_asymmetric = bool(actual_asymmetric_pairs)
    if declared_asymmetric != actual_is_asymmetric:
        raise BenchmarkLoadError(
            f"travel_matrix.asymmetric ({declared_asymmetric}) does not match "
            f"effective matrix asymmetry ({actual_is_asymmetric})."
        )

    raw_pairs = _require_list(
        _require_field(matrix_data, "asymmetric_pairs", "travel_matrix"),
        "travel_matrix.asymmetric_pairs",
    )
    declared_pairs: set[frozenset[str]] = set()
    for idx, item in enumerate(raw_pairs):
        ctx = f"travel_matrix.asymmetric_pairs[{idx}]"
        entry = _require_mapping(item, ctx)
        origin = _require_non_empty_str(entry, "origin", ctx)
        destination = _require_non_empty_str(entry, "destination", ctx)
        forward = _require_numeric_decimal(entry, "forward_distance", ctx)
        reverse = _require_numeric_decimal(entry, "reverse_distance", ctx)

        if origin == destination:
            raise BenchmarkLoadError(
                f"{ctx} origin and destination must be distinct ({origin!r})."
            )
        if not matrix.contains_location(origin) or not matrix.contains_location(
            destination
        ):
            raise BenchmarkLoadError(
                f"{ctx} references unknown location(s): ({origin!r}, {destination!r})."
            )

        actual_forward = matrix.distance_between(origin, destination)
        actual_reverse = matrix.distance_between(destination, origin)
        if actual_forward != forward or actual_reverse != reverse:
            raise BenchmarkLoadError(
                f"{ctx} distances ({forward}, {reverse}) do not match matrix values "
                f"({actual_forward}, {actual_reverse})."
            )
        if forward == reverse:
            raise BenchmarkLoadError(
                f"{ctx} declares symmetric distances ({forward} == {reverse})."
            )

        pair_key = frozenset({origin, destination})
        if pair_key in declared_pairs:
            raise BenchmarkLoadError(
                f"{ctx} duplicates asymmetric pair ({origin!r}, {destination!r})."
            )
        declared_pairs.add(pair_key)

    if declared_pairs != actual_asymmetric_pairs:
        raise BenchmarkLoadError(
            "travel_matrix.asymmetric_pairs does not match the actual asymmetric "
            "pairs in travel_matrix.distances."
        )


def _validate_summary(summary_data: Mapping[str, object], problem: HVRPProblem) -> None:
    declared_deliveries = _require_int(summary_data, "total_deliveries", "summary")
    declared_demand = _require_numeric_decimal(summary_data, "total_demand", "summary")
    declared_vehicles = _require_int(summary_data, "total_vehicles", "summary")
    declared_capacity = _require_numeric_decimal(
        summary_data, "total_available_capacity", "summary"
    )

    if declared_deliveries != len(problem.deliveries):
        raise BenchmarkLoadError(
            f"summary.total_deliveries ({declared_deliveries}) does not match "
            f"loaded delivery count ({len(problem.deliveries)})."
        )
    if declared_demand != problem.total_demand:
        raise BenchmarkLoadError(
            f"summary.total_demand ({declared_demand}) does not match "
            f"recalculated total_demand ({problem.total_demand})."
        )
    if declared_vehicles != len(problem.vehicles):
        raise BenchmarkLoadError(
            f"summary.total_vehicles ({declared_vehicles}) does not match "
            f"loaded vehicle count ({len(problem.vehicles)})."
        )
    if declared_capacity != problem.total_available_capacity:
        raise BenchmarkLoadError(
            f"summary.total_available_capacity ({declared_capacity}) does not match "
            f"recalculated value ({problem.total_available_capacity})."
        )


def _build_reference_route(
    raw_item: object,
    *,
    currency: str,
    context: str,
    require_explicit_depots: bool,
) -> ReferenceRoute:
    entry = _require_mapping(raw_item, context)
    stops_raw = _require_list(
        _require_field(entry, "stops", context), f"{context}.stops"
    )
    seq_raw = _require_list(
        _require_field(entry, "sequence", context), f"{context}.sequence"
    )
    stops = tuple(
        _require_str_value(s, f"{context}.stops[{i}]") for i, s in enumerate(stops_raw)
    )
    sequence = tuple(
        _require_str_value(s, f"{context}.sequence[{i}]") for i, s in enumerate(seq_raw)
    )
    if not stops:
        raise BenchmarkLoadError(f"{context}.stops must contain at least one delivery.")
    if len(sequence) < 2:
        raise BenchmarkLoadError(
            f"{context}.sequence must contain at least origin and destination depot."
        )

    if require_explicit_depots or "origin_depot_id" in entry:
        origin_depot_id = _require_non_empty_str(entry, "origin_depot_id", context)
    else:
        origin_depot_id = sequence[0]

    if require_explicit_depots or "destination_depot_id" in entry:
        destination_depot_id = _require_non_empty_str(
            entry, "destination_depot_id", context
        )
    else:
        destination_depot_id = sequence[-1]

    if origin_depot_id != destination_depot_id:
        raise BenchmarkLoadError(
            f"{context} origin_depot_id ({origin_depot_id!r}) must match "
            f"destination_depot_id ({destination_depot_id!r}) in single-depot HVRP."
        )

    expected_sequence = (origin_depot_id, *stops, destination_depot_id)
    if sequence != expected_sequence:
        raise BenchmarkLoadError(
            f"{context}.sequence ({list(sequence)}) does not match "
            f"expected route structure ({list(expected_sequence)})."
        )

    load = _require_non_negative_decimal(entry, "load", context)
    distance = _require_non_negative_decimal(entry, "distance", context)

    fixed_cost = Money(
        amount=_require_decimal_str(entry, "fixed_cost", context), currency=currency
    )
    variable_cost = Money(
        amount=_require_decimal_str(entry, "variable_cost", context),
        currency=currency,
    )
    total_cost = Money(
        amount=_require_decimal_str(entry, "total_cost", context), currency=currency
    )
    if fixed_cost.amount + variable_cost.amount != total_cost.amount:
        raise BenchmarkLoadError(
            f"{context} fixed_cost ({fixed_cost.amount}) + "
            f"variable_cost ({variable_cost.amount}) does not equal "
            f"total_cost ({total_cost.amount})."
        )

    note: str | None = None
    if "note" in entry and entry["note"] is not None:
        note = _require_str_value(entry["note"], f"{context}.note")

    return ReferenceRoute(
        vehicle_id=_require_non_empty_str(entry, "vehicle_id", context),
        origin_depot_id=origin_depot_id,
        destination_depot_id=destination_depot_id,
        stops=stops,
        sequence=sequence,
        load=load,
        distance=distance,
        fixed_cost=fixed_cost,
        variable_cost=variable_cost,
        total_cost=total_cost,
        note=note,
    )


def _build_known_limitations(limits_data: Mapping[str, object]) -> BenchmarkLimitations:
    violations_raw = _require_list(
        _require_field(
            limits_data, "triangle_inequality_violations", "known_limitations"
        ),
        "known_limitations.triangle_inequality_violations",
    )
    violations: list[TriangleInequalityViolation] = []
    for idx, item in enumerate(violations_raw):
        ctx = f"known_limitations.triangle_inequality_violations[{idx}]"
        entry = _require_mapping(item, ctx)
        via_raw = _require_list(_require_field(entry, "via", ctx), f"{ctx}.via")
        via = tuple(
            _require_str_value(node, f"{ctx}.via[{i}]")
            for i, node in enumerate(via_raw)
        )
        if not via:
            raise BenchmarkLoadError(
                f"{ctx}.via must contain at least one intermediate location."
            )
        violations.append(
            TriangleInequalityViolation(
                origin=_require_non_empty_str(entry, "origin", ctx),
                destination=_require_non_empty_str(entry, "destination", ctx),
                direct_distance=_require_non_negative_decimal(
                    entry, "direct_distance", ctx
                ),
                via=via,
                indirect_distance=_require_non_negative_decimal(
                    entry, "indirect_distance", ctx
                ),
            )
        )

    notes_raw = _require_list(
        _require_field(limits_data, "notes", "known_limitations"),
        "known_limitations.notes",
    )
    notes = tuple(
        _require_str_value(n, f"known_limitations.notes[{i}]")
        for i, n in enumerate(notes_raw)
    )

    return BenchmarkLimitations(
        is_synthetic=_require_bool(limits_data, "is_synthetic", "known_limitations"),
        realistic_road_network=_require_bool(
            limits_data, "realistic_road_network", "known_limitations"
        ),
        triangle_inequality_violations=tuple(violations),
        notes=notes,
    )


def _require_field(
    mapping: Mapping[str, object], key: str, context: str
) -> object:
    if key not in mapping:
        raise BenchmarkLoadError(f"Missing required field '{context}.{key}'.")
    return mapping[key]


def _require_mapping(value: object, context: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise BenchmarkLoadError(f"{context} must be a JSON object.")
    raw_dict = cast(dict[object, object], value)
    result: dict[str, object] = {}
    for key, item in raw_dict.items():
        if not isinstance(key, str):
            raise BenchmarkLoadError(f"{context} keys must be strings.")
        result[key] = item
    return result


def _require_list(value: object, context: str) -> list[object]:
    if not isinstance(value, list):
        raise BenchmarkLoadError(f"{context} must be a JSON array.")
    return list(cast(list[object], value))


def _require_str_value(value: object, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BenchmarkLoadError(f"{context} must be a non-empty string.")
    return value.strip()


def _require_non_empty_str(
    mapping: Mapping[str, object], key: str, context: str
) -> str:
    return _require_str_value(_require_field(mapping, key, context), f"{context}.{key}")


def _require_bool(mapping: Mapping[str, object], key: str, context: str) -> bool:
    value = _require_field(mapping, key, context)
    if not isinstance(value, bool):
        raise BenchmarkLoadError(f"'{context}.{key}' must be a boolean.")
    return value


def _require_int(mapping: Mapping[str, object], key: str, context: str) -> int:
    value = _require_field(mapping, key, context)
    if isinstance(value, bool) or not isinstance(value, int):
        raise BenchmarkLoadError(f"'{context}.{key}' must be an integer.")
    return value


def _parse_numeric_decimal_value(value: object, context: str) -> Decimal:
    if isinstance(value, bool):
        raise BenchmarkLoadError(f"{context} must be a numeric value, not a boolean.")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise BenchmarkLoadError(f"{context} must be a finite Decimal.")
        return value
    raise BenchmarkLoadError(f"{context} must be a JSON number (int or decimal).")


def _require_numeric_decimal(
    mapping: Mapping[str, object], key: str, context: str
) -> Decimal:
    return _parse_numeric_decimal_value(
        _require_field(mapping, key, context), f"{context}.{key}"
    )


def _require_non_negative_decimal(
    mapping: Mapping[str, object], key: str, context: str
) -> Decimal:
    value = _require_numeric_decimal(mapping, key, context)
    if value < Decimal(0):
        raise BenchmarkLoadError(f"'{context}.{key}' must be non-negative (>= 0).")
    return value


def _require_decimal_str(
    mapping: Mapping[str, object], key: str, context: str
) -> Decimal:
    raw = _require_field(mapping, key, context)
    if not isinstance(raw, str) or not raw.strip():
        raise BenchmarkLoadError(f"'{context}.{key}' must be a decimal string.")
    try:
        parsed = Decimal(raw.strip())
    except InvalidOperation as exc:
        raise BenchmarkLoadError(
            f"'{context}.{key}' is not a valid decimal string: {raw!r}."
        ) from exc
    if not parsed.is_finite():
        raise BenchmarkLoadError(f"'{context}.{key}' must be a finite decimal string.")
    return parsed