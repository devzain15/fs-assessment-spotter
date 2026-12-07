"""Hourly forecasts for many locations, with caching and a fallback source.

Open-Meteo is tried first: it returns many locations per request and splits
precipitation into rain and snow. Its free tier is rate-limited per IP
address, which on shared hosting can be exhausted by other tenants, so MET
Norway is used whenever Open-Meteo refuses or fails.
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, datetime

from django.core.cache import cache

from .errors import RateLimitedError, UpstreamError
from .forecast import Conditions, HourlySeries
from .geo import LatLon
from .weather_sources import met_norway, open_meteo

__all__ = ["Conditions", "HourlySeries", "fetch_forecasts"]

logger = logging.getLogger(__name__)

SOURCES = (open_meteo, met_norway)
CACHE_SECONDS = 30 * 60
RATE_LIMIT_COOLDOWN_SECONDS = 120


def fetch_forecasts(
    locations: list[LatLon], start: datetime, hours: int
) -> dict[LatLon, HourlySeries]:
    """Hourly forecasts covering ``start … start + hours`` for each location.

    The window actually fetched is widened to whole UTC days. Requests for the
    same day then share cache entries, so re-planning a trip with a different
    departure hour, load or sampling interval costs few or no new lookups.
    """
    day_start = start.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    needed_hours = (start - day_start).total_seconds() / 3600 + hours
    total_hours = math.ceil(needed_hours / 24) * 24
    window = f"{day_start:%Y%m%d}-{total_hours}"

    found: dict[LatLon, HourlySeries] = {}
    missing: list[LatLon] = []
    for location in dict.fromkeys(locations):
        cached = cache.get(_cache_key(location, window))
        if cached:
            found[location] = cached
        else:
            missing.append(location)

    if missing:
        for location, series in zip(missing, _fetch(missing, day_start, total_hours)):
            found[location] = series
            cache.set(_cache_key(location, window), series, CACHE_SECONDS)
    return found


def _fetch(locations: list[LatLon], start: datetime, hours: int) -> list[HourlySeries]:
    """Try each source in turn, skipping any that recently rate-limited us."""
    last_error: UpstreamError | None = None
    for source in SOURCES:
        cooldown_key = f"wx:cooldown:{source.NAME.lower().replace(' ', '-')}"
        if cache.get(cooldown_key):
            continue
        try:
            return source.fetch(locations, start, hours)
        except RateLimitedError as exc:
            cache.set(cooldown_key, True, RATE_LIMIT_COOLDOWN_SECONDS)
            last_error = exc
        except UpstreamError as exc:
            last_error = exc
        logger.warning("%s failed, trying next weather source: %s", source.NAME, last_error)
    raise UpstreamError(
        "Weather services are busy right now — please try again in a minute."
    ) from last_error


def _cache_key(location: LatLon, window: str) -> str:
    return f"wx:{location[0]:.3f}:{location[1]:.3f}:{window}"
