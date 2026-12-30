import type { BackendHealthState } from "../../types/api";
import type {
  OptimizationRequest,
  OptimizationResponse,
} from "../../types/optimization";
import type {
  MobileDriverTab,
  NormalizedNodePosition,
  OptimizationExecutionError,
  OptimizationRunPhase,
  ResultSource,
  RouteViewModel,
  VehicleVisualIdentity,
} from "../../types/workspace";
import {
  formatCurrencyAmount,
  formatDecimalTrimmed,
  type ScenarioTotals,
} from "../../utils/hvrpViewModel";
import { DirectedRouteGraph } from "./DirectedRouteGraph";
import {
  BrandMarkIcon,
  ManifestIcon,
  MapIcon,
  ShieldIcon,
  VehicleShapeMark,
} from "./StudioIcons";

export interface MobileDriverViewProps {
  readonly scenarioId: string;
  readonly scenario: OptimizationRequest;
  readonly scenarioTotals: ScenarioTotals;
  readonly response: OptimizationResponse | null;
  readonly routes: readonly RouteViewModel[];
  readonly vehicleIdentityMap: Readonly<Record<string, VehicleVisualIdentity>>;
  readonly nodePositions: Readonly<Record<string, NormalizedNodePosition>>;
  readonly resultSource: ResultSource;
  readonly runPhase: OptimizationRunPhase;
  readonly executionError: OptimizationExecutionError | null;
  readonly health: BackendHealthState;
  readonly activeTab: MobileDriverTab;
  readonly activeVehicleId: string;
  readonly onSelectTab: (tab: MobileDriverTab) => void;
  readonly onSelectVehicle: (vehicleId: string) => void;
  readonly onOptimize: () => void;
  readonly onLoadReferencePreview: () => void;
  readonly onRefreshHealth: () => void;
}

/**
 * ReVia Driver — purpose-built mobile interface (< 768px).
 * Displays only real route, stop, load, distance, cost, and Gate 3 data returned
 * by the existing HVRP API contract (zero invented GPS, ETA, or POD features).
 */
export function MobileDriverView({
  scenarioId,
  scenario,
  scenarioTotals,
  response,
  routes,
  vehicleIdentityMap,
  nodePositions,
  resultSource,
  runPhase,
  executionError,
  health,
  activeTab,
  activeVehicleId,
  onSelectTab,
  onSelectVehicle,
  onOptimize,
  onLoadReferencePreview,
  onRefreshHealth,
}: MobileDriverViewProps) {
  const isOffline = health.status === "unreachable";
  const isRunning = runPhase === "running";
  const activeRoute =
    routes.find((route) => route.vehicleId === activeVehicleId) ??
    routes[0] ??
    null;
  const deliveryMap = new Map(
    scenario.deliveries.map((delivery) => [delivery.delivery_id, delivery]),
  );

  return (
    <div className="rv-driver" aria-label="ReVia Driver mobile workspace">
      <header className="rv-driver-top">
        <div className="rv-driver-brand">
          <BrandMarkIcon size={18} />
          <div>
            <div className="rv-driver-title">ReVia Driver</div>
            <div className="rv-driver-sub">
              {scenarioId} ·{" "}
              {isOffline
                ? "API offline"
                : resultSource === "live_api"
                  ? "Live API"
                  : resultSource === "reference_preview"
                    ? "Reference preview"
                    : "Ready"}
            </div>
          </div>
        </div>

        <button
          type="button"
          className="rv-driver-opt"
          disabled={isOffline || isRunning}
          onClick={onOptimize}
        >
          {isRunning ? "Running…" : "▶ Optimize"}
        </button>
      </header>

      {/* Vehicle switcher (large >=44px touch targets) */}
      <div
        className="rv-driver-veh-bar"
        role="group"
        aria-label="Select assigned vehicle"
      >
        {scenario.vehicles.map((vehicle) => {
          const route = routes.find(
            (item) => item.vehicleId === vehicle.vehicle_id,
          );
          const identity = vehicleIdentityMap[vehicle.vehicle_id];
          const isSelected =
            (activeRoute?.vehicleId ?? activeVehicleId) === vehicle.vehicle_id;

          return (
            <button
              key={vehicle.vehicle_id}
              type="button"
              className="rv-driver-veh-btn"
              aria-pressed={isSelected}
              onClick={() => onSelectVehicle(vehicle.vehicle_id)}
            >
              {identity ? (
                <VehicleShapeMark
                  shape={identity.shape}
                  color={identity.color}
                  size={10}
                />
              ) : null}
              <span>{vehicle.vehicle_id}</span>
              <span
                className="mono"
                style={{ fontSize: 11, color: "var(--mineral-muted)" }}
              >
                {route
                  ? `${route.stops.length} stops`
                  : `${formatDecimalTrimmed(vehicle.capacity.value)} ${vehicle.capacity.unit}`}
              </span>
            </button>
          );
        })}
      </div>

      {/* Main Scrollable Mobile Content */}
      <main className="rv-driver-body">
        {executionError ? (
          <div className="rv-callout is-crit" style={{ marginBottom: 12 }}>
            <strong>✕ {executionError.code}</strong>: {executionError.message}
          </div>
        ) : null}

        {isOffline ? (
          <div className="rv-callout is-crit" style={{ marginBottom: 12 }}>
            <strong>✕ Backend unreachable.</strong> Start the FastAPI server or
            inspect the reference benchmark below.
            <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <button
                type="button"
                className="rv-ghost-btn"
                onClick={onRefreshHealth}
              >
                Retry API
              </button>
              <button
                type="button"
                className="rv-ghost-btn"
                onClick={onLoadReferencePreview}
              >
                Reference preview
              </button>
            </div>
          </div>
        ) : null}

        {activeTab === "route" ? (
          activeRoute ? (
            <>
              <div className="rv-driver-summary-strip">
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 8,
                  }}
                >
                  <strong style={{ fontSize: 14 }}>
                    {activeRoute.vehicleId} · {activeRoute.originDepotId} →{" "}
                    {activeRoute.destinationDepotId ?? "Open"}
                  </strong>
                  {response?.validation_report?.is_valid ? (
                    <span className="rv-state is-ok">✓ Gate 3</span>
                  ) : response?.validation_report &&
                    !response.validation_report.is_valid ? (
                    <span className="rv-state is-crit">✕ Invalid</span>
                  ) : null}
                </div>

                <div className="rv-driver-metrics">
                  <div>
                    <div className="rv-driver-metric-label">Load</div>
                    <div className="rv-driver-metric-val">
                      {formatDecimalTrimmed(activeRoute.totalLoad)}/
                      {formatDecimalTrimmed(activeRoute.capacity)}{" "}
                      {activeRoute.capacityUnit}
                    </div>
                  </div>
                  <div>
                    <div className="rv-driver-metric-label">Distance</div>
                    <div className="rv-driver-metric-val">
                      {activeRoute.totalDistanceLabel}{" "}
                      {activeRoute.distanceUnit}
                    </div>
                  </div>
                  <div>
                    <div className="rv-driver-metric-label">Route cost</div>
                    <div className="rv-driver-metric-val">
                      {formatCurrencyAmount(
                        activeRoute.totalCost,
                        activeRoute.currency,
                      )}
                    </div>
                  </div>
                </div>
              </div>

              <div className="rv-driver-list" aria-label="Ordered stop list">
                {/* Departure from Depot */}
                <div className="rv-driver-stop">
                  <span className="rv-driver-seq is-depot">
                    {activeRoute.originDepotId}
                  </span>
                  <div className="rv-driver-stop-main">
                    <div className="rv-driver-stop-head">
                      <span>
                        Depart{" "}
                        {scenario.depot.name ?? activeRoute.originDepotId}
                      </span>
                      <span className="mono" style={{ fontSize: 12 }}>
                        {formatDecimalTrimmed(activeRoute.totalLoad)}{" "}
                        {activeRoute.capacityUnit}
                      </span>
                    </div>
                    <div className="rv-driver-stop-meta">
                      <span>
                        Initial load ({activeRoute.utilizationPct}% of{" "}
                        {formatDecimalTrimmed(activeRoute.capacity)}{" "}
                        {activeRoute.capacityUnit})
                      </span>
                    </div>
                  </div>
                </div>

                {/* Delivery Stops + Return */}
                {activeRoute.legs.map((leg, index) => {
                  const delivery = !leg.isReturn
                    ? deliveryMap.get(leg.to)
                    : undefined;

                  return (
                    <div key={leg.id} className="rv-driver-stop">
                      <span
                        className={`rv-driver-seq ${leg.isReturn ? "is-depot" : ""}`}
                        style={
                          leg.isReturn
                            ? undefined
                            : { backgroundColor: activeRoute.identity.color }
                        }
                      >
                        {leg.isReturn ? "↩" : index + 1}
                      </span>
                      <div className="rv-driver-stop-main">
                        <div className="rv-driver-stop-head">
                          <span>
                            {leg.isReturn
                              ? `Return to ${leg.to}`
                              : `Deliver ${leg.to}`}
                          </span>
                          <span className="mono" style={{ fontSize: 12 }}>
                            {leg.distanceLabel} {activeRoute.distanceUnit}
                          </span>
                        </div>
                        <div className="rv-driver-stop-meta">
                          {delivery ? (
                            <span>
                              Drop{" "}
                              <strong className="mono">
                                {formatDecimalTrimmed(delivery.demand.value)}{" "}
                                {delivery.demand.unit}
                              </strong>{" "}
                              (
                              {delivery.is_mandatory === false
                                ? "optional"
                                : "mandatory"}
                              )
                            </span>
                          ) : (
                            <span>Empty return leg</span>
                          )}
                          <span>
                            After:{" "}
                            <strong className="mono">
                              {formatDecimalTrimmed(leg.loadAfter)}{" "}
                              {activeRoute.capacityUnit}
                            </strong>
                          </span>
                          {leg.isAsymmetric && leg.reverseDistanceLabel ? (
                            <span className="rv-tag-asym">
                              asym · rev {leg.reverseDistanceLabel}{" "}
                              {activeRoute.distanceUnit}
                            </span>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </>
          ) : (
            <div className="rv-callout is-empty">
              <strong>No dispatched route yet.</strong> Tap{" "}
              <strong>▶ Optimize</strong> above to run the HVRP solver via the
              ReVia API, or load the benchmark reference to inspect a sample
              route sheet.
              <div style={{ marginTop: 10 }}>
                <button
                  type="button"
                  className="rv-ghost-btn"
                  onClick={onLoadReferencePreview}
                >
                  Load hvrp-small-v1 reference
                </button>
              </div>
            </div>
          )
        ) : null}

        {activeTab === "map" ? (
          <>
            <div className="rv-driver-map-box">
              <DirectedRouteGraph
                scenario={scenario}
                response={response}
                routes={routes}
                nodePositions={nodePositions}
                selection={{
                  vehicleId: activeRoute ? activeRoute.vehicleId : null,
                  nodeId: null,
                  legId: null,
                }}
                focusMap={false}
                runPhase={runPhase}
                animateRoutes={false}
                compact
                onSelectNode={() => {}}
                onSelectLeg={() => {}}
              />
            </div>
            <div className="rv-note">
              Schematic directed route view focused on{" "}
              <strong>{activeRoute?.vehicleId ?? "all vehicles"}</strong>. Real
              turn-by-turn road navigation is not part of the current HVRP API.
            </div>
          </>
        ) : null}

        {activeTab === "summary" ? (
          <div className="rv-driver-summary-strip">
            <div className="rv-ledger-label">Plan &amp; Gate 3 Summary</div>
            {response?.cost_breakdown ? (
              <>
                <div className="rv-ledger-total num" style={{ fontSize: 24 }}>
                  {formatCurrencyAmount(
                    response.cost_breakdown.total_cost.amount,
                    response.cost_breakdown.total_cost.currency,
                  )}
                </div>
                <div className="rv-ledger-row">
                  <span>Fixed cost</span>
                  <strong className="mono">
                    {formatCurrencyAmount(
                      response.cost_breakdown.fixed_cost.amount,
                      response.cost_breakdown.fixed_cost.currency,
                    )}
                  </strong>
                </div>
                <div className="rv-ledger-row">
                  <span>Variable cost</span>
                  <strong className="mono">
                    {formatCurrencyAmount(
                      response.cost_breakdown.variable_cost.amount,
                      response.cost_breakdown.variable_cost.currency,
                    )}
                  </strong>
                </div>
                <div className="rv-ledger-row">
                  <span>Total distance</span>
                  <strong className="mono">
                    {formatDecimalTrimmed(response.total_distance)}{" "}
                    {response.distance_unit}
                  </strong>
                </div>
                <div className="rv-ledger-row">
                  <span>Solver status</span>
                  <strong className="mono">{response.status}</strong>
                </div>
                <div className="rv-ledger-row">
                  <span>Gate 3 validation</span>
                  {response.validation_report?.is_valid ? (
                    <span className="rv-state is-ok">✓ Verified</span>
                  ) : (
                    <span className="rv-state is-crit">✕ Failed</span>
                  )}
                </div>
              </>
            ) : (
              <div className="rv-note">
                Scenario: {scenario.vehicles.length} vehicles (
                {formatDecimalTrimmed(scenarioTotals.totalCapacity)}{" "}
                {scenarioTotals.capacityUnit} cap) ·{" "}
                {scenario.deliveries.length} deliveries (
                {formatDecimalTrimmed(scenarioTotals.totalDemand)}{" "}
                {scenarioTotals.capacityUnit}).
              </div>
            )}
          </div>
        ) : null}
      </main>

      <nav className="rv-driver-nav" aria-label="ReVia Driver sections">
        <button
          type="button"
          className="rv-driver-nav-btn"
          aria-selected={activeTab === "route"}
          onClick={() => onSelectTab("route")}
        >
          <ManifestIcon />
          <span>Route</span>
        </button>
        <button
          type="button"
          className="rv-driver-nav-btn"
          aria-selected={activeTab === "map"}
          onClick={() => onSelectTab("map")}
        >
          <MapIcon />
          <span>Map</span>
        </button>
        <button
          type="button"
          className="rv-driver-nav-btn"
          aria-selected={activeTab === "summary"}
          onClick={() => onSelectTab("summary")}
        >
          <ShieldIcon />
          <span>Summary</span>
        </button>
      </nav>
    </div>
  );
}
