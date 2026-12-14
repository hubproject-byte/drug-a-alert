## What and why

<!-- One or two sentences: what this changes and the reason. Link the issue/ticket. -->

## How it was tested

<!-- e.g. new/updated tests, ran the pipeline, checked the UI flow, smoke test -->

## Checklist

- [ ] Tests added or updated for the change
- [ ] `pytest` and `cd frontend && npm test` pass locally
- [ ] If features, rules or `params.yaml` changed: pipeline re-run and `reports/model_report.md` reviewed
- [ ] If the model changed: holdout metrics compared with the current model (no regression)
- [ ] If the API contract changed: `docs/api.md` and `frontend/src/lib/types.ts` updated
- [ ] Decisions with lasting impact recorded (ADR in `docs/adr/` or `docs/assumptions.md`)
- [ ] No patient data, secrets or credentials in code, logs or screenshots
