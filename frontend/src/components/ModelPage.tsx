import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { formatDateTime, pct } from "../lib/format";
import type { ModelInfo } from "../lib/types";
import { ModelPerformance } from "./ModelPerformance";

/** What the model is, how good it is, and how to read an alert — for business users. */
export function ModelPage() {
  const [info, setInfo] = useState<ModelInfo | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.model().then(setInfo).catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load model details."));
  }, []);

  if (error) return <p className="error-text" role="alert">{error}</p>;
  if (!info) return <p className="muted">Loading model details…</p>;

  return (
    <div className="model-page">
      <ModelPerformance />
      <section>
        <h2>How alerts work</h2>
        <p>
          When a patient is diagnosed with Disease X, the model estimates how likely they are to be prescribed
          Drug A, based on patients diagnosed earlier. An alert is raised only when the patient is
          <strong> eligible</strong> (12 or older and high risk: 65 or older, or a high-risk condition)
          <strong> and</strong> their likelihood is below <strong>{pct(info.threshold)}</strong>.
        </p>
        <p>
          The reasons shown with each patient compare them with a typical eligible patient. Where the patient
          was diagnosed matters most: patients diagnosed in hospitals, emergency rooms and labs are treated far
          less often than those seen in a doctor's office or by telehealth.
        </p>
        <p>
          The model shows who is unlikely to be treated, not whether they should be. A clinician decides; recording
          the outcome helps measure whether alerts are useful and improves the next model.
        </p>
      </section>
      <section>
        <h2>Deployed model</h2>
        <table className="facts">
          <tbody>
            <tr><th scope="row">Type</th><td>{info.model_type}</td></tr>
            <tr><th scope="row">Version</th><td>{info.model_version}</td></tr>
            <tr><th scope="row">Trained</th><td>{formatDateTime(info.trained_at)}</td></tr>
            <tr><th scope="row">Trained on</th><td>{info.training_patients.toLocaleString()} eligible patients</td></tr>
            <tr><th scope="row">Alert threshold</th><td>{pct(info.threshold)}</td></tr>
            <tr>
              <th scope="row">Ranking accuracy (ROC-AUC)</th>
              <td>{info.holdout_roc_auc.toFixed(2)} <span className="muted">on later patients it never saw; 0.5 = guessing, 1 = perfect</span></td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  );
}
