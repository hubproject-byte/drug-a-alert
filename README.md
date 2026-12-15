# Drug A Alert

[![CI](https://github.com/hubproject-byte/drug-a-alert/actions/workflows/ci.yml/badge.svg)](https://github.com/hubproject-byte/drug-a-alert/actions/workflows/ci.yml)

EMR alert that flags patients diagnosed with Disease X who are **eligible for Drug A but unlikely to be
treated**, so the doctor can act at the point of diagnosis.

![Worklist and patient panel](docs/images/ui-worklist-patient.png)

## Quick start with Docker (recommended)

```bash
docker compose up --build
```

Open **http://localhost:8080** (UI) and **http://localhost:8000/docs** (API). The first run cleans the data
and trains the model inside a container (~15 s), then starts the API and UI. Check the API from inside its
container:

```bash
docker compose exec api python -m drug_a_alert.api.smoke_test     # 11/11 checks passed
```

Details: [`docs/deployment.md`](docs/deployment.md).

## Quick start without Docker

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

python -m drug_a_alert.pipeline all  # raw Excel -> cleaned data -> model_table -> trained model
pytest                               # run the tests
```

Outputs:
- `data/interim/*.parquet` — cleaned tables (stage `clean`)
- `data/processed/model_table.parquet` — model_table for training (stage `features`)
- `deliverables/model_table.csv` — model_table deliverable
- `models/alert_model.joblib` — trained model + metadata (stage `train`)
- `reports/model_report.md` — model performance report with figures (stage `train`)

Run one stage on its own: `python -m drug_a_alert.pipeline clean`, `... features` or `... train`.
With [DVC](https://dvc.org) installed, `dvc repro` re-runs only stages whose inputs changed.

## Project structure

```
params.yaml                 business rules & feature parameters (edit here, not in code)
dvc.yaml                    pipeline stages for DVC
src/drug_a_alert/
  config.py                 paths, data contract, params loader
  io.py                     Parquet read/write between stages
  pipeline.py               batch pipeline runner (CLI)
  data/sources.py           where raw data comes from (Excel now, warehouse later)
  data/clean.py             Step 1 — cleaning + validation (pure functions)
  features/build_model_table.py   Step 2 — features + model_table (pure functions)
  models/train.py           Step 3 — train, compare, select (LR vs Gradient Boosting)
  models/evaluate.py        Step 3 — metrics, threshold table, importance, figures
  models/alert_model.py     the deployable model: predict, explain, alert decision
  models/report.py          writes reports/model_report.md and metrics.json
  api/app.py                FastAPI routes, middleware, error handling, app factory
  api/schemas.py            request/response contract (Pydantic)
  api/repository.py         patient data access (EMR stand-in)
  api/actions.py            alert action store (SQLite)
  api/monitoring.py         request and model metrics
  api/smoke_test.py         end-to-end check of a running API (used in Docker and CI)
frontend/                   React + TypeScript UI (Vite)
  src/components/           Worklist, PatientPanel, LikelihoodScale, Drivers, ActionForm, ScorePatient, ModelPage
  src/lib/                  typed API client, types, formatting
Dockerfile                  API + pipeline image
docker-compose.yml          pipeline -> api -> ui, one command
frontend/Dockerfile         UI image (Node build -> nginx)
frontend/nginx.conf         serves UI, proxies /api to the API
tests/                      unit tests
docs/assumptions.md         every data/modelling decision, technical + plain language
docs/adr/                   architecture decision records
deliverables/               files submitted with the exercise
reports/                    model report, metrics, figures, benchmark (auto-generated)
experiments/                one-off analyses (model benchmark) — not part of the product
```

## Design

See [`docs/adr/0001-data-pipeline-design.md`](docs/adr/0001-data-pipeline-design.md) for how the pipeline is
built for production and scale (stages, Parquet, shared feature code for training and real-time scoring,
config-driven rules, DVC, scaling path).

## Model

Logistic Regression (champion) vs Gradient Boosting, trained on eligible patients, tested on the latest
~20% of diagnoses. Holdout ROC-AUC ≈ 0.68, well calibrated; at the 0.15 alert threshold ~90% of alerts point at
truly untreated patients (vs 80% baseline). See [`reports/model_report.md`](reports/model_report.md) and
[`docs/adr/0002-model-selection.md`](docs/adr/0002-model-selection.md).

A benchmark of 6 model families (XGBoost, LightGBM, Random Forest, neural network, …) tuned with HyperOpt
found no meaningful gain over Logistic Regression (best: +0.005 ROC-AUC over 25 splits) —
[`reports/model_benchmark.md`](reports/model_benchmark.md). Re-run it:
`pip install -e ".[experiments]"` then `python experiments/model_benchmark.py` (~5 min).
## Run the application (API + UI)

Two services, two terminals. Run the pipeline first so the model and data exist.

```bash
# Terminal 1 — API on http://localhost:8000  (interactive docs: /docs)
uvicorn drug_a_alert.api.app:app --reload

# Terminal 2 — UI on http://localhost:5173  (needs Node 20+)
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The UI forwards `/api` calls to the API, so no extra configuration is needed.

Try the API directly:

```bash
curl -X POST http://localhost:8000/api/v1/predict -H "Content-Type: application/json" \
  -d '{"age":68,"gender":"F","physician_type":"EMERGENCY MEDICINE","physician_state":"TX",
       "location_type":"EMERGENCY ROOM - HOSPITAL","insurance_type":"MEDICARE","has_diabetes":true}'
```

Tests: `pytest` (backend, 53) and `cd frontend && npm test` (UI, 6).

## Architecture

Monorepo with two services: a **FastAPI** service (validation, scoring, explanations, worklist, alert
actions, health and metrics) and a **React + TypeScript** UI. Both share one repo and CI; each runs in its own
container and can be scaled or released separately.

![Architecture](docs/images/architecture-overview.png)

- [`docs/architecture.md`](docs/architecture.md) — components, request flow, error handling, monitoring, scaling
- [`docs/api.md`](docs/api.md) — endpoints, request/response examples, status codes, configuration
- [`docs/adr/0003-application-architecture.md`](docs/adr/0003-application-architecture.md) — monorepo vs monolith vs microservices, stack choice
## Deployment

Two images (API + pipeline in Python; UI on nginx) orchestrated by `docker-compose.yml`: a one-off `pipeline`
job trains the model into a shared volume, the `api` starts once it succeeds, the `ui` once the API is healthy.
Non-root containers, healthchecks, environment-variable configuration, persistent action store.
See [`docs/deployment.md`](docs/deployment.md) for commands, volumes and the path to production.
## CI/CD

Every pull request runs four GitHub Actions jobs — **backend** (ruff lint/format, 57 tests, coverage ≥ 75%),
**pipeline** (full training run + model quality gate: ROC-AUC ≥ 0.65, alert precision ≥ 85%), **frontend**
(typecheck, tests, build) — and then **containers** (build the real images, start the stack, run the 11-check
smoke test). Verified images from `main` are pushed to ghcr.io tagged with the commit SHA. Dependabot keeps
dependencies current. See [`docs/ci-cd.md`](docs/ci-cd.md).

```bash
ruff check . && ruff format --check .    # same lint/format rules as CI
pytest --cov                             # tests + coverage
```

## Versioning

Git for code and rules, DVC for data and model files, a version stamp on every model that is returned with
every prediction and stored with every clinician action — so any alert can be traced to the exact code, data
and model behind it. Short-lived branches, PRs with review and green CI, Conventional Commits, semantic
version tags. See [`docs/versioning.md`](docs/versioning.md) (incl. how to resolve merge conflicts).

## Team and engineering standards

Team structure, engineering standards, code review rules, quality gates, monitoring, onboarding and mentoring:
[`docs/team-and-engineering.md`](docs/team-and-engineering.md). Day-to-day workflow for contributors:
[`CONTRIBUTING.md`](CONTRIBUTING.md).
