# ADR 0003 — Application architecture: monorepo, two services, FastAPI + React

- **Status:** Accepted
- **Date:** 2026-12-12
- **Scope:** Step 4 (API, UI, architecture, technology stack)

## Context

The exercise needs a full-stack product: a REST API that serves treatment-likelihood predictions, and a UI
where clinicians or care coordinators review flagged patients, see why they were flagged and act on the alert.
The team building and running it will be small at first; the system must be easy to run locally, easy to
onboard into, and able to scale without a rewrite.

## Decision 1 — Monorepo with two services (not a single monolith, not 3+ microservices)

One Git repository containing:

- **API service** (Python, FastAPI): validation, scoring, explanations, worklist, alert actions, health/metrics.
  Shares the `drug_a_alert` package with the training pipeline.
- **UI service** (React + TypeScript): static files served by a web server, talking to the API over `/api/v1`.

Each service has its own container (Step 5) and can be deployed, scaled and released separately.

| Option | For | Against | Verdict |
|---|---|---|---|
| Single monolith (API serves UI) | Simplest deploy | UI and model scale and release together; front-end and ML changes block each other | Rejected |
| **Monorepo, 2 services** | One place for code, docs, CI; atomic PRs across API + UI; independent deploy/scale; feature code shared by training and serving | Two containers to run (docker-compose makes it one command) | **Chosen** |
| 3+ microservices (inference, patient data, actions, UI) | Max independence | Network hops, distributed failures, more infra and on-call for a small team; no current scaling need justifies it | Rejected for now |

**Why this split is the right seam:** the UI and the API change for different reasons and at different speeds
(UX iterations vs model/feature changes) and have very different runtime profiles (static files vs CPU-bound
scoring). Splitting further — e.g. a separate inference service — is a clean later step if scoring load ever
needs its own scaling, because the API already isolates the model behind `AlertModel` and the data behind
`PatientRepository`.

**Why a monorepo:** the feature logic must be identical in training and serving; keeping the pipeline and the
API in one package makes that a code-review fact rather than a coordination problem. One CI pipeline tests
everything together, and a new engineer clones one repository.

## Decision 2 — FastAPI for the backend

- Python, the same language and package as the ML pipeline: no model-format translation, shared code.
- Pydantic request/response models give validation, clear 422 errors and an **OpenAPI contract with
  interactive docs at `/docs`** for free — the API is self-documenting for the front-end team and EMR
  integrators.
- Fast enough: scoring is milliseconds; FastAPI/Uvicorn handles hundreds of requests per second per container.
- `create_app()` injects the model, repository and action store, so tests run without files and production
  wires real dependencies.

Alternatives: Flask (no built-in validation/OpenAPI), Django (heavier than needed), a dedicated model server
such as BentoML/Seldon (more infrastructure; worth it with many models, not one).

## Decision 3 — React + TypeScript (Vite) for the UI

- **TypeScript** types mirror the API schemas, so contract mismatches surface at build time.
- React is the most widely known front-end library — easiest to hire for and onboard into.
- Vite gives instant dev reloads and a small static build (~75 KB gzipped JS) servable from nginx or a CDN.
- No UI component library: the screens are few and the clinical design (lab-style likelihood reading,
  restrained colour, accessible type) is easier to control in plain CSS than to override in a kit.

Alternative considered: Streamlit — fastest for a data-science demo, but it looks and behaves like an internal
notebook app, couples UI to the Python process, and is harder to integrate into an EMR or brand product.

## Decision 4 — Patient data and actions behind interfaces

- `PatientRepository` stands in for the EMR: loads cleaned case-study data, builds features with the shared
  function and scores everyone at startup. Production replaces it with per-patient EMR / feature-store reads.
- `ActionStore` records clinician actions in SQLite (self-contained demo). Production: Postgres. Only these
  classes change; routes and UI do not.

## Decision 5 — Eligibility is a server-side rule

The API computes `IS_ELIGIBLE` from age and conditions using `params.yaml`; callers cannot send it. This
prevents a client bug from alerting on ineligible patients and keeps the rule auditable in one place.

## Consequences

- (+) One command runs everything locally; two containers in production; clear upgrade paths.
- (+) Self-documenting API (`/docs`), typed UI client, tests on both sides (pytest, Vitest).
- (−) Front-end and back-end toolchains (npm + pip) in one repo; mitigated by a README section per service and
  CI jobs per service.
- (−) The in-memory repository and SQLite are demo-grade by design; swapping them is planned, not hidden.

## How the stack supports maintainability and onboarding (4f)

| Concern | How |
|---|---|
| Onboarding | One repo, one README, `pipeline all` + two run commands; interactive API docs at `/docs` |
| Consistency | Python package shared by pipeline and API; TypeScript types mirror API schemas |
| Change safety | 53 backend + 6 frontend tests; typed code; ADRs explain *why* |
| Ownership | Clear module boundaries: `data/`, `features/`, `models/`, `api/`, `frontend/` |
| Hiring | Python + FastAPI and React + TypeScript are the most common skills in ML product teams |
