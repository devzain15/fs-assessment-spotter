"""Trip planning use case: routes → checkpoints → weather → risk → ranking."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

from django.conf import settings

from . import heatmap, recommend
from .analysis import Checkpoint, RouteSummary, apply_weather, build_checkpoints, summarise
from .geo import LatLon
from .path import RoutePath
from .risk import RiskLevel
from .routing import find_routes
from .weather import fetch_forecasts

# Weather is looked up on a lat/lon grid of cells rather than at each exact
# checkpoint: nearby checkpoints and overlapping routes share one forecast,
# and forecast models are no finer than ~0.1° anyway. The cells fetched are
# those the routes pass through, independent of the sampling interval, so
# switching between 10, 25 and 50 miles reuses the cached forecasts. Longer
# trips use a coarser grid to stay within
# ``settings.WEATHER_MAX_CHECKPOINT_LOCATIONS``; each checkpoint is still
# evaluated at its own arrival time.
SNAP_RESOLUTIONS_DEG = (0.1, 0.2, 0.25, 0.5, 1.0, 2.0)
ROUTE_SAMPLE_STEP_MI = 3.0


def plan_trip(
    origin: LatLon,
    destination: LatLon,
    departure: datetime,
    load_lb: float,
    interval_mi: int,
) -> dict:
    paths = find_routes(origin, destination)
    route_checkpoints = [build_checkpoints(path, departure, interval_mi) for path in paths]

    resolution, cells = _route_cells(paths)
    spacing, grid = heatmap.corridor_grid(paths)

    forecast_start = departure.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    longest_s = max(path.duration_s for path in paths)
    # +2: one hour of headroom for interpolation, one because departure was
    # rounded down to the hour.
    hours = max(heatmap.FORECAST_HOURS, math.ceil(longest_s / 3600) + 2)

    cells |= {_snap(c.point, resolution) for cps in route_checkpoints for c in cps}
    forecasts = fetch_forecasts([*cells, *grid], forecast_start, hours)

    names = [f"Route {chr(ord('A') + i)}" for i in range(len(paths))]
    candidates = []
    for name, path, checkpoints in zip(names, paths, route_checkpoints):
        for checkpoint in checkpoints:
            apply_weather(checkpoint, forecasts[_snap(checkpoint.point, resolution)], load_lb)
        candidates.append(recommend.Candidate(name, summarise(checkpoints), path.duration_s))

    ranked = recommend.rank(candidates)
    rank_of = {candidate.name: position for position, candidate in enumerate(ranked, start=1)}

    routes = [
        _serialise_route(name, path, checkpoints, candidate.summary, departure, rank_of[name])
        for name, path, checkpoints, candidate in zip(names, paths, route_checkpoints, candidates)
    ]
    return {
        "departure": departure.isoformat(),
        "load_lb": load_lb,
        "interval_mi": interval_mi,
        "routes": routes,
        "weather_sources": sorted({series.source for series in forecasts.values()}),
        "recommendation": {
            "route_id": ranked[0].name,
            "reason": recommend.explain(ranked),
            "advisory": recommend.advisory(ranked[0]),
        },
        "heatmap": {
            "start": forecast_start.isoformat(),
            "hours": heatmap.FORECAST_HOURS,
            "spacing_deg": spacing,
            "points": [
                {
                    "lat": lat,
                    "lon": lon,
                    **heatmap.grid_scores(forecasts[(lat, lon)], forecast_start, load_lb),
                }
                for lat, lon in grid
            ],
        },
    }


def _snap(point: LatLon, resolution: float) -> LatLon:
    return (
        round(round(point[0] / resolution) * resolution, 3),
        round(round(point[1] / resolution) * resolution, 3),
    )


def _route_cells(paths: list[RoutePath]) -> tuple[float, set[LatLon]]:
    """The finest grid whose cells along the routes fit the lookup budget."""
    samples = [point for path in paths for point in path.sample(ROUTE_SAMPLE_STEP_MI)]
    for resolution in SNAP_RESOLUTIONS_DEG:
        cells = {_snap(point, resolution) for point in samples}
        if len(cells) <= settings.WEATHER_MAX_CHECKPOINT_LOCATIONS:
            break
    return resolution, cells


def _serialise_route(
    name: str,
    path: RoutePath,
    checkpoints: list[Checkpoint],
    summary: RouteSummary,
    departure: datetime,
    rank: int,
) -> dict:
    # Simplify for display; tolerance grows gently with trip length.
    display = path.simplified(tolerance_mi=max(0.02, path.distance_mi / 20_000))
    return {
        "id": name,
        "name": name,
        "provider": path.provider,
        "rank": rank,
        "recommended": rank == 1,
        "distance_mi": round(path.distance_mi, 1),
        "duration_s": round(path.duration_s),
        "arrival": (departure + timedelta(seconds=path.duration_s)).isoformat(),
        "summary": {
            "miles_by_level": {level.slug: round(summary.miles(level), 1) for level in RiskLevel},
            "average_risk": round(summary.average_risk, 2),
            "max_level": summary.max_level.slug,
        },
        # The route line, cut into one piece per checkpoint so the map can
        # colour each stretch by its risk level.
        "segments": [
            {
                "level": checkpoint.assessment.level.slug,
                "coordinates": [
                    [round(lon, 5), round(lat, 5)]
                    for lat, lon in display.slice(checkpoint.start_mi, checkpoint.end_mi)
                ],
            }
            for checkpoint in checkpoints
        ],
        "checkpoints": [
            {
                "index": checkpoint.index,
                "mile": round(checkpoint.mile, 1),
                "lat": round(checkpoint.point[0], 5),
                "lon": round(checkpoint.point[1], 5),
                "eta": checkpoint.eta.isoformat(),
                "elapsed_s": round((checkpoint.eta - departure).total_seconds()),
                "weather": checkpoint.conditions.as_dict(),
                "risk": checkpoint.assessment.as_dict(),
            }
            for checkpoint in checkpoints
        ],
    }
