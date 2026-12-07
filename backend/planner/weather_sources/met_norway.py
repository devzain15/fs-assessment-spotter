"""MET Norway Locationforecast: the fallback forecast source.

Global, keyless, one location per request. It differs from Open-Meteo in
three ways that are handled here:

* Values are metric and are converted to mph, inches and °F.
* Precipitation is a single liquid amount with no rain/snow split. At or
  below ``SNOW_MAX_TEMP_C`` it is treated as snow, converted to depth with
  the standard 10:1 snow-to-liquid ratio.
* Data is hourly for about 2.5 days and 6-hourly after that; later hours
  are interpolated (wind, temperature) or averaged (precipitation).
* Gusts are not available outside the Nordic region; sustained wind is
  reported in their place.
"""

from __future__ import annotations

from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
from django.conf import settings

from ..errors import RateLimitedError, UpstreamError
from ..forecast import HourlySeries
from ..geo import LatLon
from ..http import session

NAME = "MET Norway"

MAX_PARALLEL_REQUESTS = 10
MPH_PER_MS = 2.23694
MM_PER_INCH = 25.4
SNOW_MAX_TEMP_C = 1.0
SNOW_TO_LIQUID_RATIO = 10.0


def fetch(locations: list[LatLon], start: datetime, hours: int) -> list[HourlySeries]:
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REQUESTS) as pool:
        return list(pool.map(lambda location: _fetch_one(location, start, hours), locations))


def _fetch_one(location: LatLon, start: datetime, hours: int) -> HourlySeries:
    try:
        response = session.get(
            settings.MET_NORWAY_URL,
            params={"lat": f"{location[0]:.3f}", "lon": f"{location[1]:.3f}"},
            timeout=settings.UPSTREAM_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise UpstreamError(f"{NAME} unreachable: {exc}") from exc

    if response.status_code == 429:
        raise RateLimitedError(f"{NAME} rate limit reached")
    if not response.ok:
        raise UpstreamError(f"{NAME} error ({response.status_code})")
    return to_series(response.json()["properties"]["timeseries"], start, hours)


def to_series(timeseries: list[dict], start: datetime, hours: int) -> HourlySeries:
    """Resample MET's time series onto the hourly grid ``start … start+hours``."""
    start_epoch = int(start.timestamp())
    times = [datetime.fromisoformat(entry["time"]).timestamp() for entry in timeseries]
    details = [entry["data"]["instant"]["details"] for entry in timeseries]

    def entry_before(epoch: float) -> int:
        return max(0, bisect_right(times, epoch) - 1)

    def instant(name: str, epoch: float, default: float = 0.0) -> float:
        """Linear interpolation of an instantaneous value, clamped at the ends."""
        i = entry_before(epoch)
        j = min(i + 1, len(times) - 1)
        a = details[i].get(name, default)
        b = details[j].get(name, default)
        span = times[j] - times[i]
        t = min(max((epoch - times[i]) / span, 0.0), 1.0) if span > 0 else 0.0
        return a + (b - a) * t

    def liquid_mm(epoch: float) -> float:
        """Precipitation in the hour ending at ``epoch``."""
        data = timeseries[entry_before(epoch - 3600)]["data"]
        if "next_1_hours" in data:
            return data["next_1_hours"]["details"].get("precipitation_amount", 0.0)
        if "next_6_hours" in data:
            return data["next_6_hours"]["details"].get("precipitation_amount", 0.0) / 6
        return 0.0

    wind, gust, rain, snow, temp = [], [], [], [], []
    for hour in range(hours + 1):
        epoch = start_epoch + hour * 3600
        celsius = instant("air_temperature", epoch)
        speed = instant("wind_speed", epoch) * MPH_PER_MS
        liquid_in = liquid_mm(epoch) / MM_PER_INCH
        snowing = celsius <= SNOW_MAX_TEMP_C

        wind.append(speed)
        gust.append(max(speed, instant("wind_speed_of_gust", epoch) * MPH_PER_MS))
        rain.append(0.0 if snowing else liquid_in)
        snow.append(liquid_in * SNOW_TO_LIQUID_RATIO if snowing else 0.0)
        temp.append(celsius * 9 / 5 + 32)

    return HourlySeries(start_epoch, wind, gust, rain, snow, temp, source=NAME)
