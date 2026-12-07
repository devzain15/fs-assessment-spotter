import { useCallback, useMemo, useState } from "react";

import { planTrip } from "./api";
import CheckpointTable from "./components/CheckpointTable";
import ForecastSlider from "./components/ForecastSlider";
import Legend from "./components/Legend";
import MapView, { type CheckpointFocus } from "./components/MapView";
import RouteCard from "./components/RouteCard";
import TripForm from "./components/TripForm";
import type { HeatLayer, Plan, TripRequest } from "./types";

export default function App() {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [heatLayer, setHeatLayer] = useState<HeatLayer | null>("risk");
  const [focus, setFocus] = useState<CheckpointFocus | null>(null);

  const submit = useCallback(async (trip: TripRequest) => {
    setLoading(true);
    setError(null);
    setPlaying(false);
    try {
      const result = await planTrip(trip);
      setPlan(result);
      setSelectedRouteId(result.recommendation.route_id);
      setHour(0);
      setFocus(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Something went wrong.");
    } finally {
      setLoading(false);
    }
  }, []);

  const selectedRoute = plan?.routes.find((route) => route.id === selectedRouteId);
  const byRank = useMemo(
    () => (plan ? [...plan.routes].sort((a, b) => a.rank - b.rank) : []),
    [plan],
  );
  const focusCheckpoint = useCallback(
    (routeId: string, index: number) => setFocus({ routeId, index }),
    [],
  );

  return (
    <div className="app">
      <aside className="sidebar">
        <header>
          <h1>Weather-Aware Truck Routing</h1>
          <p>Compare three routes by the weather your truck will actually meet along the way.</p>
        </header>

        <TripForm loading={loading} onSubmit={submit} />
        {error && <p className="banner error">{error}</p>}

        {plan && (
          <>
            <section className="recommendation">
              <h2>Recommendation</h2>
              <p>{plan.recommendation.reason}</p>
              {plan.recommendation.advisory && (
                <p className="banner warning">{plan.recommendation.advisory}</p>
              )}
              {plan.routes.length < 3 && (
                <p className="hint">
                  Only {plan.routes.length} distinct route{plan.routes.length > 1 ? "s" : ""} exist
                  for this trip.
                </p>
              )}
            </section>

            <section className="routes">
              {byRank.map((route) => (
                <RouteCard
                  key={route.id}
                  route={route}
                  selected={route.id === selectedRouteId}
                  onSelect={setSelectedRouteId}
                />
              ))}
            </section>

            {selectedRoute && (
              <CheckpointTable route={selectedRoute} onFocus={focusCheckpoint} />
            )}
            <p className="hint">
              Times are shown in your browser's time zone. Forecast:{" "}
              {plan.weather_sources.join(", ")}.
            </p>
          </>
        )}
      </aside>

      <main className="map-area">
        <MapView
          plan={plan}
          selectedRouteId={selectedRouteId}
          onSelectRoute={setSelectedRouteId}
          hour={hour}
          heatLayer={heatLayer}
          focus={focus}
        />
        {plan && <Legend />}
        {plan && (
          <ForecastSlider
            heatmap={plan.heatmap}
            hour={hour}
            onHourChange={setHour}
            layer={heatLayer}
            onLayerChange={setHeatLayer}
            playing={playing}
            onPlayingChange={setPlaying}
          />
        )}
        {loading && (
          <div className="map-loading">
            <span className="spinner" />
            Finding routes and checking the forecast…
          </div>
        )}
      </main>
    </div>
  );
}
