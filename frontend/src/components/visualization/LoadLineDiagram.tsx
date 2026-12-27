import type { RouteResponse } from "../../types/optimization";

const VEHICLE_ROUTE_COLORS = [
  "#5B8CFF", // Cobalt — V1
  "#3FD0D4", // Cyan — V2
  "#8FA8FF", // Soft indigo — V3+
  "#6FE0B8", // Mint teal — V4+
] as const;

function getVehicleRouteColor(index: number): string {
  return VEHICLE_ROUTE_COLORS[index % VEHICLE_ROUTE_COLORS.length] ?? "#5B8CFF";
}

export interface LoadLineDiagramProps {
  readonly routes: readonly RouteResponse[];
  readonly vehicleCapacities?: Readonly<Record<string, string>>;
  readonly distanceUnit?: string;
  readonly capacityUnit?: string;
  readonly selectedVehicleId?: string | null;
  readonly onSelectVehicle?: (vehicleId: string | null) => void;
}

interface ComputedLeg {
  readonly fromLabel: string;
  readonly toLabel: string;
  readonly x1: number;
  readonly x2: number;
  readonly strokeWidth: number;
  readonly legDistanceLabel: string;
  readonly loadOnBoardLabel: string;
}

const SVG_WIDTH = 640;
const SVG_HEIGHT = 68;
const PAD_LEFT = 22;
const PAD_RIGHT = 22;
const LINE_Y = 32;
const MIN_STROKE = 2;
const MAX_STROKE = 16;

function computeRouteLegs(
  route: RouteResponse,
  maxDistance: number,
  vehicleCapacity: number,
  distanceUnit: string,
  capacityUnit: string,
): {
  readonly legs: readonly ComputedLeg[];
  readonly nodes: readonly { x: number; label: string }[];
} {
  const usableWidth = SVG_WIDTH - PAD_LEFT - PAD_RIGHT;
  const scaleX = maxDistance > 0 ? usableWidth / maxDistance : 0;
  const totalRouteLoad = Number(route.total_load);
  const totalRouteDistance = Number(route.total_distance);
  const capDenominator =
    vehicleCapacity > 0 ? vehicleCapacity : Math.max(totalRouteLoad, 1);

  const legs: ComputedLeg[] = [];
  const nodes: { x: number; label: string }[] = [
    { x: PAD_LEFT, label: route.origin_depot_id },
  ];

  let cursorX = PAD_LEFT;
  let remainingLoad = totalRouteLoad;
  let coveredDistance = 0;

  for (const stop of route.stops) {
    const legDist = Number(stop.leg_distance);
    const nextX = cursorX + legDist * scaleX;
    const loadRatio = Math.max(0, Math.min(1, remainingLoad / capDenominator));
    const strokeWidth = MIN_STROKE + loadRatio * (MAX_STROKE - MIN_STROKE);

    legs.push({
      fromLabel: nodes[nodes.length - 1]?.label ?? route.origin_depot_id,
      toLabel: stop.delivery_id,
      x1: cursorX,
      x2: nextX,
      strokeWidth,
      legDistanceLabel: `${stop.leg_distance} ${distanceUnit}`,
      loadOnBoardLabel: `${remainingLoad} ${capacityUnit}`,
    });

    cursorX = nextX;
    coveredDistance += legDist;
    remainingLoad = Math.max(0, remainingLoad - Number(stop.demand));
    nodes.push({ x: cursorX, label: stop.delivery_id });
  }

  if (route.destination_depot_id !== null) {
    const returnDist = Math.max(0, totalRouteDistance - coveredDistance);
    const endX = cursorX + returnDist * scaleX;
    legs.push({
      fromLabel: nodes[nodes.length - 1]?.label ?? route.origin_depot_id,
      toLabel: route.destination_depot_id,
      x1: cursorX,
      x2: endX,
      strokeWidth: MIN_STROKE,
      legDistanceLabel: `${returnDist} ${distanceUnit}`,
      loadOnBoardLabel: `0 ${capacityUnit}`,
    });
    nodes.push({ x: endX, label: route.destination_depot_id });
  }

  return { legs, nodes };
}

/**
 * ReVia's signature Load Line visualization:
 * - Horizontal leg length encodes travel distance to scale (not geographic).
 * - Stroke thickness encodes cargo load still on board along each leg.
 * - Vehicle color remains consistent across routes, tables, and cost breakdowns.
 */
export function LoadLineDiagram({
  routes,
  vehicleCapacities = {},
  distanceUnit = "km",
  capacityUnit = "kg",
  selectedVehicleId = null,
  onSelectVehicle,
}: LoadLineDiagramProps) {
  if (routes.length === 0) {
    return (
      <div className="load-line-frame">
        <div className="load-line-empty">
          <svg
            role="img"
            aria-label="Empty load-line route axis awaiting optimization run"
            viewBox="0 0 640 76"
            className="load-line-svg"
          >
            {/* Reference axis without synthetic operational values */}
            <line
              x1="28"
              y1="38"
              x2="612"
              y2="38"
              stroke="#2A3A55"
              strokeWidth="1.5"
              strokeDasharray="4 4"
            />
            <circle
              cx="28"
              cy="38"
              r="7"
              fill="#0E1624"
              stroke="#93A4BF"
              strokeWidth="2"
            />
            <text
              x="28"
              y="18"
              fill="#93A4BF"
              fontSize="12"
              textAnchor="middle"
            >
              Depot
            </text>
            <text
              x="320"
              y="26"
              fill="#93A4BF"
              fontSize="12"
              textAnchor="middle"
            >
              Awaiting optimization run — proportional vehicle load lines will
              render here
            </text>
            <text
              x="320"
              y="62"
              fill="#6E82A3"
              fontSize="11"
              textAnchor="middle"
            >
              Horizontal span: leg distance to scale · Stroke weight: load still
              on board · Point positions are structural, not geographic
            </text>
            <circle
              cx="612"
              cy="38"
              r="7"
              fill="#0E1624"
              stroke="#93A4BF"
              strokeWidth="2"
            />
            <text
              x="612"
              y="18"
              fill="#93A4BF"
              fontSize="12"
              textAnchor="middle"
            >
              Return
            </text>
          </svg>

          <div className="load-line-legend">
            <div className="load-line-legend__item">
              <span className="load-line-legend__label">
                <span
                  className="vehicle-swatch"
                  style={{ backgroundColor: "#5B8CFF" }}
                  aria-hidden="true"
                />
                Leg length = distance
              </span>
              <span className="load-line-legend__detail">
                Each segment scales linearly to the directed travel matrix
                distance between consecutive stops.
              </span>
            </div>

            <div className="load-line-legend__item">
              <span className="load-line-legend__label">
                <span
                  className="vehicle-swatch"
                  style={{ backgroundColor: "#3FD0D4" }}
                  aria-hidden="true"
                />
                Thickness = load on board
              </span>
              <span className="load-line-legend__detail">
                Stroke narrows after each delivery drop down to a thin return
                leg to the depot.
              </span>
            </div>

            <div className="load-line-legend__item">
              <span className="load-line-legend__label">
                <span
                  className="vehicle-swatch"
                  style={{ backgroundColor: "#F2B84B" }}
                  aria-hidden="true"
                />
                Amber = exception
              </span>
              <span className="load-line-legend__detail">
                Reserved exclusively for unserved optional deliveries and Gate 3
                validation violations.
              </span>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const maxDistance = Math.max(
    ...routes.map((route) => Number(route.total_distance)),
    1,
  );

  return (
    <div className="load-line-frame">
      {routes.map((route, index) => {
        const color = getVehicleRouteColor(index);
        const capacityStr = vehicleCapacities[route.vehicle_id];
        const capacityNum = capacityStr ? Number(capacityStr) : 0;
        const isSelected = selectedVehicleId === route.vehicle_id;
        const { legs, nodes } = computeRouteLegs(
          route,
          maxDistance,
          capacityNum,
          distanceUnit,
          capacityUnit,
        );

        const capacitySummary = capacityStr
          ? `${route.total_load} of ${capacityStr} ${capacityUnit}`
          : `${route.total_load} ${capacityUnit}`;

        return (
          <div
            key={route.vehicle_id}
            className={
              isSelected
                ? "load-line-route load-line-route--selected"
                : "load-line-route"
            }
            onClick={() =>
              onSelectVehicle?.(isSelected ? null : route.vehicle_id)
            }
          >
            <div className="load-line-route__meta">
              <span className="load-line-route__vehicle">
                <span
                  className="vehicle-swatch"
                  style={{ backgroundColor: color }}
                  aria-hidden="true"
                />
                {route.vehicle_id}, {capacitySummary}
              </span>
              <span className="panel__caption mono">
                {route.total_distance} {distanceUnit} ·{" "}
                {route.cost_breakdown.total_cost.currency}{" "}
                {route.cost_breakdown.total_cost.amount}
              </span>
            </div>

            <svg
              role="img"
              aria-label={`${route.vehicle_id}, ${capacitySummary} route, leg length to scale`}
              viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
              className="load-line-svg"
            >
              {legs.map((leg, legIdx) => {
                const midX = (leg.x1 + leg.x2) / 2;
                return (
                  <g key={`${route.vehicle_id}-leg-${legIdx}`}>
                    <line
                      x1={leg.x1}
                      y1={LINE_Y}
                      x2={leg.x2}
                      y2={LINE_Y}
                      stroke={color}
                      strokeWidth={leg.strokeWidth}
                    />
                    <text
                      x={midX}
                      y={60}
                      fill="#93A4BF"
                      fontSize="11.5"
                      textAnchor="middle"
                    >
                      {leg.legDistanceLabel}, {leg.loadOnBoardLabel}
                    </text>
                  </g>
                );
              })}

              {nodes.map((node, nodeIdx) => (
                <g key={`${route.vehicle_id}-node-${nodeIdx}`}>
                  <circle
                    cx={node.x}
                    cy={LINE_Y}
                    r="6.5"
                    fill="#0E1624"
                    stroke="#E6EDF7"
                    strokeWidth="2"
                  />
                  <text
                    x={node.x}
                    y={15}
                    fill="#E6EDF7"
                    fontSize="12"
                    textAnchor="middle"
                  >
                    {node.label}
                  </text>
                </g>
              ))}
            </svg>
          </div>
        );
      })}
    </div>
  );
}
