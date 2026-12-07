from django.test import SimpleTestCase

from planner.analysis import RouteSummary
from planner.recommend import Candidate, advisory, explain, rank
from planner.risk import RiskLevel


def candidate(name, hours, average=0.0, **miles) -> Candidate:
    by_level = {RiskLevel[level.upper()]: value for level, value in miles.items()}
    return Candidate(name, RouteSummary(by_level, average), hours * 3600)


def order(*candidates) -> list[str]:
    return [c.name for c in rank(list(candidates))]


class RankingTests(SimpleTestCase):
    def test_fewest_severe_miles_wins_over_everything_below(self):
        slow_safe = candidate("safe", hours=9, average=1.0, high=80)
        fast_risky = candidate("risky", hours=5, average=0.2, severe=10)
        self.assertEqual(order(fast_risky, slow_safe), ["safe", "risky"])

    def test_high_miles_break_a_severe_tie(self):
        a = candidate("a", hours=5, average=0.9, severe=10, high=40)
        b = candidate("b", hours=8, average=1.2, severe=10, high=15)
        self.assertEqual(order(a, b), ["b", "a"])

    def test_average_risk_breaks_a_high_tie(self):
        a = candidate("a", hours=5, average=0.6)
        b = candidate("b", hours=8, average=0.3)
        self.assertEqual(order(a, b), ["b", "a"])

    def test_travel_time_breaks_a_full_weather_tie(self):
        a = candidate("a", hours=6)
        b = candidate("b", hours=5)
        self.assertEqual(order(a, b), ["b", "a"])

    def test_negligible_differences_fall_through_to_travel_time(self):
        a = candidate("a", hours=6, average=0.301, high=10.02)
        b = candidate("b", hours=5, average=0.303, high=10.04)
        self.assertEqual(order(a, b), ["b", "a"])

    def test_no_travel_miles_rank_last(self):
        blocked = candidate("blocked", hours=4, no_travel=5)
        severe = candidate("severe", hours=9, average=2.5, severe=200)
        self.assertEqual(order(blocked, severe), ["severe", "blocked"])


class ExplanationTests(SimpleTestCase):
    def test_names_the_deciding_criterion(self):
        ranked = rank([candidate("Route A", 5, severe=10), candidate("Route B", 6)])
        self.assertEqual(
            explain(ranked), "Route B has the fewest Severe miles: 0 mi vs 10 mi on Route A."
        )

    def test_travel_time_explanation(self):
        ranked = rank([candidate("Route A", 5.5), candidate("Route B", 6)])
        self.assertIn("shortest travel time: 5h 30m vs 6h 00m", explain(ranked))

    def test_advisory_when_best_route_is_still_unsafe(self):
        self.assertIn("No Travel", advisory(candidate("a", 5, no_travel=3)))
        self.assertIn("Severe", advisory(candidate("a", 5, severe=3)))
        self.assertIsNone(advisory(candidate("a", 5, high=3)))
