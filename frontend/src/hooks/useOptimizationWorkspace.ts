import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  HVRP_SMALL_V1_METADATA,
  HVRP_SMALL_V1_REFERENCE_RESPONSE,
  cloneBenchmarkRequest,
} from '../data/benchmarkHvrpSmallV1'
import { ApiClientError } from '../services/httpClient'
import { runOptimization } from '../services/reviaApi'
import type {
  FirstSolutionStrategy,
  LocalSearchStrategy,
  OptimizationRequest,
  OptimizationResponse,
} from '../types/optimization'
import type {
  DeckTab,
  MobileDriverTab,
  NullableTravelMatrix,
  OptimizationExecutionError,
  OptimizationRunPhase,
  ResultSource,
  RouteLegViewModel,
  RouteViewModel,
  StudioSelection,
  WorkspaceMode,
} from '../types/workspace'
import {
  GEOGRAPHIC_SCENARIO_METADATA,
  computeGeographicSchematicPositions,
  formatGeographicReadinessSummary,
  toGeographicOptimizationProjection,
} from '../utils/geographicViewModel'
import {
  applyVehicleSelection,
  buildRouteViewModels,
  computeScenarioTotals,
  computeSchematicPositions,
  findAsymmetricPairs,
  getVehicleIdentityMap,
} from '../utils/hvrpViewModel'
import { useGeographicPlanning } from './useGeographicPlanning'

function toExecutionError(error: unknown): OptimizationExecutionError {
  if (error instanceof ApiClientError) {
    const details = error.validationIssues.map((issue) => {
      const path = issue.loc.join('.')
      return path ? `${path}: ${issue.msg}` : issue.msg
    })
    return {
      message: error.message,
      code: error.code,
      status: error.status,
      details,
    }
  }
  return {
    message: 'Unexpected error while executing optimization.',
    code: 'unexpected_error',
    status: null,
    details: [],
  }
}

export function useOptimizationWorkspace() {
  const [workspaceMode, setWorkspaceModeState] =
    useState<WorkspaceMode>('synthetic_benchmark')

  // Synthetic benchmark workspace state (preserved intact)
  const [syntheticScenario, setSyntheticScenario] =
    useState<OptimizationRequest>(() => cloneBenchmarkRequest())
  const [isSyntheticModified, setIsSyntheticModified] = useState(false)
  const [syntheticResponse, setSyntheticResponse] =
    useState<OptimizationResponse | null>(null)
  const [syntheticResultSource, setSyntheticResultSource] =
    useState<ResultSource>('none')
  const [syntheticRunPhase, setSyntheticRunPhase] =
    useState<OptimizationRunPhase>('idle')
  const [syntheticExecutionError, setSyntheticExecutionError] =
    useState<OptimizationExecutionError | null>(null)
  const [syntheticLastLatencyMs, setSyntheticLastLatencyMs] = useState<
    number | null
  >(null)

  // Geographic planning workspace state (dedicated hook)
  const geographic = useGeographicPlanning()

  // Shared presentation state
  const [focusMap, setFocusMap] = useState(false)
  const [activeTab, setActiveTab] = useState<DeckTab>('ribbons')
  const [mobileTab, setMobileTab] = useState<MobileDriverTab>('route')
  const [mobileVehicleId, setMobileVehicleId] = useState<string>('V1')
  const [selection, setSelection] = useState<StudioSelection>({
    vehicleId: null,
    nodeId: null,
    legId: null,
  })
  const [expandedVehicles, setExpandedVehicles] = useState<
    Readonly<Record<string, boolean>>
  >({})
  const [animateRoutes, setAnimateRoutes] = useState(false)

  const syntheticAbortControllerRef = useRef<AbortController | null>(null)
  const animationTimerRef = useRef<number | null>(null)

  useEffect(() => {
    return () => {
      syntheticAbortControllerRef.current?.abort()
      if (animationTimerRef.current !== null) {
        window.clearTimeout(animationTimerRef.current)
      }
    }
  }, [])

  const isGeographicMode = workspaceMode === 'geographic'

  const geographicScenarioProjection = useMemo(
    () =>
      toGeographicOptimizationProjection(
        geographic.draft,
        geographic.matrixState.matrix,
      ),
    [geographic.draft, geographic.matrixState.matrix],
  )

  const scenario = isGeographicMode
    ? geographicScenarioProjection
    : syntheticScenario
  const response = isGeographicMode ? geographic.response : syntheticResponse
  const resultSource: ResultSource = isGeographicMode
    ? geographic.response
      ? 'live_api'
      : 'none'
    : syntheticResultSource
  const runPhase = isGeographicMode ? geographic.runPhase : syntheticRunPhase
  const executionError = isGeographicMode
    ? geographic.executionError
    : syntheticExecutionError
  const lastLatencyMs = isGeographicMode
    ? geographic.lastLatencyMs
    : syntheticLastLatencyMs
  const isScenarioModified = isGeographicMode
    ? geographic.isModified
    : isSyntheticModified
  const metadata = isGeographicMode
    ? GEOGRAPHIC_SCENARIO_METADATA
    : HVRP_SMALL_V1_METADATA
  const enrichment = isGeographicMode ? geographic.enrichment : null

  const activeMatrix: NullableTravelMatrix | null = isGeographicMode
    ? geographic.matrixState.matrix
    : syntheticScenario.travel_matrix

  const routes: readonly RouteViewModel[] = useMemo(
    () => buildRouteViewModels(scenario, response),
    [scenario, response],
  )

  const allLegs: readonly RouteLegViewModel[] = useMemo(
    () => routes.flatMap((route) => route.legs),
    [routes],
  )

  const scenarioTotals = useMemo(
    () => computeScenarioTotals(scenario),
    [scenario],
  )

  const vehicleIdentityMap = useMemo(
    () => getVehicleIdentityMap(scenario.vehicles),
    [scenario.vehicles],
  )

  const nodePositions = useMemo(
    () =>
      isGeographicMode
        ? computeGeographicSchematicPositions(geographic.draft)
        : computeSchematicPositions(syntheticScenario),
    [isGeographicMode, geographic.draft, syntheticScenario],
  )

  const asymmetricPairs = useMemo(
    () => (activeMatrix ? findAsymmetricPairs(activeMatrix) : []),
    [activeMatrix],
  )

  const triggerRouteDrawAnimation = useCallback(() => {
    if (animationTimerRef.current !== null) {
      window.clearTimeout(animationTimerRef.current)
    }
    setAnimateRoutes(true)
    animationTimerRef.current = window.setTimeout(() => {
      setAnimateRoutes(false)
      animationTimerRef.current = null
    }, 620)
  }, [])

  const applyPostOptimizationSelection = useCallback(
    (apiResponse: OptimizationResponse) => {
      const firstRoute = apiResponse.routes[0]
      if (firstRoute) {
        setMobileVehicleId(firstRoute.vehicle_id)
        const defaultLegIndex = firstRoute.stops.length > 1 ? 1 : 0
        setSelection({
          vehicleId: null,
          nodeId: null,
          legId: `${firstRoute.vehicle_id}-${defaultLegIndex}`,
        })
      }
      triggerRouteDrawAnimation()
    },
    [triggerRouteDrawAnimation],
  )

  const switchWorkspaceMode = useCallback(
    (nextMode: WorkspaceMode) => {
      if (nextMode === workspaceMode) {
        return
      }
      setWorkspaceModeState(nextMode)
      setSelection({ vehicleId: null, nodeId: null, legId: null })
      if (nextMode === 'synthetic_benchmark') {
        setActiveTab((previous) =>
          previous === 'locations' ? 'ribbons' : previous,
        )
      } else if (!geographic.readiness.isOptimizationReady) {
        setFocusMap(false)
        setActiveTab('locations')
      }
    },
    [geographic.readiness.isOptimizationReady, workspaceMode],
  )

  const executeSyntheticOptimization = useCallback(async () => {
    syntheticAbortControllerRef.current?.abort()
    const controller = new AbortController()
    syntheticAbortControllerRef.current = controller

    setSyntheticRunPhase('running')
    setSyntheticExecutionError(null)
    setSelection({ vehicleId: null, nodeId: null, legId: null })

    const startedAt = performance.now()
    try {
      const apiResponse = await runOptimization(
        syntheticScenario,
        controller.signal,
      )
      if (controller.signal.aborted) {
        return
      }
      const elapsed = Math.max(1, Math.round(performance.now() - startedAt))
      setSyntheticResponse(apiResponse)
      setSyntheticResultSource('live_api')
      setSyntheticRunPhase('idle')
      setSyntheticLastLatencyMs(elapsed)
      applyPostOptimizationSelection(apiResponse)
    } catch (error: unknown) {
      if (controller.signal.aborted) {
        return
      }
      setSyntheticRunPhase('error')
      setSyntheticExecutionError(toExecutionError(error))
    }
  }, [applyPostOptimizationSelection, syntheticScenario])

  const executeOptimization = useCallback(async () => {
    if (isGeographicMode) {
      setSelection({ vehicleId: null, nodeId: null, legId: null })
      await geographic.executeOptimization(applyPostOptimizationSelection)
      return
    }
    await executeSyntheticOptimization()
  }, [
    applyPostOptimizationSelection,
    executeSyntheticOptimization,
    geographic,
    isGeographicMode,
  ])

  const loadReferencePreview = useCallback(() => {
    syntheticAbortControllerRef.current?.abort()
    setWorkspaceModeState('synthetic_benchmark')
    const freshBenchmark = cloneBenchmarkRequest()
    setSyntheticScenario(freshBenchmark)
    setIsSyntheticModified(false)
    setSyntheticResponse(HVRP_SMALL_V1_REFERENCE_RESPONSE)
    setSyntheticResultSource('reference_preview')
    setSyntheticRunPhase('idle')
    setSyntheticExecutionError(null)
    setSyntheticLastLatencyMs(null)
    setMobileVehicleId('V1')
    setSelection({ vehicleId: null, nodeId: null, legId: 'V1-1' })
    setActiveTab((previous) =>
      previous === 'locations' ? 'ribbons' : previous,
    )
    triggerRouteDrawAnimation()
  }, [triggerRouteDrawAnimation])

  const clearResult = useCallback(() => {
    setSelection({ vehicleId: null, nodeId: null, legId: null })
    if (isGeographicMode) {
      geographic.clearResult()
      return
    }
    syntheticAbortControllerRef.current?.abort()
    setSyntheticResponse(null)
    setSyntheticResultSource('none')
    setSyntheticRunPhase('idle')
    setSyntheticExecutionError(null)
    setSyntheticLastLatencyMs(null)
  }, [geographic, isGeographicMode])

  const resetToBenchmark = useCallback(() => {
    setSelection({ vehicleId: null, nodeId: null, legId: null })
    if (isGeographicMode) {
      geographic.resetDraft()
      return
    }
    syntheticAbortControllerRef.current?.abort()
    setSyntheticScenario(cloneBenchmarkRequest())
    setIsSyntheticModified(false)
    setSyntheticResponse(null)
    setSyntheticResultSource('none')
    setSyntheticRunPhase('idle')
    setSyntheticExecutionError(null)
    setSyntheticLastLatencyMs(null)
  }, [geographic, isGeographicMode])

  const invalidateSyntheticStaleResult = useCallback(() => {
    setIsSyntheticModified(true)
    if (syntheticResultSource !== 'none') {
      setSyntheticResponse(null)
      setSyntheticResultSource('none')
      setSelection({ vehicleId: null, nodeId: null, legId: null })
    }
    setSyntheticExecutionError(null)
    setSyntheticRunPhase('idle')
  }, [syntheticResultSource])

  const updateVehicleField = useCallback(
    (
      vehicleId: string,
      field: 'capacity' | 'fixed_cost' | 'variable_cost',
      value: string,
    ) => {
      if (isGeographicMode) {
        geographic.updateVehicleField(vehicleId, field, value)
        setSelection({ vehicleId: null, nodeId: null, legId: null })
        return
      }
      setSyntheticScenario((previous) => ({
        ...previous,
        vehicles: previous.vehicles.map((vehicle) => {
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
      }))
      invalidateSyntheticStaleResult()
    },
    [geographic, invalidateSyntheticStaleResult, isGeographicMode],
  )

  const updateDeliveryDemand = useCallback(
    (deliveryId: string, value: string) => {
      if (isGeographicMode) {
        geographic.updateDeliveryDemand(deliveryId, value)
        setSelection({ vehicleId: null, nodeId: null, legId: null })
        return
      }
      setSyntheticScenario((previous) => ({
        ...previous,
        deliveries: previous.deliveries.map((delivery) =>
          delivery.delivery_id === deliveryId
            ? { ...delivery, demand: { ...delivery.demand, value } }
            : delivery,
        ),
      }))
      invalidateSyntheticStaleResult()
    },
    [geographic, invalidateSyntheticStaleResult, isGeographicMode],
  )

  const toggleDeliveryMandatory = useCallback(
    (deliveryId: string) => {
      if (isGeographicMode) {
        geographic.toggleDeliveryMandatory(deliveryId)
        setSelection({ vehicleId: null, nodeId: null, legId: null })
        return
      }
      setSyntheticScenario((previous) => {
        const target = previous.deliveries.find(
          (delivery) => delivery.delivery_id === deliveryId,
        )
        const nextMandatory = target?.is_mandatory === false
        const currency =
          previous.vehicles[0]?.cost_profile.fixed_cost.currency ?? 'BRL'
        const existingPenalties = previous.penalties ?? {}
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
          ...previous,
          deliveries: previous.deliveries.map((delivery) =>
            delivery.delivery_id === deliveryId
              ? { ...delivery, is_mandatory: nextMandatory }
              : delivery,
          ),
          penalties:
            Object.keys(nextPenalties).length > 0 ? nextPenalties : undefined,
        }
      })
      invalidateSyntheticStaleResult()
    },
    [geographic, invalidateSyntheticStaleResult, isGeographicMode],
  )

  const updateDeliveryPenalty = useCallback(
    (deliveryId: string, amount: string) => {
      if (isGeographicMode) {
        geographic.updateDeliveryPenalty(deliveryId, amount)
        setSelection({ vehicleId: null, nodeId: null, legId: null })
        return
      }
      setSyntheticScenario((previous) => {
        const currency =
          previous.vehicles[0]?.cost_profile.fixed_cost.currency ?? 'BRL'
        return {
          ...previous,
          penalties: {
            ...(previous.penalties ?? {}),
            [deliveryId]: { amount, currency },
          },
        }
      })
      invalidateSyntheticStaleResult()
    },
    [geographic, invalidateSyntheticStaleResult, isGeographicMode],
  )

  const updateSolverConfig = useCallback(
    (patch: {
      time_limit_seconds?: number
      first_solution_strategy?: FirstSolutionStrategy
      local_search_strategy?: LocalSearchStrategy
    }) => {
      if (isGeographicMode) {
        geographic.updateSolverConfig(patch)
        return
      }
      setSyntheticScenario((previous) => ({
        ...previous,
        solver_config: {
          ...previous.solver_config,
          ...patch,
        },
      }))
      setSyntheticExecutionError(null)
    },
    [geographic, isGeographicMode],
  )

  const selectVehicleFilter = useCallback(
    (vehicleId: string | null) => {
      setSelection((previous) =>
        applyVehicleSelection(previous, vehicleId, routes),
      )
    },
    [routes],
  )

  const selectLeg = useCallback(
    (legId: string | null, linkedNodeId: string | null = null) => {
      setSelection((previous) => ({
        ...previous,
        legId,
        nodeId: linkedNodeId,
      }))
    },
    [],
  )

  const selectNode = useCallback(
    (nodeId: string) => {
      setSelection((previous) => {
        if (previous.nodeId === nodeId) {
          return { ...previous, nodeId: null }
        }
        const incomingLeg = allLegs.find(
          (leg) => !leg.isReturn && leg.to === nodeId,
        )
        return {
          ...previous,
          nodeId,
          legId: incomingLeg?.id ?? previous.legId,
        }
      })
    },
    [allLegs],
  )

  const toggleVehicleExpanded = useCallback(
    (vehicleId: string) => {
      setExpandedVehicles((previous) => ({
        ...previous,
        [vehicleId]: !(previous[vehicleId] ?? true),
      }))
      setSelection((previous) =>
        applyVehicleSelection(
          previous,
          previous.vehicleId === vehicleId ? null : vehicleId,
          routes,
        ),
      )
    },
    [routes],
  )

  const clearSelection = useCallback(() => {
    setSelection({ vehicleId: null, nodeId: null, legId: null })
  }, [])

  const canOptimize = isGeographicMode
    ? geographic.readiness.isOptimizationReady
    : true

  const optimizeDisabledReason = useMemo(() => {
    if (!isGeographicMode) {
      return null
    }
    return formatGeographicReadinessSummary(
      geographic.readiness,
      geographic.draft.locations,
      { activeTab, focusMap },
    )
  }, [
    activeTab,
    focusMap,
    geographic.draft.locations,
    geographic.readiness,
    isGeographicMode,
  ])

  return {
    workspaceMode,
    isGeographicMode,
    switchWorkspaceMode,
    metadata,
    scenario,
    isScenarioModified,
    response,
    enrichment,
    resultSource,
    runPhase,
    executionError,
    lastLatencyMs,
    activeMatrix,
    routes,
    allLegs,
    scenarioTotals,
    vehicleIdentityMap,
    nodePositions,
    asymmetricPairs,
    canOptimize,
    optimizeDisabledReason,
    geographic,
    focusMap,
    setFocusMap,
    activeTab,
    setActiveTab,
    mobileTab,
    setMobileTab,
    mobileVehicleId,
    setMobileVehicleId,
    selection,
    selectVehicleFilter,
    selectLeg,
    selectNode,
    clearSelection,
    expandedVehicles,
    toggleVehicleExpanded,
    animateRoutes,
    executeOptimization,
    loadReferencePreview,
    clearResult,
    resetToBenchmark,
    updateVehicleField,
    updateDeliveryDemand,
    toggleDeliveryMandatory,
    updateDeliveryPenalty,
    updateSolverConfig,
  }
}
