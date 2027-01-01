import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  buildGeographicMatrix,
  extractUnreachablePairsFromError,
  geocodeAddress,
  runGeographicOptimization,
  snapLocation,
} from '../services/geographicApi'
import { ApiClientError } from '../services/httpClient'
import type {
  CoordinateOutput,
  RouteEnrichmentResponse,
} from '../types/geographic'
import type {
  FirstSolutionStrategy,
  LocalSearchStrategy,
  OptimizationResponse,
} from '../types/optimization'
import type {
  GeographicMatrixState,
  GeographicScenarioDraft,
  OptimizationExecutionError,
  OptimizationRunPhase,
} from '../types/workspace'
import {
  addGeographicDelivery,
  addGeographicVehicle,
  applyAddressQueryChange,
  applyCandidateConfirmation,
  applyGeocodeError,
  applyGeocodePending,
  applyGeocodeResponse,
  applyManualCoordinateInputChange,
  applyMapPinReposition,
  applySnapError,
  applySnapPending,
  applySnapResponse,
  buildGeographicOptimizationRequest,
  buildTravelMatrixRequest,
  createInitialGeographicDraft,
  evaluateGeographicReadiness,
  getOrderedGeographicLocations,
  removeGeographicDelivery,
  removeGeographicVehicle,
  toggleGeographicDeliveryMandatory,
  updateGeographicDeliveryDemand,
  updateGeographicDeliveryPenalty,
  updateGeographicSolverConfig,
  updateGeographicVehicleField,
  updateLocationInDraft,
  validateAndConfirmManualCoordinates,
} from '../utils/geographicViewModel'

function toGeographicExecutionError(
  error: unknown,
  fallbackMessage: string,
): OptimizationExecutionError {
  if (error instanceof ApiClientError) {
    const details = error.validationIssues.map((issue) => {
      const path = issue.loc.join('.')
      return path ? `${path}: ${issue.msg}` : issue.msg
    })
    const unreachablePairs = extractUnreachablePairsFromError(error)
    return {
      message: error.message,
      code: error.code,
      status: error.status,
      details,
      unreachablePairs:
        unreachablePairs.length > 0 ? unreachablePairs : undefined,
    }
  }
  return {
    message: error instanceof Error ? error.message : fallbackMessage,
    code: 'unexpected_error',
    status: null,
    details: [],
  }
}

const INITIAL_MATRIX_STATE: GeographicMatrixState = {
  phase: 'idle',
  matrix: null,
  error: null,
  isStale: false,
}

export function useGeographicPlanning() {
  const [draft, setDraft] = useState<GeographicScenarioDraft>(() =>
    createInitialGeographicDraft(),
  )
  const draftRef = useRef<GeographicScenarioDraft>(draft)
  draftRef.current = draft

  const [matrixState, setMatrixState] =
    useState<GeographicMatrixState>(INITIAL_MATRIX_STATE)
  const [response, setResponse] = useState<OptimizationResponse | null>(null)
  const [enrichment, setEnrichment] = useState<RouteEnrichmentResponse | null>(
    null,
  )
  const [runPhase, setRunPhase] = useState<OptimizationRunPhase>('idle')
  const [executionError, setExecutionError] =
    useState<OptimizationExecutionError | null>(null)
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null)
  const [isModified, setIsModified] = useState(false)

  const geocodeControllersRef = useRef<Map<string, AbortController>>(new Map())
  const snapControllersRef = useRef<Map<string, AbortController>>(new Map())
  const matrixControllerRef = useRef<AbortController | null>(null)
  const optimizeControllerRef = useRef<AbortController | null>(null)

  const abortAllRequests = useCallback(() => {
    geocodeControllersRef.current.forEach((controller) => controller.abort())
    geocodeControllersRef.current.clear()
    snapControllersRef.current.forEach((controller) => controller.abort())
    snapControllersRef.current.clear()
    matrixControllerRef.current?.abort()
    matrixControllerRef.current = null
    optimizeControllerRef.current?.abort()
    optimizeControllerRef.current = null
  }, [])

  useEffect(() => {
    return () => {
      abortAllRequests()
    }
  }, [abortAllRequests])

  const orderedLocations = useMemo(
    () => getOrderedGeographicLocations(draft),
    [draft],
  )

  const readiness = useMemo(
    () => evaluateGeographicReadiness(draft, matrixState.matrix),
    [draft, matrixState.matrix],
  )

  const invalidateOptimizationResult = useCallback(() => {
    setIsModified(true)
    setResponse(null)
    setEnrichment(null)
    setExecutionError(null)
    setRunPhase('idle')
    setLastLatencyMs(null)
  }, [])

  const invalidateMatrixAndResult = useCallback(
    (clearMatrix = false) => {
      matrixControllerRef.current?.abort()
      matrixControllerRef.current = null
      optimizeControllerRef.current?.abort()
      optimizeControllerRef.current = null

      setMatrixState((previous) => {
        if (clearMatrix || previous.matrix === null) {
          return INITIAL_MATRIX_STATE
        }
        return {
          ...previous,
          phase: 'ready',
          error: null,
          isStale: true,
        }
      })
      invalidateOptimizationResult()
    },
    [invalidateOptimizationResult],
  )

  const runSnapForLocation = useCallback(
    async (locationId: string, coordinate: CoordinateOutput) => {
      snapControllersRef.current.get(locationId)?.abort()
      const controller = new AbortController()
      snapControllersRef.current.set(locationId, controller)

      setDraft((previous) =>
        updateLocationInDraft(previous, locationId, applySnapPending),
      )

      try {
        const snapResponse = await snapLocation(
          {
            coordinate: {
              latitude: coordinate.latitude,
              longitude: coordinate.longitude,
            },
          },
          controller.signal,
        )
        if (
          controller.signal.aborted ||
          snapControllersRef.current.get(locationId) !== controller
        ) {
          return
        }
        setDraft((previous) =>
          updateLocationInDraft(previous, locationId, (record) =>
            applySnapResponse(record, snapResponse),
          ),
        )
      } catch (error: unknown) {
        if (
          controller.signal.aborted ||
          snapControllersRef.current.get(locationId) !== controller
        ) {
          return
        }
        const message =
          error instanceof ApiClientError
            ? error.message
            : 'Unable to snap coordinate to the road network.'
        setDraft((previous) =>
          updateLocationInDraft(previous, locationId, (record) =>
            applySnapError(record, message),
          ),
        )
      } finally {
        if (snapControllersRef.current.get(locationId) === controller) {
          snapControllersRef.current.delete(locationId)
        }
      }
    },
    [],
  )

  const updateAddressQuery = useCallback((locationId: string, query: string) => {
    setDraft((previous) =>
      updateLocationInDraft(previous, locationId, (record) =>
        applyAddressQueryChange(record, query),
      ),
    )
  }, [])

  const updateManualCoordinateInput = useCallback(
    (
      locationId: string,
      field: 'manualLatitude' | 'manualLongitude',
      value: string,
    ) => {
      setDraft((previous) =>
        updateLocationInDraft(previous, locationId, (record) =>
          applyManualCoordinateInputChange(record, field, value),
        ),
      )
    },
    [],
  )

  const searchLocationAddress = useCallback(async (locationId: string) => {
    const current = draftRef.current.locations[locationId]
    if (!current) {
      return
    }
    const trimmed = current.addressQuery.trim()
    if (trimmed.length === 0) {
      setDraft((previous) =>
        updateLocationInDraft(previous, locationId, (record) =>
          applyGeocodeError(
            record,
            'Enter a street address or landmark query before searching.',
          ),
        ),
      )
      return
    }

    geocodeControllersRef.current.get(locationId)?.abort()
    const controller = new AbortController()
    geocodeControllersRef.current.set(locationId, controller)

    setDraft((previous) =>
      updateLocationInDraft(previous, locationId, (record) =>
        applyGeocodePending(record, trimmed),
      ),
    )

    try {
      const geocodeResponse = await geocodeAddress(
        { query: trimmed, limit: 5 },
        controller.signal,
      )
      if (controller.signal.aborted) {
        return
      }
      setDraft((previous) =>
        updateLocationInDraft(previous, locationId, (record) =>
          applyGeocodeResponse(record, geocodeResponse),
        ),
      )
    } catch (error: unknown) {
      if (controller.signal.aborted) {
        return
      }
      const message =
        error instanceof ApiClientError
          ? error.code === 'geographic_provider_unconfigured'
            ? 'Address search is not configured on the server. You can continue immediately by entering latitude and longitude manually.'
            : error.message
          : 'Address lookup failed.'
      setDraft((previous) =>
        updateLocationInDraft(previous, locationId, (record) =>
          applyGeocodeError(record, message),
        ),
      )
    } finally {
      if (geocodeControllersRef.current.get(locationId) === controller) {
        geocodeControllersRef.current.delete(locationId)
      }
    }
  }, [])

  const confirmGeocodeCandidate = useCallback(
    (locationId: string, candidateIndex: number) => {
      const current = draftRef.current.locations[locationId]
      if (!current) {
        return
      }
      const updated = applyCandidateConfirmation(current, candidateIndex)
      if (!updated || !updated.originalCoordinate) {
        return
      }

      setDraft((previous) =>
        updateLocationInDraft(previous, locationId, () => updated),
      )
      invalidateMatrixAndResult(false)
      void runSnapForLocation(locationId, updated.originalCoordinate)
    },
    [invalidateMatrixAndResult, runSnapForLocation],
  )

  const confirmManualCoordinates = useCallback(
    (locationId: string) => {
      const current = draftRef.current.locations[locationId]
      if (!current) {
        return
      }
      const validation = validateAndConfirmManualCoordinates(
        current,
        current.manualLatitude,
        current.manualLongitude,
      )
      if (!validation.ok) {
        setDraft((previous) =>
          updateLocationInDraft(previous, locationId, (record) => ({
            ...record,
            snapError: validation.error,
          })),
        )
        return
      }

      setDraft((previous) =>
        updateLocationInDraft(previous, locationId, () => validation.record),
      )
      invalidateMatrixAndResult(false)
      void runSnapForLocation(locationId, validation.coordinate)
    },
    [invalidateMatrixAndResult, runSnapForLocation],
  )

  const resnapLocation = useCallback(
    (locationId: string) => {
      const current = draftRef.current.locations[locationId]
      if (!current || !current.isConfirmed || !current.originalCoordinate) {
        return
      }
      invalidateMatrixAndResult(false)
      void runSnapForLocation(locationId, current.originalCoordinate)
    },
    [invalidateMatrixAndResult, runSnapForLocation],
  )

  const repositionLocationFromMap = useCallback(
    (locationId: string, coordinate: CoordinateOutput) => {
      const current = draftRef.current.locations[locationId]
      if (!current || !current.isConfirmed) {
        return
      }
      const updated = applyMapPinReposition(current, coordinate)
      if (!updated || !updated.originalCoordinate) {
        return
      }
      setDraft((previous) =>
        updateLocationInDraft(previous, locationId, () => updated),
      )
      invalidateMatrixAndResult(false)
      void runSnapForLocation(locationId, updated.originalCoordinate)
    },
    [invalidateMatrixAndResult, runSnapForLocation],
  )

  const buildMatrix = useCallback(async () => {
    const currentDraft = draftRef.current
    const currentReadiness = evaluateGeographicReadiness(currentDraft, null)
    if (!currentReadiness.isMatrixReady) {
      return
    }

    matrixControllerRef.current?.abort()
    const controller = new AbortController()
    matrixControllerRef.current = controller

    setMatrixState((previous) => ({
      ...previous,
      phase: 'loading',
      error: null,
    }))

    try {
      const payload = buildTravelMatrixRequest(currentDraft)
      const apiMatrix = await buildGeographicMatrix(payload, controller.signal)
      if (controller.signal.aborted) {
        return
      }
      setMatrixState({
        phase: 'ready',
        matrix: apiMatrix,
        error: null,
        isStale: false,
      })
    } catch (error: unknown) {
      if (controller.signal.aborted) {
        return
      }
      setMatrixState((previous) => ({
        ...previous,
        phase: 'error',
        error: toGeographicExecutionError(
          error,
          'Unable to compute OSRM directed travel matrix.',
        ),
      }))
    } finally {
      if (matrixControllerRef.current === controller) {
        matrixControllerRef.current = null
      }
    }
  }, [])

  const executeOptimization = useCallback(
    async (onSucceeded?: (apiResponse: OptimizationResponse) => void) => {
      const currentDraft = draftRef.current
      const currentReadiness = evaluateGeographicReadiness(
        currentDraft,
        matrixState.matrix,
      )
      if (!currentReadiness.isOptimizationReady) {
        return
      }

      optimizeControllerRef.current?.abort()
      const controller = new AbortController()
      optimizeControllerRef.current = controller

      setRunPhase('running')
      setExecutionError(null)

      const startedAt = performance.now()
      try {
        const payload = buildGeographicOptimizationRequest(currentDraft, true)
        const apiResponse = await runGeographicOptimization(
          payload,
          controller.signal,
        )
        if (controller.signal.aborted) {
          return
        }
        const elapsed = Math.max(1, Math.round(performance.now() - startedAt))
        setResponse(apiResponse.optimization)
        setEnrichment(apiResponse.enrichment)
        setMatrixState({
          phase: 'ready',
          matrix: apiResponse.travel_matrix,
          error: null,
          isStale: false,
        })
        setRunPhase('idle')
        setLastLatencyMs(elapsed)
        onSucceeded?.(apiResponse.optimization)
      } catch (error: unknown) {
        if (controller.signal.aborted) {
          return
        }
        setRunPhase('error')
        setExecutionError(
          toGeographicExecutionError(
            error,
            'Unexpected error while executing geographic optimization.',
          ),
        )
      } finally {
        if (optimizeControllerRef.current === controller) {
          optimizeControllerRef.current = null
        }
      }
    },
    [matrixState.matrix],
  )

  const addDelivery = useCallback(() => {
    setDraft((previous) => addGeographicDelivery(previous))
    invalidateMatrixAndResult(true)
  }, [invalidateMatrixAndResult])

  const removeDelivery = useCallback(
    (deliveryId: string) => {
      geocodeControllersRef.current.get(deliveryId)?.abort()
      geocodeControllersRef.current.delete(deliveryId)
      snapControllersRef.current.get(deliveryId)?.abort()
      snapControllersRef.current.delete(deliveryId)
      setDraft((previous) => removeGeographicDelivery(previous, deliveryId))
      invalidateMatrixAndResult(true)
    },
    [invalidateMatrixAndResult],
  )

  const addVehicle = useCallback(() => {
    setDraft((previous) => addGeographicVehicle(previous))
    invalidateOptimizationResult()
  }, [invalidateOptimizationResult])

  const removeVehicle = useCallback(
    (vehicleId: string) => {
      setDraft((previous) => removeGeographicVehicle(previous, vehicleId))
      invalidateOptimizationResult()
    },
    [invalidateOptimizationResult],
  )

  const updateVehicleField = useCallback(
    (
      vehicleId: string,
      field: 'capacity' | 'fixed_cost' | 'variable_cost',
      value: string,
    ) => {
      setDraft((previous) =>
        updateGeographicVehicleField(previous, vehicleId, field, value),
      )
      invalidateOptimizationResult()
    },
    [invalidateOptimizationResult],
  )

  const updateDeliveryDemand = useCallback(
    (deliveryId: string, value: string) => {
      setDraft((previous) =>
        updateGeographicDeliveryDemand(previous, deliveryId, value),
      )
      invalidateOptimizationResult()
    },
    [invalidateOptimizationResult],
  )

  const toggleDeliveryMandatory = useCallback(
    (deliveryId: string) => {
      setDraft((previous) =>
        toggleGeographicDeliveryMandatory(previous, deliveryId),
      )
      invalidateOptimizationResult()
    },
    [invalidateOptimizationResult],
  )

  const updateDeliveryPenalty = useCallback(
    (deliveryId: string, amount: string) => {
      setDraft((previous) =>
        updateGeographicDeliveryPenalty(previous, deliveryId, amount),
      )
      invalidateOptimizationResult()
    },
    [invalidateOptimizationResult],
  )

  const updateSolverConfig = useCallback(
    (patch: {
      time_limit_seconds?: number
      first_solution_strategy?: FirstSolutionStrategy
      local_search_strategy?: LocalSearchStrategy
    }) => {
      setDraft((previous) => updateGeographicSolverConfig(previous, patch))
      setExecutionError(null)
    },
    [],
  )

  const clearResult = useCallback(() => {
    optimizeControllerRef.current?.abort()
    optimizeControllerRef.current = null
    setResponse(null)
    setEnrichment(null)
    setRunPhase('idle')
    setExecutionError(null)
    setLastLatencyMs(null)
  }, [])

  const resetDraft = useCallback(() => {
    abortAllRequests()
    setDraft(createInitialGeographicDraft())
    setMatrixState(INITIAL_MATRIX_STATE)
    setResponse(null)
    setEnrichment(null)
    setRunPhase('idle')
    setExecutionError(null)
    setLastLatencyMs(null)
    setIsModified(false)
  }, [abortAllRequests])

  return {
    draft,
    orderedLocations,
    readiness,
    matrixState,
    response,
    enrichment,
    runPhase,
    executionError,
    lastLatencyMs,
    isModified,
    updateAddressQuery,
    updateManualCoordinateInput,
    searchLocationAddress,
    confirmGeocodeCandidate,
    confirmManualCoordinates,
    resnapLocation,
    repositionLocationFromMap,
    buildMatrix,
    executeOptimization,
    addDelivery,
    removeDelivery,
    addVehicle,
    removeVehicle,
    updateVehicleField,
    updateDeliveryDemand,
    toggleDeliveryMandatory,
    updateDeliveryPenalty,
    updateSolverConfig,
    clearResult,
    resetDraft,
  }
}
