# Versioning: code, data and models

**In short.** Every prediction can be traced back to the exact code, rules, data and model that produced it.
Git versions the code and rules, DVC versions the data and model files, and each model carries a version
stamp that is returned with every prediction and stored with every clinician action.

| What | Tool | Version identifier | Where it shows up |
|---|---|---|---|
| Code, business rules (`params.yaml`), docs | Git | commit SHA; release tags `vMAJOR.MINOR.PATCH` | GitHub history, PRs |
| Raw and processed data | DVC (+ remote storage) | content hash (MD5) recorded in `dvc.lock` | `dvc.lock`, model metadata (`training_data_sha256`) |
| Trained model | DVC now → model registry at scale | `<trained-at>-<model-type>-<data-hash>` | `models/metadata.json`, every API response, every recorded action |
| Container images | GitHub Container Registry | commit SHA tag | `ghcr.io/hubproject-byte/drug-a-alert-api:<sha>` |
| API contract | URL prefix | `/api/v1` | every endpoint |

## 1. Code versioning — Git

### Branching model: short-lived branches off `main`

`main` is always releasable. All work happens on short-lived branches merged through pull requests (PRs):

```
main ──●──────────●──────────●──────────●───────●──   (protected: PR + review + green CI)
        \        /  \       /  \       /  \     /
         feature/model-table  feature/api-ui    fix/reviewer-identity
```

| Prefix | Use | Example from this project |
|---|---|---|
| `feature/` | New capability | `feature/model-training`, `feature/api-ui`, `feature/docker`, `feature/ci` |
| `fix/` | Bug or UX fix | `fix/alert-eligibility-reasons`, `fix/reviewer-identity`, `fix/ghcr-publish` |
| `docs/` | Documentation only | `docs/versioning-and-team` |
| `chore/` | Tooling, dependencies | Dependabot branches |
| `experiment/` | Exploratory work that may never merge | model benchmark ideas |

Why this model (trunk-based with short branches) rather than GitFlow: one deployable product, continuous
integration, small team — long-lived `develop`/`release` branches add merge pain without benefit. Branches
should live **days, not weeks**; the longer a branch lives, the bigger its conflicts.

### Rules for `main` (branch protection)

- No direct pushes; every change is a PR.
- At least **1 approving review** — **2** for changes to `params.yaml`, features or the model (one from the
  ML owner; rule changes also need product/clinical sign-off — see `CODEOWNERS`).
- All 4 CI checks green (backend, pipeline incl. model quality gate, frontend, containers).
- Branch up to date with `main` before merging.

### Commits and merges

- **Commit messages** follow a light Conventional Commits style: `feat:`, `fix:`, `docs:`, `style:`,
  `chore:`, `test:` + a one-line summary, then *why* in the body. Example: `fix(ci): link published images to
  the repository for ghcr.io`.
- **One concern per commit.** Formatting-only changes go in their own commit (as in `style: add ruff lint/format
  config and apply formatting`) so behaviour changes stay readable in review.
- **Merge commits** for feature branches (keeps the history of what shipped together, as in `git log --merges`);
  **squash** for small, noisy branches. Choose per PR; never rewrite `main`'s history.

### Releases

When a set of changes is deployed: tag `main` with a semantic version and write release notes.

- **MAJOR** — breaking API change (also bumps `/api/v2`) or a change in what the alert means (e.g. new
  eligibility definition).
- **MINOR** — new feature, new model version with the same contract.
- **PATCH** — bug fix.

```bash
git tag -a v1.1.0 -m "v1.1.0: alert explains eligibility; reviewer sign-in"
git push origin v1.1.0
```

## 2. Resolving merge conflicts

### Prevent most of them

| Practice | Effect |
|---|---|
| Small PRs, short-lived branches | Less overlap with other people's work |
| Update your branch from `main` daily | Conflicts arrive small and early |
| Automatic formatter (ruff) enforced in CI | No conflicts or debates over whitespace and style |
| Clear module ownership (`CODEOWNERS`) | People rarely edit the same file for different reasons |
| Generated files are never hand-edited | See below |

### When a conflict happens

```bash
git checkout feature/my-change
git fetch origin
git merge origin/main            # or: git rebase origin/main (only if the branch is yours alone)
# Git lists conflicted files. Open each one:
#   <<<<<<< HEAD          (your change)
#   =======
#   >>>>>>> origin/main   (what was merged meanwhile)
# Keep the correct combination — usually BOTH changes, adjusted to work together.
git add <file>
pytest && (cd frontend && npm test)   # never commit a resolution you haven't tested
git commit                        # completes the merge
git push
```

**Rules of thumb**

1. **Understand both sides before choosing.** Read the other PR that touched the file. Most conflicts need
   both changes, not one.
2. **Talk to the other author** if the intent isn't obvious — a 5-minute call beats a wrong guess.
3. **Run the tests after resolving.** A resolution that compiles can still be wrong.
4. **Generated files — regenerate, never hand-merge:**

| File | Resolve by |
|---|---|
| `frontend/package-lock.json` | take `main`'s version, then `npm install` |
| `reports/*`, `models/metadata.json`, `deliverables/model_table.csv` | `python -m drug_a_alert.pipeline all` (or `dvc repro`) |
| `dvc.lock` | `dvc repro` — DVC rewrites it from the actual outputs |

5. **Business-rule conflicts (`params.yaml`)** are a product decision, not a Git decision: two PRs changing
   the threshold or the condition list are resolved by the owners agreeing, then re-running the pipeline and
   comparing the model report.

**Example from this project:** the eligibility-explanation fix and the reviewer-identity fix touched six of the
same files (`PatientPanel.tsx`, `styles.css`, `schemas.py`, `test_api.py`, `docs/api.md`,
`docs/assumptions.md`). The second branch was created from the first and merged after it, so each change built
on the last instead of colliding. When parallel work is unavoidable, merging the smaller
PR first and updating the other is usually simplest.

## 3. Data versioning — DVC

Git is built for small text files; data and models are large binaries. **DVC** stores them in remote storage
(S3 / Azure Blob / GCS) and keeps a small pointer — a content hash — in Git.

**Already in the repo:** `dvc.yaml` declares the pipeline (`clean → features → train`) with each stage's
dependencies, parameters and outputs.

```bash
dvc init                                  # one-time
dvc remote add -d storage s3://drug-a-alert-dvc   # encrypted, access-controlled bucket
dvc repro                                 # runs only stages whose inputs changed; writes dvc.lock
git add dvc.lock && git commit -m "data: retrain on May extract"
dvc push                                  # uploads data + model to remote storage
```

`dvc.lock` records the hash of every input and output of every stage. Committing it to Git ties a commit to
the exact data that went with it.

**Rules**

- **Raw data is immutable.** A new EMR extract is a new file/version, never an edit of the old one.
- **Every derived dataset is reproducible** from raw data + code + `params.yaml` (`dvc repro`).
- **Validation runs before use** (`clean.validate`): unknown categories, orphan IDs, future dates fail the run.
- **The model records its data.** `models/metadata.json` stores `training_data_sha256` — the hash of the
  exact `model_table` used.
- **No patient data in Git**, ever. In production the DVC remote is an encrypted bucket with role-based
  access and audit logging, in the same region as the EMR. (The case-study workbook is in Git only because it is
  synthetic exercise data.)

## 4. Model versioning

### Every model is identifiable

`models/metadata.json` (written by the training stage):

```json
{
  "model_version": "202612130736-logistic_regression-63f94630",
  "model_type": "Logistic Regression",
  "trained_at": "2026-12-13T07:36:41+00:00",
  "git_commit": "2a8fa95",
  "training_data_sha256": "63f94630…",
  "sklearn_version": "1.10.0",
  "alert_threshold": 0.15,
  "cv": { "...": "..." },
  "holdout_metrics": { "...": "..." },
  "features": { "...": "..." }
}
```

- `model_version` = when it was trained + what kind + which data → readable and unique.
- **Every API response** includes `model_version`; **every recorded clinician action** stores the model version
  and the likelihood shown at that moment — so an audit can say *which* model raised *which* alert.

### Model history: comparing versions

Every training run appends one record to `models/history.jsonl` (append-only, never rewritten): version,
trained-at, git commit, data hash, alert threshold, all holdout metrics (ROC-AUC, PR-AUC, Brier, alert
precision/recall/F1, share alerted, accuracy and its baseline) and whether it **passes the quality gate**
(`params.yaml` → `quality_gate`, the same values CI enforces). The API serves it at
`GET /api/v1/model/history` and the UI's *About the model* tab shows the serving model's metrics with the change
since the previous version ("+9.5 pts, better") and a table of every version, including newer models trained
but not yet deployed. It is a lightweight stand-in for a registry's run tracking: each record maps onto MLflow
run metadata and metrics.

![Model performance in the UI](images/ui-model-performance.png)

### Lifecycle (at scale: a model registry such as MLflow)

```
 candidate ──(quality gate + no regression vs production + review)──► staging ──(approval, canary)──► production
     ▲                                                                                                    │
     └──────────────────────────────── rollback = re-promote previous version ◄───────────────────────────┘
```

| Stage | Entry criteria |
|---|---|
| **Candidate** | Pipeline run completed; metadata + report generated |
| **Staging** | Passes the CI quality gate (holdout ROC-AUC ≥ 0.65, alert precision ≥ 85%) **and** is not worse than the production model on the same holdout; model report reviewed in the PR |
| **Production** | Product/clinical approval for any change in alert behaviour (threshold, alert volume); canary on a share of traffic; monitoring normal |
| **Archived** | Kept (never deleted) for audit and rollback |

Today the repo implements the first two steps (versioned artifact + CI gate); the registry is the next step
(see `docs/deployment.md`).

## 5. Reproducing any past result

Because code, rules, data hashes and model metadata are committed together:

```bash
git checkout <commit-or-tag>      # code + params.yaml + dvc.lock of that time
dvc pull                          # the exact data and model files of that time
dvc repro                         # rebuild; outputs match the recorded hashes
```

Or, for a deployed system: read `model_version` from the prediction → look up its `git_commit` and
`training_data_sha256` in the registry → check out and pull as above.
