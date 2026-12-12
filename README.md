# Drug A Alert

EMR alert that flags patients diagnosed with Disease X who are **eligible for Drug A but unlikely to be
treated**, so the doctor can act at the point of diagnosis.

> Work in progress — built step by step. Sections marked *(coming)* are added in later steps.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

python -m drug_a_alert.pipeline all  # raw Excel -> cleaned data -> model_table
pytest                               # run the tests
```

Outputs:
- `data/interim/*.parquet` — cleaned tables (stage `clean`)
- `data/processed/model_table.parquet` — model_table for training (stage `features`)
- `deliverables/model_table.csv` — model_table deliverable

Run one stage on its own: `python -m drug_a_alert.pipeline clean` or `... features`.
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
tests/                      unit tests
docs/assumptions.md         every data/modelling decision, technical + plain language
docs/adr/                   architecture decision records
deliverables/               files submitted with the exercise
```

## Design

See [`docs/adr/0001-data-pipeline-design.md`](docs/adr/0001-data-pipeline-design.md) for how the pipeline is
built for production and scale (stages, Parquet, shared feature code for training and real-time scoring,
config-driven rules, DVC, scaling path).

## Model *(coming — Step 3)*
## API & UI *(coming — Step 4)*
## Docker *(coming — Step 5)*
## Versioning & team practices *(coming — Steps 6–7)*
