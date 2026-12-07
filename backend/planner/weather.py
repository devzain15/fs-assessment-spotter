"""Hourly forecasts from Open-Meteo (no API key required).

Forecasts are fetched for many locations per request and cached, so the same
data serves both the route checkpoints and the corridor heatmap.
"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import requests
from django.conf import settings
from django.core.cache import cache

from .errors import UpstreamError
from .geo import LatLon
from .http import session

HOURLY_VARIABLES = (
    "wind_speed_10m",
    "wind_gusts_10m",
    "rain",
    "showers",
    "snowfall",
    "temperature_2m",
)
LOCATIONS_PER_REQUEST = 100
MAX_PARALLEL_REQUESTS = 4
CACHE_SECONDS = 30 * 60


@dataclass(frozen=True)
class Conditions:
    wind_mph: float  # sustained wind at 10 m
    gust_mph: float
    rain_in_hr: float  # liquid rain + showers
    snow_in_hr: float
    temp_f: float

    def as_dict(self) -> dict:
        return {
            "wind_mph": round(self.wind_mph, 1),
            "gust_mph": round(self.gust_mph, 1),
            "rain_in_hr": round(self.rain_in_hr, 3),
            "snow_in_hr": round(self.snow_in_hr, 3),
            "temp_f": round(self.temp_f, 1),
        }


@dataclass(frozen=True)
class HourlySeries:
    """Forecast for one location; index ``i`` is ``start + i`` hours (UTC)."""

    start: int  # epoch seconds of the first hour
    wind: list[float]
    gust: list[float]
    rain: list[float]
    snow: list[float]
    temp: list[float]

    def at(self, when: datetime) -> Conditions:
        """Conditions at an arbitrary instant.

        Wind and temperature are instantaneous values, so they are linearly
        interpolated between the two surrounding hours. Precipitation values
        are totals for the hour *ending* at each timestamp, so the rate at
        ``when`` is the value of the hour that contains it.
        """
        last = len(self.wind) - 1
        hours = min(max((when.timestamp() - self.start) / 3600, 0.0), float(last))
        lower = int(hours)
        upper = min(lower + 1, last)
        t = hours - lower

        def lerp(values: list[float]) -> float:
            return values[lower] + (values[upper] - values[lower]) * t

        containing = min(math.ceil(hours), last)
        return Conditions(
            wind_mph=lerp(self.wind),
            gust_mph=lerp(self.gust),
            rain_in_hr=self.rain[containing],
            snow_in_hr=self.snow[containing],
            temp_f=lerp(self.temp),
        )


def fetch_forecasts(
    locations: list[LatLon], start: datetime, hours: int
) -> dict[LatLon, HourlySeries]:
    """Fetch ``hours + 1`` hourly values from ``start`` for each location."""
    start = start.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=hours)
    window = f"{start:%Y%m%d%H}-{hours}"

    found: dict[LatLon, HourlySeries] = {}
    missing: list[LatLon] = []
    for location in dict.fromkeys(locations):
        cached = cache.get(_cache_key(location, window))
        if cached:
            found[location] = cached
        else:
            missing.append(location)

    chunks = [
        missing[i : i + LOCATIONS_PER_REQUEST]
        for i in range(0, len(missing), LOCATIONS_PER_REQUEST)
    ]
    if chunks:
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REQUESTS) as pool:
            for chunk, series in zip(
                chunks, pool.map(lambda c: _fetch_chunk(c, start, end), chunks)
            ):
                for location, item in zip(chunk, series):
                    found[location] = item
                    cache.set(_cache_key(location, window), item, CACHE_SECONDS)
    return found


def _cache_key(location: LatLon, window: str) -> str:
    return f"wx:{location[0]:.3f}:{location[1]:.3f}:{window}"


def _fetch_chunk(chunk: list[LatLon], start: datetime, end: datetime) -> list[HourlySeries]:
    params = {
        "latitude": ",".join(f"{lat:.3f}" for lat, _ in chunk),
        "longitude": ",".join(f"{lon:.3f}" for _, lon in chunk),
        "hourly": ",".join(HOURLY_VARIABLES),
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "temperature_unit": "fahrenheit",
        "timeformat": "unixtime",
        "timezone": "GMT",
        "start_hour": f"{start:%Y-%m-%dT%H:00}",
        "end_hour": f"{end:%Y-%m-%dT%H:00}",
    }
    try:
        response = session.get(
            settings.OPEN_METEO_URL, params=params, timeout=settings.UPSTREAM_TIMEOUT
        )
    except requests.RequestException as exc:
        raise UpstreamError(f"Weather service unreachable: {exc}") from exc

    if response.status_code == 429:
        raise UpstreamError("Weather service rate limit reached — please retry in a minute")
    if not response.ok:
        raise UpstreamError(f"Weather service error ({response.status_code})")

    payload = response.json()
    if isinstance(payload, dict):  # a single location is not wrapped in a list
        payload = [payload]
    return [_to_series(item["hourly"]) for item in payload]


def _to_series(hourly: dict) -> HourlySeries:
    def column(name: str) -> list[float]:
        # Hours beyond the model horizon come back as null.
        return [value or 0.0 for value in hourly[name]]

    return HourlySeries(
        start=hourly["time"][0],
        wind=column("wind_speed_10m"),
        gust=column("wind_gusts_10m"),
        rain=[rain + showers for rain, showers in zip(column("rain"), column("showers"))],
        snow=column("snowfall"),
        temp=column("temperature_2m"),
    )
