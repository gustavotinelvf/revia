import { Suspense, lazy, useEffect } from 'react'

import { CostGateLedger } from './components/studio/CostGateLedger'
import { DirectedRouteGraph } from './components/studio/DirectedRouteGraph'
import { DistanceMatrixView } from './components/studio/DistanceMatrixView'
import { GeographicLocationsPanel } from './components/studio/GeographicLocationsPanel'
import { HorizonOverlays } from './components/studio/HorizonOverlays'
import { ManifestView } from './components/studio/ManifestView'
import { MobileDriverView } from './components/studio/MobileDriverView'
import { RouteRibbonsView } from './components/studio/RouteRibbonsView'
import { ScenarioInputView } from './components/studio/ScenarioInputView'
import { StudioSpine } from './components/studio/StudioSpine'
import { useBackendHealth } from './hooks/useBackendHealth'
import { useOptimizationWorkspace } from './hooks/useOptimizationWorkspace'
import type { DeckTab } from './types/workspace'

const LazyGeographicRouteMap = lazy(
  () => import('./components/studio/GeographicRouteMap'),
)

export function App() {
  const { health, refresh: refreshHealth } = useBackendHealth()
  const ws = useOptimizationWorkspace()

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT')
      ) {
        return
      }
      if (event.metaKey || event.ctrlKey || event.altKey) {
        return
      }

      const key = event.key.toLowerCase()
      if (key === 'f') {
        ws.setFocusMap((previous) => !previous)
      } else if (key === 'o') {
        if (
          health.status !== 'unreachable' &&
          ws.runPhase !== 'running' &&
          ws.canOptimize
        ) {
          void ws.executeOptimization()
        }
      } else if (key === '0') {
        ws.selectVehicleFilter(null)
      } else if (key === 'escape') {
        ws.clearSelection()
      } else if (/^[1-9]$/.test(key)) {
        const index = Number(key) - 1
        const vehicle = ws.scenario.vehicles[index]
        if (vehicle) {
          ws.selectVehicleFilter(vehicle.vehicle_id)
        }
      }
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [health.status, ws])

  const matrixDimension = ws.activeMatrix?.location_ids.length ?? null

  const deckTabs: readonly {
    readonly id: DeckTab
    readonly label: string
    readonly count: string | number | null
  }[] = [
    {
      id: 'ribbons',
      label: 'Route ribbons',
      count: ws.routes.length > 0 ? ws.routes.length : null,
    },
    ...(ws.isGeographicMode
      ? [
          {
            id: 'locations' as const,
            label: 'Locations',
            count: `${ws.geographic.readiness.snappedCount}/${ws.geographic.readiness.totalLocations}`,
          },
        ]
      : []),
    {
      id: 'manifest',
      label: 'Manifest',
      count: ws.scenario.deliveries.length,
    },
    {
      id: 'matrix',
      label: 'Distance matrix',
      count:
        matrixDimension !== null
          ? `${matrixDimension}×${matrixDimension}`
          : '—',
    },
    {
      id: 'scenario',
      label: 'Scenario input',
      count: null,
    },
  ]

  return (
    <>
      {/* Desktop & Tablet: ReVia Planning Studio (Terreno · Corredor · Caderno) */}
      <div className="rv-planning">
        <StudioSpine
          workspaceMode={ws.workspaceMode}
          focusMap={ws.focusMap}
          activeTab={ws.activeTab}
          health={health}
          onSelectAnalysis={() => {
            ws.setFocusMap(false)
            ws.setActiveTab('ribbons')
          }}
          onSelectFocusMap={() => ws.setFocusMap(true)}
          onSelectTab={(tab) => {
            ws.setFocusMap(false)
            ws.setActiveTab(tab)
          }}
          onRefreshHealth={refreshHealth}
        />

        <div className={`rv-canvas ${ws.focusMap ? 'is-focus' : ''}`}>
          {/* Upper Panoramic Horizon */}
          <section
            className="rv-horizon"
            aria-label={
              ws.isGeographicMode
                ? 'Geographic route map'
                : 'Directed route map'
            }
          >
            {ws.isGeographicMode ? (
              <Suspense
                fallback={
                  <div className="rv-geo-map-loading" role="status">
                    Loading interactive map…
                  </div>
                }
              >
                <LazyGeographicRouteMap
                  scenario={ws.scenario}
                  response={ws.response}
                  enrichment={ws.enrichment}
                  routes={ws.routes}
                  locations={ws.geographic.orderedLocations}
                  nodePositions={ws.nodePositions}
                  selection={ws.selection}
                  focusMap={ws.focusMap}
                  runPhase={ws.runPhase}
                  animateRoutes={ws.animateRoutes}
                  onSelectNode={ws.selectNode}
                  onSelectVehicle={ws.selectVehicleFilter}
                  onSelectLeg={(legId) => ws.selectLeg(legId, null)}
                  onRepositionLocation={ws.geographic.repositionLocationFromMap}
                />
              </Suspense>
            ) : (
              <DirectedRouteGraph
                scenario={ws.scenario}
                response={ws.response}
                routes={ws.routes}
                nodePositions={ws.nodePositions}
                selection={ws.selection}
                focusMap={ws.focusMap}
                runPhase={ws.runPhase}
                animateRoutes={ws.animateRoutes}
                onSelectNode={ws.selectNode}
                onSelectLeg={(legId) => ws.selectLeg(legId, null)}
              />
            )}

            <HorizonOverlays
              workspaceMode={ws.workspaceMode}
              activeTab={ws.activeTab}
              focusMap={ws.focusMap}
              scenarioId={ws.metadata.benchmarkId}
              isScenarioModified={ws.isScenarioModified}
              scenario={ws.scenario}
              scenarioTotals={ws.scenarioTotals}
              response={ws.response}
              resultSource={ws.resultSource}
              runPhase={ws.runPhase}
              executionError={ws.executionError}
              health={health}
              routes={ws.routes}
              allLegs={ws.allLegs}
              selection={ws.selection}
              canOptimize={ws.canOptimize}
              optimizeDisabledReason={ws.optimizeDisabledReason}
              geographicReadiness={
                ws.isGeographicMode ? ws.geographic.readiness : undefined
              }
              geographicLocations={
                ws.isGeographicMode ? ws.geographic.draft.locations : undefined
              }
              onSwitchWorkspaceMode={ws.switchWorkspaceMode}
              onOpenScenario={() => {
                ws.setFocusMap(false)
                ws.setActiveTab('scenario')
              }}
              onOpenLocations={() => {
                ws.setFocusMap(false)
                ws.setActiveTab('locations')
              }}
              onOpenAnalysis={() => {
                ws.setFocusMap(false)
              }}
              onOptimize={() => void ws.executeOptimization()}
              onSelectVehicle={ws.selectVehicleFilter}
              onLoadReferencePreview={ws.loadReferencePreview}
            />
          </section>

          {/* Lower Corredor Analysis Deck */}
          <section className="rv-deck" aria-label="Analysis deck">
            <div className="rv-deck-head">
              <div className="rv-tabs" role="tablist" aria-label="Deck views">
                {deckTabs.map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    className="rv-tab"
                    aria-selected={ws.activeTab === tab.id}
                    onClick={() => ws.setActiveTab(tab.id)}
                  >
                    <span>{tab.label}</span>
                    {tab.count !== null ? (
                      <span className="rv-tab-count">{tab.count}</span>
                    ) : null}
                  </button>
                ))}
              </div>

              <div className="rv-deck-tools">
                <span className="rv-hint">
                  {[
                    ...(ws.routes.length > 0 && ws.scenario.vehicles.length > 0
                      ? [
                          `${ws.scenario.vehicles
                            .slice(0, 9)
                            .map((_, index) => String(index + 1))
                            .join(' ')} 0 filter`,
                        ]
                      : []),
                    ...(ws.canOptimize && health.status !== 'unreachable'
                      ? ['O optimize']
                      : []),
                    'F focus',
                  ].join(' · ')}
                </span>
                <button
                  type="button"
                  className="rv-ghost-btn"
                  onClick={() => ws.setFocusMap(true)}
                >
                  Focus map <span aria-hidden="true">⌄</span>
                </button>
              </div>
            </div>

            <div className="rv-deck-body">
              <div className="rv-deck-main" role="tabpanel">
                {ws.activeTab === 'ribbons' ? (
                  <RouteRibbonsView
                    scenario={ws.scenario}
                    response={ws.response}
                    routes={ws.routes}
                    vehicleIdentityMap={ws.vehicleIdentityMap}
                    selection={ws.selection}
                    runPhase={ws.runPhase}
                    executionError={ws.executionError}
                    onSelectLeg={(legId) => ws.selectLeg(legId, null)}
                    onSelectNode={ws.selectNode}
                  />
                ) : null}

                {ws.activeTab === 'locations' && ws.isGeographicMode ? (
                  <GeographicLocationsPanel
                    locations={ws.geographic.orderedLocations}
                    readiness={ws.geographic.readiness}
                    matrixState={ws.geographic.matrixState}
                    selection={ws.selection}
                    health={health}
                    onSelectNode={ws.selectNode}
                    onUpdateAddressQuery={ws.geographic.updateAddressQuery}
                    onSearchAddress={(locationId) =>
                      void ws.geographic.searchLocationAddress(locationId)
                    }
                    onConfirmCandidate={ws.geographic.confirmGeocodeCandidate}
                    onUpdateManualCoordinate={
                      ws.geographic.updateManualCoordinateInput
                    }
                    onConfirmManualCoordinates={
                      ws.geographic.confirmManualCoordinates
                    }
                    onResnapLocation={ws.geographic.resnapLocation}
                    onAddDelivery={ws.geographic.addDelivery}
                    onRemoveDelivery={ws.geographic.removeDelivery}
                    onBuildMatrix={() => void ws.geographic.buildMatrix()}
                    onResetDraft={ws.geographic.resetDraft}
                  />
                ) : null}

                {ws.activeTab === 'manifest' ? (
                  <ManifestView
                    scenario={ws.scenario}
                    scenarioTotals={ws.scenarioTotals}
                    response={ws.response}
                    routes={ws.routes}
                    selection={ws.selection}
                    expandedVehicles={ws.expandedVehicles}
                    onToggleVehicle={ws.toggleVehicleExpanded}
                    onSelectLeg={ws.selectLeg}
                    onSelectNode={ws.selectNode}
                  />
                ) : null}

                {ws.activeTab === 'matrix' ? (
                  <DistanceMatrixView
                    workspaceMode={ws.workspaceMode}
                    matrix={ws.activeMatrix}
                    geographicMatrix={
                      ws.isGeographicMode
                        ? ws.geographic.matrixState.matrix
                        : null
                    }
                    matrixPhase={ws.geographic.matrixState.phase}
                    matrixIsStale={ws.geographic.matrixState.isStale}
                    matrixError={ws.geographic.matrixState.error}
                    isMatrixReady={ws.geographic.readiness.isMatrixReady}
                    health={health}
                    asymmetricPairs={ws.asymmetricPairs}
                    allLegs={ws.allLegs}
                    vehicleIdentityMap={ws.vehicleIdentityMap}
                    selection={ws.selection}
                    metadata={ws.metadata}
                    isScenarioModified={ws.isScenarioModified}
                    onSelectLeg={(legId) => ws.selectLeg(legId, null)}
                    onBuildGeographicMatrix={() =>
                      void ws.geographic.buildMatrix()
                    }
                    onOpenLocations={() => ws.setActiveTab('locations')}
                  />
                ) : null}

                {ws.activeTab === 'scenario' ? (
                  <ScenarioInputView
                    workspaceMode={ws.workspaceMode}
                    scenario={ws.scenario}
                    scenarioTotals={ws.scenarioTotals}
                    vehicleIdentityMap={ws.vehicleIdentityMap}
                    isScenarioModified={ws.isScenarioModified}
                    resultSource={ws.resultSource}
                    onUpdateVehicleField={ws.updateVehicleField}
                    onUpdateDeliveryDemand={ws.updateDeliveryDemand}
                    onToggleDeliveryMandatory={ws.toggleDeliveryMandatory}
                    onUpdateDeliveryPenalty={ws.updateDeliveryPenalty}
                    onUpdateSolverConfig={ws.updateSolverConfig}
                    onAddVehicle={
                      ws.isGeographicMode ? ws.geographic.addVehicle : undefined
                    }
                    onRemoveVehicle={
                      ws.isGeographicMode
                        ? ws.geographic.removeVehicle
                        : undefined
                    }
                    onOpenLocations={
                      ws.isGeographicMode
                        ? () => ws.setActiveTab('locations')
                        : undefined
                    }
                    onLoadReferencePreview={ws.loadReferencePreview}
                    onResetToBenchmark={ws.resetToBenchmark}
                    onClearResult={ws.clearResult}
                  />
                ) : null}
              </div>

              <aside
                className="rv-ledger"
                aria-label="Operational cost and solution validation ledger"
              >
                <CostGateLedger
                  workspaceMode={ws.workspaceMode}
                  response={ws.response}
                  enrichment={ws.enrichment}
                  routes={ws.routes}
                  resultSource={ws.resultSource}
                  runPhase={ws.runPhase}
                  executionError={ws.executionError}
                  health={health}
                  lastLatencyMs={ws.lastLatencyMs}
                  geographicReadiness={
                    ws.isGeographicMode ? ws.geographic.readiness : undefined
                  }
                  geographicMatrixState={
                    ws.isGeographicMode ? ws.geographic.matrixState : undefined
                  }
                  onRefreshHealth={refreshHealth}
                />
              </aside>
            </div>
          </section>
        </div>
      </div>

      {/* Mobile (< 768px): ReVia Driver dedicated interface */}
      <MobileDriverView
        scenarioId={ws.metadata.benchmarkId}
        scenario={ws.scenario}
        scenarioTotals={ws.scenarioTotals}
        response={ws.response}
        routes={ws.routes}
        vehicleIdentityMap={ws.vehicleIdentityMap}
        nodePositions={ws.nodePositions}
        resultSource={ws.resultSource}
        runPhase={ws.runPhase}
        executionError={ws.executionError}
        health={health}
        activeTab={ws.mobileTab}
        activeVehicleId={ws.mobileVehicleId}
        onSelectTab={ws.setMobileTab}
        onSelectVehicle={ws.setMobileVehicleId}
        onOptimize={() => void ws.executeOptimization()}
        onLoadReferencePreview={ws.loadReferencePreview}
        onRefreshHealth={refreshHealth}
      />
    </>
  )
}

export default App
