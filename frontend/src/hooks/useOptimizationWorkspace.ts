import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  HVRP_SMALL_V1_METADATA,
  HVRP_SMALL_V1_REFERENCE_RESPONSE,
  cloneBenchmarkRequest,
} from "../data/benchmarkHvrpSmallV1";
import { ApiClientError } from "../services/httpClient";
import { runOptimization } from "../services/reviaApi";
import type {
  FirstSolutionStrategy,
  LocalSearchStrategy,
  OptimizationRequest,
  OptimizationResponse,
} from "../types/optimization";
import type {
  DeckTab,
  MobileDriverTab,
  OptimizationExecutionError,
  OptimizationRunPhase,
  ResultSource,
  RouteLegViewModel,
  RouteViewModel,
  StudioSelection,
} from "../types/workspace";
import {
  buildRouteViewModels,
  computeScenarioTotals,
  computeSchematicPositions,
  findAsymmetricPairs,
  getVehicleIdentityMap,
} from "../utils/hvrpViewModel";

function toExecutionError(error: unknown): OptimizationExecutionError {
  if (error instanceof ApiClientError) {
    const details = error.validationIssues.map((issue) => {
      const path = issue.loc.join(".");
      return path ? `${path}: ${issue.msg}` : issue.msg;
    });
    return {
      message: error.message,
      code: error.code,
      status: error.status,
      details,
    };
  }
  return {
    message: "Unexpected error while executing optimization.",
    code: "unexpected_error",
    status: null,
    details: [],
  };
}

export function useOptimizationWorkspace() {
  const [scenario, setScenario] = useState<OptimizationRequest>(() =>
    cloneBenchmarkRequest(),
  );
  const [isScenarioModified, setIsScenarioModified] = useState(false);
  const [response, setResponse] = useState<OptimizationResponse | null>(null);
  const [resultSource, setResultSource] = useState<ResultSource>("none");
  const [runPhase, setRunPhase] = useState<OptimizationRunPhase>("idle");
  const [executionError, setExecutionError] =
    useState<OptimizationExecutionError | null>(null);
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null);

  const [focusMap, setFocusMap] = useState(false);
  const [activeTab, setActiveTab] = useState<DeckTab>("ribbons");
  const [mobileTab, setMobileTab] = useState<MobileDriverTab>("route");
  const [mobileVehicleId, setMobileVehicleId] = useState<string>("V1");
  const [selection, setSelection] = useState<StudioSelection>({
    vehicleId: null,
    nodeId: null,
    legId: null,
  });
  const [expandedVehicles, setExpandedVehicles] = useState<
    Readonly<Record<string, boolean>>
  >({});
  const [animateRoutes, setAnimateRoutes] = useState(false);

  const abortControllerRef = useRef<AbortController | null>(null);
  const animationTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
      if (animationTimerRef.current !== null) {
        window.clearTimeout(animationTimerRef.current);
      }
    };
  }, []);

  const routes: readonly RouteViewModel[] = useMemo(
    () => buildRouteViewModels(scenario, response),
    [scenario, response],
  );

  const allLegs: readonly RouteLegViewModel[] = useMemo(
    () => routes.flatMap((route) => route.legs),
    [routes],
  );

  const scenarioTotals = useMemo(
    () => computeScenarioTotals(scenario),
    [scenario],
  );

  const vehicleIdentityMap = useMemo(
    () => getVehicleIdentityMap(scenario.vehicles),
    [scenario.vehicles],
  );

  const nodePositions = useMemo(
    () => computeSchematicPositions(scenario),
    [scenario],
  );

  const asymmetricPairs = useMemo(
    () => findAsymmetricPairs(scenario.travel_matrix),
    [scenario.travel_matrix],
  );

  const triggerRouteDrawAnimation = useCallback(() => {
    if (animationTimerRef.current !== null) {
      window.clearTimeout(animationTimerRef.current);
    }
    setAnimateRoutes(true);
    animationTimerRef.current = window.setTimeout(() => {
      setAnimateRoutes(false);
      animationTimerRef.current = null;
    }, 620);
  }, []);

  const executeOptimization = useCallback(async () => {
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    setRunPhase("running");
    setExecutionError(null);
    setSelection({ vehicleId: null, nodeId: null, legId: null });

    const startedAt = performance.now();
    try {
      const apiResponse = await runOptimization(scenario, controller.signal);
      if (controller.signal.aborted) {
        return;
      }
      const elapsed = Math.max(1, Math.round(performance.now() - startedAt));
      setResponse(apiResponse);
      setResultSource("live_api");
      setRunPhase("idle");
      setLastLatencyMs(elapsed);

      const firstRoute = apiResponse.routes[0];
      if (firstRoute) {
        setMobileVehicleId(firstRoute.vehicle_id);
        const defaultLegIndex = firstRoute.stops.length > 1 ? 1 : 0;
        setSelection({
          vehicleId: null,
          nodeId: null,
          legId: `${firstRoute.vehicle_id}-${defaultLegIndex}`,
        });
      }
      triggerRouteDrawAnimation();
    } catch (error: unknown) {
      if (controller.signal.aborted) {
        return;
      }
      setRunPhase("error");
      setExecutionError(toExecutionError(error));
    }
  }, [scenario, triggerRouteDrawAnimation]);

  const loadReferencePreview = useCallback(() => {
    abortControllerRef.current?.abort();
    const freshBenchmark = cloneBenchmarkRequest();
    setScenario(freshBenchmark);
    setIsScenarioModified(false);
    setResponse(HVRP_SMALL_V1_REFERENCE_RESPONSE);
    setResultSource("reference_preview");
    setRunPhase("idle");
    setExecutionError(null);
    setLastLatencyMs(null);
    setMobileVehicleId("V1");
    setSelection({ vehicleId: null, nodeId: null, legId: "V1-1" });
    triggerRouteDrawAnimation();
  }, [triggerRouteDrawAnimation]);

  const clearResult = useCallback(() => {
    abortControllerRef.current?.abort();
    setResponse(null);
    setResultSource("none");
    setRunPhase("idle");
    setExecutionError(null);
    setLastLatencyMs(null);
    setSelection({ vehicleId: null, nodeId: null, legId: null });
  }, []);

  const resetToBenchmark = useCallback(() => {
    abortControllerRef.current?.abort();
    setScenario(cloneBenchmarkRequest());
    setIsScenarioModified(false);
    setResponse(null);
    setResultSource("none");
    setRunPhase("idle");
    setExecutionError(null);
    setLastLatencyMs(null);
    setSelection({ vehicleId: null, nodeId: null, legId: null });
  }, []);

  const invalidateStaleResult = useCallback(() => {
    setIsScenarioModified(true);
    if (resultSource !== "none") {
      setResponse(null);
      setResultSource("none");
      setSelection({ vehicleId: null, nodeId: null, legId: null });
    }
    setExecutionError(null);
    setRunPhase("idle");
  }, [resultSource]);

  const updateVehicleField = useCallback(
    (
      vehicleId: string,
      field: "capacity" | "fixed_cost" | "variable_cost",
      value: string,
    ) => {
      setScenario((previous) => ({
        ...previous,
        vehicles: previous.vehicles.map((vehicle) => {
          if (vehicle.vehicle_id !== vehicleId) {
            return vehicle;
          }
          if (field === "capacity") {
            return {
              ...vehicle,
              capacity: { ...vehicle.capacity, value },
            };
          }
          if (field === "fixed_cost") {
            return {
              ...vehicle,
              cost_profile: {
                ...vehicle.cost_profile,
                fixed_cost: {
                  ...vehicle.cost_profile.fixed_cost,
                  amount: value,
                },
              },
            };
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
          };
        }),
      }));
      invalidateStaleResult();
    },
    [invalidateStaleResult],
  );

  const updateDeliveryDemand = useCallback(
    (deliveryId: string, value: string) => {
      setScenario((previous) => ({
        ...previous,
        deliveries: previous.deliveries.map((delivery) =>
          delivery.delivery_id === deliveryId
            ? { ...delivery, demand: { ...delivery.demand, value } }
            : delivery,
        ),
      }));
      invalidateStaleResult();
    },
    [invalidateStaleResult],
  );

  const toggleDeliveryMandatory = useCallback(
    (deliveryId: string) => {
      setScenario((previous) => {
        const target = previous.deliveries.find(
          (delivery) => delivery.delivery_id === deliveryId,
        );
        const nextMandatory = target?.is_mandatory === false;
        const currency =
          previous.vehicles[0]?.cost_profile.fixed_cost.currency ?? "BRL";
        const existingPenalties = previous.penalties ?? {};
        const nextPenalties: Record<
          string,
          { readonly amount: string; readonly currency: string }
        > = Object.fromEntries(
          Object.entries(existingPenalties).filter(
            ([key]) => !(nextMandatory && key === deliveryId),
          ),
        );

        if (!nextMandatory && !nextPenalties[deliveryId]) {
          nextPenalties[deliveryId] = { amount: "150.00", currency };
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
        };
      });
      invalidateStaleResult();
    },
    [invalidateStaleResult],
  );

  const updateDeliveryPenalty = useCallback(
    (deliveryId: string, amount: string) => {
      setScenario((previous) => {
        const currency =
          previous.vehicles[0]?.cost_profile.fixed_cost.currency ?? "BRL";
        return {
          ...previous,
          penalties: {
            ...(previous.penalties ?? {}),
            [deliveryId]: { amount, currency },
          },
        };
      });
      invalidateStaleResult();
    },
    [invalidateStaleResult],
  );

  const updateSolverConfig = useCallback(
    (patch: {
      time_limit_seconds?: number;
      first_solution_strategy?: FirstSolutionStrategy;
      local_search_strategy?: LocalSearchStrategy;
    }) => {
      setScenario((previous) => ({
        ...previous,
        solver_config: {
          ...previous.solver_config,
          ...patch,
        },
      }));
      setExecutionError(null);
    },
    [],
  );

  const selectVehicleFilter = useCallback((vehicleId: string | null) => {
    setSelection((previous) => ({
      ...previous,
      vehicleId,
    }));
  }, []);

  const selectLeg = useCallback(
    (legId: string | null, linkedNodeId: string | null = null) => {
      setSelection((previous) => ({
        ...previous,
        legId,
        nodeId: linkedNodeId,
      }));
    },
    [],
  );

  const selectNode = useCallback(
    (nodeId: string) => {
      setSelection((previous) => {
        if (previous.nodeId === nodeId) {
          return { ...previous, nodeId: null };
        }
        const incomingLeg = allLegs.find(
          (leg) => !leg.isReturn && leg.to === nodeId,
        );
        return {
          ...previous,
          nodeId,
          legId: incomingLeg?.id ?? previous.legId,
        };
      });
    },
    [allLegs],
  );

  const toggleVehicleExpanded = useCallback((vehicleId: string) => {
    setExpandedVehicles((previous) => ({
      ...previous,
      [vehicleId]: !(previous[vehicleId] ?? true),
    }));
    setSelection((previous) => ({
      ...previous,
      vehicleId: previous.vehicleId === vehicleId ? null : vehicleId,
    }));
  }, []);

  const clearSelection = useCallback(() => {
    setSelection({ vehicleId: null, nodeId: null, legId: null });
  }, []);

  return {
    metadata: HVRP_SMALL_V1_METADATA,
    scenario,
    isScenarioModified,
    response,
    resultSource,
    runPhase,
    executionError,
    lastLatencyMs,
    routes,
    allLegs,
    scenarioTotals,
    vehicleIdentityMap,
    nodePositions,
    asymmetricPairs,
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
  };
}
