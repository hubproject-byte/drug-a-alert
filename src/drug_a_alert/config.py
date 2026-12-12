"""Central configuration.

Two kinds of settings live here:
- Paths and data-contract constants (code-level, rarely change).
- Business rules and feature parameters, loaded from params.yaml so they can be
  changed and reviewed without touching code.
"""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
PROJECT_ROOT = Path(__file__).resolve().parents[2]
PARAMS_PATH = PROJECT_ROOT / "params.yaml"

RAW_DATA_PATH = PROJECT_ROOT / "data" / "raw" / "CaseStudy_Exercise.xlsx"
INTERIM_DIR = PROJECT_ROOT / "data" / "interim"      # cleaned tables (stage 1 output)
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"  # model_table (stage 2 output)
DELIVERABLES_DIR = PROJECT_ROOT / "deliverables"     # committed outputs, e.g. model_table.csv

# --------------------------------------------------------------------------- #
# Data contract (from the Data Dictionary sheet)
# --------------------------------------------------------------------------- #
SHEET_FACT_TXN = "fact_txn"
SHEET_DIM_PATIENT = "dim_patient"
SHEET_DIM_PHYSICIAN = "dim_physician"

VALID_TXN_TYPES = {"CONDITIONS", "SYMPTOMS", "CONTRAINDICATIONS", "TREATMENTS"}
VALID_INSURANCE_TYPES = {"COMMERCIAL", "MEDICARE", "MEDICAID", "CASH", "UNSPECIFIED"}
VALID_GENDERS = {"M", "F", "U"}

DX_DESC = "DISEASE_X"
DRUG_A_DESC = "DRUG A"
UNKNOWN = "UNKNOWN"


# --------------------------------------------------------------------------- #
# Business rules / feature parameters (params.yaml)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class EligibilityParams:
    min_age: int = 12
    high_risk_age: int = 65


@dataclass(frozen=True)
class FeatureParams:
    risk_conditions: tuple[str, ...] = ()
    brief_conditions: tuple[str, ...] = ()
    contraindication_levels: dict[str, int] = field(default_factory=dict)
    symptom_lookback_days: int = 14
    visit_lookback_days: int = 365


@dataclass(frozen=True)
class Params:
    eligibility: EligibilityParams
    features: FeatureParams


@lru_cache
def load_params(path: Path = PARAMS_PATH) -> Params:
    """Load and validate params.yaml (cached: read once per process)."""
    raw = yaml.safe_load(Path(path).read_text())
    feats = raw["features"]
    params = Params(
        eligibility=EligibilityParams(**raw["eligibility"]),
        features=FeatureParams(
            risk_conditions=tuple(feats["risk_conditions"]),
            brief_conditions=tuple(feats["brief_conditions"]),
            contraindication_levels=dict(feats["contraindication_levels"]),
            symptom_lookback_days=feats["symptom_lookback_days"],
            visit_lookback_days=feats["visit_lookback_days"],
        ),
    )
    unknown = set(params.features.brief_conditions) - set(params.features.risk_conditions)
    if unknown:
        raise ValueError(f"brief_conditions not in risk_conditions: {unknown}")
    return params
