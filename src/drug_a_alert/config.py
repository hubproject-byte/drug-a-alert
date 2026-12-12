"""Central configuration: paths and constants shared across the project.

Keeping these in one place means a new engineer changes a path or a business
rule once, not in five files.
"""
from pathlib import Path

# Project root = two levels up from this file (src/drug_a_alert/config.py)
PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_DATA_PATH = PROJECT_ROOT / "data" / "raw" / "CaseStudy_Exercise.xlsx"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

# Sheet names in the source workbook
SHEET_FACT_TXN = "fact_txn"
SHEET_DIM_PATIENT = "dim_patient"
SHEET_DIM_PHYSICIAN = "dim_physician"

# Allowed values (from the Data Dictionary sheet)
VALID_TXN_TYPES = {"CONDITIONS", "SYMPTOMS", "CONTRAINDICATIONS", "TREATMENTS"}
VALID_INSURANCE_TYPES = {"COMMERCIAL", "MEDICARE", "MEDICAID", "CASH", "UNSPECIFIED"}
VALID_GENDERS = {"M", "F", "U"}

# Placeholder used when a categorical value is missing
UNKNOWN = "UNKNOWN"
