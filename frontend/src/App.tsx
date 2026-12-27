import { useState } from "react";

import { AppShell } from "./components/layout/AppShell";
import { useBackendHealth } from "./hooks/useBackendHealth";
import { AnalysisPage } from "./pages/AnalysisPage";
import { OptimizationPage } from "./pages/OptimizationPage";
import { PlanningPage } from "./pages/PlanningPage";
import type { StageDefinition, WorkspaceStage } from "./types/navigation";

const WORKSPACE_STAGES: readonly StageDefinition[] = [
  {
    id: "plan",
    label: "Plan",
    description: "Configure depot, fleet, deliveries, matrix, and solver",
  },
  {
    id: "optimize",
    label: "Optimize",
    description: "Inspect proportional load lines, solver status, and routes",
  },
  {
    id: "analyze",
    label: "Analyze",
    description: "Interpret cost breakdown, utilization, and Gate 3 validation",
  },
];

export function App() {
  const [activeStage, setActiveStage] = useState<WorkspaceStage>("plan");
  const { health, refresh } = useBackendHealth();

  return (
    <AppShell
      stages={WORKSPACE_STAGES}
      activeStage={activeStage}
      onSelectStage={setActiveStage}
      health={health}
      onRefreshHealth={refresh}
    >
      {activeStage === "plan" ? (
        <PlanningPage
          health={health}
          onRefreshHealth={refresh}
          onSelectStage={setActiveStage}
        />
      ) : null}

      {activeStage === "optimize" ? (
        <OptimizationPage onSelectStage={setActiveStage} />
      ) : null}

      {activeStage === "analyze" ? <AnalysisPage health={health} /> : null}
    </AppShell>
  );
}

export default App;
