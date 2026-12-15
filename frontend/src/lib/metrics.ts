// Formatting and comparison of model metrics between versions.
import type { MetricInfo, ModelRun } from "./types";

/** Metrics that are shares (shown as %, compared in percentage points). */
const PERCENT = new Set(["alert_precision", "alert_recall", "alert_rate", "accuracy", "baseline_accuracy"]);

export function formatMetric(key: string, value: number | null | undefined): string {
  if (value === null || value === undefined) return "n/a";
  return PERCENT.has(key) ? `${(value * 100).toFixed(1)}%` : value.toFixed(3);
}

export type Direction = "better" | "worse" | "same" | "changed";

export interface Delta {
  text: string; // e.g. "+0.4 pts" or "−0.010"
  direction: Direction;
  label: string; // plain-language: "better", "worse", "no change", "higher", "lower"
}

const SAME = 0.0005;

/** Change from `previous` to `current` for one metric, with a plain-language verdict. */
export function compare(metric: MetricInfo, current: number | null, previous: number | null): Delta | null {
  if (current === null || previous === null || current === undefined || previous === undefined) return null;
  const d = current - previous;
  if (Math.abs(d) < SAME) return { text: "0", direction: "same", label: "no change" };
  const sign = d > 0 ? "+" : "−";
  const text = PERCENT.has(metric.key) ? `${sign}${Math.abs(d * 100).toFixed(1)} pts` : `${sign}${Math.abs(d).toFixed(3)}`;
  if (metric.higher_is_better === null) return { text, direction: "changed", label: d > 0 ? "higher" : "lower" };
  const better = metric.higher_is_better ? d > 0 : d < 0;
  return { text, direction: better ? "better" : "worse", label: better ? "better" : "worse" };
}

/** The run the serving model is compared against: the newest run trained before it. */
export function previousRun(versions: ModelRun[]): ModelRun | null {
  const i = versions.findIndex((v) => v.status === "serving");
  return i >= 0 && i + 1 < versions.length ? versions[i + 1] ?? null : null;
}
