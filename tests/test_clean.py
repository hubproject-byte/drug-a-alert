"""Unit tests for Step 1 cleaning. Run with: pytest"""

import pandas as pd

from drug_a_alert.data.clean import (
    clean_dim_patient,
    clean_fact_txn,
    standardize_text,
    validate,
)


def _fact(**overrides):
    row = {
        "TXN_DT": "2021-01-01",
        "PATIENT_ID": 1,
        "PHYSICIAN_ID": 10.0,
        "TXN_LOCATION_TYPE": "OFFICE",
        "INSURANCE_TYPE": "COMMERCIAL",
        "TXN_TYPE": "SYMPTOMS",
        "TXN_DESC": "COUGH",
    }
    row.update(overrides)
    return row


def test_standardize_text_fixes_case_and_spaces():
    s = pd.Series(["  cough", "Low_Contraindication", "CLINIC  - FQHC", None])
    assert standardize_text(s).tolist()[:3] == ["COUGH", "LOW_CONTRAINDICATION", "CLINIC - FQHC"]
    assert pd.isna(standardize_text(s).iloc[3])


def test_duplicates_differing_only_by_case_are_removed():
    df = pd.DataFrame([_fact(TXN_DESC="cough"), _fact(TXN_DESC="COUGH")])
    assert len(clean_fact_txn(df)) == 1


def test_missing_and_unassigned_location_become_unknown():
    df = pd.DataFrame(
        [
            _fact(TXN_LOCATION_TYPE=None),
            _fact(TXN_LOCATION_TYPE="UNASSIGNED", PATIENT_ID=2),
        ]
    )
    assert set(clean_fact_txn(df)["TXN_LOCATION_TYPE"]) == {"UNKNOWN"}


def test_missing_physician_rows_are_kept():
    df = pd.DataFrame([_fact(PHYSICIAN_ID=None)])
    out = clean_fact_txn(df)
    assert len(out) == 1 and out["PHYSICIAN_ID"].isna().all()


def test_bad_dates_are_dropped():
    df = pd.DataFrame([_fact(TXN_DT="not a date"), _fact(PATIENT_ID=2)])
    assert len(clean_fact_txn(df)) == 1


def test_unknown_gender_mapped_to_U():
    df = pd.DataFrame({"PATIENT_ID": [1, 2, 3], "BIRTH_YEAR": [1980, 1990, 2000], "GENDER": ["m", None, "X"]})
    assert clean_dim_patient(df)["GENDER"].tolist() == ["M", "U", "U"]


def test_validate_flags_orphan_patient():
    fact = clean_fact_txn(pd.DataFrame([_fact(PATIENT_ID=99)]))
    patients = pd.DataFrame({"PATIENT_ID": [1]})
    physicians = pd.DataFrame({"PHYSICIAN_ID": pd.array([10], dtype="Int64")})
    problems = validate(fact, patients, physicians)
    assert any("unknown PATIENT_IDs" in p for p in problems)
