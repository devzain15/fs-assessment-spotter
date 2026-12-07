"""Small geodesy helpers: distances, polyline decoding and line simplification.

Points are ``(lat, lon)`` tuples in degrees throughout the backend; they are
only flipped to GeoJSON ``[lon, lat]`` order when serialising a response.
"""

from __future__ import annotations

import math

LatLon = tuple[float, float]

EARTH_RADIUS_MI = 3958.7613
MILES_PER_DEG_LAT = 69.0


def haversine_mi(a: LatLon, b: LatLon) -> float:
    """Great-circle distance between two points, in miles."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def lerp_point(a: LatLon, b: LatLon, t: float) -> LatLon:
    """Linear interpolation; accurate enough between adjacent route vertices."""
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def decode_polyline(encoded: str, precision: int = 6) -> list[LatLon]:
    """Decode a Google-style encoded polyline into ``(lat, lon)`` points."""
    factor = 10**precision
    points: list[LatLon] = []
    index = lat = lon = 0
    length = len(encoded)
    while index < length:
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append((lat / factor, lon / factor))
    return points


def offset_point(origin: LatLon, toward: LatLon, anchor: LatLon, miles: float) -> LatLon:
    """Move ``anchor`` sideways, perpendicular to the origin→toward direction.

    Positive ``miles`` shifts to the left of the direction of travel. Uses a
    local flat-earth approximation, which is fine for picking a via point.
    """
    cos_lat = math.cos(math.radians(anchor[0]))
    dx = (toward[1] - origin[1]) * cos_lat
    dy = toward[0] - origin[0]
    norm = math.hypot(dx, dy) or 1.0
    # Rotate the unit direction 90° counter-clockwise.
    px, py = -dy / norm, dx / norm
    degrees = miles / MILES_PER_DEG_LAT
    return (anchor[0] + py * degrees, anchor[1] + px * degrees / max(cos_lat, 0.01))


def simplify_indices(points: list[LatLon], tolerance_mi: float) -> list[int]:
    """Ramer–Douglas–Peucker; returns the indices of the points to keep."""
    count = len(points)
    if count <= 2:
        return list(range(count))

    cos_lat = math.cos(math.radians(points[count // 2][0]))
    xs = [p[1] * cos_lat * MILES_PER_DEG_LAT for p in points]
    ys = [p[0] * MILES_PER_DEG_LAT for p in points]
    tolerance_sq = tolerance_mi * tolerance_mi

    keep = bytearray(count)
    keep[0] = keep[-1] = 1
    stack = [(0, count - 1)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        ax, ay = xs[first], ys[first]
        dx, dy = xs[last] - ax, ys[last] - ay
        seg_sq = dx * dx + dy * dy
        worst, worst_sq = -1, tolerance_sq
        for i in range(first + 1, last):
            px, py = xs[i] - ax, ys[i] - ay
            if seg_sq:
                t = max(0.0, min(1.0, (px * dx + py * dy) / seg_sq))
                px, py = px - t * dx, py - t * dy
            dist_sq = px * px + py * py
            if dist_sq > worst_sq:
                worst, worst_sq = i, dist_sq
        if worst != -1:
            keep[worst] = 1
            stack.append((first, worst))
            stack.append((worst, last))
    return [i for i in range(count) if keep[i]]


class PointIndex:
    """Grid-bucketed points for fast "what is within r miles of here?" queries.

    Works in a local flat projection, which is accurate enough for the short
    radii (a few miles) it is used with.
    """

    def __init__(self, points: list[LatLon], radius_mi: float):
        self.radius = radius_mi
        self._cos_lat = math.cos(math.radians(points[len(points) // 2][0])) if points else 1.0
        self._cells: dict[tuple[int, int], list[tuple[int, float, float]]] = {}
        for index, point in enumerate(points):
            x, y = self._project(point)
            self._cells.setdefault(self._cell(x, y), []).append((index, x, y))

    def _project(self, point: LatLon) -> tuple[float, float]:
        return point[1] * self._cos_lat * MILES_PER_DEG_LAT, point[0] * MILES_PER_DEG_LAT

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return math.floor(x / self.radius), math.floor(y / self.radius)

    def near(self, point: LatLon) -> list[int]:
        """Indices of the indexed points within the radius of ``point``."""
        x, y = self._project(point)
        cx, cy = self._cell(x, y)
        limit = self.radius * self.radius
        return [
            index
            for i in (cx - 1, cx, cx + 1)
            for j in (cy - 1, cy, cy + 1)
            for index, px, py in self._cells.get((i, j), ())
            if (px - x) ** 2 + (py - y) ** 2 <= limit
        ]
