import type { RiskLevel } from "../types";

export const RISK_LEVELS: RiskLevel[] = ["low", "moderate", "high", "severe", "no_travel"];

export const RISK_LABEL: Record<RiskLevel, string> = {
  low: "Low",
  moderate: "Moderate",
  high: "High",
  severe: "Severe",
  no_travel: "No Travel",
};

export const RISK_COLOR: Record<RiskLevel, string> = {
  low: "#2f9e62",
  moderate: "#e0b100",
  high: "#f07d1a",
  severe: "#d62839",
  no_travel: "#6f1d9b",
};
