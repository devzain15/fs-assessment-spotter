"""Rank analysed routes and explain the winner.

The assessment's preference order is applied lexicographically:

    1. fewest Severe miles
    2. fewest High miles
    3. lowest average risk
    4. shortest travel time

"No Travel" miles are ranked ahead of everything else: a route that should
not be driven at all can never beat one that can. Values are rounded before
comparison so that insignificant differences (a tenth of a mile, a hundredth
of a risk point) fall through to the next criterion instead of deciding the
outcome — this is what lets travel time break ties between similar routes.
"""

from __future__ import annotations

from dataclasses import dataclass

from .analysis import RouteSummary
from .risk import RiskLevel


@dataclass(frozen=True)
class Candidate:
    name: str
    summary: RouteSummary
    duration_s: float

    @property
    def sort_key(self) -> tuple:
        return (
            round(self.summary.miles(RiskLevel.NO_TRAVEL), 1),
            round(self.summary.miles(RiskLevel.SEVERE), 1),
            round(self.summary.miles(RiskLevel.HIGH), 1),
            round(self.summary.average_risk, 2),
            round(self.duration_s / 60),
        )


_CRITERIA = (
    ("No Travel miles", lambda v: f"{v:g} mi"),
    ("Severe miles", lambda v: f"{v:g} mi"),
    ("High-risk miles", lambda v: f"{v:g} mi"),
    ("average risk", lambda v: f"{v:.2f}"),
    ("travel time", lambda v: _duration(v)),
)


def rank(candidates: list[Candidate]) -> list[Candidate]:
    """Best route first."""
    return sorted(candidates, key=lambda c: c.sort_key)


def explain(ranked: list[Candidate]) -> str:
    """One sentence on why the top route beat the runner-up."""
    best = ranked[0]
    if len(ranked) == 1:
        return f"{best.name} is the only available route."
    runner_up = ranked[1]
    for (label, fmt), mine, theirs in zip(_CRITERIA, best.sort_key, runner_up.sort_key):
        if mine != theirs:
            comparative = (
                "shortest"
                if label == "travel time"
                else ("lowest" if label == "average risk" else "fewest")
            )
            return (
                f"{best.name} has the {comparative} {label}: "
                f"{fmt(mine)} vs {fmt(theirs)} on {runner_up.name}."
            )
    return f"{best.name} ties with {runner_up.name} on every criterion."


def advisory(best: Candidate) -> str | None:
    """A warning when even the recommended route is unsafe."""
    if best.summary.miles(RiskLevel.NO_TRAVEL) > 0:
        return (
            "Every route crosses No Travel conditions at this departure time. "
            "Consider delaying the trip."
        )
    if best.summary.miles(RiskLevel.SEVERE) > 0:
        return "The best available route still crosses Severe conditions. Drive with caution."
    return None


def _duration(minutes: float) -> str:
    hours, mins = divmod(int(minutes), 60)
    return f"{hours}h {mins:02d}m" if hours else f"{mins}m"
