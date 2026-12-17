"""Request and response models — the API contract.

Pydantic validates every request before it reaches the model, so bad input
returns a clear 422 error naming the field, instead of a confusing model
failure. JSON uses lower_snake_case; the mapping to model column names lives
here in one place.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

# --------------------------------------------------------------------------- #
# Input
# --------------------------------------------------------------------------- #
# JSON field -> model_table column
FEATURE_COLUMNS = {
    "age": "PATIENT_AGE",
    "gender": "PATIENT_GENDER",
    "physician_type": "PHYSICIAN_TYPE",
    "physician_state": "PHYSICIAN_STATE",
    "location_type": "LOCATION_TYPE",
    "insurance_type": "INSURANCE_TYPE",
    "has_diabetes": "HAS_DIABETES",
    "has_heart_disease": "HAS_HEART_DISEASE",
    "has_immunocompromised": "HAS_IMMUNOCOMPROMISED",
    "has_obesity": "HAS_OBESITY",
    "has_hypertension": "HAS_HYPERTENSION",
    "has_mental_health_disorders": "HAS_MENTAL_HEALTH_DISORDERS",
    "num_symptoms": "NUM_SYMPTOMS",
    "days_symptom_to_dx": "DAYS_SYMPTOM_TO_DX",
    "has_difficulty_breathing": "HAS_DIFFICULTY_BREATHING",
    "contraindication_level": "CONTRAINDICATION_LEVEL",
    "num_visits_prior_year": "NUM_VISITS_PRIOR_YEAR",
}


class PatientFeatures(BaseModel):
    """Features of one patient at the moment of Disease X diagnosis."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "age": 68,
                "gender": "F",
                "physician_type": "EMERGENCY MEDICINE",
                "physician_state": "TX",
                "location_type": "EMERGENCY ROOM - HOSPITAL",
                "insurance_type": "MEDICARE",
                "has_diabetes": True,
                "has_heart_disease": False,
                "has_immunocompromised": False,
                "has_obesity": False,
                "has_hypertension": True,
                "has_mental_health_disorders": False,
                "num_symptoms": 2,
                "days_symptom_to_dx": 3,
                "has_difficulty_breathing": False,
                "contraindication_level": 0,
                "num_visits_prior_year": 4,
            }
        },
    )

    age: int = Field(ge=0, le=120, description="Age at diagnosis (years)")
    gender: str = Field(pattern="^[MFU]$", description="M, F or U (unknown)")
    physician_type: str = Field(min_length=1, max_length=100, description="Diagnosing physician specialty")
    physician_state: str = Field(min_length=1, max_length=20, description="Physician state code, or UNKNOWN")
    location_type: str = Field(min_length=1, max_length=120, description="Place of diagnosis")
    insurance_type: str = Field(
        min_length=1, max_length=30, description="COMMERCIAL, MEDICARE, MEDICAID, CASH, UNSPECIFIED"
    )
    has_diabetes: bool = False
    has_heart_disease: bool = False
    has_immunocompromised: bool = False
    has_obesity: bool = False
    has_hypertension: bool = False
    has_mental_health_disorders: bool = False
    num_symptoms: int = Field(0, ge=0, le=20, description="Distinct symptoms in the 14 days before the diagnosis date")
    days_symptom_to_dx: int = Field(
        -1,
        ge=-1,
        le=14,
        description="Days from the first symptom (14 days before diagnosis) to diagnosis; -1 = none recorded",
    )
    has_difficulty_breathing: bool = False
    contraindication_level: int = Field(0, ge=0, le=3, description="0 none, 1 low, 2 medium, 3 high")
    num_visits_prior_year: int = Field(0, ge=0, le=366)


def features_to_frame(items: list[PatientFeatures]) -> pd.DataFrame:
    """Convert validated requests into the column layout the model expects."""
    rows = []
    for item in items:
        data = item.model_dump()
        row = {FEATURE_COLUMNS[k]: (int(v) if isinstance(v, bool) else v) for k, v in data.items()}
        for col in ("PATIENT_GENDER", "PHYSICIAN_TYPE", "PHYSICIAN_STATE", "LOCATION_TYPE", "INSURANCE_TYPE"):
            row[col] = str(row[col]).strip().upper()
        rows.append(row)
    return pd.DataFrame(rows)


class BatchPredictRequest(BaseModel):
    patients: list[PatientFeatures] = Field(min_length=1)


class ActionType(str, Enum):
    acknowledged = "acknowledged"  # clinician saw the alert, will review
    prescribed = "prescribed"  # Drug A prescribed
    not_appropriate = "not_appropriate"  # clinical reason not to treat
    patient_declined = "patient_declined"
    dismissed = "dismissed"  # alert not useful


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: ActionType
    reason: str | None = Field(None, max_length=500)
    # Demo: the reviewer's name, entered once in the UI. Production: taken from the
    # authenticated identity (SSO token) by the API, never from the request body.
    user: str = Field(min_length=2, max_length=100, description="Who recorded the action")


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
class Driver(BaseModel):
    feature: str
    label: str = Field(description="Plain-language feature name")
    value: str
    effect: float = Field(description="Change in likelihood vs a typical eligible patient (−0.05 = −5 points)")


class Eligibility(BaseModel):
    """Why the patient is (or is not) eligible — the business rule, spelled out.

    Computed by the API from params.yaml so the explanation always matches the
    rule actually applied."""

    age: int
    min_age: int = Field(description="Minimum age for Drug A")
    high_risk_age: int = Field(description="Age at which a patient is high risk on age alone")
    meets_min_age: bool
    high_risk_by_age: bool
    high_risk_conditions: list[str] = Field(description="Plain-language names of high-risk conditions present")
    is_high_risk: bool
    is_eligible: bool


class TreatmentWindow(BaseModel):
    days_since_symptoms: int | None
    days_left: int | None
    status: str = Field(description="open | last_day | closed | unknown")
    label: str


class InteractionRisk(BaseModel):
    level: int = Field(ge=0, le=3)
    label: str = Field(description="none | low | medium | high")
    warning: bool = Field(description="True for a high level: check interactions before prescribing")
    message: str | None


class Prediction(BaseModel):
    likelihood_of_treatment: float = Field(ge=0, le=1)
    is_eligible: bool
    alert: bool = Field(description="True if eligible AND likelihood below threshold")
    threshold: float
    model_version: str
    eligibility: Eligibility
    treatment_window: TreatmentWindow
    interaction_risk: InteractionRisk
    lowers_likelihood: list[Driver] = []
    raises_likelihood: list[Driver] = []


class BatchPrediction(BaseModel):
    predictions: list[Prediction]
    alerts: int


class Action(BaseModel):
    id: int
    patient_id: int
    action: ActionType
    reason: str | None
    user: str
    created_at: datetime
    model_version: str | None
    likelihood: float | None


class PatientSummary(BaseModel):
    patient_id: int
    diagnosis_date: date
    age: int
    gender: str
    location_type: str
    physician_type: str
    physician_state: str
    likelihood_of_treatment: float
    is_eligible: bool
    alert: bool
    top_reason: str | None = Field(None, description="Strongest factor lowering likelihood")
    status: str = Field("open", description="Latest action, or 'open' if none")
    window_status: str = Field(description="open | last_day | closed | unknown")
    window_days_left: int | None
    window_label: str
    interaction_level: int = Field(ge=0, le=3)


class PatientList(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[PatientSummary]


class PatientDetail(BaseModel):
    patient_id: int
    diagnosis_date: date
    features: PatientFeatures
    num_conditions: int
    is_high_risk: bool
    prediction: Prediction
    actions: list[Action]


class Stats(BaseModel):
    patients: int
    eligible: int
    flagged: int
    actioned: int
    by_status: dict[str, int]
    threshold: float
    model_version: str


class ModelInfo(BaseModel):
    model_version: str
    model_type: str
    trained_at: str
    threshold: float
    holdout_roc_auc: float
    holdout_pr_auc: float
    training_patients: int
    features: dict


class MetricInfo(BaseModel):
    key: str
    label: str
    higher_is_better: bool | None = Field(description="None = a volume, neither better nor worse")


class ModelRun(BaseModel):
    model_version: str
    model_type: str
    trained_at: str | None
    git_commit: str | None
    training_data_sha256: str | None
    alert_threshold: float | None
    n_train: int | None
    n_holdout: int | None
    cv_roc_auc: float | None
    metrics: dict[str, float | None]
    passes_gate: bool
    status: str = Field(description="serving | newer_not_serving | previous")


class ModelHistory(BaseModel):
    serving_version: str
    quality_gate: dict[str, float]
    metrics: list[MetricInfo]
    versions: list[ModelRun] = Field(description="Newest first")
    note: str | None = None


class ThresholdPoint(BaseModel):
    threshold: float
    alerts_now: int = Field(description="Eligible patients in the current worklist who would be alerted")
    alert_rate_now: float
    precision: float | None = Field(description="Holdout: share of alerts truly untreated")
    recall: float = Field(description="Holdout: share of untreated eligible patients reached")


class ThresholdSimulation(BaseModel):
    current_threshold: float
    eligible_patients: int
    holdout_patients: int | None
    model_version: str
    points: list[ThresholdPoint]


class GroupOutcome(BaseModel):
    group: str
    actioned: int
    prescribed: int
    not_appropriate: int
    prescribed_rate: float


class ReasonCount(BaseModel):
    reason: str
    count: int


class DayCount(BaseModel):
    date: str
    actioned: int


class RecentAction(BaseModel):
    id: int
    patient_id: int
    action: ActionType
    reason: str | None
    user: str
    created_at: str
    likelihood: float | None


class Outcomes(BaseModel):
    flagged: int = Field(description="Patients with an active alert")
    actioned: int = Field(description="Flagged patients with at least one recorded action")
    actioned_rate: float
    prescribed: int
    acceptance_rate: float | None = Field(description="Prescribed ÷ actioned (alert acceptance)")
    by_outcome: dict[str, int]
    by_place: list[GroupOutcome]
    by_specialty: list[GroupOutcome]
    top_reasons: dict[str, list[ReasonCount]]
    by_day: list[DayCount]
    recent: list[RecentAction]
    demo_actions: int = Field(description="Counted outcomes that come from the demo seed script (user 'demo-seed')")


class Health(BaseModel):
    status: str
    model_loaded: bool
    model_version: str | None
    patients_loaded: int


class ErrorResponse(BaseModel):
    detail: str
    request_id: str | None = None
