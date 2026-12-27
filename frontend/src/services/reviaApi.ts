import { ApiClientError, httpClient } from "./httpClient";
import type { HealthResponse } from "../types/api";
import type {
  OptimizationRequest,
  OptimizationResponse,
} from "../types/optimization";

export const API_ENDPOINTS = {
  health: "/health",
  optimizations: "/api/v1/optimizations",
} as const;

function isHealthResponse(value: unknown): value is HealthResponse {
  return (
    typeof value === "object" &&
    value !== null &&
    "status" in value &&
    (value as { status: unknown }).status === "healthy"
  );
}

export async function checkBackendHealth(
  signal?: AbortSignal,
): Promise<HealthResponse> {
  const payload = await httpClient.get<unknown>(API_ENDPOINTS.health, {
    signal,
    timeoutMs: 5_000,
  });

  if (!isHealthResponse(payload)) {
    throw new ApiClientError({
      message: "Received an unexpected payload from GET /health.",
      status: null,
      code: "invalid_health_payload",
    });
  }

  return payload;
}

export async function runOptimization(
  payload: OptimizationRequest,
  signal?: AbortSignal,
): Promise<OptimizationResponse> {
  return httpClient.post<OptimizationResponse>(
    API_ENDPOINTS.optimizations,
    payload,
    {
      signal,
      timeoutMs: 60_000,
    },
  );
}
