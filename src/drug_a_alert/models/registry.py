"""Model history: one record per training run, so versions can be compared.

Each `pipeline train` appends a compact record to models/history.jsonl (one JSON
object per line, append-only): which model, when, from which code and data, and
how it scored on its holdout. The API serves this history and the UI shows the
serving model against earlier versions.

This is a lightweight stand-in for a model registry (MLflow, a cloud registry):
the record fields map one-to-one onto registry run metadata and metrics.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from drug_a_alert.config import QualityGate

logger = logging.getLogger(__name__)

HISTORY_FILE = "history.jsonl"

# Metrics shown and compared: key -> (label, higher_is_better)
COMPARED_METRICS = {
    "roc_auc": ("ROC-AUC", True),
    "pr_auc": ("PR-AUC", True),
    "brier": ("Brier score", False),
    "alert_precision": ("Alert precision", True),
    "alert_recall": ("Alert recall", True),
    "alert_f1": ("Alert F1", True),
    "alert_rate": ("Share of eligible alerted", None),  # neither better nor worse: a volume
    "accuracy": ("Accuracy (F1 cut-off)", True),
    "treated_f1": ("F1, treated (F1 cut-off)", True),
}


def record_from_metadata(metadata: dict, gate: QualityGate) -> dict:
    """Build a history record from an AlertModel's metadata (pure)."""
    champ = "logistic_regression" if "logistic" in metadata.get("model_version", "") else "gradient_boosting"
    hold = metadata.get("holdout_metrics", {}).get(champ, {})
    cls = metadata.get("classification_holdout", {})
    alert = cls.get("alert", {})
    f1v = cls.get("treated_at_f1_threshold", {})
    n = alert.get("n") or 0
    metrics = {
        "roc_auc": hold.get("roc_auc"),
        "pr_auc": hold.get("pr_auc"),
        "brier": hold.get("brier"),
        "alert_precision": alert.get("precision"),
        "alert_recall": alert.get("recall"),
        "alert_f1": alert.get("f1"),
        "alert_rate": ((alert.get("tp", 0) + alert.get("fp", 0)) / n) if n else None,
        "accuracy": f1v.get("accuracy"),
        "treated_f1": f1v.get("f1"),
        "baseline_accuracy": cls.get("baseline", {}).get("accuracy"),
        "f1_threshold": f1v.get("threshold"),
    }
    passes = (
        metrics["roc_auc"] is not None
        and metrics["alert_precision"] is not None
        and metrics["roc_auc"] >= gate.min_roc_auc
        and metrics["alert_precision"] >= gate.min_alert_precision
    )
    split = metadata.get("split", {})
    return {
        "model_version": metadata.get("model_version", "unknown"),
        "model_type": metadata.get("model_type", "unknown"),
        "trained_at": metadata.get("trained_at"),
        "git_commit": metadata.get("git_commit"),
        "training_data_sha256": (metadata.get("training_data_sha256") or "")[:12],
        "alert_threshold": metadata.get("alert_threshold"),
        "n_train": split.get("n_train"),
        "n_holdout": split.get("n_holdout"),
        "cv_roc_auc": metadata.get("cv", {}).get(champ, {}).get("cv_roc_auc_mean"),
        "metrics": metrics,
        "quality_gate": {"min_roc_auc": gate.min_roc_auc, "min_alert_precision": gate.min_alert_precision},
        "passes_gate": bool(passes),
    }


def append_history(models_dir: Path, record: dict) -> Path:
    """Append one run (append-only: earlier runs are never rewritten)."""
    path = Path(models_dir) / HISTORY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, default=str) + "\n")
    logger.info("model history: %s appended (%s)", record["model_version"], path)
    return path


def load_history(path: Path) -> list[dict]:
    """All runs, newest first. Unreadable lines are skipped with a warning, not fatal."""
    path = Path(path)
    if not path.exists():
        return []
    runs = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            runs.append(json.loads(line))
        except json.JSONDecodeError:
            logger.warning("model history: skipping unreadable line %d in %s", i, path)
    return sorted(runs, key=lambda r: r.get("trained_at") or "", reverse=True)
