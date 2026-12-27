import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { Panel } from "../components/ui/Panel";
import { StatusIndicator } from "../components/ui/StatusIndicator";
import { API_ENDPOINTS } from "../services/reviaApi";
import type { BackendHealthState } from "../types/api";

export interface AnalysisPageProps {
  readonly health: BackendHealthState;
}

interface CostRow {
  readonly component: string;
  readonly value: string;
  readonly isTotal?: boolean;
}

const EMPTY_COST_ROWS: readonly CostRow[] = [
  { component: "Fixed", value: "—" },
  { component: "Variable", value: "—" },
  { component: "Penalty", value: "—" },
  { component: "Total", value: "—", isTotal: true },
];

const COST_COLUMNS: readonly DataTableColumn<CostRow>[] = [
  {
    id: "component",
    header: "Cost component",
    align: "left",
    render: (row) => row.component,
  },
  {
    id: "total",
    header: "Exact total",
    align: "right",
    monospace: true,
    muted: true,
    render: (row) => row.value,
  },
];

interface UtilizationRow {
  readonly vehicleId: string;
  readonly load: string;
  readonly capacityUsed: string;
  readonly distance: string;
  readonly costPerUnit: string;
}

const UTILIZATION_COLUMNS: readonly DataTableColumn<UtilizationRow>[] = [
  {
    id: "vehicle",
    header: "Vehicle",
    align: "left",
    monospace: true,
    render: (row) => row.vehicleId,
  },
  {
    id: "load",
    header: "Load",
    align: "right",
    monospace: true,
    render: (row) => row.load,
  },
  {
    id: "capacity_used",
    header: "Capacity used",
    align: "right",
    monospace: true,
    render: (row) => row.capacityUsed,
  },
  {
    id: "distance",
    header: "Distance",
    align: "right",
    monospace: true,
    render: (row) => row.distance,
  },
  {
    id: "cost_per_unit",
    header: "Cost / unit",
    align: "right",
    monospace: true,
    render: (row) => row.costPerUnit,
  },
];

interface EndpointRow {
  readonly method: string;
  readonly path: string;
  readonly contract: string;
}

const API_SURFACE_ROWS: readonly EndpointRow[] = [
  {
    method: "GET",
    path: API_ENDPOINTS.health,
    contract: '200 {"status": "healthy"}',
  },
  {
    method: "POST",
    path: API_ENDPOINTS.optimizations,
    contract: "200 OptimizationResponse · 422 validation · 500 solver error",
  },
];

const API_SURFACE_COLUMNS: readonly DataTableColumn<EndpointRow>[] = [
  {
    id: "method",
    header: "Method",
    align: "left",
    monospace: true,
    render: (row) => row.method,
  },
  {
    id: "path",
    header: "Endpoint",
    align: "left",
    monospace: true,
    render: (row) => row.path,
  },
  {
    id: "contract",
    header: "Response semantics",
    align: "right",
    muted: true,
    render: (row) => row.contract,
  },
];

export function AnalysisPage({ health }: AnalysisPageProps) {
  return (
    <>
      <section className="stage-strip" aria-label="Analysis stage overview">
        <div>
          <h1 className="stage-strip__heading">Analyze</h1>
          <p className="stage-strip__lead">
            Trace total operational cost to fixed, variable, and penalty
            components per vehicle, review capacity utilization, and inspect the
            independent Gate 3 validation report.
          </p>
        </div>
        <div className="stage-strip__meta">
          <StatusIndicator tone="neutral" label="No solution to analyze" />
        </div>
      </section>

      <div className="desk-grid--inspector">
        <div className="desk-column">
          <Panel
            title="Cost breakdown"
            caption="Recalculated independently by OperationalCostCalculator using exact Decimal strings"
          >
            <DataTable
              columns={COST_COLUMNS}
              rows={EMPTY_COST_ROWS}
              getRowKey={(row) => row.component}
              isTotalRow={(row) => Boolean(row.isTotal)}
              emptyMessage="No cost breakdown available."
              caption="Operational cost breakdown"
            />
          </Panel>

          <Panel
            title="Utilization"
            caption="Per-vehicle load, capacity ratio, distance traveled, and unit cost"
          >
            <DataTable
              columns={UTILIZATION_COLUMNS}
              rows={[]}
              getRowKey={(row) => row.vehicleId}
              emptyMessage="No vehicle utilization recorded. Metrics appear only after a validated optimization response."
              caption="Vehicle capacity utilization"
            />
          </Panel>

          <Panel
            title="Operational interpretation"
            caption="Every figure traces directly to a vehicle, a leg, or a constraint"
          >
            <p className="panel__note">
              No optimization result is loaded. ReVia reports fixed-to-variable
              cost shares and spare capacity strictly from solved outputs, and
              never fabricates savings claims without a real comparison
              baseline.
            </p>
          </Panel>
        </div>

        <div className="desk-column">
          <Panel
            title="Validation report"
            caption="Independent Gate 3 SolutionValidator"
            headerRight={
              <StatusIndicator tone="neutral" label="Awaiting run" />
            }
          >
            <p className="panel__note">
              When a feasible or optimal solution is returned, Gate 3 verifies
              capacities, mandatory service, closed routes, directed distances,
              and exact cost composition.
            </p>
            <p className="panel__note">
              Any failure lists each violation code, message, and context here
              in amber, and marks the plan unusable.
            </p>
          </Panel>

          <Panel
            title="Unserved optional deliveries"
            caption="Explicit penalty accounting"
          >
            <p className="panel__note">
              None recorded. When optional deliveries remain unserved, each
              entry lists delivery ID, demand, and exact monetary penalty in
              amber.
            </p>
          </Panel>

          <Panel
            title="HTTP API contract"
            caption="Active REST endpoints wired in src/services/reviaApi.ts"
            headerRight={
              <StatusIndicator
                tone={
                  health.status === "healthy"
                    ? "cyan"
                    : health.status === "checking"
                      ? "neutral"
                      : "amber"
                }
                label={
                  health.status === "healthy"
                    ? "Healthy"
                    : health.status === "checking"
                      ? "Checking"
                      : "Unreachable"
                }
              />
            }
          >
            <DataTable
              columns={API_SURFACE_COLUMNS}
              rows={API_SURFACE_ROWS}
              getRowKey={(row) => `${row.method}-${row.path}`}
              emptyMessage="No endpoints registered."
              caption="Implemented backend REST endpoints"
            />
          </Panel>
        </div>
      </div>
    </>
  );
}
