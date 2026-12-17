import { useState } from "react";
import { api, ApiError } from "../lib/api";
import { humanize } from "../lib/format";
import type { Options, PatientFeatures, Prediction } from "../lib/types";
import { AlertChecklist } from "./AlertChecklist";
import { ClinicalNotices } from "./ClinicalNotices";
import { Drivers } from "./Drivers";
import { LikelihoodScale } from "./LikelihoodScale";

const EXAMPLE: PatientFeatures = {
  age: 68, gender: "F", physician_type: "EMERGENCY MEDICINE", physician_state: "TX",
  location_type: "EMERGENCY ROOM - HOSPITAL", insurance_type: "MEDICARE",
  has_diabetes: true, has_heart_disease: false, has_immunocompromised: false, has_obesity: false,
  has_hypertension: true, has_mental_health_disorders: false, num_symptoms: 2, days_symptom_to_dx: 3,
  has_difficulty_breathing: false, contraindication_level: 0, num_visits_prior_year: 4,
};

const FLAGS: [keyof PatientFeatures, string][] = [
  ["has_diabetes", "Diabetes"], ["has_heart_disease", "Heart disease"],
  ["has_immunocompromised", "Immunocompromised"], ["has_obesity", "Obesity"],
  ["has_hypertension", "Hypertension"], ["has_mental_health_disorders", "Mental health disorder"],
  ["has_difficulty_breathing", "Difficulty breathing"],
];

/** Calls POST /predict with a hand-entered patient — for what-if checks and demos. */
export function ScorePatient({ options }: { options: Options | null }) {
  const [form, setForm] = useState<PatientFeatures>(EXAMPLE);
  const [result, setResult] = useState<Prediction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const set = <K extends keyof PatientFeatures>(k: K, v: PatientFeatures[K]) => setForm((f) => ({ ...f, [k]: v }));
  const num = (k: keyof PatientFeatures) => (e: React.ChangeEvent<HTMLInputElement>) =>
    set(k, Number(e.target.value) as never);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setResult(await api.predict(form));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't score the patient.");
    } finally {
      setBusy(false);
    }
  }

  const select = (k: "location_type" | "physician_type" | "physician_state" | "insurance_type", label: string) => (
    <label>
      {label}
      <select value={form[k]} onChange={(e) => set(k, e.target.value)}>
        {(options?.[k] ?? [form[k]]).map((o) => <option key={o} value={o}>{humanize(o)}</option>)}
      </select>
    </label>
  );

  return (
    <div className="score">
      <form className="score-form" onSubmit={submit}>
        <p className="muted">
          Enter a patient's details at diagnosis to see their likelihood of treatment. Nothing is saved.
        </p>
        <div className="form-grid">
          <label>Age<input type="number" min={0} max={120} value={form.age} onChange={num("age")} required /></label>
          <label>
            Gender
            <select value={form.gender} onChange={(e) => set("gender", e.target.value)}>
              <option value="F">Female</option><option value="M">Male</option><option value="U">Unknown</option>
            </select>
          </label>
          {select("location_type", "Place of diagnosis")}
          {select("physician_type", "Physician specialty")}
          {select("physician_state", "Physician state")}
          {select("insurance_type", "Insurance")}
          <label>Symptoms, 14 days before diagnosis<input type="number" min={0} max={20} value={form.num_symptoms} onChange={num("num_symptoms")} /></label>
          <label>
            Days from first symptom to diagnosis
            <input type="number" min={-1} max={14} value={form.days_symptom_to_dx} onChange={num("days_symptom_to_dx")} />
            <span className="hint">−1 if no symptom recorded</span>
          </label>
          <label>
            Contraindicated medication
            <select value={form.contraindication_level} onChange={(e) => set("contraindication_level", Number(e.target.value))}>
              <option value={0}>None</option><option value={1}>Low</option><option value={2}>Medium</option><option value={3}>High</option>
            </select>
          </label>
          <label>Visits, prior year<input type="number" min={0} max={366} value={form.num_visits_prior_year} onChange={num("num_visits_prior_year")} /></label>
        </div>
        <fieldset className="flags">
          <legend>Recorded before diagnosis</legend>
          {FLAGS.map(([k, label]) => (
            <label key={k} className="check">
              <input type="checkbox" checked={Boolean(form[k])} onChange={(e) => set(k, e.target.checked as never)} />
              {label}
            </label>
          ))}
        </fieldset>
        <div className="action-submit">
          <button type="submit" className="primary" disabled={busy}>{busy ? "Scoring…" : "Score patient"}</button>
          <button type="button" onClick={() => { setForm(EXAMPLE); setResult(null); }}>Reset example</button>
          {error && <span className="error-text" role="alert">{error}</span>}
        </div>
      </form>

      <div className="panel score-result" aria-live="polite">
        {result ? (
          <>
            <LikelihoodScale likelihood={result.likelihood_of_treatment} threshold={result.threshold}
              eligible={result.is_eligible} alert={result.alert} />
            <ClinicalNotices window={result.treatment_window} risk={result.interaction_risk} />
            <AlertChecklist prediction={result} />
            <Drivers lowers={result.lowers_likelihood} raises={result.raises_likelihood} />
          </>
        ) : (
          <p className="muted">The result appears here. Try changing the place of diagnosis to Office to see how much it matters.</p>
        )}
      </div>
    </div>
  );
}
