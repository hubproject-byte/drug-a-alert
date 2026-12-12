# ADR 0001 — Data pipeline design for production and scale

- **Status:** Accepted
- **Date:** 2026-12-12
- **Scope:** Steps 1–2 (cleaning, feature engineering / model_table)

## Context

The case study ships ~115k transactions for 4k patients in one Excel file. Production is different:

- Data arrives continuously from the EMR warehouse — millions of transactions, growing daily.
- The model is **retrained in batch** (e.g. weekly) on all history.
- The alert must **score one newly diagnosed patient in real time**, inside the doctor's workflow.
- Business rules (which conditions count, look-back windows, age limits) will be revised by the
  Drug A and clinical teams and must be traceable.

A single script that reads Excel, cleans, and builds features in one go cannot meet these needs.

## Decisions

### 1. Separate stages that hand off through files
`clean` → `data/interim/*.parquet` → `features` → `data/processed/model_table.parquet`.
Each stage can be re-run alone (`python -m drug_a_alert.pipeline features`). Re-running features after a
rule change takes 0.2s instead of re-cleaning (4.2s here; hours at production scale).

### 2. Parquet, not CSV, between stages
Types survive (dates stay dates, nullable IDs stay integers), files are compressed and columnar, and the
format is native to S3/GCS, Spark, DuckDB, Snowflake and BigQuery. CSV is produced only for the
human-facing `deliverables/model_table.csv`.

### 3. Pure logic separated from I/O
`clean.py` and `build_model_table.py` contain only DataFrame-in → DataFrame-out functions. All reading and
writing is in `pipeline.py` / `io.py`. The same logic is therefore usable from the batch pipeline, the API,
a notebook, or a test, without modification.

### 4. One feature function for training AND real-time scoring
`build_features()` produces features without TARGET and works for 1 patient or millions.
The API (Step 4) will call it on one patient's events. A test (`test_single_patient_features_match_batch`)
proves single-patient output equals the batch output, preventing **training/serving skew** — the most
common silent failure of ML systems in production.

### 5. Business rules in `params.yaml`, not code
Condition lists, windows and age thresholds are configuration. A rule change is a reviewed, versioned PR;
DVC re-runs only the stages that depend on the changed parameters.

### 6. Pluggable data source
The pipeline depends on a `DataSource` interface. `ExcelSource` serves the case study; a `WarehouseSource`
(SQL with a date filter) is the production replacement — no downstream change.

### 7. Versioned data with DVC
`dvc.yaml` declares stages, dependencies, parameters and outputs. Git versions code and small pointer
files; DVC stores data and (from Step 3) model artifacts in remote storage. Any model can be traced to the
exact code, parameters and data that produced it.

### 8. Fail loudly, log everything
Validation stops the pipeline on bad data (unknown categories, orphan IDs, future dates, duplicate
patients). Each stage logs row counts and duration — the starting point for pipeline monitoring.

## Scaling path

| Data size | Approach | What changes |
|---|---|---|
| Up to ~10–50M rows (today → early production) | **pandas** on one machine (current) | Nothing |
| ~50M–1B rows | **DuckDB or Polars** on the same Parquet files | Swap the DataFrame engine inside the pure functions; logic (filters, group-bys, joins) maps 1:1 |
| Warehouse-scale / many teams | **SQL in the warehouse (dbt)** or **Spark** | Cleaning + features become dbt models; Python keeps training/serving |
| Continuous data | **Incremental runs** by date partition | `WarehouseSource` loads only new days; features recomputed only for affected patients |
| Real-time features at high volume | **Feature store** (e.g. Feast) | Batch job writes features; API reads them by PATIENT_ID in milliseconds |

Every feature is a filter + group-by over a patient's events, so all of these translate directly; nothing
in the design depends on pandas-specific behaviour.

**Orchestration:** the stages are plain commands, so a scheduler (Airflow, Prefect, Dagster) can run them
nightly/weekly, with retries and alerting, without code changes.

## Consequences

- (+) Stages are independently runnable, testable and versioned; reproducibility from raw data is one command.
- (+) Training and real-time scoring share one feature implementation.
- (+) Clear upgrade path to warehouse scale without a rewrite.
- (−) More files and concepts than a single script; mitigated by docs and the one-command `all` stage.
- (−) DVC adds a tool for the team to learn; worthwhile once data and models need sharing and audit.

## Alternatives considered

- **Single script, CSV hand-off** — simplest, but types break, no partial re-runs, stale-file risk.
- **Re-run cleaning inside features (earlier version)** — always fresh, but wastes compute at scale and couples stages.
- **Spark from day one** — unnecessary for current volume; adds cluster cost and complexity for the team.
