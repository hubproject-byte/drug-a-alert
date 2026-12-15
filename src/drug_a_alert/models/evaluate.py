"""Step 3c: evaluate and report model performance.

Pure metric functions (used in training and tests) plus figure/report writers.

Metric choices — why these, for this problem:
- ROC-AUC: how well the model RANKS patients (treated above untreated).
  Threshold-free, standard, comparable across models.
- PR-AUC (average precision): more informative when one class is rare
  (~20% treated); baseline = the treated rate, not 0.5.
- Brier score / calibration: the API returns a *likelihood*, so the numbers
  must mean what they say (a 0.2 should be treated ~20% of the time).
- Alert threshold table: translates the model into the business decision —
  how many alerts, how many are correct, how many untreated patients we reach.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

logger = logging.getLogger(__name__)

# Reference data-viz palette (light mode)
BLUE, ORANGE = "#257de0", "#f47230"
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"
SERIES_COLORS = {"logistic_regression": BLUE, "gradient_boosting": ORANGE}

DEFAULT_THRESHOLDS = (0.05, 0.08, 0.10, 0.12, 0.15, 0.18, 0.20, 0.25, 0.30)


# --------------------------------------------------------------------------- #
# Metrics (pure)
# --------------------------------------------------------------------------- #
def classification_metrics(y: np.ndarray, p: np.ndarray) -> dict:
    y, p = np.asarray(y), np.asarray(p)
    return {
        "n": int(len(y)),
        "treated_rate": float(y.mean()),
        "roc_auc": float(roc_auc_score(y, p)),
        "pr_auc": float(average_precision_score(y, p)),
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, np.clip(p, 1e-6, 1 - 1e-6))),
        "mean_predicted": float(p.mean()),
    }


def classification_summary(y: np.ndarray, p: np.ndarray, threshold: float, positive: str = "treated") -> dict:
    """Accuracy, balanced accuracy, precision, recall, F1 and confusion matrix at one cut-off.

    positive="treated":   predict treated when p >= threshold (the model's own view).
    positive="untreated": predict untreated when p < threshold — the ALERT's view
                          (an alert is a prediction that the patient will not be treated).
    """
    y = np.asarray(y).astype(int)
    p = np.asarray(p)
    if positive == "untreated":
        y_true, y_pred = 1 - y, (p < threshold).astype(int)
    elif positive == "treated":
        y_true, y_pred = y, (p >= threshold).astype(int)
    else:
        raise ValueError("positive must be 'treated' or 'untreated'")
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "positive": positive,
        "threshold": float(threshold),
        "n": int(len(y_true)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp),
    }


def majority_baseline(y: np.ndarray) -> dict:
    """What you get by always predicting the most common class — the bar accuracy must beat."""
    y = np.asarray(y).astype(int)
    majority = int(y.mean() >= 0.5)
    return {
        "predicts": "treated" if majority else "not treated",
        "accuracy": float((y == majority).mean()),
        "recall_treated": float(majority),
        "f1_treated": 0.0 if not majority else float(f1_score(y, np.ones_like(y))),
    }


def best_f1_threshold(y: np.ndarray, p: np.ndarray, grid=None) -> float:
    """Cut-off that maximises F1 for 'treated'. Call it on TRAINING (out-of-fold)
    predictions, never on the test set, or the reported F1 is optimistic."""
    grid = np.round(np.arange(0.05, 0.61, 0.01), 2) if grid is None else grid
    scores = [f1_score(y, (np.asarray(p) >= t).astype(int), zero_division=0) for t in grid]
    return float(grid[int(np.argmax(scores))])


def alert_threshold_table(y: np.ndarray, p: np.ndarray, thresholds=DEFAULT_THRESHOLDS) -> pd.DataFrame:
    """What happens if we alert every eligible patient with likelihood < threshold.

    - alert_rate:         share of eligible patients who would trigger an alert
    - alert_precision:    of those alerts, share who were truly NOT treated
                          (= alerts that point at a real gap; 1 − this = wasted alerts)
    - untreated_coverage: share of all untreated eligible patients the alert reaches
    - treated_alerted:    patients the doctor would have treated anyway (noise)
    """
    y, p = np.asarray(y), np.asarray(p)
    untreated = y == 0
    rows = []
    for t in thresholds:
        alert = p < t
        n_alert = int(alert.sum())
        rows.append(
            {
                "threshold": t,
                "alerts": n_alert,
                "alert_rate": n_alert / len(y),
                "alert_precision": float(untreated[alert].mean()) if n_alert else np.nan,
                "untreated_coverage": float((alert & untreated).sum() / untreated.sum()),
                "treated_alerted": int((alert & ~untreated).sum()),
            }
        )
    return pd.DataFrame(rows)


def decile_table(y: np.ndarray, p: np.ndarray) -> pd.DataFrame:
    """Patients split into 10 equal groups by predicted likelihood (1 = lowest)."""
    df = pd.DataFrame({"y": y, "p": p})
    df["decile"] = pd.qcut(df["p"].rank(method="first"), 10, labels=range(1, 11))
    out = df.groupby("decile", observed=True).agg(
        patients=("y", "size"), mean_predicted=("p", "mean"), actual_treated_rate=("y", "mean")
    )
    return out.reset_index()


def feature_importance(pipeline, X: pd.DataFrame, y: np.ndarray, random_state: int = 42) -> pd.DataFrame:
    """Permutation importance on held-out data: how much ROC-AUC drops when a
    feature's values are shuffled. Model-agnostic and measured on unseen data."""
    r = permutation_importance(pipeline, X, y, scoring="roc_auc", n_repeats=20, random_state=random_state, n_jobs=1)
    return (
        pd.DataFrame({"feature": X.columns, "auc_drop_mean": r.importances_mean, "auc_drop_std": r.importances_std})
        .sort_values("auc_drop_mean", ascending=False)
        .reset_index(drop=True)
    )


# --------------------------------------------------------------------------- #
# Figures
# --------------------------------------------------------------------------- #
def _style(ax, title: str, xlabel: str, ylabel: str):
    ax.set_title(title, loc="left", fontsize=12, color=TEXT, pad=10)
    ax.set_xlabel(xlabel, color=TEXT_2, fontsize=10)
    ax.set_ylabel(ylabel, color=TEXT_2, fontsize=10)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_2, labelsize=9)


def save_figures(result, importance: pd.DataFrame, out_dir: Path, labels: dict) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    hf = result.holdout_frame
    y = hf["TARGET"].to_numpy()
    paths = []

    # 1. ROC + PR curves, both candidates
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for name, color in SERIES_COLORS.items():
        p = hf[f"pred_{name}"]
        fpr, tpr, _ = roc_curve(y, p)
        prec, rec, _ = precision_recall_curve(y, p)
        m = result.holdout[name]
        axes[0].plot(fpr, tpr, color=color, lw=2, label=f"{labels[name]} (AUC {m['roc_auc']:.3f})")
        axes[1].plot(rec, prec, color=color, lw=2, label=f"{labels[name]} (AP {m['pr_auc']:.3f})")
    axes[0].plot([0, 1], [0, 1], color=TEXT_2, lw=1, ls="--", label="Random (0.500)")
    axes[1].axhline(y.mean(), color=TEXT_2, lw=1, ls="--", label=f"Random ({y.mean():.3f})")
    _style(axes[0], "ROC curve — holdout", "False positive rate", "True positive rate")
    _style(axes[1], "Precision–recall — holdout", "Recall (treated found)", "Precision")
    for ax in axes:
        ax.legend(frameon=False, fontsize=9, labelcolor=TEXT)
    fig.tight_layout()
    paths.append(out_dir / "roc_pr_curves.png")
    fig.savefig(paths[-1], dpi=150)
    plt.close(fig)

    # 2. Calibration, champion
    champ = result.champion
    frac, mean_pred = calibration_curve(y, hf[f"pred_{champ}"], n_bins=8, strategy="quantile")
    fig, ax = plt.subplots(figsize=(5.4, 4.8))
    ax.plot([0, 0.6], [0, 0.6], color=TEXT_2, lw=1, ls="--", label="Perfectly calibrated")
    ax.plot(
        mean_pred,
        frac,
        color=SERIES_COLORS[champ],
        lw=2,
        marker="o",
        ms=7,
        markeredgecolor="white",
        markeredgewidth=2,
        label=labels[champ],
    )
    _style(ax, "Calibration — holdout", "Predicted likelihood of treatment", "Actual treated rate")
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT)
    fig.tight_layout()
    paths.append(out_dir / "calibration.png")
    fig.savefig(paths[-1], dpi=150)
    plt.close(fig)

    # 3. Permutation importance, champion
    imp = importance.head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(7.5, 5))
    ax.barh(
        imp["feature"],
        imp["auc_drop_mean"],
        xerr=imp["auc_drop_std"],
        color=SERIES_COLORS[champ],
        height=0.6,
        error_kw={"ecolor": TEXT_2, "lw": 1},
    )
    _style(ax, f"What drives the prediction — {labels[champ]}", "Drop in holdout ROC-AUC when feature is shuffled", "")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    paths.append(out_dir / "feature_importance.png")
    fig.savefig(paths[-1], dpi=150)
    plt.close(fig)

    # 4. Alert trade-off, champion
    tt = alert_threshold_table(y, hf[f"pred_{champ}"], thresholds=np.round(np.arange(0.04, 0.41, 0.01), 2))
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    ax.plot(tt["threshold"], tt["alert_precision"], color=BLUE, lw=2, label="Alerts that are truly untreated")
    ax.plot(tt["threshold"], tt["untreated_coverage"], color=ORANGE, lw=2, label="Untreated patients reached")
    ax.axhline(1 - y.mean(), color=TEXT_2, lw=1, ls="--", label=f"Alert everyone ({1 - y.mean():.0%} untreated)")
    ax.axvline(result.model.threshold, color=TEXT, lw=1, ls=":")
    ax.text(result.model.threshold + 0.005, 0.05, f"chosen threshold {result.model.threshold}", color=TEXT, fontsize=9)
    ax.set_ylim(0, 1.02)
    _style(ax, "Alert threshold trade-off — holdout", "Alert if likelihood of treatment is below", "Share")
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT, loc="center right")
    fig.tight_layout()
    paths.append(out_dir / "alert_tradeoff.png")
    fig.savefig(paths[-1], dpi=150)
    plt.close(fig)

    # 5. Confusion matrix for the alert (positive = untreated, alert when likelihood < threshold)
    cm = result.classification["alert"]
    fig, ax = plt.subplots(figsize=(6.4, 5.2))
    cells = [  # (row, col, count, label, fill)
        (0, 0, cm["tp"], "Alert, not treated\n(correct alert)", "#f8e7e8"),
        (0, 1, cm["fp"], "Alert, but treated\n(unnecessary alert)", "#eef2f5"),
        (1, 0, cm["fn"], "No alert, not treated\n(missed)", "#eef2f5"),
        (1, 1, cm["tn"], "No alert, treated\n(correctly quiet)", "#e3f2ec"),
    ]
    for r, c, n, label, fill in cells:
        ax.add_patch(plt.Rectangle((c, 1 - r), 1, 1, facecolor=fill, edgecolor="white", linewidth=4))
        ax.text(c + 0.5, 1 - r + 0.6, f"{n}", ha="center", va="center", fontsize=26, color=TEXT, weight="bold")
        ax.text(c + 0.5, 1 - r + 0.28, label, ha="center", va="center", fontsize=9.5, color=TEXT_2)
    ax.set_xlim(0, 2)
    ax.set_ylim(0, 2)
    ax.set_xticks([0.5, 1.5], ["Actually not treated", "Actually treated"])
    ax.set_yticks([1.5, 0.5], ["Alert", "No alert"])
    ax.tick_params(colors=TEXT_2, labelsize=10, length=0)
    for side in ax.spines.values():
        side.set_visible(False)
    ax.set_title(
        f"Alert confusion matrix — holdout, threshold {result.model.threshold}",
        loc="left",
        fontsize=12,
        color=TEXT,
        pad=10,
    )
    fig.tight_layout()
    paths.append(out_dir / "confusion_matrix.png")
    fig.savefig(paths[-1], dpi=150)
    plt.close(fig)

    return paths
