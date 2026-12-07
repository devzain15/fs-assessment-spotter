"""OSRM routing — keyless fallback used when Valhalla is unavailable.

The public OSRM demo only has a car profile. Its speeds are conservative
enough to stand in for a truck, so durations are used as reported.
"""

from __future__ import annotations

import requests
from django.conf import settings

from ..errors import NoRouteError, UpstreamError
from ..geo import LatLon, decode_polyline
from ..http import session
from ..path import RoutePath

NAME = "osrm"
MAX_STRAIGHT_LINE_MI = float("inf")


def fetch_routes(origin: LatLon, destination: LatLon, via: LatLon | None = None) -> list[RoutePath]:
    stops = [origin, via, destination] if via else [origin, destination]
    coordinates = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in stops)
    params = {
        "overview": "full",
        "geometries": "polyline6",
        "annotations": "duration",
        "continue_straight": "true",
        "alternatives": "false" if via else "3",
    }
    try:
        response = session.get(
            f"{settings.OSRM_URL}/route/v1/driving/{coordinates}",
            params=params,
            timeout=settings.UPSTREAM_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise UpstreamError(f"Routing service unreachable: {exc}") from exc

    if response.status_code == 400:
        raise NoRouteError("No route found between these places")
    if not response.ok:
        raise UpstreamError(f"Routing service error ({response.status_code})")
    return [_to_path(route) for route in response.json().get("routes", [])]


def _to_path(route: dict) -> RoutePath:
    points = decode_polyline(route["geometry"], precision=6)
    seconds = [duration for leg in route["legs"] for duration in leg["annotation"]["duration"]]
    # Guard against a rare off-by-one between geometry and annotations.
    seconds = (seconds + [0.0] * len(points))[: len(points) - 1]
    return RoutePath.from_segments(points, seconds, NAME)
