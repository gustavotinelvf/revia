import { Button } from "../components/ui/Button";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { Panel } from "../components/ui/Panel";
import { StatusIndicator } from "../components/ui/StatusIndicator";
import { LoadLineDiagram } from "../components/visualization/LoadLineDiagram";
import type { WorkspaceStage } from "../types/navigation";
import {
  OPTIMIZATION_STATUSES,
  type RouteResponse,
} from "../types/optimization";

export interface OptimizationPageProps {
  readonly onSelectStage: (stage: WorkspaceStage) => void;
}

interface RunCheckRow {
  readonly check: string;
  readonly result: string;
}

const EMPTY_RUN_CHECKS: readonly RunCheckRow[] = [
  { check: "Solver status", result: "—" },
  { check: "Independent validation", result: "—" },
];

const RUN_CHECK_COLUMNS: readonly DataTableColumn<RunCheckRow>[] = [
  {
    id: "check",
    header: "Check",
    align: "left",
    render: (row) => row.check,
  },
  {
    id: "result",
    header: "Result",
    align: "right",
    monospace: true,
    muted: true,
    render: (row) => row.result,
  },
];

const ASSIGNMENT_COLUMNS: readonly DataTableColumn<RouteResponse>[] = [
  {
    id: "vehicle",
    header: "Vehicle",
    align: "left",
    monospace: true,
    render: (row) => row.vehicle_id,
  },
  {
    id: "sequence",
    header: "Sequence",
    align: "right",
    monospace: true,
    render: (row) => row.sequence.join(" "),
  },
  {
    id: "distance",
    header: "Distance",
    align: "right",
    monospace: true,
    render: (row) => row.total_distance,
  },
];

export function OptimizationPage({ onSelectStage }: OptimizationPageProps) {
  return (
    <>
      <section className="stage-strip" aria-label="Optimization stage overview">
        <div>
          <h1 className="stage-strip__heading">Optimize</h1>
          <p className="stage-strip__lead">
            Inspect solved routes as proportional load lines alongside separate
            solver status, independent Gate 3 validation, vehicle sequences, and
            unserved deliveries.
          </p>
        </div>
        <div className="stage-strip__meta">
          <StatusIndicator tone="neutral" label="Awaiting run" />
        </div>
      </section>

      <div className="desk-grid--inspector">
        <div className="desk-column">
          <Panel
            title="Routes (distance to scale, not geographic)"
            caption="Signature load-line instrument: leg length encodes distance, stroke thickness encodes cargo still on board"
            stretch
          >
            <LoadLineDiagram routes={[]} />

            <div className="btn-row">
              <Button
                id="optimize-back-plan"
                variant="secondary"
                onClick={() => onSelectStage("plan")}
              >
                Return to Plan
              </Button>
              <Button
                id="optimize-open-analyze"
                variant="secondary"
                onClick={() => onSelectStage("analyze")}
              >
                Inspect Analyze view
              </Button>
            </div>
          </Panel>
        </div>

        <div className="desk-column">
          <Panel
            title="Run"
            caption="Solver status and independent Gate 3 validation are always shown separately"
          >
            <DataTable
              columns={RUN_CHECK_COLUMNS}
              rows={EMPTY_RUN_CHECKS}
              getRowKey={(row) => row.check}
              emptyMessage="No execution recorded."
              caption="Optimization run checks"
            />
            <p className="panel__note">
              FEASIBLE does not prove global optimality. Possible backend status
              values:
            </p>
            <div className="spec-tokens">
              {OPTIMIZATION_STATUSES.map((status) => (
                <span key={status} className="spec-token">
                  {status}
                </span>
              ))}
            </div>
          </Panel>

          <Panel
            title="Assignment"
            caption="Closed vehicle sequences starting and ending at the depot"
          >
            <DataTable
              columns={ASSIGNMENT_COLUMNS}
              rows={[]}
              getRowKey={(row) => row.vehicle_id}
              emptyMessage="No routes assigned. Execute an optimization run to inspect vehicle sequences and leg distances."
              caption="Vehicle route assignments"
            />
          </Panel>

          <Panel
            title="Unserved"
            caption="Economically omitted optional deliveries"
          >
            <p className="panel__note">
              No execution data yet. When an optional delivery is omitted, its
              delivery ID, demand, and exact penalty are highlighted in amber.
            </p>
          </Panel>
        </div>
      </div>
    </>
  );
}
