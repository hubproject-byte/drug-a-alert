import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OutcomesView } from "../components/OutcomesView";
import { api } from "../lib/api";
import type { Outcomes } from "../lib/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const empty: Outcomes = {
  flagged: 10, actioned: 0, actioned_rate: 0, prescribed: 0, acceptance_rate: null,
  by_outcome: { prescribed: 0, acknowledged: 0, not_appropriate: 0, patient_declined: 0, dismissed: 0 },
  by_place: [], by_specialty: [], top_reasons: {}, by_day: [], recent: [], demo_actions: 0,
};

describe("OutcomesView", () => {
  it("guides the user when nothing has been recorded", async () => {
    vi.spyOn(api, "outcomes").mockResolvedValue(empty);
    render(<OutcomesView refreshKey={0} />);
    expect(await screen.findByText("No outcomes recorded yet")).toBeTruthy();
  });

  it("labels synthetic demo actions", async () => {
    vi.spyOn(api, "outcomes").mockResolvedValue({
      ...empty, actioned: 4, actioned_rate: 0.4, prescribed: 1, acceptance_rate: 0.25, demo_actions: 4,
      by_outcome: { ...empty.by_outcome, prescribed: 1, dismissed: 3 },
    });
    render(<OutcomesView refreshKey={0} />);
    expect(await screen.findByText(/4 synthetic demo outcomes/)).toBeTruthy();
    expect(screen.getByText("25.0%")).toBeTruthy();
  });
});
