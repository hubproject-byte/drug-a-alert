"""Step 2: feature engineering and model_table.

Two public entry points, deliberately separate:

- `build_features(...)`  -> one row per patient, NO target.
  Used for BOTH training (all patients) and real-time scoring (one newly
  diagnosed patient). Using the exact same function in both places prevents
  "training/serving skew" — the model never sees features computed differently
  in production than in training.

- `build_model_table(...)` -> build_features + TARGET. Training only.

Everything is computed relative to the patient's Disease X diagnosis date and
only uses history recorded STRICTLY BEFORE that date (params:
features.include_diagnosis_day), because the alert fires at diagnosis and the
workbook has no times, so the order of events on the diagnosis day is unknown.
Details of the diagnosis event itself (place, physician, insurance) are known
at that moment and are used. Business rules (condition lists, look-back windows, age limits)
come from params.yaml, not from code.

All functions are pure (DataFrame in -> DataFrame out); file I/O is in
drug_a_alert.pipeline.
"""

import logging

import pandas as pd

from drug_a_alert import config
from drug_a_alert.config import Params, load_params

logger = logging.getLogger(__name__)

# Columns required by the model_table sheet, in its order
SPEC_COLUMNS = [
    "PATIENT_ID",
    "TARGET",
    "DISEASEX_DT",
    "PATIENT_AGE",
    "PATIENT_GENDER",
    "NUM_CONDITIONS",
    "PHYSICIAN_TYPE",
    "PHYSICIAN_STATE",
    "LOCATION_TYPE",
]


# --------------------------------------------------------------------------- #
# Diagnosis anchor
# --------------------------------------------------------------------------- #
def diagnosis_events(fact: pd.DataFrame, physicians: pd.DataFrame) -> pd.DataFrame:
    """One row per patient describing their FIRST Disease X diagnosis.

    - DISEASEX_DT = earliest DISEASE_X date (some patients have several).
    - If several DISEASE_X rows fall on that first date, prefer one that has a
      physician and a known location.
    - If no first-day row has a physician, fall back to the nearest other
      DISEASE_X row for that patient that does; otherwise 'UNKNOWN'.
    """
    dx = fact[fact["TXN_DESC"] == config.DX_DESC].copy()
    dx["DISEASEX_DT"] = dx.groupby("PATIENT_ID")["TXN_DT"].transform("min")
    dx["_days_from_first"] = (dx["TXN_DT"] - dx["DISEASEX_DT"]).dt.days
    dx["_no_phys"] = dx["PHYSICIAN_ID"].isna()
    dx["_no_loc"] = dx["TXN_LOCATION_TYPE"] == config.UNKNOWN

    first_day = (
        dx[dx["_days_from_first"] == 0]
        .sort_values(["PATIENT_ID", "_no_phys", "_no_loc"])
        .drop_duplicates("PATIENT_ID")
        .set_index("PATIENT_ID")
    )
    fallback_phys = (
        dx[dx["PHYSICIAN_ID"].notna()]
        .sort_values(["PATIENT_ID", "_days_from_first"])
        .drop_duplicates("PATIENT_ID")
        .set_index("PATIENT_ID")["PHYSICIAN_ID"]
    )
    first_day["PHYSICIAN_ID"] = first_day["PHYSICIAN_ID"].fillna(fallback_phys)

    out = first_day[["DISEASEX_DT", "PHYSICIAN_ID", "TXN_LOCATION_TYPE", "INSURANCE_TYPE"]]
    out = out.rename(columns={"TXN_LOCATION_TYPE": "LOCATION_TYPE"}).reset_index()
    out = out.merge(physicians, on="PHYSICIAN_ID", how="left")
    out = out.rename(columns={"STATE": "PHYSICIAN_STATE"})
    out[["PHYSICIAN_TYPE", "PHYSICIAN_STATE"]] = out[["PHYSICIAN_TYPE", "PHYSICIAN_STATE"]].fillna(config.UNKNOWN)
    return out


def _with_dx_date(fact: pd.DataFrame, dx: pd.DataFrame) -> pd.DataFrame:
    """Attach DISEASEX_DT and DAYS_FROM_DX (negative = before diagnosis) to every event."""
    out = fact.merge(dx[["PATIENT_ID", "DISEASEX_DT"]], on="PATIENT_ID", how="inner")
    out["DAYS_FROM_DX"] = (out["TXN_DT"] - out["DISEASEX_DT"]).dt.days
    return out


def _last_history_day(p: Params) -> int:
    """Latest day (relative to diagnosis) whose records count as history: 0 = include the
    diagnosis day, -1 = strictly before it."""
    return 0 if p.features.include_diagnosis_day else -1


# --------------------------------------------------------------------------- #
# Feature groups
# --------------------------------------------------------------------------- #
def condition_features(events: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Condition flags and counts, from conditions recorded before diagnosis."""
    risk = list(p.features.risk_conditions)
    cond = events[
        (events["TXN_TYPE"] == "CONDITIONS")
        & (events["TXN_DESC"].isin(risk))
        & (events["DAYS_FROM_DX"] <= _last_history_day(p))
    ]
    flags = pd.crosstab(cond["PATIENT_ID"], cond["TXN_DESC"]).clip(upper=1)
    flags = flags.reindex(columns=risk, fill_value=0)
    out = flags.add_prefix("HAS_")
    out["NUM_CONDITIONS"] = flags.sum(axis=1)
    out["NUM_BRIEF_CONDITIONS"] = flags[list(p.features.brief_conditions)].sum(axis=1)
    return out


def symptom_features(events: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Current-episode symptoms in the look-back window before diagnosis (model features),
    plus a display-only onset estimate that also counts the diagnosis day."""
    lookback = p.features.symptom_lookback_days
    recent = events[(events["TXN_TYPE"] == "SYMPTOMS") & (events["DAYS_FROM_DX"].between(-lookback, 0))]
    sym = recent[recent["DAYS_FROM_DX"] <= _last_history_day(p)]
    g = sym.groupby("PATIENT_ID")
    out = pd.DataFrame(
        {
            "NUM_SYMPTOMS": g["TXN_DESC"].nunique(),
            "DAYS_SYMPTOM_TO_DX": -g["DAYS_FROM_DX"].min(),
            "HAS_DIFFICULTY_BREATHING": g["TXN_DESC"].agg(lambda s: int("DIFFICULTY_BREATHING" in set(s))),
        }
    )
    # Treatment-window context for the UI only (not a model input): the earliest recorded
    # symptom up to and including the diagnosis day. An estimate of onset, labelled as such.
    onset = (-recent.groupby("PATIENT_ID")["DAYS_FROM_DX"].min()).rename("SYMPTOM_ONSET_DAYS")
    return out.join(onset, how="outer")


def contraindication_features(events: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Highest contraindication level on record before diagnosis (0 = none, 3 = high)."""
    ci = events[(events["TXN_TYPE"] == "CONTRAINDICATIONS") & (events["DAYS_FROM_DX"] <= _last_history_day(p))]
    # to_numeric: with no matching rows, map() can return a text-typed empty column
    level = pd.to_numeric(ci["TXN_DESC"].map(p.features.contraindication_levels))
    return level.groupby(ci["PATIENT_ID"]).max().rename("CONTRAINDICATION_LEVEL").to_frame()


def engagement_features(events: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Distinct days with any healthcare record in the look-back year before diagnosis."""
    prior = events[events["DAYS_FROM_DX"].between(-p.features.visit_lookback_days, -1)]
    return prior.groupby("PATIENT_ID")["TXN_DT"].nunique().rename("NUM_VISITS_PRIOR_YEAR").to_frame()


def add_business_rules(table: pd.DataFrame, p: Params) -> pd.DataFrame:
    """High-risk and eligibility flags from the brief (rules, not learned)."""
    e = p.eligibility
    table["IS_HIGH_RISK"] = ((table["PATIENT_AGE"] >= e.high_risk_age) | (table["NUM_CONDITIONS"] >= 1)).astype(int)
    table["IS_ELIGIBLE"] = ((table["PATIENT_AGE"] >= e.min_age) & (table["IS_HIGH_RISK"] == 1)).astype(int)
    return table


# --------------------------------------------------------------------------- #
# Public entry points
# --------------------------------------------------------------------------- #
def build_features(
    fact: pd.DataFrame,
    patients: pd.DataFrame,
    physicians: pd.DataFrame,
    params: Params | None = None,
) -> pd.DataFrame:
    """One feature row per diagnosed patient. Works for 1 patient or millions."""
    p = params or load_params()
    dx = diagnosis_events(fact, physicians)
    events = _with_dx_date(fact, dx)

    table = dx.merge(patients, on="PATIENT_ID", how="left")
    table["PATIENT_AGE"] = table["DISEASEX_DT"].dt.year - table["BIRTH_YEAR"]
    table = table.rename(columns={"GENDER": "PATIENT_GENDER"})

    for feats in (
        condition_features(events, p),
        symptom_features(events, p),
        contraindication_features(events, p),
        engagement_features(events, p),
    ):
        table = table.merge(feats, left_on="PATIENT_ID", right_index=True, how="left")

    count_cols = [
        "NUM_CONDITIONS",
        "NUM_BRIEF_CONDITIONS",
        "NUM_SYMPTOMS",
        "HAS_DIFFICULTY_BREATHING",
        "CONTRAINDICATION_LEVEL",
        "NUM_VISITS_PRIOR_YEAR",
        *[f"HAS_{c}" for c in p.features.risk_conditions],
    ]
    # Cast to numbers BEFORE filling: when a patient has no records of a type
    # (common when scoring a single patient), the joined column can be text-typed.
    table[count_cols] = table[count_cols].apply(pd.to_numeric).fillna(0).astype(int)
    for col in ("DAYS_SYMPTOM_TO_DX", "SYMPTOM_ONSET_DAYS"):
        table[col] = pd.to_numeric(table[col]).fillna(-1).astype(int)

    table = add_business_rules(table, p)
    return table.drop(columns=["PHYSICIAN_ID", "BIRTH_YEAR"])


def build_target(fact: pd.DataFrame, dx: pd.DataFrame | None = None, params: Params | None = None) -> pd.Series:
    """TARGET = 1 if Drug A is recorded on or after the diagnosis date, else 0.

    The same day counts: the workbook has no times, so a same-day record may be the
    treatment that followed the diagnosis. Drug A recorded only BEFORE the diagnosis
    is not treatment for this episode (63 patients in the case data). Set
    features.target_on_or_after_diagnosis: false to count any Drug A record.
    TARGET means a Drug A record exists under this rule; it does not confirm
    clinical appropriateness or treatment within 5 days of symptoms.
    """
    p = params or load_params()
    drug = fact[fact["TXN_DESC"] == config.DRUG_A_DESC]
    if p.features.target_on_or_after_diagnosis:
        if dx is None:
            raise ValueError("build_target needs diagnosis dates when target_on_or_after_diagnosis is set")
        drug = drug.merge(dx[["PATIENT_ID", "DISEASEX_DT"]], on="PATIENT_ID", how="inner")
        drug = drug[drug["TXN_DT"] >= drug["DISEASEX_DT"]]
    treated = drug["PATIENT_ID"].unique()
    return pd.Series(1, index=pd.Index(treated, name="PATIENT_ID"), name="TARGET")


def build_model_table(
    fact: pd.DataFrame,
    patients: pd.DataFrame,
    physicians: pd.DataFrame,
    params: Params | None = None,
) -> pd.DataFrame:
    """Training table: features + TARGET, one row per patient, columns in spec order."""
    table = build_features(fact, patients, physicians, params)
    target = build_target(fact, table[["PATIENT_ID", "DISEASEX_DT"]], params)
    table = table.merge(target, left_on="PATIENT_ID", right_index=True, how="left")
    table["TARGET"] = table["TARGET"].fillna(0).astype(int)

    extra = [c for c in table.columns if c not in SPEC_COLUMNS]
    table = table[SPEC_COLUMNS + extra].sort_values("PATIENT_ID").reset_index(drop=True)
    _check(table, patients)
    return table


def _check(table: pd.DataFrame, patients: pd.DataFrame) -> None:
    """Fail loudly if the table breaks the exercise's rules."""
    if table["PATIENT_ID"].duplicated().any():
        raise ValueError("model_table has duplicate PATIENT_IDs")
    if len(table) != patients["PATIENT_ID"].nunique():
        logger.warning(
            "model_table has %d rows but there are %d patients", len(table), patients["PATIENT_ID"].nunique()
        )
    missing = table[SPEC_COLUMNS].isna().sum()
    if missing.any():
        raise ValueError(f"Missing values in required columns:\n{missing[missing > 0]}")
