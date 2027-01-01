import {
  FIRST_SOLUTION_STRATEGIES,
  LOCAL_SEARCH_STRATEGIES,
  type FirstSolutionStrategy,
  type LocalSearchStrategy,
  type OptimizationRequest,
} from '../../types/optimization'
import type {
  ResultSource,
  VehicleVisualIdentity,
  WorkspaceMode,
} from '../../types/workspace'
import {
  formatDecimalTrimmed,
  type ScenarioTotals,
} from '../../utils/hvrpViewModel'
import { VehicleBadge } from './StudioIcons'

export interface ScenarioInputViewProps {
  readonly workspaceMode?: WorkspaceMode
  readonly scenario: OptimizationRequest
  readonly scenarioTotals: ScenarioTotals
  readonly vehicleIdentityMap: Readonly<Record<string, VehicleVisualIdentity>>
  readonly isScenarioModified: boolean
  readonly resultSource: ResultSource
  readonly onUpdateVehicleField: (
    vehicleId: string,
    field: 'capacity' | 'fixed_cost' | 'variable_cost',
    value: string,
  ) => void
  readonly onUpdateDeliveryDemand: (deliveryId: string, value: string) => void
  readonly onToggleDeliveryMandatory: (deliveryId: string) => void
  readonly onUpdateDeliveryPenalty: (deliveryId: string, amount: string) => void
  readonly onUpdateSolverConfig: (patch: {
    time_limit_seconds?: number
    first_solution_strategy?: FirstSolutionStrategy
    local_search_strategy?: LocalSearchStrategy
  }) => void
  readonly onAddVehicle?: () => void
  readonly onRemoveVehicle?: (vehicleId: string) => void
  readonly onOpenLocations?: () => void
  readonly onLoadReferencePreview: () => void
  readonly onResetToBenchmark: () => void
  readonly onClearResult: () => void
}

export function ScenarioInputView({
  workspaceMode = 'synthetic_benchmark',
  scenario,
  scenarioTotals,
  vehicleIdentityMap,
  isScenarioModified,
  resultSource,
  onUpdateVehicleField,
  onUpdateDeliveryDemand,
  onToggleDeliveryMandatory,
  onUpdateDeliveryPenalty,
  onUpdateSolverConfig,
  onAddVehicle,
  onRemoveVehicle,
  onOpenLocations,
  onLoadReferencePreview,
  onResetToBenchmark,
  onClearResult,
}: ScenarioInputViewProps) {
  const isGeographicMode = workspaceMode === 'geographic'
  const solverConfig = scenario.solver_config

  return (
    <div>
      <div className="rv-scenario-toolbar">
        <div className="rv-note">
          {isGeographicMode ? (
            <>
              Fleet capacities, costs, delivery demands, penalties, and{' '}
              <span className="mono">SolverConfig</span> sent to{' '}
              <span className="mono">POST /api/v1/geographic/optimizations</span>
              . Manage addresses and road snapping in the{' '}
              <strong>Locations</strong> tab.
            </>
          ) : (
            <>
              Live request payload sent to{' '}
              <span className="mono">POST /api/v1/optimizations</span>. Editing
              any value clears stale results so you always inspect honest solver
              output.
            </>
          )}
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {isGeographicMode && onOpenLocations ? (
            <button
              type="button"
              className="rv-ghost-btn"
              onClick={onOpenLocations}
            >
              Manage locations
            </button>
          ) : (
            <button
              type="button"
              className="rv-ghost-btn"
              onClick={onLoadReferencePreview}
            >
              Load hvrp-small-v1 reference preview
            </button>
          )}
          {resultSource !== 'none' ? (
            <button
              type="button"
              className="rv-ghost-btn"
              onClick={onClearResult}
            >
              Clear result
            </button>
          ) : null}
          {isScenarioModified ? (
            <button
              type="button"
              className="rv-ghost-btn"
              onClick={onResetToBenchmark}
            >
              {isGeographicMode ? 'Reset geographic draft' : 'Reset benchmark'}
            </button>
          ) : null}
        </div>
      </div>

      <div className="rv-scenario-grid">
        <div>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: 8,
            }}
          >
            <h3 className="rv-section-label" style={{ margin: 0 }}>
              Fleet · heterogeneous
            </h3>
            {isGeographicMode && onAddVehicle ? (
              <button
                type="button"
                className="rv-ghost-btn"
                style={{ height: 24, fontSize: 11 }}
                onClick={onAddVehicle}
              >
                + Add vehicle
              </button>
            ) : null}
          </div>
          <table className="rv-table">
            <thead>
              <tr>
                <th>Vehicle</th>
                <th>Capacity ({scenarioTotals.capacityUnit})</th>
                <th>Fixed ({scenarioTotals.currency})</th>
                <th>Var / {scenarioTotals.distanceUnit}</th>
                {isGeographicMode && onRemoveVehicle ? <th /> : null}
              </tr>
            </thead>
            <tbody>
              {scenario.vehicles.map((vehicle) => {
                const identity = vehicleIdentityMap[vehicle.vehicle_id]
                return (
                  <tr key={vehicle.vehicle_id}>
                    <td>
                      {identity ? (
                        <VehicleBadge identity={identity} />
                      ) : (
                        <strong className="mono">{vehicle.vehicle_id}</strong>
                      )}
                    </td>
                    <td>
                      <input
                        type="text"
                        inputMode="decimal"
                        aria-label={`${vehicle.vehicle_id} capacity`}
                        className="rv-inline-input"
                        value={vehicle.capacity.value}
                        onChange={(event) =>
                          onUpdateVehicleField(
                            vehicle.vehicle_id,
                            'capacity',
                            event.target.value,
                          )
                        }
                      />
                    </td>
                    <td>
                      <input
                        type="text"
                        inputMode="decimal"
                        aria-label={`${vehicle.vehicle_id} fixed cost`}
                        className="rv-inline-input"
                        value={vehicle.cost_profile.fixed_cost.amount}
                        onChange={(event) =>
                          onUpdateVehicleField(
                            vehicle.vehicle_id,
                            'fixed_cost',
                            event.target.value,
                          )
                        }
                      />
                    </td>
                    <td>
                      <input
                        type="text"
                        inputMode="decimal"
                        aria-label={`${vehicle.vehicle_id} variable cost per distance`}
                        className="rv-inline-input"
                        value={
                          vehicle.cost_profile.variable_cost_per_distance.amount
                        }
                        onChange={(event) =>
                          onUpdateVehicleField(
                            vehicle.vehicle_id,
                            'variable_cost',
                            event.target.value,
                          )
                        }
                      />
                    </td>
                    {isGeographicMode && onRemoveVehicle ? (
                      <td>
                        <button
                          type="button"
                          className="rv-ghost-btn"
                          style={{ height: 24, fontSize: 11, padding: '0 7px' }}
                          disabled={scenario.vehicles.length <= 1}
                          onClick={() => onRemoveVehicle(vehicle.vehicle_id)}
                          title={
                            scenario.vehicles.length <= 1
                              ? 'Keep at least one vehicle in the fleet.'
                              : `Remove vehicle ${vehicle.vehicle_id}`
                          }
                        >
                          Remove
                        </button>
                      </td>
                    ) : null}
                  </tr>
                )
              })}
            </tbody>
          </table>

          <div style={{ marginTop: 14 }}>
            <h3 className="rv-section-label">Depot</h3>
            <div className="rv-note">
              <strong className="mono" style={{ color: 'var(--mineral-ink)' }}>
                {scenario.depot.depot_id}
              </strong>{' '}
              · {scenario.depot.name ?? 'Single depot'} (origin and closed
              return point)
            </div>
          </div>
        </div>

        <div>
          <h3 className="rv-section-label">
            Deliveries ({scenarioTotals.mandatoryCount} mandatory ·{' '}
            {scenarioTotals.optionalCount} optional)
          </h3>
          <table className="rv-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Demand ({scenarioTotals.capacityUnit})</th>
                <th>Policy</th>
                <th>Penalty</th>
              </tr>
            </thead>
            <tbody>
              {scenario.deliveries.map((delivery) => {
                const isMandatory = delivery.is_mandatory !== false
                const penaltyAmount =
                  scenario.penalties?.[delivery.delivery_id]?.amount ?? ''
                return (
                  <tr key={delivery.delivery_id}>
                    <td className="mono">
                      <strong>{delivery.delivery_id}</strong>
                    </td>
                    <td>
                      <input
                        type="text"
                        inputMode="decimal"
                        aria-label={`${delivery.delivery_id} demand`}
                        className="rv-inline-input"
                        value={delivery.demand.value}
                        onChange={(event) =>
                          onUpdateDeliveryDemand(
                            delivery.delivery_id,
                            event.target.value,
                          )
                        }
                      />
                    </td>
                    <td>
                      <button
                        type="button"
                        className="rv-ghost-btn"
                        style={{ height: 26, fontSize: 11 }}
                        onClick={() =>
                          onToggleDeliveryMandatory(delivery.delivery_id)
                        }
                      >
                        {isMandatory ? 'Mandatory' : 'Optional'}
                      </button>
                    </td>
                    <td>
                      {isMandatory ? (
                        <span
                          className="mono"
                          style={{ color: 'var(--mineral-subtle)' }}
                        >
                          —
                        </span>
                      ) : (
                        <input
                          type="text"
                          inputMode="decimal"
                          aria-label={`${delivery.delivery_id} unserved penalty`}
                          className="rv-inline-input"
                          value={penaltyAmount}
                          onChange={(event) =>
                            onUpdateDeliveryPenalty(
                              delivery.delivery_id,
                              event.target.value,
                            )
                          }
                        />
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>

          <div className="rv-ledger-row" style={{ marginTop: 10 }}>
            <span className="rv-ledger-row-label">
              Total demand / total fleet capacity
            </span>
            <strong className="mono">
              {formatDecimalTrimmed(scenarioTotals.totalDemand)} /{' '}
              {formatDecimalTrimmed(scenarioTotals.totalCapacity)}{' '}
              {scenarioTotals.capacityUnit}
            </strong>
          </div>
        </div>
      </div>

      {/* Solver Configuration Bar */}
      <div className="rv-solver-bar">
        <span className="rv-section-label" style={{ margin: 0 }}>
          SolverConfig
        </span>
        <label className="rv-solver-field">
          <span>Time limit (s)</span>
          <input
            type="number"
            min={1}
            max={300}
            className="rv-inline-input"
            style={{ width: 60 }}
            value={solverConfig?.time_limit_seconds ?? 5}
            onChange={(event) => {
              const parsed = Number(event.target.value)
              if (Number.isFinite(parsed) && parsed > 0) {
                onUpdateSolverConfig({ time_limit_seconds: parsed })
              }
            }}
          />
        </label>

        <label className="rv-solver-field">
          <span>First solution</span>
          <select
            className="rv-inline-select"
            value={solverConfig?.first_solution_strategy ?? 'AUTOMATIC'}
            onChange={(event) =>
              onUpdateSolverConfig({
                first_solution_strategy: event.target
                  .value as FirstSolutionStrategy,
              })
            }
          >
            {FIRST_SOLUTION_STRATEGIES.map((strategy) => (
              <option key={strategy} value={strategy}>
                {strategy}
              </option>
            ))}
          </select>
        </label>

        <label className="rv-solver-field">
          <span>Local search</span>
          <select
            className="rv-inline-select"
            value={solverConfig?.local_search_strategy ?? 'AUTOMATIC'}
            onChange={(event) =>
              onUpdateSolverConfig({
                local_search_strategy: event.target
                  .value as LocalSearchStrategy,
              })
            }
          >
            {LOCAL_SEARCH_STRATEGIES.map((strategy) => (
              <option key={strategy} value={strategy}>
                {strategy}
              </option>
            ))}
          </select>
        </label>
      </div>
    </div>
  )
}
