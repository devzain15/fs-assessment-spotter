"""Valhalla routing (truck profile) — the primary provider.

Uses the public FOSSGIS-hosted instance by default, which needs no API key.
"""

from __future__ import annotations

import requests
from django.conf import settings

from ..errors import NoRouteError, UpstreamError
from ..geo import LatLon, decode_polyline, haversine_mi
from ..http import session
from ..path import RoutePath

NAME = "valhalla"
# The public server refuses truck routes much beyond 1,500 km.
MAX_STRAIGHT_LINE_MI = 850
DISTANCE_LIMIT_ERROR = 154  # "Path distance exceeds the max distance limit"

# Via points are snapped to a main road so a detour never wanders onto a
# residential street, and searched for well beyond the default radius.
_VIA_OPTIONS = {
    "type": "through",
    "search_cutoff": 100_000,
    "search_filter": {"min_road_class": "primary"},
}


def fetch_routes(origin: LatLon, destination: LatLon, via: LatLon | None = None) -> list[RoutePath]:
    """Return the best route plus any alternates Valhalla offers.

    Alternates are only available for plain A→B requests, so a request with a
    ``via`` point yields exactly one route.
    """
    locations = [_location(origin)]
    if via:
        locations.append({**_location(via), **_VIA_OPTIONS})
    locations.append(_location(destination))

    body = {
        "locations": locations,
        "costing": "truck",
        "units": "miles",
        "directions_type": "maneuvers",
    }
    if not via:
        body["alternates"] = 2

    try:
        response = session.post(
            f"{settings.VALHALLA_URL}/route", json=body, timeout=settings.UPSTREAM_TIMEOUT
        )
    except requests.RequestException as exc:
        raise UpstreamError(f"Routing service unreachable: {exc}") from exc

    if response.status_code == 400:
        code, message = _error(response)
        if code == DISTANCE_LIMIT_ERROR:
            # A limit of this public server, not a property of the trip.
            raise UpstreamError(message)
        # Valhalla reports "no path" and unroutable locations as 400s.
        raise NoRouteError(message)
    if not response.ok:
        raise UpstreamError(f"Routing service error ({response.status_code})")

    data = response.json()
    trips = [data["trip"], *(alt["trip"] for alt in data.get("alternates", []))]
    return [_to_path(trip) for trip in trips]


def _location(point: LatLon) -> dict:
    return {"lat": point[0], "lon": point[1]}


def _error(response: requests.Response) -> tuple[int | None, str]:
    try:
        body = response.json()
    except ValueError:
        return None, "No route found"
    return body.get("error_code"), body.get("error", "No route found")


def _to_path(trip: dict) -> RoutePath:
    """Flatten a trip's legs into one shape with a travel time per segment.

    Valhalla reports time per maneuver; within a maneuver the time is spread
    over its shape segments in proportion to their length.
    """
    points: list[LatLon] = []
    segment_seconds: list[float] = []
    for leg in trip["legs"]:
        shape = decode_polyline(leg["shape"], precision=6)
        lengths = [haversine_mi(shape[i], shape[i + 1]) for i in range(len(shape) - 1)]
        seconds = [0.0] * len(lengths)
        for maneuver in leg["maneuvers"]:
            begin, end = maneuver["begin_shape_index"], maneuver["end_shape_index"]
            total = sum(lengths[begin:end])
            for i in range(begin, end):
                share = lengths[i] / total if total else 1 / (end - begin)
                seconds[i] = maneuver["time"] * share
        if points:  # consecutive legs share their joining vertex
            shape = shape[1:]
        points.extend(shape)
        segment_seconds.extend(seconds)
    return RoutePath.from_segments(points, segment_seconds, NAME)
