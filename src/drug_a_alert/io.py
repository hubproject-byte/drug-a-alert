"""Reading and writing pipeline artifacts.

Stages hand data to each other through Parquet files, not CSV:
- types survive the round trip (dates stay dates, nullable IDs stay integers);
- files are compressed and columnar (fast to read a few columns of a big table);
- the same format works locally, on S3/GCS, and in Spark/DuckDB/Snowflake.
"""
import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)


def write_table(df: pd.DataFrame, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    logger.info("wrote %s (%d rows, %d cols)", path.name, len(df), df.shape[1])


def read_table(path: Path, produced_by: str) -> pd.DataFrame:
    """Read an artifact; if it's missing, say which stage creates it."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Run the '{produced_by}' stage first: "
            f"python -m drug_a_alert.pipeline {produced_by}"
        )
    return pd.read_parquet(path)
