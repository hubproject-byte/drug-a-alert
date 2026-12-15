# Team structure and engineering standards

**In short.** A small cross-functional team owns the alert end to end — data, model, API, UI and operations —
with clinicians and the Drug A business team as partners, not just stakeholders. Quality is enforced by
automation wherever possible (formatting, tests, model quality, container checks) so that human review can
focus on what machines can't judge: correctness, clinical sense and design.

## 1. Team structure

### Phase 1 — build and pilot (first ~6 months)

| Role | People | Owns | Repo areas |
|---|---|---|---|
| **Tech lead / ML lead** | 1 | Architecture, technical decisions (ADRs), code review standards, model sign-off, hiring and mentoring | everything; final say on `docs/adr/` |
| **ML engineer / data scientist** | 1–2 | Features, training, evaluation, monitoring of model quality, retraining | `features/`, `models/`, `params.yaml`, `experiments/` |
| **Backend engineer** | 1 | API, EMR integration, action store, security | `api/`, `data/sources.py` |
| **Frontend engineer** | 1 | Clinician worklist UI, accessibility, usability testing | `frontend/` |
| **MLOps / platform engineer** | 0.5 (shared) | CI/CD, containers, environments, observability, cost | `.github/`, `Dockerfile`s, `docker-compose.yml`, deployment |

**Partners (part-time, essential):**

| Partner | Why they're in the loop |
|---|---|
| **Product owner** (Drug A brand team) | Prioritises the backlog; owns business rules such as the alert threshold |
| **Clinical advisor** (physician/pharmacist) | Validates eligibility rules, reviews alert wording, judges whether reasons make clinical sense; signs off on rule changes |
| **EMR / data engineering** | Data access, extract schedules, CDS-hook integration |
| **Privacy & compliance** | PHI handling, audit requirements, regulatory review of decision support |
| **QA** | Embedded in the team (test strategy, exploratory testing of clinical flows), not a gate at the end |

Five to six people is deliberate: small enough that everyone understands the whole system, big enough to
cover data, model, product and operations.

### Phase 2 — scale (more hospitals, more drugs)

Split into two teams along the architecture's seams (ADR 0003), each with its own backlog:

- **Model & data team** — features, models, feature store, retraining pipelines, model registry.
- **Product & integration team** — API, UI, EMR integrations per hospital, alert workflow.

A shared **platform** function owns CI/CD, environments and observability for both. The API contract
(`/api/v1`) and the model artifact interface (`AlertModel`) are the agreed boundaries between them.

### Ways of working

| Ritual | Cadence | Purpose |
|---|---|---|
| Sprint planning | every 2 weeks | Product owner + team agree the sprint goal |
| Stand-up | daily, 15 min | Blockers first |
| **Demo with clinicians** | every sprint | Real users react to working software (as with the "why is this patient flagged?" feedback) |
| **Model review** | per model change | ML engineer presents the model report; tech lead + clinical advisor sign off |
| Retrospective | every sprint | One improvement to process, owned by a named person |
| Architecture review | as needed | New ADR for any decision that's hard to reverse |

## 2. Engineering standards

| Area | Standard | How it's enforced |
|---|---|---|
| **Code style** | ruff (Python), TypeScript strict mode | CI fails on lint/format errors; optional pre-commit hook |
| **Types** | Type hints on public Python functions; no `any` in TypeScript | Review; `tsc` in CI |
| **Structure** | Pure logic separated from I/O; small functions; one module per concern | Review; ADR 0001 |
| **Tests** | Every bug fix gets a test that would have caught it; new features ship with tests | Review checklist; coverage gate ≥ 75% |
| **Test pyramid** | Many unit tests → API tests → one end-to-end smoke test | 57 backend + 11 UI tests; container smoke test in CI |
| **ML-specific tests** | No leakage (features only use data up to diagnosis); training/serving parity; rule tests from `params.yaml` | `test_build_model_table.py` (parity, future-data tests) |
| **Configuration** | Business rules in `params.yaml`; runtime settings in environment variables; no magic numbers in code | Review |
| **Decisions** | Hard-to-reverse decisions recorded as ADRs; data/model assumptions in `docs/assumptions.md` | PR template checkbox |
| **Documentation** | README gets you running in minutes; docs updated in the same PR as the code | PR template checkbox |
| **Logging** | Structured JSON with request IDs; **no PHI in logs** (patient ID only) | Review; log scanning in production |
| **Security** | No secrets in code (env vars / secret manager); dependencies updated weekly; least-privilege containers (non-root) | Dependabot; pre-commit secret detection; Dockerfile review |
| **Error handling** | Clear, actionable messages; degrade instead of crash; never leak stack traces to clients | API tests for 404/422/503 paths |
| **Accessibility** | Keyboard navigable, visible focus, colour never the only signal | Review; manual checks per release |

### Definition of done

A change is done when it is **merged, tested, documented and observable**: code reviewed, CI green, tests
added, docs/ADR updated, the model report reviewed (if the model changed), and someone has checked it works
in the running system (UI flow or smoke test) — not just that it compiles.

## 3. Code review

**Goals, in order:** catch defects, share knowledge, keep the codebase consistent. Speed matters too: a PR
waiting days is a cost.

### Rules

- Every change goes through a PR — including the tech lead's.
- **Author first:** keep PRs small (aim < 400 changed lines), fill in the PR template, review your own diff
  before requesting review, explain *why* in the description.
- **Reviewers respond within one working day.** Request changes only for real problems; mark minor points as
  "nit:" (optional).
- **Approvals:** 1 for normal changes; **2 for model, feature or `params.yaml` changes** (ML owner + one
  more), and **clinical/product sign-off for rule changes** (eligibility, threshold, condition list).
  `CODEOWNERS` requests the right reviewers automatically.
- Disagreements: discuss in the PR, then a short call; if still unresolved, the tech lead decides and the
  reasoning is recorded (comment or ADR).

### What reviewers look for

| General | ML-specific |
|---|---|
| Does it do what the PR says, including edge cases? | **Leakage:** could a feature use information not available at diagnosis time? |
| Are there tests, and would they fail if the code broke? | Is evaluation done on data the model never saw (time-based holdout)? |
| Is it readable without the author explaining it? | Do metric changes in the model report make sense? Is a "better" model really better (CI, repeated splits)? |
| Errors handled; no PHI in logs; no secrets | Training/serving parity: is the same feature code used in both? |
| Docs, API contract and types updated | Are explanations still truthful for clinicians? |

Review comments are about the code, not the person; ask questions ("what happens if…?") rather than give
orders; praise good solutions — review is the main way the team learns from each other.

## 4. Quality gates

Each gate is automated where possible; a change cannot move right until it passes.

| # | Gate | When | Checks | Built? |
|---|---|---|---|---|
| 1 | Pre-commit (optional) | On the developer's machine | Lint, format, secrets, large files | ✅ `.pre-commit-config.yaml` |
| 2 | **Backend CI** | Every PR | Lint, format, 57 tests, coverage ≥ 75%, `FutureWarning` | ✅ |
| 3 | **Frontend CI** | Every PR | Typecheck, 11 tests, production build | ✅ |
| 4 | **Model quality gate** | Every PR | Full retrain; holdout ROC-AUC ≥ 0.65, alert precision ≥ 85% | ✅ |
| 5 | **Container gate** | Every PR | Real images build, stack becomes healthy, 11-check smoke test, UI + proxy | ✅ |
| 6 | Human review | Every PR | 1–2 approvals per the rules above | ✅ via branch protection + `CODEOWNERS` |
| 7 | Staging verification | Before production | Smoke test on staging; clinical walkthrough for UI/rule changes | Planned |
| 8 | Production approval | Release | Product owner approval; canary for new models | Planned |
| 9 | Post-deploy monitoring | Continuous | Error rate, latency, alert-rate drift, acceptance rate | Partly (`/metrics`); dashboards planned |

## 5. CI/CD

Built: GitHub Actions runs gates 2–5 on every PR and pushes SHA-tagged images from `main` to ghcr.io
(details: `docs/ci-cd.md`). Dependabot opens weekly update PRs that go through the same gates.

Next steps for delivery:

1. **Staging deploy** of every merge to `main`, smoke test against staging.
2. **Production deploy** behind a manual approval (GitHub Environments), rolling/blue-green, automatic
   rollback if health checks fail.
3. **Scheduled training workflow** (weekly at first): retrain on fresh data → quality gate → compare with
   production model → register as candidate → PR with the model report for review → promote.

## 6. Monitoring and operations

| Layer | Signal | Target / alert |
|---|---|---|
| **Service** | Availability (`/health`), error rate, p95 latency (`/metrics`, logs) | 99.5% availability; p95 < 300 ms; page on-call if error rate > 2% for 10 min |
| **Data** | Input distributions vs training (e.g. population stability index on age, location type), missing-value rates, new categories | Weekly report; alert if PSI > 0.2 or a feature's missing rate doubles |
| **Model** | Alert rate, average likelihood vs training reference; calibration once outcomes arrive | Alert if alert rate moves > 10 points from baseline |
| **Outcome / business** | Alert acceptance (prescribed ÷ alerted), "not appropriate" reasons, prescriptions per eligible patient | Monthly review with product owner and clinical advisor |

- **On-call:** one engineer per week (rotating), with a runbook per alert: what it means, first checks,
  how to roll back the API or the model.
- **Incidents:** blameless post-mortem within a week for anything user-visible; action items tracked like
  any other work.
- **Retraining:** monthly at first (prescribing habits change fast for a new drug), or immediately on a drift
  alert; same gates as any code change.
- **Feedback loop:** recorded actions (with model version) are labelled data — "not appropriate" reasons in
  particular reveal what the model can't see and guide the next features.

## 7. Onboarding

Goal: a new engineer ships a small change to production in their **first week**.

| When | What | Supported by |
|---|---|---|
| **Day 1** | Access (GitHub, cloud, data with PHI training done); clone; `docker compose up --build`; run tests; click through the UI | README, `docs/deployment.md`; an assigned **onboarding buddy** |
| **Days 2–3** | Read the ADRs (0001–0003) and `docs/assumptions.md`; walk through the architecture with the tech lead; shadow two code reviews | `docs/architecture.md`, the three ADRs |
| **Week 1** | Pick a "good first issue", open a PR, go through review, merge, see it deployed | Issues labelled `good first issue`; buddy reviews first |
| **Weeks 2–4** | Own a small feature end to end; present it at the sprint demo | Pairing sessions; clinical advisor intro |
| **Month 2–3** | Join on-call (shadow first), lead a model review or design discussion | Runbooks; tech lead 1:1s |

Everything a newcomer needs is in the repo — if they had to ask, the answer becomes documentation (a standing
rule for buddies).

## 8. Mentoring and growth

- **Weekly 1:1s** with the tech lead: progress, blockers, goals — the engineer's agenda first.
- **Code review as teaching:** explain the *why*, link to examples, ask questions; juniors also review
  seniors' PRs (they learn fastest that way and catch real issues).
- **Pairing** on hard or unfamiliar areas, especially across the ML/software boundary (ML engineers pair on
  API work; backend engineers pair on feature engineering).
- **Rotating ownership** of areas (CI, monitoring, a model review) so knowledge isn't concentrated in one person.
- **Growth plans** tied to a skills matrix (technical depth, delivery, communication, clinical/domain
  understanding); stretch assignments such as leading an ADR or a stakeholder demo.
- **Learning time:** a fortnightly tech talk (rotating speakers) and time for experiments
  (`experiments/` exists for exactly this — e.g. the model benchmark).
- **Psychological safety:** blameless post-mortems, "no stupid questions", and leaders who say "I don't know"
  and "I was wrong" out loud.

## 9. How I'd lead the first 90 days

| Days | Focus |
|---|---|
| 1–30 | Meet the clinicians and brand team; agree success metrics (alert acceptance, prescriptions per eligible patient); harden this prototype (auth, Postgres, staging); set up branch protection and the review rules |
| 31–60 | EMR integration in one pilot site; dashboards for service + model + outcome metrics; first retraining on fresh data through the full gate |
| 61–90 | Pilot live with a conservative threshold; weekly review of alert outcomes with the clinical advisor; tune threshold and features from real feedback; plan phase 2 |
