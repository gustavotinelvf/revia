import type { BackendHealthState } from '../../types/api'
import type { DeckTab, WorkspaceMode } from '../../types/workspace'
import {
  AnalysisIcon,
  BrandMarkIcon,
  LocationPinIcon,
  ManifestIcon,
  MapIcon,
  MatrixIcon,
  ScenarioIcon,
} from './StudioIcons'

export interface StudioSpineProps {
  readonly workspaceMode: WorkspaceMode
  readonly focusMap: boolean
  readonly activeTab: DeckTab
  readonly health: BackendHealthState
  readonly onSelectAnalysis: () => void
  readonly onSelectFocusMap: () => void
  readonly onSelectTab: (tab: DeckTab) => void
  readonly onRefreshHealth: () => void
}

export function StudioSpine({
  workspaceMode,
  focusMap,
  activeTab,
  health,
  onSelectAnalysis,
  onSelectFocusMap,
  onSelectTab,
  onRefreshHealth,
}: StudioSpineProps) {
  const isAnalysisActive = !focusMap && activeTab === 'ribbons'
  const isLocationsActive = !focusMap && activeTab === 'locations'
  const isManifestActive = !focusMap && activeTab === 'manifest'
  const isMatrixActive = !focusMap && activeTab === 'matrix'
  const isScenarioActive = !focusMap && activeTab === 'scenario'

  const apiMark =
    health.status === 'healthy'
      ? '✓'
      : health.status === 'checking'
        ? '…'
        : '✕'

  const apiTitle =
    health.status === 'healthy'
      ? `GET /health OK (${health.latencyMs ?? 1} ms) — click to re-check`
      : health.status === 'checking'
        ? 'Checking GET /health…'
        : `GET /health unreachable: ${health.errorMessage ?? 'API offline'} — click to retry`

  return (
    <nav className="rv-spine" aria-label="Studio navigation">
      <div className="rv-brand" title="ReVia">
        <BrandMarkIcon />
      </div>

      <button
        type="button"
        className="rv-spine-btn"
        aria-label="Analysis — map and deck"
        aria-pressed={isAnalysisActive}
        onClick={onSelectAnalysis}
      >
        <AnalysisIcon />
        <span className="rv-tip">Analysis · map + deck</span>
      </button>

      <button
        type="button"
        className="rv-spine-btn"
        aria-label="Focus map"
        aria-pressed={focusMap}
        onClick={onSelectFocusMap}
      >
        <MapIcon />
        <span className="rv-tip">Focus map · F</span>
      </button>

      <div className="rv-spine-sep" role="separator" />

      {workspaceMode === 'geographic' ? (
        <button
          type="button"
          className="rv-spine-btn"
          aria-label="Locations"
          aria-pressed={isLocationsActive}
          onClick={() => onSelectTab('locations')}
        >
          <LocationPinIcon />
          <span className="rv-tip">Locations</span>
        </button>
      ) : null}

      <button
        type="button"
        className="rv-spine-btn"
        aria-label="Manifest"
        aria-pressed={isManifestActive}
        onClick={() => onSelectTab('manifest')}
      >
        <ManifestIcon />
        <span className="rv-tip">Manifest</span>
      </button>

      <button
        type="button"
        className="rv-spine-btn"
        aria-label="Distance matrix"
        aria-pressed={isMatrixActive}
        onClick={() => onSelectTab('matrix')}
      >
        <MatrixIcon />
        <span className="rv-tip">Distance matrix</span>
      </button>

      <button
        type="button"
        className="rv-spine-btn"
        aria-label="Scenario input"
        aria-pressed={isScenarioActive}
        onClick={() => onSelectTab('scenario')}
      >
        <ScenarioIcon />
        <span className="rv-tip">Scenario input</span>
      </button>

      <button
        type="button"
        className={`rv-spine-api ${health.status === 'unreachable' ? 'is-offline' : ''}`}
        onClick={onRefreshHealth}
        title={apiTitle}
        aria-label={apiTitle}
      >
        <span className="rv-spine-api-mark">{apiMark}</span>
        <span>API</span>
      </button>
    </nav>
  )
}
