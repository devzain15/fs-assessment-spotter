from datetime import timedelta

from django.test import SimpleTestCase

from planner.analysis import apply_weather, build_checkpoints, summarise
from planner.geo import decode_polyline, haversine_mi, simplify_indices
from planner.path import RoutePath
from planner.risk import RiskLevel

from .helpers import DEPARTURE, flat_series, straight_path


class GeoTests(SimpleTestCase):
    def test_haversine(self):
        self.assertAlmostEqual(haversine_mi((0, 0), (1, 0)), 69.09, places=1)

    def test_decode_polyline(self):
        # Reference example from Google's polyline algorithm documentation.
        decoded = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@", precision=5)
        self.assertEqual(decoded, [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)])

    def test_simplify_drops_collinear_points_only(self):
        line = [(0, 0), (0, 1), (0, 2), (1, 2)]
        self.assertEqual(simplify_indices(line, tolerance_mi=0.1), [0, 2, 3])


class CheckpointTests(SimpleTestCase):
    def test_spacing_includes_origin_and_destination(self):
        path = straight_path(100)
        miles = [round(c.mile) for c in build_checkpoints(path, DEPARTURE, 25)]
        self.assertEqual(miles, [0, 25, 50, 75, 100])

    def test_uneven_final_gap(self):
        path = straight_path(120)
        miles = [round(c.mile) for c in build_checkpoints(path, DEPARTURE, 50)]
        self.assertEqual(miles, [0, 50, 100, 120])

    def test_checkpoint_too_close_to_destination_is_merged(self):
        path = straight_path(102)
        miles = [round(c.mile) for c in build_checkpoints(path, DEPARTURE, 50)]
        self.assertEqual(miles, [0, 50, 102])

    def test_eta_uses_travel_time_to_the_checkpoint(self):
        path = straight_path(100, mph=50)
        checkpoints = build_checkpoints(path, DEPARTURE, 25)
        self.assertAlmostEqual((checkpoints[2].eta - DEPARTURE).total_seconds(), 3600, delta=1)
        self.assertAlmostEqual((checkpoints[-1].eta - DEPARTURE).total_seconds(), 7200, delta=1)

    def test_spans_cover_the_whole_route_exactly_once(self):
        path = straight_path(120)
        checkpoints = build_checkpoints(path, DEPARTURE, 50)
        self.assertAlmostEqual(sum(c.span_mi for c in checkpoints), path.distance_mi)
        for before, after in zip(checkpoints, checkpoints[1:]):
            self.assertAlmostEqual(before.end_mi, after.start_mi)


class WeatherLookupTests(SimpleTestCase):
    def test_wind_is_interpolated_between_hours(self):
        series = flat_series(wind=[10.0, 30.0] + [0.0] * 8)
        self.assertAlmostEqual(series.at(DEPARTURE + timedelta(minutes=30)).wind_mph, 20.0)

    def test_precipitation_uses_the_hour_containing_the_instant(self):
        # Index 1 holds the total for 08:00–09:00.
        series = flat_series(rain=[0.0, 0.4] + [0.0] * 8)
        self.assertAlmostEqual(series.at(DEPARTURE + timedelta(minutes=10)).rain_in_hr, 0.4)
        self.assertAlmostEqual(series.at(DEPARTURE + timedelta(minutes=70)).rain_in_hr, 0.0)

    def test_times_outside_the_series_are_clamped(self):
        series = flat_series(wind=[5.0] * 9 + [9.0])
        self.assertAlmostEqual(series.at(DEPARTURE + timedelta(hours=40)).wind_mph, 9.0)


class SummaryTests(SimpleTestCase):
    def test_weather_is_sampled_at_each_checkpoints_eta(self):
        # Wind builds during the trip: only the later checkpoints see it.
        path = straight_path(100, mph=50)
        checkpoints = build_checkpoints(path, DEPARTURE, 25)
        series = flat_series(wind=[0.0, 20.0, 40.0, 40.0] + [0.0] * 6)
        for checkpoint in checkpoints:
            apply_weather(checkpoint, series, load_lb=20_000)
        levels = [c.assessment.level for c in checkpoints]
        self.assertEqual(
            levels,
            [RiskLevel.LOW, RiskLevel.LOW, RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.HIGH],
        )

    def test_miles_and_average_are_weighted_by_span(self):
        path = straight_path(100, mph=50)
        checkpoints = build_checkpoints(path, DEPARTURE, 25)
        series = flat_series(wind=[0.0, 20.0, 40.0, 40.0] + [0.0] * 6)
        for checkpoint in checkpoints:
            apply_weather(checkpoint, series, load_lb=20_000)
        summary = summarise(checkpoints)
        self.assertAlmostEqual(summary.miles(RiskLevel.LOW), 62.5, places=1)
        self.assertAlmostEqual(summary.miles(RiskLevel.MODERATE), 25.0, places=1)
        self.assertAlmostEqual(summary.miles(RiskLevel.HIGH), 12.5, places=1)
        self.assertAlmostEqual(summary.average_risk, (25 * 1 + 12.5 * 2) / 100, places=2)
        self.assertIs(summary.max_level, RiskLevel.HIGH)


class RouteComparisonTests(SimpleTestCase):
    def path(self, points):
        return RoutePath.from_segments(points, [60.0] * (len(points) - 1), "test")

    def test_shared_fraction(self):
        from planner.routing import shared_fraction

        north = straight_path(100)
        parallel = self.path([(lat, lon + 1.0) for lat, lon in north.points])
        self.assertAlmostEqual(shared_fraction(north, north), 1.0)
        self.assertAlmostEqual(shared_fraction(north, parallel), 0.0)

    def test_doubles_back_detects_an_out_and_back_spur(self):
        from planner.routing import doubles_back

        out = straight_path(100).points
        self.assertFalse(doubles_back(self.path(out)))
        self.assertTrue(doubles_back(self.path(out + out[::-1][1:])))
