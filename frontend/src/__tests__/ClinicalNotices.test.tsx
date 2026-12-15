import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ClinicalNotices } from "../components/ClinicalNotices";
import type { InteractionRisk, TreatmentWindow } from "../lib/types";

afterEach(cleanup);

const open: TreatmentWindow = { days_since_symptoms: 2, days_left: 3, status: "open", label: "3 days left of 5" };
const none: InteractionRisk = { level: 0, label: "none", warning: false, message: null };

describe("ClinicalNotices", () => {
  it("shows the treatment-window countdown", () => {
    render(<ClinicalNotices window={open} risk={none} />);
    expect(screen.getByText("3 days left of 5")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("raises a warning for a high interaction risk", () => {
    const high: InteractionRisk = { level: 3, label: "high", warning: true, message: "Check current medications." };
    render(<ClinicalNotices window={open} risk={high} />);
    expect(screen.getByRole("alert").textContent).toContain("Check drug interactions");
    expect(screen.getByText("Check current medications.")).toBeTruthy();
  });

  it("asks to confirm onset when it isn't recorded", () => {
    const unknown: TreatmentWindow = { days_since_symptoms: null, days_left: null, status: "unknown", label: "Symptom onset not recorded" };
    render(<ClinicalNotices window={unknown} risk={none} />);
    expect(screen.getByText(/Confirm onset with the patient/)).toBeTruthy();
  });
});
