"""Central configuration.

Two kinds of settings live here:
- Paths and data-contract constants (code-level, rarely change).
- Business rules and feature parameters, loaded from params.yaml so they can be
  changed and reviewed without touching code.
"""

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
# Project root: the repo checkout by default (src/drug_a_alert/config.py -> repo).
# When the package is installed into site-packages (e.g. in a Docker image), set
# DRUG_A_ALERT_HOME to the folder holding params.yaml, data/ and models/.
PROJECT_ROOT = Path(os.getenv("DRUG_A_ALERT_HOME", Path(__file__).resolve().parents[2])).resolve()
PARAMS_PATH = PROJECT_ROOT / "params.yaml"

RAW_DATA_PATH = PROJECT_ROOT / "data" / "raw" / "CaseStudy_Exercise.xlsx"
INTERIM_DIR = PROJECT_ROOT / "data" / "interim"  # cleaned tables (stage 1 output)
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"  # model_table (stage 2 output)
DELIVERABLES_DIR = PROJECT_ROOT / "deliverables"  # committed outputs, e.g. model_table.csv
MODELS_DIR = PROJECT_ROOT / "models"  # trained model artifacts (stage 3 output)
REPORTS_DIR = PROJECT_ROOT / "reports"  # metrics, figures, model report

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
    include_diagnosis_day: bool = False
    target_on_or_after_diagnosis: bool = True


@dataclass(frozen=True)
class TrainParams:
    population: str = "eligible"
    categorical_features: tuple[str, ...] = ()
    numeric_features: tuple[str, ...] = ()
    min_category_count: int = 30
    holdout_fraction: float = 0.2
    cv_folds: int = 5
    random_state: int = 42
    champion_margin: float = 0.01
    logistic_regression: dict = field(default_factory=dict)
    gradient_boosting: dict = field(default_factory=dict)

    @property
    def feature_columns(self) -> list[str]:
        return [*self.categorical_features, *self.numeric_features]


@dataclass(frozen=True)
class QualityGate:
    min_roc_auc: float = 0.65
    min_alert_precision: float = 0.85


@dataclass(frozen=True)
class AlertParams:
    threshold: float = 0.15
    treatment_window_days: int = 5


@dataclass(frozen=True)
class Params:
    eligibility: EligibilityParams
    features: FeatureParams
    train: TrainParams = field(default_factory=TrainParams)
    alert: AlertParams = field(default_factory=AlertParams)
    quality_gate: QualityGate = field(default_factory=QualityGate)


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
            include_diagnosis_day=bool(feats.get("include_diagnosis_day", False)),
            target_on_or_after_diagnosis=bool(feats.get("target_on_or_after_diagnosis", True)),
        ),
        train=_train_params(raw.get("train", {})),
        alert=AlertParams(**raw.get("alert", {})),
        quality_gate=QualityGate(**raw.get("quality_gate", {})),
    )
    if params.train.population not in {"eligible", "all"}:
        raise ValueError("train.population must be 'eligible' or 'all'")
    if not 0 < params.alert.threshold < 1:
        raise ValueError("alert.threshold must be between 0 and 1")
    unknown = set(params.features.brief_conditions) - set(params.features.risk_conditions)
    if unknown:
        raise ValueError(f"brief_conditions not in risk_conditions: {unknown}")
    return params


def _train_params(raw: dict) -> TrainParams:
    raw = dict(raw)
    for key in ("categorical_features", "numeric_features"):
        raw[key] = tuple(raw.get(key, ()))
    return TrainParams(**raw)
