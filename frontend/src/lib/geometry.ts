import type { Route } from "../types";

type Position = [number, number];

interface Line {
  points: Position[];
  /** Cumulative length at each point, in arbitrary planar units. */
  cumulative: number[];
}

// Flattening a route is done once; the slider asks for positions every frame.
const lines = new WeakMap<Route, Line>();

function lineOf(route: Route): Line {
  let line = lines.get(route);
  if (!line) {
    const points = route.segments.flatMap((segment) => segment.coordinates);
    const cumulative = [0];
    for (let i = 1; i < points.length; i++) {
      cumulative.push(cumulative[i - 1] + planarDistance(points[i - 1], points[i]));
    }
    line = { points, cumulative };
    lines.set(route, line);
  }
  return line;
}

/** Where the truck is on a route `elapsedSeconds` after departure. */
export function positionAt(route: Route, elapsedSeconds: number): Position | null {
  if (elapsedSeconds < 0 || elapsedSeconds > route.duration_s) return null;

  // Time → mile, using the checkpoints' ETAs.
  const stops = route.checkpoints;
  let next = stops.findIndex((stop) => stop.elapsed_s >= elapsedSeconds);
  if (next <= 0) next = 1;
  const a = stops[next - 1];
  const b = stops[next];
  const span = b.elapsed_s - a.elapsed_s;
  const mile = a.mile + (span > 0 ? (elapsedSeconds - a.elapsed_s) / span : 0) * (b.mile - a.mile);

  // Mile → position along the route line.
  const { points, cumulative } = lineOf(route);
  const target = (mile / route.distance_mi) * cumulative[cumulative.length - 1];
  let i = 1;
  while (i < points.length - 1 && cumulative[i] < target) i++;
  const length = cumulative[i] - cumulative[i - 1];
  const t = length > 0 ? (target - cumulative[i - 1]) / length : 0;
  return [
    points[i - 1][0] + (points[i][0] - points[i - 1][0]) * t,
    points[i - 1][1] + (points[i][1] - points[i - 1][1]) * t,
  ];
}

function planarDistance(a: Position, b: Position): number {
  const scale = Math.cos(((a[1] + b[1]) / 2) * (Math.PI / 180));
  return Math.hypot((b[0] - a[0]) * scale, b[1] - a[1]);
}
