"""Batch pipeline: runs stages and moves artifacts between them.

Each stage reads its inputs from disk and writes its outputs to disk, so:
- a stage can be re-run on its own (e.g. change a feature, skip cleaning);
- outputs can be versioned (DVC tracks them — see dvc.yaml);
- the same stages can be scheduled by an orchestrator (Airflow, Prefect,
  Dagster) in production without code changes.

Usage:
    python -m drug_a_alert.pipeline clean      # stage 1: raw -> data/interim/*.parquet
    python -m drug_a_alert.pipeline features   # stage 2: interim -> model_table
    python -m drug_a_alert.pipeline train      # stage 3: model_table -> model + report
    python -m drug_a_alert.pipeline all        # all stages, in order
"""

import argparse
import logging
import sys
import time
from contextlib import contextmanager

from drug_a_alert import config
from drug_a_alert.data.clean import clean_all
from drug_a_alert.data.sources import ExcelSource, RawTables
from drug_a_alert.features.build_model_table import build_model_table
from drug_a_alert.io import read_table, write_table
from drug_a_alert.models.evaluate import feature_importance, save_figures
from drug_a_alert.models.registry import append_history, record_from_metadata
from drug_a_alert.models.report import write_metrics, write_report
from drug_a_alert.models.train import MODEL_NAMES, to_xy, train

logger = logging.getLogger("drug_a_alert.pipeline")

INTERIM = {
    "fact_txn": config.INTERIM_DIR / "fact_txn.parquet",
    "dim_patient": config.INTERIM_DIR / "dim_patient.parquet",
    "dim_physician": config.INTERIM_DIR / "dim_physician.parquet",
}
MODEL_TABLE = config.PROCESSED_DIR / "model_table.parquet"
MODEL_TABLE_CSV = config.DELIVERABLES_DIR / "model_table.csv"
MODEL_PATH = config.MODELS_DIR / "alert_model.joblib"
MODEL_METADATA = config.MODELS_DIR / "metadata.json"


@contextmanager
def _timed(stage: str):
    start = time.perf_counter()
    logger.info("stage '%s' started", stage)
    yield
    logger.info("stage '%s' finished in %.1fs", stage, time.perf_counter() - start)


def stage_clean(source=None) -> None:
    """Stage 1: load raw data from a source, clean + validate, save to data/interim/."""
    with _timed("clean"):
        cleaned = clean_all((source or ExcelSource()).load())
        write_table(cleaned.fact_txn, INTERIM["fact_txn"])
        write_table(cleaned.dim_patient, INTERIM["dim_patient"])
        write_table(cleaned.dim_physician, INTERIM["dim_physician"])


def stage_features() -> None:
    """Stage 2: read cleaned tables, build model_table, save Parquet + CSV deliverable."""
    with _timed("features"):
        tables = RawTables(**{name: read_table(path, "clean") for name, path in INTERIM.items()})
        table = build_model_table(tables.fact_txn, tables.dim_patient, tables.dim_physician)
        write_table(table, MODEL_TABLE)
        MODEL_TABLE_CSV.parent.mkdir(parents=True, exist_ok=True)
        # The deliverable holds the model table only; display-only UI columns stay in the Parquet copy
        deliverable = table.drop(columns=["SYMPTOM_ONSET_DAYS"], errors="ignore")
        deliverable.assign(DISEASEX_DT=deliverable["DISEASEX_DT"].dt.strftime("%Y-%m-%d")).to_csv(
            MODEL_TABLE_CSV, index=False
        )
        eligible = table["IS_ELIGIBLE"] == 1
        logger.info(
            "model_table: %d patients, %.1f%% treated, %d eligible, %d eligible & untreated",
            len(table),
            100 * table["TARGET"].mean(),
            eligible.sum(),
            (eligible & (table["TARGET"] == 0)).sum(),
        )


def stage_train() -> None:
    """Stage 3: train + select model, evaluate on holdout, save model and report."""
    import json

    from drug_a_alert.config import load_params

    with _timed("train"):
        table = read_table(MODEL_TABLE, "features")
        result = train(table)

        # Importance is measured on the holdout with the champion fitted on the training period
        p = load_params()
        holdout_rows = table[table["PATIENT_ID"].isin(result.holdout_frame["PATIENT_ID"])]
        holdout_rows = holdout_rows.set_index("PATIENT_ID").loc[result.holdout_frame["PATIENT_ID"]].reset_index()
        X_te, y_te = to_xy(holdout_rows, p)
        importance = feature_importance(
            result.holdout_models[result.champion], X_te, y_te, random_state=p.train.random_state
        )

        result.model.save(MODEL_PATH)
        MODEL_METADATA.write_text(json.dumps(result.model.metadata, indent=2, default=str))
        write_metrics(result, importance, config.REPORTS_DIR / "metrics.json")
        save_figures(result, importance, config.REPORTS_DIR / "figures", MODEL_NAMES)
        write_report(result, importance, config.REPORTS_DIR / "model_report.md")
        record = record_from_metadata(result.model.metadata, p.quality_gate)
        append_history(config.MODELS_DIR, record)
        if not record["passes_gate"]:
            logger.warning("model %s does NOT pass the quality gate", record["model_version"])
        logger.info("model %s saved; report at %s", result.model.version, config.REPORTS_DIR / "model_report.md")


STAGES = {
    "clean": [stage_clean],
    "features": [stage_features],
    "train": [stage_train],
    "all": [stage_clean, stage_features, stage_train],
}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Drug A Treatment - Review batch pipeline")
    parser.add_argument("stage", choices=STAGES)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        for stage in STAGES[args.stage]:
            stage()
    except (FileNotFoundError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
