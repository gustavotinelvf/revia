import type {
  OptimizationRequest,
  OptimizationResponse,
} from "../../types/optimization";
import type { RouteViewModel, StudioSelection } from "../../types/workspace";
import {
  formatCurrencyAmount,
  formatDecimalTrimmed,
  lookupMatrixDistance,
  type ScenarioTotals,
} from "../../utils/hvrpViewModel";
import { VehicleBadge } from "./StudioIcons";

export interface ManifestViewProps {
  readonly scenario: OptimizationRequest;
  readonly scenarioTotals: ScenarioTotals;
  readonly response: OptimizationResponse | null;
  readonly routes: readonly RouteViewModel[];
  readonly selection: StudioSelection;
  readonly expandedVehicles: Readonly<Record<string, boolean>>;
  readonly onToggleVehicle: (vehicleId: string) => void;
  readonly onSelectLeg: (legId: string, nodeId: string | null) => void;
  readonly onSelectNode: (nodeId: string) => void;
}

export function ManifestView({
  scenario,
  scenarioTotals,
  response,
  routes,
  selection,
  expandedVehicles,
  onToggleVehicle,
  onSelectLeg,
  onSelectNode,
}: ManifestViewProps) {
  if (!response || routes.length === 0) {
    const depotId = scenario.depot.depot_id;
    return (
      <div className="rv-grp">
        <div className="rv-grp-head" style={{ cursor: "default" }}>
          <span className="rv-track-group">
            <span className="rv-state is-neutral">— Unassigned</span>
            <strong>{scenario.deliveries.length} deliveries</strong>
            <span className="mono" style={{ color: "var(--mineral-muted)" }}>
              {formatDecimalTrimmed(scenarioTotals.totalDemand)}{" "}
              {scenarioTotals.capacityUnit}
            </span>
          </span>
          <span className="mono" style={{ color: "var(--mineral-muted)" }}>
            fleet cap {formatDecimalTrimmed(scenarioTotals.totalCapacity)}{" "}
            {scenarioTotals.capacityUnit}
          </span>
        </div>

        <div className="rv-rows">
          <div className="rv-row is-header">
            <span>#</span>
            <span>Stop</span>
            <span>Demand</span>
            <span>Policy</span>
            <span>From depot</span>
            <span>Penalty</span>
            <span />
          </div>
          {scenario.deliveries.map((delivery) => {
            const distFromDepot = lookupMatrixDistance(
              scenario.travel_matrix,
              depotId,
              delivery.delivery_id,
            );
            const penalty = scenario.penalties?.[delivery.delivery_id];
            return (
              <button
                key={delivery.delivery_id}
                type="button"
                className={`rv-row ${selection.nodeId === delivery.delivery_id ? "is-selected" : ""}`}
                onClick={() => onSelectNode(delivery.delivery_id)}
              >
                <span
                  className="mono"
                  style={{ color: "var(--mineral-subtle)" }}
                >
                  —
                </span>
                <strong className="mono">{delivery.delivery_id}</strong>
                <span
                  className="mono"
                  style={{ color: "var(--mineral-muted)" }}
                >
                  {formatDecimalTrimmed(delivery.demand.value)}{" "}
                  {delivery.demand.unit}
                </span>
                <span style={{ color: "var(--mineral-muted)" }}>
                  {delivery.is_mandatory === false ? "Optional" : "Mandatory"}
                </span>
                <span className="mono">
                  {depotId}→{delivery.delivery_id}{" "}
                  {distFromDepot !== null
                    ? `${formatDecimalTrimmed(distFromDepot)} ${scenarioTotals.distanceUnit}`
                    : "—"}
                </span>
                <span className="mono">
                  {penalty
                    ? formatCurrencyAmount(penalty.amount, penalty.currency)
                    : "—"}
                </span>
                <span />
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  const deliveryMap = new Map(
    scenario.deliveries.map((delivery) => [delivery.delivery_id, delivery]),
  );

  return (
    <div>
      {routes.map((route) => {
        const isOpen = expandedVehicles[route.vehicleId] ?? true;
        const isVehicleSelected = selection.vehicleId === route.vehicleId;

        return (
          <div key={route.vehicleId} className="rv-grp">
            <button
              type="button"
              className={`rv-grp-head ${isVehicleSelected ? "is-selected" : ""}`}
              aria-expanded={isOpen}
              onClick={() => onToggleVehicle(route.vehicleId)}
            >
              <span className="rv-track-group">
                <span
                  style={{
                    fontSize: 10,
                    color: "var(--mineral-subtle)",
                    width: 10,
                  }}
                >
                  {isOpen ? "▾" : "▸"}
                </span>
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
                  {formatDecimalTrimmed(route.capacity)} {route.capacityUnit}
                </strong>
                <span
                  className="rv-util"
                  title={`${route.utilizationPct}% utilization`}
                >
                  <span
                    style={{
                      width: `${Math.min(100, route.utilizationPct)}%`,
                      backgroundColor: route.isOverCapacity
                        ? "var(--mineral-clay)"
                        : route.identity.color,
                    }}
                  />
                </span>
                <span
                  className="mono"
                  style={{ color: "var(--mineral-muted)", fontSize: 11.5 }}
                >
                  {route.utilizationPct}%
                </span>
                {route.isOverCapacity ? (
                  <span className="rv-state is-crit">✕ Over capacity</span>
                ) : null}
              </span>

              <span className="rv-track-group num">
                <span
                  className="mono"
                  style={{ color: "var(--mineral-muted)" }}
                >
                  {route.stops.length} stop
                  {route.stops.length === 1 ? "" : "s"} ·{" "}
                  {route.totalDistanceLabel} {route.distanceUnit}
                </span>
                <strong className="mono">
                  {formatCurrencyAmount(route.totalCost, route.currency)}
                </strong>
              </span>
            </button>

            {isOpen ? (
              <div className="rv-rows">
                <div className="rv-row is-header">
                  <span>#</span>
                  <span>Stop</span>
                  <span>Demand</span>
                  <span>On board after</span>
                  <span>Leg</span>
                  <span>Leg cost</span>
                  <span />
                </div>

                {route.legs.map((leg, idx) => {
                  const delivery = !leg.isReturn
                    ? deliveryMap.get(leg.to)
                    : undefined;
                  const isRowSelected =
                    selection.legId === leg.id ||
                    (!leg.isReturn && selection.nodeId === leg.to);

                  return (
                    <button
                      key={leg.id}
                      type="button"
                      className={`rv-row ${isRowSelected ? "is-selected" : ""} ${route.isOverCapacity && !leg.isReturn ? "is-crit" : ""}`}
                      onClick={() =>
                        onSelectLeg(leg.id, leg.isReturn ? null : leg.to)
                      }
                    >
                      <span
                        className="mono"
                        style={{ color: "var(--mineral-subtle)" }}
                      >
                        {leg.isReturn ? "↩" : `0${idx + 1}`}
                      </span>
                      <strong
                        className="mono"
                        style={
                          leg.isReturn
                            ? { fontWeight: 500, color: "var(--mineral-muted)" }
                            : undefined
                        }
                      >
                        {leg.to}
                      </strong>
                      <span style={{ color: "var(--mineral-muted)" }}>
                        {leg.isReturn
                          ? "Return to depot"
                          : delivery
                            ? `${formatDecimalTrimmed(delivery.demand.value)} ${delivery.demand.unit} · ${delivery.is_mandatory === false ? "optional" : "mandatory"}`
                            : "Delivery"}
                      </span>
                      <span className="mono">
                        {formatDecimalTrimmed(leg.loadAfter)}{" "}
                        {route.capacityUnit}
                      </span>
                      <span className="mono">
                        {leg.from}→{leg.to} {leg.distanceLabel}{" "}
                        {route.distanceUnit}
                      </span>
                      <span className="mono">
                        {formatCurrencyAmount(
                          leg.legVariableCost,
                          leg.currency,
                        )}
                      </span>
                      <span>
                        {leg.isAsymmetric && leg.reverseDistanceLabel ? (
                          <span className="rv-tag-asym">
                            asym · rev {leg.reverseDistanceLabel}
                          </span>
                        ) : null}
                      </span>
                    </button>
                  );
                })}
              </div>
            ) : (
              <div
                className="mono"
                style={{
                  fontSize: 12,
                  color: "var(--mineral-muted)",
                  padding: "4px 0 2px 20px",
                }}
              >
                {route.sequence.join(" → ")}
              </div>
            )}
          </div>
        );
      })}

      {response.unserved_deliveries.length > 0 ? (
        <div className="rv-grp">
          <div className="rv-grp-head" style={{ cursor: "default" }}>
            <span className="rv-track-group">
              <span className="rv-state is-attn">
                ▲ Unserved deliveries ({response.unserved_deliveries.length})
              </span>
            </span>
          </div>
          <div className="rv-rows">
            {response.unserved_deliveries.map((item) => (
              <button
                key={item.delivery_id}
                type="button"
                className={`rv-row ${selection.nodeId === item.delivery_id ? "is-selected" : ""}`}
                onClick={() => onSelectNode(item.delivery_id)}
              >
                <span className="mono">—</span>
                <strong className="mono">{item.delivery_id}</strong>
                <span>
                  {formatDecimalTrimmed(item.demand)} {response.capacity_unit}
                </span>
                <span className="mono">—</span>
                <span className="mono">—</span>
                <span className="mono">
                  {item.penalty
                    ? formatCurrencyAmount(
                        item.penalty.amount,
                        item.penalty.currency,
                      )
                    : "—"}
                </span>
                <span style={{ color: "var(--mineral-ochre-ink)" }}>
                  Unserved
                </span>
              </button>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
