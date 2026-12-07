"""Weather risk classification — the assessment's risk and load rules.

Thresholds (per checkpoint):

    Condition   Low     Moderate    High        Severe      No Travel
    Wind mph    <25     25–34       35–44       45–54       >=55
    Rain in/hr  <0.10   0.10–0.25   0.25–0.50   0.50–1.00   >1.00
    Snow in/hr  <0.5    0.5–1.0     1.0–2.0     2.0–3.0     >3.0

Load rules (wind only):

    >=55 mph               -> No Travel for any load
    45–54 mph + >30,000 lb -> No Travel
    35–44 mph + >40,000 lb -> Severe

The table leaves shared boundaries (e.g. rain of exactly 0.25) ambiguous; a
boundary value is assigned to the *higher* band, except where the table says
"No Travel" starts strictly above the limit (rain > 1.00, snow > 3.0).
A checkpoint's risk is the worst level produced by any single condition.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def slug(self) -> str:
        return self.name.lower()


# Lower bounds of Moderate, High, Severe, No Travel.
WIND_MPH = (25.0, 35.0, 45.0, 55.0)
RAIN_IN_HR = (0.10, 0.25, 0.50, 1.00)
SNOW_IN_HR = (0.5, 1.0, 2.0, 3.0)

HEAVY_LOAD_LB = 40_000  # above this, High wind (35–44) becomes Severe
MEDIUM_LOAD_LB = 30_000  # above this, Severe wind (45–54) becomes No Travel


def _band(value: float, bounds: tuple[float, ...], top_inclusive: bool) -> RiskLevel:
    """Map a value onto a level. ``top_inclusive`` means No Travel is ``>=``."""
    moderate, high, severe, no_travel = bounds
    if value > no_travel or (top_inclusive and value >= no_travel):
        return RiskLevel.NO_TRAVEL
    if value >= severe:
        return RiskLevel.SEVERE
    if value >= high:
        return RiskLevel.HIGH
    if value >= moderate:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_wind(wind_mph: float, load_lb: float = 0) -> RiskLevel:
    level = _band(wind_mph, WIND_MPH, top_inclusive=True)
    if level is RiskLevel.SEVERE and load_lb > MEDIUM_LOAD_LB:
        return RiskLevel.NO_TRAVEL
    if level is RiskLevel.HIGH and load_lb > HEAVY_LOAD_LB:
        return RiskLevel.SEVERE
    return level


def classify_rain(rain_in_hr: float) -> RiskLevel:
    return _band(rain_in_hr, RAIN_IN_HR, top_inclusive=False)


def classify_snow(snow_in_hr: float) -> RiskLevel:
    return _band(snow_in_hr, SNOW_IN_HR, top_inclusive=False)


@dataclass(frozen=True)
class Assessment:
    level: RiskLevel
    wind: RiskLevel
    rain: RiskLevel
    snow: RiskLevel
    load_adjusted: bool  # True when the load rule raised the wind level

    @property
    def drivers(self) -> list[str]:
        """Which condition(s) set the overall level (empty when Low)."""
        if self.level is RiskLevel.LOW:
            return []
        factors = {"wind": self.wind, "rain": self.rain, "snow": self.snow}
        return [name for name, level in factors.items() if level is self.level]

    def as_dict(self) -> dict:
        return {
            "level": self.level.slug,
            "wind": self.wind.slug,
            "rain": self.rain.slug,
            "snow": self.snow.slug,
            "drivers": self.drivers,
            "load_adjusted": self.load_adjusted,
        }


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> Assessment:
    wind = classify_wind(wind_mph, load_lb)
    rain = classify_rain(rain_in_hr)
    snow = classify_snow(snow_in_hr)
    return Assessment(
        level=max(wind, rain, snow),
        wind=wind,
        rain=rain,
        snow=snow,
        load_adjusted=wind is not classify_wind(wind_mph),
    )


# --- Continuous scores for the heatmap -------------------------------------
#
# The heatmap needs a smooth field rather than five discrete buckets. A score
# is the risk level made continuous: 0.0 is calm, 1.0 is where Moderate
# starts, 2.0 High, 3.0 Severe and 4.0 No Travel, interpolating linearly
# between the same thresholds used above.


def _score(value: float, bounds: tuple[float, ...]) -> float:
    lower, base = 0.0, 0.0
    for upper in bounds:
        if value < upper:
            return base + (value - lower) / (upper - lower)
        lower, base = upper, base + 1.0
    return 4.0


def wind_score(wind_mph: float, load_lb: float = 0) -> float:
    score = _score(wind_mph, WIND_MPH)
    # Mirror the load rules: the affected band is bumped up one level.
    if (3.0 <= score < 4.0 and load_lb > MEDIUM_LOAD_LB) or (
        2.0 <= score < 3.0 and load_lb > HEAVY_LOAD_LB
    ):
        score += 1.0
    return min(score, 4.0)


def rain_score(rain_in_hr: float) -> float:
    return _score(rain_in_hr, RAIN_IN_HR)


def snow_score(snow_in_hr: float) -> float:
    return _score(snow_in_hr, SNOW_IN_HR)
