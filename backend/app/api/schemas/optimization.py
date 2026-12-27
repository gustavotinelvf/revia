from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer
from pydantic_core import PydanticCustomError

from app.domain.value_objects.quantity import CapacityDimension
from app.domain.value_objects.result import OptimizationStatus
from app.optimization.config import FirstSolutionStrategy, LocalSearchStrategy


def _reject_bool_for_decimal(value: object) -> object:
    if isinstance(value, bool):
        raise PydanticCustomError(
            "decimal_type",
            "Boolean values are not allowed for decimal fields.",
        )
    return value


def _serialize_exact_decimal(value: Decimal) -> str:
    return format(value, "f")


InputDecimal = Annotated[
    Decimal,
    BeforeValidator(_reject_bool_for_decimal),
    Field(allow_inf_nan=False),
]

ExactDecimal = Annotated[
    Decimal,
    PlainSerializer(_serialize_exact_decimal, return_type=str, when_used="json"),
]


class MoneySchema(BaseModel):
    """HTTP monetary representation preserving exact decimal precision."""

    model_config = ConfigDict(extra="forbid")

    amount: InputDecimal
    currency: str


class QuantitySchema(BaseModel):
    """HTTP physical quantity representation (capacity or demand)."""

    model_config = ConfigDict(extra="forbid")

    value: InputDecimal
    unit: str
    dimension: CapacityDimension


class DepotRequest(BaseModel):
    """Single-depot input specification."""

    model_config = ConfigDict(extra="forbid")

    depot_id: str
    name: str | None = None


class VehicleCostProfileRequest(BaseModel):
    """Fixed and distance-proportional vehicle cost profile."""

    model_config = ConfigDict(extra="forbid")

    fixed_cost: MoneySchema
    variable_cost_per_distance: MoneySchema
    distance_unit: str = "km"


class VehicleRequest(BaseModel):
    """Heterogeneous vehicle input specification."""

    model_config = ConfigDict(extra="forbid")

    vehicle_id: str
    capacity: QuantitySchema
    cost_profile: VehicleCostProfileRequest
    label: str | None = None
    license_plate: str | None = None


class DeliveryRequest(BaseModel):
    """Delivery request input specification."""

    model_config = ConfigDict(extra="forbid")

    delivery_id: str
    demand: QuantitySchema
    is_mandatory: bool = True
    reference_code: str | None = None


class TravelMatrixRequest(BaseModel):
    """Directed distance (and optional duration) matrix input specification."""

    model_config = ConfigDict(extra="forbid")

    location_ids: list[str]
    distances: list[list[InputDecimal]]
    distance_unit: str = "km"
    durations: list[list[InputDecimal]] | None = None
    duration_unit: str | None = None


class SolverConfigRequest(BaseModel):
    """Solver-neutral technical configuration for an optimization execution."""

    model_config = ConfigDict(extra="forbid")

    time_limit_seconds: float = 30.0
    first_solution_strategy: FirstSolutionStrategy = FirstSolutionStrategy.AUTOMATIC
    local_search_strategy: LocalSearchStrategy = LocalSearchStrategy.AUTOMATIC
    solution_limit: int | None = None


class OptimizationRequest(BaseModel):
    """HTTP request payload for POST /api/v1/optimizations."""

    model_config = ConfigDict(extra="forbid")

    depot: DepotRequest
    vehicles: list[VehicleRequest]
    deliveries: list[DeliveryRequest]
    travel_matrix: TravelMatrixRequest
    penalties: dict[str, MoneySchema] = Field(default_factory=dict)
    solver_config: SolverConfigRequest = Field(default_factory=SolverConfigRequest)


class MoneyResponse(BaseModel):
    """Monetary value serialized explicitly as an exact decimal string."""

    amount: ExactDecimal
    currency: str


class CostBreakdownResponse(BaseModel):
    """Exact monetary decomposition of route or plan operational cost."""

    fixed_cost: MoneyResponse
    variable_cost: MoneyResponse
    penalty_cost: MoneyResponse
    total_cost: MoneyResponse


class ValidationViolationResponse(BaseModel):
    """Single structural, operational, or financial violation reported by Gate 3."""

    code: str
    message: str
    context: dict[str, str]


class ValidationReportResponse(BaseModel):
    """Independent solution validation outcome."""

    is_valid: bool
    violations: list[ValidationViolationResponse]


class RouteStopResponse(BaseModel):
    """Ordered delivery visit along a planned vehicle route."""

    sequence_order: int
    delivery_id: str
    demand: ExactDecimal
    cumulative_load: ExactDecimal
    leg_distance: ExactDecimal


class RouteResponse(BaseModel):
    """Planned closed route for a single utilized vehicle."""

    vehicle_id: str
    origin_depot_id: str
    destination_depot_id: str | None
    sequence: list[str]
    stops: list[RouteStopResponse]
    total_distance: ExactDecimal
    total_load: ExactDecimal
    cost_breakdown: CostBreakdownResponse


class UnservedDeliveryResponse(BaseModel):
    """Unserved optional delivery and its associated economic penalty."""

    delivery_id: str
    demand: ExactDecimal
    penalty: MoneyResponse | None


class OptimizationResponse(BaseModel):
    """HTTP response payload returned by POST /api/v1/optimizations."""

    status: OptimizationStatus
    validation_report: ValidationReportResponse | None
    cost_breakdown: CostBreakdownResponse | None
    total_distance: ExactDecimal
    total_load: ExactDecimal
    distance_unit: str
    capacity_unit: str
    routes: list[RouteResponse]
    unserved_deliveries: list[UnservedDeliveryResponse]
