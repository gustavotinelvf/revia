import type {
  DecimalString,
  OptimizationRequest,
  OptimizationResponse,
  RouteResponse,
  VehicleRequest,
} from '../types/optimization'
import type {
  AsymmetricPairInfo,
  NormalizedNodePosition,
  NullableTravelMatrix,
  RouteLegViewModel,
  RouteViewModel,
  StudioSelection,
  VehicleShape,
  VehicleVisualIdentity,
} from '../types/workspace'

interface VehiclePaletteSlot {
  readonly color: string
  readonly softBg: string
  readonly shape: VehicleShape
}

const VEHICLE_PALETTE: readonly VehiclePaletteSlot[] = [
  { color: '#2868A8', softBg: '#EBF2F9', shape: 'circle' },
  { color: '#27816A', softBg: '#E8F3F0', shape: 'square' },
  { color: '#7959A6', softBg: '#F1ECF7', shape: 'diamond' },
  { color: '#A66B27', softBg: '#F6EFE3', shape: 'triangle' },
]

/**
 * Curated schematic coordinates for the 6-node synthetic hvrp-small-v1 graph.
 * Kept strictly schematic because the benchmark matrix is synthetic and non-Euclidean.
 */
const BENCHMARK_SCHEMATIC_POSITIONS: Readonly<
  Record<string, NormalizedNodePosition>
> = {
  D: { x: 0.5, y: 0.52 },
  C3: { x: 0.37, y: 0.14 },
  C4: { x: 0.16, y: 0.42 },
  C5: { x: 0.31, y: 0.88 },
  C1: { x: 0.67, y: 0.19 },
  C2: { x: 0.83, y: 0.66 },
}

export function parseDecimalNumber(value: DecimalString | undefined): number {
  if (!value) {
    return 0
  }
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

export function formatCurrencyAmount(
  amount: DecimalString | number,
  currency: string,
): string {
  const numeric = typeof amount === 'number' ? amount : parseDecimalNumber(amount)
  const prefix = currency === 'BRL' ? 'R$' : currency
  return `${prefix} ${numeric.toFixed(2)}`
}

export function formatDecimalTrimmed(value: DecimalString | number): string {
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if (trimmed.length === 0) {
      return '0'
    }
    const parsed = Number(trimmed)
    if (!Number.isFinite(parsed)) {
      return trimmed
    }
    return Number.isInteger(parsed) ? String(parsed) : trimmed
  }
  return Number.isInteger(value) ? String(value) : value.toFixed(2)
}

export function getVehicleIdentityMap(
  vehicles: readonly VehicleRequest[],
): Readonly<Record<string, VehicleVisualIdentity>> {
  const map: Record<string, VehicleVisualIdentity> = {}
  vehicles.forEach((vehicle, index) => {
    const slot = VEHICLE_PALETTE[index % VEHICLE_PALETTE.length]
    if (!slot) {
      return
    }
    map[vehicle.vehicle_id] = {
      vehicleId: vehicle.vehicle_id,
      color: slot.color,
      softBg: slot.softBg,
      shape: slot.shape,
    }
  })
  return map
}

export function lookupMatrixDistance(
  matrix: NullableTravelMatrix,
  fromId: string,
  toId: string,
): DecimalString | null {
  const fromIndex = matrix.location_ids.indexOf(fromId)
  const toIndex = matrix.location_ids.indexOf(toId)
  if (fromIndex < 0 || toIndex < 0) {
    return null
  }
  const row = matrix.distances[fromIndex]
  if (!row) {
    return null
  }
  const cell = row[toIndex]
  return cell ?? null
}

export function findAsymmetricPairs(
  matrix: NullableTravelMatrix,
): readonly AsymmetricPairInfo[] {
  const pairs: AsymmetricPairInfo[] = []
  const count = matrix.location_ids.length
  for (let i = 0; i < count; i += 1) {
    for (let j = i + 1; j < count; j += 1) {
      const origin = matrix.location_ids[i]
      const destination = matrix.location_ids[j]
      if (!origin || !destination) {
        continue
      }
      const forward = matrix.distances[i]?.[j]
      const reverse = matrix.distances[j]?.[i]
      if (
        forward === undefined ||
        reverse === undefined ||
        forward === null ||
        reverse === null
      ) {
        continue
      }
      if (parseDecimalNumber(forward) !== parseDecimalNumber(reverse)) {
        pairs.push({
          origin,
          destination,
          forwardDistance: forward,
          reverseDistance: reverse,
        })
      }
    }
  }
  return pairs
}

function buildRouteLegs(
  route: RouteResponse,
  request: OptimizationRequest,
  vehicle: VehicleRequest | undefined,
): readonly RouteLegViewModel[] {
  const sequence = route.sequence
  if (sequence.length < 2) {
    return []
  }

  const variableRate = vehicle
    ? parseDecimalNumber(vehicle.cost_profile.variable_cost_per_distance.amount)
    : 0
  const currency =
    route.cost_breakdown.total_cost.currency ||
    vehicle?.cost_profile.fixed_cost.currency ||
    'BRL'

  const demandByDelivery = new Map<string, number>()
  request.deliveries.forEach((delivery) => {
    demandByDelivery.set(
      delivery.delivery_id,
      parseDecimalNumber(delivery.demand.value),
    )
  })

  const stopOrderByDelivery = new Map<string, number>()
  route.stops.forEach((stop) => {
    stopOrderByDelivery.set(stop.delivery_id, stop.sequence_order)
  })

  let cargoOnBoard = parseDecimalNumber(route.total_load)
  const legs: RouteLegViewModel[] = []

  for (let index = 0; index < sequence.length - 1; index += 1) {
    const from = sequence[index]
    const to = sequence[index + 1]
    if (!from || !to) {
      continue
    }

    const isReturn =
      index === sequence.length - 2 && to === route.origin_depot_id
    const stopMatch = !isReturn
      ? route.stops.find((stop) => stop.delivery_id === to)
      : undefined
    const matrixForward = lookupMatrixDistance(request.travel_matrix, from, to)
    const matrixReverse = lookupMatrixDistance(request.travel_matrix, to, from)

    const rawDistance = stopMatch?.leg_distance ?? matrixForward ?? '0'
    const distanceKm = parseDecimalNumber(rawDistance)
    const reverseDistanceKm =
      matrixReverse !== null ? parseDecimalNumber(matrixReverse) : null
    const isAsymmetric =
      reverseDistanceKm !== null && Math.abs(distanceKm - reverseDistanceKm) > 1e-9

    const deliveredHere = isReturn ? 0 : (demandByDelivery.get(to) ?? 0)
    const loadAfter = Math.max(0, cargoOnBoard - deliveredHere)

    legs.push({
      id: `${route.vehicle_id}-${index}`,
      vehicleId: route.vehicle_id,
      from,
      to,
      distanceKm,
      distanceLabel: formatDecimalTrimmed(rawDistance),
      reverseDistanceKm,
      reverseDistanceLabel:
        matrixReverse !== null ? formatDecimalTrimmed(matrixReverse) : null,
      isAsymmetric,
      loadOnBoard: cargoOnBoard,
      loadAfter,
      legVariableCost: distanceKm * variableRate,
      variableRate,
      currency,
      isReturn,
      stopSequenceOrder: stopOrderByDelivery.get(to) ?? null,
    })

    cargoOnBoard = loadAfter
  }

  return legs
}

export function buildRouteViewModels(
  request: OptimizationRequest,
  response: OptimizationResponse | null,
): readonly RouteViewModel[] {
  if (!response || response.routes.length === 0) {
    return []
  }

  const identityMap = getVehicleIdentityMap(request.vehicles)
  const vehicleById = new Map<string, VehicleRequest>()
  request.vehicles.forEach((vehicle) => {
    vehicleById.set(vehicle.vehicle_id, vehicle)
  })

  return response.routes.map((route, routeIndex) => {
    const vehicle = vehicleById.get(route.vehicle_id)
    const fallbackSlot = VEHICLE_PALETTE[routeIndex % VEHICLE_PALETTE.length]
    const identity: VehicleVisualIdentity = identityMap[route.vehicle_id] ?? {
      vehicleId: route.vehicle_id,
      color: fallbackSlot?.color ?? '#2868A8',
      softBg: fallbackSlot?.softBg ?? '#EBF2F9',
      shape: fallbackSlot?.shape ?? 'circle',
    }

    const totalLoad = parseDecimalNumber(route.total_load)
    const capacity = vehicle ? parseDecimalNumber(vehicle.capacity.value) : 0
    const utilizationPct =
      capacity > 0 ? Math.round((totalLoad / capacity) * 100) : 0
    const totalDistance = parseDecimalNumber(route.total_distance)

    return {
      vehicleId: route.vehicle_id,
      originDepotId: route.origin_depot_id,
      destinationDepotId: route.destination_depot_id,
      stops: route.stops.map((stop) => stop.delivery_id),
      sequence: route.sequence,
      legs: buildRouteLegs(route, request, vehicle),
      totalLoad,
      capacity,
      utilizationPct,
      isOverCapacity: capacity > 0 && totalLoad > capacity,
      totalDistance,
      totalDistanceLabel: formatDecimalTrimmed(route.total_distance),
      fixedCost: parseDecimalNumber(route.cost_breakdown.fixed_cost.amount),
      variableCost: parseDecimalNumber(route.cost_breakdown.variable_cost.amount),
      totalCost: parseDecimalNumber(route.cost_breakdown.total_cost.amount),
      currency: route.cost_breakdown.total_cost.currency,
      capacityUnit: response.capacity_unit,
      distanceUnit: response.distance_unit,
      identity,
    }
  })
}

export function computeSchematicPositions(
  request: OptimizationRequest,
): Readonly<Record<string, NormalizedNodePosition>> {
  const depotId = request.depot.depot_id
  const locationIds = request.travel_matrix.location_ids

  const matchesBenchmarkNodes =
    locationIds.length === 6 &&
    locationIds.every((id) => id in BENCHMARK_SCHEMATIC_POSITIONS)

  if (matchesBenchmarkNodes) {
    return BENCHMARK_SCHEMATIC_POSITIONS
  }

  const positions: Record<string, NormalizedNodePosition> = {
    [depotId]: { x: 0.5, y: 0.52 },
  }
  const deliveryIds = locationIds.filter((id) => id !== depotId)
  const total = Math.max(1, deliveryIds.length)

  deliveryIds.forEach((id, index) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * index) / total
    positions[id] = {
      x: 0.5 + 0.36 * Math.cos(angle),
      y: 0.52 + 0.38 * Math.sin(angle),
    }
  })

  return positions
}

export interface ScenarioTotals {
  readonly totalDemand: number
  readonly totalCapacity: number
  readonly mandatoryCount: number
  readonly optionalCount: number
  readonly capacityUnit: string
  readonly distanceUnit: string
  readonly currency: string
}

export function computeScenarioTotals(
  request: OptimizationRequest,
): ScenarioTotals {
  const totalDemand = request.deliveries.reduce(
    (sum, delivery) => sum + parseDecimalNumber(delivery.demand.value),
    0,
  )
  const totalCapacity = request.vehicles.reduce(
    (sum, vehicle) => sum + parseDecimalNumber(vehicle.capacity.value),
    0,
  )
  const mandatoryCount = request.deliveries.filter(
    (delivery) => delivery.is_mandatory !== false,
  ).length
  const optionalCount = request.deliveries.length - mandatoryCount

  return {
    totalDemand,
    totalCapacity,
    mandatoryCount,
    optionalCount,
    capacityUnit: request.vehicles[0]?.capacity.unit ?? 'kg',
    distanceUnit: request.travel_matrix.distance_unit ?? 'km',
    currency:
      request.vehicles[0]?.cost_profile.fixed_cost.currency ?? 'BRL',
  }
}

export interface CostShares {
  readonly fixedPct: number
  readonly variablePct: number
  readonly penaltyPct: number
}

export function computeCostShares(
  fixed: number,
  variable: number,
  penalty: number,
): CostShares {
  const total = fixed + variable + penalty
  if (total <= 0) {
    return { fixedPct: 0, variablePct: 0, penaltyPct: 0 }
  }
  const fixedPct = Math.round((fixed / total) * 1000) / 10
  const variablePct = Math.round((variable / total) * 1000) / 10
  const penaltyPct = Math.max(
    0,
    Math.round((100 - fixedPct - variablePct) * 10) / 10,
  )
  return { fixedPct, variablePct, penaltyPct }
}

/**
 * Pure selection transition when choosing or clearing a vehicle filter.
 * - Preserves `legId` and `nodeId` when they remain compatible with the newly
 *   selected vehicle (or when clearing the vehicle filter to show all routes).
 * - Clears `legId` and `nodeId` whenever they belonged to a different vehicle
 *   so residual highlights and stale Inspector Pill details are removed.
 */
export function applyVehicleSelection(
  previous: StudioSelection,
  nextVehicleId: string | null,
  routes: readonly RouteViewModel[],
): StudioSelection {
  if (nextVehicleId === null) {
    return {
      ...previous,
      vehicleId: null,
    }
  }

  const targetRoute = routes.find((route) => route.vehicleId === nextVehicleId)
  const legCompatible =
    previous.legId !== null &&
    (targetRoute?.legs.some((leg) => leg.id === previous.legId) ?? false)
  const nodeCompatible =
    previous.nodeId !== null &&
    targetRoute !== undefined &&
    (previous.nodeId === targetRoute.originDepotId ||
      targetRoute.stops.includes(previous.nodeId))

  return {
    vehicleId: nextVehicleId,
    legId: legCompatible ? previous.legId : null,
    nodeId: nodeCompatible ? previous.nodeId : null,
  }
}
