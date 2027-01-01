import assert from 'node:assert/strict'
import test from 'node:test'

import {
  computeGeographicOptimizationTimeoutMs,
  extractUnreachablePairsFromError,
} from '../src/services/geographicApi.ts'
import { ApiClientError } from '../src/services/httpClient.ts'
import type { GeographicOptimizationRequest } from '../src/types/geographic.ts'

test('extractUnreachablePairsFromError extracts valid pairs from HTTP 422 unreachable_matrix_pairs', () => {
  const error = new ApiClientError({
    message: 'Unreachable road pairs block optimization.',
    status: 422,
    code: 'unreachable_matrix_pairs',
    responsePayload: {
      error: 'unreachable_matrix_pairs',
      detail: 'Unreachable road pairs block optimization.',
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
    },
  })

  const pairs = extractUnreachablePairsFromError(error)
  assert.deepEqual(pairs, [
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
  ])
})

test('extractUnreachablePairsFromError returns empty array when responsePayload is missing', () => {
  const withoutPayload = new ApiClientError({
    message: 'Unreachable pairs.',
    status: 422,
    code: 'unreachable_matrix_pairs',
  })
  const withNullPayload = new ApiClientError({
    message: 'Unreachable pairs.',
    status: 422,
    code: 'unreachable_matrix_pairs',
    responsePayload: null,
  })

  assert.deepEqual(extractUnreachablePairsFromError(withoutPayload), [])
  assert.deepEqual(extractUnreachablePairsFromError(withNullPayload), [])
})

test('extractUnreachablePairsFromError returns empty array for malformed payloads', () => {
  const malformedPayloads: readonly unknown[] = [
    'not-an-object',
    ['array-instead-of-object'],
    { error: 'unreachable_matrix_pairs', detail: 'missing key' },
    {
      error: 'unreachable_matrix_pairs',
      detail: 'not an array',
      unreachable_pairs: { origin_id: 'D' },
    },
    {
      error: 'unreachable_matrix_pairs',
      detail: 'empty destination_id',
      unreachable_pairs: [
        {
          origin_id: 'D',
          destination_id: '',
          origin_index: 0,
          destination_index: 1,
        },
      ],
    },
    {
      error: 'unreachable_matrix_pairs',
      detail: 'negative index',
      unreachable_pairs: [
        {
          origin_id: 'D',
          destination_id: 'C1',
          origin_index: -1,
          destination_index: 1,
        },
      ],
    },
    {
      error: 'unreachable_matrix_pairs',
      detail: 'float index',
      unreachable_pairs: [
        {
          origin_id: 'D',
          destination_id: 'C1',
          origin_index: 0.5,
          destination_index: 1,
        },
      ],
    },
    {
      error: 'unreachable_matrix_pairs',
      detail: 'mixed valid and malformed entries',
      unreachable_pairs: [
        {
          origin_id: 'D',
          destination_id: 'C1',
          origin_index: 0,
          destination_index: 1,
        },
        {
          origin_id: 123,
          destination_id: 'C2',
          origin_index: 0,
          destination_index: 2,
        },
      ],
    },
  ]

  for (const responsePayload of malformedPayloads) {
    const error = new ApiClientError({
      message: 'Malformed unreachable payload.',
      status: 422,
      code: 'unreachable_matrix_pairs',
      responsePayload,
    })
    assert.deepEqual(extractUnreachablePairsFromError(error), [])
  }
})

test('extractUnreachablePairsFromError ignores errors of other categories', () => {
  const domainError = new ApiClientError({
    message: 'Domain validation failed.',
    status: 422,
    code: 'domain_validation_error',
    responsePayload: {
      error: 'domain_validation_error',
      detail: 'Invalid demand.',
      unreachable_pairs: [
        {
          origin_id: 'D',
          destination_id: 'C1',
          origin_index: 0,
          destination_index: 1,
        },
      ],
    },
  })
  const timeoutError = new ApiClientError({
    message: 'Gateway timeout.',
    status: 504,
    code: 'provider_timeout',
  })

  assert.deepEqual(extractUnreachablePairsFromError(domainError), [])
  assert.deepEqual(extractUnreachablePairsFromError(timeoutError), [])
  assert.deepEqual(extractUnreachablePairsFromError(new Error('plain error')), [])
  assert.deepEqual(extractUnreachablePairsFromError('string error'), [])
  assert.deepEqual(extractUnreachablePairsFromError(null), [])
  assert.deepEqual(extractUnreachablePairsFromError(undefined), [])
})

test('computeGeographicOptimizationTimeoutMs applies 60s minimum and scales with solver time limit', () => {
  const basePayload: GeographicOptimizationRequest = {
    depot: {
      depot_id: 'D',
      location: {
        original_coordinate: { latitude: '-11.18', longitude: '-40.51' },
        snapped_coordinate: { latitude: '-11.1801', longitude: '-40.5101' },
      },
    },
    vehicles: [],
    deliveries: [],
  }

  assert.equal(computeGeographicOptimizationTimeoutMs(basePayload), 60_000)
  assert.equal(
    computeGeographicOptimizationTimeoutMs({
      ...basePayload,
      solver_config: { time_limit_seconds: 5 },
    }),
    60_000,
  )
  assert.equal(
    computeGeographicOptimizationTimeoutMs({
      ...basePayload,
      solver_config: { time_limit_seconds: 60 },
    }),
    105_000,
  )
})
