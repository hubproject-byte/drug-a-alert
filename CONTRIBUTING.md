# Contributing

Welcome! This page is the day-to-day workflow. The *why* behind it is in
[`docs/team-and-engineering.md`](docs/team-and-engineering.md) and [`docs/versioning.md`](docs/versioning.md).

## Set up (once)

```bash
git clone https://github.com/hubproject-byte/drug-a-alert.git
cd drug-a-alert
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cd frontend && npm install && cd ..
python -m drug_a_alert.pipeline all                    # data + model
pre-commit install                                     # optional: same checks as CI on every commit
```

Or just `docker compose up --build`.

## Make a change

```bash
git checkout main && git pull
git checkout -b feature/short-description       # or fix/, docs/, chore/
# ...edit, with tests...
ruff check . && ruff format .                   # lint + format
pytest                                          # backend tests
(cd frontend && npm test && npm run typecheck)  # UI tests
git add . && git commit -m "feat: what changed"  # body: why
git push -u origin feature/short-description
```

Open a pull request, fill in the template, and request review. Keep it small (aim < 400 lines). Update your
branch from `main` if it falls behind (`git merge origin/main`), and run the tests after resolving any
conflict.

## Merging

Needs green CI (backend, pipeline + model gate, frontend, containers) and approval:
1 reviewer normally; 2 for changes to features, the model or `params.yaml`; product/clinical sign-off for
changes to eligibility rules or the alert threshold.

## If you change…

| You changed | Also do |
|---|---|
| Features, `params.yaml`, model code | Re-run `python -m drug_a_alert.pipeline all`; review `reports/model_report.md`; note metric changes in the PR |
| API request/response | Update `docs/api.md` and `frontend/src/lib/types.ts` |
| A decision that's hard to reverse | Add an ADR in `docs/adr/` |
| A data or modelling assumption | Add a row to `docs/assumptions.md` |

Never commit patient data, secrets, `.env` files or generated folders (`data/interim`, `data/processed`,
`models/*.joblib`, `node_modules`).

## Questions

Ask in the team channel or your onboarding buddy — and if the answer wasn't in the docs, add it.
