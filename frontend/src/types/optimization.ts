/**
 * Exact decimal string representation used across HTTP boundaries to preserve
 * monetary, distance, and capacity precision without IEEE-754 floating-point drift.
 */
export type DecimalString = string;

export const CAPACITY_DIMENSIONS = ["MASS", "VOLUME", "UNIT_COUNT"] as const;
export type CapacityDimension = (typeof CAPACITY_DIMENSIONS)[number];

export const OPTIMIZATION_STATUSES = [
  "OPTIMAL",
  "FEASIBLE",
  "INFEASIBLE",
  "NO_SOLUTION",
  "FAILED",
] as const;
export type OptimizationStatus = (typeof OPTIMIZATION_STATUSES)[number];

export const FIRST_SOLUTION_STRATEGIES = [
  "AUTOMATIC",
  "PATH_CHEAPEST_ARC",
  "PARALLEL_CHEAPEST_INSERTION",
  "LOCAL_CHEAPEST_INSERTION",
  "SAVINGS",
] as const;
export type FirstSolutionStrategy = (typeof FIRST_SOLUTION_STRATEGIES)[number];

export const LOCAL_SEARCH_STRATEGIES = [
  "AUTOMATIC",
  "GREEDY_DESCENT",
  "GUIDED_LOCAL_SEARCH",
  "TABU_SEARCH",
  "SIMULATED_ANNEALING",
] as const;
export type LocalSearchStrategy = (typeof LOCAL_SEARCH_STRATEGIES)[number];

export interface MoneyInput {
  readonly amount: DecimalString;
  readonly currency: string;
}

export interface QuantityInput {
  readonly value: DecimalString;
  readonly unit: string;
  readonly dimension: CapacityDimension;
}

export interface DepotRequest {
  readonly depot_id: string;
  readonly name?: string | null;
}

export interface VehicleCostProfileRequest {
  readonly fixed_cost: MoneyInput;
  readonly variable_cost_per_distance: MoneyInput;
  readonly distance_unit?: string;
}

export interface VehicleRequest {
  readonly vehicle_id: string;
  readonly capacity: QuantityInput;
  readonly cost_profile: VehicleCostProfileRequest;
  readonly label?: string | null;
  readonly license_plate?: string | null;
}

export interface DeliveryRequest {
  readonly delivery_id: string;
  readonly demand: QuantityInput;
  readonly is_mandatory?: boolean;
  readonly reference_code?: string | null;
}

export interface TravelMatrixRequest {
  readonly location_ids: readonly string[];
  readonly distances: readonly (readonly DecimalString[])[];
  readonly distance_unit?: string;
  readonly durations?: readonly (readonly DecimalString[])[] | null;
  readonly duration_unit?: string | null;
}

export interface SolverConfigRequest {
  readonly time_limit_seconds?: number;
  readonly first_solution_strategy?: FirstSolutionStrategy;
  readonly local_search_strategy?: LocalSearchStrategy;
  readonly solution_limit?: number | null;
}

export interface OptimizationRequest {
  readonly depot: DepotRequest;
  readonly vehicles: readonly VehicleRequest[];
  readonly deliveries: readonly DeliveryRequest[];
  readonly travel_matrix: TravelMatrixRequest;
  readonly penalties?: Readonly<Record<string, MoneyInput>>;
  readonly solver_config?: SolverConfigRequest;
}

export interface MoneyResponse {
  readonly amount: DecimalString;
  readonly currency: string;
}

export interface CostBreakdownResponse {
  readonly fixed_cost: MoneyResponse;
  readonly variable_cost: MoneyResponse;
  readonly penalty_cost: MoneyResponse;
  readonly total_cost: MoneyResponse;
}

export interface ValidationViolationResponse {
  readonly code: string;
  readonly message: string;
  readonly context: Readonly<Record<string, string>>;
}

export interface ValidationReportResponse {
  readonly is_valid: boolean;
  readonly violations: readonly ValidationViolationResponse[];
}

export interface RouteStopResponse {
  readonly sequence_order: number;
  readonly delivery_id: string;
  readonly demand: DecimalString;
  readonly cumulative_load: DecimalString;
  readonly leg_distance: DecimalString;
}

export interface RouteResponse {
  readonly vehicle_id: string;
  readonly origin_depot_id: string;
  readonly destination_depot_id: string | null;
  readonly sequence: readonly string[];
  readonly stops: readonly RouteStopResponse[];
  readonly total_distance: DecimalString;
  readonly total_load: DecimalString;
  readonly cost_breakdown: CostBreakdownResponse;
}

export interface UnservedDeliveryResponse {
  readonly delivery_id: string;
  readonly demand: DecimalString;
  readonly penalty: MoneyResponse | null;
}

export interface OptimizationResponse {
  readonly status: OptimizationStatus;
  readonly validation_report: ValidationReportResponse | null;
  readonly cost_breakdown: CostBreakdownResponse | null;
  readonly total_distance: DecimalString;
  readonly total_load: DecimalString;
  readonly distance_unit: string;
  readonly capacity_unit: string;
  readonly routes: readonly RouteResponse[];
  readonly unserved_deliveries: readonly UnservedDeliveryResponse[];
}
