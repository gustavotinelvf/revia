import type {
  BuildTravelMatrixRequest,
  ConfirmedLocationRequest,
  CoordinateOutput,
  GeocodeAddressResponse,
  GeographicDeliveryRequest,
  GeographicOptimizationRequest,
  GeographicTravelMatrixResponse,
  SnapLocationResponse,
} from '../types/geographic'
import type {
  DecimalString,
  FirstSolutionStrategy,
  LocalSearchStrategy,
  OptimizationRequest,
} from '../types/optimization'
import type {
  BenchmarkMetadata,
  DeckTab,
  GeographicLocationRecord,
  GeographicReadinessIssue,
  GeographicReadinessReport,
  GeographicScenarioDraft,
  LocationKind,
  NormalizedNodePosition,
} from '../types/workspace'
import { parseDecimalNumber } from './hvrpViewModel.ts'

export const GEOGRAPHIC_SCENARIO_METADATA: BenchmarkMetadata = {
  benchmarkId: 'geo-plan-v1',
  name: 'ReVia Geographic Planning Workspace',
  description:
    'Road-network HVRP scenario powered by Geoapify geocoding and self-hosted OSRM snapping, directed matrices, and route geometry enrichment.',
  isSynthetic: false,
  referenceStatus: 'FEASIBLE',
  notes: [
    'Locations start explicitly pending until an operator confirms a geocoded candidate or enters manual WGS84 coordinates.',
    'OSRM road snapping runs once after confirmation (or on manual Re-snap); matrices and optimization use snapped coordinates exclusively.',
  ],
}

const DECIMAL_COORDINATE_PATTERN = /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/

export function createPendingLocationRecord(
  locationId: string,
  kind: LocationKind,
  label: string,
): GeographicLocationRecord {
  return {
    locationId,
    kind,
    label,
    addressQuery: '',
    manualLatitude: '',
    manualLongitude: '',
    geocodePhase: 'idle',
    geocodeStatus: null,
    geocodeCandidates: [],
    geocodeWarnings: [],
    geocodeError: null,
    selectedCandidateIndex: null,
    formattedAddress: null,
    confirmationSource: null,
    isConfirmed: false,
    originalCoordinate: null,
    snappedCoordinate: null,
    snapPhase: 'pending',
    snapDistanceMeters: null,
    roadName: null,
    snapWarnings: [],
    hasDistanceWarning: false,
    snapError: null,
  }
}

/**
 * Initial editable geographic scenario draft.
 * Deliberately contains ZERO fabricated coordinates: every location starts
 * explicitly pending human confirmation and OSRM road snapping.
 */
export function createInitialGeographicDraft(): GeographicScenarioDraft {
  const depotLocation = createPendingLocationRecord('D', 'depot', 'Depot D')
  const delivery1Location = createPendingLocationRecord(
    'C1',
    'delivery',
    'Delivery C1',
  )
  const delivery2Location = createPendingLocationRecord(
    'C2',
    'delivery',
    'Delivery C2',
  )

  return {
    scenarioId: GEOGRAPHIC_SCENARIO_METADATA.benchmarkId,
    depot: {
      depot_id: 'D',
      name: 'Depot D',
    },
    vehicles: [
      {
        vehicle_id: 'V1',
        capacity: { value: '500', unit: 'kg', dimension: 'MASS' },
        cost_profile: {
          fixed_cost: { amount: '100.00', currency: 'BRL' },
          variable_cost_per_distance: { amount: '2.00', currency: 'BRL' },
          distance_unit: 'km',
        },
        label: 'Heavy unit',
      },
      {
        vehicle_id: 'V2',
        capacity: { value: '300', unit: 'kg', dimension: 'MASS' },
        cost_profile: {
          fixed_cost: { amount: '60.00', currency: 'BRL' },
          variable_cost_per_distance: { amount: '1.50', currency: 'BRL' },
          distance_unit: 'km',
        },
        label: 'Compact unit',
      },
    ],
    deliveries: [
      {
        delivery_id: 'C1',
        demand: { value: '120', unit: 'kg', dimension: 'MASS' },
        is_mandatory: true,
      },
      {
        delivery_id: 'C2',
        demand: { value: '180', unit: 'kg', dimension: 'MASS' },
        is_mandatory: true,
      },
    ],
    solverConfig: {
      time_limit_seconds: 5,
      first_solution_strategy: 'AUTOMATIC',
      local_search_strategy: 'AUTOMATIC',
      solution_limit: null,
    },
    locations: {
      D: depotLocation,
      C1: delivery1Location,
      C2: delivery2Location,
    },
  }
}

export function getOrderedGeographicLocations(
  draft: GeographicScenarioDraft,
): readonly GeographicLocationRecord[] {
  const ordered: GeographicLocationRecord[] = []
  const depotRecord =
    draft.locations[draft.depot.depot_id] ??
    createPendingLocationRecord(
      draft.depot.depot_id,
      'depot',
      draft.depot.name ?? `Depot ${draft.depot.depot_id}`,
    )
  ordered.push(depotRecord)

  for (const delivery of draft.deliveries) {
    const record =
      draft.locations[delivery.delivery_id] ??
      createPendingLocationRecord(
        delivery.delivery_id,
        'delivery',
        `Delivery ${delivery.delivery_id}`,
      )
    ordered.push(record)
  }

  return ordered
}

export function updateLocationInDraft(
  draft: GeographicScenarioDraft,
  locationId: string,
  updater: (record: GeographicLocationRecord) => GeographicLocationRecord,
): GeographicScenarioDraft {
  const current = draft.locations[locationId]
  if (!current) {
    return draft
  }
  return {
    ...draft,
    locations: {
      ...draft.locations,
      [locationId]: updater(current),
    },
  }
}

export function applyAddressQueryChange(
  record: GeographicLocationRecord,
  addressQuery: string,
): GeographicLocationRecord {
  return {
    ...record,
    addressQuery,
    geocodeError: null,
  }
}

export function applyManualCoordinateInputChange(
  record: GeographicLocationRecord,
  field: 'manualLatitude' | 'manualLongitude',
  value: string,
): GeographicLocationRecord {
  return {
    ...record,
    [field]: value,
    snapError: null,
  }
}

export function applyGeocodePending(
  record: GeographicLocationRecord,
  query: string,
): GeographicLocationRecord {
  return {
    ...record,
    addressQuery: query,
    geocodePhase: 'searching',
    geocodeError: null,
    geocodeWarnings: [],
  }
}

/**
 * Stores geocoder candidates for explicit human review.
 * Never auto-confirms a location regardless of status or provider confidence.
 */
export function applyGeocodeResponse(
  record: GeographicLocationRecord,
  response: GeocodeAddressResponse,
): GeographicLocationRecord {
  return {
    ...record,
    geocodePhase: 'results',
    geocodeStatus: response.status,
    geocodeCandidates: response.candidates,
    geocodeWarnings: response.warnings,
    geocodeError: null,
    selectedCandidateIndex: null,
  }
}

export function applyGeocodeError(
  record: GeographicLocationRecord,
  errorMessage: string,
): GeographicLocationRecord {
  return {
    ...record,
    geocodePhase: 'error',
    geocodeError: errorMessage,
  }
}

export function applyCandidateConfirmation(
  record: GeographicLocationRecord,
  candidateIndex: number,
): GeographicLocationRecord | null {
  const candidate = record.geocodeCandidates[candidateIndex]
  if (!candidate) {
    return null
  }
  return {
    ...record,
    selectedCandidateIndex: candidateIndex,
    formattedAddress: candidate.formatted_address,
    manualLatitude: candidate.coordinate.latitude,
    manualLongitude: candidate.coordinate.longitude,
    confirmationSource: 'geocoder_candidate',
    isConfirmed: true,
    originalCoordinate: candidate.coordinate,
    snappedCoordinate: null,
    snapPhase: 'snapping',
    snapDistanceMeters: null,
    roadName: null,
    snapWarnings: [],
    hasDistanceWarning: false,
    snapError: null,
  }
}

export type ManualCoordinateValidationResult =
  | {
      readonly ok: true
      readonly coordinate: CoordinateOutput
      readonly record: GeographicLocationRecord
    }
  | {
      readonly ok: false
      readonly error: string
    }

export function validateAndConfirmManualCoordinates(
  record: GeographicLocationRecord,
  rawLatitude: string,
  rawLongitude: string,
): ManualCoordinateValidationResult {
  const latitude = rawLatitude.trim()
  const longitude = rawLongitude.trim()

  if (
    !DECIMAL_COORDINATE_PATTERN.test(latitude) ||
    !DECIMAL_COORDINATE_PATTERN.test(longitude)
  ) {
    return {
      ok: false,
      error:
        'Enter valid decimal WGS84 latitude and longitude (for example, -11.181200 and -40.512400).',
    }
  }

  const latNum = Number(latitude)
  const lonNum = Number(longitude)
  if (!Number.isFinite(latNum) || latNum < -90 || latNum > 90) {
    return {
      ok: false,
      error: 'Latitude must be between -90 and 90 degrees.',
    }
  }
  if (!Number.isFinite(lonNum) || lonNum < -180 || lonNum > 180) {
    return {
      ok: false,
      error: 'Longitude must be between -180 and 180 degrees.',
    }
  }

  const coordinate: CoordinateOutput = { latitude, longitude }
  return {
    ok: true,
    coordinate,
    record: {
      ...record,
      manualLatitude: latitude,
      manualLongitude: longitude,
      selectedCandidateIndex: null,
      formattedAddress: null,
      confirmationSource: 'manual_coordinates',
      isConfirmed: true,
      originalCoordinate: coordinate,
      snappedCoordinate: null,
      snapPhase: 'snapping',
      snapDistanceMeters: null,
      roadName: null,
      snapWarnings: [],
      hasDistanceWarning: false,
      snapError: null,
    },
  }
}

/**
 * Pure transition applied when an operator finishes dragging an already
 * confirmed marker on the map (`dragend`).
 * - Preserves `isConfirmed: true` (human confirmation via explicit map drag).
 * - Clears `formattedAddress` because the prior address no longer necessarily
 *   corresponds to the new position.
 * - Clears ALL previous snapping metadata and prepares a single fresh snap.
 * - Returns null if the location was not yet confirmed (no Pick on Map).
 */
export function applyMapPinReposition(
  record: GeographicLocationRecord,
  coordinate: CoordinateOutput,
): GeographicLocationRecord | null {
  if (!record.isConfirmed) {
    return null
  }
  const latitude = coordinate.latitude.trim()
  const longitude = coordinate.longitude.trim()
  if (
    !DECIMAL_COORDINATE_PATTERN.test(latitude) ||
    !DECIMAL_COORDINATE_PATTERN.test(longitude)
  ) {
    return null
  }
  const latNum = Number(latitude)
  const lonNum = Number(longitude)
  if (
    !Number.isFinite(latNum) ||
    latNum < -90 ||
    latNum > 90 ||
    !Number.isFinite(lonNum) ||
    lonNum < -180 ||
    lonNum > 180
  ) {
    return null
  }

  const normalizedCoordinate: CoordinateOutput = { latitude, longitude }
  return {
    ...record,
    manualLatitude: latitude,
    manualLongitude: longitude,
    selectedCandidateIndex: null,
    formattedAddress: null,
    confirmationSource: 'map_pin_drag',
    isConfirmed: true,
    originalCoordinate: normalizedCoordinate,
    snappedCoordinate: null,
    snapPhase: 'snapping',
    snapDistanceMeters: null,
    roadName: null,
    snapWarnings: [],
    hasDistanceWarning: false,
    snapError: null,
  }
}

export function applySnapPending(
  record: GeographicLocationRecord,
): GeographicLocationRecord {
  return {
    ...record,
    snapPhase: 'snapping',
    snapError: null,
  }
}

export function applySnapResponse(
  record: GeographicLocationRecord,
  response: SnapLocationResponse,
): GeographicLocationRecord {
  return {
    ...record,
    originalCoordinate: response.original_coordinate,
    snappedCoordinate: response.snapped_coordinate,
    snapPhase: 'snapped',
    snapDistanceMeters: response.snap_distance_meters,
    roadName: response.road_name,
    snapWarnings: response.warnings,
    hasDistanceWarning: response.has_distance_warning,
    snapError: null,
  }
}

export function applySnapError(
  record: GeographicLocationRecord,
  errorMessage: string,
): GeographicLocationRecord {
  return {
    ...record,
    snappedCoordinate: null,
    snapPhase: 'error',
    snapDistanceMeters: null,
    roadName: null,
    snapWarnings: [],
    hasDistanceWarning: false,
    snapError: errorMessage,
  }
}

function nextSequentialId(prefix: string, existingIds: readonly string[]): string {
  const existingSet = new Set(existingIds)
  let index = 1
  while (existingSet.has(`${prefix}${index}`)) {
    index += 1
  }
  return `${prefix}${index}`
}

export function addGeographicDelivery(
  draft: GeographicScenarioDraft,
): GeographicScenarioDraft {
  const deliveryId = nextSequentialId(
    'C',
    draft.deliveries.map((item) => item.delivery_id),
  )
  const unit = draft.vehicles[0]?.capacity.unit ?? 'kg'
  const dimension = draft.vehicles[0]?.capacity.dimension ?? 'MASS'

  return {
    ...draft,
    deliveries: [
      ...draft.deliveries,
      {
        delivery_id: deliveryId,
        demand: { value: '100', unit, dimension },
        is_mandatory: true,
      },
    ],
    locations: {
      ...draft.locations,
      [deliveryId]: createPendingLocationRecord(
        deliveryId,
        'delivery',
        `Delivery ${deliveryId}`,
      ),
    },
  }
}

export function removeGeographicDelivery(
  draft: GeographicScenarioDraft,
  deliveryId: string,
): GeographicScenarioDraft {
  const remainingDeliveries = draft.deliveries.filter(
    (item) => item.delivery_id !== deliveryId,
  )
  if (remainingDeliveries.length === draft.deliveries.length) {
    return draft
  }

  const nextLocations: Record<string, GeographicLocationRecord> = {}
  for (const [key, value] of Object.entries(draft.locations)) {
    if (key !== deliveryId) {
      nextLocations[key] = value
    }
  }

  const existingPenalties = draft.penalties ?? {}
  const nextPenalties = Object.fromEntries(
    Object.entries(existingPenalties).filter(([key]) => key !== deliveryId),
  )

  return {
    ...draft,
    deliveries: remainingDeliveries,
    locations: nextLocations,
    penalties:
      Object.keys(nextPenalties).length > 0 ? nextPenalties : undefined,
  }
}

export function addGeographicVehicle(
  draft: GeographicScenarioDraft,
): GeographicScenarioDraft {
  const vehicleId = nextSequentialId(
    'V',
    draft.vehicles.map((item) => item.vehicle_id),
  )
  const reference = draft.vehicles[0]
  const unit = reference?.capacity.unit ?? 'kg'
  const dimension = reference?.capacity.dimension ?? 'MASS'
  const currency = reference?.cost_profile.fixed_cost.currency ?? 'BRL'
  const distanceUnit = reference?.cost_profile.distance_unit ?? 'km'

  return {
    ...draft,
    vehicles: [
      ...draft.vehicles,
      {
        vehicle_id: vehicleId,
        capacity: { value: '350', unit, dimension },
        cost_profile: {
          fixed_cost: { amount: '80.00', currency },
          variable_cost_per_distance: { amount: '1.75', currency },
          distance_unit: distanceUnit,
        },
        label: `Unit ${vehicleId}`,
      },
    ],
  }
}

export function removeGeographicVehicle(
  draft: GeographicScenarioDraft,
  vehicleId: string,
): GeographicScenarioDraft {
  const remaining = draft.vehicles.filter(
    (item) => item.vehicle_id !== vehicleId,
  )
  if (remaining.length === draft.vehicles.length) {
    return draft
  }
  return {
    ...draft,
    vehicles: remaining,
  }
}

export function updateGeographicVehicleField(
  draft: GeographicScenarioDraft,
  vehicleId: string,
  field: 'capacity' | 'fixed_cost' | 'variable_cost',
  value: string,
): GeographicScenarioDraft {
  return {
    ...draft,
    vehicles: draft.vehicles.map((vehicle) => {
      if (vehicle.vehicle_id !== vehicleId) {
        return vehicle
      }
      if (field === 'capacity') {
        return {
          ...vehicle,
          capacity: { ...vehicle.capacity, value },
        }
      }
      if (field === 'fixed_cost') {
        return {
          ...vehicle,
          cost_profile: {
            ...vehicle.cost_profile,
            fixed_cost: {
              ...vehicle.cost_profile.fixed_cost,
              amount: value,
            },
          },
        }
      }
      return {
        ...vehicle,
        cost_profile: {
          ...vehicle.cost_profile,
          variable_cost_per_distance: {
            ...vehicle.cost_profile.variable_cost_per_distance,
            amount: value,
          },
        },
      }
    }),
  }
}

export function updateGeographicDeliveryDemand(
  draft: GeographicScenarioDraft,
  deliveryId: string,
  value: string,
): GeographicScenarioDraft {
  return {
    ...draft,
    deliveries: draft.deliveries.map((delivery) =>
      delivery.delivery_id === deliveryId
        ? { ...delivery, demand: { ...delivery.demand, value } }
        : delivery,
    ),
  }
}

export function toggleGeographicDeliveryMandatory(
  draft: GeographicScenarioDraft,
  deliveryId: string,
): GeographicScenarioDraft {
  const target = draft.deliveries.find(
    (delivery) => delivery.delivery_id === deliveryId,
  )
  if (!target) {
    return draft
  }
  const nextMandatory = target.is_mandatory === false
  const currency = draft.vehicles[0]?.cost_profile.fixed_cost.currency ?? 'BRL'
  const existingPenalties = draft.penalties ?? {}
  const nextPenalties: Record<
    string,
    { readonly amount: string; readonly currency: string }
  > = Object.fromEntries(
    Object.entries(existingPenalties).filter(
      ([key]) => !(nextMandatory && key === deliveryId),
    ),
  )

  if (!nextMandatory && !nextPenalties[deliveryId]) {
    nextPenalties[deliveryId] = { amount: '150.00', currency }
  }

  return {
    ...draft,
    deliveries: draft.deliveries.map((delivery) =>
      delivery.delivery_id === deliveryId
        ? { ...delivery, is_mandatory: nextMandatory }
        : delivery,
    ),
    penalties:
      Object.keys(nextPenalties).length > 0 ? nextPenalties : undefined,
  }
}

export function updateGeographicDeliveryPenalty(
  draft: GeographicScenarioDraft,
  deliveryId: string,
  amount: string,
): GeographicScenarioDraft {
  const currency = draft.vehicles[0]?.cost_profile.fixed_cost.currency ?? 'BRL'
  return {
    ...draft,
    penalties: {
      ...(draft.penalties ?? {}),
      [deliveryId]: { amount, currency },
    },
  }
}

export function updateGeographicSolverConfig(
  draft: GeographicScenarioDraft,
  patch: {
    time_limit_seconds?: number
    first_solution_strategy?: FirstSolutionStrategy
    local_search_strategy?: LocalSearchStrategy
  },
): GeographicScenarioDraft {
  return {
    ...draft,
    solverConfig: {
      ...draft.solverConfig,
      ...patch,
    },
  }
}

export function evaluateGeographicReadiness(
  draft: GeographicScenarioDraft,
  matrix: GeographicTravelMatrixResponse | null = null,
): GeographicReadinessReport {
  const orderedLocations = getOrderedGeographicLocations(draft)
  const issues: GeographicReadinessIssue[] = []
  const pendingLocationIds: string[] = []
  let confirmedCount = 0
  let snappedCount = 0

  if (draft.vehicles.length === 0) {
    issues.push({
      code: 'MISSING_FLEET',
      locationId: null,
      message: 'Add at least one vehicle before running optimization.',
    })
  }

  if (draft.deliveries.length === 0) {
    issues.push({
      code: 'MISSING_DELIVERIES',
      locationId: null,
      message: 'Add at least one delivery location before running optimization.',
    })
  }

  for (const location of orderedLocations) {
    if (!location.isConfirmed || location.originalCoordinate === null) {
      pendingLocationIds.push(location.locationId)
      issues.push({
        code: 'LOCATION_UNCONFIRMED',
        locationId: location.locationId,
        message: `${location.locationId} requires human confirmation of an address candidate or manual coordinates.`,
      })
      continue
    }

    confirmedCount += 1

    if (
      location.snapPhase !== 'snapped' ||
      location.snappedCoordinate === null
    ) {
      pendingLocationIds.push(location.locationId)
      issues.push({
        code: 'LOCATION_UNSNAPPED',
        locationId: location.locationId,
        message: `${location.locationId} must be snapped to a routable road segment before matrix or optimization.`,
      })
      continue
    }

    snappedCount += 1
  }

  const allLocationsSnapped =
    orderedLocations.length >= 2 && snappedCount === orderedLocations.length

  if (matrix !== null && !matrix.is_routable) {
    issues.push({
      code: 'MATRIX_UNREACHABLE',
      locationId: null,
      message: `Current OSRM road matrix has ${matrix.unreachable_pairs.length} unreachable directed pair${matrix.unreachable_pairs.length === 1 ? '' : 's'}.`,
    })
  }

  const isMatrixReady = allLocationsSnapped
  const isOptimizationReady =
    draft.vehicles.length > 0 &&
    draft.deliveries.length > 0 &&
    allLocationsSnapped &&
    (matrix === null || matrix.is_routable)

  return {
    isMatrixReady,
    isOptimizationReady,
    confirmedCount,
    snappedCount,
    totalLocations: orderedLocations.length,
    pendingLocationIds,
    issues,
  }
}

function toConfirmedLocationRequest(
  record: GeographicLocationRecord,
): ConfirmedLocationRequest {
  if (
    !record.isConfirmed ||
    record.originalCoordinate === null ||
    record.snapPhase !== 'snapped' ||
    record.snappedCoordinate === null
  ) {
    throw new Error(
      `Location "${record.locationId}" must be confirmed and road-snapped before sending to the backend.`,
    )
  }

  return {
    original_coordinate: {
      latitude: record.originalCoordinate.latitude,
      longitude: record.originalCoordinate.longitude,
    },
    snapped_coordinate: {
      latitude: record.snappedCoordinate.latitude,
      longitude: record.snappedCoordinate.longitude,
    },
    snap_distance_meters: record.snapDistanceMeters,
    road_name: record.roadName,
  }
}

/**
 * Builds POST /api/v1/geographic/matrix payload in [depot_id, *delivery_ids]
 * order using snapped coordinates exclusively.
 */
export function buildTravelMatrixRequest(
  draft: GeographicScenarioDraft,
): BuildTravelMatrixRequest {
  const ordered = getOrderedGeographicLocations(draft)
  if (ordered.length < 2) {
    throw new Error(
      'At least two confirmed and snapped locations (depot + 1 delivery) are required to build a travel matrix.',
    )
  }

  return {
    locations: ordered.map((record) => {
      if (
        !record.isConfirmed ||
        record.snapPhase !== 'snapped' ||
        record.snappedCoordinate === null
      ) {
        throw new Error(
          `Location "${record.locationId}" is not confirmed and snapped to the road network.`,
        )
      }
      return {
        location_id: record.locationId,
        coordinate: {
          latitude: record.snappedCoordinate.latitude,
          longitude: record.snappedCoordinate.longitude,
        },
      }
    }),
  }
}

/**
 * Builds POST /api/v1/geographic/optimizations payload matching
 * backend/app/api/schemas/geographic.py with location nested in depot & deliveries.
 */
export function buildGeographicOptimizationRequest(
  draft: GeographicScenarioDraft,
  includeRouteGeometries = true,
): GeographicOptimizationRequest {
  const depotRecord = draft.locations[draft.depot.depot_id]
  if (!depotRecord) {
    throw new Error(
      `Depot location "${draft.depot.depot_id}" is missing from the geographic draft.`,
    )
  }

  const deliveries: GeographicDeliveryRequest[] = draft.deliveries.map(
    (delivery) => {
      const record = draft.locations[delivery.delivery_id]
      if (!record) {
        throw new Error(
          `Delivery location "${delivery.delivery_id}" is missing from the geographic draft.`,
        )
      }
      return {
        delivery_id: delivery.delivery_id,
        demand: delivery.demand,
        is_mandatory: delivery.is_mandatory,
        reference_code: delivery.reference_code,
        location: toConfirmedLocationRequest(record),
      }
    },
  )

  return {
    depot: {
      depot_id: draft.depot.depot_id,
      name: draft.depot.name,
      location: toConfirmedLocationRequest(depotRecord),
    },
    vehicles: draft.vehicles,
    deliveries,
    penalties: draft.penalties,
    solver_config: draft.solverConfig,
    include_route_geometries: includeRouteGeometries,
  }
}

/**
 * Projects the geographic draft into the shared OptimizationRequest shape for
 * read-only visualization components (Ribbons, Manifest, DirectedRouteGraph).
 * Never fabricates distances when the OSRM matrix is absent or contains nulls.
 */
export function toGeographicOptimizationProjection(
  draft: GeographicScenarioDraft,
  matrix: GeographicTravelMatrixResponse | null,
): OptimizationRequest {
  const locationIds = [
    draft.depot.depot_id,
    ...draft.deliveries.map((delivery) => delivery.delivery_id),
  ]

  const hasMatchingCompleteDistances =
    matrix !== null &&
    matrix.is_routable &&
    matrix.location_ids.length === locationIds.length &&
    matrix.location_ids.every((id, idx) => id === locationIds[idx]) &&
    matrix.distances.every((row) => row.every((cell) => cell !== null))

  const distances: readonly (readonly DecimalString[])[] =
    hasMatchingCompleteDistances && matrix
      ? matrix.distances.map((row) => row.map((cell) => cell ?? '0'))
      : []

  return {
    depot: draft.depot,
    vehicles: draft.vehicles,
    deliveries: draft.deliveries,
    travel_matrix: {
      location_ids: locationIds,
      distances,
      distance_unit: matrix?.distance_unit ?? 'km',
    },
    penalties: draft.penalties,
    solver_config: draft.solverConfig,
  }
}

/**
 * Computes normalized [0, 1] canvas positions for the schematic SVG preview in
 * Entrega 4 (before MapLibre GL JS arrives in Entrega 5).
 * Snapped locations are projected proportionally from their real WGS84 bounds;
 * pending locations without coordinates are positioned on a clear fallback ring
 * without inventing geographic coordinates.
 */
export function computeGeographicSchematicPositions(
  draft: GeographicScenarioDraft,
): Readonly<Record<string, NormalizedNodePosition>> {
  const ordered = getOrderedGeographicLocations(draft)
  const positions: Record<string, NormalizedNodePosition> = {}

  const snappedEntries: {
    readonly id: string
    readonly lat: number
    readonly lon: number
  }[] = []
  const pendingIds: string[] = []

  for (const record of ordered) {
    if (record.snappedCoordinate !== null) {
      snappedEntries.push({
        id: record.locationId,
        lat: parseDecimalNumber(record.snappedCoordinate.latitude),
        lon: parseDecimalNumber(record.snappedCoordinate.longitude),
      })
    } else {
      pendingIds.push(record.locationId)
    }
  }

  if (snappedEntries.length >= 2) {
    const lats = snappedEntries.map((item) => item.lat)
    const lons = snappedEntries.map((item) => item.lon)
    const minLat = Math.min(...lats)
    const maxLat = Math.max(...lats)
    const minLon = Math.min(...lons)
    const maxLon = Math.max(...lons)
    const latSpan = maxLat - minLat
    const lonSpan = maxLon - minLon

    for (const entry of snappedEntries) {
      const normalizedX =
        lonSpan > 1e-9 ? 0.14 + ((entry.lon - minLon) / lonSpan) * 0.72 : 0.5
      // Higher latitude is north -> smaller SVG y
      const normalizedY =
        latSpan > 1e-9 ? 0.84 - ((entry.lat - minLat) / latSpan) * 0.68 : 0.52
      positions[entry.id] = { x: normalizedX, y: normalizedY }
    }
  } else if (snappedEntries.length === 1 && snappedEntries[0]) {
    positions[snappedEntries[0].id] = { x: 0.5, y: 0.52 }
  }

  if (pendingIds.length > 0) {
    const depotId = draft.depot.depot_id
    if (pendingIds.includes(depotId)) {
      positions[depotId] = { x: 0.5, y: 0.52 }
    }
    const pendingDeliveries = pendingIds.filter((id) => id !== depotId)
    const total = Math.max(1, pendingDeliveries.length)
    pendingDeliveries.forEach((id, index) => {
      const angle = -Math.PI / 2 + (2 * Math.PI * index) / total
      positions[id] = {
        x: 0.5 + 0.34 * Math.cos(angle),
        y: 0.52 + 0.34 * Math.sin(angle),
      }
    })
  }

  return positions
}

export function formatDurationMinutes(
  value: DecimalString | null | undefined,
  unit: string | null | undefined,
): string {
  if (value === null || value === undefined) {
    return '✕'
  }
  const numeric = parseDecimalNumber(value)
  if (!Number.isFinite(numeric)) {
    return '—'
  }
  const normalizedUnit = (unit ?? 's').toLowerCase()
  const totalMinutes =
    normalizedUnit === 's' || normalizedUnit === 'sec' || normalizedUnit === 'seconds'
      ? numeric / 60
      : numeric

  if (totalMinutes === 0) {
    return '0 min'
  }
  if (totalMinutes < 1) {
    return `${Math.round(totalMinutes * 60)} s`
  }
  if (totalMinutes >= 60) {
    const hours = Math.floor(totalMinutes / 60)
    const mins = Math.round(totalMinutes % 60)
    return mins > 0 ? `${hours}h ${mins}m` : `${hours}h`
  }
  return `${totalMinutes.toFixed(1)} min`
}

export function formatCoordinatePair(
  coordinate: CoordinateOutput | null,
): string {
  if (!coordinate) {
    return 'Pending'
  }
  return `${coordinate.latitude}, ${coordinate.longitude}`
}

export interface GeographicReadinessSummaryContext {
  readonly activeTab?: DeckTab
  readonly focusMap?: boolean
}

/**
 * Produces an aggregate, operator-facing readiness summary without leaking raw
 * internal location IDs, provider names, or HTTP endpoints.
 * Keeps `evaluateGeographicReadiness()` completely unchanged.
 */
export function formatGeographicReadinessSummary(
  readiness: GeographicReadinessReport,
  locations: Readonly<Record<string, GeographicLocationRecord>>,
  context?: GeographicReadinessSummaryContext,
): string | null {
  if (readiness.isOptimizationReady) {
    return null
  }

  const isLocationsVisible =
    context?.focusMap !== true && context?.activeTab === 'locations'

  if (readiness.issues.some((issue) => issue.code === 'MISSING_FLEET')) {
    return 'Add at least one vehicle in Scenario input before running optimization.'
  }

  if (readiness.issues.some((issue) => issue.code === 'MISSING_DELIVERIES')) {
    return 'Add at least one delivery location before running optimization.'
  }

  if (readiness.pendingLocationIds.length > 0) {
    if (readiness.confirmedCount === 0) {
      return isLocationsVisible
        ? 'No pins on the map yet — confirm addresses or coordinates below to place draggable markers.'
        : `No pins on the map yet — confirm all ${readiness.totalLocations} locations in Locations to place draggable markers.`
    }

    if (readiness.pendingLocationIds.length === 1) {
      const onlyId = readiness.pendingLocationIds[0]
      const record = onlyId ? locations[onlyId] : undefined
      const label = record?.label ?? 'One location'

      if (record?.isConfirmed) {
        if (record.snapPhase === 'error') {
          return `${label} could not be matched to a road — adjust its coordinates or drag its pin.`
        }
        if (record.snapPhase === 'snapping') {
          return `Snapping ${label} to the nearest road…`
        }
        return `${label} still needs road snapping before running optimization.`
      }

      return isLocationsVisible
        ? `${label} still needs confirmation below to enable optimization.`
        : `${label} still needs confirmation in Locations to enable optimization.`
    }

    const count = readiness.pendingLocationIds.length
    const progress = `${readiness.snappedCount}/${readiness.totalLocations} ready`
    return isLocationsVisible
      ? `${count} locations still need confirmation or road snapping below (${progress}).`
      : `${count} locations still need confirmation or road snapping (${progress}).`
  }

  const unreachableIssue = readiness.issues.find(
    (issue) => issue.code === 'MATRIX_UNREACHABLE',
  )
  if (unreachableIssue) {
    const match = unreachableIssue.message.match(/(\d+)\s+unreachable/i)
    const count = match?.[1] ? Number(match[1]) : null
    if (count !== null && Number.isFinite(count)) {
      return `Road matrix has ${count} unreachable route pair${count === 1 ? '' : 's'} — adjust coordinates or review Distance matrix.`
    }
    return 'Road matrix contains unreachable route pairs — adjust coordinates or review Distance matrix.'
  }

  return isLocationsVisible
    ? 'Confirm and snap all locations below to enable optimization.'
    : 'Confirm and snap all locations in Locations to enable optimization.'
}
