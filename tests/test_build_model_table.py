"""Unit tests for Step 2 (model_table). Run with: pytest"""

import pandas as pd
import pytest

from drug_a_alert.data.clean import clean_fact_txn
from drug_a_alert.features.build_model_table import build_model_table


def ev(pid, date, ttype, desc, phys=10.0, loc="OFFICE", ins="COMMERCIAL"):
    return {
        "TXN_DT": date,
        "PATIENT_ID": pid,
        "PHYSICIAN_ID": phys,
        "TXN_LOCATION_TYPE": loc,
        "INSURANCE_TYPE": ins,
        "TXN_TYPE": ttype,
        "TXN_DESC": desc,
    }


def _inputs():
    fact = clean_fact_txn(
        pd.DataFrame(
            [
                # Patient 1: 70 y/o, diabetic, two diagnoses, treated
                ev(1, "2022-06-10", "CONDITIONS", "DISEASE_X"),
                ev(1, "2022-06-20", "CONDITIONS", "DISEASE_X", phys=20.0),
                ev(1, "2021-01-01", "CONDITIONS", "DIABETES"),
                ev(1, "2022-06-08", "SYMPTOMS", "COUGH"),
                ev(1, "2022-06-11", "TREATMENTS", "DRUG A"),
                # Patient 2: 40 y/o, condition recorded only AFTER diagnosis (must be ignored)
                ev(2, "2022-06-15", "CONDITIONS", "DISEASE_X", phys=None),
                ev(2, "2022-06-17", "CONDITIONS", "DISEASE_X", phys=20.0),
                ev(2, "2022-06-30", "CONDITIONS", "OBESITY"),
                ev(2, "2022-01-01", "SYMPTOMS", "FEVER"),  # too old for the episode
                ev(2, "2022-05-01", "CONTRAINDICATIONS", "LOW_CONTRAINDICATION"),
                ev(2, "2022-05-02", "CONTRAINDICATIONS", "HIGH_CONTRAINDICATION"),
                # Patient 3: 8 y/o with diabetes -> high risk but too young
                ev(3, "2022-06-01", "CONDITIONS", "DISEASE_X"),
                ev(3, "2022-05-01", "CONDITIONS", "DIABETES"),
                # Patient 4: everything on the diagnosis day (order unknown) -> not history;
                # Drug A on the same day still counts as treated
                ev(4, "2022-06-10", "CONDITIONS", "DISEASE_X"),
                ev(4, "2022-06-10", "CONDITIONS", "HYPERTENSION"),
                ev(4, "2022-06-10", "SYMPTOMS", "FEVER"),
                ev(4, "2022-06-10", "TREATMENTS", "DRUG A"),
                # Patient 5: Drug A only BEFORE diagnosis -> not treated for this episode
                ev(5, "2022-06-10", "CONDITIONS", "DISEASE_X"),
                ev(5, "2022-06-05", "TREATMENTS", "DRUG A"),
            ]
        )
    )
    patients = pd.DataFrame(
        {
            "PATIENT_ID": [1, 2, 3, 4, 5],
            "BIRTH_YEAR": [1952, 1982, 2014, 1992, 1950],
            "GENDER": ["F", "M", "F", "M", "F"],
        }
    )
    physicians = pd.DataFrame(
        {
            "PHYSICIAN_ID": pd.array([10, 20], dtype="Int64"),
            "STATE": ["TX", "CA"],
            "PHYSICIAN_TYPE": ["FAMILY MEDICINE", "EMERGENCY MEDICINE"],
        }
    )
    return fact, patients, physicians


@pytest.fixture
def table():
    return build_model_table(*_inputs()).set_index("PATIENT_ID")


def test_one_row_per_patient(table):
    assert len(table) == 5 and table.index.is_unique


def test_diagnosis_date_is_earliest(table):
    assert table.loc[1, "DISEASEX_DT"] == pd.Timestamp("2022-06-10")


def test_target_counts_drug_a_on_or_after_diagnosis_only(table):
    # 1: Drug A the day after; 4: same day (counts); 5: only before diagnosis (doesn't)
    assert table["TARGET"].to_dict() == {1: 1, 2: 0, 3: 0, 4: 1, 5: 0}


def test_diagnosis_day_records_are_not_history(table):
    """Same-day order is unknown, so diagnosis-day records are not model history."""
    assert table.loc[4, "NUM_CONDITIONS"] == 0  # hypertension recorded on the diagnosis day
    assert table.loc[4, "IS_ELIGIBLE"] == 0  # so not high risk at 30
    assert table.loc[4, "NUM_SYMPTOMS"] == 0
    assert table.loc[4, "DAYS_SYMPTOM_TO_DX"] == -1
    # ...but the display-only onset estimate does see the diagnosis-day symptom
    assert table.loc[4, "SYMPTOM_ONSET_DAYS"] == 0
    assert table.loc[1, "SYMPTOM_ONSET_DAYS"] == 2


def test_cutoff_and_target_rules_come_from_params(table):
    from dataclasses import replace

    from drug_a_alert.config import load_params

    p = load_params()
    loose = replace(p, features=replace(p.features, include_diagnosis_day=True, target_on_or_after_diagnosis=False))
    t = build_model_table(*_inputs(), loose).set_index("PATIENT_ID")
    assert t.loc[4, "NUM_CONDITIONS"] == 1 and t.loc[4, "NUM_SYMPTOMS"] == 1
    assert t.loc[5, "TARGET"] == 1  # any Drug A record


def test_age_at_diagnosis(table):
    assert table.loc[1, "PATIENT_AGE"] == 70


def test_conditions_after_diagnosis_are_ignored(table):
    assert table.loc[2, "NUM_CONDITIONS"] == 0
    assert table.loc[1, "NUM_CONDITIONS"] == 1


def test_disease_x_not_counted_as_condition(table):
    assert table.loc[3, "NUM_CONDITIONS"] == 1  # diabetes only


def test_physician_falls_back_to_later_diagnosis(table):
    assert table.loc[2, "PHYSICIAN_TYPE"] == "EMERGENCY MEDICINE"
    assert table.loc[2, "PHYSICIAN_STATE"] == "CA"


def test_symptom_window(table):
    assert table.loc[1, "NUM_SYMPTOMS"] == 1
    assert table.loc[1, "DAYS_SYMPTOM_TO_DX"] == 2
    assert table.loc[2, "NUM_SYMPTOMS"] == 0  # fever was months earlier
    assert table.loc[2, "DAYS_SYMPTOM_TO_DX"] == -1


def test_contraindication_takes_highest_level(table):
    assert table.loc[2, "CONTRAINDICATION_LEVEL"] == 3


def test_eligibility_rule(table):
    assert table.loc[1, "IS_ELIGIBLE"] == 1  # 70 and diabetic
    assert table.loc[2, "IS_ELIGIBLE"] == 0  # 40, no conditions before diagnosis
    assert table.loc[3, "IS_HIGH_RISK"] == 1  # diabetic...
    assert table.loc[3, "IS_ELIGIBLE"] == 0  # ...but under 12


def test_single_patient_features_match_batch(table):
    """Training/serving parity: scoring one patient in real time must produce
    exactly the same features as the batch run that trained the model."""
    from drug_a_alert.features.build_model_table import build_features

    fact, patients, physicians = _inputs()
    one = build_features(fact[fact["PATIENT_ID"] == 1], patients, physicians).set_index("PATIENT_ID")
    batch = table.drop(columns="TARGET")
    pd.testing.assert_series_equal(one.loc[1, batch.columns], batch.loc[1], check_names=False)


def test_rule_change_in_params_changes_eligibility(table):
    """Business rules come from params, not code."""
    from dataclasses import replace

    from drug_a_alert.config import load_params

    p = load_params()
    assert table.loc[3, "IS_ELIGIBLE"] == 0  # 8 y/o, default min_age 12
    lowered = replace(p, eligibility=replace(p.eligibility, min_age=5))
    t = build_model_table(*_inputs(), lowered).set_index("PATIENT_ID")
    assert t.loc[3, "IS_ELIGIBLE"] == 1  # same data, new rule


def test_single_patient_with_no_records_of_any_type_is_clean():
    """Real-time edge case: one patient with only a diagnosis (no conditions,
    symptoms, contraindications or history). Must score without warnings and
    with numeric zeros, not text or missing values."""
    import warnings

    from drug_a_alert.features.build_model_table import build_features

    fact, patients, physicians = _inputs()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        row = build_features(fact[fact["PATIENT_ID"] == 3].iloc[[0]], patients, physicians)
    assert row["CONTRAINDICATION_LEVEL"].tolist() == [0]
    assert row["NUM_SYMPTOMS"].tolist() == [0]
    assert row["DAYS_SYMPTOM_TO_DX"].tolist() == [-1]
    assert row["CONTRAINDICATION_LEVEL"].dtype.kind == "i"
