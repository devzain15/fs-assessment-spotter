import { useEffect, useRef } from "react";

import { formatDayTime } from "../lib/format";
import type { HeatLayer, Heatmap } from "../types";

interface Props {
  heatmap: Heatmap;
  hour: number;
  onHourChange: (hour: number) => void;
  layer: HeatLayer | null;
  onLayerChange: (layer: HeatLayer | null) => void;
  playing: boolean;
  onPlayingChange: (playing: boolean) => void;
}

const LAYERS: { id: HeatLayer; label: string }[] = [
  { id: "risk", label: "Risk" },
  { id: "wind", label: "Wind" },
  { id: "rain", label: "Rain" },
  { id: "snow", label: "Snow" },
];
const HOURS_PER_SECOND = 3;

/** Forecast-hour slider (0–48 h after departure) with playback and layer choice. */
export default function ForecastSlider({
  heatmap,
  hour,
  onHourChange,
  layer,
  onLayerChange,
  playing,
  onPlayingChange,
}: Props) {
  const hourRef = useRef(hour);
  hourRef.current = hour;

  // Playback advances the hour continuously so the heatmap animates smoothly.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    let previous = performance.now();
    const tick = (now: number) => {
      const next = hourRef.current + ((now - previous) / 1000) * HOURS_PER_SECOND;
      previous = now;
      onHourChange(next >= heatmap.hours ? 0 : next);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, heatmap.hours, onHourChange]);

  const time = new Date(new Date(heatmap.start).getTime() + hour * 3600 * 1000);

  return (
    <div className="forecast-panel">
      <div className="forecast-top">
        <div className="forecast-time">
          <strong>+{Math.floor(hour)} h</strong>
          <span>{formatDayTime(time)}</span>
        </div>
        <div className="segmented compact" role="radiogroup" aria-label="Heatmap layer">
          {LAYERS.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={layer === id}
              className={layer === id ? "selected" : undefined}
              onClick={() => onLayerChange(id)}
            >
              {label}
            </button>
          ))}
          <button
            type="button"
            role="radio"
            aria-checked={layer === null}
            className={layer === null ? "selected" : undefined}
            onClick={() => onLayerChange(null)}
          >
            Off
          </button>
        </div>
      </div>
      <div className="forecast-controls">
        <button
          type="button"
          className="play"
          onClick={() => onPlayingChange(!playing)}
          aria-label={playing ? "Pause forecast" : "Play forecast"}
        >
          {playing ? "❚❚" : "▶"}
        </button>
        <div className="slider-wrap">
          <input
            type="range"
            min={0}
            max={heatmap.hours}
            step={0.25}
            value={hour}
            onChange={(event) => {
              onPlayingChange(false);
              onHourChange(Number(event.target.value));
            }}
            aria-label="Forecast hour after departure"
          />
          <div className="slider-ticks" aria-hidden="true">
            {[0, 12, 24, 36, 48].map((tick) => (
              <span key={tick}>{tick === 0 ? "Departure" : `+${tick} h`}</span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
