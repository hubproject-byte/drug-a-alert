import { describe, expect, it } from "vitest";
import { compare, formatMetric, previousRun } from "../lib/metrics";
import type { ModelRun } from "../lib/types";

const up = { key: "roc_auc", label: "ROC-AUC", higher_is_better: true };
const brier = { key: "brier", label: "Brier score", higher_is_better: false };
const share = { key: "alert_precision", label: "Alert precision", higher_is_better: true };
const volume = { key: "alert_rate", label: "Share alerted", higher_is_better: null };

describe("metric comparison", () => {
  it("calls a higher ROC-AUC better and a higher Brier score worse", () => {
    expect(compare(up, 0.69, 0.68)).toMatchObject({ text: "+0.010", direction: "better" });
    expect(compare(brier, 0.16, 0.15)).toMatchObject({ text: "+0.010", direction: "worse" });
  });

  it("shows shares in percentage points", () => {
    expect(compare(share, 0.896, 0.924)).toMatchObject({ text: "−2.8 pts", direction: "worse" });
  });

  it("treats tiny differences as no change and volumes as neither better nor worse", () => {
    expect(compare(up, 0.6812, 0.6810)).toMatchObject({ direction: "same", label: "no change" });
    expect(compare(volume, 0.43, 0.30)).toMatchObject({ direction: "changed", label: "higher" });
  });

  it("formats shares as % and scores as decimals", () => {
    expect(formatMetric("alert_recall", 0.481)).toBe("48.1%");
    expect(formatMetric("roc_auc", 0.6812)).toBe("0.681");
    expect(formatMetric("roc_auc", null)).toBe("n/a");
  });

  it("compares the serving model with the run just before it", () => {
    const run = (v: string, status: ModelRun["status"]) => ({ model_version: v, status }) as ModelRun;
    expect(previousRun([run("c", "newer_not_serving"), run("b", "serving"), run("a", "previous")])?.model_version).toBe("a");
    expect(previousRun([run("b", "serving")])).toBeNull();
  });
});
