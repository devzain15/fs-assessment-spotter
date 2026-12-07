from datetime import UTC, datetime, timedelta
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from planner.errors import RateLimitedError, UpstreamError
from planner.weather import fetch_forecasts
from planner.weather_sources import met_norway, open_meteo

from .helpers import DEPARTURE, flat_series

LOCATIONS = [(40.0, -105.0), (40.1, -105.0)]


def met_entry(when: datetime, celsius: float, wind_ms: float, **precipitation) -> dict:
    data = {"instant": {"details": {"air_temperature": celsius, "wind_speed": wind_ms}}}
    for period, millimetres in precipitation.items():
        data[period] = {"details": {"precipitation_amount": millimetres}}
    return {"time": when.isoformat().replace("+00:00", "Z"), "data": data}


class MetNorwayConversionTests(SimpleTestCase):
    def series(self, entries, hours=3):
        return met_norway.to_series(entries, DEPARTURE, hours)

    def test_units_are_converted(self):
        entries = [met_entry(DEPARTURE + timedelta(hours=h), 10.0, 10.0) for h in range(4)]
        series = self.series(entries)
        self.assertAlmostEqual(series.wind[0], 22.37, places=2)  # 10 m/s
        self.assertAlmostEqual(series.temp[0], 50.0)  # 10 °C
        self.assertEqual(series.source, "MET Norway")

    def test_precipitation_is_assigned_to_the_hour_it_falls_in(self):
        # 2.54 mm falls between 08:00 and 09:00 → the hour ending at index 1.
        entries = [
            met_entry(DEPARTURE, 10.0, 1.0, next_1_hours=2.54),
            met_entry(DEPARTURE + timedelta(hours=1), 10.0, 1.0, next_1_hours=0.0),
            met_entry(DEPARTURE + timedelta(hours=2), 10.0, 1.0, next_1_hours=0.0),
        ]
        series = self.series(entries, hours=2)
        self.assertAlmostEqual(series.rain[1], 0.1)
        self.assertAlmostEqual(series.rain[2], 0.0)
        self.assertEqual(series.snow, [0.0, 0.0, 0.0])

    def test_precipitation_below_freezing_becomes_snow_depth(self):
        entries = [
            met_entry(DEPARTURE + timedelta(hours=h), -5.0, 1.0, next_1_hours=2.54)
            for h in range(3)
        ]
        series = self.series(entries, hours=2)
        self.assertAlmostEqual(series.snow[1], 1.0)  # 0.1 in of water → 1 in of snow
        self.assertAlmostEqual(series.rain[1], 0.0)

    def test_six_hourly_data_is_interpolated_and_averaged(self):
        entries = [
            met_entry(DEPARTURE, 10.0, 0.0, next_6_hours=15.24),
            met_entry(DEPARTURE + timedelta(hours=6), 10.0, 6.0),
        ]
        series = self.series(entries, hours=6)
        self.assertAlmostEqual(series.wind[3], 3.0 * met_norway.MPH_PER_MS)
        self.assertAlmostEqual(series.rain[3], 0.1)  # 0.6 in spread over six hours


class FetchForecastsTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def source(self, module, **kwargs):
        def fetch(locations, start, hours):
            return [flat_series(hours + 1, start=start, source=module.NAME) for _ in locations]

        patcher = mock.patch.object(module, "fetch", side_effect=kwargs.get("error") or fetch)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_uses_the_primary_source(self):
        primary, fallback = self.source(open_meteo), self.source(met_norway)
        forecasts = fetch_forecasts(LOCATIONS, DEPARTURE, 48)
        self.assertEqual({s.source for s in forecasts.values()}, {"Open-Meteo"})
        fallback.assert_not_called()
        primary.assert_called_once()

    def test_falls_back_when_the_primary_source_is_rate_limited(self):
        primary = self.source(open_meteo, error=RateLimitedError("limit"))
        self.source(met_norway)
        forecasts = fetch_forecasts(LOCATIONS, DEPARTURE, 48)
        self.assertEqual({s.source for s in forecasts.values()}, {"MET Norway"})

        # While it cools down, the rate-limited source is not asked again.
        fetch_forecasts([(41.0, -105.0)], DEPARTURE, 48)
        primary.assert_called_once()

    def test_fails_when_every_source_fails(self):
        self.source(open_meteo, error=UpstreamError("down"))
        self.source(met_norway, error=UpstreamError("down"))
        with self.assertRaises(UpstreamError):
            fetch_forecasts(LOCATIONS, DEPARTURE, 48)

    def test_window_covers_whole_days_and_is_cached(self):
        primary = self.source(open_meteo)
        forecasts = fetch_forecasts(LOCATIONS, DEPARTURE, 48)
        series = forecasts[LOCATIONS[0]]
        self.assertEqual(series.start, DEPARTURE.replace(hour=0, tzinfo=UTC).timestamp())
        self.assertEqual(len(series.wind), 72 + 1)  # 08:00 + 48 h → three whole days

        # A different departure hour on the same day needs no new lookups.
        fetch_forecasts(LOCATIONS, DEPARTURE + timedelta(hours=5), 48)
        primary.assert_called_once()
