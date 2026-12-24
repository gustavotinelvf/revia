from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType

from app.domain.entities.delivery import Delivery
from app.domain.entities.depot import Depot
from app.domain.entities.vehicle import Vehicle
from app.domain.exceptions import DomainValidationError
from app.domain.value_objects.money import Money
from app.domain.value_objects.quantity import CapacityDimension
from app.domain.value_objects.travel_matrix import TravelMatrix


def _empty_penalties() -> Mapping[str, Money]:
    return MappingProxyType({})


@dataclass(frozen=True, slots=True)
class HVRPProblem:
    """Immutable, normalized mathematical input contract for any HVRP solver."""

    depot: Depot
    vehicles: tuple[Vehicle, ...]
    deliveries: tuple[Delivery, ...]
    mandatory_delivery_ids: frozenset[str]
    travel_matrix: TravelMatrix
    penalties: Mapping[str, Money] = field(default_factory=_empty_penalties)

    def __post_init__(self) -> None:
        if not self.deliveries:
            raise DomainValidationError("HVRPProblem must contain at least one delivery.")

        vehicles_tuple = tuple(self.vehicles)
        deliveries_tuple = tuple(self.deliveries)
        mandatory_set = frozenset(self.mandatory_delivery_ids)
        penalties_copy = MappingProxyType(dict(self.penalties))

        object.__setattr__(self, "vehicles", vehicles_tuple)
        object.__setattr__(self, "deliveries", deliveries_tuple)
        object.__setattr__(self, "mandatory_delivery_ids", mandatory_set)
        object.__setattr__(self, "penalties", penalties_copy)

        delivery_ids = self._validate_identities(vehicles_tuple, deliveries_tuple)
        expected_currency = self._validate_units_and_currency(
            vehicles_tuple, deliveries_tuple
        )
        self._validate_mandatory_and_penalties(
            delivery_ids, mandatory_set, penalties_copy, expected_currency
        )
        self._validate_travel_matrix(delivery_ids)

    def _validate_identities(
        self,
        vehicles: tuple[Vehicle, ...],
        deliveries: tuple[Delivery, ...],
    ) -> set[str]:
        vehicle_ids: set[str] = set()
        for vehicle in vehicles:
            if vehicle.vehicle_id in vehicle_ids:
                raise DomainValidationError(
                    f"Duplicate vehicle_id in HVRPProblem: {vehicle.vehicle_id!r}."
                )
            vehicle_ids.add(vehicle.vehicle_id)

        delivery_ids: set[str] = set()
        for delivery in deliveries:
            if delivery.delivery_id == self.depot.depot_id:
                raise DomainValidationError(
                    f"Delivery ID {delivery.delivery_id!r} cannot collide with depot_id."
                )
            if delivery.delivery_id in delivery_ids:
                raise DomainValidationError(
                    f"Duplicate delivery_id in HVRPProblem: {delivery.delivery_id!r}."
                )
            delivery_ids.add(delivery.delivery_id)
        return delivery_ids

    def _validate_units_and_currency(
        self,
        vehicles: tuple[Vehicle, ...],
        deliveries: tuple[Delivery, ...],
    ) -> str | None:
        expected_dimension = deliveries[0].demand.dimension
        expected_unit = deliveries[0].demand.unit

        for delivery in deliveries[1:]:
            if (
                delivery.demand.dimension != expected_dimension
                or delivery.demand.unit != expected_unit
            ):
                raise DomainValidationError(
                    "All deliveries in HVRPProblem must share the same normalized "
                    "capacity dimension and unit."
                )

        expected_currency: str | None = None
        for vehicle in vehicles:
            if (
                vehicle.capacity.dimension != expected_dimension
                or vehicle.capacity.unit != expected_unit
            ):
                raise DomainValidationError(
                    "All vehicles in HVRPProblem must share the same normalized "
                    "capacity dimension and unit as deliveries."
                )
            if vehicle.cost_profile.distance_unit != self.travel_matrix.distance_unit:
                raise DomainValidationError(
                    f"Vehicle {vehicle.vehicle_id!r} distance_unit "
                    f"({vehicle.cost_profile.distance_unit!r}) does not match "
                    f"TravelMatrix.distance_unit ({self.travel_matrix.distance_unit!r})."
                )
            if expected_currency is None:
                expected_currency = vehicle.cost_profile.currency
            elif vehicle.cost_profile.currency != expected_currency:
                raise DomainValidationError(
                    "All vehicles in HVRPProblem must share the same currency."
                )
        return expected_currency

    def _validate_mandatory_and_penalties(
        self,
        delivery_ids: set[str],
        mandatory_set: frozenset[str],
        penalties: Mapping[str, Money],
        expected_currency: str | None,
    ) -> None:
        unknown_mandatory = mandatory_set - delivery_ids
        if unknown_mandatory:
            raise DomainValidationError(
                "mandatory_delivery_ids contains unknown delivery IDs: "
                f"{sorted(unknown_mandatory)}."
            )

        currency = expected_currency
        for delivery_id, penalty in penalties.items():
            if delivery_id not in delivery_ids:
                raise DomainValidationError(
                    f"Penalty defined for unknown delivery_id: {delivery_id!r}."
                )
            if delivery_id in mandatory_set:
                raise DomainValidationError(
                    f"Mandatory delivery {delivery_id!r} must not define an "
                    "unserved penalty in HVRPProblem."
                )
            if currency is None:
                currency = penalty.currency
            elif penalty.currency != currency:
                raise DomainValidationError(
                    "All penalties and vehicle costs must share the same currency."
                )

        optional_ids = delivery_ids - mandatory_set
        missing_penalties = optional_ids - set(penalties.keys())
        if missing_penalties:
            raise DomainValidationError(
                "Optional deliveries require explicit penalties in HVRPProblem: "
                f"{sorted(missing_penalties)}."
            )

    def _validate_travel_matrix(self, delivery_ids: set[str]) -> None:
        required_locations = {self.depot.depot_id} | delivery_ids
        missing_locations = [
            loc
            for loc in sorted(required_locations)
            if not self.travel_matrix.contains_location(loc)
        ]
        if missing_locations:
            raise DomainValidationError(
                f"TravelMatrix is missing required problem locations: {missing_locations}."
            )

    @property
    def all_deliveries_mandatory(self) -> bool:
        return len(self.mandatory_delivery_ids) == len(self.deliveries)

    @property
    def optional_delivery_ids(self) -> frozenset[str]:
        return frozenset(d.delivery_id for d in self.deliveries) - self.mandatory_delivery_ids

    @property
    def capacity_dimension(self) -> CapacityDimension:
        return self.deliveries[0].demand.dimension

    @property
    def capacity_unit(self) -> str:
        return self.deliveries[0].demand.unit

    @property
    def total_demand(self) -> Decimal:
        return sum((d.demand.value for d in self.deliveries), Decimal(0))

    @property
    def total_mandatory_demand(self) -> Decimal:
        return sum(
            (
                d.demand.value
                for d in self.deliveries
                if d.delivery_id in self.mandatory_delivery_ids
            ),
            Decimal(0),
        )

    @property
    def total_available_capacity(self) -> Decimal:
        return sum((v.capacity.value for v in self.vehicles), Decimal(0))