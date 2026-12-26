from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.domain.exceptions import DomainValidationError
from app.optimization.contracts import HVRPProblem
from app.optimization.exceptions import SolverExecutionError

SAFE_INT64_MAX = 10**15
_MAX_SAFE_POWER_OF_TEN = 15
_MAX_FINAL_SIGNIFICANT_DIGITS = 16
_MAX_FACTOR_SIGNIFICANT_DIGITS = 64


@dataclass(frozen=True, slots=True)
class _CanonicalExactDecimal:
    """Exact non-negative value coeff * 10**exponent without Decimal context use.

    Invariants:
    - coeff >= 0
    - if coeff == 0, exponent == 0
    - if coeff > 0, coeff % 10 != 0 (all trailing powers of 10 live in exponent)
    """

    coeff: int
    exponent: int


_ZERO_EXACT = _CanonicalExactDecimal(coeff=0, exponent=0)


@dataclass(frozen=True, slots=True)
class ScaledHVRPData:
    """Exact integer representation of an HVRPProblem for OR-Tools RoutingModel."""

    node_ids: tuple[str, ...]
    capacity_scale: int
    cost_scale: int
    demands: tuple[int, ...]
    vehicle_capacities: tuple[int, ...]
    fixed_costs: tuple[int, ...]
    arc_costs: tuple[tuple[tuple[int, ...], ...], ...]
    optional_penalties: tuple[tuple[int, int], ...]
    total_scaled_demand: int
    objective_upper_bound: int


def _ensure_problem(value: object) -> HVRPProblem:
    if not isinstance(value, HVRPProblem):
        raise DomainValidationError("problem must be an HVRPProblem instance.")
    return value


def _to_canonical_exact(
    value: object,
    field_name: str,
    *,
    max_significant_digits: int = _MAX_FINAL_SIGNIFICANT_DIGITS,
) -> _CanonicalExactDecimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise SolverExecutionError(
            f"{field_name} must be a finite Decimal for OR-Tools integer scaling."
        )

    dec_tuple = value.as_tuple()
    exponent = dec_tuple.exponent
    if not isinstance(exponent, int):
        raise SolverExecutionError(
            f"{field_name} must have an integer exponent for OR-Tools integer scaling."
        )

    digits = dec_tuple.digits
    start = 0
    end = len(digits)
    while start < end and digits[start] == 0:
        start += 1
    if start == end:
        return _ZERO_EXACT

    if dec_tuple.sign != 0:
        raise SolverExecutionError(
            f"{field_name} must be non-negative for OR-Tools integer scaling."
        )

    while end > start and digits[end - 1] == 0:
        end -= 1
        exponent += 1

    sig_digits = end - start
    if sig_digits > max_significant_digits:
        raise SolverExecutionError(
            f"{field_name} has {sig_digits} significant digits and cannot be "
            f"represented safely within SAFE_INT64_MAX ({SAFE_INT64_MAX})."
        )

    coeff = 0
    for digit in digits[start:end]:
        coeff = coeff * 10 + digit

    return _CanonicalExactDecimal(coeff=coeff, exponent=exponent)


def _multiply_canonical(
    left: _CanonicalExactDecimal,
    right: _CanonicalExactDecimal,
) -> _CanonicalExactDecimal:
    if left.coeff == 0 or right.coeff == 0:
        return _ZERO_EXACT

    coeff = left.coeff * right.coeff
    exponent = left.exponent + right.exponent
    while coeff % 10 == 0:
        coeff //= 10
        exponent += 1
    return _CanonicalExactDecimal(coeff=coeff, exponent=exponent)


def _required_decimal_places(value: _CanonicalExactDecimal) -> int:
    if value.coeff == 0 or value.exponent >= 0:
        return 0
    return -value.exponent


def _scale_exact_to_int(
    value: _CanonicalExactDecimal,
    target_scale: int,
    field_name: str,
) -> int:
    if value.coeff == 0:
        return 0

    power = value.exponent + target_scale
    if power < 0:
        raise SolverExecutionError(
            f"Internal scaling error for {field_name}: target_scale={target_scale} "
            f"cannot represent exponent {value.exponent} exactly."
        )

    if value.coeff > SAFE_INT64_MAX:
        raise SolverExecutionError(
            f"{field_name} exceeds SAFE_INT64_MAX ({SAFE_INT64_MAX}) before scaling."
        )

    if power > _MAX_SAFE_POWER_OF_TEN:
        raise SolverExecutionError(
            f"{field_name} exceeds SAFE_INT64_MAX ({SAFE_INT64_MAX}) under "
            f"target scale 10^{target_scale}."
        )

    # Check decimal order of magnitude before computing coeff * (10**power)
    if len(str(value.coeff)) - 1 + power > _MAX_SAFE_POWER_OF_TEN:
        raise SolverExecutionError(
            f"{field_name} exceeds SAFE_INT64_MAX ({SAFE_INT64_MAX}) under "
            f"target scale 10^{target_scale}."
        )

    scaled = value.coeff * (10**power)
    if scaled > SAFE_INT64_MAX:
        raise SolverExecutionError(
            f"{field_name} scaled value ({scaled}) exceeds SAFE_INT64_MAX "
            f"({SAFE_INT64_MAX})."
        )
    return scaled


def _checked_add(total: int, delta: int, field_name: str) -> int:
    if delta < 0 or delta > SAFE_INT64_MAX or total > SAFE_INT64_MAX - delta:
        raise SolverExecutionError(
            f"Accumulated {field_name} exceeds SAFE_INT64_MAX ({SAFE_INT64_MAX})."
        )
    return total + delta


def scale_hvrp_problem(problem: HVRPProblem) -> ScaledHVRPData:
    """Convert HVRPProblem capacities and costs into exact safe int64 values.

    Uses Decimal.as_tuple() and pure integer arithmetic exclusively, making the
    conversion independent of Python's ambient Decimal context and checking all
    individual values and accumulation upper bounds against SAFE_INT64_MAX.
    """
    validated_problem = _ensure_problem(problem)

    node_ids = (
        validated_problem.depot.depot_id,
        *(delivery.delivery_id for delivery in validated_problem.deliveries),
    )
    num_nodes = len(node_ids)

    # 1. Exact capacity scaling (independent from monetary scaling)
    exact_demands = tuple(
        _to_canonical_exact(
            delivery.demand.value, f"delivery {delivery.delivery_id!r} demand"
        )
        for delivery in validated_problem.deliveries
    )
    exact_capacities = tuple(
        _to_canonical_exact(
            vehicle.capacity.value, f"vehicle {vehicle.vehicle_id!r} capacity"
        )
        for vehicle in validated_problem.vehicles
    )

    capacity_scale = 0
    for item in (*exact_demands, *exact_capacities):
        capacity_scale = max(capacity_scale, _required_decimal_places(item))

    scaled_demands_list = [0]
    total_scaled_demand = 0
    for delivery, exact_demand in zip(
        validated_problem.deliveries, exact_demands, strict=True
    ):
        scaled_q = _scale_exact_to_int(
            exact_demand,
            capacity_scale,
            f"delivery {delivery.delivery_id!r} demand",
        )
        scaled_demands_list.append(scaled_q)
        total_scaled_demand = _checked_add(
            total_scaled_demand,
            scaled_q,
            "total scaled demand",
        )

    scaled_capacities = tuple(
        _scale_exact_to_int(
            exact_cap,
            capacity_scale,
            f"vehicle {vehicle.vehicle_id!r} capacity",
        )
        for vehicle, exact_cap in zip(
            validated_problem.vehicles, exact_capacities, strict=True
        )
    )

    # 2. Exact monetary scaling shared across fixed costs, arc costs, and penalties
    exact_fixed_costs: list[_CanonicalExactDecimal] = []
    exact_rates: list[_CanonicalExactDecimal] = []
    cost_scale = 0

    for vehicle in validated_problem.vehicles:
        exact_fixed = _to_canonical_exact(
            vehicle.cost_profile.fixed_cost.amount,
            f"vehicle {vehicle.vehicle_id!r} fixed_cost",
        )
        exact_fixed_costs.append(exact_fixed)
        cost_scale = max(cost_scale, _required_decimal_places(exact_fixed))

        exact_rate = _to_canonical_exact(
            vehicle.cost_profile.variable_cost_per_distance.amount,
            f"vehicle {vehicle.vehicle_id!r} variable_cost_per_distance",
            max_significant_digits=_MAX_FACTOR_SIGNIFICANT_DIGITS,
        )
        exact_rates.append(exact_rate)

    # Only convert TravelMatrix distances when at least one vehicle has rate > 0.
    exact_distances: tuple[tuple[_CanonicalExactDecimal, ...], ...] | None = None
    if any(rate.coeff > 0 for rate in exact_rates):
        exact_distances = tuple(
            tuple(
                _to_canonical_exact(
                    validated_problem.travel_matrix.distance_between(
                        origin_id, dest_id
                    ),
                    f"distance({origin_id!r}, {dest_id!r})",
                    max_significant_digits=_MAX_FACTOR_SIGNIFICANT_DIGITS,
                )
                for dest_id in node_ids
            )
            for origin_id in node_ids
        )

    zero_arc_matrix = ((_ZERO_EXACT,) * num_nodes,) * num_nodes
    exact_arc_costs: list[tuple[tuple[_CanonicalExactDecimal, ...], ...]] = []
    for exact_rate in exact_rates:
        if exact_rate.coeff == 0 or exact_distances is None:
            exact_arc_costs.append(zero_arc_matrix)
            continue

        vehicle_matrix: list[tuple[_CanonicalExactDecimal, ...]] = []
        for row_idx in range(num_nodes):
            row_values: list[_CanonicalExactDecimal] = []
            for col_idx in range(num_nodes):
                exact_arc = _multiply_canonical(
                    exact_rate,
                    exact_distances[row_idx][col_idx],
                )
                row_values.append(exact_arc)
                cost_scale = max(cost_scale, _required_decimal_places(exact_arc))
            vehicle_matrix.append(tuple(row_values))
        exact_arc_costs.append(tuple(vehicle_matrix))

    exact_optional_penalties: list[tuple[int, str, _CanonicalExactDecimal]] = []
    for node_idx, delivery in enumerate(validated_problem.deliveries, start=1):
        if delivery.delivery_id not in validated_problem.mandatory_delivery_ids:
            exact_penalty = _to_canonical_exact(
                validated_problem.penalties[delivery.delivery_id].amount,
                f"optional delivery {delivery.delivery_id!r} penalty",
            )
            exact_optional_penalties.append(
                (node_idx, delivery.delivery_id, exact_penalty)
            )
            cost_scale = max(cost_scale, _required_decimal_places(exact_penalty))

    # Scale all monetary terms under the unified cost_scale and compute objective UB
    objective_upper_bound = 0

    scaled_fixed_list: list[int] = []
    for vehicle, exact_fixed in zip(
        validated_problem.vehicles, exact_fixed_costs, strict=True
    ):
        scaled_fixed = _scale_exact_to_int(
            exact_fixed,
            cost_scale,
            f"vehicle {vehicle.vehicle_id!r} fixed_cost",
        )
        scaled_fixed_list.append(scaled_fixed)
        objective_upper_bound = _checked_add(
            objective_upper_bound,
            scaled_fixed,
            "objective upper bound (fixed costs)",
        )

    scaled_penalties_list: list[tuple[int, int]] = []
    for node_idx, delivery_id, exact_penalty in exact_optional_penalties:
        scaled_penalty = _scale_exact_to_int(
            exact_penalty,
            cost_scale,
            f"optional delivery {delivery_id!r} penalty",
        )
        scaled_penalties_list.append((node_idx, scaled_penalty))
        objective_upper_bound = _checked_add(
            objective_upper_bound,
            scaled_penalty,
            "objective upper bound (penalties)",
        )

    scaled_arc_matrices: list[tuple[tuple[int, ...], ...]] = []
    for vehicle, vehicle_exact_matrix in zip(
        validated_problem.vehicles, exact_arc_costs, strict=True
    ):
        scaled_rows: list[tuple[int, ...]] = []
        for row_idx in range(num_nodes):
            scaled_row: list[int] = []
            for col_idx in range(num_nodes):
                scaled_arc = _scale_exact_to_int(
                    vehicle_exact_matrix[row_idx][col_idx],
                    cost_scale,
                    f"arc_cost({vehicle.vehicle_id!r}, {node_ids[row_idx]!r}, "
                    f"{node_ids[col_idx]!r})",
                )
                scaled_row.append(scaled_arc)
            scaled_rows.append(tuple(scaled_row))
        scaled_arc_matrices.append(tuple(scaled_rows))

    # Tight valid upper bound over all possible traversed arcs:
    # 1) Depot departures: at most 1 per vehicle k -> max_{j in N} w_{0jk}
    for v_idx in range(len(validated_problem.vehicles)):
        max_depot_out = max(
            scaled_arc_matrices[v_idx][0][dest_idx] for dest_idx in range(1, num_nodes)
        )
        objective_upper_bound = _checked_add(
            objective_upper_bound,
            max_depot_out,
            "objective upper bound (depot departure arcs)",
        )

    # 2) Delivery departures (including returns to depot 0):
    # at most 1 per delivery i -> max_{k in K, j != i} w_{ijk}
    if validated_problem.vehicles:
        for origin_idx in range(1, num_nodes):
            max_delivery_out = 0
            for v_idx in range(len(validated_problem.vehicles)):
                for dest_idx in range(num_nodes):
                    if dest_idx == origin_idx:
                        continue
                    arc_val = scaled_arc_matrices[v_idx][origin_idx][dest_idx]
                    max_delivery_out = max(max_delivery_out, arc_val)
            objective_upper_bound = _checked_add(
                objective_upper_bound,
                max_delivery_out,
                "objective upper bound (delivery outgoing arcs)",
            )

    return ScaledHVRPData(
        node_ids=node_ids,
        capacity_scale=capacity_scale,
        cost_scale=cost_scale,
        demands=tuple(scaled_demands_list),
        vehicle_capacities=scaled_capacities,
        fixed_costs=tuple(scaled_fixed_list),
        arc_costs=tuple(scaled_arc_matrices),
        optional_penalties=tuple(scaled_penalties_list),
        total_scaled_demand=total_scaled_demand,
        objective_upper_bound=objective_upper_bound,
    )
