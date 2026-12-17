import type { InteractionRisk, TreatmentWindow } from "../lib/types";

const WINDOW_NOTE: Record<TreatmentWindow["status"], string> = {
  open: "Drug A must start within 5 days of symptom onset.",
  last_day: "Diagnosed on day 5 after symptom onset, the last day Drug A can start.",
  closed: "Drug A may no longer be effective. Check the symptom dates before deciding.",
  unknown: "No symptom recorded before diagnosis. Confirm onset with the patient.",
};

/** Treatment-window countdown and drug-interaction warning for one patient. */
export function ClinicalNotices({ window, risk }: { window: TreatmentWindow; risk: InteractionRisk }) {
  return (
    <section className="notices" aria-label="Clinical context">
      <div className={`notice window-${window.status}`}>
        <p className="notice-title">
          Treatment window (estimate): <strong>{window.label}</strong>
        </p>
        <p className="notice-text">{WINDOW_NOTE[window.status]} Estimated from the first symptom recorded in the 14 days before diagnosis; the data has no onset date.</p>
      </div>
      {risk.message && (
        <div className={risk.warning ? "notice notice-warning" : "notice notice-info"} role={risk.warning ? "alert" : undefined}>
          <p className="notice-title">
            {risk.warning ? "Check drug interactions" : "Review interactions"}: <strong>{risk.label} level</strong>
          </p>
          <p className="notice-text">{risk.message}</p>
        </div>
      )}
    </section>
  );
}
