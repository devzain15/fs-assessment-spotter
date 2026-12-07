import maplibregl, {
  type ExpressionSpecification,
  type GeoJSONSource,
  type MapLayerMouseEvent,
} from "maplibre-gl";
import { useEffect, useRef, useState } from "react";

import { formatDayTime, formatDuration, formatMiles } from "../lib/format";
import { positionAt } from "../lib/geometry";
import { RISK_COLOR, RISK_LABEL, RISK_LEVELS } from "../lib/risk";
import type { Checkpoint, HeatLayer, Plan, Route } from "../types";

export interface CheckpointFocus {
  routeId: string;
  index: number;
}

interface Props {
  plan: Plan | null;
  selectedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
  /** Forecast hour after departure (fractional while animating). */
  hour: number;
  heatLayer: HeatLayer | null;
  focus: CheckpointFocus | null;
}

const BASEMAP_STYLE = "https://tiles.openfreemap.org/styles/positron";
const USA_VIEW = { center: [-98.5, 39.5] as [number, number], zoom: 3.4 };
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

// Heatmap kernel. Each grid point is drawn as a Gaussian blob whose radius is
// KERNEL_CELLS grid cells, scaled with zoom so it always covers the same
// ground. Summed over a square grid the blobs add up to
// 0.2785 × KERNEL_CELLS² (MapLibre's kernel, σ = radius / 3), so dividing by
// that makes the rendered density equal the local weather score instead of
// growing with point density.
const KERNEL_CELLS = 2;
const HEAT_INTENSITY = 1 / (0.2785 * KERNEL_CELLS ** 2);
const WORLD_PX_AT_ZOOM_0 = 512;

const LEVEL_COLOR: ExpressionSpecification = [
  "match",
  ["get", "level"],
  ...RISK_LEVELS.flatMap((level) => [level, RISK_COLOR[level]]),
  "#888888",
] as unknown as ExpressionSpecification;

// Density 0–1 is the risk score / 4, so the bands sit at 0.25 intervals.
const HEAT_COLOR: ExpressionSpecification = [
  "interpolate",
  ["linear"],
  ["heatmap-density"],
  0, "rgba(47,158,98,0)",
  0.04, "rgba(47,158,98,0.30)",
  0.125, "rgba(47,158,98,0.50)",
  0.375, "rgba(224,177,0,0.70)",
  0.625, "rgba(240,125,26,0.80)",
  0.875, "rgba(214,40,57,0.85)",
  1, "rgba(111,29,155,0.90)",
];

export default function MapView({
  plan,
  selectedRouteId,
  onSelectRoute,
  hour,
  heatLayer,
  focus,
}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const labelsRef = useRef(new Map<string, HTMLElement>());
  const truckRef = useRef<maplibregl.Marker | null>(null);
  const [ready, setReady] = useState(false);

  // Map event handlers are registered once, so they read the latest props here.
  const latest = useRef({ plan, onSelectRoute });
  latest.current = { plan, onSelectRoute };

  // --- Create the map once -------------------------------------------------
  useEffect(() => {
    const map = new maplibregl.Map({
      container: container.current!,
      style: BASEMAP_STYLE,
      ...USA_VIEW,
      attributionControl: { compact: true },
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

    const popup = new maplibregl.Popup({ closeButton: false, offset: 12, maxWidth: "260px" });
    popupRef.current = popup;

    const showCheckpoint = (event: MapLayerMouseEvent) => {
      const properties = event.features?.[0]?.properties;
      const route = latest.current.plan?.routes.find((r) => r.id === properties?.routeId);
      const checkpoint = route?.checkpoints[properties?.index];
      if (route && checkpoint) {
        popup
          .setLngLat([checkpoint.lon, checkpoint.lat])
          .setHTML(checkpointHtml(route, checkpoint))
          .addTo(map);
      }
    };
    const selectRoute = (event: MapLayerMouseEvent) => {
      const routeId = event.features?.[0]?.properties?.routeId;
      if (routeId) latest.current.onSelectRoute(routeId);
    };
    const pointer = (on: boolean) => () => {
      map.getCanvas().style.cursor = on ? "pointer" : "";
    };

    map.on("load", () => {
      addLayers(map);
      for (const layer of ["checkpoints", "checkpoints-other"]) {
        map.on("mouseenter", layer, showCheckpoint);
        map.on("click", layer, showCheckpoint);
        map.on("mouseenter", layer, pointer(true));
        map.on("mouseleave", layer, pointer(false));
        map.on("mouseleave", layer, () => popup.remove());
      }
      for (const layer of ["routes-other-hit", "checkpoints-other"]) {
        map.on("click", layer, selectRoute);
      }
      map.on("mouseenter", "routes-other-hit", pointer(true));
      map.on("mouseleave", "routes-other-hit", pointer(false));
      setReady(true);
    });

    return () => {
      map.remove();
      mapRef.current = null;
      setReady(false);
    };
  }, []);

  // --- Draw a new plan -----------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;

    popupRef.current?.remove();
    markersRef.current.forEach((marker) => marker.remove());
    markersRef.current = [];
    labelsRef.current.clear();

    const routes = plan?.routes ?? [];
    setData(map, "segments", segmentFeatures(routes));
    setData(map, "checkpoints", checkpointFeatures(routes));
    setData(map, "heat", heatFeatures(plan));
    map.removeFeatureState({ source: "heat" });
    if (!plan) return;

    // Blob radius in pixels at zoom 0; it doubles with every zoom level.
    const radius = (KERNEL_CELLS * plan.heatmap.spacing_deg * WORLD_PX_AT_ZOOM_0) / 360;
    map.setPaintProperty("heat", "heatmap-radius", [
      "interpolate", ["exponential", 2], ["zoom"], 0, radius, 22, radius * 2 ** 22,
    ]);

    const stops = routes[0].checkpoints;
    const ends: [Checkpoint, string][] = [
      [stops[0], "endpoint origin"],
      [stops[stops.length - 1], "endpoint destination"],
    ];
    for (const [stop, className] of ends) {
      markersRef.current.push(
        new maplibregl.Marker({ element: element(className) })
          .setLngLat([stop.lon, stop.lat])
          .addTo(map),
      );
    }
    // A summary pill on each route, placed where it is furthest from the others.
    for (const route of routes) {
      const anchor = labelAnchor(route, routes);
      const pill = routePill(route);
      pill.addEventListener("click", () => latest.current.onSelectRoute(route.id));
      labelsRef.current.set(route.id, pill);
      markersRef.current.push(
        new maplibregl.Marker({ element: pill }).setLngLat([anchor.lon, anchor.lat]).addTo(map),
      );
    }

    const bounds = new maplibregl.LngLatBounds();
    for (const route of routes) {
      for (const segment of route.segments) {
        for (const coordinate of segment.coordinates) bounds.extend(coordinate);
      }
    }
    map.fitBounds(bounds, {
      padding: { top: 70, bottom: 170, left: 60, right: 60 },
      duration: 900,
    });
  }, [plan, ready]);

  // --- Highlight the selected route ----------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const id = selectedRouteId ?? "";
    const isSelected: ExpressionSpecification = ["==", ["get", "routeId"], id];
    const isOther: ExpressionSpecification = ["!=", ["get", "routeId"], id];
    for (const layer of ["route-casing", "route-line", "checkpoints"]) {
      map.setFilter(layer, isSelected);
    }
    for (const layer of ["routes-other-casing", "routes-other", "routes-other-hit", "checkpoints-other"]) {
      map.setFilter(layer, isOther);
    }
    labelsRef.current.forEach((badge, routeId) => {
      badge.classList.toggle("selected", routeId === id);
    });
  }, [selectedRouteId, plan, ready]);

  // --- Heatmap at the chosen forecast hour ----------------------------------
  // Values live in feature state, so moving the slider only re-uploads a small
  // paint buffer — no re-parsing of the source — and stays smooth while playing.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.setLayoutProperty("heat", "visibility", plan && heatLayer ? "visible" : "none");
    if (!plan || !heatLayer) return;

    const lower = Math.min(Math.floor(hour), plan.heatmap.hours);
    const upper = Math.min(lower + 1, plan.heatmap.hours);
    const t = hour - lower;
    plan.heatmap.points.forEach((point, id) => {
      const series = point[heatLayer];
      const value = series[lower] + (series[upper] - series[lower]) * t;
      map.setFeatureState({ source: "heat", id }, { value });
    });
  }, [plan, hour, heatLayer, ready]);

  // --- Truck position at the chosen forecast hour ---------------------------
  useEffect(() => {
    const map = mapRef.current;
    const route = plan?.routes.find((r) => r.id === selectedRouteId);
    if (!map || !ready || !plan || !route) {
      truckRef.current?.remove();
      truckRef.current = null;
      return;
    }
    // Hour 0 is the top of the departure hour, which may precede departure.
    const lead = (Date.parse(plan.departure) - Date.parse(plan.heatmap.start)) / 1000;
    const position = positionAt(route, Math.max(0, hour * 3600 - lead));
    if (!position) {
      truckRef.current?.remove();
      truckRef.current = null;
      return;
    }
    if (!truckRef.current) {
      const truck = element("truck", "🚚");
      truck.title = "Truck position at this forecast hour";
      truckRef.current = new maplibregl.Marker({ element: truck }).setLngLat(position).addTo(map);
    } else {
      truckRef.current.setLngLat(position);
    }
  }, [plan, selectedRouteId, hour, ready]);

  // --- Fly to a checkpoint picked in the sidebar ----------------------------
  useEffect(() => {
    const map = mapRef.current;
    const route = plan?.routes.find((r) => r.id === focus?.routeId);
    const checkpoint = route?.checkpoints[focus?.index ?? -1];
    if (!map || !ready || !route || !checkpoint) return;
    const center: [number, number] = [checkpoint.lon, checkpoint.lat];
    map.easeTo({ center, zoom: Math.max(map.getZoom(), 7.5), duration: 700 });
    popupRef.current?.setLngLat(center).setHTML(checkpointHtml(route, checkpoint)).addTo(map);
  }, [focus, plan, ready]);

  return <div ref={container} className="map" />;
}

function addLayers(map: maplibregl.Map) {
  for (const id of ["heat", "segments", "checkpoints"]) {
    map.addSource(id, { type: "geojson", data: EMPTY });
  }
  const none: ExpressionSpecification = ["==", ["get", "routeId"], ""];
  const round = { "line-cap": "round", "line-join": "round" } as const;

  // The heatmap sits under the basemap's labels so place names stay readable.
  const firstLabel = map.getStyle().layers.find((layer) => layer.type === "symbol")?.id;
  map.addLayer(
    {
      id: "heat",
      type: "heatmap",
      source: "heat",
      paint: {
        "heatmap-weight": ["coalesce", ["feature-state", "value"], 0],
        "heatmap-intensity": HEAT_INTENSITY,
        "heatmap-color": HEAT_COLOR,
        "heatmap-opacity": 0.85,
      },
    },
    firstLabel,
  );

  // Routes that are not selected: thin and muted, but still coloured by risk.
  map.addLayer({
    id: "routes-other-casing", type: "line", source: "segments", filter: none, layout: round,
    paint: { "line-color": "#4b5a67", "line-width": 6, "line-opacity": 0.55 },
  });
  map.addLayer({
    id: "routes-other", type: "line", source: "segments", filter: none, layout: round,
    paint: { "line-color": LEVEL_COLOR, "line-width": 3, "line-opacity": 0.9 },
  });
  map.addLayer({
    id: "routes-other-hit", type: "line", source: "segments", filter: none,
    paint: { "line-color": "#000", "line-width": 18, "line-opacity": 0 },
  });
  map.addLayer({
    id: "checkpoints-other", type: "circle", source: "checkpoints", filter: none,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 2.5, 9, 5],
      "circle-color": LEVEL_COLOR,
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": 1,
    },
  });

  // The selected route: bold, each stretch coloured by its checkpoint's risk.
  map.addLayer({
    id: "route-casing", type: "line", source: "segments", filter: none, layout: round,
    paint: { "line-color": "#12222e", "line-width": 10 },
  });
  map.addLayer({
    id: "route-line", type: "line", source: "segments", filter: none, layout: round,
    paint: { "line-color": LEVEL_COLOR, "line-width": 6 },
  });
  map.addLayer({
    id: "checkpoints", type: "circle", source: "checkpoints", filter: none,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 4, 9, 8],
      "circle-color": LEVEL_COLOR,
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": 2,
    },
  });
}

function setData(map: maplibregl.Map, source: string, data: GeoJSON.FeatureCollection) {
  (map.getSource(source) as GeoJSONSource).setData(data);
}

function segmentFeatures(routes: Route[]): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: routes.flatMap((route) =>
      route.segments.map((segment) => ({
        type: "Feature" as const,
        properties: { routeId: route.id, level: segment.level },
        geometry: { type: "LineString" as const, coordinates: segment.coordinates },
      })),
    ),
  };
}

function checkpointFeatures(routes: Route[]): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: routes.flatMap((route) =>
      route.checkpoints.map((checkpoint) => ({
        type: "Feature" as const,
        properties: { routeId: route.id, index: checkpoint.index, level: checkpoint.risk.level },
        geometry: { type: "Point" as const, coordinates: [checkpoint.lon, checkpoint.lat] },
      })),
    ),
  };
}

function heatFeatures(plan: Plan | null): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: (plan?.heatmap.points ?? []).map((point, id) => ({
      type: "Feature" as const,
      id, // feature state is keyed by this id
      properties: {},
      geometry: { type: "Point" as const, coordinates: [point.lon, point.lat] },
    })),
  };
}

function element(className: string, text = ""): HTMLElement {
  const node = document.createElement("div");
  node.className = className;
  node.textContent = text;
  return node;
}

/** Map label for a route: letter, travel time, distance and worst risk. */
function routePill(route: Route): HTMLElement {
  const pill = element("route-label");
  pill.append(
    element("route-badge", route.id.slice(-1)),
    element("route-label-text", `${formatDuration(route.duration_s)} · ${formatMiles(route.distance_mi)}`),
  );
  const worst = element("route-label-risk", RISK_LABEL[route.summary.max_level]);
  worst.style.background = RISK_COLOR[route.summary.max_level];
  pill.append(worst);
  if (route.recommended) pill.append(element("route-label-star", "★ Best"));
  pill.title = `${route.name}: arrive ${formatDayTime(route.arrival)}`;
  return pill;
}

/** The checkpoint of `route` that is furthest from every other route. */
function labelAnchor(route: Route, routes: Route[]): Checkpoint {
  const others = routes.filter((other) => other !== route).flatMap((other) => other.checkpoints);
  const stops = route.checkpoints;
  // Stay clear of the ends, where all routes converge.
  const first = Math.floor(stops.length * 0.2);
  const last = Math.max(first + 1, Math.ceil(stops.length * 0.8));
  let best = stops[Math.floor(stops.length / 2)];
  let bestDistance = -1;
  for (const stop of stops.slice(first, last)) {
    const nearest = Math.min(
      ...others.map((other) => Math.hypot(other.lon - stop.lon, other.lat - stop.lat)),
    );
    if (nearest > bestDistance) [best, bestDistance] = [stop, nearest];
  }
  return best;
}

function checkpointHtml(route: Route, checkpoint: Checkpoint): string {
  const { weather, risk } = checkpoint;
  const chip = (level: Checkpoint["risk"]["level"]) =>
    `<span class="risk-chip" style="background:${RISK_COLOR[level]}">${RISK_LABEL[level]}</span>`;
  const row = (name: string, value: string, level: Checkpoint["risk"]["level"]) =>
    `<tr><th>${name}</th><td>${value}</td><td>${chip(level)}</td></tr>`;
  return `
    <div class="checkpoint-popup">
      <div class="popup-title">${route.name} · mile ${Math.round(checkpoint.mile)}</div>
      <div class="popup-eta">ETA ${formatDayTime(checkpoint.eta)} · ${Math.round(weather.temp_f)}°F</div>
      <table>
        ${row("Wind", `${Math.round(weather.wind_mph)} mph <small>gusts ${Math.round(weather.gust_mph)}</small>`, risk.wind)}
        ${row("Rain", `${weather.rain_in_hr.toFixed(2)} in/hr`, risk.rain)}
        ${row("Snow", `${weather.snow_in_hr.toFixed(1)} in/hr`, risk.snow)}
      </table>
      <div class="popup-overall">Overall ${chip(risk.level)}</div>
      ${risk.load_adjusted ? '<div class="popup-note">Wind risk raised by the load-weight rule.</div>' : ""}
    </div>`;
}
