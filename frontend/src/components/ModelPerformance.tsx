import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { formatDateTimeSeconds, pct } from "../lib/format";
import { compare, formatMetric, previousRun } from "../lib/metrics";
import type { MetricInfo, ModelHistory, ModelRun, RunStatus } from "../lib/types";

// Headline metrics shown as tiles for the serving model, in this order
const HEADLINE = ["alert_precision", "alert_recall", "alert_f1", "roc_auc", "pr_auc", "accuracy"];
// Columns of the version table
const TABLE = ["roc_auc", "pr_auc", "brier", "alert_precision", "alert_recall", "alert_f1", "alert_rate", "accuracy"];

const STATUS: Record<RunStatus, string> = {
  serving: "Serving",
  newer_not_serving: "Newer, not serving",
  previous: "Previous",
};

const HELP: Record<string, string> = {
  alert_precision: "Of the alerts raised, the share whose patient was truly not treated",
  alert_recall: "Of all untreated eligible patients, the share the alerts reach",
  alert_f1: "Balance of alert precision and recall",
  roc_auc: "Ranking: chance a treated patient scores above an untreated one (0.5 = guessing)",
  pr_auc: "Ranking quality focused on the treated minority (baseline ≈ share treated)",
  accuracy: "At the F1-optimal cut-off. Always saying “not treated” would score the baseline shown",
};

function shortVersion(run: ModelRun) {
  return run.trained_at ? formatDateTimeSeconds(run.trained_at) : run.model_version;
}

// Short column headers for the version table (full names are on the tiles)
const SHORT: Record<string, string> = {
  roc_auc: "ROC-AUC",
  pr_auc: "PR-AUC",
  brier: "Brier",
  alert_precision: "Precision",
  alert_recall: "Recall",
  alert_f1: "F1",
  alert_rate: "Alerted",
  accuracy: "Accuracy",
};

/** Serving model's holdout metrics compared with the previous version, plus every version. */
export function ModelPerformance() {
  const [history, setHistory] = useState<ModelHistory | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .modelHistory()
      .then(setHistory)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load model metrics."));
  }, []);

  if (error) return <p className="error-text" role="alert">{error}</p>;
  if (!history) return <p className="muted">Loading model metrics…</p>;

  const serving = history.versions.find((v) => v.status === "serving") ?? history.versions[0];
  if (!serving) return <p className="muted">No model has been trained yet.</p>;
  const prev = previousRun(history.versions);
  const byKey = Object.fromEntries(history.metrics.map((m) => [m.key, m])) as Record<string, MetricInfo>;
  const gate = history.quality_gate;
  const newer = history.versions.filter((v) => v.status === "newer_not_serving").length;

  return (
    <section className="perf" aria-labelledby="perf-title">
      <div className="perf-head">
        <div>
          <h2 id="perf-title">Model performance</h2>
          <p className="muted">
            Measured on {serving.n_holdout ?? "held-out"} patients the model never saw (the most recent diagnoses).
            {prev ? ` Compared with the previous version, trained ${shortVersion(prev)}.` : ""}
          </p>
        </div>
        <p className={serving.passes_gate ? "gate gate-pass" : "gate gate-fail"}>
          {serving.passes_gate ? "Passes" : "Fails"} the quality gate: ROC-AUC ≥ {gate.min_roc_auc}, alert
          precision ≥ {pct(gate.min_alert_precision)}
        </p>
      </div>

      {history.note && <p className="perf-note">{history.note}</p>}
      {prev && prev.alert_threshold !== serving.alert_threshold && (
        <p className="perf-note">
          The alert threshold changed from {pct(prev.alert_threshold ?? 0)} to {pct(serving.alert_threshold ?? 0)} between
          these versions. A higher threshold alerts more patients: recall rises and precision falls, even when the model
          itself (ROC-AUC) is unchanged.
        </p>
      )}
      {newer > 0 && (
        <p className="perf-note">
          {newer === 1 ? "A newer model has" : `${newer} newer models have`} been trained but not deployed. Restart the API
          to serve the newest.
        </p>
      )}

      <div className="tiles">
        {HEADLINE.map((key) => {
          const m = byKey[key];
          if (!m) return null;
          const value = serving.metrics[key] ?? null;
          const delta = prev ? compare(m, value, prev.metrics[key] ?? null) : null;
          return (
            <div className="tile" key={key}>
              <p className="tile-label">{m.label}</p>
              <p className="tile-value">{formatMetric(key, value)}</p>
              {delta ? (
                <p className={`delta delta-${delta.direction}`}>
                  {delta.direction === "same" ? "No change" : `${delta.text}, ${delta.label}`}
                </p>
              ) : (
                <p className="delta delta-same">{prev ? "n/a" : "First version"}</p>
              )}
              {key === "accuracy" && serving.metrics.baseline_accuracy != null && (
                <p className="tile-help">Baseline {formatMetric("accuracy", serving.metrics.baseline_accuracy)}</p>
              )}
              <p className="tile-help">{HELP[key]}</p>
            </div>
          );
        })}
      </div>

      <h3 className="perf-sub">All versions</h3>
      <div className="table-wrap">
        <table className="list versions">
          <thead>
            <tr>
              <th scope="col">Trained</th>
              <th scope="col">Status</th>
              <th scope="col" className="num">Threshold</th>
              {TABLE.map((k) => (
                <th scope="col" className="num" key={k}>
                  {SHORT[k] ?? byKey[k]?.label ?? k}
                </th>
              ))}
              <th scope="col">Gate</th>
            </tr>
          </thead>
          <tbody>
            {history.versions.map((run) => (
              <tr key={run.model_version} className={run.status === "serving" ? "is-selected" : ""}>
                <td>
                  <span className="nowrap">{shortVersion(run)}</span>
                  <div className="row-sub">
                    {run.model_type}
                    {run.git_commit ? `, commit ${run.git_commit}` : ""}
                  </div>
                </td>
                <td className={`run-${run.status}`}>{STATUS[run.status]}</td>
                <td className="num">{run.alert_threshold != null ? pct(run.alert_threshold) : "n/a"}</td>
                {TABLE.map((k) => (
                  <td className="num" key={k}>
                    {formatMetric(k, run.metrics[k] ?? null)}
                  </td>
                ))}
                <td className={run.passes_gate ? "gate-cell-pass" : "gate-cell-fail"}>
                  {run.passes_gate ? "Pass" : "Fail"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        Precision, recall and F1 are for the alert (positive = not treated). Lower is better for Brier; higher is better
        for the others. “Alerted” is the share of eligible patients alerted, set mostly by the threshold. Each training run
        adds a row; the API serves the model it loaded at start-up.
      </p>
    </section>
  );
}
