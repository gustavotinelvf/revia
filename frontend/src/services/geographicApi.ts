import { ApiClientError, httpClient } from './httpClient.ts'
import type {
  BuildTravelMatrixRequest,
  GeocodeAddressRequest,
  GeocodeAddressResponse,
  GeographicOptimizationRequest,
  GeographicOptimizationResponse,
  GeographicTravelMatrixResponse,
  SnapLocationRequest,
  SnapLocationResponse,
  UnreachablePairResponse,
} from '../types/geographic'

export const GEOGRAPHIC_API_ENDPOINTS = {
  geocode: '/api/v1/geographic/geocode',
  snap: '/api/v1/geographic/snap',
  matrix: '/api/v1/geographic/matrix',
  optimizations: '/api/v1/geographic/optimizations',
} as const

const GEOCODE_TIMEOUT_MS = 20_000
const SNAP_TIMEOUT_MS = 15_000
const MATRIX_TIMEOUT_MS = 30_000
const MIN_GEOGRAPHIC_OPTIMIZATION_TIMEOUT_MS = 60_000
const OPTIMIZATION_OVERHEAD_SECONDS = 45

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

function isUnreachablePairResponse(
  value: unknown,
): value is UnreachablePairResponse {
  return (
    isRecord(value) &&
    typeof value.origin_id === 'string' &&
    value.origin_id.length > 0 &&
    typeof value.destination_id === 'string' &&
    value.destination_id.length > 0 &&
    isNonNegativeInteger(value.origin_index) &&
    isNonNegativeInteger(value.destination_index)
  )
}

export function extractUnreachablePairsFromError(
  error: unknown,
): readonly UnreachablePairResponse[] {
  if (
    !(error instanceof ApiClientError) ||
    error.code !== 'unreachable_matrix_pairs'
  ) {
    return []
  }

  const payload = error.responsePayload
  if (!isRecord(payload) || !Array.isArray(payload.unreachable_pairs)) {
    return []
  }

  if (!payload.unreachable_pairs.every(isUnreachablePairResponse)) {
    return []
  }

  return payload.unreachable_pairs
}

export function computeGeographicOptimizationTimeoutMs(
  payload: GeographicOptimizationRequest,
): number {
  const solverSeconds = payload.solver_config?.time_limit_seconds ?? 5
  const safeSeconds =
    Number.isFinite(solverSeconds) && solverSeconds > 0 ? solverSeconds : 5
  return Math.max(
    MIN_GEOGRAPHIC_OPTIMIZATION_TIMEOUT_MS,
    Math.ceil((safeSeconds + OPTIMIZATION_OVERHEAD_SECONDS) * 1000),
  )
}

export async function geocodeAddress(
  payload: GeocodeAddressRequest,
  signal?: AbortSignal,
): Promise<GeocodeAddressResponse> {
  return httpClient.post<GeocodeAddressResponse>(
    GEOGRAPHIC_API_ENDPOINTS.geocode,
    payload,
    {
      signal,
      timeoutMs: GEOCODE_TIMEOUT_MS,
    },
  )
}

export async function snapLocation(
  payload: SnapLocationRequest,
  signal?: AbortSignal,
): Promise<SnapLocationResponse> {
  return httpClient.post<SnapLocationResponse>(
    GEOGRAPHIC_API_ENDPOINTS.snap,
    payload,
    {
      signal,
      timeoutMs: SNAP_TIMEOUT_MS,
    },
  )
}

export async function buildGeographicMatrix(
  payload: BuildTravelMatrixRequest,
  signal?: AbortSignal,
): Promise<GeographicTravelMatrixResponse> {
  return httpClient.post<GeographicTravelMatrixResponse>(
    GEOGRAPHIC_API_ENDPOINTS.matrix,
    payload,
    {
      signal,
      timeoutMs: MATRIX_TIMEOUT_MS,
    },
  )
}

export async function runGeographicOptimization(
  payload: GeographicOptimizationRequest,
  signal?: AbortSignal,
): Promise<GeographicOptimizationResponse> {
  return httpClient.post<GeographicOptimizationResponse>(
    GEOGRAPHIC_API_ENDPOINTS.optimizations,
    payload,
    {
      signal,
      timeoutMs: computeGeographicOptimizationTimeoutMs(payload),
    },
  )
}
