import { useEffect, useId, useMemo, useRef, useState } from "react";

import type {
  OptimizationRequest,
  OptimizationResponse,
} from "../../types/optimization";
import type {
  NormalizedNodePosition,
  OptimizationRunPhase,
  RouteViewModel,
  StudioSelection,
} from "../../types/workspace";
import { formatDecimalTrimmed } from "../../utils/hvrpViewModel";

export interface DirectedRouteGraphProps {
  readonly scenario: OptimizationRequest;
  readonly response: OptimizationResponse | null;
  readonly routes: readonly RouteViewModel[];
  readonly nodePositions: Readonly<Record<string, NormalizedNodePosition>>;
  readonly selection: StudioSelection;
  readonly focusMap: boolean;
  readonly runPhase: OptimizationRunPhase;
  readonly animateRoutes: boolean;
  readonly compact?: boolean;
  readonly onSelectNode: (nodeId: string) => void;
  readonly onSelectLeg: (legId: string) => void;
}

interface Point {
  readonly x: number;
  readonly y: number;
}

function trimPoint(start: Point, target: Point, distance: number): Point {
  const dx = target.x - start.x;
  const dy = target.y - start.y;
  const length = Math.hypot(dx, dy) || 1;
  return {
    x: start.x + (dx / length) * distance,
    y: start.y + (dy / length) * distance,
  };
}

export function DirectedRouteGraph({
  scenario,
  response,
  routes,
  nodePositions,
  selection,
  focusMap,
  runPhase,
  animateRoutes,
  compact = false,
  onSelectNode,
  onSelectLeg,
}: DirectedRouteGraphProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [size, setSize] = useState<{ width: number; height: number }>({
    width: compact ? 340 : 1200,
    height: compact ? 340 : 420,
  });
  const markerPrefix = useId().replace(/:/g, "");

  useEffect(() => {
    const element = containerRef.current;
    if (!element) {
      return;
    }
    const updateSize = () => {
      const rect = element.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        setSize({
          width: Math.round(rect.width),
          height: Math.round(rect.height),
        });
      }
    };
    updateSize();
    const observer = new ResizeObserver(updateSize);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const assignedByDelivery = useMemo(() => {
    const map = new Map<
      string,
      {
        readonly vehicleId: string;
        readonly color: string;
        readonly shape: RouteViewModel["identity"]["shape"];
        readonly sequenceOrder: number;
      }
    >();
    routes.forEach((route) => {
      route.stops.forEach((deliveryId, index) => {
        map.set(deliveryId, {
          vehicleId: route.vehicleId,
          color: route.identity.color,
          shape: route.identity.shape,
          sequenceOrder: index + 1,
        });
      });
    });
    return map;
  }, [routes]);

  const unservedIds = useMemo(() => {
    const set = new Set<string>();
    response?.unserved_deliveries.forEach((item) => set.add(item.delivery_id));
    return set;
  }, [response]);

  const pad = compact
    ? { top: 34, bottom: 38, left: 42, right: 64 }
    : {
        top: 82,
        bottom: focusMap ? 106 : 64,
        left: 84,
        right: 112,
      };

  const getPoint = (nodeId: string): Point => {
    const normalized = nodePositions[nodeId] ?? { x: 0.5, y: 0.5 };
    const usableW = Math.max(80, size.width - pad.left - pad.right);
    const usableH = Math.max(80, size.height - pad.top - pad.bottom);
    return {
      x: pad.left + normalized.x * usableW,
      y: pad.top + normalized.y * usableH,
    };
  };

  const gridLines = useMemo(() => {
    const verticals: { x: number; major: boolean }[] = [];
    const horizontals: { y: number; major: boolean }[] = [];
    const step = compact ? 36 : 48;
    for (let x = step, index = 1; x < size.width; x += step, index += 1) {
      verticals.push({ x, major: index % 4 === 0 });
    }
    for (let y = step, index = 1; y < size.height; y += step, index += 1) {
      horizontals.push({ y, major: index % 4 === 0 });
    }
    return { verticals, horizontals };
  }, [size.width, size.height, compact]);

  const depotId = scenario.depot.depot_id;
  const depotPoint = getPoint(depotId);
  const distanceUnit = scenario.travel_matrix.distance_unit ?? "km";

  return (
    <div
      ref={containerRef}
      style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}
    >
      <svg
        className="rv-map-svg"
        viewBox={`0 0 ${size.width} ${size.height}`}
        role="img"
        aria-label="Schematic directed HVRP route graph"
      >
        <defs>
          {routes.map((route) => (
            <marker
              key={route.vehicleId}
              id={`${markerPrefix}-${route.vehicleId}`}
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto"
            >
              <path d="M1 1.5 8.5 5 1 8.5z" fill={route.identity.color} />
            </marker>
          ))}
        </defs>

        {/* Architectural coordinate grid */}
        <g aria-hidden="true">
          {gridLines.verticals.map((line) => (
            <line
              key={`vx-${line.x}`}
              x1={line.x}
              y1={0}
              x2={line.x}
              y2={size.height}
              stroke={line.major ? "#DDD8CC" : "#E7E3D9"}
              strokeWidth={1}
            />
          ))}
          {gridLines.horizontals.map((line) => (
            <line
              key={`hy-${line.y}`}
              x1={0}
              y1={line.y}
              x2={size.width}
              y2={line.y}
              stroke={line.major ? "#DDD8CC" : "#E7E3D9"}
              strokeWidth={1}
            />
          ))}
        </g>

        {/* Directed route arcs */}
        {routes.map((route) => {
          const isDimmed =
            selection.vehicleId !== null &&
            selection.vehicleId !== route.vehicleId;

          return (
            <g
              key={route.vehicleId}
              className={`rv-arc ${isDimmed ? "is-dim" : ""}`}
            >
              {route.legs.map((leg) => {
                const start = getPoint(leg.from);
                const end = getPoint(leg.to);
                const dx = end.x - start.x;
                const dy = end.y - start.y;
                const length = Math.hypot(dx, dy) || 1;
                const nx = -dy / length;
                const ny = dx / length;
                const bend = Math.min(compact ? 22 : 34, length * 0.1);
                const control: Point = {
                  x: (start.x + end.x) / 2 + nx * bend,
                  y: (start.y + end.y) / 2 + ny * bend,
                };
                const trimmedStart = trimPoint(
                  start,
                  control,
                  leg.from === depotId ? 21 : 17,
                );
                const trimmedEnd = trimPoint(
                  end,
                  control,
                  leg.to === depotId ? 23 : 19,
                );
                const pathData = `M${trimmedStart.x.toFixed(1)} ${trimmedStart.y.toFixed(1)} Q${control.x.toFixed(1)} ${control.y.toFixed(1)} ${trimmedEnd.x.toFixed(1)} ${trimmedEnd.y.toFixed(1)}`;
                const isSelected = selection.legId === leg.id;
                const strokeWidth = isSelected ? 4.2 : leg.isReturn ? 1.9 : 2.7;
                const midX =
                  0.25 * start.x + 0.5 * control.x + 0.25 * end.x + nx * 13;
                const midY =
                  0.25 * start.y + 0.5 * control.y + 0.25 * end.y + ny * 13;

                return (
                  <g key={leg.id}>
                    <path
                      d={pathData}
                      fill="none"
                      stroke={route.identity.color}
                      strokeWidth={strokeWidth}
                      strokeLinecap="round"
                      strokeDasharray={leg.isReturn ? "6 5" : undefined}
                      pathLength={leg.isReturn ? undefined : 100}
                      className={
                        animateRoutes && !leg.isReturn
                          ? "rv-anim-draw"
                          : undefined
                      }
                      markerEnd={`url(#${markerPrefix}-${route.vehicleId})`}
                    />
                    <path
                      d={pathData}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={16}
                      className="rv-hit"
                      onClick={() => onSelectLeg(leg.id)}
                    />
                    {!isDimmed ? (
                      leg.isAsymmetric && leg.reverseDistanceLabel !== null ? (
                        <g
                          className="rv-hit"
                          onClick={() => onSelectLeg(leg.id)}
                        >
                          <rect
                            x={midX - 52}
                            y={midY - 11}
                            width={104}
                            height={21}
                            rx={5}
                            fill="#FFFFFF"
                            stroke="#D8C8AE"
                          />
                          <text
                            x={midX}
                            y={midY + 3.5}
                            textAnchor="middle"
                            fontFamily="ui-monospace, monospace"
                            fontSize={10}
                            fontWeight={700}
                            fill="#845D2C"
                          >
                            {leg.distanceLabel} {distanceUnit} · asym ↔{" "}
                            {leg.reverseDistanceLabel}
                          </text>
                        </g>
                      ) : (
                        <g
                          className="rv-hit"
                          opacity={isSelected ? 1 : 0.94}
                          onClick={() => onSelectLeg(leg.id)}
                        >
                          <rect
                            x={midX - 21}
                            y={midY - 9}
                            width={42}
                            height={18}
                            rx={5}
                            fill="#FFFFFF"
                            stroke={isSelected ? "#292C29" : "#E1DED6"}
                          />
                          <text
                            x={midX}
                            y={midY + 3.5}
                            textAnchor="middle"
                            fontFamily="ui-monospace, monospace"
                            fontSize={10}
                            fill="#585E59"
                          >
                            {leg.distanceLabel} {distanceUnit}
                          </text>
                        </g>
                      )
                    ) : null}
                  </g>
                );
              })}
            </g>
          );
        })}

        {/* Depot Diamond Marker */}
        <g
          className="rv-node"
          transform={`translate(${depotPoint.x}, ${depotPoint.y})`}
          onClick={() => onSelectNode(depotId)}
        >
          {selection.nodeId === depotId ? (
            <circle r={26} fill="#D5DED6" />
          ) : null}
          <rect
            x={-14}
            y={-14}
            width={28}
            height={28}
            rx={4}
            transform="rotate(45)"
            fill="#243D3B"
            stroke="#FFFFFF"
            strokeWidth={2.2}
          />
          <text
            y={4.5}
            textAnchor="middle"
            fontFamily="ui-monospace, monospace"
            fontSize={12}
            fontWeight={700}
            fill="#FFFFFF"
          >
            {depotId}
          </text>
          <text
            y={34}
            textAnchor="middle"
            fontSize={11.5}
            fontWeight={600}
            paintOrder="stroke"
            stroke="#F3F0E9"
            strokeWidth={5}
            strokeLinejoin="round"
            fill="#292C29"
          >
            {scenario.depot.name ?? `Depot ${depotId}`}
          </text>
        </g>

        {/* Delivery Nodes */}
        {scenario.deliveries.map((delivery) => {
          const point = getPoint(delivery.delivery_id);
          const assigned = assignedByDelivery.get(delivery.delivery_id);
          const isUnserved = unservedIds.has(delivery.delivery_id);
          const isDimmed =
            assigned !== undefined &&
            selection.vehicleId !== null &&
            selection.vehicleId !== assigned.vehicleId;
          const isSelected = selection.nodeId === delivery.delivery_id;
          const demandLabel = `${formatDecimalTrimmed(delivery.demand.value)} ${delivery.demand.unit}`;

          return (
            <g
              key={delivery.delivery_id}
              className={`rv-node ${isDimmed ? "is-dim" : ""}`}
              transform={`translate(${point.x}, ${point.y})`}
              onClick={() => onSelectNode(delivery.delivery_id)}
            >
              {isSelected ? <circle r={23} fill="#D5DED6" /> : null}

              {isUnserved ? (
                <>
                  <circle
                    r={20}
                    fill="#F6EBE7"
                    stroke="#A96550"
                    strokeDasharray="4 3"
                  />
                  <circle
                    r={12.5}
                    fill="#A96550"
                    stroke="#FFFFFF"
                    strokeWidth={2}
                  />
                  <text
                    y={4.3}
                    textAnchor="middle"
                    fontSize={11.5}
                    fontWeight={700}
                    fill="#FFFFFF"
                  >
                    ▲
                  </text>
                </>
              ) : !assigned ? (
                <>
                  <circle
                    r={11.5}
                    fill="#FFFFFF"
                    stroke={runPhase === "running" ? "#9AA09A" : "#585E59"}
                    strokeWidth={2}
                    className={
                      runPhase === "running" ? "rv-breathe" : undefined
                    }
                  />
                  <circle r={3.2} fill="#585E59" />
                </>
              ) : assigned.shape === "circle" ? (
                <>
                  <circle
                    r={13}
                    fill={assigned.color}
                    stroke="#FFFFFF"
                    strokeWidth={2.2}
                  />
                  <text
                    y={4.2}
                    textAnchor="middle"
                    fontFamily="ui-monospace, monospace"
                    fontSize={11.5}
                    fontWeight={700}
                    fill="#FFFFFF"
                  >
                    {assigned.sequenceOrder}
                  </text>
                </>
              ) : assigned.shape === "square" ? (
                <>
                  <rect
                    x={-12}
                    y={-12}
                    width={24}
                    height={24}
                    rx={5}
                    fill={assigned.color}
                    stroke="#FFFFFF"
                    strokeWidth={2.2}
                  />
                  <text
                    y={4.2}
                    textAnchor="middle"
                    fontFamily="ui-monospace, monospace"
                    fontSize={11.5}
                    fontWeight={700}
                    fill="#FFFFFF"
                  >
                    {assigned.sequenceOrder}
                  </text>
                </>
              ) : (
                <>
                  <rect
                    x={-11}
                    y={-11}
                    width={22}
                    height={22}
                    rx={3}
                    transform="rotate(45)"
                    fill={assigned.color}
                    stroke="#FFFFFF"
                    strokeWidth={2.2}
                  />
                  <text
                    y={4.2}
                    textAnchor="middle"
                    fontFamily="ui-monospace, monospace"
                    fontSize={11.5}
                    fontWeight={700}
                    fill="#FFFFFF"
                  >
                    {assigned.sequenceOrder}
                  </text>
                </>
              )}

              <text
                x={19}
                y={-1}
                fontSize={12}
                fontWeight={700}
                paintOrder="stroke"
                stroke="#F3F0E9"
                strokeWidth={5}
                strokeLinejoin="round"
                fill={isUnserved ? "#8E4B38" : "#292C29"}
              >
                {delivery.delivery_id}
              </text>
              <text
                x={19}
                y={13}
                fontFamily="ui-monospace, monospace"
                fontSize={10}
                paintOrder="stroke"
                stroke="#F3F0E9"
                strokeWidth={5}
                strokeLinejoin="round"
                fill={isUnserved ? "#8E4B38" : "#585E59"}
              >
                {isUnserved ? `UNSERVED · ${demandLabel}` : demandLabel}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
