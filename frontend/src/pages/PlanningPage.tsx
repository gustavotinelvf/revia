import { Button } from "../components/ui/Button";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { RefreshIcon } from "../components/ui/Icons";
import { Panel } from "../components/ui/Panel";
import { StatusIndicator } from "../components/ui/StatusIndicator";
import { API_ENDPOINTS } from "../services/reviaApi";
import type { BackendHealthState } from "../types/api";
import type { WorkspaceStage } from "../types/navigation";
import {
  CAPACITY_DIMENSIONS,
  FIRST_SOLUTION_STRATEGIES,
  LOCAL_SEARCH_STRATEGIES,
  type DeliveryRequest,
  type VehicleRequest,
} from "../types/optimization";

export interface PlanningPageProps {
  readonly health: BackendHealthState;
  readonly onRefreshHealth: () => void;
  readonly onSelectStage: (stage: WorkspaceStage) => void;
}

interface SolverParamRow {
  readonly parameter: string;
  readonly value: string;
}

const DEFAULT_SOLVER_PARAMS: readonly SolverParamRow[] = [
  { parameter: "Time limit", value: "30 s" },
  { parameter: "First solution", value: "AUTOMATIC" },
  { parameter: "Local search", value: "AUTOMATIC" },
  { parameter: "Solution limit", value: "None" },
];

const VEHICLE_COLUMNS: readonly DataTableColumn<VehicleRequest>[] = [
  {
    id: "vehicle",
    header: "Vehicle",
    align: "left",
    monospace: true,
    render: (row) => row.vehicle_id,
  },
  {
    id: "capacity",
    header: "Capacity",
    align: "right",
    monospace: true,
    render: (row) => `${row.capacity.value} ${row.capacity.unit}`,
  },
  {
    id: "fixed_cost",
    header: "Fixed cost",
    align: "right",
    monospace: true,
    render: (row) =>
      `${row.cost_profile.fixed_cost.currency} ${row.cost_profile.fixed_cost.amount}`,
  },
  {
    id: "variable_cost",
    header: "Variable / unit",
    align: "right",
    monospace: true,
    render: (row) =>
      `${row.cost_profile.variable_cost_per_distance.currency} ${row.cost_profile.variable_cost_per_distance.amount}`,
  },
];

const DELIVERY_COLUMNS: readonly DataTableColumn<DeliveryRequest>[] = [
  {
    id: "delivery",
    header: "Delivery",
    align: "left",
    monospace: true,
    render: (row) => row.delivery_id,
  },
  {
    id: "demand",
    header: "Demand",
    align: "right",
    monospace: true,
    render: (row) => `${row.demand.value} ${row.demand.unit}`,
  },
  {
    id: "service",
    header: "Service",
    align: "right",
    render: (row) => (row.is_mandatory === false ? "Optional" : "Mandatory"),
  },
];

const SOLVER_PARAM_COLUMNS: readonly DataTableColumn<SolverParamRow>[] = [
  {
    id: "parameter",
    header: "Parameter",
    align: "left",
    render: (row) => row.parameter,
  },
  {
    id: "value",
    header: "Default",
    align: "right",
    monospace: true,
    render: (row) => row.value,
  },
];

interface MatrixPlaceholderRow {
  readonly id: string;
}

const MATRIX_PLACEHOLDER_COLUMNS: readonly DataTableColumn<MatrixPlaceholderRow>[] =
  [
    {
      id: "origin",
      header: "Origin",
      align: "left",
      render: (row) => row.id,
    },
    {
      id: "destination",
      header: "Destination (row to column)",
      align: "right",
      render: (row) => row.id,
    },
  ];

function formatCheckedAt(isoTimestamp: string | null): string {
  if (!isoTimestamp) {
    return "Not yet checked";
  }
  return new Date(isoTimestamp).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function PlanningPage({
  health,
  onRefreshHealth,
  onSelectStage,
}: PlanningPageProps) {
  const isChecking = health.status === "checking";

  return (
    <>
      <section className="stage-strip" aria-label="Planning stage overview">
        <div>
          <h1 className="stage-strip__heading">Plan</h1>
          <p className="stage-strip__lead">
            Configure the single depot, heterogeneous fleet cost profiles,
            delivery demands, directed distance matrix, and solver parameters
            before executing an HVRP run.
          </p>
        </div>
        <div className="stage-strip__meta">
          <StatusIndicator tone="neutral" label="No active scenario" />
        </div>
      </section>

      <div className="desk-grid--balanced">
        <div className="desk-column">
          <Panel
            title="Fleet"
            caption="Finite heterogeneous vehicles with individual capacity, fixed cost, and variable rate"
          >
            <DataTable
              columns={VEHICLE_COLUMNS}
              rows={[]}
              getRowKey={(row) => row.vehicle_id}
              emptyMessage="No vehicles configured. Interactive fleet authoring will be enabled in the next milestone."
              caption="Fleet vehicles"
            />
          </Panel>

          <Panel
            title="Deliveries"
            caption="Mandatory deliveries must be served; optional deliveries require an explicit omission penalty"
          >
            <DataTable
              columns={DELIVERY_COLUMNS}
              rows={[]}
              getRowKey={(row) => row.delivery_id}
              emptyMessage="No deliveries configured. Demand values use exact decimal strings in a single capacity dimension."
              caption="Scenario deliveries"
            />
          </Panel>

          <Panel
            title="Depot"
            caption="Single origin and return location for every closed HVRP route"
          >
            <p className="panel__note">
              No depot configured. Supported capacity dimensions per scenario:
            </p>
            <div className="spec-tokens">
              {CAPACITY_DIMENSIONS.map((dimension) => (
                <span key={dimension} className="spec-token">
                  {dimension}
                </span>
              ))}
            </div>
          </Panel>
        </div>

        <div className="desk-column">
          <Panel
            title="Distance matrix (row to column)"
            caption="Directed matrix preserving asymmetric leg distances between depot and deliveries"
          >
            <DataTable
              columns={MATRIX_PLACEHOLDER_COLUMNS}
              rows={[]}
              getRowKey={(row) => row.id}
              emptyMessage="No travel matrix loaded. Expects an N×N directed distance matrix covering the depot and all delivery IDs."
              caption="Directed travel distance matrix"
            />
          </Panel>

          <Panel
            title="Solver"
            caption="Backend defaults from SolverConfig (solver-neutral contract)"
          >
            <DataTable
              columns={SOLVER_PARAM_COLUMNS}
              rows={DEFAULT_SOLVER_PARAMS}
              getRowKey={(row) => row.parameter}
              emptyMessage="No parameters available."
              caption="Default solver parameters"
            />

            <div className="spec-group">
              <p className="panel__caption">
                Supported first-solution heuristics
              </p>
              <div className="spec-tokens">
                {FIRST_SOLUTION_STRATEGIES.map((strategy) => (
                  <span key={strategy} className="spec-token">
                    {strategy}
                  </span>
                ))}
              </div>
            </div>

            <div className="spec-group">
              <p className="panel__caption">
                Supported local-search metaheuristics
              </p>
              <div className="spec-tokens">
                {LOCAL_SEARCH_STRATEGIES.map((strategy) => (
                  <span key={strategy} className="spec-token">
                    {strategy}
                  </span>
                ))}
              </div>
            </div>
          </Panel>

          <Panel
            title="Readiness"
            caption={`Live backend connectivity via ${API_ENDPOINTS.health} and target ${API_ENDPOINTS.optimizations}`}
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
                    ? "Connected"
                    : health.status === "checking"
                      ? "Checking"
                      : "Unreachable"
                }
              />
            }
          >
            <p className="panel__note">
              {health.status === "healthy" && health.latencyMs !== null
                ? `Backend responded to GET ${API_ENDPOINTS.health} in ${health.latencyMs} ms (verified ${formatCheckedAt(health.checkedAt)}). Scenario submission will activate once the planning form is connected.`
                : health.status === "checking"
                  ? `Probing GET ${API_ENDPOINTS.health} through the local Vite proxy...`
                  : `Last check at ${formatCheckedAt(health.checkedAt)} did not reach the local FastAPI backend.`}
            </p>

            {health.status === "unreachable" && health.errorMessage ? (
              <div className="notice-strip" role="alert">
                <span className="notice-strip__title">Backend offline</span>
                {health.errorMessage}
              </div>
            ) : null}

            <div className="btn-row">
              <Button
                id="plan-run-optimization"
                variant="primary"
                disabled
                title="Scenario submission form will be enabled in the next milestone"
              >
                Run optimization
              </Button>
              <Button
                id="plan-recheck-health"
                variant="secondary"
                onClick={onRefreshHealth}
                disabled={isChecking}
              >
                <RefreshIcon className={isChecking ? "icon-spin" : undefined} />
                <span>Check API</span>
              </Button>
              <Button
                id="plan-preview-optimize"
                variant="secondary"
                onClick={() => onSelectStage("optimize")}
              >
                Inspect Optimize view
              </Button>
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}
