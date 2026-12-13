# Deployment

## Run locally with Docker (one command)

Requires Docker Desktop (Windows/macOS) or Docker Engine + Compose v2 (Linux).

```bash
docker compose up --build
```

| What happens | |
|---|---|
| 1. Images build | `drug-a-alert-api` (Python) and `drug-a-alert-ui` (nginx + React build) |
| 2. `pipeline` runs once | cleans the raw data, builds features, trains and selects the model, writes the cleaned tables and the model to shared volumes, then **exits** (~15 s) |
| 3. `api` starts | only after the pipeline **succeeded**; loads model + data (read-only volumes); healthcheck on `/health` |
| 4. `ui` starts | only after the API is **healthy**; nginx serves the UI and forwards `/api` to the API |

Then open:

- **UI:** http://localhost:8080
- **API docs:** http://localhost:8000/docs

Stop with `Ctrl+C`, or run in the background with `docker compose up --build -d` and stop with
`docker compose down`. Add `-v` (`docker compose down -v`) to also delete the volumes (trained model, recorded
actions) for a completely fresh start.

## Prove the API works inside its container

```bash
docker compose exec api python -m drug_a_alert.api.smoke_test
```

Runs 11 checks against the live API from inside the container — health, prediction, eligibility explanation,
reasons, child never alerted, invalid input rejected, worklist, patient detail, action recorded, 404,
metrics — and exits non-zero on any failure (so CI can use it). Expected output ends with
`11/11 checks passed`.

Other useful commands:

```bash
docker compose ps                     # status + health of each service
docker compose logs -f api            # structured request logs (request_id, path, status, latency)
docker compose run --rm pipeline      # retrain the model (then: docker compose restart api)
curl http://localhost:8000/health     # or Invoke-RestMethod in PowerShell
```

## Images

| Image | Base | Contents | Notes |
|---|---|---|---|
| `drug-a-alert-api` | `python:3.12-slim` | package + dependencies, `params.yaml`, raw data | Runs as non-root user `app` (uid 10001); healthcheck; same image for pipeline and API so training and serving share code and library versions |
| `drug-a-alert-ui` | `node:22-alpine` → `nginx:1.27-alpine` | static React build (~250 KB) | Multi-stage: Node only in the build stage; gzip, long-cache hashed assets, security headers, SPA fallback |

`.dockerignore` files keep local state (venv, node_modules, generated data, models) and tests/docs out of the
images.

## Configuration

All runtime settings are environment variables (see [`docs/api.md`](api.md#configuration-environment-variables)):
`MODEL_PATH`, `DATA_DIR`, `ACTIONS_DB`, `CORS_ORIGINS`, `MAX_BATCH_SIZE`, `LOG_LEVEL`, and `DRUG_A_ALERT_HOME`
(root folder for `params.yaml`, data and models — `/app` in the image). The same image runs in every
environment; only the variables change.

## Volumes

| Volume | Written by | Read by | Purpose |
|---|---|---|---|
| `interim-data` | pipeline | api (read-only) | Cleaned patient tables (EMR stand-in) |
| `models` | pipeline | api (read-only) | Trained model artifact + metadata |
| `actions` | api | api | SQLite database of clinician actions — survives restarts |

## Path to production

The compose setup mirrors the production shape; each piece has a managed equivalent.

| Local (compose) | Production |
|---|---|
| `pipeline` service run on `up` | Scheduled job (Airflow / Prefect / cloud scheduler) weekly or on new data; model pushed to a **model registry** (MLflow / DVC remote / cloud bucket) only if it passes the evaluation gate |
| Shared volume for the model | API downloads the approved model version from the registry at start-up |
| `api` container, 1 replica | Container platform (Kubernetes, ECS, Cloud Run, Azure Container Apps), **N replicas** behind a load balancer; autoscale on CPU/latency; liveness/readiness probes on `/health` |
| Patient data from Parquet | Per-patient features from the EMR / feature store at diagnosis time |
| SQLite `actions` volume | Managed Postgres |
| nginx `ui` container | Static hosting on a CDN, or the same nginx image; TLS terminated at the load balancer |
| Name typed in the UI | Hospital SSO (OIDC/SAML) via the API gateway; API takes identity from the token |
| `docker compose logs` | Centralised logs (JSON already) + metrics (Prometheus/Grafana or cloud monitoring) with alerts on error rate, p95 latency, alert-rate drift |

**Release flow:** pull request → CI runs tests, builds images, runs the smoke test against the built
containers → images pushed to a registry tagged with the git SHA → deploy to staging → smoke test → promote to
production (rolling or blue/green). A new model version follows the same path, with canary rollout and the
ability to roll back to the previous model in the registry.

**Scaling note:** the API is stateless apart from the action store, so it scales horizontally once actions move
to Postgres. Each replica holds the model (~13 KB) and, in this demo, the scored patient table (~4k rows) in
memory; in production the patient lookup becomes a per-request feature-store read.
