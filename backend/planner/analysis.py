"""Turn a route into checkpoints, then score it against the forecast."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .forecast import Conditions, HourlySeries
from .geo import LatLon
from .path import RoutePath
from .risk import Assessment, RiskLevel, assess


@dataclass
class Checkpoint:
    index: int
    mile: float
    point: LatLon
    eta: datetime
    # The stretch of road this checkpoint's weather is taken to represent:
    # halfway back to the previous checkpoint, halfway on to the next.
    start_mi: float
    end_mi: float
    conditions: Conditions | None = None
    assessment: Assessment | None = None

    @property
    def span_mi(self) -> float:
        return self.end_mi - self.start_mi


@dataclass
class RouteSummary:
    miles_by_level: dict[RiskLevel, float] = field(default_factory=dict)
    average_risk: float = 0.0  # mile-weighted mean level, 0 (Low) – 4 (No Travel)
    max_level: RiskLevel = RiskLevel.LOW

    def miles(self, level: RiskLevel) -> float:
        return self.miles_by_level.get(level, 0.0)


def build_checkpoints(path: RoutePath, departure: datetime, interval_mi: float) -> list[Checkpoint]:
    """Checkpoints at the origin, every ``interval_mi`` miles, and the destination."""
    total = path.distance_mi
    miles = [0.0]
    while miles[-1] + interval_mi < total:
        miles.append(miles[-1] + interval_mi)
    # Avoid a pointless extra checkpoint a stone's throw from the destination.
    if len(miles) > 1 and total - miles[-1] < interval_mi * 0.25:
        miles.pop()
    if total > 0:
        miles.append(total)

    checkpoints = []
    for i, mile in enumerate(miles):
        point, seconds = path.locate(mile)
        start = (miles[i - 1] + mile) / 2 if i > 0 else 0.0
        end = (mile + miles[i + 1]) / 2 if i < len(miles) - 1 else total
        checkpoints.append(
            Checkpoint(i, mile, point, departure + timedelta(seconds=seconds), start, end)
        )
    return checkpoints


def apply_weather(checkpoint: Checkpoint, series: HourlySeries, load_lb: float) -> None:
    """Look up the forecast at the checkpoint's ETA and classify it."""
    conditions = series.at(checkpoint.eta)
    checkpoint.conditions = conditions
    checkpoint.assessment = assess(
        conditions.wind_mph, conditions.rain_in_hr, conditions.snow_in_hr, load_lb
    )


def summarise(checkpoints: list[Checkpoint]) -> RouteSummary:
    summary = RouteSummary()
    total = weighted = 0.0
    for checkpoint in checkpoints:
        level = checkpoint.assessment.level
        summary.miles_by_level[level] = summary.miles(level) + checkpoint.span_mi
        summary.max_level = max(summary.max_level, level)
        total += checkpoint.span_mi
        weighted += checkpoint.span_mi * level
    summary.average_risk = weighted / total if total else 0.0
    return summary
