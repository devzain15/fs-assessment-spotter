import { memo } from "react";

import { formatDayTime } from "../lib/format";
import { RISK_COLOR, RISK_LABEL } from "../lib/risk";
import type { Route } from "../types";

interface Props {
  route: Route;
  onFocus: (routeId: string, index: number) => void;
}

/** Every checkpoint of the selected route; clicking a row shows it on the map. */
function CheckpointTable({ route, onFocus }: Props) {
  return (
    <section className="checkpoints">
      <h2>
        {route.name} checkpoints <small>{route.checkpoints.length}</small>
      </h2>
      <table>
        <thead>
          <tr>
            <th>Mile</th>
            <th>ETA</th>
            <th title="Sustained wind, mph">Wind</th>
            <th title="Rain, inches per hour">Rain</th>
            <th title="Snow, inches per hour">Snow</th>
            <th>Risk</th>
          </tr>
        </thead>
        <tbody>
          {route.checkpoints.map((checkpoint) => (
            <tr
              key={checkpoint.index}
              tabIndex={0}
              onClick={() => onFocus(route.id, checkpoint.index)}
              onKeyDown={(event) => event.key === "Enter" && onFocus(route.id, checkpoint.index)}
            >
              <td>{Math.round(checkpoint.mile)}</td>
              <td>{formatDayTime(checkpoint.eta)}</td>
              <td>{Math.round(checkpoint.weather.wind_mph)}</td>
              <td>{checkpoint.weather.rain_in_hr.toFixed(2)}</td>
              <td>{checkpoint.weather.snow_in_hr.toFixed(1)}</td>
              <td>
                <span className="risk-chip" style={{ background: RISK_COLOR[checkpoint.risk.level] }}>
                  {RISK_LABEL[checkpoint.risk.level]}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

// Memoised: the forecast slider re-renders the app every animation frame.
export default memo(CheckpointTable);
