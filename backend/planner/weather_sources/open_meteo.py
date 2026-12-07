"""Open-Meteo: the primary forecast source. Many locations per request."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import requests
from django.conf import settings

from ..errors import RateLimitedError, UpstreamError
from ..forecast import HourlySeries
from ..geo import LatLon
from ..http import session

NAME = "Open-Meteo"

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


def fetch(locations: list[LatLon], start: datetime, hours: int) -> list[HourlySeries]:
    end = start + timedelta(hours=hours)
    chunks = [
        locations[i : i + LOCATIONS_PER_REQUEST]
        for i in range(0, len(locations), LOCATIONS_PER_REQUEST)
    ]
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REQUESTS) as pool:
        results = pool.map(lambda chunk: _fetch_chunk(chunk, start, end), chunks)
        return [series for chunk in results for series in chunk]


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
        raise UpstreamError(f"{NAME} unreachable: {exc}") from exc

    if response.status_code == 429:
        raise RateLimitedError(f"{NAME} rate limit reached")
    if not response.ok:
        raise UpstreamError(f"{NAME} error ({response.status_code})")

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
        source=NAME,
    )
