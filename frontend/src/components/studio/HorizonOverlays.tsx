import type { BackendHealthState } from '../../types/api'
import type {
  OptimizationRequest,
  OptimizationResponse,
} from '../../types/optimization'
import type {
  GeographicLocationRecord,
  GeographicReadinessReport,
  OptimizationExecutionError,
  OptimizationRunPhase,
  ResultSource,
  RouteLegViewModel,
  RouteViewModel,
  StudioSelection,
  WorkspaceMode,
} from '../../types/workspace'
import { formatCoordinatePair } from '../../utils/geographicViewModel'
import {
  computeCostShares,
  formatCurrencyAmount,
  formatDecimalTrimmed,
  parseDecimalNumber,
  type ScenarioTotals,
} from '../../utils/hvrpViewModel'
import { VehicleBadge, VehicleShapeMark } from './StudioIcons'

export interface HorizonOverlaysProps {
  readonly workspaceMode: WorkspaceMode
  readonly scenarioId: string
  readonly isScenarioModified: boolean
  readonly scenario: OptimizationRequest
  readonly scenarioTotals: ScenarioTotals
  readonly response: OptimizationResponse | null
  readonly resultSource: ResultSource
  readonly runPhase: OptimizationRunPhase
  readonly executionError: OptimizationExecutionError | null
  readonly health: BackendHealthState
  readonly routes: readonly RouteViewModel[]
  readonly allLegs: readonly RouteLegViewModel[]
  readonly selection: StudioSelection
  readonly canOptimize: boolean
  readonly optimizeDisabledReason: string | null
  readonly geographicReadiness?: GeographicReadinessReport
  readonly geographicLocations?: Readonly<
    Record<string, GeographicLocationRecord>
  >
  readonly onSwitchWorkspaceMode: (mode: WorkspaceMode) => void
  readonly onOpenScenario: () => void
  readonly onOpenLocations: () => void
  readonly onOpenAnalysis: () => void
  readonly onOptimize: () => void
  readonly onSelectVehicle: (vehicleId: string | null) => void
  readonly onLoadReferencePreview: () => void
}

export function HorizonOverlays({
  workspaceMode,
  scenarioId,
  isScenarioModified,
  scenario,
  scenarioTotals,
  response,
  resultSource,
  runPhase,
  executionError,
  health,
  routes,
  allLegs,
  selection,
  canOptimize,
  optimizeDisabledReason,
  geographicReadiness,
  geographicLocations,
  onSwitchWorkspaceMode,
  onOpenScenario,
  onOpenLocations,
  onOpenAnalysis,
  onOptimize,
  onSelectVehicle,
  onLoadReferencePreview,
}: HorizonOverlaysProps) {
  const isGeographicMode = workspaceMode === 'geographic'
  const isOffline = health.status === 'unreachable'
  const isRunning = runPhase === 'running'
  const isOptimizeDisabled = isOffline || isRunning || !canOptimize

  const breakdown = response?.cost_breakdown ?? null
  const costShares = breakdown
    ? computeCostShares(
        parseDecimalNumber(breakdown.fixed_cost.amount),
        parseDecimalNumber(breakdown.variable_cost.amount),
        parseDecimalNumber(breakdown.penalty_cost.amount),
      )
    : null

  const gateValid = response?.validation_report?.is_valid
  const violationCount = response?.validation_report?.violations.length ?? 0

  const selectedLeg = selection.legId
    ? allLegs.find((leg) => leg.id === selection.legId) ?? null
    : null
  const selectedDelivery = selection.nodeId
    ? scenario.deliveries.find(
        (delivery) => delivery.delivery_id === selection.nodeId,
      ) ?? null
    : null
  const selectedGeoLocation =
    isGeographicMode && selection.nodeId && geographicLocations
      ? geographicLocations[selection.nodeId] ?? null
      : null
  const selectedRouteForLeg = selectedLeg
    ? routes.find((route) => route.vehicleId === selectedLeg.vehicleId) ?? null
    : null
  const selectedDeliveryLeg = selectedDelivery
    ? allLegs.find(
        (leg) => !leg.isReturn && leg.to === selectedDelivery.delivery_id,
      ) ?? null
    : null
  const selectedDeliveryRoute = selectedDeliveryLeg
    ? routes.find(
        (route) => route.vehicleId === selectedDeliveryLeg.vehicleId,
      ) ?? null
    : null

  const showInspector =
    selection.nodeId !== null || selectedLeg !== null

  const optimizationEndpoint = isGeographicMode
    ? 'POST /api/v1/geographic/optimizations'
    : 'POST /api/v1/optimizations'

  return (
    <>
      <div className="rv-horizon-top">
        {/* Top-Left Scenario Island + Mode Switcher */}
        <div className="rv-island rv-scenario-island">
          <button
            type="button"
            className="rv-scenario-main-btn"
            onClick={onOpenScenario}
            title="Inspect or edit scenario inputs"
          >
            <strong>ReVia</strong>
            <span className="rv-vr" aria-hidden="true" />
            <span className="rv-chip-mono">
              {scenarioId}
              {isScenarioModified ? ' *' : ''}
            </span>
            <span className="rv-scenario-summary num">
              {scenario.vehicles.length} vehicles · {scenario.deliveries.length}{' '}
              deliveries ·{' '}
              {isGeographicMode && geographicReadiness
                ? `${geographicReadiness.snappedCount}/${geographicReadiness.totalLocations} snapped`
                : `${formatDecimalTrimmed(scenarioTotals.totalDemand)} ${scenarioTotals.capacityUnit}`}
            </span>
            {resultSource === 'reference_preview' ? (
              <span className="rv-source-tag is-preview">Reference preview</span>
            ) : resultSource === 'live_api' ? (
              <span className="rv-source-tag is-live">Live API</span>
            ) : null}
          </button>

          <span className="rv-vr" aria-hidden="true" />

          <div
            className="rv-mode-switch"
            role="group"
            aria-label="Planning mode"
          >
            <button
              type="button"
              className="rv-mode-btn"
              aria-pressed={!isGeographicMode}
              onClick={() => onSwitchWorkspaceMode('synthetic_benchmark')}
              title="Controlled synthetic benchmark hvrp-small-v1"
            >
              Benchmark
            </button>
            <button
              type="button"
              className="rv-mode-btn"
              aria-pressed={isGeographicMode}
              onClick={() => onSwitchWorkspaceMode('geographic')}
              title="Geographic planning with Geoapify geocoding and OSRM road network"
            >
              Geographic
            </button>
          </div>
        </div>

        {/* Top-Right Status Island + Primary Optimize CTA */}
        <div className="rv-top-right">
          <button
            type="button"
            className="rv-island rv-status-island"
            onClick={
              isGeographicMode && !canOptimize && !response
                ? onOpenLocations
                : onOpenAnalysis
            }
            title={
              isGeographicMode && !canOptimize && !response
                ? 'Open Locations tab to confirm and snap pending coordinates'
                : 'Open cost and Gate 3 validation ledger'
            }
          >
            {isOffline ? (
              <>
                <span
                  style={{
                    color: 'var(--mineral-clay-ink)',
                    fontSize: 12,
                    fontWeight: 600,
                  }}
                >
                  GET /health failed
                </span>
                <span className="rv-state is-crit">✕ API offline</span>
              </>
            ) : isRunning ? (
              <>
                <span style={{ color: 'var(--mineral-muted)', fontSize: 12 }}>
                  Calling {optimizationEndpoint}
                </span>
                <span className="rv-state is-neutral rv-breathe">
                  — Running
                </span>
              </>
            ) : executionError ? (
              <>
                <span
                  style={{
                    color: 'var(--mineral-clay-ink)',
                    fontSize: 12,
                    fontWeight: 600,
                  }}
                >
                  {executionError.status
                    ? `HTTP ${executionError.status}`
                    : executionError.code}
                </span>
                <span className="rv-state is-crit">✕ Error</span>
              </>
            ) : response && breakdown && costShares ? (
              <>
                <strong className="num" style={{ fontSize: 15 }}>
                  {formatCurrencyAmount(
                    breakdown.total_cost.amount,
                    breakdown.total_cost.currency,
                  )}
                </strong>
                <span style={{ color: '#B4B0A6' }}>·</span>
                <span
                  className="mono"
                  style={{ fontSize: 12, color: 'var(--mineral-muted)' }}
                >
                  {formatDecimalTrimmed(response.total_distance)}{' '}
                  {response.distance_unit}
                </span>
                <span
                  className="rv-costbar"
                  style={{ width: 52 }}
                  title={`Fixed ${costShares.fixedPct}% · Variable ${costShares.variablePct}%`}
                >
                  <span
                    className="rv-costbar-fixed"
                    style={{ width: `${costShares.fixedPct}%` }}
                  />
                  <span
                    className="rv-costbar-var"
                    style={{ width: `${costShares.variablePct}%` }}
                  />
                  {costShares.penaltyPct > 0 ? (
                    <span
                      className="rv-costbar-pen"
                      style={{ width: `${costShares.penaltyPct}%` }}
                    />
                  ) : null}
                </span>
                {gateValid === true ? (
                  <span className="rv-state is-ok">✓ Gate 3 valid</span>
                ) : gateValid === false ? (
                  <span className="rv-state is-crit">
                    ✕ {violationCount} violation
                    {violationCount === 1 ? '' : 's'}
                  </span>
                ) : (
                  <span className="rv-state is-neutral">
                    — {response.status}
                  </span>
                )}
              </>
            ) : response ? (
              <>
                <span style={{ color: 'var(--mineral-muted)', fontSize: 12 }}>
                  Solver status
                </span>
                <span className="rv-state is-attn">▲ {response.status}</span>
              </>
            ) : isGeographicMode && geographicReadiness && !canOptimize ? (
              <>
                <span style={{ color: 'var(--mineral-muted)', fontSize: 12 }}>
                  {geographicReadiness.snappedCount}/
                  {geographicReadiness.totalLocations} snapped
                </span>
                <span className="rv-state is-attn">▲ Confirm locations</span>
              </>
            ) : (
              <>
                <span style={{ color: 'var(--mineral-muted)', fontSize: 12 }}>
                  Not optimized yet
                </span>
                <span className="rv-state is-neutral">— Ready</span>
              </>
            )}
          </button>

          <button
            type="button"
            className="rv-btn-primary"
            disabled={isOptimizeDisabled}
            onClick={onOptimize}
            title={optimizeDisabledReason ?? undefined}
          >
            {isRunning ? (
              'Optimizing…'
            ) : (
              <>
                <span aria-hidden="true">▶</span> Optimize{' '}
                <span className="rv-kbd">O</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Synchronized Contextual Inspector Pill */}
      {showInspector ? (
        <div className="rv-island rv-inspector" aria-live="polite">
          {selection.nodeId === scenario.depot.depot_id ? (
            <>
              <strong>
                {scenario.depot.name ?? `Depot ${scenario.depot.depot_id}`}
              </strong>
              <span style={{ color: 'var(--mineral-muted)' }}>
                Single origin and return for all active vehicles
              </span>
              {selectedGeoLocation ? (
                selectedGeoLocation.snapPhase === 'snapped' ? (
                  <span className="mono" style={{ color: 'var(--mineral-muted)' }}>
                    {selectedGeoLocation.roadName ?? 'Snapped road'} ·{' '}
                    {formatCoordinatePair(selectedGeoLocation.snappedCoordinate)}
                  </span>
                ) : (
                  <span className="rv-state is-attn">
                    ▲ Pending confirmation &amp; snap
                  </span>
                )
              ) : null}
            </>
          ) : selectedDelivery ? (
            <>
              <strong>Delivery {selectedDelivery.delivery_id}</strong>
              <span className="mono" style={{ color: 'var(--mineral-muted)' }}>
                {formatDecimalTrimmed(selectedDelivery.demand.value)}{' '}
                {selectedDelivery.demand.unit} ·{' '}
                {selectedDelivery.is_mandatory === false
                  ? 'optional'
                  : 'mandatory'}
              </span>
              {selectedGeoLocation ? (
                selectedGeoLocation.snapPhase === 'snapped' ? (
                  <span
                    className="mono"
                    style={{ color: 'var(--mineral-muted)', fontSize: 11 }}
                  >
                    {selectedGeoLocation.roadName ?? 'Snapped'} (
                    {selectedGeoLocation.snapDistanceMeters ?? '0'} m)
                  </span>
                ) : (
                  <span className="rv-state is-attn">▲ Pending snap</span>
                )
              ) : null}
              {selectedDeliveryRoute && selectedDeliveryLeg ? (
                <>
                  <VehicleBadge
                    identity={selectedDeliveryRoute.identity}
                    suffix={
                      selectedDeliveryLeg.stopSequenceOrder
                        ? ` · stop ${selectedDeliveryLeg.stopSequenceOrder}`
                        : ''
                    }
                  />
                  <span style={{ color: 'var(--mineral-muted)' }}>
                    Incoming{' '}
                    <strong
                      className="mono"
                      style={{ color: 'var(--mineral-ink)' }}
                    >
                      {selectedDeliveryLeg.from} → {selectedDeliveryLeg.to} ·{' '}
                      {selectedDeliveryLeg.distanceLabel}{' '}
                      {scenarioTotals.distanceUnit}
                    </strong>
                  </span>
                </>
              ) : response?.unserved_deliveries.some(
                  (u) => u.delivery_id === selectedDelivery.delivery_id,
                ) ? (
                <span className="rv-state is-attn">▲ Unserved</span>
              ) : (
                <span className="rv-state is-neutral">— Unassigned</span>
              )}
            </>
          ) : selectedLeg && selectedRouteForLeg ? (
            <>
              <VehicleBadge identity={selectedRouteForLeg.identity} />
              <strong className="mono">
                {selectedLeg.from} → {selectedLeg.to}
              </strong>
              <span className="mono" style={{ color: 'var(--mineral-muted)' }}>
                {selectedLeg.distanceLabel} {scenarioTotals.distanceUnit}
              </span>
              {selectedLeg.isAsymmetric &&
              selectedLeg.reverseDistanceLabel !== null ? (
                <span className="rv-tag-asym">
                  reverse {selectedLeg.to} → {selectedLeg.from} ={' '}
                  {selectedLeg.reverseDistanceLabel}{' '}
                  {scenarioTotals.distanceUnit}
                </span>
              ) : null}
              <span style={{ color: 'var(--mineral-muted)' }}>
                On board{' '}
                <strong
                  className="mono"
                  style={{ color: 'var(--mineral-ink)' }}
                >
                  {formatDecimalTrimmed(selectedLeg.loadOnBoard)}{' '}
                  {scenarioTotals.capacityUnit}
                </strong>
              </span>
              <span style={{ color: 'var(--mineral-muted)' }}>
                Leg cost{' '}
                <strong
                  className="mono"
                  style={{ color: 'var(--mineral-ink)' }}
                >
                  {formatCurrencyAmount(
                    selectedLeg.legVariableCost,
                    selectedLeg.currency,
                  )}
                </strong>
              </span>
            </>
          ) : null}
        </div>
      ) : null}

      {/* Honest Pre-run / Offline / Error Map Note */}
      {!showInspector &&
      (isOffline || isRunning || executionError || response === null) ? (
        <div className="rv-map-note">
          {isOffline ? (
            <>
              <span className="rv-state is-crit">✕ Backend unreachable</span>
              <span>
                Start FastAPI backend to run live optimization
                {!isGeographicMode ? ', or inspect ' : '.'}
              </span>
              {!isGeographicMode ? (
                <button
                  type="button"
                  className="rv-ghost-btn"
                  onClick={onLoadReferencePreview}
                >
                  Reference preview
                </button>
              ) : null}
            </>
          ) : isRunning ? (
            <>
              <span className="rv-state is-neutral rv-breathe">
                — Solving via OR-Tools
              </span>
              <span>Waiting for {optimizationEndpoint} + Gate 3 report…</span>
            </>
          ) : executionError ? (
            <>
              <span className="rv-state is-crit">✕ Optimization failed</span>
              <span>{executionError.message}</span>
            </>
          ) : isGeographicMode ? (
            canOptimize ? (
              <>
                <span>
                  All {geographicReadiness?.totalLocations ?? 0} locations
                  road-snapped · ready to optimize via OSRM
                </span>
              </>
            ) : (
              <>
                <span>
                  {optimizeDisabledReason ??
                    'Confirm and snap all locations in the Locations tab to enable optimization.'}
                </span>
                <button
                  type="button"
                  className="rv-ghost-btn"
                  onClick={onOpenLocations}
                >
                  Open Locations
                </button>
              </>
            )
          ) : (
            <>
              <span>
                {scenario.deliveries.length} deliveries unassigned · ready to
                optimize
              </span>
              <button
                type="button"
                className="rv-ghost-btn"
                onClick={onLoadReferencePreview}
              >
                Load benchmark reference
              </button>
            </>
          )}
        </div>
      ) : null}

      <div className="rv-basemap-chip">
        {isGeographicMode
          ? 'Geographic schematic preview · OSRM road network (MapLibre in Entrega 5)'
          : 'Synthetic directed graph · no road basemap'}
      </div>

      {/* Focus Map Floating Fleet Dock */}
      <div
        className="rv-island rv-dock"
        role="toolbar"
        aria-label="Fleet focus dock"
      >
        <button
          type="button"
          className="rv-dock-seg"
          aria-pressed={selection.vehicleId === null}
          onClick={() => onSelectVehicle(null)}
        >
          All
        </button>

        {scenario.vehicles.map((vehicle) => {
          const activeRoute = routes.find(
            (route) => route.vehicleId === vehicle.vehicle_id,
          )
          const color = activeRoute?.identity.color ?? '#585E59'
          const shape = activeRoute?.identity.shape ?? 'circle'
          return (
            <button
              key={vehicle.vehicle_id}
              type="button"
              className="rv-dock-seg"
              aria-pressed={selection.vehicleId === vehicle.vehicle_id}
              onClick={() => onSelectVehicle(vehicle.vehicle_id)}
            >
              <VehicleShapeMark shape={shape} color={color} />
              <span>{vehicle.vehicle_id}</span>
              <span
                className="mono"
                style={{ color: 'var(--mineral-muted)', fontSize: 11 }}
              >
                {activeRoute
                  ? `${activeRoute.utilizationPct}%`
                  : `${formatDecimalTrimmed(vehicle.capacity.value)} ${vehicle.capacity.unit}`}
              </span>
            </button>
          )
        })}

        <span className="rv-dock-sep" aria-hidden="true" />
        <span
          className="mono"
          style={{
            fontSize: 11,
            color: 'var(--mineral-muted)',
            padding: '0 6px',
          }}
        >
          {response && breakdown
            ? `${formatDecimalTrimmed(response.total_distance)} ${response.distance_unit} · ${formatCurrencyAmount(breakdown.total_cost.amount, breakdown.total_cost.currency)}`
            : `${formatDecimalTrimmed(scenarioTotals.totalDemand)} / ${formatDecimalTrimmed(scenarioTotals.totalCapacity)} ${scenarioTotals.capacityUnit}`}
        </span>
        <button
          type="button"
          className="rv-dock-seg"
          onClick={onOpenAnalysis}
        >
          Show deck <span aria-hidden="true">⌃</span>
        </button>
      </div>
    </>
  )
}
