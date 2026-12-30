import { useMemo } from "react";

import type { TravelMatrixRequest } from "../../types/optimization";
import type {
  AsymmetricPairInfo,
  BenchmarkMetadata,
  RouteLegViewModel,
  StudioSelection,
  VehicleVisualIdentity,
} from "../../types/workspace";
import { formatDecimalTrimmed } from "../../utils/hvrpViewModel";
import { VehicleShapeMark } from "./StudioIcons";

export interface DistanceMatrixViewProps {
  readonly matrix: TravelMatrixRequest;
  readonly asymmetricPairs: readonly AsymmetricPairInfo[];
  readonly allLegs: readonly RouteLegViewModel[];
  readonly vehicleIdentityMap: Readonly<Record<string, VehicleVisualIdentity>>;
  readonly selection: StudioSelection;
  readonly metadata: BenchmarkMetadata;
  readonly isScenarioModified: boolean;
  readonly onSelectLeg: (legId: string) => void;
}

export function DistanceMatrixView({
  matrix,
  asymmetricPairs,
  allLegs,
  vehicleIdentityMap,
  selection,
  metadata,
  isScenarioModified,
  onSelectLeg,
}: DistanceMatrixViewProps) {
  const usedByArc = useMemo(() => {
    const map = new Map<string, RouteLegViewModel>();
    allLegs.forEach((leg) => {
      map.set(`${leg.from}>${leg.to}`, leg);
    });
    return map;
  }, [allLegs]);

  const asymmetricCellKeys = useMemo(() => {
    const set = new Set<string>();
    asymmetricPairs.forEach((pair) => {
      set.add(`${pair.origin}>${pair.destination}`);
      set.add(`${pair.destination}>${pair.origin}`);
    });
    return set;
  }, [asymmetricPairs]);

  const distanceUnit = matrix.distance_unit ?? "km";

  return (
    <div>
      <div className="rv-note" style={{ marginBottom: 10 }}>
        Directed distance matrix ({distanceUnit}), row → column.{" "}
        {asymmetricPairs.length > 0 ? (
          <>
            Asymmetric pairs:{" "}
            {asymmetricPairs.map((pair, idx) => (
              <span key={`${pair.origin}-${pair.destination}`}>
                {idx > 0 ? "; " : ""}
                <strong
                  className="mono"
                  style={{ color: "var(--mineral-ochre-ink)" }}
                >
                  {pair.origin}→{pair.destination} ={" "}
                  {formatDecimalTrimmed(pair.forwardDistance)}
                </strong>{" "}
                vs{" "}
                <strong
                  className="mono"
                  style={{ color: "var(--mineral-ochre-ink)" }}
                >
                  {pair.destination}→{pair.origin} ={" "}
                  {formatDecimalTrimmed(pair.reverseDistance)}
                </strong>
              </span>
            ))}
            .
          </>
        ) : (
          "All origin-destination pairs are symmetric."
        )}{" "}
        Active route arcs display their vehicle marker — click a marked cell to
        inspect the leg.
      </div>

      <div style={{ overflowX: "auto" }}>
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
                  const value = matrix.distances[rowIndex]?.[colIndex] ?? "0";
                  const key = `${rowId}>${colId}`;
                  const usedLeg = usedByArc.get(key);
                  const identity = usedLeg
                    ? vehicleIdentityMap[usedLeg.vehicleId]
                    : undefined;
                  const isDiagonal = rowIndex === colIndex;
                  const isAsymmetric = asymmetricCellKeys.has(key);
                  const isSelected =
                    usedLeg !== undefined && selection.legId === usedLeg.id;

                  const cellClasses = [
                    isDiagonal ? "is-diag" : "",
                    isAsymmetric ? "is-asym" : "",
                    usedLeg ? "is-used" : "",
                  ]
                    .filter(Boolean)
                    .join(" ");

                  return (
                    <td key={colId} className={cellClasses}>
                      {usedLeg ? (
                        <button
                          type="button"
                          className={`rv-matrix-cell-btn ${isSelected ? "is-selected" : ""}`}
                          onClick={() => onSelectLeg(usedLeg.id)}
                          title={`${usedLeg.vehicleId}: ${rowId} → ${colId} (${formatDecimalTrimmed(value)} ${distanceUnit})`}
                        >
                          {identity ? (
                            <VehicleShapeMark
                              shape={identity.shape}
                              color={identity.color}
                              size={8}
                            />
                          ) : null}
                          <span>{formatDecimalTrimmed(value)}</span>
                        </button>
                      ) : (
                        formatDecimalTrimmed(value)
                      )}
                    </td>
                  );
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
          <strong>Benchmark metadata ({metadata.benchmarkId}):</strong>{" "}
          {metadata.notes[1]} {metadata.notes[0]}
        </div>
      ) : null}
    </div>
  );
}
