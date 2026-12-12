"""Step 1: data cleaning.

Each function cleans one table and is pure (DataFrame in -> DataFrame out), so it
can be unit-tested in isolation. `run()` wires them together, writes the cleaned
tables to data/processed/ and prints a short cleaning report.

Run with:  python -m drug_a_alert.data.clean
"""
import logging
import re

import pandas as pd

from drug_a_alert import config
from drug_a_alert.data.load import load_raw_tables

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def standardize_text(s: pd.Series) -> pd.Series:
    """Trim, upper-case and collapse repeated spaces.

    Fixes the mixed casing in the raw data ('cough' / 'COUGH',
    'Low_Contraindication' / 'LOW_CONTRAINDICATION') and stray double spaces
    ('CLINIC  - FEDERALLY ...'). Missing values stay missing.
    """
    return s.astype("string").str.strip().str.upper().str.replace(r"\s+", " ", regex=True)


# --------------------------------------------------------------------------- #
# Table cleaners
# --------------------------------------------------------------------------- #
def clean_fact_txn(df: pd.DataFrame) -> pd.DataFrame:
    """Clean the transaction table.

    Decisions (also recorded in docs/assumptions.md):
    - Text columns are upper-cased so the same value is spelled one way.
    - TXN_DT is parsed to a date; unparseable dates are dropped.
    - Missing TXN_LOCATION_TYPE and the source value 'UNASSIGNED' both become
      'UNKNOWN' (they carry the same information).
    - PHYSICIAN_ID is kept nullable: about 8% of rows (mostly lab events) have
      no physician. We do not drop them because they still carry conditions
      and symptoms for the patient.
    - Exact duplicate rows are removed AFTER standardizing text, because some
      duplicates differ only by letter case.
    """
    df = df.copy()

    for col in ["TXN_LOCATION_TYPE", "INSURANCE_TYPE", "TXN_TYPE", "TXN_DESC"]:
        df[col] = standardize_text(df[col])

    df["TXN_DT"] = pd.to_datetime(df["TXN_DT"], errors="coerce")
    bad_dates = df["TXN_DT"].isna().sum()
    if bad_dates:
        logger.warning("Dropping %d rows with unparseable TXN_DT", bad_dates)
        df = df[df["TXN_DT"].notna()]

    df["PHYSICIAN_ID"] = df["PHYSICIAN_ID"].astype("Int64")
    df["TXN_LOCATION_TYPE"] = (
        df["TXN_LOCATION_TYPE"].fillna(config.UNKNOWN).replace("UNASSIGNED", config.UNKNOWN)
    )

    before = len(df)
    df = df.drop_duplicates().reset_index(drop=True)
    logger.info("fact_txn: removed %d duplicate rows", before - len(df))

    return df


def clean_dim_patient(df: pd.DataFrame) -> pd.DataFrame:
    """Clean the patient table: standardize gender, check IDs are unique."""
    df = df.copy()
    df["GENDER"] = standardize_text(df["GENDER"]).fillna("U")
    df.loc[~df["GENDER"].isin(config.VALID_GENDERS), "GENDER"] = "U"
    df["BIRTH_YEAR"] = df["BIRTH_YEAR"].astype("Int64")
    df = df.drop_duplicates(subset="PATIENT_ID").reset_index(drop=True)
    return df


def clean_dim_physician(df: pd.DataFrame) -> pd.DataFrame:
    """Clean the physician table.

    GENDER and BIRTH_YEAR are dropped: they are mostly empty and not listed in
    the model_table layout. STATE has 2 missing values -> 'UNKNOWN'.
    """
    df = df.copy()
    df["STATE"] = standardize_text(df["STATE"]).fillna(config.UNKNOWN)
    df["PHYSICIAN_TYPE"] = standardize_text(df["PHYSICIAN_TYPE"]).fillna(config.UNKNOWN)
    df["PHYSICIAN_ID"] = df["PHYSICIAN_ID"].astype("Int64")
    df = df[["PHYSICIAN_ID", "STATE", "PHYSICIAN_TYPE"]]
    df = df.drop_duplicates(subset="PHYSICIAN_ID").reset_index(drop=True)
    return df


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def validate(fact: pd.DataFrame, patients: pd.DataFrame, physicians: pd.DataFrame) -> list[str]:
    """Return a list of data-quality problems. Empty list = all checks passed.

    These are the same checks a production pipeline would run before training
    or scoring, so bad data fails loudly instead of silently producing a
    wrong model.
    """
    problems = []

    bad_types = set(fact["TXN_TYPE"].unique()) - config.VALID_TXN_TYPES
    if bad_types:
        problems.append(f"Unexpected TXN_TYPE values: {bad_types}")

    bad_ins = set(fact["INSURANCE_TYPE"].dropna().unique()) - config.VALID_INSURANCE_TYPES
    if bad_ins:
        problems.append(f"Unexpected INSURANCE_TYPE values: {bad_ins}")

    orphan_pat = ~fact["PATIENT_ID"].isin(patients["PATIENT_ID"])
    if orphan_pat.any():
        problems.append(f"{orphan_pat.sum()} transactions reference unknown PATIENT_IDs")

    phys_ids = fact["PHYSICIAN_ID"].dropna()
    orphan_phys = ~phys_ids.isin(physicians["PHYSICIAN_ID"])
    if orphan_phys.any():
        problems.append(f"{orphan_phys.sum()} transactions reference unknown PHYSICIAN_IDs")

    if fact["TXN_DT"].max() > pd.Timestamp.today():
        problems.append("Transactions dated in the future")

    return problems


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def run() -> dict[str, pd.DataFrame]:
    """Load, clean, validate and save all three tables."""
    raw = load_raw_tables()

    fact = clean_fact_txn(raw[config.SHEET_FACT_TXN])
    patients = clean_dim_patient(raw[config.SHEET_DIM_PATIENT])
    physicians = clean_dim_physician(raw[config.SHEET_DIM_PHYSICIAN])

    problems = validate(fact, patients, physicians)
    if problems:
        raise ValueError("Data validation failed:\n- " + "\n- ".join(problems))

    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    fact.to_csv(config.PROCESSED_DIR / "fact_txn_clean.csv", index=False)
    patients.to_csv(config.PROCESSED_DIR / "dim_patient_clean.csv", index=False)
    physicians.to_csv(config.PROCESSED_DIR / "dim_physician_clean.csv", index=False)

    _print_report(raw, fact, patients, physicians)
    return {"fact_txn": fact, "dim_patient": patients, "dim_physician": physicians}


def _print_report(raw, fact, patients, physicians) -> None:
    raw_fact = raw[config.SHEET_FACT_TXN]
    print("\n=== Cleaning report ===")
    print(f"fact_txn rows:        {len(raw_fact):>7,} -> {len(fact):>7,} "
          f"({len(raw_fact) - len(fact)} duplicates removed)")
    print(f"distinct TXN_DESC:    {raw_fact['TXN_DESC'].nunique():>7} -> {fact['TXN_DESC'].nunique():>7} "
          "(after fixing letter case)")
    print(f"patients:             {len(patients):>7,}")
    print(f"physicians:           {len(physicians):>7,}")
    print(f"rows w/o physician:   {fact['PHYSICIAN_ID'].isna().sum():>7,}")
    print(f"date range:           {fact['TXN_DT'].min():%Y-%m-%d} to {fact['TXN_DT'].max():%Y-%m-%d}")
    print("\nTXN_DESC values by TXN_TYPE:")
    for t, grp in fact.groupby("TXN_TYPE"):
        print(f"  {t}: {sorted(grp['TXN_DESC'].unique())}")
    print(f"\nSaved cleaned tables to {config.PROCESSED_DIR}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    run()
