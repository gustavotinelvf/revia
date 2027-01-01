import type { FormEvent } from 'react'

import type { BackendHealthState } from '../../types/api'
import type {
  GeographicLocationRecord,
  GeographicMatrixState,
  GeographicReadinessReport,
  StudioSelection,
} from '../../types/workspace'
import { formatCoordinatePair } from '../../utils/geographicViewModel'
import { formatDecimalTrimmed } from '../../utils/hvrpViewModel'

export interface GeographicLocationsPanelProps {
  readonly locations: readonly GeographicLocationRecord[]
  readonly readiness: GeographicReadinessReport
  readonly matrixState: GeographicMatrixState
  readonly selection: StudioSelection
  readonly health: BackendHealthState
  readonly onSelectNode: (nodeId: string) => void
  readonly onUpdateAddressQuery: (locationId: string, query: string) => void
  readonly onSearchAddress: (locationId: string) => void
  readonly onConfirmCandidate: (
    locationId: string,
    candidateIndex: number,
  ) => void
  readonly onUpdateManualCoordinate: (
    locationId: string,
    field: 'manualLatitude' | 'manualLongitude',
    value: string,
  ) => void
  readonly onConfirmManualCoordinates: (locationId: string) => void
  readonly onResnapLocation: (locationId: string) => void
  readonly onAddDelivery: () => void
  readonly onRemoveDelivery: (deliveryId: string) => void
  readonly onBuildMatrix: () => void
  readonly onResetDraft: () => void
}

function renderLocationStatusBadge(record: GeographicLocationRecord) {
  if (record.snapPhase === 'snapping') {
    return <span className="rv-state is-neutral rv-breathe">— Snapping…</span>
  }
  if (record.snapPhase === 'error') {
    return <span className="rv-state is-crit">✕ Snap failed</span>
  }
  if (record.isConfirmed && record.snapPhase === 'snapped') {
    if (record.hasDistanceWarning) {
      return <span className="rv-state is-attn">▲ Snapped (&gt; 500 m)</span>
    }
    return <span className="rv-state is-ok">✓ Snapped</span>
  }
  if (record.geocodePhase === 'searching') {
    return <span className="rv-state is-neutral rv-breathe">— Searching…</span>
  }
  if (
    record.geocodePhase === 'results' &&
    record.geocodeCandidates.length > 0
  ) {
    return <span className="rv-state is-attn">▲ Review candidates</span>
  }
  return <span className="rv-state is-neutral">— Pending confirmation</span>
}

export function GeographicLocationsPanel({
  locations,
  readiness,
  matrixState,
  selection,
  health,
  onSelectNode,
  onUpdateAddressQuery,
  onSearchAddress,
  onConfirmCandidate,
  onUpdateManualCoordinate,
  onConfirmManualCoordinates,
  onResnapLocation,
  onAddDelivery,
  onRemoveDelivery,
  onBuildMatrix,
  onResetDraft,
}: GeographicLocationsPanelProps) {
  const isOffline = health.status === 'unreachable'
  const isMatrixLoading = matrixState.phase === 'loading'
  const deliveryCount = locations.filter((loc) => loc.kind === 'delivery').length

  return (
    <div className="rv-geo-locations">
      <div className="rv-geo-sticky-bar">
        <div className="rv-geo-sticky-left">
          <div className="rv-geo-readiness-stats mono">
            <span>
              Confirmed:{' '}
              <strong>
                {readiness.confirmedCount}/{readiness.totalLocations}
              </strong>
            </span>
            <span>·</span>
            <span>
              Road-snapped:{' '}
              <strong>
                {readiness.snappedCount}/{readiness.totalLocations}
              </strong>
            </span>
            {matrixState.matrix ? (
              <>
                <span>·</span>
                <span>
                  Road matrix:{' '}
                  <strong>
                    {matrixState.matrix.is_routable
                      ? matrixState.isStale
                        ? 'Outdated'
                        : 'Routable'
                      : `${matrixState.matrix.unreachable_pairs.length} unreachable`}
                  </strong>
                </span>
              </>
            ) : null}
          </div>
          {readiness.isOptimizationReady ? (
            <span className="rv-state is-ok">✓ Ready to optimize</span>
          ) : (
            <span className="rv-state is-attn">
              ▲{' '}
              {readiness.pendingLocationIds.length > 0
                ? `${readiness.pendingLocationIds.length} pending`
                : 'Blocked'}
            </span>
          )}
        </div>

        <div className="rv-geo-sticky-actions">
          <button
            type="button"
            className="rv-ghost-btn"
            onClick={onAddDelivery}
          >
            + Add delivery
          </button>
          <button
            type="button"
            className="rv-ghost-btn"
            disabled={isOffline || isMatrixLoading || !readiness.isMatrixReady}
            onClick={onBuildMatrix}
            title={
              !readiness.isMatrixReady
                ? 'Confirm and road-snap all locations before building the road distance matrix.'
                : 'Calculate directed road distances and travel times (POST /api/v1/geographic/matrix)'
            }
          >
            {isMatrixLoading
              ? 'Building road matrix…'
              : matrixState.matrix
                ? 'Refresh road matrix'
                : 'Build road matrix'}
          </button>
          <button
            type="button"
            className="rv-ghost-btn"
            onClick={onResetDraft}
          >
            Reset draft
          </button>
        </div>
      </div>

      {!readiness.isOptimizationReady ? (
        <div className="rv-geo-inline-guide">
          Confirm each location by selecting an address match or entering
          coordinates. Matrices and optimization use{' '}
          <strong>road-snapped points exclusively</strong>.
        </div>
      ) : null}

      {matrixState.error ? (
        <div className="rv-callout is-crit" style={{ marginBottom: 10 }}>
          <div className="mono" style={{ fontWeight: 700, fontSize: 10.5 }}>
            {matrixState.error.code}
          </div>
          <div>{matrixState.error.message}</div>
        </div>
      ) : null}

      <div className="rv-geo-loc-list">
        {locations.map((record) => {
          const isSelected = selection.nodeId === record.locationId
          const isSearching = record.geocodePhase === 'searching'
          const isSnapping = record.snapPhase === 'snapping'

          const handleSearchSubmit = (event: FormEvent<HTMLFormElement>) => {
            event.preventDefault()
            if (!isOffline && !isSearching) {
              onSearchAddress(record.locationId)
            }
          }

          const handleManualSubmit = (event: FormEvent<HTMLFormElement>) => {
            event.preventDefault()
            if (!isOffline && !isSnapping) {
              onConfirmManualCoordinates(record.locationId)
            }
          }

          return (
            <section
              key={record.locationId}
              className={`rv-geo-loc-item ${isSelected ? 'is-selected' : ''}`}
              aria-label={`${record.label} geographic configuration`}
            >
              <div className="rv-geo-loc-head">
                <button
                  type="button"
                  className="rv-geo-loc-title-btn"
                  onClick={() => onSelectNode(record.locationId)}
                >
                  <span
                    className={`rv-geo-id-badge ${record.kind === 'depot' ? 'is-depot' : ''}`}
                  >
                    {record.locationId}
                  </span>
                  <span className="rv-geo-loc-name">{record.label}</span>
                  <span className="rv-geo-kind-label">
                    {record.kind === 'depot' ? 'Single depot' : 'Delivery'}
                  </span>
                </button>

                <div className="rv-geo-loc-actions">
                  {renderLocationStatusBadge(record)}
                  {record.isConfirmed && record.originalCoordinate ? (
                    <button
                      type="button"
                      className="rv-ghost-btn"
                      disabled={isOffline || isSnapping}
                      onClick={() => onResnapLocation(record.locationId)}
                      title="Re-run nearest-road snapping from the confirmed original coordinate"
                    >
                      Re-snap
                    </button>
                  ) : null}
                  {record.kind === 'delivery' ? (
                    <button
                      type="button"
                      className="rv-btn-subtle-danger"
                      disabled={deliveryCount <= 1}
                      onClick={() => onRemoveDelivery(record.locationId)}
                      title={
                        deliveryCount <= 1
                          ? 'Keep at least one delivery in the scenario.'
                          : `Remove ${record.label}`
                      }
                    >
                      Remove
                    </button>
                  ) : null}
                </div>
              </div>

              <div className="rv-geo-loc-forms">
                {/* Address Geocoding Search */}
                <form
                  className="rv-geo-search-form"
                  onSubmit={handleSearchSubmit}
                >
                  <label
                    className="rv-geo-field-label"
                    title="Search addresses via configured geocoding provider"
                  >
                    <span>Address search</span>
                    <div className="rv-geo-inline-row">
                      <input
                        type="text"
                        className="rv-geo-text-input"
                        placeholder="Street, number, city (avoid personal names)…"
                        value={record.addressQuery}
                        onChange={(event) =>
                          onUpdateAddressQuery(
                            record.locationId,
                            event.target.value,
                          )
                        }
                      />
                      <button
                        type="submit"
                        className="rv-ghost-btn rv-btn-accent"
                        disabled={
                          isOffline ||
                          isSearching ||
                          record.addressQuery.trim().length === 0
                        }
                      >
                        {isSearching ? 'Searching…' : 'Search'}
                      </button>
                    </div>
                  </label>
                </form>

                {/* Manual Coordinate Entry */}
                <form
                  className="rv-geo-manual-form"
                  onSubmit={handleManualSubmit}
                >
                  <div
                    className="rv-geo-field-label"
                    title="Decimal WGS84 latitude and longitude coordinates"
                  >
                    <span>Manual coordinates (lat, lon)</span>
                    <div className="rv-geo-inline-row">
                      <input
                        type="text"
                        inputMode="decimal"
                        aria-label={`${record.label} latitude`}
                        className="rv-geo-coord-input mono"
                        placeholder="Latitude"
                        value={record.manualLatitude}
                        onChange={(event) =>
                          onUpdateManualCoordinate(
                            record.locationId,
                            'manualLatitude',
                            event.target.value,
                          )
                        }
                      />
                      <input
                        type="text"
                        inputMode="decimal"
                        aria-label={`${record.label} longitude`}
                        className="rv-geo-coord-input mono"
                        placeholder="Longitude"
                        value={record.manualLongitude}
                        onChange={(event) =>
                          onUpdateManualCoordinate(
                            record.locationId,
                            'manualLongitude',
                            event.target.value,
                          )
                        }
                      />
                      <button
                        type="submit"
                        className="rv-ghost-btn rv-btn-accent"
                        disabled={
                          isOffline ||
                          isSnapping ||
                          record.manualLatitude.trim().length === 0 ||
                          record.manualLongitude.trim().length === 0
                        }
                      >
                        Confirm &amp; snap
                      </button>
                    </div>
                  </div>
                </form>
              </div>

              {/* Geocoding Error */}
              {record.geocodeError ? (
                <div className="rv-callout is-crit" style={{ marginTop: 8 }}>
                  <strong>Address search unavailable:</strong>{' '}
                  {record.geocodeError}
                </div>
              ) : null}

              {/* Geocoding Candidate Review (Human Confirmation Always Mandatory) */}
              {record.geocodePhase === 'results' ? (
                <div className="rv-geo-candidates">
                  <div className="rv-geo-candidates-head">
                    <span className="rv-section-label" style={{ margin: 0 }}>
                      Address matches ·{' '}
                      <strong className="mono">{record.geocodeStatus}</strong>
                    </span>
                    <span className="rv-note" style={{ fontSize: 11 }}>
                      Human confirmation required before snapping
                    </span>
                  </div>

                  {record.geocodeWarnings.map((warning) => (
                    <div
                      key={`${record.locationId}-gw-${warning.code}`}
                      className="rv-geo-warning-line"
                    >
                      <span className="mono">{warning.code}</span>:{' '}
                      {warning.message}
                    </div>
                  ))}

                  {record.geocodeCandidates.length === 0 ? (
                    <div className="rv-note" style={{ marginTop: 4 }}>
                      No matches found for this address. Refine the query or
                      enter manual coordinates above.
                    </div>
                  ) : (
                    <div className="rv-geo-candidate-list">
                      {record.geocodeCandidates.map((candidate, index) => {
                        const isChosen =
                          record.confirmationSource === 'geocoder_candidate' &&
                          record.selectedCandidateIndex === index
                        return (
                          <div
                            key={`${record.locationId}-cand-${index}`}
                            className={`rv-geo-candidate-row ${isChosen ? 'is-chosen' : ''}`}
                          >
                            <div className="rv-geo-candidate-main">
                              <div className="rv-geo-candidate-addr">
                                {candidate.formatted_address}
                              </div>
                              <div className="rv-geo-candidate-meta mono">
                                <span>
                                  {formatCoordinatePair(candidate.coordinate)}
                                </span>
                                {candidate.result_type ? (
                                  <span>type: {candidate.result_type}</span>
                                ) : null}
                                {candidate.match_type ? (
                                  <span>match: {candidate.match_type}</span>
                                ) : null}
                                {candidate.confidence !== null ? (
                                  <span>conf: {candidate.confidence}</span>
                                ) : null}
                              </div>
                            </div>
                            <button
                              type="button"
                              className="rv-ghost-btn rv-btn-accent"
                              disabled={isOffline || isSnapping}
                              onClick={() =>
                                onConfirmCandidate(record.locationId, index)
                              }
                            >
                              {isChosen ? 'Confirmed' : 'Confirm match'}
                            </button>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>
              ) : null}

              {/* Snap Error */}
              {record.snapError ? (
                <div className="rv-callout is-crit" style={{ marginTop: 8 }}>
                  <strong>Road snapping error:</strong> {record.snapError}
                </div>
              ) : null}

              {/* Original vs Snapped Coordinate Summary */}
              {record.isConfirmed ? (
                <div className="rv-geo-coords-summary">
                  <div className="rv-geo-coord-col">
                    <span className="rv-section-label" style={{ margin: 0 }}>
                      Original (
                      {record.confirmationSource === 'geocoder_candidate'
                        ? 'Address match'
                        : record.confirmationSource === 'map_pin_drag'
                          ? 'Map pin'
                          : 'Manual'}
                      )
                    </span>
                    <div className="mono" style={{ fontSize: 11.5 }}>
                      {formatCoordinatePair(record.originalCoordinate)}
                    </div>
                    {record.formattedAddress ? (
                      <div
                        className="rv-note"
                        style={{ fontSize: 11, marginTop: 2 }}
                      >
                        {record.formattedAddress}
                      </div>
                    ) : null}
                  </div>

                  <div className="rv-geo-coord-col">
                    <span
                      className="rv-section-label"
                      style={{ margin: 0 }}
                      title="Nearest routable road segment returned by OSRM"
                    >
                      Road-snapped point
                    </span>
                    <div className="mono" style={{ fontSize: 11.5 }}>
                      {record.snappedCoordinate
                        ? formatCoordinatePair(record.snappedCoordinate)
                        : record.snapPhase === 'snapping'
                          ? 'Snapping to nearest road…'
                          : 'Not snapped'}
                    </div>
                    {record.snapPhase === 'snapped' ? (
                      <div
                        className="rv-note mono"
                        style={{ fontSize: 11, marginTop: 2 }}
                      >
                        {record.roadName ?? 'Unnamed road segment'} ·{' '}
                        {record.snapDistanceMeters !== null
                          ? `${formatDecimalTrimmed(record.snapDistanceMeters)} m offset`
                          : 'offset n/a'}
                      </div>
                    ) : null}
                  </div>
                </div>
              ) : null}

              {/* Snap Advisory Warnings (> 500 m, etc.) */}
              {record.snapWarnings.length > 0 ? (
                <div className="rv-geo-warning-box">
                  {record.snapWarnings.map((warning) => (
                    <div
                      key={`${record.locationId}-sw-${warning.code}`}
                      className="rv-geo-warning-line"
                    >
                      <strong>▲ {warning.code}:</strong> {warning.message}
                    </div>
                  ))}
                </div>
              ) : null}
            </section>
          )
        })}
      </div>
    </div>
  )
}
