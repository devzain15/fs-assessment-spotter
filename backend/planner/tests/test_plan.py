"""End-to-end planning with the routing and weather services replaced by fakes."""

from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone

from planner.errors import NoRouteError, UpstreamError
from planner.services import plan_trip

from .helpers import DEPARTURE, flat_series, straight_path

ORIGIN, DESTINATION = (30.0, -97.0), (31.45, -97.0)
STORM_WIND_MPH = 50.0  # Severe; No Travel for loads above 30,000 lb


def fake_routes(*_args):
    """A fast route along longitude -97 and a slower one along -96."""
    return [straight_path(100, mph=50, lon=-97.0), straight_path(100, mph=40, lon=-96.0)]


def storm_west_of(boundary_lon: float):
    """Forecast factory: a windstorm everywhere west of ``boundary_lon``."""

    def fetch(locations, start, hours):
        return {
            (lat, lon): flat_series(
                hours + 1,
                start=start,
                wind=[STORM_WIND_MPH if lon < boundary_lon else 5.0] * (hours + 1),
            )
            for lat, lon in locations
        }

    return fetch


def plan(load_lb=20_000, forecasts=None):
    forecasts = forecasts or storm_west_of(-96.5)
    with (
        mock.patch("planner.services.find_routes", fake_routes),
        mock.patch("planner.services.fetch_forecasts", forecasts),
    ):
        return plan_trip(ORIGIN, DESTINATION, DEPARTURE, load_lb=load_lb, interval_mi=25)


class PlanTripTests(SimpleTestCase):
    def test_slower_route_is_recommended_when_the_fast_one_is_stormy(self):
        result = plan()
        fast, slow = result["routes"]
        self.assertEqual(fast["summary"]["max_level"], "severe")
        self.assertEqual(fast["summary"]["miles_by_level"]["severe"], 100.0)
        self.assertEqual(slow["summary"]["max_level"], "low")
        self.assertEqual(result["recommendation"]["route_id"], slow["id"])
        self.assertTrue(slow["recommended"])
        self.assertEqual((slow["rank"], fast["rank"]), (1, 2))
        self.assertIn("fewest Severe miles", result["recommendation"]["reason"])
        self.assertIsNone(result["recommendation"]["advisory"])

    def test_fastest_route_is_recommended_in_calm_weather(self):
        result = plan(forecasts=storm_west_of(-180))
        self.assertEqual(result["recommendation"]["route_id"], "Route A")
        self.assertIn("shortest travel time", result["recommendation"]["reason"])

    def test_heavy_load_turns_severe_wind_into_no_travel(self):
        fast = plan(load_lb=35_000)["routes"][0]
        self.assertEqual(fast["summary"]["max_level"], "no_travel")
        self.assertTrue(all(c["risk"]["load_adjusted"] for c in fast["checkpoints"]))

    def test_advisory_when_every_route_is_unsafe(self):
        result = plan(load_lb=35_000, forecasts=storm_west_of(0))
        self.assertIn("No Travel", result["recommendation"]["advisory"])

    def test_checkpoints_carry_eta_weather_and_risk(self):
        fast = plan()["routes"][0]
        self.assertEqual([c["mile"] for c in fast["checkpoints"]], [0, 25, 50, 75, 100])
        self.assertEqual(fast["checkpoints"][2]["elapsed_s"], 3600)
        self.assertEqual(fast["checkpoints"][2]["weather"]["wind_mph"], STORM_WIND_MPH)
        self.assertEqual(fast["checkpoints"][2]["risk"]["drivers"], ["wind"])
        self.assertEqual(fast["arrival"], (DEPARTURE + timedelta(hours=2)).isoformat())

    def test_route_line_is_split_into_one_segment_per_checkpoint(self):
        for route in plan()["routes"]:
            self.assertEqual(len(route["segments"]), len(route["checkpoints"]))
            for before, after in zip(route["segments"], route["segments"][1:]):
                self.assertEqual(before["coordinates"][-1], after["coordinates"][0])

    def test_heatmap_covers_49_hours_and_reflects_the_storm(self):
        heatmap = plan()["heatmap"]
        self.assertEqual(heatmap["hours"], 48)
        for point in heatmap["points"]:
            self.assertEqual(len(point["risk"]), 49)
            expected = 0.875 if point["lon"] < -96.5 else 0.05  # 50 mph → 3.5/4, 5 mph → 0.2/4
            self.assertAlmostEqual(point["wind"][0], expected)
        lons = [point["lon"] for point in heatmap["points"]]
        self.assertLess(min(lons), -97.0)  # the grid extends beyond both routes
        self.assertGreater(max(lons), -96.0)


class PlanApiTests(SimpleTestCase):
    def post(self, **overrides):
        body = {
            "origin": {"lat": ORIGIN[0], "lon": ORIGIN[1]},
            "destination": {"lat": DESTINATION[0], "lon": DESTINATION[1]},
            "departure": (timezone.now() + timedelta(hours=2)).isoformat(),
            "load_lb": 20_000,
            "interval_mi": 25,
            **overrides,
        }
        return self.client.post("/api/plan/", body, content_type="application/json")

    def test_returns_a_plan(self):
        with (
            mock.patch("planner.services.find_routes", fake_routes),
            mock.patch("planner.services.fetch_forecasts", storm_west_of(-96.5)),
        ):
            response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["routes"]), 2)

    def test_rejects_invalid_input(self):
        past = (timezone.now() - timedelta(days=1)).isoformat()
        for overrides in ({"interval_mi": 7}, {"load_lb": -1}, {"departure": past}):
            with self.subTest(overrides):
                self.assertEqual(self.post(**overrides).status_code, 400)
        same_place = self.post(destination={"lat": ORIGIN[0], "lon": ORIGIN[1]})
        self.assertEqual(same_place.status_code, 400)

    def test_reports_upstream_failures(self):
        cases = ((UpstreamError("routing down"), 502), (NoRouteError("no road"), 422))
        for error, status in cases:
            with (
                self.subTest(status),
                mock.patch("planner.services.find_routes", side_effect=error),
            ):
                response = self.post()
            self.assertEqual(response.status_code, status)
            self.assertEqual(response.json()["detail"], str(error))
