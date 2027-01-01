import assert from 'node:assert/strict'
import test from 'node:test'

import type { RouteEnrichmentResponse } from '../src/types/geographic.ts'
import type {
  GeographicLocationRecord,
  RouteViewModel,
} from '../src/types/workspace.ts'
import {
  DEFAULT_OPENFREEMAP_STYLE_URL,
  buildCameraAutoFitSnapshot,
  buildMapLegendItems,
  buildOriginalPointsFeatureCollection,
  buildRoutesFeatureCollection,
  buildSnapConnectorsFeatureCollection,
  classifyMapError,
  computeBoundsSignature,
  computeGeographicBounds,
  createLocalVisualFallbackStyle,
  normalizeWrappedLongitude,
  resolveActiveRouteVehicleId,
  resolveLocationMarkerLngLat,
  resolveMapStyleUrl,
  resolveSelectedLegEndpoints,
  shouldAutoFitCamera,
  summarizeMissingRouteGeometries,
  toMapCoordinateOutput,
  toWrappedMapCoordinateOutput,
} from '../src/utils/geographicMapData.ts'
import {
  applySnapResponse,
  createInitialGeographicDraft,
  getOrderedGeographicLocations,
  updateLocationInDraft,
  validateAndConfirmManualCoordinates,
} from '../src/utils/geographicViewModel.ts'

function makeRouteViewModel(vehicleId: string, color: string): RouteViewModel {
  return {
    vehicleId,
    originDepotId: 'D',
    destinationDepotId: 'D',
    stops: ['C1'],
    sequence: ['D', 'C1', 'D'],
    legs: [
      {
        id: `${vehicleId}-0`,
        vehicleId,
        from: 'D',
        to: 'C1',
        distanceKm: 2.5,
        distanceLabel: '2.5',
        reverseDistanceKm: 2.7,
        reverseDistanceLabel: '2.7',
        isAsymmetric: true,
        loadOnBoard: 120,
        loadAfter: 0,
        legVariableCost: 5,
        variableRate: 2,
        currency: 'BRL',
        isReturn: false,
        stopSequenceOrder: 1,
      },
      {
        id: `${vehicleId}-1`,
        vehicleId,
        from: 'C1',
        to: 'D',
        distanceKm: 2.7,
        distanceLabel: '2.7',
        reverseDistanceKm: 2.5,
        reverseDistanceLabel: '2.5',
        isAsymmetric: true,
        loadOnBoard: 0,
        loadAfter: 0,
        legVariableCost: 5.4,
        variableRate: 2,
        currency: 'BRL',
        isReturn: true,
        stopSequenceOrder: null,
      },
    ],
    totalLoad: 120,
    capacity: 500,
    utilizationPct: 24,
    isOverCapacity: false,
    totalDistance: 5.2,
    totalDistanceLabel: '5.2',
    fixedCost: 100,
    variableCost: 10.4,
    totalCost: 110.4,
    currency: 'BRL',
    capacityUnit: 'kg',
    distanceUnit: 'km',
    identity: {
      vehicleId,
      color,
      softBg: '#EBF2F9',
      shape: 'circle',
    },
  }
}

function makeConfirmedSnappedLocation(
  locationId: string,
  original: { readonly latitude: string; readonly longitude: string },
  snapped: { readonly latitude: string; readonly longitude: string },
  distanceMeters: string,
): GeographicLocationRecord {
  const draft = createInitialGeographicDraft()
  const updated = updateLocationInDraft(draft, locationId, (record) => {
    const confirmed = validateAndConfirmManualCoordinates(
      record,
      original.latitude,
      original.longitude,
    )
    assert.equal(confirmed.ok, true)
    if (!confirmed.ok) {
      throw new Error('Expected valid fixture coordinate.')
    }
    return applySnapResponse(confirmed.record, {
      original_coordinate: original,
      snapped_coordinate: snapped,
      snap_distance_meters: distanceMeters,
      road_name: 'Av. Orlando Oliveira Pires',
      warnings:
        Number(distanceMeters) > 500
          ? [{ code: 'SNAP_DISTANCE_EXCEEDED', message: 'Over 500 m.' }]
          : [],
      has_distance_warning: Number(distanceMeters) > 500,
    })
  })
  const loc = updated.locations[locationId]
  assert.ok(loc)
  return loc
}

test('resolveMapStyleUrl defaults to OpenFreeMap Positron and rejects malformed URLs', () => {
  assert.equal(
    DEFAULT_OPENFREEMAP_STYLE_URL,
    'https://tiles.openfreemap.org/styles/positron',
  )
  assert.equal(resolveMapStyleUrl(undefined), DEFAULT_OPENFREEMAP_STYLE_URL)
  assert.equal(resolveMapStyleUrl('   '), DEFAULT_OPENFREEMAP_STYLE_URL)
  assert.equal(resolveMapStyleUrl('ftp://invalid'), DEFAULT_OPENFREEMAP_STYLE_URL)
  assert.equal(resolveMapStyleUrl('https://'), DEFAULT_OPENFREEMAP_STYLE_URL)
  assert.equal(
    resolveMapStyleUrl('http://bad host/style.json'),
    DEFAULT_OPENFREEMAP_STYLE_URL,
  )
  assert.equal(
    resolveMapStyleUrl(' https://tiles.openfreemap.org/styles/liberty '),
    'https://tiles.openfreemap.org/styles/liberty',
  )
})

test('createLocalVisualFallbackStyle provides a minimal local background style with zero street/tile claims', () => {
  const style = createLocalVisualFallbackStyle()
  assert.equal(style.version, 8)
  assert.deepEqual(style.sources, {})
  assert.equal(style.layers.length, 1)
  assert.equal(style.layers[0].type, 'background')
  assert.equal(style.layers[0].paint['background-color'], '#F3F0E9')
})

test('classifyMapError separates fatal style failures from transient tile errors', () => {
  assert.equal(
    classifyMapError({
      styleLoaded: false,
      sourceId: null,
      status: 503,
      message: 'Failed to fetch style',
    }),
    'fatal_style_error',
  )
  assert.equal(
    classifyMapError({
      styleLoaded: true,
      sourceId: 'openmaptiles',
      status: 429,
      message: 'Tile rate limited',
    }),
    'transient_tile_error',
  )
  assert.equal(
    classifyMapError({
      styleLoaded: true,
      sourceId: null,
      message: 'Network hiccup',
    }),
    'transient_tile_error',
  )
  assert.equal(
    classifyMapError({
      styleLoaded: false,
      sourceId: 'openmaptiles',
      status: 404,
    }),
    'transient_tile_error',
  )
})

test('C1: malformed or empty WGS84 coordinate strings are strictly rejected and never coerced to [0, 0]', () => {
  const baseDraft = createInitialGeographicDraft()
  const baseDepot = baseDraft.locations.D
  assert.ok(baseDepot)

  const invalidCoords = [
    { latitude: '', longitude: '' },
    { latitude: '   ', longitude: '   ' },
    { latitude: 'abc', longitude: '-40.5124' },
    { latitude: '-11.1812', longitude: 'NaN' },
    { latitude: 'Infinity', longitude: '-40.5124' },
    { latitude: '95.000000', longitude: '-40.512400' },
    { latitude: '-11.181200', longitude: '-185.000000' },
  ] as const

  for (const badCoord of invalidCoords) {
    const corruptedRecord: GeographicLocationRecord = {
      ...baseDepot,
      isConfirmed: true,
      snapPhase: 'snapped',
      originalCoordinate: badCoord,
      snappedCoordinate: badCoord,
    }

    assert.equal(resolveLocationMarkerLngLat(corruptedRecord), null)
    assert.equal(
      buildSnapConnectorsFeatureCollection([corruptedRecord]).features.length,
      0,
    )
    assert.equal(
      buildOriginalPointsFeatureCollection([corruptedRecord]).features.length,
      0,
    )
    assert.deepEqual(computeGeographicBounds([corruptedRecord], null), {
      kind: 'empty',
    })
  }

  // Genuine [0, 0] coordinate remains valid when explicitly formatted as numeric zero
  const validZero: GeographicLocationRecord = {
    ...baseDepot,
    isConfirmed: true,
    snapPhase: 'snapped',
    originalCoordinate: { latitude: '0', longitude: '0' },
    snappedCoordinate: { latitude: '0.000000', longitude: '0.000000' },
  }
  assert.deepEqual(resolveLocationMarkerLngLat(validZero), [0, 0])
})

test('buildRoutesFeatureCollection renders only real backend GeoJSON across COMPLETE, PARTIAL, FAILED, SKIPPED, and filters malformed geometries', () => {
  const routes = [
    makeRouteViewModel('V1', '#2868A8'),
    makeRouteViewModel('V2', '#27816A'),
  ]

  const completeEnrichment: RouteEnrichmentResponse = {
    status: 'COMPLETE',
    route_geometries: {
      V1: {
        geojson: {
          type: 'LineString',
          coordinates: [
            [-40.51238, -11.18125],
            [-40.51794, -11.18512],
          ],
        },
        distance: '5.2',
        distance_unit: 'km',
        duration: '420',
        duration_unit: 's',
        profile: 'driving',
        snapped_waypoints: [
          { latitude: '-11.18125', longitude: '-40.51238' },
          { latitude: '-11.18512', longitude: '-40.51794' },
        ],
      },
      V2: {
        geojson: {
          type: 'LineString',
          coordinates: [
            [-40.51238, -11.18125],
            [-40.5052, -11.1948],
          ],
        },
        distance: '4.1',
        distance_unit: 'km',
        duration: '360',
        duration_unit: 's',
        profile: 'driving',
        snapped_waypoints: [
          { latitude: '-11.18125', longitude: '-40.51238' },
          { latitude: '-11.1948', longitude: '-40.5052' },
        ],
      },
    },
    failures: [],
  }

  const completeFc = buildRoutesFeatureCollection(routes, completeEnrichment, {
    vehicleId: 'V2',
    nodeId: null,
    legId: null,
  })
  assert.equal(completeFc.features.length, 2)
  assert.equal(completeFc.features[0]?.properties.vehicleId, 'V1')
  assert.equal(completeFc.features[0]?.properties.isSelected, false)
  assert.equal(completeFc.features[0]?.properties.isDimmed, true)
  assert.equal(completeFc.features[1]?.properties.vehicleId, 'V2')
  assert.equal(completeFc.features[1]?.properties.isSelected, true)
  assert.equal(completeFc.features[1]?.properties.isDimmed, false)

  const v1Geometry = completeEnrichment.route_geometries.V1
  const v2Geometry = completeEnrichment.route_geometries.V2
  assert.ok(v1Geometry)
  assert.ok(v2Geometry)

  const partialEnrichment: RouteEnrichmentResponse = {
    status: 'PARTIAL',
    route_geometries: {
      V1: v1Geometry,
    },
    failures: [
      {
        vehicle_id: 'V2',
        error_code: 'no_route',
        message: 'OSRM route lookup failed for V2.',
      },
    ],
  }

  const partialFc = buildRoutesFeatureCollection(routes, partialEnrichment, {
    vehicleId: null,
    nodeId: null,
    legId: 'V1-0',
  })
  assert.equal(partialFc.features.length, 1)
  assert.equal(partialFc.features[0]?.properties.vehicleId, 'V1')
  assert.equal(partialFc.features[0]?.properties.isSelected, true)

  const missing = summarizeMissingRouteGeometries(routes, partialEnrichment)
  assert.deepEqual(missing.missingVehicleIds, ['V2'])
  assert.equal(missing.failures.length, 1)

  const skippedFc = buildRoutesFeatureCollection(
    routes,
    { status: 'SKIPPED', route_geometries: {}, failures: [] },
    { vehicleId: null, nodeId: null, legId: null },
  )
  assert.equal(skippedFc.features.length, 0)

  const failedFc = buildRoutesFeatureCollection(
    routes,
    {
      status: 'FAILED',
      route_geometries: {},
      failures: [
        { vehicle_id: 'V1', error_code: 'provider_timeout', message: 'timeout' },
        { vehicle_id: 'V2', error_code: 'provider_timeout', message: 'timeout' },
      ],
    },
    { vehicleId: null, nodeId: null, legId: null },
  )
  assert.equal(failedFc.features.length, 0)

  // Malformed LineString (< 2 coordinates or out of bounds) is ignored
  const malformedFc = buildRoutesFeatureCollection(
    routes,
    {
      status: 'COMPLETE',
      route_geometries: {
        V1: {
          ...v1Geometry,
          geojson: { type: 'LineString', coordinates: [[-40.51, -11.18]] },
        },
        V2: {
          ...v2Geometry,
          geojson: {
            type: 'LineString',
            coordinates: [
              [-40.51, -11.18],
              [999, -11.19],
            ],
          },
        },
      },
      failures: [],
    },
    { vehicleId: null, nodeId: null, legId: null },
  )
  assert.equal(malformedFc.features.length, 0)

  assert.equal(
    resolveActiveRouteVehicleId(
      { vehicleId: null, nodeId: null, legId: 'V2-1' },
      routes,
    ),
    'V2',
  )
  assert.deepEqual(
    resolveSelectedLegEndpoints(
      { vehicleId: null, nodeId: null, legId: 'V1-0' },
      routes,
    ),
    ['D', 'C1'],
  )
})

test('buildSnapConnectorsFeatureCollection and buildOriginalPointsFeatureCollection represent displacement and > 500 m warnings accurately', () => {
  const sameCoordLoc = makeConfirmedSnappedLocation(
    'D',
    { latitude: '-11.181200', longitude: '-40.512400' },
    { latitude: '-11.181200', longitude: '-40.512400' },
    '0',
  )
  const warnedLoc = makeConfirmedSnappedLocation(
    'C1',
    { latitude: '-11.190000', longitude: '-40.505000' },
    { latitude: '-11.194800', longitude: '-40.505200' },
    '540.5',
  )

  const connectors = buildSnapConnectorsFeatureCollection([
    sameCoordLoc,
    warnedLoc,
  ])
  assert.equal(connectors.features.length, 1)
  assert.equal(connectors.features[0]?.properties.locationId, 'C1')
  assert.equal(connectors.features[0]?.properties.hasDistanceWarning, true)
  assert.deepEqual(connectors.features[0]?.geometry.coordinates, [
    [-40.505, -11.19],
    [-40.5052, -11.1948],
  ])

  const originals = buildOriginalPointsFeatureCollection([
    sameCoordLoc,
    warnedLoc,
  ])
  assert.equal(originals.features.length, 1)
  assert.equal(originals.features[0]?.properties.locationId, 'C1')
  assert.deepEqual(originals.features[0]?.geometry.coordinates, [-40.505, -11.19])
})

test('resolveLocationMarkerLngLat falls back to originalCoordinate while snapping or on snap error', () => {
  const draft = createInitialGeographicDraft()
  const depot = draft.locations.D
  assert.ok(depot)

  const snappingRecord: GeographicLocationRecord = {
    ...depot,
    isConfirmed: true,
    snapPhase: 'snapping',
    originalCoordinate: { latitude: '-11.181200', longitude: '-40.512400' },
    snappedCoordinate: null,
  }
  assert.deepEqual(resolveLocationMarkerLngLat(snappingRecord), [
    -40.5124,
    -11.1812,
  ])

  const errorRecord: GeographicLocationRecord = {
    ...snappingRecord,
    snapPhase: 'error',
    snapError: 'No routable road segment.',
  }
  assert.deepEqual(resolveLocationMarkerLngLat(errorRecord), [
    -40.5124,
    -11.1812,
  ])
})

test('I2: normalizeWrappedLongitude and toWrappedMapCoordinateOutput wrap longitudes outside [-180, 180] while validating latitude', () => {
  assert.equal(normalizeWrappedLongitude(-220.5), 139.5)
  assert.equal(normalizeWrappedLongitude(320), -40)
  assert.equal(normalizeWrappedLongitude(-180.5), 179.5)
  assert.equal(normalizeWrappedLongitude(180), 180)
  assert.equal(normalizeWrappedLongitude(-180), -180)
  assert.equal(normalizeWrappedLongitude(Number.NaN), null)
  assert.equal(normalizeWrappedLongitude(Number.POSITIVE_INFINITY), null)

  assert.deepEqual(toWrappedMapCoordinateOutput(-220.5, -11.181234), {
    latitude: '-11.181234',
    longitude: '139.500000',
  })
  assert.deepEqual(toWrappedMapCoordinateOutput(320, -11.181234), {
    latitude: '-11.181234',
    longitude: '-40.000000',
  })
  // Latitude is NEVER wrapped and invalid latitudes are strictly rejected
  assert.equal(toWrappedMapCoordinateOutput(-220.5, -95), null)
  assert.equal(toWrappedMapCoordinateOutput(320, 91), null)
  assert.equal(toWrappedMapCoordinateOutput(Number.NaN, -11.18), null)

  // Strict non-wrapping formatter continues rejecting unwrapped longitudes
  assert.deepEqual(toMapCoordinateOutput(-40.512345678, -11.181234567), {
    latitude: '-11.181235',
    longitude: '-40.512346',
  })
  assert.deepEqual(toMapCoordinateOutput(-0.00000001, 0.00000001), {
    latitude: '0.000000',
    longitude: '0.000000',
  })
  assert.equal(toMapCoordinateOutput(181, -11.18), null)
  assert.equal(toMapCoordinateOutput(-40.5, -91), null)
})

test('I3: shouldAutoFitCamera differentiates structural changes from fine-tuning drags and post-snap adjustments', () => {
  const initialDraft = createInitialGeographicDraft()
  const emptySnapshot = buildCameraAutoFitSnapshot(
    getOrderedGeographicLocations(initialDraft),
    null,
  )
  assert.equal(emptySnapshot.bounds.kind, 'empty')
  assert.equal(shouldAutoFitCamera(null, emptySnapshot), false)

  // 1. Initial framing (empty -> 1 confirmed location) => TRUE
  const depotJacobina = makeConfirmedSnappedLocation(
    'D',
    { latitude: '-11.181200', longitude: '-40.512400' },
    { latitude: '-11.181200', longitude: '-40.512400' },
    '0',
  )
  const oneLocSnapshot = buildCameraAutoFitSnapshot([depotJacobina], null)
  assert.equal(shouldAutoFitCamera(emptySnapshot, oneLocSnapshot), true)

  // 2. Structural addition (1 -> 2 confirmed locations) => TRUE
  const deliveryJacobina = makeConfirmedSnappedLocation(
    'C1',
    { latitude: '-11.185000', longitude: '-40.518000' },
    { latitude: '-11.185050', longitude: '-40.517950' },
    '7.5',
  )
  const twoLocSnapshot = buildCameraAutoFitSnapshot(
    [depotJacobina, deliveryJacobina],
    null,
  )
  assert.equal(shouldAutoFitCamera(oneLocSnapshot, twoLocSnapshot), true)

  // 3. Fine-tuning drag (~40 m shift on C1) => FALSE (preserve operator zoom)
  const draggedC1: GeographicLocationRecord = {
    ...deliveryJacobina,
    snapPhase: 'snapping',
    originalCoordinate: { latitude: '-11.185350', longitude: '-40.518100' },
    snappedCoordinate: null,
  }
  const afterDragSnapshot = buildCameraAutoFitSnapshot(
    [depotJacobina, draggedC1],
    null,
  )
  assert.equal(shouldAutoFitCamera(twoLocSnapshot, afterDragSnapshot), false)

  // 4. Post-snap adjustment (~540 m shift returned by OSRM) => FALSE (no second fitBounds)
  const snappedC1 = makeConfirmedSnappedLocation(
    'C1',
    { latitude: '-11.185350', longitude: '-40.518100' },
    { latitude: '-11.190200', longitude: '-40.518200' },
    '540.0',
  )
  const afterSnapSnapshot = buildCameraAutoFitSnapshot(
    [depotJacobina, snappedC1],
    null,
  )
  assert.equal(shouldAutoFitCamera(afterDragSnapshot, afterSnapSnapshot), false)

  // 5. New route geometries returned after optimization => TRUE
  const enrichment: RouteEnrichmentResponse = {
    status: 'COMPLETE',
    route_geometries: {
      V1: {
        geojson: {
          type: 'LineString',
          coordinates: [
            [-40.5124, -11.1812],
            [-40.5182, -11.1902],
            [-40.5124, -11.1812],
          ],
        },
        distance: '3.2',
        distance_unit: 'km',
        duration: '240',
        duration_unit: 's',
        profile: 'driving',
        snapped_waypoints: [
          { latitude: '-11.1812', longitude: '-40.5124' },
          { latitude: '-11.1902', longitude: '-40.5182' },
          { latitude: '-11.1812', longitude: '-40.5124' },
        ],
      },
    },
    failures: [],
  }
  const withRoutesSnapshot = buildCameraAutoFitSnapshot(
    [depotJacobina, snappedC1],
    enrichment,
  )
  assert.equal(shouldAutoFitCamera(afterSnapSnapshot, withRoutesSnapshot), true)

  // 6. City switch (Jacobina -> Salvador, ~280 km relocation on same IDs) => TRUE
  const depotSalvador = makeConfirmedSnappedLocation(
    'D',
    { latitude: '-12.971400', longitude: '-38.501400' },
    { latitude: '-12.971500', longitude: '-38.501200' },
    '24.1',
  )
  const deliverySalvador = makeConfirmedSnappedLocation(
    'C1',
    { latitude: '-12.985000', longitude: '-38.490000' },
    { latitude: '-12.985200', longitude: '-38.489800' },
    '18.0',
  )
  const salvadorSnapshot = buildCameraAutoFitSnapshot(
    [depotSalvador, deliverySalvador],
    null,
  )
  assert.equal(shouldAutoFitCamera(afterSnapSnapshot, salvadorSnapshot), true)
  assert.notEqual(
    computeBoundsSignature([depotJacobina, snappedC1], null),
    computeBoundsSignature([depotSalvador, deliverySalvador], null),
  )
})

test('UX-06: buildMapLegendItems returns only elements currently represented on the map and excludes routes without rendered GeoJSON', () => {
  // 1. Empty map (0 confirmed locations) => []
  const initialDraft = createInitialGeographicDraft()
  assert.deepEqual(
    buildMapLegendItems({
      locations: getOrderedGeographicLocations(initialDraft),
      routes: [],
      enrichment: null,
      unservedIds: new Set(),
      hasSnapConnectors: false,
    }),
    [],
  )

  // 2. Confirmed depot + confirmed delivery (no routes, no connectors, no warnings)
  const depot = makeConfirmedSnappedLocation(
    'D',
    { latitude: '-11.181200', longitude: '-40.512400' },
    { latitude: '-11.181200', longitude: '-40.512400' },
    '0',
  )
  const c1 = makeConfirmedSnappedLocation(
    'C1',
    { latitude: '-11.185000', longitude: '-40.518000' },
    { latitude: '-11.185000', longitude: '-40.518000' },
    '0',
  )
  const preOptItems = buildMapLegendItems({
    locations: [depot, c1],
    routes: [],
    enrichment: null,
    unservedIds: new Set(),
    hasSnapConnectors: false,
  })
  assert.deepEqual(
    preOptItems.map((item) => item.kind),
    ['depot', 'confirmed_stop'],
  )

  // 3. Snap connectors + > 500 m warning + snap error appear only when present
  const warnedC1 = makeConfirmedSnappedLocation(
    'C1',
    { latitude: '-11.190000', longitude: '-40.505000' },
    { latitude: '-11.194800', longitude: '-40.505200' },
    '540.5',
  )
  const baseC2 = initialDraft.locations.C2
  assert.ok(baseC2)
  const snapFailedC2: GeographicLocationRecord = {
    ...baseC2,
    isConfirmed: true,
    snapPhase: 'error',
    originalCoordinate: { latitude: '-11.195000', longitude: '-40.510000' },
    snappedCoordinate: null,
    snapError: 'No road segment.',
  }
  const warningItems = buildMapLegendItems({
    locations: [depot, warnedC1, snapFailedC2],
    routes: [],
    enrichment: null,
    unservedIds: new Set(),
    hasSnapConnectors: true,
  })
  assert.deepEqual(
    warningItems.map((item) => item.kind),
    [
      'depot',
      'confirmed_stop',
      'snap_connector',
      'snap_distance_warning',
      'snap_error',
    ],
  )

  // 4. Post-optimization with PARTIAL enrichment (V1 valid, V2 missing) + unserved C2
  const routes = [
    makeRouteViewModel('V1', '#2868A8'),
    makeRouteViewModel('V2', '#27816A'),
  ]
  const partialEnrichment: RouteEnrichmentResponse = {
    status: 'PARTIAL',
    route_geometries: {
      V1: {
        geojson: {
          type: 'LineString',
          coordinates: [
            [-40.5124, -11.1812],
            [-40.5052, -11.1948],
          ],
        },
        distance: '5.2',
        distance_unit: 'km',
        duration: '420',
        duration_unit: 's',
        profile: 'driving',
        snapped_waypoints: [
          { latitude: '-11.1812', longitude: '-40.5124' },
          { latitude: '-11.1948', longitude: '-40.5052' },
        ],
      },
    },
    failures: [
      {
        vehicle_id: 'V2',
        error_code: 'no_route',
        message: 'Route geometry unavailable for V2.',
      },
    ],
  }
  const unservedC2 = makeConfirmedSnappedLocation(
    'C2',
    { latitude: '-11.200000', longitude: '-40.520000' },
    { latitude: '-11.200000', longitude: '-40.520000' },
    '0',
  )
  const postOptItems = buildMapLegendItems({
    locations: [depot, warnedC1, unservedC2],
    routes,
    enrichment: partialEnrichment,
    unservedIds: new Set(['C2']),
    hasSnapConnectors: true,
  })
  assert.deepEqual(
    postOptItems.map((item) => item.id),
    [
      'depot',
      'route-V1',
      'snap-connector',
      'snap-distance-warning',
      'unserved-delivery',
    ],
  )
  // Route V2 has no rendered geometry, so it must NOT be listed as a drawn route
  assert.equal(
    postOptItems.some((item) => item.id === 'route-V2'),
    false,
  )
})
