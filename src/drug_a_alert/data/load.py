"""Load the raw tables from the source Excel workbook."""
from pathlib import Path

import pandas as pd

from drug_a_alert import config


def load_raw_tables(path: Path = config.RAW_DATA_PATH) -> dict[str, pd.DataFrame]:
    """Read fact_txn, dim_patient and dim_physician from the workbook.

    Returns a dict keyed by table name. Raises FileNotFoundError with a clear
    message if the workbook is missing, so the failure is obvious to a new user.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"Source workbook not found at {path}. "
            "Place CaseStudy_Exercise.xlsx in data/raw/."
        )

    sheets = [config.SHEET_FACT_TXN, config.SHEET_DIM_PATIENT, config.SHEET_DIM_PHYSICIAN]
    return pd.read_excel(path, sheet_name=sheets)
