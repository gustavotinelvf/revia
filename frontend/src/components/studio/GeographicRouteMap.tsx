import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AttributionControl,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  getWorkerUrl,
  setWorkerUrl,
  type GeoJSONSource,
  type MapLayerMouseEvent,
  type StyleSpecification,
} from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import mapLibreWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'

import type {
  CoordinateOutput,
  RouteEnrichmentResponse,
} from '../../types/geographic'
import type {
  OptimizationRequest,
  OptimizationResponse,
} from '../../types/optimization'
import type {
  GeographicLocationRecord,
  NormalizedNodePosition,
  OptimizationRunPhase,
  RouteViewModel,
  StudioSelection,
  VehicleShape,
} from '../../types/workspace'
import {
  type CameraAutoFitSnapshot,
  DEFAULT_EMPTY_MAP_CAMERA,
  type MapRuntimeStatus,
  buildCameraAutoFitSnapshot,
  buildMapLegendItems,
  buildOriginalPointsFeatureCollection,
  buildRoutesFeatureCollection,
  buildSnapConnectorsFeatureCollection,
  classifyMapError,
  createLocalVisualFallbackStyle,
  readConfiguredMapStyleUrl,
  resolveLocationMarkerLngLat,
  resolveSelectedLegEndpoints,
  shouldAutoFitCamera,
  summarizeMissingRouteGeometries,
  toWrappedMapCoordinateOutput,
} from '../../utils/geographicMapData'
import { DirectedRouteGraph } from './DirectedRouteGraph'
import { VehicleShapeMark } from './StudioIcons'

type MapGeoJsonData = Parameters<GeoJSONSource['setData']>[0]

export interface GeographicRouteMapProps {
  readonly scenario: OptimizationRequest
  readonly response: OptimizationResponse | null
  readonly enrichment: RouteEnrichmentResponse | null
  readonly routes: readonly RouteViewModel[]
  readonly locations: readonly GeographicLocationRecord[]
  readonly nodePositions: Readonly<Record<string, NormalizedNodePosition>>
  readonly selection: StudioSelection
  readonly focusMap: boolean
  readonly runPhase: OptimizationRunPhase
  readonly animateRoutes: boolean
  readonly onSelectNode: (nodeId: string) => void
  readonly onSelectVehicle: (vehicleId: string | null) => void
  readonly onSelectLeg: (legId: string) => void
  readonly onRepositionLocation: (
    locationId: string,
    coordinate: CoordinateOutput,
  ) => void
}

const SOURCE_ROUTES = 'revia-routes'
const SOURCE_SNAP_CONNECTORS = 'revia-snap-connectors'
const SOURCE_ORIGINAL_POINTS = 'revia-original-points'

const LAYER_ROUTES_CASING = 'revia-routes-casing'
const LAYER_ROUTES_LINE = 'revia-routes-line'
const LAYER_SNAP_CONNECTORS = 'revia-snap-connectors-line'
const LAYER_ORIGINAL_POINTS = 'revia-original-points-circle'

let isMapLibreWorkerConfigured = false

/**
 * Configures the MapLibre GL JS 6 Web Worker URL once via Vite's `?worker&url`
 * asset pipeline before creating any Map instance, avoiding broken
 * `import.meta.url` resolution inside `node_modules/.vite/deps/`.
 */
function ensureMapLibreWorkerConfigured(): void {
  if (isMapLibreWorkerConfigured) {
    return
  }
  if (getWorkerUrl() !== mapLibreWorkerUrl) {
    setWorkerUrl(mapLibreWorkerUrl)
  }
  isMapLibreWorkerConfigured = true
}

interface MarkerEntry {
  readonly marker: Marker
  readonly element: HTMLButtonElement
  lastKnownLngLat: readonly [number, number]
  isDragging: boolean
  suppressNextClick: boolean
}

interface AssignedDeliveryInfo {
  readonly vehicleId: string
  readonly color: string
  readonly shape: VehicleShape
  readonly sequenceOrder: number
}

interface DraggingPreview {
  readonly locationId: string
  readonly coordinate: CoordinateOutput
}

function updateMarkerElement(
  element: HTMLButtonElement,
  record: GeographicLocationRecord,
  assigned: AssignedDeliveryInfo | undefined,
  isUnserved: boolean,
  isSelected: boolean,
  isDimmed: boolean,
  canDrag: boolean,
): void {
  const classes = ['rv-ml-marker']
  if (record.kind === 'depot') {
    classes.push('is-depot')
  } else if (isUnserved) {
    classes.push('is-unserved')
  } else if (assigned) {
    classes.push('is-assigned', `shape-${assigned.shape}`)
  } else {
    classes.push('is-unassigned')
  }

  if (record.snapPhase === 'snapping') {
    classes.push('is-snapping')
  } else if (record.snapPhase === 'error') {
    classes.push('is-snap-error')
  } else if (record.hasDistanceWarning) {
    classes.push('is-snap-warn')
  }

  if (isSelected) {
    classes.push('is-selected')
  }
  if (isDimmed) {
    classes.push('is-dim')
  }
  if (canDrag) {
    classes.push('is-draggable')
  }

  const mapLibreClasses = Array.from(element.classList).filter((name) =>
    name.startsWith('maplibregl-'),
  )
  element.className = [...mapLibreClasses, ...classes].join(' ')
  element.setAttribute('aria-pressed', isSelected ? 'true' : 'false')
  if (assigned && record.kind !== 'depot' && !isUnserved) {
    element.style.setProperty('--rv-marker-color', assigned.color)
  } else {
    element.style.removeProperty('--rv-marker-color')
  }

  const badgeText =
    record.kind === 'depot'
      ? record.locationId
      : record.snapPhase === 'error'
        ? '✕'
        : isUnserved
          ? '▲'
          : assigned
            ? String(assigned.sequenceOrder)
            : '•'

  const statusText =
    record.snapPhase === 'snapping'
      ? 'snapping to road network'
      : record.snapPhase === 'error'
        ? 'snap failed'
        : record.roadName
          ? `snapped to ${record.roadName}`
          : 'snapped to road network'

  element.setAttribute(
    'aria-label',
    `${record.label}, ${statusText}${canDrag ? ', drag to reposition' : ''}`,
  )
  element.title = `${record.label} (${statusText})${canDrag ? ' — drag to reposition' : ''}`

  let glyph = element.querySelector<HTMLSpanElement>('.rv-ml-marker-glyph')
  let glyphText = element.querySelector<HTMLSpanElement>('.rv-ml-marker-num')
  let tag = element.querySelector<HTMLSpanElement>('.rv-ml-marker-tag')

  if (!glyph || !glyphText || !tag) {
    element.replaceChildren()
    glyph = document.createElement('span')
    glyph.className = 'rv-ml-marker-glyph'
    glyphText = document.createElement('span')
    glyphText.className = 'rv-ml-marker-num'
    glyph.appendChild(glyphText)
    tag = document.createElement('span')
    tag.className = 'rv-ml-marker-tag'
    element.appendChild(glyph)
    element.appendChild(tag)
  }

  glyphText.textContent = badgeText
  tag.textContent =
    record.kind === 'depot' ? record.label : record.locationId
}

export function GeographicRouteMap({
  scenario,
  response,
  enrichment,
  routes,
  locations,
  nodePositions,
  selection,
  focusMap,
  runPhase,
  animateRoutes,
  onSelectNode,
  onSelectVehicle,
  onSelectLeg,
  onRepositionLocation,
}: GeographicRouteMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const markersRef = useRef<Map<string, MarkerEntry>>(new Map())
  const styleLoadedRef = useRef(false)
  const usingFallbackStyleRef = useRef(false)
  const lastCameraSnapshotRef = useRef<CameraAutoFitSnapshot | null>(null)

  const [runtimeStatus, setRuntimeStatus] =
    useState<MapRuntimeStatus>('loading')
  const [tileErrorCount, setTileErrorCount] = useState(0)
  const [draggingPreview, setDraggingPreview] =
    useState<DraggingPreview | null>(null)
  const [styleReloadNonce, setStyleReloadNonce] = useState(0)
  const [isLegendOpen, setIsLegendOpen] = useState(true)

  const configuredStyleUrl = useMemo(() => readConfiguredMapStyleUrl(), [])

  const routesGeoJson = useMemo(
    () => buildRoutesFeatureCollection(routes, enrichment, selection),
    [routes, enrichment, selection],
  )
  const snapConnectorsGeoJson = useMemo(
    () => buildSnapConnectorsFeatureCollection(locations),
    [locations],
  )
  const originalPointsGeoJson = useMemo(
    () => buildOriginalPointsFeatureCollection(locations),
    [locations],
  )
  const cameraSnapshot = useMemo(
    () => buildCameraAutoFitSnapshot(locations, enrichment),
    [locations, enrichment],
  )
  const hasFitTargets = cameraSnapshot.bounds.kind !== 'empty'
  const missingGeometries = useMemo(
    () => summarizeMissingRouteGeometries(routes, enrichment),
    [routes, enrichment],
  )
  const selectedLegEndpoints = useMemo(
    () => resolveSelectedLegEndpoints(selection, routes),
    [selection, routes],
  )

  const assignedByDelivery = useMemo(() => {
    const map = new Map<string, AssignedDeliveryInfo>()
    routes.forEach((route) => {
      route.stops.forEach((deliveryId, index) => {
        map.set(deliveryId, {
          vehicleId: route.vehicleId,
          color: route.identity.color,
          shape: route.identity.shape,
          sequenceOrder: index + 1,
        })
      })
    })
    return map
  }, [routes])

  const unservedIds = useMemo(() => {
    const set = new Set<string>()
    response?.unserved_deliveries.forEach((item) => set.add(item.delivery_id))
    return set
  }, [response])

  const legendItems = useMemo(
    () =>
      buildMapLegendItems({
        locations,
        routes,
        enrichment,
        unservedIds,
        hasSnapConnectors: snapConnectorsGeoJson.features.length > 0,
      }),
    [
      enrichment,
      locations,
      routes,
      snapConnectorsGeoJson.features.length,
      unservedIds,
    ],
  )

  // Latest-value refs synchronized via effect (React 19 compiler compliant)
  const onSelectNodeRef = useRef(onSelectNode)
  const onSelectVehicleRef = useRef(onSelectVehicle)
  const onRepositionLocationRef = useRef(onRepositionLocation)
  const selectionRef = useRef(selection)
  const focusMapRef = useRef(focusMap)
  const routesGeoJsonRef = useRef(routesGeoJson)
  const snapConnectorsGeoJsonRef = useRef(snapConnectorsGeoJson)
  const originalPointsGeoJsonRef = useRef(originalPointsGeoJson)
  const cameraSnapshotRef = useRef(cameraSnapshot)

  useEffect(() => {
    onSelectNodeRef.current = onSelectNode
    onSelectVehicleRef.current = onSelectVehicle
    onRepositionLocationRef.current = onRepositionLocation
    selectionRef.current = selection
    focusMapRef.current = focusMap
    routesGeoJsonRef.current = routesGeoJson
    snapConnectorsGeoJsonRef.current = snapConnectorsGeoJson
    originalPointsGeoJsonRef.current = originalPointsGeoJson
    cameraSnapshotRef.current = cameraSnapshot
  }, [
    cameraSnapshot,
    focusMap,
    onRepositionLocation,
    onSelectNode,
    onSelectVehicle,
    originalPointsGeoJson,
    routesGeoJson,
    selection,
    snapConnectorsGeoJson,
  ])

  const writeGeoJsonSources = useCallback(
    (
      map: MapLibreMap,
      nextRoutes: MapGeoJsonData,
      nextConnectors: MapGeoJsonData,
      nextOriginalPoints: MapGeoJsonData,
    ) => {
      if (!styleLoadedRef.current) {
        return
      }
      const routesSource = map.getSource(SOURCE_ROUTES) as
        | GeoJSONSource
        | undefined
      if (routesSource) {
        routesSource.setData(nextRoutes)
      }

      const connectorsSource = map.getSource(SOURCE_SNAP_CONNECTORS) as
        | GeoJSONSource
        | undefined
      if (connectorsSource) {
        connectorsSource.setData(nextConnectors)
      }

      const originalPointsSource = map.getSource(SOURCE_ORIGINAL_POINTS) as
        | GeoJSONSource
        | undefined
      if (originalPointsSource) {
        originalPointsSource.setData(nextOriginalPoints)
      }
    },
    [],
  )

  const applyCameraFit = useCallback(
    (
      map: MapLibreMap,
      snapshot: CameraAutoFitSnapshot,
      animate: boolean,
    ) => {
      const targetBounds = snapshot.bounds
      if (targetBounds.kind === 'empty') {
        return
      }
      if (targetBounds.kind === 'single') {
        map.easeTo({
          center: [targetBounds.center[0], targetBounds.center[1]],
          zoom: 14,
          duration: animate ? 420 : 0,
        })
        return
      }
      map.fitBounds(
        [
          [targetBounds.sw[0], targetBounds.sw[1]],
          [targetBounds.ne[0], targetBounds.ne[1]],
        ],
        {
          padding: {
            top: 84,
            right: 68,
            bottom: focusMapRef.current ? 104 : 68,
            left: 68,
          },
          maxZoom: 15,
          duration: animate ? 450 : 0,
        },
      )
    },
    [],
  )

  const handleFitView = useCallback(() => {
    const map = mapRef.current
    if (!map) {
      return
    }
    const currentSnapshot = cameraSnapshotRef.current
    if (currentSnapshot.bounds.kind === 'empty') {
      return
    }
    applyCameraFit(map, currentSnapshot, true)
  }, [applyCameraFit])

  const handleRetryBasemap = useCallback(() => {
    setTileErrorCount(0)
    setRuntimeStatus('loading')
    setStyleReloadNonce((previous) => previous + 1)
  }, [])

  // Mount & destroy MapLibre GL JS instance cleanly (React 19 StrictMode safe)
  useEffect(() => {
    const container = containerRef.current
    if (!container) {
      return
    }

    let disposed = false
    let resizeRafId: number | null = null
    const markerMap = markersRef.current
    styleLoadedRef.current = false
    usingFallbackStyleRef.current = false

    ensureMapLibreWorkerConfigured()

    let map: MapLibreMap
    try {
      map = new MapLibreMap({
        container,
        style: configuredStyleUrl,
        center: [
          DEFAULT_EMPTY_MAP_CAMERA.center[0],
          DEFAULT_EMPTY_MAP_CAMERA.center[1],
        ],
        zoom: DEFAULT_EMPTY_MAP_CAMERA.zoom,
        attributionControl: false,
      })
    } catch {
      queueMicrotask(() => {
        if (!disposed) {
          setRuntimeStatus('webgl_unavailable')
        }
      })
      return () => {
        disposed = true
      }
    }

    mapRef.current = map

    map.addControl(
      new AttributionControl({ compact: true }),
      'bottom-right',
    )
    map.addControl(
      new NavigationControl({ showCompass: false }),
      'bottom-right',
    )

    const ensureVectorLayers = () => {
      if (disposed) {
        return
      }
      if (!map.getSource(SOURCE_ROUTES)) {
        map.addSource(SOURCE_ROUTES, {
          type: 'geojson',
          data: routesGeoJsonRef.current as unknown as MapGeoJsonData,
        })
      }
      if (!map.getSource(SOURCE_SNAP_CONNECTORS)) {
        map.addSource(SOURCE_SNAP_CONNECTORS, {
          type: 'geojson',
          data: snapConnectorsGeoJsonRef.current as unknown as MapGeoJsonData,
        })
      }
      if (!map.getSource(SOURCE_ORIGINAL_POINTS)) {
        map.addSource(SOURCE_ORIGINAL_POINTS, {
          type: 'geojson',
          data: originalPointsGeoJsonRef.current as unknown as MapGeoJsonData,
        })
      }

      if (!map.getLayer(LAYER_ROUTES_CASING)) {
        map.addLayer({
          id: LAYER_ROUTES_CASING,
          type: 'line',
          source: SOURCE_ROUTES,
          layout: {
            'line-cap': 'round',
            'line-join': 'round',
          },
          paint: {
            'line-color': '#FFFFFF',
            'line-width': [
              'case',
              ['boolean', ['get', 'isSelected'], false],
              8,
              6.2,
            ],
            'line-opacity': [
              'case',
              ['boolean', ['get', 'isDimmed'], false],
              0.2,
              0.92,
            ],
          },
        })
      }

      if (!map.getLayer(LAYER_ROUTES_LINE)) {
        map.addLayer({
          id: LAYER_ROUTES_LINE,
          type: 'line',
          source: SOURCE_ROUTES,
          layout: {
            'line-cap': 'round',
            'line-join': 'round',
          },
          paint: {
            'line-color': ['get', 'color'],
            'line-width': [
              'case',
              ['boolean', ['get', 'isSelected'], false],
              4.8,
              3.2,
            ],
            'line-opacity': [
              'case',
              ['boolean', ['get', 'isDimmed'], false],
              0.22,
              0.95,
            ],
          },
        })
      }

      if (!map.getLayer(LAYER_SNAP_CONNECTORS)) {
        map.addLayer({
          id: LAYER_SNAP_CONNECTORS,
          type: 'line',
          source: SOURCE_SNAP_CONNECTORS,
          layout: {
            'line-cap': 'round',
          },
          paint: {
            'line-color': [
              'case',
              ['boolean', ['get', 'hasDistanceWarning'], false],
              '#B58A53',
              '#6E746F',
            ],
            'line-width': 1.75,
            'line-dasharray': [2, 2],
            'line-opacity': 0.9,
          },
        })
      }

      if (!map.getLayer(LAYER_ORIGINAL_POINTS)) {
        map.addLayer({
          id: LAYER_ORIGINAL_POINTS,
          type: 'circle',
          source: SOURCE_ORIGINAL_POINTS,
          paint: {
            'circle-radius': 4,
            'circle-color': '#FFFFFF',
            'circle-stroke-width': 1.8,
            'circle-stroke-color': [
              'case',
              ['boolean', ['get', 'hasDistanceWarning'], false],
              '#B58A53',
              '#6E746F',
            ],
          },
        })
      }
    }

    const handleRouteClick = (event: MapLayerMouseEvent) => {
      if (disposed) {
        return
      }
      const feature = event.features?.[0]
      const vehicleId = feature?.properties?.vehicleId
      if (typeof vehicleId === 'string' && vehicleId.length > 0) {
        onSelectVehicleRef.current(
          selectionRef.current.vehicleId === vehicleId ? null : vehicleId,
        )
      }
    }

    const handleRouteMouseEnter = () => {
      if (!disposed) {
        map.getCanvas().style.cursor = 'pointer'
      }
    }

    const handleRouteMouseLeave = () => {
      if (!disposed) {
        map.getCanvas().style.cursor = ''
      }
    }

    map.on('style.load', () => {
      if (disposed) {
        return
      }
      styleLoadedRef.current = true
      ensureVectorLayers()
      writeGeoJsonSources(
        map,
        routesGeoJsonRef.current as unknown as MapGeoJsonData,
        snapConnectorsGeoJsonRef.current as unknown as MapGeoJsonData,
        originalPointsGeoJsonRef.current as unknown as MapGeoJsonData,
      )
      setRuntimeStatus(
        usingFallbackStyleRef.current ? 'local_visual_fallback' : 'ready',
      )

      const snapshot = cameraSnapshotRef.current
      if (snapshot.bounds.kind !== 'empty') {
        lastCameraSnapshotRef.current = snapshot
        applyCameraFit(map, snapshot, false)
      }
    })

    map.on('click', LAYER_ROUTES_LINE, handleRouteClick)
    map.on('mouseenter', LAYER_ROUTES_LINE, handleRouteMouseEnter)
    map.on('mouseleave', LAYER_ROUTES_LINE, handleRouteMouseLeave)

    map.on('error', (event: unknown) => {
      if (disposed) {
        return
      }
      const rawEvent = event as {
        readonly sourceId?: string
        readonly error?: { readonly status?: number; readonly message?: string }
      }
      const classification = classifyMapError({
        styleLoaded: styleLoadedRef.current,
        sourceId: rawEvent.sourceId ?? null,
        status: rawEvent.error?.status ?? null,
        message: rawEvent.error?.message ?? null,
      })

      if (classification === 'fatal_style_error') {
        if (!usingFallbackStyleRef.current) {
          usingFallbackStyleRef.current = true
          styleLoadedRef.current = false
          setRuntimeStatus('local_visual_fallback')
          map.setStyle(
            createLocalVisualFallbackStyle() as unknown as StyleSpecification,
          )
        }
        return
      }

      // Transient/point tile error: keep loaded basemap active without switching to fallback
      if (!usingFallbackStyleRef.current) {
        setTileErrorCount((previous) => previous + 1)
        setRuntimeStatus((previous) =>
          previous === 'ready' ? 'tile_degraded' : previous,
        )
      }
    })

    const observer = new ResizeObserver(() => {
      if (disposed) {
        return
      }
      if (resizeRafId !== null) {
        window.cancelAnimationFrame(resizeRafId)
      }
      resizeRafId = window.requestAnimationFrame(() => {
        resizeRafId = null
        if (!disposed) {
          map.resize()
        }
      })
    })
    observer.observe(container)

    return () => {
      disposed = true
      styleLoadedRef.current = false
      if (resizeRafId !== null) {
        window.cancelAnimationFrame(resizeRafId)
      }
      observer.disconnect()
      markerMap.forEach((entry) => entry.marker.remove())
      markerMap.clear()
      map.remove()
      if (mapRef.current === map) {
        mapRef.current = null
      }
    }
  }, [
    applyCameraFit,
    configuredStyleUrl,
    styleReloadNonce,
    writeGeoJsonSources,
  ])

  // Sync GeoJSON vector sources idempotently when routes, snapping, or selection change
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleLoadedRef.current) {
      return
    }
    writeGeoJsonSources(
      map,
      routesGeoJson as unknown as MapGeoJsonData,
      snapConnectorsGeoJson as unknown as MapGeoJsonData,
      originalPointsGeoJson as unknown as MapGeoJsonData,
    )
  }, [
    routesGeoJson,
    snapConnectorsGeoJson,
    originalPointsGeoJson,
    writeGeoJsonSources,
  ])

  // Sync interactive DOM markers for confirmed locations ONLY (never inventing unconfirmed pins)
  useEffect(() => {
    const map = mapRef.current
    if (!map) {
      return
    }

    const canDrag = runPhase !== 'running'
    const activeIds = new Set<string>()
    const markerMap = markersRef.current

    for (const record of locations) {
      const lngLat = resolveLocationMarkerLngLat(record)
      if (!lngLat) {
        continue
      }
      activeIds.add(record.locationId)

      const assigned =
        record.kind === 'delivery'
          ? assignedByDelivery.get(record.locationId)
          : undefined
      const isUnserved = unservedIds.has(record.locationId)
      const isLegEndpoint =
        selectedLegEndpoints !== null &&
        (selectedLegEndpoints[0] === record.locationId ||
          selectedLegEndpoints[1] === record.locationId)
      const isSelected =
        selection.nodeId === record.locationId || isLegEndpoint
      const isDimmed =
        assigned !== undefined &&
        selection.vehicleId !== null &&
        selection.vehicleId !== assigned.vehicleId

      let entry = markerMap.get(record.locationId)
      if (!entry) {
        const element = document.createElement('button')
        element.type = 'button'

        const marker = new Marker({
          element,
          draggable: canDrag,
          anchor: 'center',
        })
          .setLngLat([lngLat[0], lngLat[1]])
          .addTo(map)

        const newEntry: MarkerEntry = {
          marker,
          element,
          lastKnownLngLat: lngLat,
          isDragging: false,
          suppressNextClick: false,
        }

        const locationId = record.locationId

        element.addEventListener('click', (event) => {
          event.stopPropagation()
          if (newEntry.suppressNextClick) {
            newEntry.suppressNextClick = false
            return
          }
          onSelectNodeRef.current(locationId)
        })

        marker.on('dragstart', () => {
          newEntry.isDragging = true
          newEntry.suppressNextClick = false
        })

        marker.on('drag', () => {
          newEntry.suppressNextClick = true
          const wrappedPos = marker.getLngLat().wrap()
          const coord = toWrappedMapCoordinateOutput(
            wrappedPos.lng,
            wrappedPos.lat,
          )
          if (coord) {
            setDraggingPreview({ locationId, coordinate: coord })
          }
        })

        marker.on('dragend', () => {
          newEntry.isDragging = false
          const didMove = newEntry.suppressNextClick
          setDraggingPreview(null)
          if (didMove) {
            const wrappedPos = marker.getLngLat().wrap()
            const coord = toWrappedMapCoordinateOutput(
              wrappedPos.lng,
              wrappedPos.lat,
            )
            if (coord) {
              marker.setLngLat([wrappedPos.lng, wrappedPos.lat])
              onRepositionLocationRef.current(locationId, coord)
            } else {
              // Invalid drop coordinate (e.g., latitude outside [-90, 90]):
              // restore visual marker to authoritative state without snapping.
              marker.setLngLat([
                newEntry.lastKnownLngLat[0],
                newEntry.lastKnownLngLat[1],
              ])
            }
          }
          window.setTimeout(() => {
            newEntry.suppressNextClick = false
          }, 0)
        })

        markerMap.set(locationId, newEntry)
        entry = newEntry
      } else {
        entry.lastKnownLngLat = lngLat
        entry.marker.setDraggable(canDrag)
        if (!entry.isDragging) {
          entry.marker.setLngLat([lngLat[0], lngLat[1]])
        }
      }

      updateMarkerElement(
        entry.element,
        record,
        assigned,
        isUnserved,
        isSelected,
        isDimmed,
        canDrag,
      )
    }

    // Remove markers for deleted or unconfirmed locations
    for (const [locationId, entry] of markerMap.entries()) {
      if (!activeIds.has(locationId)) {
        entry.marker.remove()
        markerMap.delete(locationId)
      }
    }
  }, [
    assignedByDelivery,
    locations,
    runPhase,
    selectedLegEndpoints,
    selection.nodeId,
    selection.vehicleId,
    styleReloadNonce,
    unservedIds,
  ])

  // Auto-fit camera ONLY on structural changes (never on fine-tuning drag or snap micro-shifts)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleLoadedRef.current) {
      return
    }
    const previousSnapshot = lastCameraSnapshotRef.current
    lastCameraSnapshotRef.current = cameraSnapshot
    if (shouldAutoFitCamera(previousSnapshot, cameraSnapshot)) {
      applyCameraFit(map, cameraSnapshot, true)
    }
  }, [applyCameraFit, cameraSnapshot])

  if (runtimeStatus === 'webgl_unavailable') {
    return (
      <div className="rv-geo-map-root">
        <DirectedRouteGraph
          scenario={scenario}
          response={response}
          routes={routes}
          nodePositions={nodePositions}
          selection={selection}
          focusMap={focusMap}
          runPhase={runPhase}
          animateRoutes={animateRoutes}
          onSelectNode={onSelectNode}
          onSelectLeg={onSelectLeg}
        />
        <div className="rv-geo-map-banner-stack">
          <div
            className="rv-geo-map-banner is-warn"
            role="status"
            aria-live="polite"
          >
            <span>
              WebGL unavailable — displaying schematic local fallback (solver
              solution unaffected)
            </span>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="rv-geo-map-root">
      <div
        ref={containerRef}
        className="rv-geo-map-canvas"
        role="region"
        aria-label="Interactive geographic route map"
      />

      {/* Contextual collapsible legend (rendered ONLY for elements currently on the map) */}
      {legendItems.length > 0 ? (
        <div
          className="rv-geo-map-legend"
          role="region"
          aria-label="Map legend"
        >
          <button
            type="button"
            className="rv-geo-legend-toggle"
            aria-expanded={isLegendOpen}
            onClick={() => setIsLegendOpen((previous) => !previous)}
          >
            <span>Legend</span>
            <span className="mono" aria-hidden="true">
              {isLegendOpen ? '−' : `+${legendItems.length}`}
            </span>
          </button>

          {isLegendOpen ? (
            <ul className="rv-geo-legend-list">
              {legendItems.map((item) => (
                <li key={item.id} className="rv-geo-legend-item">
                  {item.kind === 'depot' ? (
                    <span
                      className="rv-geo-legend-swatch is-depot"
                      aria-hidden="true"
                    />
                  ) : item.kind === 'vehicle_route' ? (
                    <span className="rv-geo-legend-route-swatch" aria-hidden="true">
                      <span
                        className="rv-geo-legend-line"
                        style={{ backgroundColor: item.color ?? '#2868A8' }}
                      />
                      <VehicleShapeMark
                        shape={item.shape ?? 'circle'}
                        color={item.color ?? '#2868A8'}
                      />
                    </span>
                  ) : item.kind === 'confirmed_stop' ? (
                    <span
                      className="rv-geo-legend-swatch is-stop"
                      aria-hidden="true"
                    />
                  ) : item.kind === 'snap_connector' ? (
                    <span
                      className="rv-geo-legend-connector"
                      aria-hidden="true"
                    />
                  ) : item.kind === 'snap_distance_warning' ? (
                    <span
                      className="rv-geo-legend-swatch is-warn"
                      aria-hidden="true"
                    />
                  ) : item.kind === 'snap_error' ? (
                    <span
                      className="rv-geo-legend-swatch is-error"
                      aria-hidden="true"
                    >
                      ✕
                    </span>
                  ) : (
                    <span
                      className="rv-geo-legend-swatch is-unserved"
                      aria-hidden="true"
                    >
                      ▲
                    </span>
                  )}
                  <span>{item.label}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {/* Compact Fit View button stacked cleanly above MapLibre zoom controls */}
      <div className="rv-geo-map-tools">
        <button
          type="button"
          className="rv-ghost-btn rv-geo-fit-btn"
          disabled={!hasFitTargets}
          onClick={handleFitView}
          title={
            hasFitTargets
              ? 'Fit map camera to confirmed locations and routes'
              : 'Confirm at least one location to fit the map view'
          }
        >
          Fit view
        </button>
      </div>

      {/* Stacked non-overlapping banners for drag preview, basemap status, and partial geometries */}
      <div className="rv-geo-map-banner-stack">
        {draggingPreview ? (
          <div className="rv-geo-map-banner is-drag" aria-live="polite">
            <strong className="mono">{draggingPreview.locationId}</strong>
            <span className="mono">
              {draggingPreview.coordinate.latitude},{' '}
              {draggingPreview.coordinate.longitude}
            </span>
            <span>Release pin to snap to road network</span>
          </div>
        ) : null}

        {!draggingPreview && runtimeStatus === 'local_visual_fallback' ? (
          <div
            className="rv-geo-map-banner is-warn"
            role="status"
            aria-live="polite"
          >
            <span>
              Local visual fallback — basemap style unavailable (pins &amp;
              route geometries active)
            </span>
            <button
              type="button"
              className="rv-ghost-btn"
              style={{ height: 22, fontSize: 11 }}
              onClick={handleRetryBasemap}
            >
              Retry basemap
            </button>
          </div>
        ) : null}

        {!draggingPreview &&
        runtimeStatus === 'tile_degraded' &&
        tileErrorCount > 0 ? (
          <div
            className="rv-geo-map-banner is-info"
            role="status"
            aria-live="polite"
          >
            <span>
              Some basemap tiles failed to load ({tileErrorCount}) — active map
              preserved
            </span>
          </div>
        ) : null}

        {!draggingPreview && missingGeometries.missingVehicleIds.length > 0 ? (
          <div
            className="rv-geo-map-banner is-partial"
            role="status"
            aria-live="polite"
          >
            <span>
              ▲ Road geometry unavailable for{' '}
              <strong className="mono">
                {missingGeometries.missingVehicleIds.join(', ')}
              </strong>{' '}
              — valid solution preserved (no straight line fabricated)
            </span>
          </div>
        ) : null}
      </div>
    </div>
  )
}

export default GeographicRouteMap
