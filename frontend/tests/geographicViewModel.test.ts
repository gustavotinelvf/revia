import assert from 'node:assert/strict'
import test from 'node:test'

import type {
  GeocodeAddressResponse,
  GeographicTravelMatrixResponse,
  SnapLocationResponse,
} from '../src/types/geographic.ts'
import type { GeographicScenarioDraft } from '../src/types/workspace.ts'
import {
  addGeographicDelivery,
  addGeographicVehicle,
  applyCandidateConfirmation,
  applyGeocodeResponse,
  applyMapPinReposition,
  applySnapError,
  applySnapResponse,
  buildGeographicOptimizationRequest,
  buildTravelMatrixRequest,
  computeGeographicSchematicPositions,
  createInitialGeographicDraft,
  evaluateGeographicReadiness,
  formatDurationMinutes,
  formatGeographicReadinessSummary,
  getOrderedGeographicLocations,
  removeGeographicDelivery,
  removeGeographicVehicle,
  updateLocationInDraft,
  validateAndConfirmManualCoordinates,
} from '../src/utils/geographicViewModel.ts'
import {
  findAsymmetricPairs,
  lookupMatrixDistance,
} from '../src/utils/hvrpViewModel.ts'

function snapLocationForTest(
  draft: GeographicScenarioDraft,
  locationId: string,
  original: { readonly latitude: string; readonly longitude: string },
  snapped: { readonly latitude: string; readonly longitude: string },
  roadName: string | null = 'Av. Orlando Oliveira Pires',
  snapDistanceMeters = '12.4',
): GeographicScenarioDraft {
  return updateLocationInDraft(draft, locationId, (record) => {
    const manual = validateAndConfirmManualCoordinates(
      record,
      original.latitude,
      original.longitude,
    )
    assert.equal(manual.ok, true)
    if (!manual.ok) {
      throw new Error('Unexpected validation failure in test fixture.')
    }
    const snapResponse: SnapLocationResponse = {
      original_coordinate: original,
      snapped_coordinate: snapped,
      snap_distance_meters: snapDistanceMeters,
      road_name: roadName,
      warnings:
        Number(snapDistanceMeters) > 500
          ? [
              {
                code: 'SNAP_DISTANCE_EXCEEDED',
                message: 'Snapped point is over 500 m from original coordinate.',
              },
            ]
          : [],
      has_distance_warning: Number(snapDistanceMeters) > 500,
    }
    return applySnapResponse(manual.record, snapResponse)
  })
}

test('createInitialGeographicDraft contains zero fabricated coordinates and keeps every location pending', () => {
  const draft = createInitialGeographicDraft()
  const locations = getOrderedGeographicLocations(draft)

  assert.deepEqual(
    locations.map((loc) => loc.locationId),
    ['D', 'C1', 'C2'],
  )
  for (const location of locations) {
    assert.equal(location.isConfirmed, false)
    assert.equal(location.originalCoordinate, null)
    assert.equal(location.snappedCoordinate, null)
    assert.equal(location.snapPhase, 'pending')
    assert.equal(location.manualLatitude, '')
    assert.equal(location.manualLongitude, '')
  }

  const readiness = evaluateGeographicReadiness(draft, null)
  assert.equal(readiness.isMatrixReady, false)
  assert.equal(readiness.isOptimizationReady, false)
  assert.equal(readiness.confirmedCount, 0)
  assert.equal(readiness.snappedCount, 0)
  assert.deepEqual(readiness.pendingLocationIds, ['D', 'C1', 'C2'])
})

test('applyGeocodeResponse never auto-confirms even when provider returns MATCHED with confidence 1.0', () => {
  const draft = createInitialGeographicDraft()
  const depot = draft.locations.D
  assert.ok(depot)

  const response: GeocodeAddressResponse = {
    status: 'MATCHED',
    query: 'Av. Orlando Oliveira Pires, 100, Jacobina',
    requires_human_confirmation: true,
    warnings: [],
    candidates: [
      {
        coordinate: { latitude: '-11.181200', longitude: '-40.512400' },
        formatted_address: 'Av. Orlando Oliveira Pires, 100 - Jacobina, BA',
        confidence: '1.0',
        confidence_city_level: '1.0',
        confidence_street_level: '1.0',
        confidence_building_level: '1.0',
        match_type: 'full_match',
        result_type: 'building',
        country_code: 'br',
        city: 'Jacobina',
        postcode: '44700-000',
        provider: 'geoapify',
      },
    ],
  }

  const afterGeocode = applyGeocodeResponse(depot, response)
  assert.equal(afterGeocode.geocodePhase, 'results')
  assert.equal(afterGeocode.geocodeCandidates.length, 1)
  assert.equal(afterGeocode.isConfirmed, false)
  assert.equal(afterGeocode.originalCoordinate, null)
  assert.equal(afterGeocode.snappedCoordinate, null)

  const afterHumanConfirm = applyCandidateConfirmation(afterGeocode, 0)
  assert.ok(afterHumanConfirm)
  assert.equal(afterHumanConfirm.isConfirmed, true)
  assert.equal(afterHumanConfirm.confirmationSource, 'geocoder_candidate')
  assert.deepEqual(afterHumanConfirm.originalCoordinate, {
    latitude: '-11.181200',
    longitude: '-40.512400',
  })
  assert.equal(afterHumanConfirm.snappedCoordinate, null)
  assert.equal(afterHumanConfirm.snapPhase, 'snapping')
})

test('validateAndConfirmManualCoordinates rejects out-of-range or malformed inputs', () => {
  const draft = createInitialGeographicDraft()
  const depot = draft.locations.D
  assert.ok(depot)

  const invalidText = validateAndConfirmManualCoordinates(depot, 'abc', '-40.5')
  assert.equal(invalidText.ok, false)

  const outOfRangeLat = validateAndConfirmManualCoordinates(
    depot,
    '-95.0',
    '-40.5',
  )
  assert.equal(outOfRangeLat.ok, false)

  const outOfRangeLon = validateAndConfirmManualCoordinates(
    depot,
    '-11.18',
    '181.2',
  )
  assert.equal(outOfRangeLon.ok, false)

  const valid = validateAndConfirmManualCoordinates(
    depot,
    ' -11.181200 ',
    ' -40.512400 ',
  )
  assert.equal(valid.ok, true)
  if (valid.ok) {
    assert.deepEqual(valid.coordinate, {
      latitude: '-11.181200',
      longitude: '-40.512400',
    })
    assert.equal(valid.record.isConfirmed, true)
    assert.equal(valid.record.confirmationSource, 'manual_coordinates')
    assert.equal(valid.record.snapPhase, 'snapping')
  }
})

test('buildTravelMatrixRequest and buildGeographicOptimizationRequest send snapped coordinates exclusively and preserve original vs snapped separately', () => {
  let draft = createInitialGeographicDraft()
  draft = snapLocationForTest(
    draft,
    'D',
    { latitude: '-11.181200', longitude: '-40.512400' },
    { latitude: '-11.181250', longitude: '-40.512380' },
    'Av. Orlando Oliveira Pires',
    '6.2',
  )
  draft = snapLocationForTest(
    draft,
    'C1',
    { latitude: '-11.185000', longitude: '-40.518000' },
    { latitude: '-11.185120', longitude: '-40.517940' },
    'Rua Senador Pedro Lago',
    '14.8',
  )
  draft = snapLocationForTest(
    draft,
    'C2',
    { latitude: '-11.190000', longitude: '-40.505000' },
    { latitude: '-11.194800', longitude: '-40.505200' },
    'BA-131',
    '540.5',
  )

  const readiness = evaluateGeographicReadiness(draft, null)
  assert.equal(readiness.isMatrixReady, true)
  assert.equal(readiness.isOptimizationReady, true)
  assert.equal(readiness.snappedCount, 3)
  assert.equal(draft.locations.C2?.hasDistanceWarning, true)

  const matrixReq = buildTravelMatrixRequest(draft)
  assert.deepEqual(matrixReq.locations, [
    {
      location_id: 'D',
      coordinate: { latitude: '-11.181250', longitude: '-40.512380' },
    },
    {
      location_id: 'C1',
      coordinate: { latitude: '-11.185120', longitude: '-40.517940' },
    },
    {
      location_id: 'C2',
      coordinate: { latitude: '-11.194800', longitude: '-40.505200' },
    },
  ])

  const optReq = buildGeographicOptimizationRequest(draft, true)
  assert.equal(optReq.include_route_geometries, true)
  assert.deepEqual(optReq.depot.location, {
    original_coordinate: { latitude: '-11.181200', longitude: '-40.512400' },
    snapped_coordinate: { latitude: '-11.181250', longitude: '-40.512380' },
    snap_distance_meters: '6.2',
    road_name: 'Av. Orlando Oliveira Pires',
  })
  assert.equal(optReq.deliveries.length, 2)
  assert.deepEqual(optReq.deliveries[1]?.location, {
    original_coordinate: { latitude: '-11.190000', longitude: '-40.505000' },
    snapped_coordinate: { latitude: '-11.194800', longitude: '-40.505200' },
    snap_distance_meters: '540.5',
    road_name: 'BA-131',
  })
})

test('buildTravelMatrixRequest and buildGeographicOptimizationRequest throw when any location is pending', () => {
  const draft = createInitialGeographicDraft()
  assert.throws(() => buildTravelMatrixRequest(draft), /not confirmed and snapped/)
  assert.throws(
    () => buildGeographicOptimizationRequest(draft),
    /must be confirmed and road-snapped/,
  )
})

test('evaluateGeographicReadiness blocks optimization when OSRM matrix contains unreachable pairs', () => {
  let draft = createInitialGeographicDraft()
  draft = snapLocationForTest(
    draft,
    'D',
    { latitude: '-11.1812', longitude: '-40.5124' },
    { latitude: '-11.1813', longitude: '-40.5123' },
  )
  draft = snapLocationForTest(
    draft,
    'C1',
    { latitude: '-11.1850', longitude: '-40.5180' },
    { latitude: '-11.1851', longitude: '-40.5179' },
  )
  draft = snapLocationForTest(
    draft,
    'C2',
    { latitude: '-11.1900', longitude: '-40.5050' },
    { latitude: '-11.1901', longitude: '-40.5051' },
  )

  const matrixWithUnreachable: GeographicTravelMatrixResponse = {
    location_ids: ['D', 'C1', 'C2'],
    distances: [
      ['0', '1.4', null],
      ['1.8', '0', '2.3'],
      [null, '2.3', '0'],
    ],
    distance_unit: 'km',
    durations: [
      ['0', '180', null],
      ['210', '0', '240'],
      [null, '240', '0'],
    ],
    duration_unit: 's',
    snapped_locations: null,
    is_routable: false,
    unreachable_pairs: [
      {
        origin_id: 'D',
        destination_id: 'C2',
        origin_index: 0,
        destination_index: 2,
      },
      {
        origin_id: 'C2',
        destination_id: 'D',
        origin_index: 2,
        destination_index: 0,
      },
    ],
  }

  const readiness = evaluateGeographicReadiness(draft, matrixWithUnreachable)
  assert.equal(readiness.isMatrixReady, true)
  assert.equal(readiness.isOptimizationReady, false)
  assert.ok(readiness.issues.some((issue) => issue.code === 'MATRIX_UNREACHABLE'))

  // Nullable matrix lookups and asymmetry detection never fabricate zeros for null cells
  assert.equal(lookupMatrixDistance(matrixWithUnreachable, 'D', 'C2'), null)
  assert.equal(lookupMatrixDistance(matrixWithUnreachable, 'D', 'C1'), '1.4')
  const asymmetric = findAsymmetricPairs(matrixWithUnreachable)
  assert.deepEqual(asymmetric, [
    {
      origin: 'D',
      destination: 'C1',
      forwardDistance: '1.4',
      reverseDistance: '1.8',
    },
  ])
})

test('add/remove delivery and vehicle mutations preserve pending location honesty', () => {
  let draft = createInitialGeographicDraft()
  draft = addGeographicDelivery(draft)
  assert.equal(draft.deliveries.length, 3)
  assert.equal(draft.deliveries[2]?.delivery_id, 'C3')
  assert.equal(draft.locations.C3?.isConfirmed, false)
  assert.equal(draft.locations.C3?.originalCoordinate, null)
  assert.equal(draft.locations.C3?.snappedCoordinate, null)

  draft = removeGeographicDelivery(draft, 'C2')
  assert.deepEqual(
    draft.deliveries.map((item) => item.delivery_id),
    ['C1', 'C3'],
  )
  assert.equal(draft.locations.C2, undefined)

  draft = addGeographicVehicle(draft)
  assert.deepEqual(
    draft.vehicles.map((item) => item.vehicle_id),
    ['V1', 'V2', 'V3'],
  )
  draft = removeGeographicVehicle(draft, 'V2')
  assert.deepEqual(
    draft.vehicles.map((item) => item.vehicle_id),
    ['V1', 'V3'],
  )
})

test('computeGeographicSchematicPositions projects snapped coordinates without NaN and handles pending nodes', () => {
  let draft = createInitialGeographicDraft()
  const allPending = computeGeographicSchematicPositions(draft)
  assert.deepEqual(allPending.D, { x: 0.5, y: 0.52 })
  assert.ok(Number.isFinite(allPending.C1?.x))
  assert.ok(Number.isFinite(allPending.C2?.y))

  draft = snapLocationForTest(
    draft,
    'D',
    { latitude: '-11.1800', longitude: '-40.5100' },
    { latitude: '-11.1800', longitude: '-40.5100' },
  )
  draft = snapLocationForTest(
    draft,
    'C1',
    { latitude: '-11.1700', longitude: '-40.5000' },
    { latitude: '-11.1700', longitude: '-40.5000' },
  )
  const mixed = computeGeographicSchematicPositions(draft)
  // C1 is north-east of D -> higher x, lower y in SVG
  assert.ok((mixed.C1?.x ?? 0) > (mixed.D?.x ?? 0))
  assert.ok((mixed.C1?.y ?? 1) < (mixed.D?.y ?? 0))
  assert.ok(Number.isFinite(mixed.C2?.x))
})

test('formatDurationMinutes formats seconds, hours, and unreachable nulls honestly', () => {
  assert.equal(formatDurationMinutes(null, 's'), '✕')
  assert.equal(formatDurationMinutes('0', 's'), '0 min')
  assert.equal(formatDurationMinutes('45', 's'), '45 s')
  assert.equal(formatDurationMinutes('390', 's'), '6.5 min')
  assert.equal(formatDurationMinutes('4500', 's'), '1h 15m')
})

test('applyMapPinReposition rejects unconfirmed locations, clears formattedAddress and all prior snap metadata, and preserves human confirmation', () => {
  const draft = createInitialGeographicDraft()
  const pendingDepot = draft.locations.D
  assert.ok(pendingDepot)

  // Unconfirmed location cannot be repositioned via map drag (no Pick on Map)
  assert.equal(
    applyMapPinReposition(pendingDepot, {
      latitude: '-11.181200',
      longitude: '-40.512400',
    }),
    null,
  )

  // Confirm via geocoder candidate and snap with distance warning (> 500 m)
  const afterGeocode = applyGeocodeResponse(pendingDepot, {
    status: 'MATCHED',
    query: 'Av. Orlando Oliveira Pires, 100',
    requires_human_confirmation: true,
    warnings: [],
    candidates: [
      {
        coordinate: { latitude: '-11.181200', longitude: '-40.512400' },
        formatted_address: 'Av. Orlando Oliveira Pires, 100 - Jacobina, BA',
        confidence: '0.95',
        confidence_city_level: '1.0',
        confidence_street_level: '0.95',
        confidence_building_level: '0.9',
        match_type: 'full_match',
        result_type: 'building',
        country_code: 'br',
        city: 'Jacobina',
        postcode: '44700-000',
        provider: 'geoapify',
      },
    ],
  })
  const confirmed = applyCandidateConfirmation(afterGeocode, 0)
  assert.ok(confirmed)

  const snappedWithWarning = applySnapResponse(confirmed, {
    original_coordinate: { latitude: '-11.181200', longitude: '-40.512400' },
    snapped_coordinate: { latitude: '-11.186500', longitude: '-40.512800' },
    snap_distance_meters: '590.2',
    road_name: 'BA-131',
    warnings: [{ code: 'SNAP_DISTANCE_EXCEEDED', message: 'Over 500 m.' }],
    has_distance_warning: true,
  })
  assert.equal(
    snappedWithWarning.formattedAddress,
    'Av. Orlando Oliveira Pires, 100 - Jacobina, BA',
  )
  assert.equal(snappedWithWarning.hasDistanceWarning, true)

  // Dragging pin clears formattedAddress and ALL prior snap metadata while preserving isConfirmed
  const dragged = applyMapPinReposition(snappedWithWarning, {
    latitude: '-11.182000',
    longitude: '-40.513100',
  })
  assert.ok(dragged)
  assert.equal(dragged.isConfirmed, true)
  assert.equal(dragged.confirmationSource, 'map_pin_drag')
  assert.equal(dragged.formattedAddress, null)
  assert.equal(dragged.selectedCandidateIndex, null)
  assert.deepEqual(dragged.originalCoordinate, {
    latitude: '-11.182000',
    longitude: '-40.513100',
  })
  assert.equal(dragged.manualLatitude, '-11.182000')
  assert.equal(dragged.manualLongitude, '-40.513100')
  assert.equal(dragged.snappedCoordinate, null)
  assert.equal(dragged.snapPhase, 'snapping')
  assert.equal(dragged.snapDistanceMeters, null)
  assert.equal(dragged.roadName, null)
  assert.deepEqual(dragged.snapWarnings, [])
  assert.equal(dragged.hasDistanceWarning, false)
  assert.equal(dragged.snapError, null)
})

test('UX-02 & UX-08: formatGeographicReadinessSummary produces aggregate, label-based, tab-aware messages without exposing internal IDs', () => {
  const initialDraft = createInitialGeographicDraft()
  const initialReadiness = evaluateGeographicReadiness(initialDraft, null)

  // Empty map (0/3 confirmed) while Locations panel is already open
  const emptyInLocations = formatGeographicReadinessSummary(
    initialReadiness,
    initialDraft.locations,
    { activeTab: 'locations', focusMap: false },
  )
  assert.ok(emptyInLocations)
  assert.match(emptyInLocations, /No pins on the map yet/i)
  assert.match(emptyInLocations, /draggable markers/i)
  assert.doesNotMatch(emptyInLocations, /^D\b/)
  assert.doesNotMatch(emptyInLocations, /OSRM|Geoapify|POST\s+\/api/i)

  // Empty map while on another tab or in Focus Map directs operator to Locations
  const emptyInRibbons = formatGeographicReadinessSummary(
    initialReadiness,
    initialDraft.locations,
    { activeTab: 'ribbons', focusMap: false },
  )
  assert.ok(emptyInRibbons)
  assert.match(emptyInRibbons, /all 3 locations in Locations/i)

  const emptyInFocusMap = formatGeographicReadinessSummary(
    initialReadiness,
    initialDraft.locations,
    { activeTab: 'locations', focusMap: true },
  )
  assert.equal(emptyInFocusMap, emptyInRibbons)

  // Partially confirmed (1/3 ready -> 2 pending) shows aggregate count
  let partialDraft = snapLocationForTest(
    initialDraft,
    'D',
    { latitude: '-11.181200', longitude: '-40.512400' },
    { latitude: '-11.181250', longitude: '-40.512380' },
  )
  const twoPendingReadiness = evaluateGeographicReadiness(partialDraft, null)
  const twoPendingMsg = formatGeographicReadinessSummary(
    twoPendingReadiness,
    partialDraft.locations,
    { activeTab: 'locations', focusMap: false },
  )
  assert.ok(twoPendingMsg)
  assert.match(twoPendingMsg, /2 locations still need confirmation/i)
  assert.match(twoPendingMsg, /1\/3 ready/i)

  // Exactly 1 pending unconfirmed uses readable label ("Delivery C2"), not raw ID
  partialDraft = snapLocationForTest(
    partialDraft,
    'C1',
    { latitude: '-11.185000', longitude: '-40.518000' },
    { latitude: '-11.185100', longitude: '-40.517900' },
  )
  const onePendingReadiness = evaluateGeographicReadiness(partialDraft, null)
  const onePendingMsg = formatGeographicReadinessSummary(
    onePendingReadiness,
    partialDraft.locations,
    { activeTab: 'locations', focusMap: false },
  )
  assert.ok(onePendingMsg)
  assert.match(onePendingMsg, /^Delivery C2 still needs confirmation below/i)

  // Exactly 1 pending with snap error reports readable label + actionable recovery
  const snapErrorDraft = updateLocationInDraft(partialDraft, 'C2', (record) => {
    const confirmed = validateAndConfirmManualCoordinates(
      record,
      '-11.190000',
      '-40.520000',
    )
    assert.equal(confirmed.ok, true)
    if (!confirmed.ok) {
      throw new Error('Expected valid coordinate.')
    }
    return applySnapError(confirmed.record, 'No road segment found nearby.')
  })
  const snapErrorReadiness = evaluateGeographicReadiness(snapErrorDraft, null)
  const snapErrorMsg = formatGeographicReadinessSummary(
    snapErrorReadiness,
    snapErrorDraft.locations,
    { activeTab: 'locations', focusMap: false },
  )
  assert.ok(snapErrorMsg)
  assert.match(snapErrorMsg, /^Delivery C2 could not be matched to a road/i)

  // All 3 snapped -> ready (returns null)
  const fullDraft = snapLocationForTest(
    partialDraft,
    'C2',
    { latitude: '-11.190000', longitude: '-40.520000' },
    { latitude: '-11.190100', longitude: '-40.520100' },
  )
  const readyReport = evaluateGeographicReadiness(fullDraft, null)
  assert.equal(
    formatGeographicReadinessSummary(readyReport, fullDraft.locations, {
      activeTab: 'locations',
      focusMap: false,
    }),
    null,
  )

  // Matrix with unreachable pair reports pair count without exposing provider name
  const unreachableMatrix: GeographicTravelMatrixResponse = {
    location_ids: ['D', 'C1', 'C2'],
    distances: [
      ['0', '2.1', null],
      ['2.1', '0', '3.0'],
      ['4.0', '3.0', '0'],
    ],
    durations: [
      ['0', '180', null],
      ['180', '0', '240'],
      ['300', '240', '0'],
    ],
    distance_unit: 'km',
    duration_unit: 's',
    snapped_locations: null,
    is_routable: false,
    unreachable_pairs: [
      {
        origin_id: 'D',
        destination_id: 'C2',
        origin_index: 0,
        destination_index: 2,
      },
    ],
  }
  const unreachableReadiness = evaluateGeographicReadiness(
    fullDraft,
    unreachableMatrix,
  )
  const unreachableMsg = formatGeographicReadinessSummary(
    unreachableReadiness,
    fullDraft.locations,
  )
  assert.ok(unreachableMsg)
  assert.match(unreachableMsg, /1 unreachable route pair/i)
  assert.doesNotMatch(unreachableMsg, /OSRM/i)

  // Empty fleet reports fleet requirement
  const noFleetDraft = removeGeographicVehicle(
    removeGeographicVehicle(fullDraft, 'V1'),
    'V2',
  )
  const noFleetReadiness = evaluateGeographicReadiness(noFleetDraft, null)
  const noFleetMsg = formatGeographicReadinessSummary(
    noFleetReadiness,
    noFleetDraft.locations,
  )
  assert.ok(noFleetMsg)
  assert.match(noFleetMsg, /Add at least one vehicle/i)
})
