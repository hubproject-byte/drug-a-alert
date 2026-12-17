"""The deployable model artifact.

`AlertModel` bundles everything needed to score a patient in production:
the fitted scikit-learn pipeline, the exact feature list it expects, the alert
threshold, reference values for explanations, and metadata (version, training
data, metrics). The API loads this one file — nothing about the model is
re-implemented elsewhere.

Scoring = likelihood of treatment (model) + eligibility (business rule) +
alert decision + plain-language reasons.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline

logger = logging.getLogger(__name__)

# Human-readable labels used in explanations shown to clinicians
FEATURE_LABELS = {
    "PATIENT_GENDER": "Gender",
    "PHYSICIAN_TYPE": "Diagnosing physician specialty",
    "PHYSICIAN_STATE": "Physician state",
    "LOCATION_TYPE": "Place of diagnosis",
    "INSURANCE_TYPE": "Insurance",
    "PATIENT_AGE": "Age",
    "HAS_DIABETES": "Diabetes",
    "HAS_HEART_DISEASE": "Heart disease",
    "HAS_IMMUNOCOMPROMISED": "Immunocompromised",
    "HAS_OBESITY": "Obesity",
    "HAS_HYPERTENSION": "Hypertension",
    "HAS_MENTAL_HEALTH_DISORDERS": "Mental health disorder",
    "NUM_SYMPTOMS": "Symptoms, 14 days before diagnosis",
    "DAYS_SYMPTOM_TO_DX": "Days from first symptom to diagnosis",
    "HAS_DIFFICULTY_BREATHING": "Difficulty breathing",
    "CONTRAINDICATION_LEVEL": "Contraindicated medication level",
    "NUM_VISITS_PRIOR_YEAR": "Healthcare visits in prior year",
}
_FLAG_FEATURES = {c for c in FEATURE_LABELS if c.startswith("HAS_")}
_CONTRA_NAMES = {0: "none", 1: "low", 2: "medium", 3: "high"}


def _display_value(feature: str, value) -> str:
    if feature in _FLAG_FEATURES:
        return "yes" if int(value) == 1 else "no"
    if feature == "CONTRAINDICATION_LEVEL":
        return _CONTRA_NAMES.get(int(value), str(value))
    if feature == "DAYS_SYMPTOM_TO_DX" and int(value) == -1:
        return "no symptom recorded"
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return str(int(value))
    return str(value)


@dataclass
class AlertModel:
    pipeline: Pipeline
    categorical_features: list[str]
    numeric_features: list[str]
    threshold: float
    reference_values: dict  # "typical patient" values used for explanations
    metadata: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ #
    @property
    def feature_columns(self) -> list[str]:
        return [*self.categorical_features, *self.numeric_features]

    @property
    def version(self) -> str:
        return self.metadata.get("model_version", "unknown")

    def _prepare(self, features: pd.DataFrame) -> pd.DataFrame:
        missing = [c for c in self.feature_columns if c not in features.columns]
        if missing:
            raise ValueError(f"Missing required features: {missing}")
        X = features[self.feature_columns].copy()
        for c in self.categorical_features:
            X[c] = X[c].astype(str)
        for c in self.numeric_features:
            X[c] = pd.to_numeric(X[c], errors="raise").astype(float)
        return X

    # ------------------------------------------------------------------ #
    def predict_likelihood(self, features: pd.DataFrame) -> np.ndarray:
        """Probability (0–1) that each patient will be treated with Drug A."""
        return self.pipeline.predict_proba(self._prepare(features))[:, 1]

    def explain(self, features: pd.DataFrame, top_n: int = 3) -> list[dict]:
        """Per-patient drivers of the prediction.

        Method ("what-if against a typical patient"): for each feature, replace
        the patient's value with the typical value (most common category /
        median) and see how much the predicted likelihood changes. A negative
        effect means this feature LOWERS the patient's likelihood of treatment
        compared with a typical eligible patient. Model-agnostic, so it works
        for any model type, and cheap enough for real-time use
        (one prediction per feature).
        """
        X = self._prepare(features).reset_index(drop=True)
        base = self.predict_likelihood(X)
        n, cols = len(X), self.feature_columns

        # Build all what-if rows at once: n patients x k features
        variants = pd.concat([X] * len(cols), ignore_index=True)
        for i, col in enumerate(cols):
            variants.loc[i * n : (i + 1) * n - 1, col] = self.reference_values[col]
        alt = self.pipeline.predict_proba(variants)[:, 1].reshape(len(cols), n)
        effects = base[None, :] - alt  # shape (k, n)

        results = []
        for j in range(n):
            drivers = []
            for i, col in enumerate(cols):
                effect = float(effects[i, j])
                if abs(effect) < 1e-4:
                    continue
                drivers.append(
                    {
                        "feature": col,
                        "label": FEATURE_LABELS.get(col, col),
                        "value": _display_value(col, X.at[j, col]),
                        "effect": round(effect, 4),  # change in likelihood vs typical (−0.05 = −5 pts)
                    }
                )
            lowering = sorted([d for d in drivers if d["effect"] < 0], key=lambda d: d["effect"])
            raising = sorted([d for d in drivers if d["effect"] > 0], key=lambda d: -d["effect"])
            results.append({"lowers_likelihood": lowering[:top_n], "raises_likelihood": raising[:top_n]})
        return results

    def score(self, features: pd.DataFrame, explain: bool = True, top_n: int = 3) -> pd.DataFrame:
        """Full decision per patient: likelihood, eligibility, alert, reasons.

        `features` is the output of build_features() (must include IS_ELIGIBLE).
        Alert = eligible AND likelihood below the threshold.
        """
        if "IS_ELIGIBLE" not in features.columns:
            raise ValueError("features must include IS_ELIGIBLE (from build_features)")
        likelihood = self.predict_likelihood(features)
        eligible = features["IS_ELIGIBLE"].astype(int).to_numpy() == 1
        out = pd.DataFrame(
            {
                "PATIENT_ID": features["PATIENT_ID"].to_numpy()
                if "PATIENT_ID" in features
                else np.arange(len(features)),
                "likelihood_of_treatment": np.round(likelihood, 4),
                "is_eligible": eligible,
                "alert": eligible & (likelihood < self.threshold),
                "model_version": self.version,
            }
        )
        if not eligible.all():
            logger.debug("%d patients not eligible; scored but never alerted", (~eligible).sum())
        if explain:
            exp = self.explain(features, top_n=top_n)
            out["lowers_likelihood"] = [e["lowers_likelihood"] for e in exp]
            out["raises_likelihood"] = [e["raises_likelihood"] for e in exp]
        return out

    # ------------------------------------------------------------------ #
    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)
        logger.info("saved model %s to %s", self.version, path)

    @staticmethod
    def load(path: Path) -> AlertModel:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Model not found at {path}. Train it first: python -m drug_a_alert.pipeline train")
        model = joblib.load(path)
        if not isinstance(model, AlertModel):
            raise TypeError(f"{path} does not contain an AlertModel")
        return model
