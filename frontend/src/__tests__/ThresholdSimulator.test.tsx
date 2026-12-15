import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ThresholdSimulator } from "../components/ThresholdSimulator";
import { api } from "../lib/api";
import type { ThresholdSimulation } from "../lib/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const sim: ThresholdSimulation = {
  current_threshold: 0.15, eligible_patients: 1000, holdout_patients: 500, model_version: "v1",
  points: Array.from({ length: 36 }, (_, i) => {
    const t = (5 + i) / 100;
    return { threshold: t, alerts_now: 100 + i * 10, alert_rate_now: (100 + i * 10) / 1000, precision: 0.95 - i * 0.005, recall: 0.1 + i * 0.02 };
  }),
};

describe("ThresholdSimulator", () => {
  it("starts at the live threshold and shows the change when the slider moves", async () => {
    vi.spyOn(api, "thresholdSimulation").mockResolvedValue(sim);
    render(<ThresholdSimulator />);
    const slider = (await screen.findByLabelText(/Alert if likelihood is below/)) as HTMLInputElement;
    expect(slider.value).toBe("15");
    expect(screen.getAllByText("same as now").length).toBe(3);

    fireEvent.change(slider, { target: { value: "20" } });
    expect(screen.getByText("250")).toBeTruthy();
    expect(screen.getByText("+50 vs now")).toBeTruthy();
    expect(screen.getByText("Back to the current 15%")).toBeTruthy();
  });
});
