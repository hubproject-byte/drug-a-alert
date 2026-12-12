"""Where raw data comes from.

The rest of the pipeline only depends on the `DataSource` interface, not on
Excel. Today we read the case-study workbook; in production the same three
tables would come from the EMR data warehouse (e.g. Snowflake / BigQuery),
filtered to a date range so only new data is processed. Adding that is a new
class here — nothing downstream changes.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pandas as pd

from drug_a_alert import config


@dataclass
class RawTables:
    fact_txn: pd.DataFrame
    dim_patient: pd.DataFrame
    dim_physician: pd.DataFrame


class DataSource(Protocol):
    def load(self) -> RawTables: ...


class ExcelSource:
    """Reads the three tables from the case-study workbook."""

    def __init__(self, path: Path = config.RAW_DATA_PATH):
        self.path = Path(path)

    def load(self) -> RawTables:
        if not self.path.exists():
            raise FileNotFoundError(
                f"Source workbook not found at {self.path}. "
                "Place CaseStudy_Exercise.xlsx in data/raw/."
            )
        sheets = pd.read_excel(
            self.path,
            sheet_name=[config.SHEET_FACT_TXN, config.SHEET_DIM_PATIENT, config.SHEET_DIM_PHYSICIAN],
        )
        return RawTables(
            fact_txn=sheets[config.SHEET_FACT_TXN],
            dim_patient=sheets[config.SHEET_DIM_PATIENT],
            dim_physician=sheets[config.SHEET_DIM_PHYSICIAN],
        )


# Production example (not implemented — shown for the design):
#
# class WarehouseSource:
#     def __init__(self, conn, start_date, end_date): ...
#     def load(self) -> RawTables:
#         fact = pd.read_sql(
#             "SELECT * FROM fact_txn WHERE txn_dt BETWEEN %(start)s AND %(end)s", ...)
#         ...
