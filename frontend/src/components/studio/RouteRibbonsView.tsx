import type {
  OptimizationRequest,
  OptimizationResponse,
} from "../../types/optimization";
import type {
  OptimizationExecutionError,
  OptimizationRunPhase,
  RouteViewModel,
  StudioSelection,
  VehicleVisualIdentity,
} from "../../types/workspace";
import {
  formatCurrencyAmount,
  formatDecimalTrimmed,
} from "../../utils/hvrpViewModel";
import { VehicleBadge } from "./StudioIcons";

export interface RouteRibbonsViewProps {
  readonly scenario: OptimizationRequest;
  readonly response: OptimizationResponse | null;
  readonly routes: readonly RouteViewModel[];
  readonly vehicleIdentityMap: Readonly<Record<string, VehicleVisualIdentity>>;
  readonly selection: StudioSelection;
  readonly runPhase: OptimizationRunPhase;
  readonly executionError: OptimizationExecutionError | null;
  readonly onSelectLeg: (legId: string) => void;
  readonly onSelectNode: (nodeId: string) => void;
}

export function RouteRibbonsView({
  scenario,
  response,
  routes,
  vehicleIdentityMap,
  selection,
  runPhase,
  executionError,
  onSelectLeg,
  onSelectNode,
}: RouteRibbonsViewProps) {
  if (executionError) {
    return (
      <div className="rv-callout is-crit">
        <strong style={{ color: "var(--mineral-clay-ink)" }}>
          ✕ Optimization request failed ({executionError.code}).
        </strong>{" "}
        {executionError.message}
      </div>
    );
  }

  if (runPhase === "running") {
    return (
      <div>
        <div className="rv-callout is-info" style={{ marginBottom: 8 }}>
          Executing <span className="mono">POST /api/v1/optimizations</span> —
          solving HVRP routes, recalculating exact Decimal costs, and running
          Gate 3 independent validation…
        </div>
        {scenario.vehicles.map((vehicle) => {
          const identity = vehicleIdentityMap[vehicle.vehicle_id];
          return (
            <div key={vehicle.vehicle_id} className="rv-ghost-lane rv-breathe">
              {identity ? <VehicleBadge identity={identity} /> : null}
              <span
                className="mono"
                style={{ fontSize: 11, color: "var(--mineral-muted)" }}
              >
                {formatDecimalTrimmed(vehicle.capacity.value)}{" "}
                {vehicle.capacity.unit}
              </span>
              <span className="rv-depot-node">
                <span>{scenario.depot.depot_id}</span>
              </span>
              <span className="rv-ghost-rail" />
              <span className="rv-depot-node">
                <span>{scenario.depot.depot_id}</span>
              </span>
            </div>
          );
        })}
      </div>
    );
  }

  if (!response) {
    return (
      <div>
        <div className="rv-note" style={{ marginBottom: 8 }}>
          Each active vehicle renders as a proportional journey track:{" "}
          <strong>segment width = leg distance</strong>,{" "}
          <strong>bar thickness = cargo remaining on board</strong>. Press{" "}
          <strong>Optimize</strong> to run the backend solver.
        </div>
        {scenario.vehicles.map((vehicle) => {
          const identity = vehicleIdentityMap[vehicle.vehicle_id];
          return (
            <div key={vehicle.vehicle_id} className="rv-ghost-lane">
              {identity ? <VehicleBadge identity={identity} /> : null}
              <span
                className="mono"
                style={{ fontSize: 11, color: "var(--mineral-muted)" }}
              >
                {formatDecimalTrimmed(vehicle.capacity.value)}{" "}
                {vehicle.capacity.unit}
              </span>
              <span className="rv-depot-node">
                <span>{scenario.depot.depot_id}</span>
              </span>
              <span className="rv-ghost-rail" />
              <span className="rv-depot-node">
                <span>{scenario.depot.depot_id}</span>
              </span>
            </div>
          );
        })}
      </div>
    );
  }

  if (routes.length === 0) {
    return (
      <div className="rv-callout is-empty">
        <strong>No active routes returned ({response.status}).</strong>{" "}
        {response.unserved_deliveries.length > 0
          ? `${response.unserved_deliveries.length} deliveries remained unserved.`
          : "Check fleet capacity, mandatory constraints, or solver time limit."}
      </div>
    );
  }

  const demandByDelivery = new Map<string, string>();
  scenario.deliveries.forEach((delivery) => {
    demandByDelivery.set(
      delivery.delivery_id,
      `${formatDecimalTrimmed(delivery.demand.value)} ${delivery.demand.unit}`,
    );
  });

  const violations = response.validation_report?.violations ?? [];

  return (
    <div>
      {response.validation_report && !response.validation_report.is_valid ? (
        <div className="rv-callout is-crit" style={{ marginBottom: 10 }}>
          <strong style={{ color: "var(--mineral-clay-ink)" }}>
            ✕ Gate 3 flagged {violations.length} violation
            {violations.length === 1 ? "" : "s"}.
          </strong>{" "}
          {violations.map((v) => `${v.code}: ${v.message}`).join(" ")}
        </div>
      ) : null}

      {routes.map((route) => {
        const isDimmed =
          selection.vehicleId !== null &&
          selection.vehicleId !== route.vehicleId;

        return (
          <div
            key={route.vehicleId}
            className={`rv-track ${isDimmed ? "is-dim" : ""}`}
          >
            <div className="rv-track-head">
              <div className="rv-track-group">
                <VehicleBadge identity={route.identity} />
                <strong
                  className="num"
                  style={
                    route.isOverCapacity
                      ? { color: "var(--mineral-clay-ink)" }
                      : undefined
                  }
                >
                  {formatDecimalTrimmed(route.totalLoad)} /{" "}
                  {formatDecimalTrimmed(route.capacity)} {route.capacityUnit} (
                  {route.utilizationPct}%)
                </strong>
                {route.isOverCapacity ? (
                  <span className="rv-state is-crit">✕ Over capacity</span>
                ) : null}
                <span
                  className="mono"
                  style={{ color: "var(--mineral-muted)" }}
                >
                  {route.totalDistanceLabel} {route.distanceUnit}
                </span>
              </div>

              <div className="rv-track-group">
                <span style={{ color: "var(--mineral-muted)", fontSize: 11.5 }}>
                  {formatCurrencyAmount(route.fixedCost, route.currency)} fixed
                  + {formatCurrencyAmount(route.variableCost, route.currency)}{" "}
                  variable
                </span>
                <strong className="mono">
                  {formatCurrencyAmount(route.totalCost, route.currency)}
                </strong>
              </div>
            </div>

            <div className="rv-lane">
              <span className="rv-depot-node">
                <span>{route.originDepotId}</span>
              </span>

              {route.legs.map((leg, index) => {
                const thickness = leg.isReturn
                  ? 2
                  : route.capacity > 0
                    ? Math.min(
                        20,
                        Math.max(
                          5,
                          Math.round(
                            4 + (14 * leg.loadOnBoard) / route.capacity,
                          ),
                        ),
                      )
                    : 8;
                const stopId = route.stops[index];

                return (
                  <div
                    key={leg.id}
                    style={{
                      display: "contents",
                    }}
                  >
                    <button
                      type="button"
                      className={`rv-leg-btn ${selection.legId === leg.id ? "is-selected" : ""}`}
                      style={{
                        flex: `${Math.max(1, leg.distanceKm)} 1 0`,
                        color: route.identity.color,
                      }}
                      onClick={() => onSelectLeg(leg.id)}
                      title={`${leg.from} → ${leg.to} · ${leg.distanceLabel} ${route.distanceUnit} · ${formatDecimalTrimmed(leg.loadOnBoard)} ${route.capacityUnit} on board`}
                    >
                      <span
                        className={`rv-leg-bar ${leg.isReturn ? "is-return" : ""}`}
                        style={{
                          height: thickness,
                          backgroundColor: route.identity.color,
                        }}
                      />
                      <span className="rv-leg-km">
                        {leg.distanceLabel} {route.distanceUnit}
                        {leg.isAsymmetric ? (
                          <span className="rv-leg-asym"> asym</span>
                        ) : null}
                      </span>
                    </button>

                    {stopId ? (
                      <button
                        type="button"
                        className={`rv-stop-btn ${selection.nodeId === stopId ? "is-selected" : ""}`}
                        style={{ borderColor: route.identity.color }}
                        onClick={() => onSelectNode(stopId)}
                      >
                        <span>
                          {index + 1} {stopId}
                        </span>
                        <small>−{demandByDelivery.get(stopId) ?? ""}</small>
                      </button>
                    ) : null}
                  </div>
                );
              })}

              {route.destinationDepotId ? (
                <span className="rv-depot-node">
                  <span>{route.destinationDepotId}</span>
                </span>
              ) : null}
            </div>
          </div>
        );
      })}

      {response.unserved_deliveries.length > 0 ? (
        <div className="rv-track">
          <div className="rv-track-head">
            <div className="rv-track-group">
              <span className="rv-state is-attn">
                ▲ {response.unserved_deliveries.length} Unserved
              </span>
              {response.unserved_deliveries.map((item) => (
                <button
                  key={item.delivery_id}
                  type="button"
                  className="rv-ghost-btn"
                  onClick={() => onSelectNode(item.delivery_id)}
                >
                  <strong className="mono">{item.delivery_id}</strong> (
                  {formatDecimalTrimmed(item.demand)} {response.capacity_unit})
                  {item.penalty
                    ? ` · ${formatCurrencyAmount(item.penalty.amount, item.penalty.currency)}`
                    : ""}
                </button>
              ))}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
