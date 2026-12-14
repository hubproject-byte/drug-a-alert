"""Patient data access for the API.

Stand-in for the EMR: on startup, loads the cleaned case-study tables, builds
each patient's features with the SAME build_features() used in training, and
scores everyone once with the model. Lookups and the worklist then read from
memory (fast, ~4k patients).

In production this class would be replaced by one that reads features from the
EMR / feature store for a single patient at diagnosis time and scores on demand
— the API routes would not change, because they only use this interface.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from drug_a_alert.data.sources import RawTables
from drug_a_alert.features.build_model_table import build_features
from drug_a_alert.io import read_table
from drug_a_alert.models.alert_model import AlertModel

logger = logging.getLogger(__name__)

TABLES = ("fact_txn", "dim_patient", "dim_physician")


class PatientRepository:
    def __init__(self, features: pd.DataFrame, model: AlertModel):
        scored = model.score(features, explain=True)
        self._features = features.set_index("PATIENT_ID")
        self._scored = scored.set_index("PATIENT_ID")
        self.model = model
        logger.info(
            "patient repository ready: %d patients, %d eligible, %d flagged",
            len(scored),
            int(scored["is_eligible"].sum()),
            int(scored["alert"].sum()),
        )

    @classmethod
    def from_directory(cls, data_dir: Path, model: AlertModel) -> PatientRepository:
        tables = RawTables(**{t: read_table(Path(data_dir) / f"{t}.parquet", "clean") for t in TABLES})
        features = build_features(tables.fact_txn, tables.dim_patient, tables.dim_physician)
        return cls(features, model)

    # ------------------------------------------------------------------ #
    def __len__(self) -> int:
        return len(self._scored)

    def exists(self, patient_id: int) -> bool:
        return patient_id in self._scored.index

    def features(self, patient_id: int) -> pd.Series:
        return self._features.loc[patient_id]

    def prediction(self, patient_id: int) -> pd.Series:
        return self._scored.loc[patient_id]

    def worklist(self) -> pd.DataFrame:
        """All patients with features + scores, one row each (for filtering/sorting)."""
        return self._features.join(self._scored, how="inner").reset_index()
