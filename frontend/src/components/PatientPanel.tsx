import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import type { PatientDetail } from "../lib/types";
import { ActionForm } from "./ActionForm";
import { AlertChecklist } from "./AlertChecklist";
import { ClinicalNotices } from "./ClinicalNotices";
import { Drivers } from "./Drivers";
import { LikelihoodScale } from "./LikelihoodScale";
import { PatientFacts } from "./PatientFacts";

interface Props {
  patientId: number | null;
  reviewer: string | null;
  onChanged: () => void;
}

export function PatientPanel({ patientId, reviewer, onChanged }: Props) {
  const [patient, setPatient] = useState<PatientDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (patientId === null) return;
    let cancelled = false;
    setError(null);
    api
      .patient(patientId)
      .then((p) => !cancelled && setPatient(p))
      .catch((e) => !cancelled && setError(e instanceof ApiError ? e.message : "Couldn't load the patient."));
    return () => {
      cancelled = true;
    };
  }, [patientId, version]);

  if (patientId === null) {
    return (
      <aside className="panel panel-empty">
        <p>Select a patient from the worklist, or find one by ID, to see their likelihood of treatment and why.</p>
      </aside>
    );
  }
  if (error) {
    return (
      <aside className="panel">
        <p className="error-text" role="alert">{error}</p>
      </aside>
    );
  }
  if (!patient || patient.patient_id !== patientId) {
    return <aside className="panel panel-empty"><p className="muted">Loading patient {patientId}…</p></aside>;
  }

  const p = patient.prediction;
  return (
    <aside className="panel" aria-labelledby="patient-title">
      <header className="panel-head">
        <h2 id="patient-title">Patient {patient.patient_id}</h2>
        <span className="muted small">Model {p.model_version}</span>
      </header>
      <LikelihoodScale likelihood={p.likelihood_of_treatment} threshold={p.threshold}
        eligible={p.is_eligible} alert={p.alert} />
      <ClinicalNotices window={p.treatment_window} risk={p.interaction_risk} />
      <AlertChecklist prediction={p} diagnosisDate={patient.diagnosis_date} />
      <Drivers lowers={p.lowers_likelihood} raises={p.raises_likelihood} />
      <ActionForm
        patientId={patient.patient_id}
        history={patient.actions}
        reviewer={reviewer}
        onRecorded={() => {
          setVersion((v) => v + 1);
          onChanged();
        }}
      />
      <PatientFacts patient={patient} />
    </aside>
  );
}
