import type { ReactNode } from "react";

import { WorkspaceHeader } from "./WorkspaceHeader";
import type { BackendHealthState } from "../../types/api";
import type { StageDefinition, WorkspaceStage } from "../../types/navigation";

export interface AppShellProps {
  readonly stages: readonly StageDefinition[];
  readonly activeStage: WorkspaceStage;
  readonly onSelectStage: (stage: WorkspaceStage) => void;
  readonly health: BackendHealthState;
  readonly onRefreshHealth: () => void;
  readonly children: ReactNode;
}

export function AppShell({
  stages,
  activeStage,
  onSelectStage,
  health,
  onRefreshHealth,
  children,
}: AppShellProps) {
  return (
    <div className="desk-shell">
      <div className="desk-container">
        <WorkspaceHeader
          stages={stages}
          activeStage={activeStage}
          onSelectStage={onSelectStage}
          health={health}
          onRefreshHealth={onRefreshHealth}
        />

        <main className="desk-main">{children}</main>

        <footer className="desk-footer">
          <span>
            ReVia · Static Single-Depot Heterogeneous Vehicle Routing (HVRP)
          </span>
          <span className="mono">
            REST v1 · Exact Decimal Accounting · Independent Gate 3 Validation
          </span>
        </footer>
      </div>
    </div>
  );
}
