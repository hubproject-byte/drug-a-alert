"""Step 3a: train, compare and select the treatment-likelihood model.

Process (all settings in params.yaml -> train):
1. Population  – eligible patients only (who the alert can fire for).
2. Split       – time-based: the latest 20% of diagnoses are held out, so the
                 test mimics production (train on the past, score the future).
3. Candidates  – Logistic Regression (simple, explainable, calibrated) and
                 Gradient Boosting (captures non-linear effects/interactions).
4. Tuning      – grid search with stratified k-fold CV on the training period.
5. Champion    – chosen on training-period CV ROC-AUC: the simpler model wins
                 unless the challenger is better by more than `champion_margin`.
                 The holdout is only for reporting, never for choosing.
6. Final fit   – champion re-fitted on ALL eligible patients for production;
                 reported metrics are from the holdout (never seen in training).
"""

from __future__ import annotations

import hashlib
import logging
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from drug_a_alert import config
from drug_a_alert.config import Params, load_params
from drug_a_alert.models.alert_model import AlertModel
from drug_a_alert.models.evaluate import (
    alert_threshold_table,
    best_f1_threshold,
    classification_metrics,
    classification_summary,
    majority_baseline,
)

logger = logging.getLogger(__name__)

LR, GB = "logistic_regression", "gradient_boosting"
MODEL_NAMES = {LR: "Logistic Regression", GB: "Gradient Boosting"}


# --------------------------------------------------------------------------- #
# Data preparation
# --------------------------------------------------------------------------- #
def select_population(table: pd.DataFrame, p: Params) -> pd.DataFrame:
    if p.train.population == "eligible":
        return table[table["IS_ELIGIBLE"] == 1].reset_index(drop=True)
    return table.reset_index(drop=True)


def temporal_split(df: pd.DataFrame, holdout_fraction: float):
    """Hold out the most recent diagnoses. Returns (train, test, cutoff_date)."""
    dates = pd.to_datetime(df["DISEASEX_DT"])
    cutoff = dates.quantile(1 - holdout_fraction)
    train, test = df[dates <= cutoff], df[dates > cutoff]
    if test.empty or train.empty or test["TARGET"].nunique() < 2:
        raise ValueError("Temporal split produced an empty or single-class set")
    return train.reset_index(drop=True), test.reset_index(drop=True), cutoff


def to_xy(df: pd.DataFrame, p: Params):
    X = df[p.train.feature_columns].copy()
    for c in p.train.categorical_features:
        X[c] = X[c].astype(str)
    for c in p.train.numeric_features:
        X[c] = X[c].astype(float)
    return X, df["TARGET"].astype(int).to_numpy()


# --------------------------------------------------------------------------- #
# Candidate models
# --------------------------------------------------------------------------- #
def _preprocessor(p: Params, scale_numeric: bool) -> ColumnTransformer:
    onehot = OneHotEncoder(
        handle_unknown="infrequent_if_exist",  # unseen categories in production -> "infrequent"
        min_frequency=p.train.min_category_count,  # rare categories grouped, avoids overfitting
        sparse_output=False,
    )
    numeric = StandardScaler() if scale_numeric else "passthrough"
    return ColumnTransformer(
        [
            ("cat", onehot, list(p.train.categorical_features)),
            ("num", numeric, list(p.train.numeric_features)),
        ]
    )


# scikit-learn 1.10 renamed LogisticRegression's C to alpha (= 1 / C) and will
# remove C in 1.14. params.yaml keeps the familiar C; these helpers translate so
# the code works on both older and newer versions without warnings.
LR_USES_ALPHA = "alpha" in LogisticRegression().get_params()


def logistic_regression(C: float = 1.0, **kwargs) -> LogisticRegression:
    """Version-independent LogisticRegression with regularisation given as C."""
    if LR_USES_ALPHA:
        return LogisticRegression(alpha=1.0 / C, **kwargs)
    return LogisticRegression(C=C, **kwargs)


def _lr_grid(C_values) -> dict:
    if LR_USES_ALPHA:
        return {"model__alpha": [1.0 / c for c in C_values]}
    return {"model__C": list(C_values)}


def _readable_params(params: dict) -> dict:
    """Report LR regularisation as C on every scikit-learn version."""
    out = {k.replace("model__", ""): v for k, v in params.items()}
    if "alpha" in out and "learning_rate" not in out:  # LR alpha, not a GB setting
        out["C"] = round(1.0 / out.pop("alpha"), 6)
    return out


def candidates(p: Params) -> dict[str, tuple[Pipeline, dict]]:
    lr = Pipeline(
        [
            ("prep", _preprocessor(p, scale_numeric=True)),
            ("model", logistic_regression(max_iter=5000)),
        ]
    )
    gb = Pipeline(
        [
            ("prep", _preprocessor(p, scale_numeric=False)),
            ("model", HistGradientBoostingClassifier(random_state=p.train.random_state)),
        ]
    )
    gb_grid = {f"model__{k}": v for k, v in p.train.gradient_boosting.items()}
    lr_grid = _lr_grid(p.train.logistic_regression["C"])
    return {LR: (lr, lr_grid), GB: (gb, gb_grid)}


def choose_champion(cv_auc: dict[str, float], margin: float) -> str:
    """Prefer the simpler, explainable model unless the challenger clearly wins on
    training-period cross-validation. A single holdout moves by about ±0.02, so
    choosing on it would reward luck and tune to the test set."""
    return GB if cv_auc[GB] - cv_auc[LR] > margin else LR


def reference_values(X: pd.DataFrame, p: Params) -> dict:
    """'Typical patient' used for explanations: most common category, median number."""
    ref = {c: X[c].mode().iloc[0] for c in p.train.categorical_features}
    ref.update({c: float(X[c].median()) for c in p.train.numeric_features})
    return ref


# --------------------------------------------------------------------------- #
# Training
# --------------------------------------------------------------------------- #
@dataclass
class TrainingResult:
    model: AlertModel  # champion, re-fitted on all eligible patients
    champion: str
    cv: dict  # per candidate: best params, CV ROC-AUC mean/std
    holdout: dict  # per candidate: holdout metrics
    holdout_frame: pd.DataFrame  # holdout rows + both candidates' predictions
    holdout_models: dict  # per candidate: pipeline fitted on train period only
    split: dict
    classification: dict = field(default_factory=dict)  # accuracy/precision/recall/F1 views (holdout)


def train(table: pd.DataFrame, params: Params | None = None) -> TrainingResult:
    p = params or load_params()
    data = select_population(table, p)
    train_df, test_df, cutoff = temporal_split(data, p.train.holdout_fraction)
    X_tr, y_tr = to_xy(train_df, p)
    X_te, y_te = to_xy(test_df, p)
    logger.info(
        "train: %d patients (to %s), holdout: %d (after) — treated %.1f%% / %.1f%%",
        len(train_df),
        cutoff.date(),
        len(test_df),
        100 * y_tr.mean(),
        100 * y_te.mean(),
    )

    cv = StratifiedKFold(p.train.cv_folds, shuffle=True, random_state=p.train.random_state)
    cv_results, holdout, fitted = {}, {}, {}
    holdout_frame = test_df[["PATIENT_ID", "DISEASEX_DT", "TARGET"]].copy()

    for name, (pipe, grid) in candidates(p).items():
        search = GridSearchCV(pipe, grid, scoring="roc_auc", cv=cv, n_jobs=1, refit=True)
        search.fit(X_tr, y_tr)
        i = search.best_index_
        cv_results[name] = {
            "best_params": _readable_params(search.best_params_),
            "cv_roc_auc_mean": float(search.cv_results_["mean_test_score"][i]),
            "cv_roc_auc_std": float(search.cv_results_["std_test_score"][i]),
        }
        pred = search.best_estimator_.predict_proba(X_te)[:, 1]
        holdout[name] = classification_metrics(y_te, pred)
        holdout_frame[f"pred_{name}"] = pred
        fitted[name] = search.best_estimator_
        logger.info(
            "%s: CV AUC %.3f ± %.3f | holdout AUC %.3f, PR-AUC %.3f (params %s)",
            MODEL_NAMES[name],
            cv_results[name]["cv_roc_auc_mean"],
            cv_results[name]["cv_roc_auc_std"],
            holdout[name]["roc_auc"],
            holdout[name]["pr_auc"],
            cv_results[name]["best_params"],
        )

    champion = choose_champion({k: v["cv_roc_auc_mean"] for k, v in cv_results.items()}, p.train.champion_margin)
    logger.info("champion: %s", MODEL_NAMES[champion])

    # Classic classification metrics on the holdout. The F1-optimal cut-off is chosen on
    # out-of-fold predictions from the TRAINING period, so the holdout F1 is not flattered.
    oof = cross_val_predict(sklearn.base.clone(fitted[champion]), X_tr, y_tr, cv=cv, method="predict_proba")[:, 1]
    f1_cut = best_f1_threshold(y_tr, oof)
    p_te = holdout_frame[f"pred_{champion}"].to_numpy()
    classification = {
        "baseline": majority_baseline(y_te),
        "treated_at_0_5": classification_summary(y_te, p_te, 0.5, "treated"),
        "treated_at_f1_threshold": classification_summary(y_te, p_te, f1_cut, "treated"),
        "alert": classification_summary(y_te, p_te, p.alert.threshold, "untreated"),
    }
    logger.info(
        "holdout accuracy %.3f (baseline %.3f) | treated F1 %.3f at %.2f (chosen on training) | "
        "alert precision %.3f recall %.3f F1 %.3f",
        classification["treated_at_f1_threshold"]["accuracy"],
        classification["baseline"]["accuracy"],
        classification["treated_at_f1_threshold"]["f1"],
        f1_cut,
        classification["alert"]["precision"],
        classification["alert"]["recall"],
        classification["alert"]["f1"],
    )

    # Final production model: champion's best settings, re-fitted on all eligible patients
    X_all, y_all = to_xy(data, p)
    final = sklearn.base.clone(fitted[champion]).fit(X_all, y_all)

    split = {
        "population": p.train.population,
        "n_patients": int(len(data)),
        "cutoff_date": str(cutoff.date()),
        "n_train": int(len(train_df)),
        "n_holdout": int(len(test_df)),
        "train_treated_rate": float(y_tr.mean()),
        "holdout_treated_rate": float(y_te.mean()),
    }
    metadata = _metadata(table, data, champion, cv_results, holdout, split, p)
    metadata["classification_holdout"] = classification
    # Holdout trade-off at every threshold, for the UI's threshold simulator
    curve = alert_threshold_table(y_te, p_te, thresholds=[round(t / 100, 2) for t in range(5, 41)])
    metadata["threshold_curve"] = [
        {
            "threshold": float(r.threshold),
            "alert_rate": round(float(r.alert_rate), 4),
            "precision": None if r.alerts == 0 else round(float(r.alert_precision), 4),
            "recall": round(float(r.untreated_coverage), 4),
        }
        for r in curve.itertuples()
    ]
    model = AlertModel(
        pipeline=final,
        categorical_features=list(p.train.categorical_features),
        numeric_features=list(p.train.numeric_features),
        threshold=p.alert.threshold,
        reference_values=reference_values(X_all, p),
        metadata=metadata,
    )
    return TrainingResult(model, champion, cv_results, holdout, holdout_frame, fitted, split, classification)


def _metadata(table, data, champion, cv_results, holdout, split, p: Params) -> dict:
    data_hash = hashlib.sha256(pd.util.hash_pandas_object(table, index=False).to_numpy().tobytes()).hexdigest()
    trained_at = datetime.now(timezone.utc)
    return {
        "model_version": f"{trained_at:%Y%m%d%H%M%S}-{champion}-{data_hash[:8]}",
        "model_type": MODEL_NAMES[champion],
        "trained_at": trained_at.isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "training_data_sha256": data_hash,
        "sklearn_version": sklearn.__version__,
        "alert_threshold": p.alert.threshold,
        "cv_folds": p.train.cv_folds,
        "champion_margin": p.train.champion_margin,
        "split": split,
        "cv": cv_results,
        "holdout_metrics": holdout,
        "features": {"categorical": list(p.train.categorical_features), "numeric": list(p.train.numeric_features)},
        "target_positive_rate": float(data["TARGET"].mean()),
    }


def _git_commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=config.PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
    except Exception:  # not a git checkout (e.g. inside Docker) — not fatal
        return None
