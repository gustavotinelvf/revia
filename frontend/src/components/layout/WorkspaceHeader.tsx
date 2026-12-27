import { Button } from "../ui/Button";
import { BrandMarkIcon, RefreshIcon } from "../ui/Icons";
import { StatusIndicator, type StatusTone } from "../ui/StatusIndicator";
import type { BackendHealthState } from "../../types/api";
import type { StageDefinition, WorkspaceStage } from "../../types/navigation";

export interface WorkspaceHeaderProps {
  readonly stages: readonly StageDefinition[];
  readonly activeStage: WorkspaceStage;
  readonly onSelectStage: (stage: WorkspaceStage) => void;
  readonly health: BackendHealthState;
  readonly onRefreshHealth: () => void;
}

function getHealthTone(status: BackendHealthState["status"]): StatusTone {
  switch (status) {
    case "healthy":
      return "cyan";
    case "checking":
      return "neutral";
    case "unreachable":
      return "amber";
  }
}

function getHealthLabel(health: BackendHealthState): string {
  switch (health.status) {
    case "healthy":
      return health.latencyMs !== null
        ? `API Healthy · ${health.latencyMs} ms`
        : "API Healthy";
    case "checking":
      return "Checking API";
    case "unreachable":
      return "API Unreachable";
  }
}

export function WorkspaceHeader({
  stages,
  activeStage,
  onSelectStage,
  health,
  onRefreshHealth,
}: WorkspaceHeaderProps) {
  const isChecking = health.status === "checking";

  return (
    <header className="desk-header">
      <div className="desk-identity">
        <span className="desk-brand-mark" aria-hidden="true">
          <BrandMarkIcon />
        </span>
        <div className="desk-identity__copy">
          <span className="desk-identity__title">ReVia</span>
          <span className="desk-identity__context">HVRP Route Desk</span>
        </div>
      </div>

      <nav className="stage-nav" aria-label="Optimization workflow stages">
        {stages.map((stage) => {
          const isActive = stage.id === activeStage;
          return (
            <button
              key={stage.id}
              id={`stage-tab-${stage.id}`}
              type="button"
              className={
                isActive
                  ? "stage-nav__tab stage-nav__tab--active"
                  : "stage-nav__tab"
              }
              aria-current={isActive ? "page" : undefined}
              onClick={() => onSelectStage(stage.id)}
            >
              {stage.label}
            </button>
          );
        })}
      </nav>

      <div className="desk-header__status">
        <StatusIndicator
          tone={getHealthTone(health.status)}
          label={getHealthLabel(health)}
        />
        <Button
          id="header-verify-api"
          variant="secondary"
          size="compact"
          onClick={onRefreshHealth}
          disabled={isChecking}
          aria-label="Verify backend API health"
        >
          <RefreshIcon className={isChecking ? "icon-spin" : undefined} />
          <span className="desk-header__verify-label">Verify</span>
        </Button>
      </div>
    </header>
  );
}
