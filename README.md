# Drug A Treatment - Review

[![CI](https://github.com/hubproject-byte/drug-a-alert/actions/workflows/ci.yml/badge.svg)](https://github.com/hubproject-byte/drug-a-alert/actions/workflows/ci.yml)

An EMR alert that flags patients diagnosed with Disease X who are **eligible for Drug A but unlikely to be
treated**, so the clinician can consider it at the point of diagnosis — plus a worklist where care teams see
*why* each patient was flagged and record what they did.

![Worklist and patient panel](docs/images/ui-worklist-patient.png)

## Results at a glance

| | |
|---|---|
| Data | 115k medical events → **4,020** diagnosed patients → **2,678** eligible → **1,328** flagged |
| The gap | **82%** of eligible patients (2,187) had no Drug A recorded on or after diagnosis |
| Model | Logistic Regression — holdout ROC-AUC **0.69**, well calibrated (19.1% predicted vs 18.7% actual) |
| Benchmark | 6 model families tuned with HyperOpt (XGBoost, LightGBM, RF, MLP, …): best only **+0.006** AUC over 25 splits → simplest, most explainable model kept; **Optuna** matches HyperOpt within 0.002 |
| Alert precision / recall / F1 | At the 15% threshold: precision **89.5%** (vs 81% if everyone were alerted), recall **53.1%**, F1 **0.67** |
| Accuracy | Reported with its baseline: "always not treated" is 81.3% accurate and finds no one — so ranking (ROC-AUC) and precision/recall are the primary metrics |
| Strongest driver | Place of diagnosis — ER/hospital/lab patients are treated far less often than office or telehealth |
| Quality | 84 backend + 25 UI tests; CI with lint, coverage, **model quality gate** and containerised smoke test |

## Where to find each deliverable

| Exercise requirement | Where |
|---|---|
| 1 · Data cleaning | `src/drug_a_alert/data/clean.py` · decisions in [`docs/assumptions.md`](docs/assumptions.md#step-1--data-cleaning) |
| 2 · model_table (one row per patient, ≥ 2 extra features) | [`deliverables/model_table.csv`](deliverables/model_table.csv) · `features/build_model_table.py` · [assumptions](docs/assumptions.md#step-2--building-model_table) |
| 3a · Classification model | `src/drug_a_alert/models/` |
| 3b · Why this model | [`docs/adr/0002-model-selection.md`](docs/adr/0002-model-selection.md) · [`reports/model_benchmark.md`](reports/model_benchmark.md) |
| 3c · Performance | [`reports/model_report.md`](reports/model_report.md) (ROC/PR-AUC, accuracy vs baseline, precision/recall/F1, confusion matrix, calibration, threshold trade-off, importance) · [`reports/optuna_tuning.md`](reports/optuna_tuning.md) |
| 4a · Architecture (data, inference, errors, monitoring) | [`docs/architecture.md`](docs/architecture.md) |
| 4b · Clean, documented Python | `src/drug_a_alert/` · `tests/` |
| 4c · REST API (FastAPI) | `src/drug_a_alert/api/` · [`docs/api.md`](docs/api.md) · live docs at `/docs` |
| 4d · Architecture decision record | [`docs/adr/`](docs/adr/) — 0001 pipeline, 0002 model, **0003 application (monolith vs microservices)** |
| 4e · UI for business users | `frontend/` |
| 4f · Tech stack and maintainability | [ADR 0003](docs/adr/0003-application-architecture.md) |
| 5 · Containerisation | `Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` · [`docs/deployment.md`](docs/deployment.md) |
| 6 · Versioning (code, data, models; branching, merging, conflicts) | [`docs/versioning.md`](docs/versioning.md) |
| 7 · Team structure, standards, review, quality gates, CI/CD, monitoring, onboarding, mentoring | [`docs/team-and-engineering.md`](docs/team-and-engineering.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) |
| Optional · CI/CD | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) · [`docs/ci-cd.md`](docs/ci-cd.md) |
| Architecture diagram | [`docs/images/architecture-overview.png`](docs/images/architecture-overview.png) |
| Stakeholder demo guide (deck walkthrough, live demo, glossary, every "why") | [`docs/demo-guide.md`](docs/demo-guide.md) |

## Quick start with Docker (recommended)

```bash
docker compose up --build
```

Open **http://localhost:8080** (UI) and **http://localhost:8000/docs** (API). The first run cleans the data
and trains the model inside a container (~15 s), then starts the API and the UI. Prove the API works from
inside its container:

```bash
docker compose exec api python -m drug_a_alert.api.smoke_test     # 11/11 checks passed
```

Stop with `docker compose down` (add `-v` to also delete the trained model and recorded actions).

## Quick start without Docker

Python 3.10+ and Node 20+.

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m drug_a_alert.pipeline all                   # raw Excel -> clean data -> model_table -> model + report

uvicorn drug_a_alert.api.app:app --reload             # terminal 1: API on :8000
cd frontend && npm install && npm run dev             # terminal 2: UI on :5173
```

Tests and checks (same as CI):

```bash
ruff check . && ruff format --check .
pytest --cov                                          # 57 tests
cd frontend && npm test && npm run typecheck          # 11 tests
```

Score a patient from the command line:

```bash
curl -X POST http://localhost:8000/api/v1/predict -H "Content-Type: application/json" \
  -d '{"age":68,"gender":"F","physician_type":"EMERGENCY MEDICINE","physician_state":"TX",
       "location_type":"EMERGENCY ROOM - HOSPITAL","insurance_type":"MEDICARE","has_diabetes":true}'
```

## How it works

![Architecture](docs/images/architecture-overview.png)

1. **Pipeline** (`python -m drug_a_alert.pipeline all`) — cleans the raw tables, builds one summary row per
   patient using only what was known **at diagnosis**, trains and compares models on a time-based holdout,
   and writes a versioned model and an auto-generated report. Stages hand off through Parquet; business rules
   live in `params.yaml`; `dvc.yaml` versions data and models.
2. **Alert rule** — `alert = eligible AND likelihood < 15%`, where eligible = age ≥ 12 AND (age ≥ 65 OR a
   high-risk condition). Eligibility is a business rule computed by the API, never learned or accepted from callers.
3. **API** (FastAPI) — validates input, applies the rule, scores, explains (what-if against a typical patient),
   serves the worklist, records clinician actions with the model version, exposes `/health` and `/metrics`.
4. **UI** (React + TypeScript) — worklist of flagged patients; each patient shows the likelihood like a lab
   result, a checklist of *why* they are flagged, the main drivers, and buttons to record the outcome. The
   *About the model* tab shows the serving model's test metrics compared with earlier versions
   (`GET /api/v1/model/history`, fed by an append-only run history written on every training run).
   Each patient also shows a **treatment-window countdown** (Drug A must start within 5 days of symptoms) and
   a **drug-interaction warning**; the worklist can sort by most urgent window. The **Outcomes** tab shows what
   clinicians did with alerts (acceptance rate, reasons for not prescribing), and the **Alert threshold** tab
   lets product and clinical leads see how a different threshold would change alert volume, precision and recall.
5. **Delivery** — two containers (API + pipeline image, nginx UI) via `docker-compose.yml`; GitHub Actions runs
   lint, tests, a full retrain with a model quality gate, and a containerised smoke test on every PR.

Details: [`docs/architecture.md`](docs/architecture.md) · [`docs/api.md`](docs/api.md) ·
ADRs [0001](docs/adr/0001-data-pipeline-design.md) · [0002](docs/adr/0002-model-selection.md) ·
[0003](docs/adr/0003-application-architecture.md).

## Key assumptions

All decisions, with technical and plain-language explanations: [`docs/assumptions.md`](docs/assumptions.md).

| Topic | Assumption |
|---|---|
| Diagnosis date | Earliest `DISEASE_X` record per patient |
| Target | `TARGET = 1` if Drug A is recorded **on or after** the diagnosis date (same day counts); Drug A only before diagnosis is not treatment for this episode |
| Eligibility | "Over 12" read as **age ≥ 12**; age = diagnosis year − birth year |
| High-risk conditions | All 6 conditions in the data count (Data Dictionary defines every CONDITIONS row as high risk); `DISEASE_X` excluded. Lung disease, cancer and smoking are not in the data |
| No future information | History (conditions, symptoms, medications) is recorded **strictly before** the diagnosis date — the data has no times, so same-day order is unknown; symptoms from the 14 days before. The UI's treatment-window estimate also counts diagnosis-day symptoms (display only) |
| Model population | Trained and evaluated on eligible patients only (who the alert can fire for) |
| Threshold | 15%, configurable in `params.yaml` — a business decision; trade-off table in the model report |
| Patient data in the app | The cleaned case-study data stands in for the EMR; the actual outcome is not shown in the UI |

## Handoff: taking this to production

What a team would do next (details in [`docs/deployment.md`](docs/deployment.md) and
[`docs/team-and-engineering.md`](docs/team-and-engineering.md#9-how-id-lead-the-first-90-days)):

| Area | Now (prototype) | Production |
|---|---|---|
| Identity | Name entered once in the UI | Hospital SSO; API takes identity from the token |
| Patient data | Case-study tables scored at start-up | Per-patient features from the EMR / feature store at diagnosis (CDS Hooks) |
| Action store | SQLite volume | Managed Postgres with audit log |
| Models | Versioned artifact + CI quality gate | Model registry, scheduled retraining, canary promotion, rollback |
| Deployment | Docker Compose; images pushed to ghcr.io | Kubernetes / managed containers, staging → approval → production |
| Monitoring | `/health`, `/metrics`, structured logs | Dashboards and alerts: latency, errors, data drift, alert rate, acceptance rate |

**Known limitations:** moderate accuracy (ROC-AUC ≈ 0.69) — the model prioritises, the clinician decides;
data covers Apr–Jun 2022 only; missing physician/location data strongly predicts "not treated" (partly a
data-quality signal); associations, not causes.

## Project structure

```
params.yaml                 business rules & feature parameters (edit here, not in code)
dvc.yaml                    pipeline stages for DVC (data + model versioning)
src/drug_a_alert/
  config.py                 paths, data contract, params loader
  pipeline.py               batch pipeline runner (clean / features / train / all)
  data/                     sources (Excel now, warehouse later), cleaning + validation
  features/                 model_table: one row per patient at diagnosis
  models/                   training, evaluation, report, AlertModel (predict + explain)
  api/                      FastAPI app, schemas, patient repository, action store, monitoring, smoke test
frontend/                   React + TypeScript UI (Vite), Dockerfile, nginx.conf
tests/                      backend tests (pytest)
experiments/                model benchmark (6 model families, HyperOpt)
deliverables/model_table.csv
reports/                    model report, metrics, figures, benchmark (auto-generated)
docs/                       architecture, API, deployment, CI/CD, versioning, team, assumptions, ADRs
Dockerfile, docker-compose.yml, .github/ (CI, Dependabot, PR template, CODEOWNERS)
```
