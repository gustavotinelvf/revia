from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import cast

from app.domain.entities.delivery import Delivery
from app.domain.entities.vehicle import Vehicle
from app.domain.exact_decimal import exact_add, exact_mul
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money
from app.domain.value_objects.result import (
    CostBreakdown,
    Route,
    RouteStop,
    UnservedDelivery,
)
from app.optimization.contracts import HVRPProblem


def _ensure_problem(value: object) -> HVRPProblem:
    if not isinstance(value, HVRPProblem):
        raise DomainValidationError("problem must be an HVRPProblem instance.")
    return value


def _ensure_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _ensure_sequence_not_str(value: object, field_name: str) -> Sequence[object]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise DomainValidationError(
            f"{field_name} must be a sequence (str and bytes are not allowed)."
        )
    return cast(Sequence[object], value)


def _ensure_str_sequence(value: object, field_name: str) -> tuple[str, ...]:
    seq = _ensure_sequence_not_str(value, field_name)
    return tuple(
        _ensure_non_empty_str(item, f"{field_name}[{idx}]")
        for idx, item in enumerate(seq)
    )


def _ensure_routes_sequence(value: object) -> tuple[Route, ...]:
    seq = _ensure_sequence_not_str(value, "routes")
    validated: list[Route] = []
    for idx, item in enumerate(seq):
        if not isinstance(item, Route):
            raise DomainValidationError(f"routes[{idx}] must be a Route instance.")
        validated.append(item)
    return tuple(validated)


def _ensure_unserved_sequence(value: object) -> tuple[UnservedDelivery, ...]:
    seq = _ensure_sequence_not_str(value, "unserved_deliveries")
    validated: list[UnservedDelivery] = []
    for idx, item in enumerate(seq):
        if not isinstance(item, UnservedDelivery):
            raise DomainValidationError(
                f"unserved_deliveries[{idx}] must be an UnservedDelivery instance."
            )
        validated.append(item)
    return tuple(validated)


class OperationalCostCalculator:
    """Pure domain service that independently recomputes HVRP distances and costs.

    All calculations use exact Decimal arithmetic (resistant to ambient context
    rounding) directly from HVRPProblem parameters without relying on
    solver-reported objectives or binary floats.
    """

    def resolve_problem_currency(self, problem: HVRPProblem) -> str:
        """Return the single currency shared across vehicles and penalties."""
        validated_problem = _ensure_problem(problem)
        if validated_problem.vehicles:
            return validated_problem.vehicles[0].cost_profile.currency
        if validated_problem.penalties:
            return next(iter(validated_problem.penalties.values())).currency
        raise DomainValidationError(
            "Cannot determine currency for an HVRPProblem with no vehicles "
            "and no optional-delivery penalties."
        )

    def calculate_route_distances(
        self,
        problem: HVRPProblem,
        stop_delivery_ids: Sequence[str],
    ) -> tuple[tuple[Decimal, ...], Decimal, Decimal]:
        """Compute exact directed leg distances, return leg, and total route distance.

        Returns:
            (stop_leg_distances, return_leg_distance, total_route_distance)
        """
        validated_problem = _ensure_problem(problem)
        normalized_stops = _ensure_str_sequence(stop_delivery_ids, "stop_delivery_ids")
        if not normalized_stops:
            return ((), Decimal(0), Decimal(0))

        deliveries_by_id = self._deliveries_by_id(validated_problem)
        depot_id = validated_problem.depot.depot_id
        prev_location = depot_id
        stop_legs: list[Decimal] = []
        total_distance = Decimal(0)

        for delivery_id in normalized_stops:
            if delivery_id not in deliveries_by_id:
                raise DomainValidationError(
                    f"Unknown delivery_id for route distance calculation: "
                    f"{delivery_id!r}."
                )
            leg = validated_problem.travel_matrix.distance_between(
                prev_location, delivery_id
            )
            stop_legs.append(leg)
            total_distance = exact_add(total_distance, leg)
            prev_location = delivery_id

        return_leg = validated_problem.travel_matrix.distance_between(
            prev_location, depot_id
        )
        total_distance = exact_add(total_distance, return_leg)
        return (tuple(stop_legs), return_leg, total_distance)

    def calculate_route_cost(
        self,
        problem: HVRPProblem,
        vehicle_id: str,
        stop_delivery_ids: Sequence[str],
    ) -> CostBreakdown:
        """Independently compute fixed and variable costs for one vehicle route."""
        validated_problem = _ensure_problem(problem)
        clean_vehicle_id = _ensure_non_empty_str(vehicle_id, "vehicle_id")
        normalized_stops = _ensure_str_sequence(stop_delivery_ids, "stop_delivery_ids")

        vehicle = self._get_vehicle(validated_problem, clean_vehicle_id)
        currency = vehicle.cost_profile.currency

        if not normalized_stops:
            zero = Money(amount=Decimal(0), currency=currency)
            return CostBreakdown(
                fixed_cost=zero,
                variable_cost=zero,
                penalty_cost=zero,
                total_cost=zero,
            )

        _, _, total_distance = self.calculate_route_distances(
            validated_problem, normalized_stops
        )
        fixed_cost = vehicle.cost_profile.fixed_cost
        variable_amount = exact_mul(
            vehicle.cost_profile.variable_cost_per_distance.amount,
            total_distance,
        )
        variable_cost = Money(amount=variable_amount, currency=currency)
        return CostBreakdown.from_components(
            fixed_cost=fixed_cost,
            variable_cost=variable_cost,
        )

    def build_route(
        self,
        problem: HVRPProblem,
        vehicle_id: str,
        stop_delivery_ids: Sequence[str],
    ) -> Route:
        """Build an immutable closed Route with independently calculated loads and costs."""
        validated_problem = _ensure_problem(problem)
        clean_vehicle_id = _ensure_non_empty_str(vehicle_id, "vehicle_id")
        normalized_stops = _ensure_str_sequence(stop_delivery_ids, "stop_delivery_ids")

        if not normalized_stops:
            raise DomainValidationError(
                f"Cannot build an empty route for vehicle {clean_vehicle_id!r}."
            )

        self._get_vehicle(validated_problem, clean_vehicle_id)
        deliveries_by_id = self._deliveries_by_id(validated_problem)
        stop_legs, _, total_distance = self.calculate_route_distances(
            validated_problem, normalized_stops
        )

        stops: list[RouteStop] = []
        cumulative_load = Decimal(0)
        for sequence_order, (delivery_id, leg_distance) in enumerate(
            zip(normalized_stops, stop_legs, strict=True),
            start=1,
        ):
            demand = deliveries_by_id[delivery_id].demand.value
            cumulative_load = exact_add(cumulative_load, demand)
            stops.append(
                RouteStop(
                    sequence_order=sequence_order,
                    delivery_id=delivery_id,
                    demand=demand,
                    cumulative_load=cumulative_load,
                    leg_distance=leg_distance,
                )
            )

        cost_breakdown = self.calculate_route_cost(
            validated_problem, clean_vehicle_id, normalized_stops
        )
        return Route(
            vehicle_id=clean_vehicle_id,
            origin_depot_id=validated_problem.depot.depot_id,
            destination_depot_id=validated_problem.depot.depot_id,
            stops=tuple(stops),
            total_distance=total_distance,
            total_load=cumulative_load,
            cost_breakdown=cost_breakdown,
        )

    def calculate_unserved_penalty_cost(
        self,
        problem: HVRPProblem,
        unserved_delivery_ids: Sequence[str],
    ) -> Money:
        """Sum exact optional-delivery penalties from HVRPProblem."""
        validated_problem = _ensure_problem(problem)
        normalized_ids = _ensure_str_sequence(
            unserved_delivery_ids, "unserved_delivery_ids"
        )

        currency = self.resolve_problem_currency(validated_problem)
        deliveries_by_id = self._deliveries_by_id(validated_problem)
        seen: set[str] = set()
        total_penalty = Decimal(0)

        for delivery_id in normalized_ids:
            if delivery_id not in deliveries_by_id:
                raise DomainValidationError(
                    f"Unknown unserved delivery_id: {delivery_id!r}."
                )
            if delivery_id in seen:
                raise DomainValidationError(
                    f"Duplicate unserved delivery_id in penalty calculation: "
                    f"{delivery_id!r}."
                )
            if delivery_id in validated_problem.mandatory_delivery_ids:
                raise DomainValidationError(
                    f"Mandatory delivery {delivery_id!r} cannot be priced as unserved."
                )
            seen.add(delivery_id)
            total_penalty = exact_add(
                total_penalty, validated_problem.penalties[delivery_id].amount
            )

        return Money(amount=total_penalty, currency=currency)

    def calculate_plan_cost(
        self,
        problem: HVRPProblem,
        routes: Sequence[Route],
        unserved_deliveries: Sequence[UnservedDelivery],
    ) -> CostBreakdown:
        """Independently recompute the full plan CostBreakdown from HVRPProblem."""
        validated_problem = _ensure_problem(problem)
        validated_routes = _ensure_routes_sequence(routes)
        validated_unserved = _ensure_unserved_sequence(unserved_deliveries)

        currency = self.resolve_problem_currency(validated_problem)
        depot_id = validated_problem.depot.depot_id
        seen_vehicles: set[str] = set()
        total_fixed = Decimal(0)
        total_variable = Decimal(0)

        for route in validated_routes:
            if route.origin_depot_id != depot_id:
                raise DomainValidationError(
                    f"Route for vehicle {route.vehicle_id!r} starts at "
                    f"{route.origin_depot_id!r}, expected depot {depot_id!r}."
                )
            if route.destination_depot_id is None:
                raise DomainValidationError(
                    f"Open route for vehicle {route.vehicle_id!r} does not return "
                    f"to depot {depot_id!r} and cannot be priced as a closed HVRP "
                    "route."
                )
            if route.destination_depot_id != depot_id:
                raise DomainValidationError(
                    f"Route for vehicle {route.vehicle_id!r} ends at "
                    f"{route.destination_depot_id!r}, expected depot {depot_id!r}."
                )
            if route.vehicle_id in seen_vehicles:
                raise DomainValidationError(
                    f"Vehicle {route.vehicle_id!r} appears in more than one route."
                )
            seen_vehicles.add(route.vehicle_id)

            route_cost = self.calculate_route_cost(
                validated_problem,
                route.vehicle_id,
                route.delivery_ids,
            )
            total_fixed = exact_add(total_fixed, route_cost.fixed_cost.amount)
            total_variable = exact_add(total_variable, route_cost.variable_cost.amount)

        penalty_cost = self.calculate_unserved_penalty_cost(
            validated_problem,
            [item.delivery_id for item in validated_unserved],
        )
        return CostBreakdown.from_components(
            fixed_cost=Money(amount=total_fixed, currency=currency),
            variable_cost=Money(amount=total_variable, currency=currency),
            penalty_cost=penalty_cost,
        )

    @staticmethod
    def _get_vehicle(problem: HVRPProblem, vehicle_id: str) -> Vehicle:
        for vehicle in problem.vehicles:
            if vehicle.vehicle_id == vehicle_id:
                return vehicle
        raise DomainValidationError(
            f"Unknown vehicle_id in HVRPProblem: {vehicle_id!r}."
        )

    @staticmethod
    def _deliveries_by_id(problem: HVRPProblem) -> dict[str, Delivery]:
        return {delivery.delivery_id: delivery for delivery in problem.deliveries}