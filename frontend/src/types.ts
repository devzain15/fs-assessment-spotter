/** Shapes of the Django API's JSON (see backend/planner/services.py). */

export type RiskLevel = "low" | "moderate" | "high" | "severe" | "no_travel";

export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export interface Weather {
  wind_mph: number;
  gust_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  temp_f: number;
}

export interface Risk {
  level: RiskLevel;
  wind: RiskLevel;
  rain: RiskLevel;
  snow: RiskLevel;
  /** Which conditions set the overall level. */
  drivers: ("wind" | "rain" | "snow")[];
  /** True when the load rule raised the wind level. */
  load_adjusted: boolean;
}

export interface Checkpoint {
  index: number;
  mile: number;
  lat: number;
  lon: number;
  eta: string;
  elapsed_s: number;
  weather: Weather;
  risk: Risk;
}

export interface RouteSegment {
  level: RiskLevel;
  coordinates: [number, number][];
}

export interface RouteSummary {
  miles_by_level: Record<RiskLevel, number>;
  average_risk: number;
  max_level: RiskLevel;
}

export interface Route {
  id: string;
  name: string;
  provider: string;
  rank: number;
  recommended: boolean;
  distance_mi: number;
  duration_s: number;
  arrival: string;
  summary: RouteSummary;
  segments: RouteSegment[];
  checkpoints: Checkpoint[];
}

export type HeatLayer = "risk" | "wind" | "rain" | "snow";

export type HeatPoint = { lat: number; lon: number } & Record<HeatLayer, number[]>;

export interface Heatmap {
  /** Time of forecast hour 0 (departure, rounded down to the hour). */
  start: string;
  hours: number;
  spacing_deg: number;
  points: HeatPoint[];
}

export interface Plan {
  departure: string;
  load_lb: number;
  interval_mi: number;
  routes: Route[];
  /** Forecast providers the weather came from. */
  weather_sources: string[];
  recommendation: { route_id: string; reason: string; advisory: string | null };
  heatmap: Heatmap;
}

export interface TripRequest {
  origin: Place;
  destination: Place;
  departure: string;
  load_lb: number;
  interval_mi: number;
}
