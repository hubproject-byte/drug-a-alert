import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AlertChecklist } from "../components/AlertChecklist";
import type { Prediction } from "../lib/types";

afterEach(cleanup);

const base: Prediction = {
  likelihood_of_treatment: 0.02, is_eligible: true, alert: true, threshold: 0.15, model_version: "v1",
  lowers_likelihood: [], raises_likelihood: [],
  treatment_window: { days_since_symptoms: null, days_left: null, status: "unknown", label: "Symptom onset not recorded" },
  interaction_risk: { level: 0, label: "none", warning: false, message: null },
  eligibility: {
    age: 15, min_age: 12, high_risk_age: 65, meets_min_age: true, high_risk_by_age: false,
    high_risk_conditions: ["Immunocompromised"], is_high_risk: true, is_eligible: true,
  },
};

describe("AlertChecklist", () => {
  it("explains a flagged patient: age, high-risk condition and likelihood", () => {
    render(<AlertChecklist prediction={base} diagnosisDate="2022-06-29" />);
    expect(screen.getByText("Why this patient is flagged")).toBeTruthy();
    expect(screen.getByText("Diagnosed with Disease X")).toBeTruthy();
    expect(screen.getByText("Immunocompromised")).toBeTruthy();
    expect(screen.getByText("2%")).toBeTruthy();
    expect(screen.getByText(/Alert: eligible for Drug A but unlikely to be treated/)).toBeTruthy();
  });

  it("names age as the high-risk reason for a patient aged 65+", () => {
    const old = { ...base, eligibility: { ...base.eligibility, age: 70, high_risk_by_age: true, high_risk_conditions: [] } };
    render(<AlertChecklist prediction={old} />);
    expect(screen.getByText("Age 65 or older")).toBeTruthy();
  });

  it("shows which rule fails for an ineligible child", () => {
    const child: Prediction = {
      ...base, is_eligible: false, alert: false,
      eligibility: { ...base.eligibility, age: 10, meets_min_age: false, is_eligible: false },
    };
    render(<AlertChecklist prediction={child} />);
    expect(screen.getByText("Why there is no alert")).toBeTruthy();
    expect(screen.getByText("No alert: not eligible for Drug A.")).toBeTruthy();
  });
});
