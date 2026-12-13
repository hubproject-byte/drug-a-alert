# API design

Base URL: `http://localhost:8000` · Versioned prefix: `/api/v1` · Interactive docs (OpenAPI): **`/docs`**

All bodies are JSON with `lower_snake_case` fields. Every response includes an `X-Request-ID` header
(send your own to correlate with upstream systems). Errors return `{"detail": ..., "request_id": ...}`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/predict` | Score one patient from their features — **the core prediction endpoint** |
| `POST` | `/api/v1/predict/batch` | Score up to `MAX_BATCH_SIZE` (default 1,000) patients |
| `GET` | `/api/v1/patients` | Worklist: filter, sort, page |
| `GET` | `/api/v1/patients/{id}` | One patient: features, prediction, reasons, action history |
| `POST` | `/api/v1/patients/{id}/actions` | Record what was done about an alert |
| `GET` | `/api/v1/stats` | Worklist counts (eligible, flagged, open, actioned by status) |
| `GET` | `/api/v1/options` | Allowed values for filters/forms (places, specialties, states, insurance) |
| `GET` | `/api/v1/model` | Deployed model: version, type, threshold, holdout metrics |
| `GET` | `/api/v1/metrics` | Monitoring: per-route requests/errors/latency; prediction count, alert rate, avg likelihood |
| `GET` | `/health` | Liveness/readiness: `ok` or `degraded`, model version, patients loaded |

## `POST /api/v1/predict`

Request — patient features at diagnosis:

```json
{
  "age": 68,
  "gender": "F",
  "physician_type": "EMERGENCY MEDICINE",
  "physician_state": "TX",
  "location_type": "EMERGENCY ROOM - HOSPITAL",
  "insurance_type": "MEDICARE",
  "has_diabetes": true,
  "has_hypertension": true,
  "num_symptoms": 2,
  "days_symptom_to_dx": 3,
  "num_visits_prior_year": 4
}
```

| Field | Type | Rules |
|---|---|---|
| `age` | int | 0–120, required |
| `gender` | string | `M`, `F` or `U`, required |
| `physician_type`, `physician_state`, `location_type`, `insurance_type` | string | required; unseen values are accepted and treated as "infrequent" |
| `has_diabetes`, `has_heart_disease`, `has_immunocompromised`, `has_obesity`, `has_hypertension`, `has_mental_health_disorders`, `has_difficulty_breathing` | bool | default `false` |
| `num_symptoms` | int | 0–20, default 0 |
| `days_symptom_to_dx` | int | −1 (none recorded) to 14, default −1 |
| `contraindication_level` | int | 0 none, 1 low, 2 medium, 3 high; default 0 |
| `num_visits_prior_year` | int | 0–366, default 0 |

Unknown fields are rejected (422), so typos never pass silently.

Response:

```json
{
  "likelihood_of_treatment": 0.1386,
  "is_eligible": true,
  "alert": true,
  "threshold": 0.15,
  "model_version": "202612121547-logistic_regression-63f94630",
  "eligibility": {
    "age": 68, "min_age": 12, "high_risk_age": 65,
    "meets_min_age": true, "high_risk_by_age": true,
    "high_risk_conditions": ["Diabetes", "Hypertension"],
    "is_high_risk": true, "is_eligible": true
  },
  "lowers_likelihood": [
    {"feature": "LOCATION_TYPE", "label": "Place of diagnosis", "value": "EMERGENCY ROOM - HOSPITAL", "effect": -0.1466},
    {"feature": "DAYS_SYMPTOM_TO_DX", "label": "Days from first symptom to diagnosis", "value": "3", "effect": -0.0294}
  ],
  "raises_likelihood": [
    {"feature": "PHYSICIAN_STATE", "label": "Physician state", "value": "TX", "effect": 0.0826}
  ]
}
```

- `likelihood_of_treatment` — calibrated probability (0–1) of being treated with Drug A.
- `is_eligible` — computed by the API (age ≥ 12 AND (age ≥ 65 OR ≥ 1 high-risk condition)); not accepted as input.
- `alert` — `is_eligible AND likelihood_of_treatment < threshold`.
- `eligibility` — the eligibility rule spelled out for this patient (which age test and which high-risk
  conditions apply), using the live `params.yaml` values. The UI shows it as the "Why this patient is flagged"
  checklist, so the explanation always matches the rule actually applied.
- `effect` — change in likelihood versus a typical eligible patient (−0.15 = −15 percentage points).

## `GET /api/v1/patients`

| Query | Values | Default |
|---|---|---|
| `flagged` | `true` / `false` | all |
| `eligible` | `true` / `false` | all |
| `status` | `open`, `acknowledged`, `prescribed`, `not_appropriate`, `patient_declined`, `dismissed` | all |
| `location_type`, `physician_type` | exact value from `/options` | all |
| `sort` | `likelihood`, `diagnosis_date`, `age`, `patient_id`; prefix `-` for descending | `likelihood` (most urgent first) |
| `limit` / `offset` | 1–200 / ≥ 0 | 50 / 0 |

Returns `{total, limit, offset, items: [{patient_id, diagnosis_date, age, location_type, likelihood_of_treatment, alert, top_reason, status, ...}]}`.

## `POST /api/v1/patients/{id}/actions`

```json
{"action": "not_appropriate", "reason": "Severe renal impairment", "user": "dr.smith"}
```

`action` ∈ `acknowledged`, `prescribed`, `not_appropriate`, `patient_declined`, `dismissed`. `user` is
required (2+ characters, whitespace trimmed) — there is no default. Stored with the model version and the
likelihood at that moment (201 Created). The patient's status becomes the latest action.

> **Identity.** In this demo the UI asks for the reviewer's name once and sends it. In production the API takes
> the user from the authenticated identity (hospital SSO token via the API gateway) and ignores any name in the
> body, so the audit trail cannot be spoofed.

## Status codes

| Code | When |
|---|---|
| 200 / 201 | Success / action recorded |
| 404 | Patient not found |
| 413 | Batch larger than `MAX_BATCH_SIZE` |
| 422 | Validation error — `detail` lists each field and why |
| 503 | Model or patient data not loaded (service degraded) — message says how to fix |
| 500 | Unexpected error — use `request_id` to find the log entry |

## Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `MODEL_PATH` | `models/alert_model.joblib` | Model artifact to serve |
| `DATA_DIR` | `data/interim` | Cleaned patient tables (EMR stand-in) |
| `ACTIONS_DB` | `data/app/actions.db` | Alert action store (SQLite) |
| `CORS_ORIGINS` | `http://localhost:5173,…` | Allowed browser origins |
| `MAX_BATCH_SIZE` | `1000` | Batch prediction limit |
| `LOG_LEVEL` | `INFO` | Log verbosity |

## Versioning

Breaking changes go to `/api/v2` while `/api/v1` keeps working until clients migrate. Additive changes (new
optional fields, new endpoints) stay in v1. The model version is returned with every prediction so downstream
systems can trace which model produced it.

## Production integration with the EMR

The EMR calls `POST /api/v1/predict` when Disease X is diagnosed (e.g. via a CDS Hooks service or an
integration engine), passing features from the encounter, and shows the alert with the top reasons inline.
Clinician responses come back through `POST /patients/{id}/actions`, closing the feedback loop.
