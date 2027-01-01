import type {
  DecimalString,
  MoneyInput,
  OptimizationResponse,
  QuantityInput,
  SolverConfigRequest,
  VehicleRequest,
} from './optimization'

/**
 * Pure HTTP contracts mirroring backend/app/api/schemas/geographic.py and
 * backend/app/api/error_handlers.py.
 *
 * Workspace/UI state models intentionally live in types/workspace.ts so HTTP
 * DTOs never couple to frontend presentation state.
 */

export const GEOCODE_LOOKUP_STATUSES = [
  'NOT_FOUND',
  'MATCHED',
  'AMBIGUOUS',
] as const
export type GeocodeLookupStatus = (typeof GEOCODE_LOOKUP_STATUSES)[number]

export const ENRICHMENT_STATUSES = [
  'COMPLETE',
  'PARTIAL',
  'FAILED',
  'SKIPPED',
] as const
export type EnrichmentStatus = (typeof ENRICHMENT_STATUSES)[number]

export const GEOGRAPHIC_ERROR_CODES = [
  'provider_unconfigured',
  'provider_timeout',
  'provider_auth_failed',
  'provider_rate_limited',
  'provider_unavailable',
  'invalid_response',
  'no_routable_segment',
  'no_route',
  'provider_error',
] as const
export type GeographicErrorCode = (typeof GEOGRAPHIC_ERROR_CODES)[number]

export interface CoordinateInput {
  readonly latitude: DecimalString
  readonly longitude: DecimalString
}

export interface CoordinateOutput {
  readonly latitude: DecimalString
  readonly longitude: DecimalString
}

export interface GeographicWarningResponse {
  readonly code: string
  readonly message: string
}

export interface StructuredAddressRequest {
  readonly street: string
  readonly number?: string | null
  readonly neighborhood?: string | null
  readonly city?: string | null
  readonly state?: string | null
  readonly postal_code?: string | null
  readonly country?: string | null
}

export type GeocodeAddressRequest =
  | {
      readonly query: string
      readonly structured_address?: never
      readonly limit?: number
    }
  | {
      readonly query?: never
      readonly structured_address: StructuredAddressRequest
      readonly limit?: number
    }

export interface GeocodeCandidateResponse {
  readonly coordinate: CoordinateOutput
  readonly formatted_address: string
  readonly confidence: DecimalString | null
  readonly confidence_city_level: DecimalString | null
  readonly confidence_street_level: DecimalString | null
  readonly confidence_building_level: DecimalString | null
  readonly match_type: string | null
  readonly result_type: string | null
  readonly country_code: string | null
  readonly city: string | null
  readonly postcode: string | null
  readonly provider: string | null
}

export interface GeocodeAddressResponse {
  readonly status: GeocodeLookupStatus
  readonly query: string
  readonly candidates: readonly GeocodeCandidateResponse[]
  readonly warnings: readonly GeographicWarningResponse[]
  readonly requires_human_confirmation: boolean
}

export interface SnapLocationRequest {
  readonly coordinate: CoordinateInput
}

export interface SnapLocationResponse {
  readonly original_coordinate: CoordinateOutput
  readonly snapped_coordinate: CoordinateOutput
  readonly snap_distance_meters: DecimalString
  readonly road_name: string | null
  readonly warnings: readonly GeographicWarningResponse[]
  readonly has_distance_warning: boolean
}

export interface NamedCoordinateRequest {
  readonly location_id: string
  readonly coordinate: CoordinateInput
}

export interface BuildTravelMatrixRequest {
  readonly locations: readonly NamedCoordinateRequest[]
}

export interface UnreachablePairResponse {
  readonly origin_id: string
  readonly destination_id: string
  readonly origin_index: number
  readonly destination_index: number
}

export interface GeographicTravelMatrixResponse {
  readonly location_ids: readonly string[]
  readonly distances: readonly (readonly (DecimalString | null)[])[]
  readonly distance_unit: string
  readonly durations: readonly (readonly (DecimalString | null)[])[] | null
  readonly duration_unit: string | null
  readonly snapped_locations: readonly (CoordinateOutput | null)[] | null
  readonly is_routable: boolean
  readonly unreachable_pairs: readonly UnreachablePairResponse[]
}

export interface ConfirmedLocationRequest {
  readonly original_coordinate: CoordinateInput
  readonly snapped_coordinate: CoordinateInput
  readonly snap_distance_meters?: DecimalString | null
  readonly road_name?: string | null
}

export interface ConfirmedLocationResponse {
  readonly location_id: string
  readonly original_coordinate: CoordinateOutput
  readonly snapped_coordinate: CoordinateOutput
  readonly snap_distance_meters: DecimalString | null
  readonly road_name: string | null
}

export interface GeographicDepotRequest {
  readonly depot_id: string
  readonly name?: string | null
  readonly location: ConfirmedLocationRequest
}

export interface GeographicDeliveryRequest {
  readonly delivery_id: string
  readonly demand: QuantityInput
  readonly is_mandatory?: boolean
  readonly reference_code?: string | null
  readonly location: ConfirmedLocationRequest
}

export interface GeographicOptimizationRequest {
  readonly depot: GeographicDepotRequest
  readonly vehicles: readonly VehicleRequest[]
  readonly deliveries: readonly GeographicDeliveryRequest[]
  readonly penalties?: Readonly<Record<string, MoneyInput>>
  readonly solver_config?: SolverConfigRequest
  readonly include_route_geometries?: boolean
}

export interface GeoJsonLineStringResponse {
  readonly type: 'LineString'
  readonly coordinates: readonly (readonly [number, number])[]
}

export interface RouteGeometryResponse {
  readonly geojson: GeoJsonLineStringResponse
  readonly distance: DecimalString
  readonly distance_unit: string
  readonly duration: DecimalString
  readonly duration_unit: string
  readonly profile: string
  readonly snapped_waypoints: readonly CoordinateOutput[]
}

export interface RouteGeometryFailureResponse {
  readonly vehicle_id: string
  readonly error_code: GeographicErrorCode
  readonly message: string
}

export interface RouteEnrichmentResponse {
  readonly status: EnrichmentStatus
  readonly route_geometries: Readonly<Record<string, RouteGeometryResponse>>
  readonly failures: readonly RouteGeometryFailureResponse[]
}

export interface GeographicOptimizationResponse {
  readonly optimization: OptimizationResponse
  readonly travel_matrix: GeographicTravelMatrixResponse
  readonly locations: Readonly<Record<string, ConfirmedLocationResponse>>
  readonly enrichment: RouteEnrichmentResponse
}

export interface UnreachableMatrixErrorPayload {
  readonly error: 'unreachable_matrix_pairs'
  readonly detail: string
  readonly unreachable_pairs: readonly UnreachablePairResponse[]
}
