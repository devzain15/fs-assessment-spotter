"""Synthetic routes and forecasts shared by the tests."""

from datetime import UTC, datetime

from planner.path import RoutePath
from planner.weather import HourlySeries

DEPARTURE = datetime(2026, 1, 10, 8, 0, tzinfo=UTC)
MILES_PER_DEGREE = 69.0934  # of latitude, on the sphere used by haversine_mi


def straight_path(miles: float, mph: float = 50.0, lon: float = -97.0) -> RoutePath:
    """A route due north along a meridian at constant speed."""
    steps = 200
    degrees = miles / MILES_PER_DEGREE
    points = [(30 + degrees * i / steps, lon) for i in range(steps + 1)]
    seconds = [miles / mph * 3600 / steps] * steps
    return RoutePath.from_segments(points, seconds, "test")


def flat_series(hours: int = 10, start: datetime = DEPARTURE, **overrides) -> HourlySeries:
    """A calm forecast, with any column replaced via keyword arguments."""
    values = {name: [0.0] * hours for name in ("wind", "gust", "rain", "snow", "temp")}
    values.update(overrides)
    return HourlySeries(start=int(start.timestamp()), **values)
