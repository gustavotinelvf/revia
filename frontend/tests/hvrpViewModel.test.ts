import assert from 'node:assert/strict'
import test from 'node:test'

import {
  HVRP_SMALL_V1_REFERENCE_RESPONSE,
  HVRP_SMALL_V1_REQUEST,
} from '../src/data/benchmarkHvrpSmallV1.ts'
import {
  applyVehicleSelection,
  buildRouteViewModels,
  computeCostShares,
  computeScenarioTotals,
  computeSchematicPositions,
  findAsymmetricPairs,
  formatCurrencyAmount,
} from '../src/utils/hvrpViewModel.ts'

test('computeScenarioTotals computes exact demand, capacity, and mandatory counts', () => {
  const totals = computeScenarioTotals(HVRP_SMALL_V1_REQUEST)
  assert.equal(totals.totalDemand, 640)
  assert.equal(totals.totalCapacity, 800)
  assert.equal(totals.mandatoryCount, 5)
  assert.equal(totals.optionalCount, 0)
  assert.equal(totals.capacityUnit, 'kg')
  assert.equal(totals.distanceUnit, 'km')
  assert.equal(totals.currency, 'BRL')
})

test('findAsymmetricPairs detects C3 -> C4 (3 km) vs C4 -> C3 (5 km) exclusively', () => {
  const pairs = findAsymmetricPairs(HVRP_SMALL_V1_REQUEST.travel_matrix)
  assert.equal(pairs.length, 1)
  assert.deepEqual(pairs[0], {
    origin: 'C3',
    destination: 'C4',
    forwardDistance: '3',
    reverseDistance: '5',
  })
})

test('buildRouteViewModels derives exact legs, load step-down, and variable leg costs', () => {
  const routes = buildRouteViewModels(
    HVRP_SMALL_V1_REQUEST,
    HVRP_SMALL_V1_REFERENCE_RESPONSE,
  )
  assert.equal(routes.length, 2)

  const v1 = routes[0]
  if (!v1) {
    assert.fail('Expected route V1')
  }
  assert.equal(v1.vehicleId, 'V1')
  assert.equal(v1.totalLoad, 340)
  assert.equal(v1.utilizationPct, 68)
  assert.equal(v1.totalDistance, 21)
  assert.equal(v1.legs.length, 4)

  assert.equal(v1.legs[0]?.loadOnBoard, 340)
  assert.equal(v1.legs[0]?.loadAfter, 240)
  assert.equal(v1.legs[0]?.distanceKm, 9)
  assert.equal(v1.legs[0]?.legVariableCost, 18)

  assert.equal(v1.legs[1]?.from, 'C3')
  assert.equal(v1.legs[1]?.to, 'C4')
  assert.equal(v1.legs[1]?.isAsymmetric, true)
  assert.equal(v1.legs[1]?.reverseDistanceKm, 5)
  assert.equal(v1.legs[1]?.loadOnBoard, 240)
  assert.equal(v1.legs[1]?.loadAfter, 90)
  assert.equal(v1.legs[1]?.legVariableCost, 6)

  assert.equal(v1.legs[3]?.isReturn, true)
  assert.equal(v1.legs[3]?.loadOnBoard, 0)
  assert.equal(v1.legs[3]?.distanceKm, 5)
  assert.equal(v1.legs[3]?.legVariableCost, 10)

  const v2 = routes[1]
  if (!v2) {
    assert.fail('Expected route V2')
  }
  assert.equal(v2.vehicleId, 'V2')
  assert.equal(v2.utilizationPct, 100)
  assert.equal(v2.legs[0]?.distanceKm, 4)
  assert.equal(v2.legs[1]?.distanceKm, 3)
  assert.equal(v2.legs[2]?.distanceKm, 6)
  assert.equal(v2.legs[2]?.isReturn, true)
})

test('computeCostShares and formatCurrencyAmount format BRL totals accurately', () => {
  const shares = computeCostShares(160, 61.5, 0)
  assert.equal(shares.fixedPct, 72.2)
  assert.equal(shares.variablePct, 27.8)
  assert.equal(shares.penaltyPct, 0)
  assert.equal(formatCurrencyAmount('221.50', 'BRL'), 'R$ 221.50')
})

test('computeSchematicPositions falls back cleanly for custom non-benchmark node sets', () => {
  const customPositions = computeSchematicPositions({
    ...HVRP_SMALL_V1_REQUEST,
    travel_matrix: {
      location_ids: ['D', 'X1', 'X2', 'X3'],
      distances: [
        ['0', '1', '2', '3'],
        ['1', '0', '1', '2'],
        ['2', '1', '0', '1'],
        ['3', '2', '1', '0'],
      ],
    },
  })
  assert.deepEqual(customPositions.D, { x: 0.5, y: 0.52 })
  assert.ok(customPositions.X1)
  assert.ok(customPositions.X2)
  assert.ok(customPositions.X3)
})

test('I4: applyVehicleSelection clears incompatible legId/nodeId when switching vehicles while preserving compatible selection', () => {
  const routes = buildRouteViewModels(
    HVRP_SMALL_V1_REQUEST,
    HVRP_SMALL_V1_REFERENCE_RESPONSE,
  )

  // Clicking V2 while a V1 leg and V1 delivery stop are selected clears both stale highlights
  const switchedToV2 = applyVehicleSelection(
    { vehicleId: 'V1', legId: 'V1-0', nodeId: 'C3' },
    'V2',
    routes,
  )
  assert.deepEqual(switchedToV2, {
    vehicleId: 'V2',
    legId: null,
    nodeId: null,
  })

  // Switching to V2 while depot D is selected clears V1 legId but keeps shared depot D
  const switchedWithDepot = applyVehicleSelection(
    { vehicleId: 'V1', legId: 'V1-0', nodeId: 'D' },
    'V2',
    routes,
  )
  assert.deepEqual(switchedWithDepot, {
    vehicleId: 'V2',
    legId: null,
    nodeId: 'D',
  })

  // Selecting V1 while legId and nodeId already belong to V1 preserves them
  const compatibleSelection = applyVehicleSelection(
    { vehicleId: null, legId: 'V1-1', nodeId: 'C4' },
    'V1',
    routes,
  )
  assert.deepEqual(compatibleSelection, {
    vehicleId: 'V1',
    legId: 'V1-1',
    nodeId: 'C4',
  })

  // Clearing vehicle filter (null) keeps current legId and nodeId intact
  const clearedFilter = applyVehicleSelection(
    { vehicleId: 'V1', legId: 'V1-1', nodeId: 'C4' },
    null,
    routes,
  )
  assert.deepEqual(clearedFilter, {
    vehicleId: null,
    legId: 'V1-1',
    nodeId: 'C4',
  })
})
