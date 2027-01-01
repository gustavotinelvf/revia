import type {
  CoordinateOutput,
  GeocodeCandidateResponse,
  GeocodeLookupStatus,
  GeographicTravelMatrixResponse,
  GeographicWarningResponse,
  UnreachablePairResponse,
} from './geographic'
import type {
  DecimalString,
  DeliveryRequest,
  DepotRequest,
  MoneyInput,
  OptimizationStatus,
  SolverConfigRequest,
  VehicleRequest,
} from './optimization'

export type WorkspaceMode = 'synthetic_benchmark' | 'geographic'

export type DeckTab =
  | 'ribbons'
  | 'manifest'
  | 'matrix'
  | 'scenario'
  | 'locations'

export type MobileDriverTab = 'route' | 'map' | 'summary'

export type ResultSource = 'none' | 'live_api' | 'reference_preview'

export type OptimizationRunPhase = 'idle' | 'running' | 'error'

export type VehicleShape = 'circle' | 'square' | 'diamond' | 'triangle'

export interface NullableTravelMatrix {
  readonly location_ids: readonly string[]
  readonly distances: readonly (readonly (DecimalString | null)[])[]
  readonly distance_unit?: string | null
  readonly durations?: readonly (readonly (DecimalString | null)[])[] | null
  readonly duration_unit?: string | null
}

export interface VehicleVisualIdentity {
  readonly vehicleId: string
  readonly color: string
  readonly softBg: string
  readonly shape: VehicleShape
}

export interface RouteLegViewModel {
  readonly id: string
  readonly vehicleId: string
  readonly from: string
  readonly to: string
  readonly distanceKm: number
  readonly distanceLabel: string
  readonly reverseDistanceKm: number | null
  readonly reverseDistanceLabel: string | null
  readonly isAsymmetric: boolean
  readonly loadOnBoard: number
  readonly loadAfter: number
  readonly legVariableCost: number
  readonly variableRate: number
  readonly currency: string
  readonly isReturn: boolean
  readonly stopSequenceOrder: number | null
}

export interface RouteViewModel {
  readonly vehicleId: string
  readonly originDepotId: string
  readonly destinationDepotId: string | null
  readonly stops: readonly string[]
  readonly sequence: readonly string[]
  readonly legs: readonly RouteLegViewModel[]
  readonly totalLoad: number
  readonly capacity: number
  readonly utilizationPct: number
  readonly isOverCapacity: boolean
  readonly totalDistance: number
  readonly totalDistanceLabel: string
  readonly fixedCost: number
  readonly variableCost: number
  readonly totalCost: number
  readonly currency: string
  readonly capacityUnit: string
  readonly distanceUnit: string
  readonly identity: VehicleVisualIdentity
}

export interface AsymmetricPairInfo {
  readonly origin: string
  readonly destination: string
  readonly forwardDistance: string
  readonly reverseDistance: string
}

export interface NormalizedNodePosition {
  readonly x: number
  readonly y: number
}

export interface StudioSelection {
  readonly vehicleId: string | null
  readonly nodeId: string | null
  readonly legId: string | null
}

export interface OptimizationExecutionError {
  readonly message: string
  readonly code: string
  readonly status: number | null
  readonly details: readonly string[]
  readonly unreachablePairs?: readonly UnreachablePairResponse[]
}

export interface BenchmarkMetadata {
  readonly benchmarkId: string
  readonly name: string
  readonly description: string
  readonly isSynthetic: boolean
  readonly notes: readonly string[]
  readonly referenceStatus: OptimizationStatus
}

/* =====================================================================
 * Geographic Planning Workspace State Models (Frontend-only)
 * Kept separate from HTTP DTOs in types/geographic.ts.
 * ===================================================================== */

export type LocationKind = 'depot' | 'delivery'

export type LocationConfirmationSource =
  | 'geocoder_candidate'
  | 'manual_coordinates'
  | 'map_pin_drag'

export type LocationGeocodePhase = 'idle' | 'searching' | 'results' | 'error'

export type LocationSnapPhase = 'pending' | 'snapping' | 'snapped' | 'error'

export interface GeographicLocationRecord {
  readonly locationId: string
  readonly kind: LocationKind
  readonly label: string
  readonly addressQuery: string
  readonly manualLatitude: string
  readonly manualLongitude: string
  readonly geocodePhase: LocationGeocodePhase
  readonly geocodeStatus: GeocodeLookupStatus | null
  readonly geocodeCandidates: readonly GeocodeCandidateResponse[]
  readonly geocodeWarnings: readonly GeographicWarningResponse[]
  readonly geocodeError: string | null
  readonly selectedCandidateIndex: number | null
  readonly formattedAddress: string | null
  readonly confirmationSource: LocationConfirmationSource | null
  readonly isConfirmed: boolean
  readonly originalCoordinate: CoordinateOutput | null
  readonly snappedCoordinate: CoordinateOutput | null
  readonly snapPhase: LocationSnapPhase
  readonly snapDistanceMeters: DecimalString | null
  readonly roadName: string | null
  readonly snapWarnings: readonly GeographicWarningResponse[]
  readonly hasDistanceWarning: boolean
  readonly snapError: string | null
}

export interface GeographicScenarioDraft {
  readonly scenarioId: string
  readonly depot: DepotRequest
  readonly vehicles: readonly VehicleRequest[]
  readonly deliveries: readonly DeliveryRequest[]
  readonly penalties?: Readonly<Record<string, MoneyInput>>
  readonly solverConfig: SolverConfigRequest
  readonly locations: Readonly<Record<string, GeographicLocationRecord>>
}

export type GeographicReadinessIssueCode =
  | 'MISSING_FLEET'
  | 'MISSING_DELIVERIES'
  | 'LOCATION_UNCONFIRMED'
  | 'LOCATION_UNSNAPPED'
  | 'MATRIX_UNREACHABLE'

export interface GeographicReadinessIssue {
  readonly code: GeographicReadinessIssueCode
  readonly locationId: string | null
  readonly message: string
}

export interface GeographicReadinessReport {
  readonly isMatrixReady: boolean
  readonly isOptimizationReady: boolean
  readonly confirmedCount: number
  readonly snappedCount: number
  readonly totalLocations: number
  readonly pendingLocationIds: readonly string[]
  readonly issues: readonly GeographicReadinessIssue[]
}

export type GeographicMatrixPhase = 'idle' | 'loading' | 'ready' | 'error'

export interface GeographicMatrixState {
  readonly phase: GeographicMatrixPhase
  readonly matrix: GeographicTravelMatrixResponse | null
  readonly error: OptimizationExecutionError | null
  readonly isStale: boolean
}
