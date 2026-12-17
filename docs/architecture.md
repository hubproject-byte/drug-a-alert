# Solution architecture

Drug A Treatment - Review prompts a care-team review for Disease X patients who are **eligible for Drug A but unlikely to be treated**, at the
moment of diagnosis, and gives care teams a worklist to review and act on those alerts.

## System overview

![Architecture overview](images/architecture-overview.png)

<details><summary>Diagram source (Mermaid)</summary>

```mermaid
flowchart LR
    subgraph Sources["Data sources"]
        EMR[("EMR / data warehouse<br/>(case study: Excel)")]
    end

    subgraph Batch["Batch pipeline — python -m drug_a_alert.pipeline"]
        direction TB
        C["clean<br/>validate, dedupe"] --> F["features<br/>one row per patient"]
        F --> T["train<br/>LR vs GB, holdout, champion"]
    end

    subgraph Artifacts["Versioned artifacts (DVC)"]
        P[("Parquet tables<br/>data/interim, processed")]
        M[("Model artifact<br/>alert_model.joblib + metadata")]
        R[["Model report, metrics"]]
    end

    subgraph API["API service — FastAPI (container 1)"]
        direction TB
        V["Validation<br/>Pydantic schemas"] --> S["Scoring<br/>build_features + AlertModel<br/>eligibility rule + threshold"]
        S --> X["Explanations<br/>what-if reasons"]
        A[("Alert actions<br/>SQLite → Postgres")]
        MON["/health · /metrics<br/>request logs, IDs"]
    end

    subgraph UI["UI service — React + TypeScript (container 2)"]
        W["Worklist"] --- D["Patient panel<br/>likelihood, reasons, actions"]
        SP["Score a patient"]
    end

    EMR --> C
    C --> P
    F --> P
    T --> M
    T --> R
    P -- "patient features" --> S
    M -- "loaded at startup" --> S
    UI -- "HTTPS /api/v1 (JSON)" --> V
    D -- "record action" --> A
    EMRAlert["EMR alert hook<br/>(production)"] -. "POST /predict" .-> V
```
</details>

## Request flow: scoring a newly diagnosed patient

![Request flow](images/architecture-sequence.png)

<details><summary>Diagram source (Mermaid)</summary>

```mermaid
sequenceDiagram
    autonumber
    participant EMR as EMR / UI
    participant API as FastAPI
    participant Rules as Business rules
    participant Model as AlertModel
    EMR->>API: POST /api/v1/predict {age, location_type, ...}
    API->>API: Validate (Pydantic) → 422 with field errors if invalid
    API->>Rules: NUM_CONDITIONS, IS_HIGH_RISK, IS_ELIGIBLE (params.yaml)
    API->>Model: predict_likelihood(features)
    Model-->>API: likelihood (calibrated 0–1)
    API->>Model: explain(features) — what-if vs typical patient
    API->>API: alert = eligible AND likelihood < threshold
    API-->>EMR: {likelihood, is_eligible, alert, reasons, model_version}
    Note over API: Logged with request ID and latency,<br/>counted in /metrics (alert rate, avg likelihood)
```
</details>

## Components

| Component | Responsibility | Code |
|---|---|---|
| Batch pipeline | Clean raw data, build features, train and select model, write report | `src/drug_a_alert/pipeline.py`, `data/`, `features/`, `models/` |
| Feature logic | One implementation for training **and** real-time scoring (no training/serving skew) | `features/build_model_table.py` |
| Model artifact | Pipeline + feature list + threshold + explanation reference + metadata (version, data hash, git commit) | `models/alert_model.py` |
| API service | Validate input, apply eligibility rule, score, explain, worklist, record actions, health/metrics | `src/drug_a_alert/api/` |
| UI service | Worklist, patient detail with reasons, record action, score-a-patient form | `frontend/` |
| Configuration | Business rules, features, training, threshold — reviewed in PRs | `params.yaml` |
| Versioning | Code in Git; data and models in DVC; metrics tracked per run | `dvc.yaml` |

## Cross-cutting concerns

**Data processing.** Stages hand off through Parquet; each is re-runnable alone; validation fails the run on
bad data (unknown categories, orphan IDs, future dates, duplicate patients). See ADR 0001.

**Model inference.** The model is loaded once at API startup (~1 s). A prediction is one scikit-learn call plus
one per feature for explanations — a few milliseconds. Eligibility is a rule computed by the API from the
features, never taken from the caller.

**Error handling.**

| Situation | Behaviour |
|---|---|
| Invalid input | 422 listing each bad field (Pydantic) |
| Unknown patient | 404 with request ID |
| Batch too large | 413 with the limit |
| Model or data missing at startup | Service starts **degraded**: `/health` says so, scoring endpoints return 503 with the fix (`pipeline all`) |
| Unexpected error | 500 with request ID; full stack trace in the log, not in the response |
| Unseen category (e.g. new location type) | Handled by the encoder as "infrequent" — still scored |
| API unreachable (UI) | Banner explaining how to start it; each panel shows its own error |

**Monitoring.**
- *Service:* `/health` (liveness/readiness for the orchestrator), per-route request/error counts and latency at
  `/metrics`, structured JSON request logs with request IDs.
- *Model:* `/metrics` tracks prediction count, alert rate and average likelihood. Compare with the training
  reference (treated rate 20%, alert rate ~43% of eligible on the holdout); a sustained shift signals drift.
- *Outcome:* recorded actions give the alert acceptance rate (prescribed ÷ alerted) — the business KPI —
  and become labelled data for retraining.
- *Production:* export the same counters to Prometheus/Grafana or a cloud monitoring service; alert on
  error rate, latency p95, alert-rate drift, and failed pipeline runs.

**Security and privacy (production).** Patient data is PHI: TLS everywhere, authentication via the hospital's
identity provider (OIDC/SAML) with role-based access, audit log of every view and action (the action store
already records user and model version), no PHI in logs (only patient IDs), data kept in-region.

## Scaling

| Dimension | Today | At scale |
|---|---|---|
| Scoring traffic | 1 API container | Stateless API → N replicas behind a load balancer; model file read-only in each |
| Patient lookups | In-memory from Parquet | Feature store / EMR query per patient at diagnosis time |
| Alert actions | SQLite file | Managed Postgres |
| Training data | pandas | DuckDB/Polars → dbt/Spark in the warehouse (ADR 0001) |
| Model updates | Restart with new artifact | Model registry; blue/green or canary rollout of a new version |
| UI | Static files | CDN; unchanged code |

See [ADR 0003](adr/0003-application-architecture.md) for the monorepo / two-service decision and the
technology choices.
