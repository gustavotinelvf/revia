import type {
  CoordinateOutput,
  RouteEnrichmentResponse,
  RouteGeometryFailureResponse,
} from '../types/geographic'
import type { DecimalString } from '../types/optimization'
import type {
  GeographicLocationRecord,
  RouteViewModel,
  StudioSelection,
  VehicleShape,
} from '../types/workspace'

/**
 * Default OpenFreeMap basemap style (clean, light, low-clutter Positron style
 * tailored for ReVia's Mineral & Earth operational visual hierarchy).
 */
export const DEFAULT_OPENFREEMAP_STYLE_URL =
  'https://tiles.openfreemap.org/styles/positron'

/**
 * Neutral macro camera viewport used ONLY when a geographic scenario has zero
 * confirmed coordinates. Never persisted in workspace state or treated as a
 * depot/delivery location.
 */
export const DEFAULT_EMPTY_MAP_CAMERA = {
  center: [-51.9, -14.2] as readonly [number, number],
  zoom: 3.6,
} as const

/**
 * Minimum displacement (in km) on an existing confirmed location required to
 * treat a coordinate update as a structural relocation (e.g., switching city)
 * rather than fine-tuning a marker or road snapping.
 */
export const CITY_SHIFT_THRESHOLD_KM = 5

const STRICT_DECIMAL_COORDINATE_PATTERN = /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/

/**
 * Cartographic runtime status isolated strictly inside the map layer
 * (never mixed into global workspace state).
 */
export type MapRuntimeStatus =
  | 'loading'
  | 'ready'
  | 'tile_degraded'
  | 'local_visual_fallback'
  | 'webgl_unavailable'

export type MapErrorClassification = 'fatal_style_error' | 'transient_tile_error'

export interface MapErrorSignal {
  readonly styleLoaded: boolean
  readonly sourceId?: string | null
  readonly status?: number | null
  readonly message?: string | null
}

export interface GeoJsonLineStringFeature<TProps> {
  readonly type: 'Feature'
  readonly geometry: {
    readonly type: 'LineString'
    readonly coordinates: readonly (readonly [number, number])[]
  }
  readonly properties: TProps
}

export interface GeoJsonPointFeature<TProps> {
  readonly type: 'Feature'
  readonly geometry: {
    readonly type: 'Point'
    readonly coordinates: readonly [number, number]
  }
  readonly properties: TProps
}

export interface GeoJsonFeatureCollection<TFeature> {
  readonly type: 'FeatureCollection'
  readonly features: readonly TFeature[]
}

export interface RouteLineFeatureProperties {
  readonly vehicleId: string
  readonly color: string
  readonly isSelected: boolean
  readonly isDimmed: boolean
}

export interface SnapConnectorFeatureProperties {
  readonly locationId: string
  readonly hasDistanceWarning: boolean
  readonly snapDistanceMeters: DecimalString | null
}

export interface OriginalPointFeatureProperties {
  readonly locationId: string
  readonly hasDistanceWarning: boolean
}

export type GeographicBoundsResult =
  | { readonly kind: 'empty' }
  | {
      readonly kind: 'single'
      readonly center: readonly [number, number]
    }
  | {
      readonly kind: 'bounds'
      readonly sw: readonly [number, number]
      readonly ne: readonly [number, number]
    }

export interface CameraAutoFitSnapshot {
  readonly confirmedIds: readonly string[]
  readonly coordinatesById: Readonly<Record<string, readonly [number, number]>>
  readonly routeGeometryIds: readonly string[]
  readonly bounds: GeographicBoundsResult
}

export interface MissingRouteGeometrySummary {
  readonly missingVehicleIds: readonly string[]
  readonly failures: readonly RouteGeometryFailureResponse[]
}

export interface LocalVisualFallbackStyle {
  readonly version: 8
  readonly name: string
  readonly sources: Readonly<Record<string, never>>
  readonly layers: readonly [
    {
      readonly id: string
      readonly type: 'background'
      readonly paint: {
        readonly 'background-color': string
      }
    },
  ]
}

export function resolveMapStyleUrl(rawEnvUrl?: string): string {
  const trimmed = rawEnvUrl?.trim() ?? ''
  if (trimmed.length === 0) {
    return DEFAULT_OPENFREEMAP_STYLE_URL
  }
  try {
    const parsed = new URL(trimmed)
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return trimmed
    }
  } catch {
    return DEFAULT_OPENFREEMAP_STYLE_URL
  }
  return DEFAULT_OPENFREEMAP_STYLE_URL
}

export function readConfiguredMapStyleUrl(): string {
  const meta = import.meta as ImportMeta & {
    readonly env?: { readonly VITE_MAP_STYLE_URL?: string }
  }
  return resolveMapStyleUrl(meta.env?.VITE_MAP_STYLE_URL)
}

/**
 * Minimal local visual fallback style used ONLY when the configured basemap
 * style fails to initialize. Renders a neutral Mineral & Earth canvas so real
 * WGS84 route geometries and interactive pins remain usable without claiming
 * street or offline tile availability.
 */
export function createLocalVisualFallbackStyle(): LocalVisualFallbackStyle {
  return {
    version: 8,
    name: 'ReVia Local Visual Fallback',
    sources: {},
    layers: [
      {
        id: 'revia-fallback-background',
        type: 'background',
        paint: {
          'background-color': '#F3F0E9',
        },
      },
    ],
  }
}

/**
 * Distinguishes fatal style-load errors (which require switching to the local
 * visual fallback) from transient/point tile errors (which must NEVER tear
 * down an already-loaded basemap style).
 */
export function classifyMapError(
  signal: MapErrorSignal,
): MapErrorClassification {
  if (signal.styleLoaded) {
    return 'transient_tile_error'
  }
  const hasSourceId =
    typeof signal.sourceId === 'string' && signal.sourceId.trim().length > 0
  if (hasSourceId) {
    return 'transient_tile_error'
  }
  return 'fatal_style_error'
}

export function formatMapCoordinateDecimal(
  value: number,
  min: number,
  max: number,
): DecimalString | null {
  if (!Number.isFinite(value) || value < min || value > max) {
    return null
  }
  const fixed = value.toFixed(6)
  return fixed === '-0.000000' ? '0.000000' : fixed
}

/**
 * Wraps any finite longitude into WGS84 [-180, 180] (matching MapLibre's
 * LngLat.wrap() semantics while preserving exact 180 and -180 endpoints).
 */
export function normalizeWrappedLongitude(lng: number): number | null {
  if (!Number.isFinite(lng)) {
    return null
  }
  if (lng === 180 || lng === -180) {
    return lng
  }
  const wrapped = ((((lng + 180) % 360) + 360) % 360) - 180
  return wrapped === -180 && lng > 0 ? 180 : wrapped
}

export function toMapCoordinateOutput(
  lng: number,
  lat: number,
): CoordinateOutput | null {
  const latitude = formatMapCoordinateDecimal(lat, -90, 90)
  const longitude = formatMapCoordinateDecimal(lng, -180, 180)
  if (latitude === null || longitude === null) {
    return null
  }
  return { latitude, longitude }
}

/**
 * Normalizes horizontal world-wrapped longitudes (e.g., -220.5 -> 139.5,
 * 320 -> -40) before converting to exact 6-decimal WGS84 strings. Latitude is
 * never wrapped and is strictly validated within [-90, 90].
 */
export function toWrappedMapCoordinateOutput(
  lng: number,
  lat: number,
): CoordinateOutput | null {
  const wrappedLng = normalizeWrappedLongitude(lng)
  if (wrappedLng === null) {
    return null
  }
  return toMapCoordinateOutput(wrappedLng, lat)
}

/**
 * Strict WGS84 coordinate decimal parser that NEVER coerces empty, blank,
 * or non-numeric strings to 0.
 */
function parseStrictCoordinateDecimal(
  raw: DecimalString | null | undefined,
): number | null {
  if (typeof raw !== 'string') {
    return null
  }
  const trimmed = raw.trim()
  if (!STRICT_DECIMAL_COORDINATE_PATTERN.test(trimmed)) {
    return null
  }
  const parsed = Number(trimmed)
  return Number.isFinite(parsed) ? parsed : null
}

function toFiniteLngLat(
  coordinate: CoordinateOutput | null,
): readonly [number, number] | null {
  if (!coordinate) {
    return null
  }
  const lon = parseStrictCoordinateDecimal(coordinate.longitude)
  const lat = parseStrictCoordinateDecimal(coordinate.latitude)
  if (
    lon === null ||
    lat === null ||
    lat < -90 ||
    lat > 90 ||
    lon < -180 ||
    lon > 180
  ) {
    return null
  }
  return [lon, lat]
}

export function resolveActiveRouteVehicleId(
  selection: StudioSelection,
  routes: readonly RouteViewModel[],
): string | null {
  if (selection.vehicleId !== null) {
    return selection.vehicleId
  }
  if (selection.legId !== null) {
    for (const route of routes) {
      if (route.legs.some((leg) => leg.id === selection.legId)) {
        return route.vehicleId
      }
    }
  }
  return null
}

export function resolveSelectedLegEndpoints(
  selection: StudioSelection,
  routes: readonly RouteViewModel[],
): readonly [string, string] | null {
  if (selection.legId === null) {
    return null
  }
  for (const route of routes) {
    const leg = route.legs.find((item) => item.id === selection.legId)
    if (leg) {
      return [leg.from, leg.to]
    }
  }
  return null
}

function isValidLineStringCoordinates(
  coordinates: readonly (readonly [number, number])[],
): boolean {
  if (coordinates.length < 2) {
    return false
  }
  return coordinates.every(
    (pair) =>
      pair.length >= 2 &&
      Number.isFinite(pair[0]) &&
      Number.isFinite(pair[1]) &&
      pair[0] >= -180 &&
      pair[0] <= 180 &&
      pair[1] >= -90 &&
      pair[1] <= 90,
  )
}

/**
 * Builds a pure GeoJSON FeatureCollection exclusively from real road geometries
 * returned by the backend in `enrichment.route_geometries`.
 * Never fabricates straight-line segments for routes with missing/failed geometry.
 */
export function buildRoutesFeatureCollection(
  routes: readonly RouteViewModel[],
  enrichment: RouteEnrichmentResponse | null,
  selection: StudioSelection,
): GeoJsonFeatureCollection<
  GeoJsonLineStringFeature<RouteLineFeatureProperties>
> {
  if (!enrichment || routes.length === 0) {
    return { type: 'FeatureCollection', features: [] }
  }

  const activeVehicleId = resolveActiveRouteVehicleId(selection, routes)
  const features: GeoJsonLineStringFeature<RouteLineFeatureProperties>[] = []

  for (const route of routes) {
    const geometry = enrichment.route_geometries[route.vehicleId]
    if (!geometry) {
      continue
    }
    if (
      geometry.geojson.type !== 'LineString' ||
      !isValidLineStringCoordinates(geometry.geojson.coordinates)
    ) {
      continue
    }

    const isSelected = activeVehicleId === route.vehicleId
    const isDimmed =
      selection.vehicleId !== null && selection.vehicleId !== route.vehicleId

    features.push({
      type: 'Feature',
      geometry: {
        type: 'LineString',
        coordinates: geometry.geojson.coordinates,
      },
      properties: {
        vehicleId: route.vehicleId,
        color: route.identity.color,
        isSelected,
        isDimmed,
      },
    })
  }

  return {
    type: 'FeatureCollection',
    features,
  }
}

export function buildSnapConnectorsFeatureCollection(
  locations: readonly GeographicLocationRecord[],
): GeoJsonFeatureCollection<
  GeoJsonLineStringFeature<SnapConnectorFeatureProperties>
> {
  const features: GeoJsonLineStringFeature<SnapConnectorFeatureProperties>[] = []

  for (const record of locations) {
    if (!record.isConfirmed || record.snapPhase !== 'snapped') {
      continue
    }
    const orig = toFiniteLngLat(record.originalCoordinate)
    const snapped = toFiniteLngLat(record.snappedCoordinate)
    if (!orig || !snapped) {
      continue
    }
    const isDistinct =
      Math.abs(orig[0] - snapped[0]) > 1e-8 ||
      Math.abs(orig[1] - snapped[1]) > 1e-8
    if (!isDistinct) {
      continue
    }
    features.push({
      type: 'Feature',
      geometry: {
        type: 'LineString',
        coordinates: [orig, snapped],
      },
      properties: {
        locationId: record.locationId,
        hasDistanceWarning: record.hasDistanceWarning,
        snapDistanceMeters: record.snapDistanceMeters,
      },
    })
  }

  return {
    type: 'FeatureCollection',
    features,
  }
}

export function buildOriginalPointsFeatureCollection(
  locations: readonly GeographicLocationRecord[],
): GeoJsonFeatureCollection<
  GeoJsonPointFeature<OriginalPointFeatureProperties>
> {
  const features: GeoJsonPointFeature<OriginalPointFeatureProperties>[] = []

  for (const record of locations) {
    if (!record.isConfirmed || record.snapPhase !== 'snapped') {
      continue
    }
    const orig = toFiniteLngLat(record.originalCoordinate)
    const snapped = toFiniteLngLat(record.snappedCoordinate)
    if (!orig || !snapped) {
      continue
    }
    const isDistinct =
      Math.abs(orig[0] - snapped[0]) > 1e-8 ||
      Math.abs(orig[1] - snapped[1]) > 1e-8
    if (!isDistinct) {
      continue
    }
    features.push({
      type: 'Feature',
      geometry: {
        type: 'Point',
        coordinates: orig,
      },
      properties: {
        locationId: record.locationId,
        hasDistanceWarning: record.hasDistanceWarning,
      },
    })
  }

  return {
    type: 'FeatureCollection',
    features,
  }
}

/**
 * Resolves the authoritative display coordinate for a confirmed location marker:
 * - Snapped coordinate when road snapping succeeded.
 * - Original coordinate while snapping is in flight or failed (allowing drag retry).
 * - null when unconfirmed or invalid (never invents coordinates or [0, 0]).
 */
export function resolveLocationMarkerLngLat(
  record: GeographicLocationRecord,
): readonly [number, number] | null {
  if (!record.isConfirmed) {
    return null
  }
  if (record.snapPhase === 'snapped' && record.snappedCoordinate !== null) {
    return toFiniteLngLat(record.snappedCoordinate)
  }
  return toFiniteLngLat(record.originalCoordinate)
}

export function computeGeographicBounds(
  locations: readonly GeographicLocationRecord[],
  enrichment: RouteEnrichmentResponse | null,
): GeographicBoundsResult {
  const points: (readonly [number, number])[] = []

  for (const record of locations) {
    if (!record.isConfirmed) {
      continue
    }
    const orig = toFiniteLngLat(record.originalCoordinate)
    if (orig) {
      points.push(orig)
    }
    const snapped = toFiniteLngLat(record.snappedCoordinate)
    if (snapped) {
      points.push(snapped)
    }
  }

  if (enrichment) {
    for (const geometry of Object.values(enrichment.route_geometries)) {
      if (
        geometry.geojson.type === 'LineString' &&
        isValidLineStringCoordinates(geometry.geojson.coordinates)
      ) {
        for (const pair of geometry.geojson.coordinates) {
          points.push(pair)
        }
      }
    }
  }

  if (points.length === 0) {
    return { kind: 'empty' }
  }

  let minLon = Infinity
  let maxLon = -Infinity
  let minLat = Infinity
  let maxLat = -Infinity

  for (const [lon, lat] of points) {
    if (lon < minLon) minLon = lon
    if (lon > maxLon) maxLon = lon
    if (lat < minLat) minLat = lat
    if (lat > maxLat) maxLat = lat
  }

  if (
    Math.abs(maxLon - minLon) <= 1e-6 &&
    Math.abs(maxLat - minLat) <= 1e-6
  ) {
    return {
      kind: 'single',
      center: [minLon, minLat],
    }
  }

  return {
    kind: 'bounds',
    sw: [minLon, minLat],
    ne: [maxLon, maxLat],
  }
}

function computeApproxDistanceKm(
  a: readonly [number, number],
  b: readonly [number, number],
): number {
  const latMidRad = (((a[1] + b[1]) / 2) * Math.PI) / 180
  const dLatKm = (b[1] - a[1]) * 111.32
  let dLonDeg = Math.abs(b[0] - a[0])
  if (dLonDeg > 180) {
    dLonDeg = 360 - dLonDeg
  }
  const dLonKm = dLonDeg * 111.32 * Math.cos(latMidRad)
  return Math.hypot(dLatKm, dLonKm)
}

function areStringArraysEqual(
  a: readonly string[],
  b: readonly string[],
): boolean {
  if (a.length !== b.length) {
    return false
  }
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) {
      return false
    }
  }
  return true
}

export function buildCameraAutoFitSnapshot(
  locations: readonly GeographicLocationRecord[],
  enrichment: RouteEnrichmentResponse | null,
): CameraAutoFitSnapshot {
  const confirmedIds: string[] = []
  const coordinatesById: Record<string, readonly [number, number]> = {}

  for (const record of locations) {
    const pos = resolveLocationMarkerLngLat(record)
    if (pos) {
      confirmedIds.push(record.locationId)
      coordinatesById[record.locationId] = pos
    }
  }

  const routeGeometryIds = enrichment
    ? Object.entries(enrichment.route_geometries)
        .filter(
          ([, geometry]) =>
            geometry.geojson.type === 'LineString' &&
            isValidLineStringCoordinates(geometry.geojson.coordinates),
        )
        .map(([vehicleId]) => vehicleId)
        .sort()
    : []

  return {
    confirmedIds,
    coordinatesById,
    routeGeometryIds,
    bounds: computeGeographicBounds(locations, enrichment),
  }
}

/**
 * Decides whether the map camera should automatically re-frame:
 * - True on initial framing (empty -> non-empty), structural additions/removals
 *   of confirmed locations, new route geometries, or a major city/regional shift
 *   (>= CITY_SHIFT_THRESHOLD_KM).
 * - False on fine-tuning marker drags or post-snap coordinate adjustments so
 *   operator zoom/pan is preserved.
 */
export function shouldAutoFitCamera(
  previous: CameraAutoFitSnapshot | null,
  next: CameraAutoFitSnapshot,
): boolean {
  if (next.bounds.kind === 'empty') {
    return false
  }
  if (previous === null || previous.bounds.kind === 'empty') {
    return true
  }
  if (!areStringArraysEqual(previous.confirmedIds, next.confirmedIds)) {
    return true
  }
  if (
    next.routeGeometryIds.length > 0 &&
    !areStringArraysEqual(previous.routeGeometryIds, next.routeGeometryIds)
  ) {
    return true
  }

  for (const locationId of next.confirmedIds) {
    const prevCoord = previous.coordinatesById[locationId]
    const nextCoord = next.coordinatesById[locationId]
    if (!prevCoord || !nextCoord) {
      return true
    }
    if (computeApproxDistanceKm(prevCoord, nextCoord) >= CITY_SHIFT_THRESHOLD_KM) {
      return true
    }
  }

  return false
}

/**
 * Structural bounds signature for coarse-grained comparison: captures the set
 * of confirmed location IDs, coarse ~11 km city buckets, and available route
 * geometry vehicle IDs (deliberately invariant to sub-kilometer fine-tuning).
 */
export function computeBoundsSignature(
  locations: readonly GeographicLocationRecord[],
  enrichment: RouteEnrichmentResponse | null,
): string {
  const locTokens: string[] = []
  for (const record of locations) {
    const pos = resolveLocationMarkerLngLat(record)
    if (pos) {
      locTokens.push(
        `${record.locationId}:${pos[0].toFixed(1)},${pos[1].toFixed(1)}`,
      )
    }
  }
  const routeKeys = enrichment
    ? Object.keys(enrichment.route_geometries).sort().join(',')
    : ''
  return `${locTokens.join('|')}#${routeKeys}`
}

export function summarizeMissingRouteGeometries(
  routes: readonly RouteViewModel[],
  enrichment: RouteEnrichmentResponse | null,
): MissingRouteGeometrySummary {
  if (!enrichment || routes.length === 0) {
    return { missingVehicleIds: [], failures: [] }
  }
  const missingVehicleIds = routes
    .map((route) => route.vehicleId)
    .filter((vehicleId) => {
      const geometry = enrichment.route_geometries[vehicleId]
      return (
        !geometry ||
        geometry.geojson.type !== 'LineString' ||
        !isValidLineStringCoordinates(geometry.geojson.coordinates)
      )
    })

  return {
    missingVehicleIds,
    failures: enrichment.failures,
  }
}

export type MapLegendItemKind =
  | 'depot'
  | 'confirmed_stop'
  | 'vehicle_route'
  | 'snap_connector'
  | 'snap_distance_warning'
  | 'snap_error'
  | 'unserved_delivery'

export interface MapLegendItem {
  readonly id: string
  readonly kind: MapLegendItemKind
  readonly label: string
  readonly color?: string
  readonly shape?: VehicleShape
}

export interface BuildMapLegendInput {
  readonly locations: readonly GeographicLocationRecord[]
  readonly routes: readonly RouteViewModel[]
  readonly enrichment: RouteEnrichmentResponse | null
  readonly unservedIds: ReadonlySet<string>
  readonly hasSnapConnectors: boolean
}

/**
 * Builds contextual legend entries strictly for elements currently represented
 * on the map. Never lists routes whose GeoJSON geometry is missing/invalid and
 * never fabricates legend entries on an empty map.
 */
export function buildMapLegendItems(
  input: BuildMapLegendInput,
): readonly MapLegendItem[] {
  const renderedLocations = input.locations.filter(
    (record) => resolveLocationMarkerLngLat(record) !== null,
  )
  if (renderedLocations.length === 0) {
    return []
  }

  const items: MapLegendItem[] = []

  if (renderedLocations.some((record) => record.kind === 'depot')) {
    items.push({
      id: 'depot',
      kind: 'depot',
      label: 'Depot',
    })
  }

  const assignedDeliveryIds = new Set<string>()
  for (const route of input.routes) {
    for (const stopId of route.stops) {
      assignedDeliveryIds.add(stopId)
    }

    const geometry = input.enrichment?.route_geometries[route.vehicleId]
    if (
      geometry &&
      geometry.geojson.type === 'LineString' &&
      isValidLineStringCoordinates(geometry.geojson.coordinates)
    ) {
      items.push({
        id: `route-${route.vehicleId}`,
        kind: 'vehicle_route',
        label: `Route ${route.vehicleId}`,
        color: route.identity.color,
        shape: route.identity.shape,
      })
    }
  }

  const hasUnassignedConfirmedDelivery = renderedLocations.some(
    (record) =>
      record.kind === 'delivery' &&
      !input.unservedIds.has(record.locationId) &&
      !assignedDeliveryIds.has(record.locationId),
  )
  if (hasUnassignedConfirmedDelivery) {
    items.push({
      id: 'confirmed-stop',
      kind: 'confirmed_stop',
      label: 'Confirmed delivery',
    })
  }

  if (input.hasSnapConnectors) {
    items.push({
      id: 'snap-connector',
      kind: 'snap_connector',
      label: 'Original → road-snapped',
    })
  }

  if (
    renderedLocations.some(
      (record) => record.snapPhase === 'snapped' && record.hasDistanceWarning,
    )
  ) {
    items.push({
      id: 'snap-distance-warning',
      kind: 'snap_distance_warning',
      label: 'Snap offset > 500 m',
    })
  }

  if (renderedLocations.some((record) => record.snapPhase === 'error')) {
    items.push({
      id: 'snap-error',
      kind: 'snap_error',
      label: 'Road snap failed',
    })
  }

  if (
    renderedLocations.some(
      (record) =>
        record.kind === 'delivery' && input.unservedIds.has(record.locationId),
    )
  ) {
    items.push({
      id: 'unserved-delivery',
      kind: 'unserved_delivery',
      label: 'Unserved delivery',
    })
  }

  return items
}
