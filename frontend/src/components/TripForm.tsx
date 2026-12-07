import { memo, useState } from "react";

import { toLocalInputValue } from "../lib/format";
import type { Place, TripRequest } from "../types";
import PlaceInput from "./PlaceInput";

interface Props {
  loading: boolean;
  onSubmit: (trip: TripRequest) => void;
}

const INTERVALS = [10, 25, 50];
const MAX_DAYS_AHEAD = 10;

// A ready-to-run example so the app can be tried with one click.
const EXAMPLE_ORIGIN: Place = { label: "Denver, Colorado, United States", lat: 39.7392, lon: -104.9849 };
const EXAMPLE_DESTINATION: Place = {
  label: "Salt Lake City, Utah, United States",
  lat: 40.7596,
  lon: -111.8868,
};

function defaultDeparture(): string {
  const date = new Date(Date.now() + 60 * 60 * 1000);
  date.setMinutes(0, 0, 0);
  return toLocalInputValue(date);
}

function TripForm({ loading, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(EXAMPLE_ORIGIN);
  const [destination, setDestination] = useState<Place | null>(EXAMPLE_DESTINATION);
  const [departure, setDeparture] = useState(defaultDeparture);
  const [load, setLoad] = useState("42000");
  const [interval, setInterval] = useState(25);
  const [error, setError] = useState<string | null>(null);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const loadLb = Number(load);
    if (!origin || !destination) {
      return setError("Pick an origin and a destination from the suggestions.");
    }
    if (!departure) return setError("Enter a departure date and time.");
    if (load === "" || !Number.isFinite(loadLb) || loadLb < 0) {
      return setError("Enter the load weight in pounds.");
    }
    setError(null);
    onSubmit({
      origin,
      destination,
      // The input is in the browser's time zone; the API takes an absolute instant.
      departure: new Date(departure).toISOString(),
      load_lb: loadLb,
      interval_mi: interval,
    });
  };

  const now = new Date();
  const latest = new Date(now.getTime() + MAX_DAYS_AHEAD * 24 * 60 * 60 * 1000);

  return (
    <form className="trip-form" onSubmit={submit} noValidate>
      <PlaceInput label="Origin" placeholder="City or address" value={origin} onChange={setOrigin} />
      <PlaceInput
        label="Destination"
        placeholder="City or address"
        value={destination}
        onChange={setDestination}
      />

      <div className="field-row">
        <div className="field">
          <label htmlFor="departure">Departure</label>
          <input
            id="departure"
            type="datetime-local"
            value={departure}
            min={toLocalInputValue(now)}
            max={toLocalInputValue(latest)}
            onChange={(event) => setDeparture(event.target.value)}
          />
        </div>
        <div className="field load-field">
          <label htmlFor="load">Load weight (lb)</label>
          <input
            id="load"
            type="number"
            inputMode="numeric"
            min={0}
            max={200000}
            step={500}
            value={load}
            onChange={(event) => setLoad(event.target.value)}
          />
        </div>
      </div>

      <div className="field">
        <span className="label">Sample weather every</span>
        <div className="segmented" role="radiogroup" aria-label="Weather sampling interval">
          {INTERVALS.map((miles) => (
            <button
              key={miles}
              type="button"
              role="radio"
              aria-checked={interval === miles}
              className={interval === miles ? "selected" : undefined}
              onClick={() => setInterval(miles)}
            >
              {miles} mi
            </button>
          ))}
        </div>
      </div>

      {error && <p className="form-error">{error}</p>}

      <button type="submit" className="primary" disabled={loading}>
        {loading ? "Planning…" : "Find safest route"}
      </button>
    </form>
  );
}

export default memo(TripForm);
