"""Model history (registry) tests."""

import json

import pytest

from drug_a_alert.config import QualityGate
from drug_a_alert.models.registry import append_history, load_history, record_from_metadata


def _metadata(version="202612150900-logistic_regression-abcd1234", auc=0.68, precision=0.90, trained="2026-12-15"):
    return {
        "model_version": version,
        "model_type": "Logistic Regression",
        "trained_at": f"{trained}T09:00:00+00:00",
        "git_commit": "abc1234",
        "training_data_sha256": "abcd1234ef567890",
        "alert_threshold": 0.15,
        "split": {"n_train": 2184, "n_holdout": 517},
        "cv": {"logistic_regression": {"cv_roc_auc_mean": 0.707}},
        "holdout_metrics": {"logistic_regression": {"roc_auc": auc, "pr_auc": 0.32, "brier": 0.15}},
        "classification_holdout": {
            "baseline": {"accuracy": 0.797},
            "treated_at_f1_threshold": {"threshold": 0.21, "accuracy": 0.625, "f1": 0.40},
            "alert": {"n": 517, "tp": 198, "fp": 23, "precision": precision, "recall": 0.48, "f1": 0.63},
        },
    }


def test_record_has_metrics_and_gate():
    r = record_from_metadata(_metadata(), QualityGate())
    assert r["metrics"]["roc_auc"] == 0.68 and r["metrics"]["alert_precision"] == 0.90
    assert r["metrics"]["alert_rate"] == pytest.approx(221 / 517)
    assert r["passes_gate"] is True and r["training_data_sha256"] == "abcd1234ef56"


def test_record_fails_gate_when_precision_too_low():
    r = record_from_metadata(_metadata(precision=0.80), QualityGate())
    assert r["passes_gate"] is False


def test_history_is_append_only_and_newest_first(tmp_path):
    append_history(tmp_path, record_from_metadata(_metadata("v1", trained="2026-12-01"), QualityGate()))
    append_history(tmp_path, record_from_metadata(_metadata("v2", trained="2026-12-10"), QualityGate()))
    lines = (tmp_path / "history.jsonl").read_text().splitlines()
    assert [json.loads(line)["model_version"] for line in lines] == ["v1", "v2"]  # file keeps order
    assert [r["model_version"] for r in load_history(tmp_path / "history.jsonl")] == ["v2", "v1"]


def test_unreadable_line_is_skipped(tmp_path):
    path = tmp_path / "history.jsonl"
    path.write_text('{"model_version": "v1", "trained_at": "2026-12-01"}\nnot json\n')
    assert [r["model_version"] for r in load_history(path)] == ["v1"]


def test_missing_history_is_empty(tmp_path):
    assert load_history(tmp_path / "nope.jsonl") == []
