"""Unit tests for Step 3 (training, evaluation, model artifact).

Uses a small synthetic model_table with a known signal so tests are fast and
do not depend on the case-study file."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from drug_a_alert.config import load_params
from drug_a_alert.models.alert_model import AlertModel
from drug_a_alert.models.evaluate import alert_threshold_table, classification_metrics
from drug_a_alert.models.train import GB, LR, choose_champion, select_population, temporal_split, train


@pytest.fixture(scope="module")
def params():
    p = load_params()
    # Tiny grids keep the test fast
    small = replace(
        p.train,
        cv_folds=3,
        logistic_regression={"C": [1.0]},
        gradient_boosting={"max_depth": [2], "learning_rate": [0.1], "max_iter": [50]},
    )
    return replace(p, train=small)


@pytest.fixture(scope="module")
def table():
    rng = np.random.default_rng(0)
    n = 900
    location = rng.choice(["OFFICE", "EMERGENCY ROOM - HOSPITAL", "INPATIENT HOSPITAL"], n, p=[0.5, 0.3, 0.2])
    age = rng.integers(12, 90, n)
    logit = -1.4 + 1.2 * (location == "OFFICE") - 1.5 * (location == "INPATIENT HOSPITAL") + 0.02 * (age - 50)
    target = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    df = pd.DataFrame(
        {
            "PATIENT_ID": np.arange(1, n + 1),
            "TARGET": target,
            "DISEASEX_DT": pd.Timestamp("2022-04-01") + pd.to_timedelta(rng.integers(0, 90, n), unit="D"),
            "PATIENT_AGE": age,
            "PATIENT_GENDER": rng.choice(["M", "F"], n),
            "PHYSICIAN_TYPE": rng.choice(["FAMILY MEDICINE", "EMERGENCY MEDICINE"], n),
            "PHYSICIAN_STATE": rng.choice(["CA", "TX", "NY"], n),
            "LOCATION_TYPE": location,
            "INSURANCE_TYPE": rng.choice(["COMMERCIAL", "MEDICARE"], n),
            "IS_ELIGIBLE": (rng.random(n) < 0.8).astype(int),
        }
    )
    for c in [
        "HAS_DIABETES",
        "HAS_HEART_DISEASE",
        "HAS_IMMUNOCOMPROMISED",
        "HAS_OBESITY",
        "HAS_HYPERTENSION",
        "HAS_MENTAL_HEALTH_DISORDERS",
        "HAS_DIFFICULTY_BREATHING",
    ]:
        df[c] = rng.integers(0, 2, n)
    df["NUM_SYMPTOMS"] = rng.integers(0, 4, n)
    df["DAYS_SYMPTOM_TO_DX"] = rng.integers(-1, 10, n)
    df["CONTRAINDICATION_LEVEL"] = rng.integers(0, 4, n)
    df["NUM_VISITS_PRIOR_YEAR"] = rng.integers(0, 10, n)
    return df


@pytest.fixture(scope="module")
def result(table, params):
    return train(table, params)


# ------------------------------ data prep --------------------------------- #
def test_population_is_eligible_only(table, params):
    assert (select_population(table, params)["IS_ELIGIBLE"] == 1).all()


def test_temporal_split_holds_out_latest_diagnoses(table, params):
    train_df, test_df, cutoff = temporal_split(select_population(table, params), 0.2)
    assert train_df["DISEASEX_DT"].max() <= cutoff < test_df["DISEASEX_DT"].min()
    assert 0.1 < len(test_df) / (len(train_df) + len(test_df)) < 0.3


def test_champion_rule_prefers_simple_model_unless_clearly_beaten():
    assert choose_champion({LR: 0.70, GB: 0.705}, margin=0.01) == LR
    assert choose_champion({LR: 0.70, GB: 0.72}, margin=0.01) == GB


# ------------------------------ training ---------------------------------- #
def test_model_learns_the_signal(result):
    assert result.holdout[result.champion]["roc_auc"] > 0.65


def test_model_metadata_is_complete(result):
    md = result.model.metadata
    for key in ["model_version", "trained_at", "training_data_sha256", "holdout_metrics", "features", "split"]:
        assert key in md
    assert result.champion in md["model_version"]


# ------------------------------ artifact ---------------------------------- #
def test_score_returns_likelihood_alert_and_reasons(result, table):
    scored = result.model.score(table.head(20))
    assert scored["likelihood_of_treatment"].between(0, 1).all()
    assert len(scored) == 20
    # Alert only when eligible AND below threshold
    expected = scored["is_eligible"] & (scored["likelihood_of_treatment"] < result.model.threshold)
    assert (scored["alert"] == expected).all()
    assert {"feature", "label", "value", "effect"} <= set(scored["lowers_likelihood"].iloc[0][0])


def test_ineligible_patients_never_alert(result, table):
    ineligible = table[table["IS_ELIGIBLE"] == 0].head(30)
    assert not result.model.score(ineligible, explain=False)["alert"].any()


def test_explanations_point_the_right_way(result, table):
    """Inpatient diagnosis was built to LOWER treatment likelihood in the synthetic data."""
    row = table[(table["LOCATION_TYPE"] == "INPATIENT HOSPITAL")].head(1)
    lowering = result.model.explain(row)[0]["lowers_likelihood"]
    assert lowering[0]["feature"] == "LOCATION_TYPE"


def test_missing_feature_gives_clear_error(result, table):
    with pytest.raises(ValueError, match="Missing required features"):
        result.model.predict_likelihood(table.drop(columns="PATIENT_AGE"))


def test_save_and_load_roundtrip(result, table, tmp_path):
    path = tmp_path / "model.joblib"
    result.model.save(path)
    loaded = AlertModel.load(path)
    np.testing.assert_allclose(loaded.predict_likelihood(table), result.model.predict_likelihood(table))
    assert loaded.version == result.model.version


def test_load_missing_model_explains_how_to_fix(tmp_path):
    with pytest.raises(FileNotFoundError, match="pipeline train"):
        AlertModel.load(tmp_path / "nope.joblib")


# ------------------------------ metrics ----------------------------------- #
def test_threshold_table_arithmetic():
    y = np.array([0, 0, 0, 1, 1])
    p = np.array([0.05, 0.10, 0.40, 0.08, 0.50])
    row = alert_threshold_table(y, p, thresholds=(0.12,)).iloc[0]
    assert row["alerts"] == 3  # 0.05, 0.10, 0.08
    assert row["alert_precision"] == pytest.approx(2 / 3)
    assert row["untreated_coverage"] == pytest.approx(2 / 3)
    assert row["treated_alerted"] == 1


def test_classification_metrics_perfect_model():
    m = classification_metrics(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.8, 0.9]))
    assert m["roc_auc"] == 1.0 and m["treated_rate"] == 0.5


def test_logistic_regression_works_on_old_and_new_sklearn():
    """scikit-learn >= 1.10 uses alpha (= 1/C); older versions use C. Same model either way."""
    import warnings

    from drug_a_alert.models.train import LR_USES_ALPHA, _readable_params, logistic_regression

    with warnings.catch_warnings():
        warnings.simplefilter("error")  # no deprecation warnings allowed
        lr = logistic_regression(C=0.5)
    params = lr.get_params()
    assert (params["alpha"] == 2.0) if LR_USES_ALPHA else (params["C"] == 0.5)
    key = "model__alpha" if LR_USES_ALPHA else "model__C"
    assert _readable_params({key: 2.0 if LR_USES_ALPHA else 0.5}) == {"C": 0.5}


# --------------------------- classification metrics -------------------------- #
def test_classification_summary_arithmetic_both_views():
    from drug_a_alert.models.evaluate import classification_summary

    y = np.array([1, 1, 0, 0, 0])
    p = np.array([0.9, 0.1, 0.6, 0.05, 0.2])
    t = classification_summary(y, p, 0.5, "treated")  # predicted treated: 0.9, 0.6
    assert (t["tp"], t["fp"], t["fn"], t["tn"]) == (1, 1, 1, 2)
    assert t["precision"] == pytest.approx(0.5) and t["recall"] == pytest.approx(0.5)
    assert t["accuracy"] == pytest.approx(3 / 5)
    a = classification_summary(y, p, 0.15, "untreated")  # alert when p < 0.15: 0.1 (treated), 0.05 (untreated)
    assert (a["tp"], a["fp"]) == (1, 1) and a["precision"] == pytest.approx(0.5)
    assert a["recall"] == pytest.approx(1 / 3)


def test_majority_baseline_is_the_accuracy_bar():
    from drug_a_alert.models.evaluate import majority_baseline

    b = majority_baseline(np.array([0, 0, 0, 0, 1]))
    assert b["predicts"] == "not treated" and b["accuracy"] == pytest.approx(0.8) and b["f1_treated"] == 0.0


def test_best_f1_threshold_finds_the_separating_cut():
    from drug_a_alert.models.evaluate import best_f1_threshold

    y = np.array([0, 0, 0, 1, 1])
    p = np.array([0.10, 0.12, 0.14, 0.30, 0.40])
    assert 0.14 < best_f1_threshold(y, p) <= 0.30


def test_training_reports_classification_metrics(result):
    c = result.classification
    assert {"baseline", "treated_at_0_5", "treated_at_f1_threshold", "alert"} <= set(c)
    assert c["alert"]["positive"] == "untreated" and c["alert"]["threshold"] == result.model.threshold
    m = c["treated_at_f1_threshold"]
    assert m["tp"] + m["fp"] + m["fn"] + m["tn"] == result.split["n_holdout"]
    assert "classification_holdout" in result.model.metadata
