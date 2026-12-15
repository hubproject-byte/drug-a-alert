// Types mirroring the FastAPI response models (src/drug_a_alert/api/schemas.py).
// Keep in sync with the API; the OpenAPI schema at /docs is the source of truth.

export type ActionType =
  | "acknowledged"
  | "prescribed"
  | "not_appropriate"
  | "patient_declined"
  | "dismissed";

export type Status = ActionType | "open";

export interface Driver {
  feature: string;
  label: string;
  value: string;
  effect: number; // change in likelihood vs a typical eligible patient (−0.05 = −5 points)
}

export interface Eligibility {
  age: number;
  min_age: number;
  high_risk_age: number;
  meets_min_age: boolean;
  high_risk_by_age: boolean;
  high_risk_conditions: string[];
  is_high_risk: boolean;
  is_eligible: boolean;
}

export type WindowStatus = "open" | "last_day" | "closed" | "unknown";

export interface TreatmentWindow {
  days_since_symptoms: number | null;
  days_left: number | null;
  status: WindowStatus;
  label: string;
}

export interface InteractionRisk {
  level: number;
  label: "none" | "low" | "medium" | "high";
  warning: boolean;
  message: string | null;
}

export interface Prediction {
  likelihood_of_treatment: number;
  is_eligible: boolean;
  alert: boolean;
  threshold: number;
  model_version: string;
  eligibility: Eligibility;
  treatment_window: TreatmentWindow;
  interaction_risk: InteractionRisk;
  lowers_likelihood: Driver[];
  raises_likelihood: Driver[];
}

export interface PatientFeatures {
  age: number;
  gender: string;
  physician_type: string;
  physician_state: string;
  location_type: string;
  insurance_type: string;
  has_diabetes: boolean;
  has_heart_disease: boolean;
  has_immunocompromised: boolean;
  has_obesity: boolean;
  has_hypertension: boolean;
  has_mental_health_disorders: boolean;
  num_symptoms: number;
  days_symptom_to_dx: number;
  has_difficulty_breathing: boolean;
  contraindication_level: number;
  num_visits_prior_year: number;
}

export interface Action {
  id: number;
  patient_id: number;
  action: ActionType;
  reason: string | null;
  user: string;
  created_at: string;
  model_version: string | null;
  likelihood: number | null;
}

export interface PatientSummary {
  patient_id: number;
  diagnosis_date: string;
  age: number;
  gender: string;
  location_type: string;
  physician_type: string;
  physician_state: string;
  likelihood_of_treatment: number;
  is_eligible: boolean;
  alert: boolean;
  top_reason: string | null;
  status: Status;
  window_status: WindowStatus;
  window_days_left: number | null;
  window_label: string;
  interaction_level: number;
}

export interface PatientList {
  total: number;
  limit: number;
  offset: number;
  items: PatientSummary[];
}

export interface PatientDetail {
  patient_id: number;
  diagnosis_date: string;
  features: PatientFeatures;
  num_conditions: number;
  is_high_risk: boolean;
  prediction: Prediction;
  actions: Action[];
}

export interface Stats {
  patients: number;
  eligible: number;
  flagged: number;
  actioned: number;
  by_status: Record<string, number>;
  threshold: number;
  model_version: string;
}

export interface ModelInfo {
  model_version: string;
  model_type: string;
  trained_at: string;
  threshold: number;
  holdout_roc_auc: number;
  holdout_pr_auc: number;
  training_patients: number;
  features: { categorical?: string[]; numeric?: string[] };
}

export interface Options {
  location_type: string[];
  physician_type: string[];
  physician_state: string[];
  insurance_type: string[];
}

export interface WorklistQuery {
  flagged?: boolean;
  eligible?: boolean;
  status?: Status | "";
  location_type?: string;
  physician_type?: string;
  sort?: string;
  hide_high_interaction?: boolean;
  limit?: number;
  offset?: number;
}

export interface MetricInfo {
  key: string;
  label: string;
  higher_is_better: boolean | null; // null = a volume, neither better nor worse
}

export type RunStatus = "serving" | "newer_not_serving" | "previous";

export interface ModelRun {
  model_version: string;
  model_type: string;
  trained_at: string | null;
  git_commit: string | null;
  training_data_sha256: string | null;
  alert_threshold: number | null;
  n_train: number | null;
  n_holdout: number | null;
  cv_roc_auc: number | null;
  metrics: Record<string, number | null>;
  passes_gate: boolean;
  status: RunStatus;
}

export interface ModelHistory {
  serving_version: string;
  quality_gate: { min_roc_auc: number; min_alert_precision: number };
  metrics: MetricInfo[];
  versions: ModelRun[]; // newest first
  note: string | null;
}

export interface ThresholdPoint {
  threshold: number;
  alerts_now: number;
  alert_rate_now: number;
  precision: number | null;
  recall: number;
}

export interface ThresholdSimulation {
  current_threshold: number;
  eligible_patients: number;
  holdout_patients: number | null;
  model_version: string;
  points: ThresholdPoint[];
}

export interface GroupOutcome {
  group: string;
  actioned: number;
  prescribed: number;
  not_appropriate: number;
  prescribed_rate: number;
}

export interface Outcomes {
  flagged: number;
  actioned: number;
  actioned_rate: number;
  prescribed: number;
  acceptance_rate: number | null;
  by_outcome: Record<ActionType, number>;
  by_place: GroupOutcome[];
  by_specialty: GroupOutcome[];
  top_reasons: Partial<Record<ActionType, { reason: string; count: number }[]>>;
  by_day: { date: string; actioned: number }[];
  recent: { id: number; patient_id: number; action: ActionType; reason: string | null; user: string; created_at: string; likelihood: number | null }[];
  demo_actions: number;
}
