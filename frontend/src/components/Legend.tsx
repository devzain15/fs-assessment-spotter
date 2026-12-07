import { memo } from "react";

import { RISK_COLOR, RISK_LABEL, RISK_LEVELS } from "../lib/risk";

function Legend() {
  return (
    <div className="legend">
      {RISK_LEVELS.map((level) => (
        <span key={level}>
          <i style={{ background: RISK_COLOR[level] }} />
          {RISK_LABEL[level]}
        </span>
      ))}
    </div>
  );
}

export default memo(Legend);
