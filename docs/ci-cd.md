# CI/CD

Workflow: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml). Runs on every pull request to `main`,
every push to `main`, and on demand.

## What runs

```mermaid
flowchart LR
    PR["Pull request / push to main"] --> B["backend<br/>ruff lint + format<br/>57 tests, coverage ≥ 75%"]
    PR --> P["pipeline<br/>clean → features → train<br/>model quality gate"]
    PR --> F["frontend<br/>typecheck, 11 tests,<br/>production build"]
    B --> C["containers<br/>build real images<br/>compose up → smoke test (11 checks)<br/>UI + proxy check"]
    P --> C
    F --> C
    C -- "main only" --> R[("ghcr.io images<br/>tagged with commit SHA")]
```

| Job | Gate — the build fails if… |
|---|---|
| **backend** | lint error; code not formatted; any test fails; coverage < 75%; a `FutureWarning` (a library change that will break us) |
| **pipeline** | the pipeline fails on the real data; **holdout ROC-AUC < 0.65** or **alert precision < 85%** (model quality gate, thresholds read from `params.yaml` → `quality_gate`) |
| **frontend** | TypeScript error; any UI test fails; production build fails |
| **containers** | an image fails to build; services don't become healthy within 3 min; any of the 11 smoke-test checks fails; UI or its `/api` proxy doesn't respond |

On `main`, the verified images are pushed to GitHub Container Registry as
`ghcr.io/<owner>/drug-a-alert-api:<commit-sha>` and `drug-a-alert-ui:<commit-sha>` — the immutable artifacts a
deployment promotes from staging to production.

The model report, metrics, model metadata and `model_table.csv` from each run are attached to the run as a
downloadable artifact (`model-report`), so reviewers can see the effect of a change on the model without
running anything.

## Supporting automation

| File | Purpose |
|---|---|
| `.github/dependabot.yml` | Weekly PRs for pip, npm, Docker base image and Actions updates — each one runs full CI |
| `.github/pull_request_template.md` | Checklist every PR fills in: tests, model regression, API contract, ADRs, no PHI/secrets |
| `.pre-commit-config.yaml` | Optional local hooks with the same lint/format rules as CI, plus secret and large-file checks |
| `pyproject.toml` → `[tool.ruff]` | Single source of lint and format rules |

## One-time GitHub setup (repository admin)

1. **Settings → Branches → Add branch protection rule** for `main`:
   - Require a pull request before merging, with **1 approval**
   - Require status checks to pass: `Backend — lint, format, tests`, `Pipeline — clean, features, train, evaluation gate`,
     `Frontend — typecheck, tests, build`, `Containers — build, run, smoke test`
   - Require branches to be up to date before merging
   - Do not allow bypassing the above settings
2. **Settings → Actions → General → Workflow permissions:** select **"Read and write permissions"** so the
   image-publish step on `main` can create packages in ghcr.io (the job itself only requests
   `packages: write`).
3. If `drug-a-alert-api` / `drug-a-alert-ui` already exist under **Packages** (e.g. from a failed first push):
   **Package settings → Manage Actions access → Add repository → drug-a-alert (Write)**.

Both Dockerfiles carry the label `org.opencontainers.image.source` pointing at this repository; ghcr.io uses
it to link new packages to the repo automatically.

## Continuous delivery (next step)

The pipeline stops at "verified images in a registry". Deployment would add:

1. **Staging:** on merge to `main`, deploy the SHA-tagged images, run the same smoke test against staging.
2. **Production:** manual approval (GitHub Environments), rolling or blue/green deploy, smoke test, automatic
   rollback to the previous SHA if health checks fail.
3. **Models:** a scheduled training workflow runs the pipeline on fresh data; the model is registered only if
   it passes the quality gate *and* is not worse than the current production model; promotion follows the
   same staging → approval → production path, with canary traffic first.
