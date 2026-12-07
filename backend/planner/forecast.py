"""Forecast data types shared by every weather source."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime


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
    """Forecast for one location; index ``i`` is ``start + i`` hours (UTC).

    Wind and temperature are instantaneous values at each hour. Rain and snow
    are totals for the hour *ending* at each timestamp.
    """

    start: int  # epoch seconds of the first hour
    wind: list[float]
    gust: list[float]
    rain: list[float]
    snow: list[float]
    temp: list[float]
    source: str = ""

    def index_of(self, when: datetime) -> float:
        """Fractional hour index of an instant, clamped to the series."""
        hours = (when.timestamp() - self.start) / 3600
        return min(max(hours, 0.0), float(len(self.wind) - 1))

    def at(self, when: datetime) -> Conditions:
        """Conditions at an arbitrary instant.

        Wind and temperature are linearly interpolated between the two
        surrounding hours. The precipitation rate is that of the hour which
        contains the instant.
        """
        last = len(self.wind) - 1
        hours = self.index_of(when)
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
