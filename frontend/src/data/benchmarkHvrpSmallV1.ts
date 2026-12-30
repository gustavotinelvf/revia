import type {
  OptimizationRequest,
  OptimizationResponse,
} from "../types/optimization";
import type { BenchmarkMetadata } from "../types/workspace";

/**
 * Exact static reference instance from data/synthetic/hvrp-small-v1.json.
 * Used as the initial editable scenario and as an explicitly labeled
 * reference preview (never presented as a live solver execution).
 */
export const HVRP_SMALL_V1_METADATA: BenchmarkMetadata = {
  benchmarkId: "hvrp-small-v1",
  name: "ReVia Small Synthetic HVRP Reference Instance",
  description:
    "Controlled static single-depot HVRP benchmark with 2 heterogeneous vehicles, 5 mandatory deliveries, and a directed asymmetric distance matrix.",
  isSynthetic: true,
  referenceStatus: "OPTIMAL",
  notes: [
    "The distance matrix is synthetic and directed; it does not represent a real road network.",
    "Triangle inequality is violated for C2 -> C4 (8 km direct > 7 km via C3).",
    "Multiple optimal route sequences achieve BRL 221.50 due to symmetry on V2 (D -> C1 -> C2 -> D and D -> C2 -> C1 -> D).",
    "Returning BRL 221.50 from OR-Tools confirms feasibility and reference objective match, not a formal proof of global optimality.",
  ],
};

export const HVRP_SMALL_V1_REQUEST: OptimizationRequest = {
  depot: {
    depot_id: "D",
    name: "Depot D",
  },
  vehicles: [
    {
      vehicle_id: "V1",
      capacity: {
        value: "500",
        unit: "kg",
        dimension: "MASS",
      },
      cost_profile: {
        fixed_cost: { amount: "100.00", currency: "BRL" },
        variable_cost_per_distance: { amount: "2.00", currency: "BRL" },
        distance_unit: "km",
      },
      label: "Heavy unit",
    },
    {
      vehicle_id: "V2",
      capacity: {
        value: "300",
        unit: "kg",
        dimension: "MASS",
      },
      cost_profile: {
        fixed_cost: { amount: "60.00", currency: "BRL" },
        variable_cost_per_distance: { amount: "1.50", currency: "BRL" },
        distance_unit: "km",
      },
      label: "Compact unit",
    },
  ],
  deliveries: [
    {
      delivery_id: "C1",
      demand: { value: "120", unit: "kg", dimension: "MASS" },
      is_mandatory: true,
    },
    {
      delivery_id: "C2",
      demand: { value: "180", unit: "kg", dimension: "MASS" },
      is_mandatory: true,
    },
    {
      delivery_id: "C3",
      demand: { value: "100", unit: "kg", dimension: "MASS" },
      is_mandatory: true,
    },
    {
      delivery_id: "C4",
      demand: { value: "150", unit: "kg", dimension: "MASS" },
      is_mandatory: true,
    },
    {
      delivery_id: "C5",
      demand: { value: "90", unit: "kg", dimension: "MASS" },
      is_mandatory: true,
    },
  ],
  travel_matrix: {
    location_ids: ["D", "C1", "C2", "C3", "C4", "C5"],
    distance_unit: "km",
    distances: [
      ["0", "4", "6", "9", "8", "5"],
      ["4", "0", "3", "7", "9", "8"],
      ["6", "3", "0", "4", "8", "9"],
      ["9", "7", "4", "0", "3", "7"],
      ["8", "9", "8", "5", "0", "4"],
      ["5", "8", "9", "7", "4", "0"],
    ],
  },
  solver_config: {
    time_limit_seconds: 5,
    first_solution_strategy: "AUTOMATIC",
    local_search_strategy: "AUTOMATIC",
    solution_limit: null,
  },
};

/**
 * Known exhaustive-enumeration reference solution for hvrp-small-v1.
 * Only displayed when the user explicitly selects "Reference preview",
 * and clearly labeled as a reference preview rather than a live API run.
 */
export const HVRP_SMALL_V1_REFERENCE_RESPONSE: OptimizationResponse = {
  status: "OPTIMAL",
  validation_report: {
    is_valid: true,
    violations: [],
  },
  cost_breakdown: {
    fixed_cost: { amount: "160.00", currency: "BRL" },
    variable_cost: { amount: "61.50", currency: "BRL" },
    penalty_cost: { amount: "0.00", currency: "BRL" },
    total_cost: { amount: "221.50", currency: "BRL" },
  },
  total_distance: "34",
  total_load: "640",
  distance_unit: "km",
  capacity_unit: "kg",
  routes: [
    {
      vehicle_id: "V1",
      origin_depot_id: "D",
      destination_depot_id: "D",
      sequence: ["D", "C3", "C4", "C5", "D"],
      stops: [
        {
          sequence_order: 1,
          delivery_id: "C3",
          demand: "100",
          cumulative_load: "100",
          leg_distance: "9",
        },
        {
          sequence_order: 2,
          delivery_id: "C4",
          demand: "150",
          cumulative_load: "250",
          leg_distance: "3",
        },
        {
          sequence_order: 3,
          delivery_id: "C5",
          demand: "90",
          cumulative_load: "340",
          leg_distance: "4",
        },
      ],
      total_distance: "21",
      total_load: "340",
      cost_breakdown: {
        fixed_cost: { amount: "100.00", currency: "BRL" },
        variable_cost: { amount: "42.00", currency: "BRL" },
        penalty_cost: { amount: "0.00", currency: "BRL" },
        total_cost: { amount: "142.00", currency: "BRL" },
      },
    },
    {
      vehicle_id: "V2",
      origin_depot_id: "D",
      destination_depot_id: "D",
      sequence: ["D", "C1", "C2", "D"],
      stops: [
        {
          sequence_order: 1,
          delivery_id: "C1",
          demand: "120",
          cumulative_load: "120",
          leg_distance: "4",
        },
        {
          sequence_order: 2,
          delivery_id: "C2",
          demand: "180",
          cumulative_load: "300",
          leg_distance: "3",
        },
      ],
      total_distance: "13",
      total_load: "300",
      cost_breakdown: {
        fixed_cost: { amount: "60.00", currency: "BRL" },
        variable_cost: { amount: "19.50", currency: "BRL" },
        penalty_cost: { amount: "0.00", currency: "BRL" },
        total_cost: { amount: "79.50", currency: "BRL" },
      },
    },
  ],
  unserved_deliveries: [],
};

export function cloneBenchmarkRequest(): OptimizationRequest {
  return structuredClone(HVRP_SMALL_V1_REQUEST);
}
