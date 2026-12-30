import type { OptimizationStatus } from "./optimization";

export type DeckTab = "ribbons" | "manifest" | "matrix" | "scenario";

export type MobileDriverTab = "route" | "map" | "summary";

export type ResultSource = "none" | "live_api" | "reference_preview";

export type OptimizationRunPhase = "idle" | "running" | "error";

export type VehicleShape = "circle" | "square" | "diamond" | "triangle";

export interface VehicleVisualIdentity {
  readonly vehicleId: string;
  readonly color: string;
  readonly softBg: string;
  readonly shape: VehicleShape;
}

export interface RouteLegViewModel {
  readonly id: string;
  readonly vehicleId: string;
  readonly from: string;
  readonly to: string;
  readonly distanceKm: number;
  readonly distanceLabel: string;
  readonly reverseDistanceKm: number | null;
  readonly reverseDistanceLabel: string | null;
  readonly isAsymmetric: boolean;
  readonly loadOnBoard: number;
  readonly loadAfter: number;
  readonly legVariableCost: number;
  readonly variableRate: number;
  readonly currency: string;
  readonly isReturn: boolean;
  readonly stopSequenceOrder: number | null;
}

export interface RouteViewModel {
  readonly vehicleId: string;
  readonly originDepotId: string;
  readonly destinationDepotId: string | null;
  readonly stops: readonly string[];
  readonly sequence: readonly string[];
  readonly legs: readonly RouteLegViewModel[];
  readonly totalLoad: number;
  readonly capacity: number;
  readonly utilizationPct: number;
  readonly isOverCapacity: boolean;
  readonly totalDistance: number;
  readonly totalDistanceLabel: string;
  readonly fixedCost: number;
  readonly variableCost: number;
  readonly totalCost: number;
  readonly currency: string;
  readonly capacityUnit: string;
  readonly distanceUnit: string;
  readonly identity: VehicleVisualIdentity;
}

export interface AsymmetricPairInfo {
  readonly origin: string;
  readonly destination: string;
  readonly forwardDistance: string;
  readonly reverseDistance: string;
}

export interface NormalizedNodePosition {
  readonly x: number;
  readonly y: number;
}

export interface StudioSelection {
  readonly vehicleId: string | null;
  readonly nodeId: string | null;
  readonly legId: string | null;
}

export interface OptimizationExecutionError {
  readonly message: string;
  readonly code: string;
  readonly status: number | null;
  readonly details: readonly string[];
}

export interface BenchmarkMetadata {
  readonly benchmarkId: string;
  readonly name: string;
  readonly description: string;
  readonly isSynthetic: boolean;
  readonly notes: readonly string[];
  readonly referenceStatus: OptimizationStatus;
}
