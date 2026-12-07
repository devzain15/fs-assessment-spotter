from django.test import SimpleTestCase

from planner.risk import (
    RiskLevel,
    assess,
    classify_rain,
    classify_snow,
    classify_wind,
    rain_score,
    wind_score,
)

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = RiskLevel


class ThresholdTests(SimpleTestCase):
    def assert_levels(self, classify, cases):
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertIs(classify(value), expected)

    def test_wind_bands(self):
        self.assert_levels(
            classify_wind,
            [
                (0, LOW),
                (24.9, LOW),
                (25, MODERATE),
                (34.9, MODERATE),
                (35, HIGH),
                (44.9, HIGH),
                (45, SEVERE),
                (54.9, SEVERE),
                (55, NO_TRAVEL),
                (80, NO_TRAVEL),
            ],
        )

    def test_rain_bands(self):
        self.assert_levels(
            classify_rain,
            [
                (0, LOW),
                (0.09, LOW),
                (0.10, MODERATE),
                (0.24, MODERATE),
                (0.25, HIGH),
                (0.49, HIGH),
                (0.50, SEVERE),
                (1.00, SEVERE),
                (1.01, NO_TRAVEL),
            ],
        )

    def test_snow_bands(self):
        self.assert_levels(
            classify_snow,
            [
                (0, LOW),
                (0.49, LOW),
                (0.5, MODERATE),
                (0.99, MODERATE),
                (1.0, HIGH),
                (1.99, HIGH),
                (2.0, SEVERE),
                (3.0, SEVERE),
                (3.1, NO_TRAVEL),
            ],
        )


class LoadRuleTests(SimpleTestCase):
    def test_55_mph_is_no_travel_for_any_load(self):
        self.assertIs(classify_wind(55, load_lb=0), NO_TRAVEL)
        self.assertIs(classify_wind(55, load_lb=80_000), NO_TRAVEL)

    def test_severe_wind_becomes_no_travel_above_30000_lb(self):
        self.assertIs(classify_wind(50, load_lb=30_000), SEVERE)
        self.assertIs(classify_wind(50, load_lb=30_001), NO_TRAVEL)

    def test_high_wind_becomes_severe_above_40000_lb(self):
        self.assertIs(classify_wind(40, load_lb=40_000), HIGH)
        self.assertIs(classify_wind(40, load_lb=40_001), SEVERE)

    def test_load_does_not_affect_lower_wind_bands(self):
        self.assertIs(classify_wind(30, load_lb=80_000), MODERATE)
        self.assertIs(classify_wind(10, load_lb=80_000), LOW)


class AssessmentTests(SimpleTestCase):
    def test_overall_level_is_the_worst_condition(self):
        result = assess(wind_mph=30, rain_in_hr=0.6, snow_in_hr=0, load_lb=10_000)
        self.assertIs(result.level, SEVERE)
        self.assertEqual(result.drivers, ["rain"])

    def test_load_adjustment_is_reported(self):
        result = assess(wind_mph=40, rain_in_hr=0, snow_in_hr=0, load_lb=45_000)
        self.assertIs(result.level, SEVERE)
        self.assertTrue(result.load_adjusted)
        self.assertFalse(assess(40, 0, 0, load_lb=20_000).load_adjusted)

    def test_calm_weather_has_no_drivers(self):
        self.assertEqual(assess(5, 0, 0, 20_000).drivers, [])


class ScoreTests(SimpleTestCase):
    def test_scores_cross_whole_numbers_at_thresholds(self):
        self.assertAlmostEqual(wind_score(25), 1.0)
        self.assertAlmostEqual(wind_score(30), 1.5)
        self.assertAlmostEqual(wind_score(55), 4.0)
        self.assertAlmostEqual(rain_score(0.05), 0.5)
        self.assertAlmostEqual(rain_score(5), 4.0)

    def test_wind_score_applies_load_rules(self):
        self.assertAlmostEqual(wind_score(40, load_lb=45_000), 3.5)
        self.assertAlmostEqual(wind_score(50, load_lb=45_000), 4.0)
