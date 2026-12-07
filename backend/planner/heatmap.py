"""Weather grid covering the corridor around the routes, for the heatmap."""

from __future__ import annotations

import math
from datetime import datetime

from django.conf import settings

from .forecast import HourlySeries
from .geo import MILES_PER_DEG_LAT, LatLon
from .path import RoutePath
from .risk import rain_score, snow_score, wind_score

FORECAST_HOURS = 48
# Candidate grid spacings in degrees of longitude, finest first. The finest
# one that keeps the corridor within ``settings.HEATMAP_MAX_POINTS`` is used, so short trips get a
# detailed grid and coast-to-coast trips a coarser one.
SPACINGS_DEG = (0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0)
CORRIDOR_CELLS = 2  # grid cells kept on each side of a route
MAX_SCORE = 4.0


def corridor_grid(paths: list[RoutePath]) -> tuple[float, list[LatLon]]:
    """Grid points within a few cells of any route. Returns (spacing, points).

    The grid is square on the map: latitude spacing is shrunk by cos(lat) to
    match the longitude spacing in ground distance.
    """
    mid_lat = sum(path.points[len(path.points) // 2][0] for path in paths) / len(paths)
    cos_lat = max(math.cos(math.radians(mid_lat)), 0.2)
    offsets = [
        (di, dj)
        for di in range(-CORRIDOR_CELLS, CORRIDOR_CELLS + 1)
        for dj in range(-CORRIDOR_CELLS, CORRIDOR_CELLS + 1)
        if di * di + dj * dj <= CORRIDOR_CELLS * CORRIDOR_CELLS + 1
    ]

    for spacing in SPACINGS_DEG:
        lat_step = spacing * cos_lat
        step_mi = spacing * cos_lat * MILES_PER_DEG_LAT / 2
        cells: set[tuple[int, int]] = set()
        for path in paths:
            for lat, lon in path.sample(step_mi):
                i, j = round(lon / spacing), round(lat / lat_step)
                cells.update((i + di, j + dj) for di, dj in offsets)
            if len(cells) > settings.HEATMAP_MAX_POINTS:
                break
        if len(cells) <= settings.HEATMAP_MAX_POINTS:
            break

    points = [(round(j * lat_step, 3), round(i * spacing, 3)) for i, j in sorted(cells)]
    return spacing, points


def grid_scores(series: HourlySeries, start: datetime, load_lb: float) -> dict[str, list[float]]:
    """Hourly 0–1 intensities for each heatmap layer at one grid point.

    Hour ``h`` describes conditions ``h`` hours after ``start``. The values
    are the continuous risk scores from ``risk.py`` scaled to 0–1, so the
    heatmap colours line up with the Low → No Travel bands.
    """
    first = round(series.index_of(start))
    last = len(series.wind) - 1
    hours = [min(first + h, last) for h in range(FORECAST_HOURS + 1)]
    wind = [wind_score(series.wind[h], load_lb) for h in hours]
    rain = [rain_score(series.rain[h]) for h in hours]
    snow = [snow_score(series.snow[h]) for h in hours]
    risk = [max(values) for values in zip(wind, rain, snow)]

    def scaled(values: list[float]) -> list[float]:
        return [round(value / MAX_SCORE, 3) for value in values]

    return {"risk": scaled(risk), "wind": scaled(wind), "rain": scaled(rain), "snow": scaled(snow)}
