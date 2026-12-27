from __future__ import annotations

from app.api.schemas.optimization import (
    CostBreakdownResponse,
    MoneyResponse,
    MoneySchema,
    OptimizationRequest,
    OptimizationResponse,
    QuantitySchema,
    RouteResponse,
    RouteStopResponse,
    SolverConfigRequest,
    UnservedDeliveryResponse,
    ValidationReportResponse,
    ValidationViolationResponse,
)
from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.value_objects.money import Money, VehicleCostProfile
from app.domain.value_objects.quantity import Quantity
from app.domain.value_objects.result import (
    CostBreakdown,
    OptimizationResult,
    Route,
    UnservedDelivery,
    ValidationReport,
)
from app.domain.value_objects.travel_matrix import TravelMatrix
from app.optimization.config import SolverConfig
from app.optimization.contracts import HVRPProblem


def _to_money(schema: MoneySchema) -> Money:
    return Money(amount=schema.amount, currency=schema.currency)


def _to_quantity(schema: QuantitySchema) -> Quantity:
    return Quantity(
        value=schema.value,
        unit=schema.unit,
        dimension=schema.dimension,
    )


def to_hvrp_problem(request: OptimizationRequest) -> HVRPProblem:
    """Convert an HTTP OptimizationRequest into a validated immutable HVRPProblem."""
    depot = Depot(depot_id=request.depot.depot_id, name=request.depot.name)
    vehicles = tuple(
        Vehicle(
            vehicle_id=vehicle.vehicle_id,
            capacity=_to_quantity(vehicle.capacity),
            cost_profile=VehicleCostProfile(
                fixed_cost=_to_money(vehicle.cost_profile.fixed_cost),
                variable_cost_per_distance=_to_money(
                    vehicle.cost_profile.variable_cost_per_distance
                ),
                distance_unit=vehicle.cost_profile.distance_unit,
            ),
            label=vehicle.label,
            license_plate=vehicle.license_plate,
        )
        for vehicle in request.vehicles
    )

    deliveries_list: list[Delivery] = []
    mandatory_ids: set[str] = set()
    for item in request.deliveries:
        delivery = Delivery(
            delivery_id=item.delivery_id,
            demand=_to_quantity(item.demand),
            reference_code=item.reference_code,
        )
        deliveries_list.append(delivery)
        if item.is_mandatory:
            mandatory_ids.add(delivery.delivery_id)

    travel_matrix = TravelMatrix.from_sequences(
        location_ids=request.travel_matrix.location_ids,
        distances=request.travel_matrix.distances,
        distance_unit=request.travel_matrix.distance_unit,
        durations=request.travel_matrix.durations,
        duration_unit=request.travel_matrix.duration_unit,
    )
    penalties = {
        delivery_id: _to_money(penalty)
        for delivery_id, penalty in request.penalties.items()
    }

    return HVRPProblem(
        depot=depot,
        vehicles=vehicles,
        deliveries=tuple(deliveries_list),
        mandatory_delivery_ids=frozenset(mandatory_ids),
        travel_matrix=travel_matrix,
        penalties=penalties,
    )


def to_solver_config(request: SolverConfigRequest) -> SolverConfig:
    """Convert an HTTP SolverConfigRequest into a validated immutable SolverConfig."""
    return SolverConfig(
        time_limit_seconds=request.time_limit_seconds,
        first_solution_strategy=request.first_solution_strategy,
        local_search_strategy=request.local_search_strategy,
        solution_limit=request.solution_limit,
    )


def _to_money_response(money: Money) -> MoneyResponse:
    return MoneyResponse(amount=money.amount, currency=money.currency)


def _to_cost_breakdown_response(breakdown: CostBreakdown) -> CostBreakdownResponse:
    return CostBreakdownResponse(
        fixed_cost=_to_money_response(breakdown.fixed_cost),
        variable_cost=_to_money_response(breakdown.variable_cost),
        penalty_cost=_to_money_response(breakdown.penalty_cost),
        total_cost=_to_money_response(breakdown.total_cost),
    )


def _to_validation_report_response(
    report: ValidationReport,
) -> ValidationReportResponse:
    return ValidationReportResponse(
        is_valid=report.is_valid,
        violations=[
            ValidationViolationResponse(
                code=violation.code,
                message=violation.message,
                context=dict(violation.context),
            )
            for violation in report.violations
        ],
    )


def _to_route_response(route: Route) -> RouteResponse:
    sequence = [route.origin_depot_id, *route.delivery_ids]
    if route.destination_depot_id is not None:
        sequence.append(route.destination_depot_id)

    return RouteResponse(
        vehicle_id=route.vehicle_id,
        origin_depot_id=route.origin_depot_id,
        destination_depot_id=route.destination_depot_id,
        sequence=sequence,
        stops=[
            RouteStopResponse(
                sequence_order=stop.sequence_order,
                delivery_id=stop.delivery_id,
                demand=stop.demand,
                cumulative_load=stop.cumulative_load,
                leg_distance=stop.leg_distance,
            )
            for stop in route.stops
        ],
        total_distance=route.total_distance,
        total_load=route.total_load,
        cost_breakdown=_to_cost_breakdown_response(route.cost_breakdown),
    )


def _to_unserved_delivery_response(
    item: UnservedDelivery,
) -> UnservedDeliveryResponse:
    return UnservedDeliveryResponse(
        delivery_id=item.delivery_id,
        demand=item.demand,
        penalty=(
            _to_money_response(item.penalty) if item.penalty is not None else None
        ),
    )


def to_optimization_response(
    problem: HVRPProblem,
    result: OptimizationResult,
) -> OptimizationResponse:
    """Convert an OptimizationResult and its HVRPProblem into an HTTP response DTO."""
    return OptimizationResponse(
        status=result.status,
        validation_report=(
            _to_validation_report_response(result.validation_report)
            if result.validation_report is not None
            else None
        ),
        cost_breakdown=(
            _to_cost_breakdown_response(result.cost_breakdown)
            if result.cost_breakdown is not None
            else None
        ),
        total_distance=result.total_distance,
        total_load=result.total_load,
        distance_unit=problem.travel_matrix.distance_unit,
        capacity_unit=problem.deliveries[0].demand.unit,
        routes=[_to_route_response(route) for route in result.routes],
        unserved_deliveries=[
            _to_unserved_delivery_response(item) for item in result.unserved_deliveries
        ],
    )
