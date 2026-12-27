import { useCallback, useEffect, useRef, useState } from "react";

import { ApiClientError } from "../services/httpClient";
import { checkBackendHealth } from "../services/reviaApi";
import type { BackendHealthState } from "../types/api";

const INITIAL_HEALTH_STATE: BackendHealthState = {
  status: "checking",
  latencyMs: null,
  checkedAt: null,
  errorMessage: null,
};

export interface UseBackendHealthResult {
  readonly health: BackendHealthState;
  readonly refresh: () => void;
}

export function useBackendHealth(): UseBackendHealthResult {
  const [health, setHealth] =
    useState<BackendHealthState>(INITIAL_HEALTH_STATE);
  const activeControllerRef = useRef<AbortController | null>(null);

  const executeProbe = useCallback(async (showCheckingState: boolean) => {
    activeControllerRef.current?.abort();
    const controller = new AbortController();
    activeControllerRef.current = controller;

    if (showCheckingState) {
      setHealth((previous) => ({
        ...previous,
        status: "checking",
        errorMessage: null,
      }));
    }

    const startedAt = performance.now();

    try {
      await checkBackendHealth(controller.signal);
      if (controller.signal.aborted) {
        return;
      }

      const elapsedMs = Math.max(1, Math.round(performance.now() - startedAt));
      setHealth({
        status: "healthy",
        latencyMs: elapsedMs,
        checkedAt: new Date().toISOString(),
        errorMessage: null,
      });
    } catch (error: unknown) {
      if (controller.signal.aborted) {
        return;
      }

      const message =
        error instanceof ApiClientError
          ? error.message
          : "Unable to verify backend availability.";

      setHealth({
        status: "unreachable",
        latencyMs: null,
        checkedAt: new Date().toISOString(),
        errorMessage: message,
      });
    }
  }, []);

  useEffect(() => {
    // Schedule probe via microtask to keep state transitions outside synchronous effect setup
    queueMicrotask(() => {
      void executeProbe(false);
    });

    return () => {
      activeControllerRef.current?.abort();
    };
  }, [executeProbe]);

  const refresh = useCallback(() => {
    void executeProbe(true);
  }, [executeProbe]);

  return { health, refresh };
}
