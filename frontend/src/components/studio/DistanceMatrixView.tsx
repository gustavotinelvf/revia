import { useMemo, useState } from 'react'

import type { BackendHealthState } from '../../types/api'
import type { GeographicTravelMatrixResponse } from '../../types/geographic'
import type {
  AsymmetricPairInfo,
  BenchmarkMetadata,
  GeographicMatrixPhase,
  NullableTravelMatrix,
  OptimizationExecutionError,
  RouteLegViewModel,
  StudioSelection,
  VehicleVisualIdentity,
  WorkspaceMode,
} from '../../types/workspace'
import { formatDurationMinutes } from '../../utils/geographicViewModel'
import { formatDecimalTrimmed } from '../../utils/hvrpViewModel'
import { VehicleShapeMark } from './StudioIcons'

export interface DistanceMatrixViewProps {
  readonly workspaceMode?: WorkspaceMode
  readonly matrix: NullableTravelMatrix | null
  readonly geographicMatrix?: GeographicTravelMatrixResponse | null
  readonly matrixPhase?: GeographicMatrixPhase
  readonly matrixIsStale?: boolean
  readonly matrixError?: OptimizationExecutionError | null
  readonly isMatrixReady?: boolean
  readonly health?: BackendHealthState
  readonly asymmetricPairs: readonly AsymmetricPairInfo[]
  readonly allLegs: readonly RouteLegViewModel[]
  readonly vehicleIdentityMap: Readonly<Record<string, VehicleVisualIdentity>>
  readonly selection: StudioSelection
  readonly metadata: BenchmarkMetadata
  readonly isScenarioModified: boolean
  readonly onSelectLeg: (legId: string) => void
  readonly onBuildGeographicMatrix?: () => void
  readonly onOpenLocations?: () => void
}

type MatrixMetricView = 'distances' | 'durations'

export function DistanceMatrixView({
  workspaceMode = 'synthetic_benchmark',
  matrix,
  geographicMatrix = null,
  matrixPhase = 'idle',
  matrixIsStale = false,
  matrixError = null,
  isMatrixReady = false,
  health,
  asymmetricPairs,
  allLegs,
  vehicleIdentityMap,
  selection,
  metadata,
  isScenarioModified,
  onSelectLeg,
  onBuildGeographicMatrix,
  onOpenLocations,
}: DistanceMatrixViewProps) {
  const [metricView, setMetricView] = useState<MatrixMetricView>('distances')
  const isGeographicMode = workspaceMode === 'geographic'
  const isOffline = health?.status === 'unreachable'
  const hasDurations =
    matrix?.durations !== undefined && matrix?.durations !== null
  const activeMetric: MatrixMetricView =
    metricView === 'durations' && hasDurations ? 'durations' : 'distances'

  const usedByArc = useMemo(() => {
    const map = new Map<string, RouteLegViewModel>()
    allLegs.forEach((leg) => {
      map.set(`${leg.from}>${leg.to}`, leg)
    })
    return map
  }, [allLegs])

  const asymmetricCellKeys = useMemo(() => {
    const set = new Set<string>()
    asymmetricPairs.forEach((pair) => {
      set.add(`${pair.origin}>${pair.destination}`)
      set.add(`${pair.destination}>${pair.origin}`)
    })
    return set
  }, [asymmetricPairs])

  const unreachablePairs = geographicMatrix?.unreachable_pairs ?? []

  if (isGeographicMode && !matrix) {
    return (
      <div>
        <div className="rv-scenario-toolbar">
          <div className="rv-note">
            Directed road-network distance and duration matrix computed by OSRM
            via <span className="mono">POST /api/v1/geographic/matrix</span>{' '}
            using snapped coordinates exclusively.
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {!isMatrixReady && onOpenLocations ? (
              <button
                type="button"
                className="rv-ghost-btn"
                onClick={onOpenLocations}
              >
                Confirm locations first
              </button>
            ) : null}
            {onBuildGeographicMatrix ? (
              <button
                type="button"
                className="rv-ghost-btn"
                disabled={
                  isOffline || matrixPhase === 'loading' || !isMatrixReady
                }
                onClick={onBuildGeographicMatrix}
              >
                {matrixPhase === 'loading'
                  ? 'Building OSRM matrix…'
                  : 'Build OSRM matrix'}
              </button>
            ) : null}
          </div>
        </div>

        {matrixError ? (
          <div className="rv-callout is-crit" style={{ marginBottom: 10 }}>
            <div className="mono" style={{ fontWeight: 700, fontSize: 10.5 }}>
              {matrixError.code}
            </div>
            <div>{matrixError.message}</div>
          </div>
        ) : null}

        <div className="rv-callout is-empty">
          {isMatrixReady
            ? 'All locations are road-snapped. Click "Build OSRM matrix" to inspect real directed road distances and durations before optimizing, or click Optimize to run matrix + solver together.'
            : 'No road matrix available yet. Confirm and snap the depot and every delivery in the Locations tab — ReVia never fabricates straight-line distances.'}
        </div>
      </div>
    )
  }

  if (!matrix) {
    return null
  }

  const distanceUnit = matrix.distance_unit ?? 'km'
  const durationUnit = matrix.duration_unit ?? 's'
  const activeGrid =
    activeMetric === 'durations' && matrix.durations
      ? matrix.durations
      : matrix.distances

  return (
    <div>
      {isGeographicMode ? (
        <div className="rv-scenario-toolbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {hasDurations ? (
              <div
                className="rv-mode-switch"
                role="group"
                aria-label="Matrix metric"
              >
                <button
                  type="button"
                  className="rv-mode-btn"
                  aria-pressed={activeMetric === 'distances'}
                  onClick={() => setMetricView('distances')}
                >
                  Distances ({distanceUnit})
                </button>
                <button
                  type="button"
                  className="rv-mode-btn"
                  aria-pressed={activeMetric === 'durations'}
                  onClick={() => setMetricView('durations')}
                >
                  Durations (min)
                </button>
              </div>
            ) : null}
            {matrixIsStale ? (
              <span className="rv-state is-attn">
                ▲ Stale — locations changed
              </span>
            ) : null}
          </div>

          {onBuildGeographicMatrix ? (
            <button
              type="button"
              className="rv-ghost-btn"
              disabled={
                isOffline || matrixPhase === 'loading' || !isMatrixReady
              }
              onClick={onBuildGeographicMatrix}
            >
              {matrixPhase === 'loading'
                ? 'Refreshing OSRM matrix…'
                : 'Refresh OSRM matrix'}
            </button>
          ) : null}
        </div>
      ) : null}

      {matrixError ? (
        <div className="rv-callout is-crit" style={{ marginBottom: 10 }}>
          <div className="mono" style={{ fontWeight: 700, fontSize: 10.5 }}>
            {matrixError.code}
          </div>
          <div>{matrixError.message}</div>
        </div>
      ) : null}

      {unreachablePairs.length > 0 ? (
        <div className="rv-callout is-crit" style={{ marginBottom: 10 }}>
          <strong>
            ✕ Unreachable directed road pairs ({unreachablePairs.length}):
          </strong>{' '}
          {unreachablePairs.map((pair, idx) => (
            <span
              key={`${pair.origin_id}-${pair.destination_id}`}
              className="mono"
            >
              {idx > 0 ? ', ' : ''}
              {pair.origin_id}→{pair.destination_id}
            </span>
          ))}
          . Optimization is blocked until every directed pair has a routable
          road path.
        </div>
      ) : null}

      <div className="rv-note" style={{ marginBottom: 10 }}>
        Directed{' '}
        {activeMetric === 'durations'
          ? 'travel duration matrix (OSRM)'
          : `distance matrix (${distanceUnit})`}
        , row → column.{' '}
        {activeMetric === 'distances' ? (
          asymmetricPairs.length > 0 ? (
            <>
              Asymmetric pairs:{' '}
              {asymmetricPairs.slice(0, 6).map((pair, idx) => (
                <span key={`${pair.origin}-${pair.destination}`}>
                  {idx > 0 ? '; ' : ''}
                  <strong
                    className="mono"
                    style={{ color: 'var(--mineral-ochre-ink)' }}
                  >
                    {pair.origin}→{pair.destination} ={' '}
                    {formatDecimalTrimmed(pair.forwardDistance)}
                  </strong>{' '}
                  vs{' '}
                  <strong
                    className="mono"
                    style={{ color: 'var(--mineral-ochre-ink)' }}
                  >
                    {pair.destination}→{pair.origin} ={' '}
                    {formatDecimalTrimmed(pair.reverseDistance)}
                  </strong>
                </span>
              ))}
              {asymmetricPairs.length > 6
                ? ` (+${asymmetricPairs.length - 6} more)`
                : ''}
              .
            </>
          ) : (
            'All reachable origin-destination pairs are symmetric.'
          )
        ) : (
          'Displayed for operational inspection; HVRP optimization minimizes monetary cost from road distances.'
        )}{' '}
        Active route arcs display their vehicle marker — click a marked cell to
        inspect the leg.
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table className="rv-table rv-matrix-table mono">
          <thead>
            <tr>
              <th>From → To</th>
              {matrix.location_ids.map((id) => (
                <th key={id}>{id}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {matrix.location_ids.map((rowId, rowIndex) => (
              <tr key={rowId}>
                <td>{rowId}</td>
                {matrix.location_ids.map((colId, colIndex) => {
                  const rawCell = activeGrid[rowIndex]?.[colIndex]
                  const isUnreachable = rawCell === null || rawCell === undefined
                  const key = `${rowId}>${colId}`
                  const usedLeg = usedByArc.get(key)
                  const identity = usedLeg
                    ? vehicleIdentityMap[usedLeg.vehicleId]
                    : undefined
                  const isDiagonal = rowIndex === colIndex
                  const isAsymmetric =
                    activeMetric === 'distances' &&
                    !isUnreachable &&
                    asymmetricCellKeys.has(key)
                  const isSelected =
                    usedLeg !== undefined && selection.legId === usedLeg.id

                  const cellClasses = [
                    isDiagonal ? 'is-diag' : '',
                    isUnreachable ? 'is-unreachable' : '',
                    isAsymmetric ? 'is-asym' : '',
                    usedLeg && !isUnreachable ? 'is-used' : '',
                  ]
                    .filter(Boolean)
                    .join(' ')

                  const formattedCell = isUnreachable
                    ? '✕ Unreachable'
                    : activeMetric === 'durations'
                      ? formatDurationMinutes(rawCell, durationUnit)
                      : formatDecimalTrimmed(rawCell)

                  return (
                    <td
                      key={colId}
                      className={cellClasses}
                      title={
                        isUnreachable
                          ? `${rowId} → ${colId}: no routable road path in OSRM`
                          : undefined
                      }
                    >
                      {usedLeg && !isUnreachable ? (
                        <button
                          type="button"
                          className={`rv-matrix-cell-btn ${isSelected ? 'is-selected' : ''}`}
                          onClick={() => onSelectLeg(usedLeg.id)}
                          title={`${usedLeg.vehicleId}: ${rowId} → ${colId} (${formattedCell}${activeMetric === 'distances' ? ` ${distanceUnit}` : ''})`}
                        >
                          {identity ? (
                            <VehicleShapeMark
                              shape={identity.shape}
                              color={identity.color}
                              size={8}
                            />
                          ) : null}
                          <span>{formattedCell}</span>
                        </button>
                      ) : (
                        formattedCell
                      )}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {!isScenarioModified && metadata.isSynthetic ? (
        <div
          className="rv-callout is-info"
          style={{ marginTop: 12, fontSize: 11.5 }}
        >
          <strong>Benchmark metadata ({metadata.benchmarkId}):</strong>{' '}
          {metadata.notes[1]} {metadata.notes[0]}
        </div>
      ) : null}
    </div>
  )
}
