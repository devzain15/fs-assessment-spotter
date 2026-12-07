"""A drivable route as a polyline with distance and time at every vertex."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

from .geo import LatLon, haversine_mi, lerp_point, simplify_indices


@dataclass
class RoutePath:
    points: list[LatLon]
    cum_mi: list[float]  # miles travelled when reaching each point
    cum_s: list[float]  # seconds elapsed when reaching each point
    provider: str

    @classmethod
    def from_segments(
        cls, points: list[LatLon], segment_seconds: list[float], provider: str
    ) -> RoutePath:
        """Build from a shape and the travel time of each shape segment."""
        cum_mi, cum_s = [0.0], [0.0]
        for i in range(1, len(points)):
            cum_mi.append(cum_mi[-1] + haversine_mi(points[i - 1], points[i]))
            cum_s.append(cum_s[-1] + segment_seconds[i - 1])
        return cls(points, cum_mi, cum_s, provider)

    @property
    def distance_mi(self) -> float:
        return self.cum_mi[-1]

    @property
    def duration_s(self) -> float:
        return self.cum_s[-1]

    def locate(self, mile: float) -> tuple[LatLon, float]:
        """Position and elapsed seconds after driving ``mile`` miles."""
        mile = max(0.0, min(mile, self.distance_mi))
        i = min(bisect_right(self.cum_mi, mile), len(self.points) - 1)
        span = self.cum_mi[i] - self.cum_mi[i - 1]
        t = (mile - self.cum_mi[i - 1]) / span if span > 0 else 0.0
        point = lerp_point(self.points[i - 1], self.points[i], t)
        seconds = self.cum_s[i - 1] + (self.cum_s[i] - self.cum_s[i - 1]) * t
        return point, seconds

    def slice(self, start_mi: float, end_mi: float) -> list[LatLon]:
        """The stretch of the polyline between two mile markers."""
        first = bisect_right(self.cum_mi, start_mi)
        last = bisect_right(self.cum_mi, end_mi)
        inner = self.points[first:last]
        return [self.locate(start_mi)[0], *inner, self.locate(end_mi)[0]]

    def sample(self, step_mi: float) -> list[LatLon]:
        """Evenly spaced points along the route, endpoints included."""
        count = max(1, round(self.distance_mi / step_mi))
        return [self.locate(self.distance_mi * i / count)[0] for i in range(count + 1)]

    def simplified(self, tolerance_mi: float) -> RoutePath:
        """A lighter copy for display that keeps mile/time values intact."""
        keep = simplify_indices(self.points, tolerance_mi)
        return RoutePath(
            [self.points[i] for i in keep],
            [self.cum_mi[i] for i in keep],
            [self.cum_s[i] for i in keep],
            self.provider,
        )
