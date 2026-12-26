from __future__ import annotations

from collections import Counter
from decimal import Decimal

from app.domain.entities.delivery import Delivery
from app.domain.entities.vehicle import Vehicle
from app.domain.exact_decimal import exact_add
from app.domain.exceptions import DomainValidationError
from app.domain.services.cost_calculator import OperationalCostCalculator
from app.domain.value_objects.result import (
    OptimizationResult,
    Route,
    ValidationReport,
    ValidationViolation,
)
from app.optimization.contracts import HVRPProblem


def _ensure_problem(value: object) -> HVRPProblem:
    if not isinstance(value, HVRPProblem):
        raise DomainValidationError("problem must be an HVRPProblem instance.")
    return value


def _ensure_result(value: object) -> OptimizationResult:
    if not isinstance(value, OptimizationResult):
        raise DomainValidationError("result must be an OptimizationResult instance.")
    return value


def _ensure_optional_cost_calculator(
    value: object,
) -> OperationalCostCalculator | None:
    if value is None:
        return None
    if not isinstance(value, OperationalCostCalculator):
        raise DomainValidationError(
            "cost_calculator, when provided, must be an OperationalCostCalculator "
            "instance."
        )
    return value


class SolutionValidator:
    """Independent Gate 3 validator for candidate HVRP optimization results.

    Verifies structural, operational, distance, and financial consistency
    directly against HVRPProblem without depending on any solver library.
    """

    def __init__(
        self,
        cost_calculator: OperationalCostCalculator | None = None,
    ) -> None:
        validated_calculator = _ensure_optional_cost_calculator(cost_calculator)
        self._cost_calculator = (
            OperationalCostCalculator()
            if validated_calculator is None
            else validated_calculator
        )

    def validate(
        self,
        problem: HVRPProblem,
        result: OptimizationResult,
    ) -> ValidationReport:
        """Validate a candidate OptimizationResult against HVRPProblem."""
        validated_problem = _ensure_problem(problem)
        validated_result = _ensure_result(result)
        violations: list[ValidationViolation] = []

        if not validated_result.status.is_feasible_outcome:
            violations.append(
                ValidationViolation(
                    code="NON_FEASIBLE_STATUS",
                    message=(
                        f"Result status {validated_result.status.value!r} cannot be "
                        "validated as a feasible route plan."
                    ),
                    context={"status": validated_result.status.value},
                )
            )
            return ValidationReport.invalid(violations)

        vehicles_by_id = {v.vehicle_id: v for v in validated_problem.vehicles}
        deliveries_by_id = {d.delivery_id: d for d in validated_problem.deliveries}

        served_counts: Counter[str] = Counter()
        seen_vehicles: set[str] = set()
        duplicate_vehicle_ids = {
            vehicle_id
            for vehicle_id, count in Counter(
                route.vehicle_id for route in validated_result.routes
            ).items()
            if count > 1
        }
        expected_plan_distance = Decimal(0)
        expected_plan_load = Decimal(0)
        all_routes_computable = True

        for route in validated_result.routes:
            route_distance, route_load, route_computable = self._validate_route(
                problem=validated_problem,
                route=route,
                vehicles_by_id=vehicles_by_id,
                deliveries_by_id=deliveries_by_id,
                seen_vehicles=seen_vehicles,
                duplicate_vehicle_ids=duplicate_vehicle_ids,
                served_counts=served_counts,
                violations=violations,
            )
            if route_computable:
                expected_plan_distance = exact_add(
                    expected_plan_distance, route_distance
                )
                expected_plan_load = exact_add(expected_plan_load, route_load)
            else:
                all_routes_computable = False

        unserved_counts, all_unserved_priceable = self._validate_unserved_deliveries(
            problem=validated_problem,
            result=validated_result,
            deliveries_by_id=deliveries_by_id,
            violations=violations,
        )

        self._validate_delivery_partition(
            problem=validated_problem,
            served_counts=served_counts,
            unserved_counts=unserved_counts,
            violations=violations,
        )

        self._validate_plan_aggregates(
            problem=validated_problem,
            result=validated_result,
            expected_plan_distance=expected_plan_distance,
            expected_plan_load=expected_plan_load,
            all_routes_computable=all_routes_computable,
            all_unserved_priceable=all_unserved_priceable,
            violations=violations,
        )

        if violations:
            return ValidationReport.invalid(violations)
        return ValidationReport.valid()

    def _validate_route(
        self,
        *,
        problem: HVRPProblem,
        route: Route,
        vehicles_by_id: dict[str, Vehicle],
        deliveries_by_id: dict[str, Delivery],
        seen_vehicles: set[str],
        duplicate_vehicle_ids: set[str],
        served_counts: Counter[str],
        violations: list[ValidationViolation],
    ) -> tuple[Decimal, Decimal, bool]:
        vehicle = vehicles_by_id.get(route.vehicle_id)
        route_computable = route.vehicle_id not in duplicate_vehicle_ids

        if vehicle is None:
            route_computable = False
            violations.append(
                ValidationViolation(
                    code="UNKNOWN_VEHICLE",
                    message=f"Route references unknown vehicle {route.vehicle_id!r}.",
                    context={"vehicle_id": route.vehicle_id},
                )
            )
        elif route.vehicle_id in seen_vehicles:
            violations.append(
                ValidationViolation(
                    code="DUPLICATE_VEHICLE_ROUTE",
                    message=(
                        f"Vehicle {route.vehicle_id!r} appears in more than one route."
                    ),
                    context={"vehicle_id": route.vehicle_id},
                )
            )
        else:
            seen_vehicles.add(route.vehicle_id)

        depot_id = problem.depot.depot_id
        valid_origin = route.origin_depot_id == depot_id
        if not valid_origin:
            route_computable = False
            violations.append(
                ValidationViolation(
                    code="INVALID_ORIGIN_DEPOT",
                    message=(
                        f"Route for vehicle {route.vehicle_id!r} starts at "
                        f"{route.origin_depot_id!r}, expected depot {depot_id!r}."
                    ),
                    context={
                        "vehicle_id": route.vehicle_id,
                        "expected_depot_id": depot_id,
                        "actual_depot_id": route.origin_depot_id,
                    },
                )
            )

        valid_destination = True
        if route.destination_depot_id is None:
            valid_destination = False
            route_computable = False
            violations.append(
                ValidationViolation(
                    code="ROUTE_MISSING_DEPOT_RETURN",
                    message=(
                        f"Route for vehicle {route.vehicle_id!r} does not return "
                        f"to depot {depot_id!r}."
                    ),
                    context={
                        "vehicle_id": route.vehicle_id,
                        "expected_depot_id": depot_id,
                    },
                )
            )
        elif route.destination_depot_id != depot_id:
            valid_destination = False
            route_computable = False
            violations.append(
                ValidationViolation(
                    code="INVALID_DESTINATION_DEPOT",
                    message=(
                        f"Route for vehicle {route.vehicle_id!r} ends at "
                        f"{route.destination_depot_id!r}, expected depot {depot_id!r}."
                    ),
                    context={
                        "vehicle_id": route.vehicle_id,
                        "expected_depot_id": depot_id,
                        "actual_depot_id": route.destination_depot_id,
                    },
                )
            )

        if not route.stops:
            violations.append(
                ValidationViolation(
                    code="EMPTY_ROUTE",
                    message=(
                        f"Route for vehicle {route.vehicle_id!r} contains no stops."
                    ),
                    context={"vehicle_id": route.vehicle_id},
                )
            )
            return (Decimal(0), Decimal(0), False)

        running_load = Decimal(0)
        running_distance = Decimal(0)
        prev_location = depot_id
        all_stops_known = True

        for expected_order, stop in enumerate(route.stops, start=1):
            if stop.sequence_order != expected_order:
                violations.append(
                    ValidationViolation(
                        code="INVALID_STOP_SEQUENCE",
                        message=(
                            f"Stop {stop.delivery_id!r} on vehicle {route.vehicle_id!r} "
                            f"has sequence_order {stop.sequence_order}, "
                            f"expected {expected_order}."
                        ),
                        context={
                            "vehicle_id": route.vehicle_id,
                            "delivery_id": stop.delivery_id,
                            "expected_sequence_order": str(expected_order),
                            "actual_sequence_order": str(stop.sequence_order),
                        },
                    )
                )

            delivery = deliveries_by_id.get(stop.delivery_id)
            if delivery is None:
                all_stops_known = False
                route_computable = False
                violations.append(
                    ValidationViolation(
                        code="UNKNOWN_DELIVERY_IN_ROUTE",
                        message=(
                            f"Route for vehicle {route.vehicle_id!r} references "
                            f"unknown delivery {stop.delivery_id!r}."
                        ),
                        context={
                            "vehicle_id": route.vehicle_id,
                            "delivery_id": stop.delivery_id,
                        },
                    )
                )
                continue

            served_counts[stop.delivery_id] += 1

            expected_demand = delivery.demand.value
            if stop.demand != expected_demand:
                violations.append(
                    ValidationViolation(
                        code="STOP_DEMAND_MISMATCH",
                        message=(
                            f"Stop {stop.delivery_id!r} declares demand {stop.demand}, "
                            f"expected {expected_demand}."
                        ),
                        context={
                            "vehicle_id": route.vehicle_id,
                            "delivery_id": stop.delivery_id,
                            "expected_demand": str(expected_demand),
                            "actual_demand": str(stop.demand),
                        },
                    )
                )

            running_load = exact_add(running_load, expected_demand)
            if stop.cumulative_load != running_load:
                violations.append(
                    ValidationViolation(
                        code="CUMULATIVE_LOAD_MISMATCH",
                        message=(
                            f"Stop {stop.delivery_id!r} on vehicle {route.vehicle_id!r} "
                            f"declares cumulative_load {stop.cumulative_load}, "
                            f"expected {running_load}."
                        ),
                        context={
                            "vehicle_id": route.vehicle_id,
                            "delivery_id": stop.delivery_id,
                            "expected_cumulative_load": str(running_load),
                            "actual_cumulative_load": str(stop.cumulative_load),
                        },
                    )
                )

            if valid_origin and all_stops_known:
                expected_leg = problem.travel_matrix.distance_between(
                    prev_location, stop.delivery_id
                )
                if stop.leg_distance != expected_leg:
                    violations.append(
                        ValidationViolation(
                            code="LEG_DISTANCE_MISMATCH",
                            message=(
                                f"Directed leg {prev_location!r} -> {stop.delivery_id!r} "
                                f"declares distance {stop.leg_distance}, "
                                f"expected {expected_leg}."
                            ),
                            context={
                                "vehicle_id": route.vehicle_id,
                                "origin": prev_location,
                                "destination": stop.delivery_id,
                                "expected_distance": str(expected_leg),
                                "actual_distance": str(stop.leg_distance),
                            },
                        )
                    )
                running_distance = exact_add(running_distance, expected_leg)
                prev_location = stop.delivery_id

        if not all_stops_known:
            return (Decimal(0), Decimal(0), False)

        if route.total_load != running_load:
            violations.append(
                ValidationViolation(
                    code="ROUTE_LOAD_MISMATCH",
                    message=(
                        f"Route for vehicle {route.vehicle_id!r} declares total_load "
                        f"{route.total_load}, expected {running_load}."
                    ),
                    context={
                        "vehicle_id": route.vehicle_id,
                        "expected_load": str(running_load),
                        "actual_load": str(route.total_load),
                    },
                )
            )

        if vehicle is not None and running_load > vehicle.capacity.value:
            violations.append(
                ValidationViolation(
                    code="VEHICLE_CAPACITY_EXCEEDED",
                    message=(
                        f"Vehicle {route.vehicle_id!r} load {running_load} exceeds "
                        f"capacity {vehicle.capacity.value}."
                    ),
                    context={
                        "vehicle_id": route.vehicle_id,
                        "actual_load": str(running_load),
                        "vehicle_capacity": str(vehicle.capacity.value),
                    },
                )
            )

        if not (valid_origin and valid_destination):
            return (Decimal(0), running_load, False)

        return_leg = problem.travel_matrix.distance_between(prev_location, depot_id)
        expected_total_distance = exact_add(running_distance, return_leg)
        if route.total_distance != expected_total_distance:
            violations.append(
                ValidationViolation(
                    code="ROUTE_DISTANCE_MISMATCH",
                    message=(
                        f"Route for vehicle {route.vehicle_id!r} declares "
                        f"total_distance {route.total_distance}, "
                        f"expected {expected_total_distance}."
                    ),
                    context={
                        "vehicle_id": route.vehicle_id,
                        "expected_distance": str(expected_total_distance),
                        "actual_distance": str(route.total_distance),
                    },
                )
            )

        if vehicle is not None:
            expected_route_cost = self._cost_calculator.calculate_route_cost(
                problem,
                vehicle.vehicle_id,
                route.delivery_ids,
            )
            if route.cost_breakdown != expected_route_cost:
                violations.append(
                    ValidationViolation(
                        code="ROUTE_COST_MISMATCH",
                        message=(
                            f"Route for vehicle {route.vehicle_id!r} declares "
                            f"total cost {route.cost_breakdown.total_cost.amount} "
                            f"{route.cost_breakdown.currency}, expected "
                            f"{expected_route_cost.total_cost.amount} "
                            f"{expected_route_cost.currency}."
                        ),
                        context={
                            "vehicle_id": route.vehicle_id,
                            "declared_fixed": str(
                                route.cost_breakdown.fixed_cost.amount
                            ),
                            "expected_fixed": str(
                                expected_route_cost.fixed_cost.amount
                            ),
                            "declared_variable": str(
                                route.cost_breakdown.variable_cost.amount
                            ),
                            "expected_variable": str(
                                expected_route_cost.variable_cost.amount
                            ),
                            "declared_total": str(
                                route.cost_breakdown.total_cost.amount
                            ),
                            "expected_total": str(
                                expected_route_cost.total_cost.amount
                            ),
                        },
                    )
                )

        return (expected_total_distance, running_load, route_computable)

    def _validate_unserved_deliveries(
        self,
        *,
        problem: HVRPProblem,
        result: OptimizationResult,
        deliveries_by_id: dict[str, Delivery],
        violations: list[ValidationViolation],
    ) -> tuple[Counter[str], bool]:
        unserved_counts: Counter[str] = Counter()
        all_priceable = True

        for item in result.unserved_deliveries:
            delivery = deliveries_by_id.get(item.delivery_id)
            if delivery is None:
                all_priceable = False
                violations.append(
                    ValidationViolation(
                        code="UNKNOWN_UNSERVED_DELIVERY",
                        message=(
                            f"Unserved record references unknown delivery "
                            f"{item.delivery_id!r}."
                        ),
                        context={"delivery_id": item.delivery_id},
                    )
                )
                continue

            unserved_counts[item.delivery_id] += 1
            if unserved_counts[item.delivery_id] > 1:
                all_priceable = False

            expected_demand = delivery.demand.value
            if item.demand != expected_demand:
                violations.append(
                    ValidationViolation(
                        code="UNSERVED_DEMAND_MISMATCH",
                        message=(
                            f"Unserved delivery {item.delivery_id!r} declares demand "
                            f"{item.demand}, expected {expected_demand}."
                        ),
                        context={
                            "delivery_id": item.delivery_id,
                            "expected_demand": str(expected_demand),
                            "actual_demand": str(item.demand),
                        },
                    )
                )

            if item.delivery_id in problem.mandatory_delivery_ids:
                all_priceable = False
                violations.append(
                    ValidationViolation(
                        code="MANDATORY_DELIVERY_UNSERVED",
                        message=(
                            f"Mandatory delivery {item.delivery_id!r} was left "
                            "unserved."
                        ),
                        context={"delivery_id": item.delivery_id},
                    )
                )
                continue

            expected_penalty = problem.penalties[item.delivery_id]
            if item.penalty != expected_penalty:
                actual_penalty_str = (
                    "None"
                    if item.penalty is None
                    else f"{item.penalty.amount} {item.penalty.currency}"
                )
                violations.append(
                    ValidationViolation(
                        code="UNSERVED_PENALTY_MISMATCH",
                        message=(
                            f"Optional unserved delivery {item.delivery_id!r} declares "
                            f"penalty {actual_penalty_str}, expected "
                            f"{expected_penalty.amount} {expected_penalty.currency}."
                        ),
                        context={
                            "delivery_id": item.delivery_id,
                            "expected_penalty": str(expected_penalty.amount),
                            "expected_currency": expected_penalty.currency,
                            "actual_penalty": actual_penalty_str,
                        },
                    )
                )

        return (unserved_counts, all_priceable)

    @staticmethod
    def _validate_delivery_partition(
        *,
        problem: HVRPProblem,
        served_counts: Counter[str],
        unserved_counts: Counter[str],
        violations: list[ValidationViolation],
    ) -> None:
        for delivery_id in sorted(served_counts):
            count = served_counts[delivery_id]
            if count > 1:
                violations.append(
                    ValidationViolation(
                        code="DUPLICATE_SERVED_DELIVERY",
                        message=(
                            f"Delivery {delivery_id!r} is served {count} times "
                            "(expected at most once)."
                        ),
                        context={"delivery_id": delivery_id, "count": str(count)},
                    )
                )

        for delivery_id in sorted(unserved_counts):
            count = unserved_counts[delivery_id]
            if count > 1:
                violations.append(
                    ValidationViolation(
                        code="DUPLICATE_UNSERVED_DELIVERY",
                        message=(
                            f"Delivery {delivery_id!r} appears {count} times in "
                            "unserved_deliveries."
                        ),
                        context={"delivery_id": delivery_id, "count": str(count)},
                    )
                )

        for delivery_id in sorted(set(served_counts) & set(unserved_counts)):
            violations.append(
                ValidationViolation(
                    code="DELIVERY_BOTH_SERVED_AND_UNSERVED",
                    message=(
                        f"Delivery {delivery_id!r} appears in both routes and "
                        "unserved_deliveries."
                    ),
                    context={"delivery_id": delivery_id},
                )
            )

        for delivery in problem.deliveries:
            delivery_id = delivery.delivery_id
            if delivery_id not in served_counts and delivery_id not in unserved_counts:
                if delivery_id in problem.mandatory_delivery_ids:
                    violations.append(
                        ValidationViolation(
                            code="MANDATORY_DELIVERY_MISSING",
                            message=(
                                f"Mandatory delivery {delivery_id!r} is neither served "
                                "nor listed in unserved_deliveries."
                            ),
                            context={"delivery_id": delivery_id},
                        )
                    )
                else:
                    violations.append(
                        ValidationViolation(
                            code="DELIVERY_MISSING_FROM_RESULT",
                            message=(
                                f"Optional delivery {delivery_id!r} is neither served "
                                "nor listed in unserved_deliveries."
                            ),
                            context={"delivery_id": delivery_id},
                        )
                    )

    def _validate_plan_aggregates(
        self,
        *,
        problem: HVRPProblem,
        result: OptimizationResult,
        expected_plan_distance: Decimal,
        expected_plan_load: Decimal,
        all_routes_computable: bool,
        all_unserved_priceable: bool,
        violations: list[ValidationViolation],
    ) -> None:
        if result.cost_breakdown is None:
            violations.append(
                ValidationViolation(
                    code="MISSING_COST_BREAKDOWN",
                    message=(
                        "Feasible OptimizationResult must include a CostBreakdown."
                    ),
                )
            )

        if all_routes_computable:
            if result.total_distance != expected_plan_distance:
                violations.append(
                    ValidationViolation(
                        code="PLAN_DISTANCE_MISMATCH",
                        message=(
                            f"Plan declares total_distance {result.total_distance}, "
                            f"expected {expected_plan_distance}."
                        ),
                        context={
                            "expected_distance": str(expected_plan_distance),
                            "actual_distance": str(result.total_distance),
                        },
                    )
                )

            if result.total_load != expected_plan_load:
                violations.append(
                    ValidationViolation(
                        code="PLAN_LOAD_MISMATCH",
                        message=(
                            f"Plan declares total_load {result.total_load}, "
                            f"expected {expected_plan_load}."
                        ),
                        context={
                            "expected_load": str(expected_plan_load),
                            "actual_load": str(result.total_load),
                        },
                    )
                )

        if (
            all_routes_computable
            and all_unserved_priceable
            and result.cost_breakdown is not None
            and (problem.vehicles or problem.penalties)
        ):
            expected_plan_cost = self._cost_calculator.calculate_plan_cost(
                problem,
                result.routes,
                result.unserved_deliveries,
            )
            if result.cost_breakdown != expected_plan_cost:
                violations.append(
                    ValidationViolation(
                        code="PLAN_COST_MISMATCH",
                        message=(
                            f"Plan declares total cost "
                            f"{result.cost_breakdown.total_cost.amount} "
                            f"{result.cost_breakdown.currency}, expected "
                            f"{expected_plan_cost.total_cost.amount} "
                            f"{expected_plan_cost.currency}."
                        ),
                        context={
                            "declared_fixed": str(
                                result.cost_breakdown.fixed_cost.amount
                            ),
                            "expected_fixed": str(expected_plan_cost.fixed_cost.amount),
                            "declared_variable": str(
                                result.cost_breakdown.variable_cost.amount
                            ),
                            "expected_variable": str(
                                expected_plan_cost.variable_cost.amount
                            ),
                            "declared_penalty": str(
                                result.cost_breakdown.penalty_cost.amount
                            ),
                            "expected_penalty": str(
                                expected_plan_cost.penalty_cost.amount
                            ),
                            "declared_total": str(
                                result.cost_breakdown.total_cost.amount
                            ),
                            "expected_total": str(expected_plan_cost.total_cost.amount),
                        },
                    )
                )