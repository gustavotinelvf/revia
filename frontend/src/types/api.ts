export interface HealthResponse {
  readonly status: "healthy";
}

export interface ApiStructuredErrorPayload {
  readonly error: string;
  readonly detail: string;
}

export interface FastApiValidationIssue {
  readonly loc: readonly (string | number)[];
  readonly msg: string;
  readonly type: string;
}

export interface FastApiValidationErrorPayload {
  readonly detail: readonly FastApiValidationIssue[];
}

export type BackendConnectionStatus = "checking" | "healthy" | "unreachable";

export interface BackendHealthState {
  readonly status: BackendConnectionStatus;
  readonly latencyMs: number | null;
  readonly checkedAt: string | null;
  readonly errorMessage: string | null;
}
