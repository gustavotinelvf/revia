import type { BackendHealthState } from '../../types/api'
import type { RouteEnrichmentResponse } from '../../types/geographic'
import type { OptimizationResponse } from '../../types/optimization'
import type {
  GeographicMatrixState,
  GeographicReadinessReport,
  OptimizationExecutionError,
  OptimizationRunPhase,
  ResultSource,
  RouteViewModel,
  WorkspaceMode,
} from '../../types/workspace'
import {
  computeCostShares,
  formatCurrencyAmount,
  parseDecimalNumber,
} from '../../utils/hvrpViewModel'
import { VehicleShapeMark } from './StudioIcons'

export interface CostGateLedgerProps {
  readonly workspaceMode?: WorkspaceMode
  readonly response: OptimizationResponse | null
  readonly enrichment?: RouteEnrichmentResponse | null
  readonly routes: readonly RouteViewModel[]
  readonly resultSource: ResultSource
  readonly runPhase: OptimizationRunPhase
  readonly executionError: OptimizationExecutionError | null
  readonly health: BackendHealthState
  readonly lastLatencyMs: number | null
  readonly geographicReadiness?: GeographicReadinessReport
  readonly geographicMatrixState?: GeographicMatrixState
  readonly onRefreshHealth: () => void
}

function renderEnrichmentBadge(status: RouteEnrichmentResponse['status']) {
  if (status === 'COMPLETE') {
    return <span className="rv-state is-ok">✓ Complete</span>
  }
  if (status === 'PARTIAL') {
    return <span className="rv-state is-attn">▲ Partial</span>
  }
  if (status === 'FAILED') {
    return <span className="rv-state is-crit">✕ Failed</span>
  }
  return <span className="rv-state is-neutral">— Skipped</span>
}

export function CostGateLedger({
  workspaceMode = 'synthetic_benchmark',
  response,
  enrichment = null,
  routes,
  resultSource,
  runPhase,
  executionError,
  health,
  lastLatencyMs,
  geographicReadiness,
  geographicMatrixState,
  onRefreshHealth,
}: CostGateLedgerProps) {
  if (health.status === 'unreachable' && !response) {
    return (
      <>
        <div>
          <div
            className="rv-ledger-label"
            style={{ color: 'var(--mineral-clay-ink)' }}
          >
            Server connection
          </div>
          <div
            className="rv-ledger-total"
            style={{ fontSize: 22, color: 'var(--mineral-clay-ink)' }}
          >
            ✕ Server offline
          </div>
          <div className="rv-note" style={{ marginBottom: 10 }}>
            {health.errorMessage ?? 'Unable to reach the optimization server.'}
          </div>
          <button
            type="button"
            className="rv-ghost-btn"
            onClick={onRefreshHealth}
            title="Re-check backend health (GET /health)"
          >
            Retry connection
          </button>
        </div>
      </>
    )
  }

  if (runPhase === 'running') {
    return (
      <div>
        <div className="rv-ledger-label">Total operational cost</div>
        <div className="rv-ledger-total" style={{ color: '#A3A8A3' }}>
          —
        </div>
        <div className="rv-note">
          Calculating routes, exact cost breakdown, and independent solution
          validation…
        </div>
      </div>
    )
  }

  if (executionError) {
    const unreachablePairs = executionError.unreachablePairs ?? []
    return (
      <div>
        <div
          className="rv-ledger-label"
          style={{ color: 'var(--mineral-clay-ink)' }}
        >
          Execution error
        </div>
        <div
          className="rv-ledger-total"
          style={{ fontSize: 20, color: 'var(--mineral-clay-ink)' }}
        >
          ✕ {executionError.status ? `HTTP ${executionError.status}` : 'Error'}
        </div>
        <div className="rv-callout is-crit" style={{ marginBottom: 8 }}>
          <div className="mono" style={{ fontWeight: 700, fontSize: 10.5 }}>
            {executionError.code}
          </div>
          <div>{executionError.message}</div>
          {unreachablePairs.length > 0 ? (
            <ul style={{ margin: '6px 0 0', paddingLeft: 16 }}>
              {unreachablePairs.map((pair) => (
                <li
                  key={`${pair.origin_id}-${pair.destination_id}`}
                  className="mono"
                  style={{ fontSize: 11 }}
                >
                  {pair.origin_id} → {pair.destination_id} (unreachable)
                </li>
              ))}
            </ul>
          ) : null}
          {executionError.details.length > 0 ? (
            <ul style={{ margin: '6px 0 0', paddingLeft: 16 }}>
              {executionError.details.map((detail) => (
                <li key={detail} style={{ fontSize: 11 }}>
                  {detail}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      </div>
    )
  }

  if (!response) {
    if (workspaceMode === 'geographic' && geographicReadiness) {
      const locationsReady = geographicReadiness.isMatrixReady
      const matrix = geographicMatrixState?.matrix ?? null
      const hasUnreachable = matrix !== null && !matrix.is_routable
      const matrixReadyLabel =
        geographicMatrixState?.phase === 'loading'
          ? 'Calculating…'
          : hasUnreachable
            ? `${matrix.unreachable_pairs.length} unreachable`
            : matrix
              ? geographicMatrixState?.isStale
                ? 'Outdated'
                : 'Routable'
              : locationsReady
                ? 'Optional preview'
                : 'Waiting'

      return (
        <>
          <div>
            <div className="rv-ledger-label">Geographic readiness</div>
            <ul className="rv-geo-checklist">
              <li className="rv-geo-check-item">
                <span
                  className={`rv-geo-check-mark ${locationsReady ? 'is-ok' : 'is-pending'}`}
                  aria-hidden="true"
                >
                  {locationsReady ? '✓' : '1'}
                </span>
                <div className="rv-geo-check-body">
                  <strong>Locations confirmed &amp; snapped</strong>
                  <span className="mono">
                    {geographicReadiness.snappedCount}/
                    {geographicReadiness.totalLocations} road-snapped
                  </span>
                </div>
              </li>

              <li className="rv-geo-check-item">
                <span
                  className={`rv-geo-check-mark ${hasUnreachable ? 'is-crit' : matrix && !geographicMatrixState?.isStale ? 'is-ok' : 'is-pending'}`}
                  aria-hidden="true"
                >
                  {hasUnreachable
                    ? '✕'
                    : matrix && !geographicMatrixState?.isStale
                      ? '✓'
                      : '2'}
                </span>
                <div className="rv-geo-check-body">
                  <strong>Road distance matrix</strong>
                  <span className="mono">{matrixReadyLabel}</span>
                </div>
              </li>

              <li className="rv-geo-check-item">
                <span
                  className={`rv-geo-check-mark ${geographicReadiness.isOptimizationReady ? 'is-ok' : 'is-pending'}`}
                  aria-hidden="true"
                >
                  {geographicReadiness.isOptimizationReady ? '✓' : '3'}
                </span>
                <div className="rv-geo-check-body">
                  <strong>Route optimization</strong>
                  <span className="mono">
                    {geographicReadiness.isOptimizationReady
                      ? 'Ready to optimize'
                      : hasUnreachable
                        ? 'Blocked by unreachable pairs'
                        : 'Pending locations'}
                  </span>
                </div>
              </li>
            </ul>
          </div>

          <div className="rv-ledger-block">
            <div className="rv-ledger-label">Total operational cost</div>
            <div
              className="rv-note"
              style={{ marginTop: 4 }}
              title="Computed after running geographic optimization (POST /api/v1/geographic/optimizations)"
            >
              Fixed, variable, and penalty breakdown appears here after running
              optimization.
            </div>
          </div>

          <div className="rv-ledger-block">
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
              }}
            >
              <span
                className="rv-ledger-label"
                title="Independent constraint and exact-cost validation (Gate 3)"
              >
                Solution validation
              </span>
              <span className="rv-state is-neutral">— Standby</span>
            </div>
          </div>
        </>
      )
    }

    return (
      <>
        <div>
          <div className="rv-ledger-label">Total operational cost</div>
          <div className="rv-ledger-total" style={{ color: '#A3A8A3' }}>
            —
          </div>
          <div
            className="rv-note"
            title="Computed after running optimization (POST /api/v1/optimizations)"
          >
            Fixed, variable, and penalty breakdown appears here after running
            optimization.
          </div>
        </div>

        <div className="rv-ledger-block">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
            }}
          >
            <span
              className="rv-ledger-label"
              title="Independent constraint and exact-cost validation (Gate 3)"
            >
              Solution validation
            </span>
            <span className="rv-state is-neutral">— Standby</span>
          </div>
        </div>
      </>
    )
  }

  const breakdown = response.cost_breakdown
  const validation = response.validation_report
  const fixedAmount = breakdown
    ? parseDecimalNumber(breakdown.fixed_cost.amount)
    : 0
  const variableAmount = breakdown
    ? parseDecimalNumber(breakdown.variable_cost.amount)
    : 0
  const penaltyAmount = breakdown
    ? parseDecimalNumber(breakdown.penalty_cost.amount)
    : 0
  const shares = computeCostShares(fixedAmount, variableAmount, penaltyAmount)
  const currency = breakdown?.total_cost.currency ?? 'BRL'
  const geometryCount = enrichment
    ? Object.keys(enrichment.route_geometries).length
    : 0

  return (
    <>
      <div>
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
          }}
        >
          <span className="rv-ledger-label">Total operational cost</span>
          {resultSource === 'live_api' && lastLatencyMs !== null ? (
            <span
              className="mono"
              style={{ fontSize: 10.5, color: 'var(--mineral-subtle)' }}
            >
              API {lastLatencyMs} ms
            </span>
          ) : resultSource === 'reference_preview' ? (
            <span className="rv-source-tag is-preview">Reference</span>
          ) : null}
        </div>

        {breakdown ? (
          <>
            <div className="rv-ledger-total num">
              {formatCurrencyAmount(breakdown.total_cost.amount, currency)}
            </div>
            <div
              className="rv-costbar"
              style={{ height: 9, marginBottom: 10 }}
            >
              <span
                className="rv-costbar-fixed"
                style={{ width: `${shares.fixedPct}%` }}
              />
              <span
                className="rv-costbar-var"
                style={{ width: `${shares.variablePct}%` }}
              />
              {shares.penaltyPct > 0 ? (
                <span
                  className="rv-costbar-pen"
                  style={{ width: `${shares.penaltyPct}%` }}
                />
              ) : null}
            </div>

            <div className="rv-ledger-row">
              <span className="rv-ledger-row-label">
                <i
                  className="rv-swatch"
                  style={{ backgroundColor: 'var(--mineral-petrol)' }}
                />
                Fixed · {shares.fixedPct}%
              </span>
              <strong className="mono">
                {formatCurrencyAmount(breakdown.fixed_cost.amount, currency)}
              </strong>
            </div>

            <div className="rv-ledger-row">
              <span className="rv-ledger-row-label">
                <i
                  className="rv-swatch"
                  style={{ backgroundColor: 'var(--mineral-ochre)' }}
                />
                Variable · {shares.variablePct}%
              </span>
              <strong className="mono">
                {formatCurrencyAmount(breakdown.variable_cost.amount, currency)}
              </strong>
            </div>

            <div className="rv-ledger-row">
              <span className="rv-ledger-row-label">
                {shares.penaltyPct > 0 ? (
                  <i
                    className="rv-swatch"
                    style={{ backgroundColor: 'var(--mineral-clay)' }}
                  />
                ) : null}
                Unserved penalty
              </span>
              <span className="mono">
                {formatCurrencyAmount(breakdown.penalty_cost.amount, currency)}
              </span>
            </div>
          </>
        ) : (
          <div className="rv-note" style={{ marginTop: 6 }}>
            No cost breakdown returned for status{' '}
            <strong className="mono">{response.status}</strong>.
          </div>
        )}
      </div>

      {routes.length > 0 ? (
        <div className="rv-ledger-block">
          <div className="rv-ledger-label" style={{ marginBottom: 6 }}>
            By vehicle
          </div>
          {routes.map((route) => (
            <div key={route.vehicleId} className="rv-ledger-row">
              <span
                className="rv-ledger-row-label"
                style={{ overflow: 'hidden', whiteSpace: 'nowrap' }}
              >
                <VehicleShapeMark
                  shape={route.identity.shape}
                  color={route.identity.color}
                />
                <strong style={{ color: 'var(--mineral-ink)' }}>
                  {route.vehicleId}
                </strong>
                <span
                  className="mono"
                  style={{
                    fontSize: 10.5,
                    color: 'var(--mineral-subtle)',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                  }}
                >
                  {route.fixedCost.toFixed(0)}+{route.variableCost.toFixed(2)}
                </span>
              </span>
              <strong className="mono">
                {formatCurrencyAmount(route.totalCost, route.currency)}
              </strong>
            </div>
          ))}
        </div>
      ) : null}

      <div className="rv-ledger-block">
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 8,
          }}
        >
          <span
            className="rv-ledger-label"
            title="Independent constraint and exact-cost validation (Gate 3)"
          >
            Solution validation
          </span>
          {validation ? (
            validation.is_valid ? (
              <span className="rv-state is-ok">✓ Verified</span>
            ) : (
              <span className="rv-state is-crit">
                ✕ {validation.violations.length} violation
                {validation.violations.length === 1 ? '' : 's'}
              </span>
            )
          ) : (
            <span className="rv-state is-neutral">— Skipped</span>
          )}
        </div>

        {validation && !validation.is_valid ? (
          <div style={{ marginTop: 8 }}>
            {validation.violations.map((violation, index) => (
              <div
                key={`${violation.code}-${index}`}
                className="rv-callout is-crit"
                style={{ marginBottom: 6, fontSize: 11.5 }}
              >
                <div className="mono" style={{ fontWeight: 700, fontSize: 10.5 }}>
                  {violation.code}
                </div>
                <div>{violation.message}</div>
              </div>
            ))}
          </div>
        ) : validation?.is_valid ? (
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 4,
              fontSize: 12,
              marginTop: 8,
            }}
          >
            <span>✓ Capacity respected on every active vehicle</span>
            <span>✓ Mandatory deliveries &amp; closed depot rules verified</span>
            <span>✓ Costs recalculated independently with exact precision</span>
          </div>
        ) : null}

        <div className="rv-note" style={{ fontSize: 11, marginTop: 8 }}>
          Solver status <strong className="mono">{response.status}</strong>
          {response.status === 'FEASIBLE'
            ? ' confirms a valid feasible solution; it does not formally prove global optimality.'
            : response.status === 'OPTIMAL' &&
                resultSource === 'reference_preview'
              ? ' — reference benchmark optimum verified by exhaustive enumeration.'
              : '.'}
        </div>
      </div>

      {enrichment ? (
        <div className="rv-ledger-block">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <span
              className="rv-ledger-label"
              title="Road-network GeoJSON route geometries (OSRM)"
            >
              Road route geometry
            </span>
            {renderEnrichmentBadge(enrichment.status)}
          </div>
          <div className="rv-note" style={{ fontSize: 11.5, marginTop: 6 }}>
            <strong className="mono">{geometryCount}</strong> road route geometr
            {geometryCount === 1 ? 'y' : 'ies'} loaded. Geometry availability is
            strictly independent from solver cost and solution validity.
          </div>
          {enrichment.failures.length > 0 ? (
            <div style={{ marginTop: 8 }}>
              {enrichment.failures.map((failure) => (
                <div
                  key={`${failure.vehicle_id}-${failure.error_code}`}
                  className="rv-callout is-crit"
                  style={{ marginBottom: 6, fontSize: 11 }}
                >
                  <div className="mono" style={{ fontWeight: 700 }}>
                    {failure.vehicle_id} · {failure.error_code}
                  </div>
                  <div>{failure.message}</div>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </>
  )
}
