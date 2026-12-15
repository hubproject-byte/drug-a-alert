import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ActionForm } from "../components/ActionForm";
import type { Action } from "../lib/types";

afterEach(cleanup);

const act = (id: number, action: Action["action"], user: string, reason: string | null = null): Action => ({
  id, patient_id: 2540, action, reason, user, created_at: "2026-12-15T15:39:00Z", model_version: "v1", likelihood: 0.02,
});

describe("ActionForm", () => {
  it("asks for an action when nothing is recorded yet", () => {
    render(<ActionForm patientId={2540} history={[]} reviewer="Dr A" onRecorded={() => {}} />);
    expect(screen.getByText("Record action", { selector: "h3" })).toBeTruthy();
    expect(screen.getByLabelText("Prescribed Drug A")).toBeTruthy();
  });

  it("shows a closed alert's outcome and hides the form until 'Update outcome'", () => {
    const history = [act(2, "not_appropriate", "Praneeth D", "Severe renal impairment"), act(1, "not_appropriate", "demo-seed")];
    render(<ActionForm patientId={2540} history={history} reviewer="Dr A" onRecorded={() => {}} />);
    expect(screen.getByText(/Alert closed/)).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("by Praneeth D");
    expect(screen.getByRole("status").textContent).toContain("Severe renal impairment");
    expect(screen.queryByLabelText("Prescribed Drug A")).toBeNull();

    fireEvent.click(screen.getByText("Update outcome"));
    expect(screen.getByLabelText("Prescribed Drug A")).toBeTruthy();
    expect(screen.getByText("Save new outcome")).toBeTruthy();
  });

  it("keeps the form open while the alert is only acknowledged", () => {
    render(<ActionForm patientId={2540} history={[act(1, "acknowledged", "Dr B")]} reviewer="Dr A" onRecorded={() => {}} />);
    expect(screen.getByText(/In progress/)).toBeTruthy();
    expect(screen.getByLabelText("Prescribed Drug A")).toBeTruthy();
  });
});
