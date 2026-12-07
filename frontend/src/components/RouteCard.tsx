import { memo } from "react";

import { formatDayTime, formatDuration, formatMiles } from "../lib/format";
import { RISK_COLOR, RISK_LABEL, RISK_LEVELS } from "../lib/risk";
import type { Route } from "../types";

interface Props {
  route: Route;
  selected: boolean;
  onSelect: (routeId: string) => void;
}

function RouteCard({ route, selected, onSelect }: Props) {
  const { summary } = route;
  const exposed = RISK_LEVELS.filter((level) => summary.miles_by_level[level] > 0);

  return (
    <button
      type="button"
      className={`route-card${selected ? " selected" : ""}`}
      onClick={() => onSelect(route.id)}
      aria-pressed={selected}
    >
      <div className="route-card-head">
        <span className="route-badge">{route.id.slice(-1)}</span>
        <span className="route-name">{route.name}</span>
        {route.recommended && <span className="tag recommended">Recommended</span>}
        <span className="route-rank">#{route.rank}</span>
      </div>

      <div className="route-stats">
        <strong>{formatDuration(route.duration_s)}</strong>
        <span>{formatMiles(route.distance_mi)}</span>
        <span>Arrive {formatDayTime(route.arrival)}</span>
      </div>

      {/* Share of the route's miles at each risk level. */}
      <div className="risk-bar" aria-hidden="true">
        {exposed.map((level) => (
          <span
            key={level}
            style={{ flexGrow: summary.miles_by_level[level], background: RISK_COLOR[level] }}
          />
        ))}
      </div>

      <div className="risk-miles">
        {exposed.map((level) => (
          <span key={level}>
            <i style={{ background: RISK_COLOR[level] }} />
            {RISK_LABEL[level]} {formatMiles(summary.miles_by_level[level])}
          </span>
        ))}
      </div>

      <div className="route-foot">
        Average risk <strong>{summary.average_risk.toFixed(2)}</strong> / 4 · Worst{" "}
        <strong style={{ color: RISK_COLOR[summary.max_level] }}>
          {RISK_LABEL[summary.max_level]}
        </strong>
      </div>
    </button>
  );
}

// Memoised: the forecast slider re-renders the app every animation frame.
export default memo(RouteCard);
